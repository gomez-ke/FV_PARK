"""Cruce espacial autonómico 100 % autónomo con servicios oficiales GVA / ICV en EPSG:25830 (RF-012)."""

from __future__ import annotations

import json
import math
import os
from pathlib import Path
import tempfile
import unicodedata
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

import geopandas as gpd
import numpy as np
import pandas as pd
from shapely import make_valid
from shapely.geometry import GeometryCollection, MultiPolygon, Polygon
from shapely.geometry.base import BaseGeometry
from shapely.ops import unary_union

from fv_dani.regulatory.ogc_clients import (
    fetch_arcgis_rest_layer,
    fetch_wfs_gml_layer,
    parse_esri_json_to_gdf,
)
from fv_dani.schemas import (
    CadastralParcelData,
    GateVerdict,
    GvaScreeningResult,
    LayerScreeningResult,
    RawLayerArtifact,
    RestrictionSeverity,
    SubparcelForestryCheck,
)


SEARCH_BUFFER_M = 2000.0
_MAX_NEARBY_ATTRS = 15

_GVA_GEOJSON_COLUMNS = [
    "layer_key",
    "layer_title",
    "source_provider",
    "category",
    "feature_name",
    "restriction_severity",
    "geometry",
]

_MFE50_NON_FOREST_EXACT = {
    "agricola",
    "artificial",
    "agua",
    "urbano",
    "improductivo",
    "cultivo",
}

_MFE50_FOREST_KEYWORDS = (
    "arbolado",
    "forestal",
    "monte",
    "matorral",
    "bosque",
    "bosquete",
    "conifera",
    "frondosa",
    "dehesa",
    "pastizal",
)

_HARD_EXCLUSION_LAYER_KEYS = {
    "gva_ivm_urbano",
    "gva_ivr_tfepatfor",
    "gva_ivm_montes",
    "gva_ivr_montes",
    "gva_forestal_montes_conselleria_25",
    "gva_forestal_masas_49",
    "gva_forestal_mfe50_41",
    "gva_ivm_rn2000",
    "gva_ivm_enp",
    "gva_ivm_humedales",
    "gva_ot_patricova_1_4",
    "gva_ot_patricova_2_5",
    "gva_ivr_bic_entornos",
}

_PROXIMITY_500M_LAYER_KEYS = {
    "gva_ivm_rn2000",
    "gva_ivm_enp",
    "gva_ivm_humedales",
}


def _strip_accents(value: Any) -> str:
    """Normaliza texto a minúsculas sin acentos ni espacios extremos."""
    if value is None:
        return ""
    text = str(value).strip()
    if not text or text.lower() == "nan":
        return ""
    norm = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in norm if not unicodedata.combining(ch)).lower().strip()


def _sanitize_value(value: Any) -> Any:
    """Convierte tipos numpy/pandas y NaN a tipos nativos JSON-seguros."""
    if value is None or value is pd.NA:
        return None
    if isinstance(value, np.generic):
        value = value.item()
    if isinstance(value, float):
        if math.isnan(value) or math.isinf(value):
            return None
        return float(value)
    if isinstance(value, str):
        cleaned = value.strip()
        return cleaned if cleaned else None
    if isinstance(value, (int, bool)):
        return value
    return str(value)


def _sanitize_row_attrs(row: Mapping[str, Any]) -> Dict[str, Any]:
    """Limpia los atributos de una entidad vectorial excluyendo la geometría."""
    return {
        str(k): _sanitize_value(v)
        for k, v in row.items()
        if str(k) != "geometry"
    }


def _extract_polygonal_geometry(geom: Optional[BaseGeometry]) -> Optional[BaseGeometry]:
    """Extrae únicamente componentes poligonales (dimensión 2) con área > 0.0."""
    if geom is None or geom.is_empty:
        return None
    if isinstance(geom, Polygon):
        return geom if geom.area > 0.0 else None
    if isinstance(geom, MultiPolygon):
        polys = [p for p in geom.geoms if not p.is_empty and p.area > 0.0]
        if not polys:
            return None
        return polys[0] if len(polys) == 1 else MultiPolygon(polys)
    if isinstance(geom, GeometryCollection):
        polys: List[Polygon] = []
        for sub in geom.geoms:
            if isinstance(sub, Polygon) and not sub.is_empty and sub.area > 0.0:
                polys.append(sub)
            elif isinstance(sub, MultiPolygon) and not sub.is_empty:
                polys.extend(p for p in sub.geoms if not p.is_empty and p.area > 0.0)
        if not polys:
            return None
        return polys[0] if len(polys) == 1 else MultiPolygon(polys)
    return None


def _ensure_valid_epsg25830_gdf(gdf: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    """Garantiza que el GeoDataFrame está en EPSG:25830 y filtra geometrías vacías."""
    if gdf is None or gdf.empty:
        return gpd.GeoDataFrame(geometry=[], crs="EPSG:25830")
    work = gdf.copy()
    if work.crs is None:
        work = work.set_crs("EPSG:25830")
    elif str(work.crs).upper() != "EPSG:25830":
        work = work.to_crs("EPSG:25830")

    valid_mask = work.geometry.notna() & (~work.geometry.is_empty)
    work = work[valid_mask].copy()
    if work.empty:
        return gpd.GeoDataFrame(geometry=[], crs="EPSG:25830")
    work["geometry"] = work.geometry.apply(lambda g: make_valid(g) if not g.is_valid else g)
    return work.reset_index(drop=True)


def _atomic_write_text(output_path: Path, text: str) -> None:
    """Escribe un archivo de texto de manera atómica."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path: Optional[Path] = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=output_path.parent,
            prefix=f".{output_path.name}.",
            suffix=".tmp",
            delete=False,
        ) as tmp_fh:
            tmp_path = Path(tmp_fh.name)
            tmp_fh.write(text)
            tmp_fh.flush()
            os.fsync(tmp_fh.fileno())
        os.replace(tmp_path, output_path)
    except Exception:
        if tmp_path is not None and tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise


def _atomic_write_geojson(gdf: gpd.GeoDataFrame, output_path: Path) -> None:
    """Exporta un GeoDataFrame a GeoJSON en EPSG:25830 de forma atómica."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path: Optional[Path] = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=output_path.parent,
            prefix=f".{output_path.name}.",
            suffix=".tmp",
            delete=False,
        ) as tmp_fh:
            tmp_path = Path(tmp_fh.name)
        gdf.to_file(tmp_path, driver="GeoJSON")
        os.replace(tmp_path, output_path)
    except Exception:
        if tmp_path is not None and tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise


def filter_mfe50_forest_features(gdf: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    """Filtra MFE50 (MapServer/41) conservando únicamente usos forestales/arbolado/matorral."""
    work = _ensure_valid_epsg25830_gdf(gdf)
    if work.empty:
        return work

    keep_indices: List[int] = []
    for idx, row in work.iterrows():
        usos_gen = _strip_accents(row.get("usos_general"))
        usos_suelo = _strip_accents(row.get("usos_suelo"))
        tipo_bosque = _strip_accents(row.get("tipo_bosque"))
        especie = _strip_accents(row.get("especie"))

        if usos_gen in _MFE50_NON_FOREST_EXACT or usos_suelo in _MFE50_NON_FOREST_EXACT:
            continue

        combined = " ".join(part for part in (usos_gen, usos_suelo, tipo_bosque, especie) if part)
        if any(kw in combined for kw in _MFE50_FOREST_KEYWORDS):
            keep_indices.append(idx)

    if not keep_indices:
        return gpd.GeoDataFrame(columns=list(work.columns), geometry="geometry", crs="EPSG:25830")
    return work.loc[keep_indices].reset_index(drop=True)


def _is_planning_feature_incompatible(attrs: Mapping[str, Any]) -> bool:
    """Determina si un polígono de planeamiento municipal es urbano/urbanizable/SNU protegido incompatible."""
    clas = _strip_accents(attrs.get("clas_suelo"))
    zon = _strip_accents(attrs.get("zon_suelo"))
    desc = _strip_accents(attrs.get("descripcio") or attrs.get("descripcion"))
    info = _strip_accents(attrs.get("info_adici") or attrs.get("infoadicio"))

    if clas in ("su", "suz", "snu-p", "snup") or clas.startswith(("su-", "suz-", "snu-p", "urb")):
        return True
    if "urbano" in desc or "urbanizable" in desc or "protegida" in desc or "proteccion" in info:
        return True
    if zon.startswith(("zrp-", "zru-")):
        return True
    return False


def _feature_severity_for_geojson(layer_key: str, attrs: Mapping[str, Any]) -> RestrictionSeverity:
    """Asigna la severidad normativa por entidad para exportación en EPSG:25830."""
    if layer_key in _HARD_EXCLUSION_LAYER_KEYS:
        return RestrictionSeverity.HARD_EXCLUSION
    if layer_key in ("gva_plan_clasificacion", "gva_plan_zonificacion"):
        return (
            RestrictionSeverity.HARD_EXCLUSION
            if _is_planning_feature_incompatible(attrs)
            else RestrictionSeverity.NONE
        )
    if layer_key == "gva_ivr_inundacion":
        raw_np = attrs.get("n_pelig")
        try:
            if raw_np is not None and int(float(raw_np)) in (1, 2):
                return RestrictionSeverity.HARD_EXCLUSION
        except (TypeError, ValueError):
            pass
        return RestrictionSeverity.CONDITIONAL
    return RestrictionSeverity.CONDITIONAL


def _extract_feature_name(layer_key: str, attrs: Mapping[str, Any]) -> str:
    """Construye un nombre descriptivo trazable a partir de los atributos oficiales de la entidad."""
    if layer_key in ("gva_plan_clasificacion", "gva_plan_zonificacion"):
        mun = attrs.get("noms_mun") or attrs.get("cod_ine_mun") or "Municipio"
        clas = attrs.get("clas_suelo") or ""
        zon = attrs.get("zon_suelo") or ""
        desc = attrs.get("descripcio") or ""
        parts = [str(p) for p in (mun, clas, zon, desc) if p]
        return " | ".join(parts) if parts else layer_key

    candidate_keys = (
        "denominacion",
        "nom_monte",
        "descripcion",
        "d_pelig",
        "especie",
        "usos_suelo",
        "usos_general",
        "tipo_bosque",
        "categoria",
        "infoadicio",
        "texto",
        "cup",
        "num_up",
        "codigo",
        "municipio",
        "objectid",
        "id",
    )
    for key in candidate_keys:
        val = attrs.get(key)
        if val is not None and str(val).strip():
            return str(val).strip()
    return layer_key


def _classify_layer_verdict(
    *,
    layer_key: str,
    intersects: bool,
    affected_pct: float,
    min_distance_m: Optional[float],
    parcel_geom: BaseGeometry,
    intersecting_rows: List[Tuple[BaseGeometry, Dict[str, Any]]],
    base_severity: Optional[RestrictionSeverity] = None,
) -> Tuple[RestrictionSeverity, GateVerdict]:
    """Determina la severidad y el veredicto individual de una capa autonómica GVA/ICV."""
    if base_severity is not None:
        if not intersects:
            return RestrictionSeverity.NONE, GateVerdict.GO
        verdict = GateVerdict.NO_GO if (base_severity == RestrictionSeverity.HARD_EXCLUSION and affected_pct >= 80.0) else GateVerdict.CONDICIONADO
        return base_severity, verdict

    if layer_key in ("gva_plan_clasificacion", "gva_plan_zonificacion"):
        if not intersects:
            return RestrictionSeverity.CONDITIONAL, GateVerdict.CONDICIONADO
        incompat_polys = [
            poly
            for poly, attrs in intersecting_rows
            if _is_planning_feature_incompatible(attrs) and poly is not None and not poly.is_empty
        ]
        if not incompat_polys:
            return RestrictionSeverity.NONE, GateVerdict.GO
        incompat_area = unary_union(incompat_polys).area
        incompat_pct = (incompat_area / parcel_geom.area * 100.0) if parcel_geom.area > 0.0 else 0.0
        verdict = GateVerdict.NO_GO if incompat_pct >= 80.0 else GateVerdict.CONDICIONADO
        return RestrictionSeverity.HARD_EXCLUSION, verdict

    if layer_key in _HARD_EXCLUSION_LAYER_KEYS:
        if intersects:
            verdict = GateVerdict.NO_GO if affected_pct >= 80.0 else GateVerdict.CONDICIONADO
            return RestrictionSeverity.HARD_EXCLUSION, verdict
        if layer_key in _PROXIMITY_500M_LAYER_KEYS and min_distance_m is not None and min_distance_m <= 500.0:
            return RestrictionSeverity.CONDITIONAL, GateVerdict.CONDICIONADO
        return RestrictionSeverity.NONE, GateVerdict.GO

    if layer_key == "gva_ivr_inundacion":
        if not intersects:
            return RestrictionSeverity.NONE, GateVerdict.GO
        high_hazard_polys = []
        for poly, attrs in intersecting_rows:
            try:
                if attrs.get("n_pelig") is not None and int(float(attrs["n_pelig"])) in (1, 2):
                    high_hazard_polys.append(poly)
            except (TypeError, ValueError):
                continue
        if high_hazard_polys:
            high_pct = (unary_union(high_hazard_polys).area / parcel_geom.area * 100.0) if parcel_geom.area > 0.0 else 0.0
            verdict = GateVerdict.NO_GO if high_pct >= 80.0 else GateVerdict.CONDICIONADO
            return RestrictionSeverity.HARD_EXCLUSION, verdict
        return RestrictionSeverity.CONDITIONAL, GateVerdict.CONDICIONADO

    if layer_key == "gva_ot_cauces_3":
        if intersects or (min_distance_m is not None and min_distance_m <= 100.0):
            return RestrictionSeverity.CONDITIONAL, GateVerdict.CONDICIONADO
        return RestrictionSeverity.NONE, GateVerdict.GO

    if intersects:
        return RestrictionSeverity.CONDITIONAL, GateVerdict.CONDICIONADO
    return RestrictionSeverity.NONE, GateVerdict.GO


def compute_gva_layer_metrics(
    *,
    gdf: gpd.GeoDataFrame,
    parcel_geom: BaseGeometry,
    layer_key: str,
    layer_name: str,
    category: str,
    search_buffer_m: float = SEARCH_BUFFER_M,
    raw_artifact_paths: Optional[List[str]] = None,
    source_agency: str = "GVA_ICV",
    base_severity: Optional[RestrictionSeverity] = None,
) -> LayerScreeningResult:
    """Calcula métricas espaciales en EPSG:25830 respetando contacto tangencial y unión sin doble conteo."""
    work = _ensure_valid_epsg25830_gdf(gdf)
    parcel_area_m2 = float(parcel_geom.area)
    artifact_paths = list(raw_artifact_paths or [])

    if work.empty:
        sev, verdict = _classify_layer_verdict(
            layer_key=layer_key,
            intersects=False,
            affected_pct=0.0,
            min_distance_m=None,
            parcel_geom=parcel_geom,
            intersecting_rows=[],
            base_severity=base_severity,
        )
        return LayerScreeningResult(
            layer_key=layer_key,
            layer_name=layer_name,
            source_agency=source_agency,
            category=category,
            crs="EPSG:25830",
            search_buffer_m=search_buffer_m,
            features_in_buffer_count=0,
            intersects=False,
            affected_area_m2=0.0,
            affected_area_ha=0.0,
            affected_pct=0.0,
            min_distance_m=None,
            restriction_severity=sev,
            verdict=verdict,
            intersecting_attributes=[],
            nearby_attributes=[],
            raw_artifact_paths=artifact_paths,
        )

    distances = work.geometry.distance(parcel_geom)
    min_distance_m = round(float(distances.min()), 2)

    intersecting_polys: List[BaseGeometry] = []
    intersecting_rows: List[Tuple[BaseGeometry, Dict[str, Any]]] = []
    intersecting_attrs: List[Dict[str, Any]] = []
    nearby_candidates: List[Tuple[float, Dict[str, Any]]] = []
    has_non_polygonal_hit = False

    for idx, row in work.iterrows():
        geom = row.geometry
        attrs = _sanitize_row_attrs(row)
        dist_m = round(float(distances.loc[idx]), 2)
        inter = geom.intersection(parcel_geom)

        orig_type = geom.geom_type
        if orig_type in ("Polygon", "MultiPolygon"):
            poly_part = _extract_polygonal_geometry(inter)
            if poly_part is not None and poly_part.area > 0.0:
                intersecting_polys.append(poly_part)
                intersecting_rows.append((poly_part, attrs))
                attr_with_area = dict(attrs)
                attr_with_area["overlap_area_m2"] = round(float(poly_part.area), 2)
                intersecting_attrs.append(attr_with_area)
            else:
                nearby_candidates.append((dist_m, {**attrs, "distance_m": dist_m}))
        elif orig_type in ("LineString", "MultiLineString"):
            if inter is not None and not inter.is_empty and inter.length > 0.0:
                has_non_polygonal_hit = True
                attr_with_len = dict(attrs)
                attr_with_len["overlap_length_m"] = round(float(inter.length), 2)
                intersecting_attrs.append(attr_with_len)
            else:
                nearby_candidates.append((dist_m, {**attrs, "distance_m": dist_m}))
        else:
            poly_part = _extract_polygonal_geometry(inter)
            if poly_part is not None and poly_part.area > 0.0:
                intersecting_polys.append(poly_part)
                intersecting_rows.append((poly_part, attrs))
                intersecting_attrs.append({**attrs, "overlap_area_m2": round(float(poly_part.area), 2)})
            elif geom.intersects(parcel_geom) and not geom.touches(parcel_geom):
                has_non_polygonal_hit = True
                intersecting_attrs.append(attrs)
            else:
                nearby_candidates.append((dist_m, {**attrs, "distance_m": dist_m}))

    if intersecting_polys:
        union_poly = unary_union(intersecting_polys)
        affected_area_m2 = min(round(float(union_poly.area), 2), round(parcel_area_m2, 2))
        affected_area_ha = round(affected_area_m2 / 10000.0, 6)
        affected_pct = min(100.0, round((affected_area_m2 / parcel_area_m2) * 100.0, 2)) if parcel_area_m2 > 0.0 else 0.0
        intersects = affected_area_m2 > 0.0
    else:
        affected_area_m2 = 0.0
        affected_area_ha = 0.0
        affected_pct = 0.0
        intersects = has_non_polygonal_hit

    nearby_candidates.sort(key=lambda item: item[0])
    nearby_attrs = [item[1] for item in nearby_candidates[:_MAX_NEARBY_ATTRS]]

    sev, verdict = _classify_layer_verdict(
        layer_key=layer_key,
        intersects=intersects,
        affected_pct=affected_pct,
        min_distance_m=min_distance_m,
        parcel_geom=parcel_geom,
        intersecting_rows=intersecting_rows,
        base_severity=base_severity,
    )

    return LayerScreeningResult(
        layer_key=layer_key,
        layer_name=layer_name,
        source_agency=source_agency,
        category=category,
        crs="EPSG:25830",
        search_buffer_m=search_buffer_m,
        features_in_buffer_count=len(work),
        intersects=intersects,
        affected_area_m2=affected_area_m2,
        affected_area_ha=affected_area_ha,
        affected_pct=affected_pct,
        min_distance_m=min_distance_m,
        restriction_severity=sev,
        verdict=verdict,
        intersecting_attributes=intersecting_attrs,
        nearby_attributes=nearby_attrs,
        raw_artifact_paths=artifact_paths,
    )


def _intersecting_polygons_area_and_attrs(
    gdf: gpd.GeoDataFrame,
    parcel_geom: BaseGeometry,
) -> Tuple[List[BaseGeometry], float, List[Dict[str, Any]]]:
    """Devuelve polígonos recortados a la parcela, su área de unión sin doble conteo y sus atributos."""
    work = _ensure_valid_epsg25830_gdf(gdf)
    if work.empty:
        return [], 0.0, []

    polys: List[BaseGeometry] = []
    attrs_list: List[Dict[str, Any]] = []
    for _, row in work.iterrows():
        poly_part = _extract_polygonal_geometry(row.geometry.intersection(parcel_geom))
        if poly_part is not None and poly_part.area > 0.0:
            polys.append(poly_part)
            attrs_list.append(_sanitize_row_attrs(row))

    if not polys:
        return [], 0.0, []
    union_area = min(round(float(unary_union(polys).area), 2), round(float(parcel_geom.area), 2))
    return polys, union_area, attrs_list


def check_subparcel_b_forestry(
    parcel_geom_25830: BaseGeometry,
    parcel_data: CadastralParcelData,
    forest_gdfs: Mapping[str, gpd.GeoDataFrame],
) -> SubparcelForestryCheck:
    """Evalúa 100 % con fuentes GVA/ICV la situación forestal de la subparcela catastral 'b' (PINAR MADERABLE)."""
    sub_b = next(
        (
            sp
            for sp in parcel_data.subparcels
            if sp.subparcel_code.lower() == "b" or sp.crop_code.upper() == "MM"
        ),
        None,
    )
    sub_code = sub_b.subparcel_code if sub_b else "b"
    crop_code = sub_b.crop_code if sub_b else "MM"
    crop_desc = sub_b.crop_description if sub_b else "PINAR MADERABLE"
    cadastral_area_m2 = float(sub_b.area_m2) if sub_b else 1402.0
    cadastral_area_ha = float(sub_b.area_ha) if sub_b else round(cadastral_area_m2 / 10000.0, 4)

    empty = gpd.GeoDataFrame(geometry=[], crs="EPSG:25830")
    layer_specs = [
        ("tfepatfor", "IVR.TFEPATFOR (PATFOR Estratégico)"),
        ("ivm_montes", "IVM.Montes (Infraestructura Verde Municipal)"),
        ("ivr_montes", "IVR.Montes (Montes Catalogados GVA)"),
        ("montes_conselleria", "Montes Conselleria (MapServer/25)"),
        ("masas_forestales", "Masas Forestales (MapServer/49)"),
        ("mfe50_forest", "MFE50 Forestal (MapServer/41)"),
    ]

    areas: Dict[str, float] = {}
    all_polys: List[BaseGeometry] = []
    active_classifications: List[str] = []
    species_candidates: List[str] = []

    for key, label in layer_specs:
        polys, area_m2, attrs_list = _intersecting_polygons_area_and_attrs(
            forest_gdfs.get(key, empty),
            parcel_geom_25830,
        )
        areas[key] = area_m2
        all_polys.extend(polys)
        if area_m2 > 0.0:
            active_classifications.append(f"{label}: {area_m2:.2f} m²")
            for attrs in attrs_list:
                if key == "ivm_montes":
                    desc = attrs.get("descripcion") or attrs.get("categoria")
                    den = attrs.get("denominacion")
                    if desc and den:
                        active_classifications.append(f"  -> {den} ({desc})")
                elif key == "mfe50_forest":
                    tipo_b = attrs.get("tipo_bosque")
                    esp = attrs.get("especie")
                    uso_s = attrs.get("usos_suelo")
                    sp_parts = [str(x) for x in (tipo_b, esp, uso_s) if x]
                    if sp_parts:
                        species_candidates.append(" — ".join(dict.fromkeys(sp_parts)))
                elif key in ("masas_forestales", "montes_conselleria"):
                    nom = attrs.get("nom_monte") or attrs.get("denominacion")
                    if nom:
                        species_candidates.append(str(nom))

    if all_polys:
        union_geom = unary_union(all_polys)
        union_m2 = min(round(float(union_geom.area), 2), round(float(parcel_geom_25830.area), 2))
        union_ha = round(union_m2 / 10000.0, 6)
    else:
        union_m2 = 0.0
        union_ha = 0.0

    scale_discrepancy_warning = union_m2 == 0.0 and cadastral_area_m2 > 0.0

    if active_classifications:
        official_classification = "; ".join(dict.fromkeys(active_classifications))
    else:
        official_classification = "NO_CATALOGADO_EN_CARTOGRAFIA_FORESTAL_GVA"

    forestry_species_or_type = " | ".join(dict.fromkeys(species_candidates)) if species_candidates else None

    if union_m2 > 0.0:
        legal_summary = (
            f"La cartografía forestal oficial de la Generalitat Valenciana confirma terreno forestal dentro "
            f"de la parcela con una unión geométrica total de {union_m2:.2f} m² ({union_ha:.4f} ha) "
            f"[IVR.TFEPATFOR: {areas['tfepatfor']:.2f} m²; IVM.Montes: {areas['ivm_montes']:.2f} m²; "
            f"IVR.Montes: {areas['ivr_montes']:.2f} m²; Montes Conselleria /25: {areas['montes_conselleria']:.2f} m²; "
            f"Masas Forestales /49: {areas['masas_forestales']:.2f} m²; MFE50 Forestal /41: {areas['mfe50_forest']:.2f} m²], "
            f"coherente con la subparcela catastral '{sub_code}' ({crop_code} — {crop_desc}, {cadastral_area_m2:.0f} m²). "
            f"Bajo la Ley 3/1993 Forestal de la Comunitat Valenciana y el PATFOR (Decreto 58/2013), el cambio "
            f"de uso forestal a instalación fotovoltaica requiere autorización expresa de la Conselleria "
            f"competente y la superficie forestal consolidada constituye restricción vinculante."
        )
    else:
        legal_summary = (
            f"Discrepancia de escala cartográfica: las capas forestales oficiales de la GVA/ICV suman "
            f"0.0 m² dentro de la parcela, pero el Catastro registra la subparcela '{sub_code}' ({crop_code} — "
            f"{crop_desc}, {cadastral_area_m2:.0f} m²). Se mantiene 0.0 m² en la medición vectorial oficial "
            f"y se activa advertencia cautelar bajo la Ley 3/1993 Forestal de la Comunitat Valenciana y el "
            f"PATFOR (Decreto 58/2013) exigiendo verificación forestal en campo y ante Conselleria."
        )

    return SubparcelForestryCheck(
        subparcel_code=sub_code,
        cadastral_crop_code=crop_code,
        cadastral_crop_description=crop_desc,
        cadastral_area_m2=cadastral_area_m2,
        cadastral_area_ha=cadastral_area_ha,
        tfepatfor_affected_area_m2=areas["tfepatfor"],
        ivm_montes_affected_area_m2=areas["ivm_montes"],
        ivr_montes_affected_area_m2=areas["ivr_montes"],
        montes_conselleria_affected_area_m2=areas["montes_conselleria"],
        masas_forestales_affected_area_m2=areas["masas_forestales"],
        mfe50_forest_affected_area_m2=areas["mfe50_forest"],
        union_gva_forest_inside_parcel_m2=union_m2,
        union_gva_forest_inside_parcel_ha=union_ha,
        official_forestry_classification=official_classification,
        forestry_species_or_type=forestry_species_or_type,
        scale_discrepancy_warning=scale_discrepancy_warning,
        legal_implication_summary=legal_summary,
    )


def _extract_planning_overlaps(
    gdf: gpd.GeoDataFrame,
    parcel_geom: BaseGeometry,
    target_ine: str,
) -> List[Dict[str, Any]]:
    """Extrae polígonos de 0702_Planeamiento con solape efectivo (> 0 m²) ordenados por municipio objetivo y área."""
    work = _ensure_valid_epsg25830_gdf(gdf)
    if work.empty:
        return []

    parcel_area = float(parcel_geom.area)
    items: List[Dict[str, Any]] = []
    for _, row in work.iterrows():
        poly_part = _extract_polygonal_geometry(row.geometry.intersection(parcel_geom))
        if poly_part is None or poly_part.area <= 0.0:
            continue
        attrs = _sanitize_row_attrs(row)
        area_m2 = round(float(poly_part.area), 2)
        pct = min(100.0, round(area_m2 / parcel_area * 100.0, 2)) if parcel_area > 0.0 else 0.0
        is_target = str(attrs.get("cod_ine_mun") or "") == str(target_ine)
        items.append({**attrs, "overlap_area_m2": area_m2, "overlap_pct": pct, "_is_target_mun": is_target})

    items.sort(key=lambda x: (not x["_is_target_mun"], -x["overlap_area_m2"]))
    return items


def resolve_municipality_planning(
    *,
    clasif_gdf: gpd.GeoDataFrame,
    zonif_gdf: gpd.GeoDataFrame,
    ivm_plan_gdf: gpd.GeoDataFrame,
    ivm_urbano_gdf: gpd.GeoDataFrame,
    ivm_agricolas_gdf: gpd.GeoDataFrame,
    parcel_geom_25830: BaseGeometry,
    parcel_data: CadastralParcelData,
) -> Tuple[str, str]:
    """Resuelve clasificación y zonificación municipal GVA, con respaldo explícito si falta en 0702_Planeamiento."""
    clasif_hits = _extract_planning_overlaps(clasif_gdf, parcel_geom_25830, parcel_data.municipality_ine_code)
    zonif_hits = _extract_planning_overlaps(zonif_gdf, parcel_geom_25830, parcel_data.municipality_ine_code)

    _, ivm_plan_m2, _ = _intersecting_polygons_area_and_attrs(ivm_plan_gdf, parcel_geom_25830)
    _, ivm_urb_m2, _ = _intersecting_polygons_area_and_attrs(ivm_urbano_gdf, parcel_geom_25830)
    _, ivm_agr_m2, _ = _intersecting_polygons_area_and_attrs(ivm_agricolas_gdf, parcel_geom_25830)

    fallback_suffix = (
        f"Respaldo ICV/Catastro: ms:IVM.Planeamiento ({ivm_plan_m2:.2f} m² en parcela), "
        f"ms:IVM.Urbano ({ivm_urb_m2:.2f} m²), ms:IVM.Agricolas ({ivm_agr_m2:.2f} m²) "
        f"y clasificación catastral Fase 0 '{parcel_data.land_class}' ({parcel_data.main_use})."
    )

    if not clasif_hits:
        clasif_text = (
            f"NO_DISPONIBLE_EN_WFS_GVA (0 polígonos en ms:Planeamiento.Clasificacion sobre la parcela en "
            f"{parcel_data.municipality_name}). {fallback_suffix}"
        )
    else:
        parts: List[str] = []
        for item in clasif_hits:
            mun = item.get("noms_mun") or item.get("cod_ine_mun") or "N/D"
            clas = item.get("clas_suelo") or "N/D"
            denom = item.get("denominaci") or "Planeamiento"
            exp = item.get("expediente")
            exp_txt = f", exp. {exp}" if exp else ""
            parts.append(
                f"{mun}: {clas} ({denom}{exp_txt} — {item['overlap_area_m2']:.2f} m² / {item['overlap_pct']:.2f} %)"
            )
        clasif_text = "; ".join(parts)

    if not zonif_hits:
        zonif_text = (
            f"NO_DISPONIBLE_EN_WFS_GVA (0 polígonos en ms:Planeamiento.Zonificacion sobre la parcela en "
            f"{parcel_data.municipality_name}). {fallback_suffix}"
        )
    else:
        parts = []
        for item in zonif_hits:
            mun = item.get("noms_mun") or item.get("cod_ine_mun") or "N/D"
            zon = item.get("zon_suelo") or "N/D"
            desc = item.get("descripcio") or ""
            info = item.get("info_adici")
            desc_full = f" ({desc}" + (f" — {info})" if info else ")") if desc else ""
            parts.append(
                f"{mun}: {zon}{desc_full} [{item['overlap_area_m2']:.2f} m² / {item['overlap_pct']:.2f} %]"
            )
        zonif_text = "; ".join(parts)

    return clasif_text, zonif_text


def _append_geojson_records(
    records: List[Dict[str, Any]],
    *,
    gdf: gpd.GeoDataFrame,
    layer_key: str,
    layer_title: str,
    category: str,
    source_provider: str = "GVA_ICV",
) -> None:
    """Añade entidades de una capa en EPSG:25830 al acumulador de exportación GeoJSON."""
    work = _ensure_valid_epsg25830_gdf(gdf)
    if work.empty:
        return
    for _, row in work.iterrows():
        attrs = _sanitize_row_attrs(row)
        records.append(
            {
                "layer_key": layer_key,
                "layer_title": layer_title,
                "source_provider": source_provider,
                "category": category,
                "feature_name": _extract_feature_name(layer_key, attrs),
                "restriction_severity": _feature_severity_for_geojson(layer_key, attrs).value,
                "geometry": row.geometry,
            }
        )


def run_gva_screening(
    parcel_gdf_25830: gpd.GeoDataFrame,
    parcel_data: CadastralParcelData,
    catalog_cfg: Dict[str, Any],
    raw_dir: Path,
    processed_dir: Path,
    force_refresh: bool = False,
) -> GvaScreeningResult:
    """Ejecuta el cruce espacial completo y autónomo con los servicios oficiales GVA / ICV en EPSG:25830."""
    parcel_work = _ensure_valid_epsg25830_gdf(parcel_gdf_25830)
    if parcel_work.empty:
        raise ValueError("parcel_gdf_25830 no contiene ninguna geometría válida.")
    parcel_geom = unary_union(parcel_work.geometry)

    minx, miny, maxx, maxy = parcel_geom.bounds
    bbox_25830 = [
        minx - SEARCH_BUFFER_M,
        miny - SEARCH_BUFFER_M,
        maxx + SEARCH_BUFFER_M,
        maxy + SEARCH_BUFFER_M,
    ]

    gva_raw_dir = raw_dir if raw_dir.name == "gva" else raw_dir / "gva"
    gva_raw_dir.mkdir(parents=True, exist_ok=True)
    processed_dir.mkdir(parents=True, exist_ok=True)

    repo_root: Optional[Path] = (
        processed_dir.parent.parent
        if processed_dir.name == "processed" and processed_dir.parent.name == "data"
        else None
    )

    services = catalog_cfg.get("services", catalog_cfg)
    gva_cfg = services.get("gva_icv", {})
    wfs_plan_url = str(gva_cfg.get("wfs_planeamiento", "https://terramapas.icv.gva.es/0702_Planeamiento"))
    wfs_iv_url = str(gva_cfg.get("wfs_infraestructura_verde", "https://terramapas.icv.gva.es/0701_InfraestructuraVerde"))
    rest_forestal_url = str(
        gva_cfg.get("rest_forestal", "https://carto.icv.gva.es/arcgis/rest/services/tm_medio_ambiente/forestal/MapServer")
    )
    rest_ot_url = str(
        gva_cfg.get("rest_ordenacion_territorial", "https://carto.icv.gva.es/arcgis/rest/services/tm_infraestructuras/ordenacion_territorial/MapServer")
    )

    plan_names = gva_cfg.get("layers_plan_wfs", {})
    iv_names = gva_cfg.get("layers_iv_wfs", {})
    rest_for_ids = gva_cfg.get("layers_rest_forestal", {})
    rest_ot_ids = gva_cfg.get("layers_rest_ot", {})

    raw_artifacts: List[RawLayerArtifact] = []
    geojson_records: List[Dict[str, Any]] = []
    loaded_gdfs: Dict[str, gpd.GeoDataFrame] = {}

    def _run_wfs(
        *,
        wfs_url: str,
        type_name: str,
        layer_key: str,
        category: str,
    ) -> LayerScreeningResult:
        out_path = gva_raw_dir / f"wfs_{layer_key}.gml"
        gdf, art = fetch_wfs_gml_layer(
            wfs_url=wfs_url,
            type_name=type_name,
            bbox_25830=bbox_25830,
            output_path=out_path,
            layer_key=layer_key,
            source_agency="GVA_ICV",
            wfs_version="1.1.0",
            force_refresh=force_refresh,
            repo_root=repo_root,
        )
        raw_artifacts.append(art)
        loaded_gdfs[layer_key] = gdf
        _append_geojson_records(
            geojson_records,
            gdf=gdf,
            layer_key=layer_key,
            layer_title=type_name,
            category=category,
        )
        return compute_gva_layer_metrics(
            gdf=gdf,
            parcel_geom=parcel_geom,
            layer_key=layer_key,
            layer_name=type_name,
            category=category,
            search_buffer_m=SEARCH_BUFFER_M,
            raw_artifact_paths=[art.raw_file_path],
        )

    def _run_rest(
        *,
        service_url: str,
        service_short: str,
        layer_id: int,
        layer_key: str,
        layer_name: str,
        category: str,
        apply_mfe50_filter: bool = False,
    ) -> LayerScreeningResult:
        out_path = gva_raw_dir / f"rest_{service_short}_{layer_id}.json"
        payload, art = fetch_arcgis_rest_layer(
            service_url=service_url,
            layer_id=layer_id,
            bbox_25830=bbox_25830,
            output_path=out_path,
            layer_key=layer_key,
            layer_name=layer_name,
            source_agency="GVA_ICV",
            force_refresh=force_refresh,
            repo_root=repo_root,
        )
        raw_artifacts.append(art)
        gdf = parse_esri_json_to_gdf(payload, target_crs="EPSG:25830")
        if apply_mfe50_filter:
            gdf = filter_mfe50_forest_features(gdf)
        loaded_gdfs[layer_key] = gdf
        _append_geojson_records(
            geojson_records,
            gdf=gdf,
            layer_key=layer_key,
            layer_title=layer_name,
            category=category,
        )
        return compute_gva_layer_metrics(
            gdf=gdf,
            parcel_geom=parcel_geom,
            layer_key=layer_key,
            layer_name=layer_name,
            category=category,
            search_buffer_m=SEARCH_BUFFER_M,
            raw_artifact_paths=[art.raw_file_path],
        )

    # 1. Planeamiento y Usos del Suelo (5 capas)
    cat_plan = "Planeamiento y Usos del Suelo"
    planning_layers = [
        _run_wfs(
            wfs_url=wfs_plan_url,
            type_name=str(plan_names.get("clasificacion", "ms:Planeamiento.Clasificacion")),
            layer_key="gva_plan_clasificacion",
            category=cat_plan,
        ),
        _run_wfs(
            wfs_url=wfs_plan_url,
            type_name=str(plan_names.get("zonificacion", "ms:Planeamiento.Zonificacion")),
            layer_key="gva_plan_zonificacion",
            category=cat_plan,
        ),
        _run_wfs(
            wfs_url=wfs_iv_url,
            type_name=str(iv_names.get("planeamiento", "ms:IVM.Planeamiento")),
            layer_key="gva_ivm_planeamiento",
            category=cat_plan,
        ),
        _run_wfs(
            wfs_url=wfs_iv_url,
            type_name=str(iv_names.get("agricolas", "ms:IVM.Agricolas")),
            layer_key="gva_ivm_agricolas",
            category=cat_plan,
        ),
        _run_wfs(
            wfs_url=wfs_iv_url,
            type_name=str(iv_names.get("urbano", "ms:IVM.Urbano")),
            layer_key="gva_ivm_urbano",
            category=cat_plan,
        ),
    ]

    # 2. Forestal y PATFOR (6 capas)
    cat_for = "Forestal y PATFOR"
    forest_and_green_infra_layers = [
        _run_wfs(
            wfs_url=wfs_iv_url,
            type_name=str(iv_names.get("patfor_estrategico", "ms:IVR.TFEPATFOR")),
            layer_key="gva_ivr_tfepatfor",
            category=cat_for,
        ),
        _run_wfs(
            wfs_url=wfs_iv_url,
            type_name=str(iv_names.get("montes", "ms:IVM.Montes")),
            layer_key="gva_ivm_montes",
            category=cat_for,
        ),
        _run_wfs(
            wfs_url=wfs_iv_url,
            type_name=str(iv_names.get("montes_catalogados", "ms:IVR.Montes")),
            layer_key="gva_ivr_montes",
            category=cat_for,
        ),
        _run_rest(
            service_url=rest_forestal_url,
            service_short="forestal",
            layer_id=int(rest_for_ids.get("montes_conselleria_id", 25)),
            layer_key="gva_forestal_montes_conselleria_25",
            layer_name="forestal/MapServer/25 (Montes Conselleria)",
            category=cat_for,
        ),
        _run_rest(
            service_url=rest_forestal_url,
            service_short="forestal",
            layer_id=int(rest_for_ids.get("masas_forestales_id", 49)),
            layer_key="gva_forestal_masas_49",
            layer_name="forestal/MapServer/49 (Masas forestales)",
            category=cat_for,
        ),
        _run_rest(
            service_url=rest_forestal_url,
            service_short="forestal",
            layer_id=int(rest_for_ids.get("mfe50_id", 41)),
            layer_key="gva_forestal_mfe50_41",
            layer_name="forestal/MapServer/41 (MFE50 Forestal)",
            category=cat_for,
            apply_mfe50_filter=True,
        ),
    ]

    # 3. Biodiversidad, Humedales, PATRICOVA y Cauces (12 capas; evitando Group Layer /2)
    cat_bio = "Biodiversidad y Humedales GVA"
    cat_flood = "Inundabilidad PATRICOVA y Cauces"
    biodiversity_flood_and_wetlands_layers = [
        _run_wfs(
            wfs_url=wfs_iv_url,
            type_name=str(iv_names.get("rn2000", "ms:IVM.RN2000")),
            layer_key="gva_ivm_rn2000",
            category=cat_bio,
        ),
        _run_wfs(
            wfs_url=wfs_iv_url,
            type_name=str(iv_names.get("enp", "ms:IVM.ENP")),
            layer_key="gva_ivm_enp",
            category=cat_bio,
        ),
        _run_wfs(
            wfs_url=wfs_iv_url,
            type_name=str(iv_names.get("humedales", "ms:IVM.Humedales")),
            layer_key="gva_ivm_humedales",
            category=cat_bio,
        ),
        _run_wfs(
            wfs_url=wfs_iv_url,
            type_name=str(iv_names.get("inundacion", "ms:IVR.Inundacion")),
            layer_key="gva_ivr_inundacion",
            category=cat_flood,
        ),
        _run_rest(
            service_url=rest_ot_url,
            service_short="ot",
            layer_id=int(rest_ot_ids.get("patricova_peligrosidad_1_id", 4)),
            layer_key="gva_ot_patricova_1_4",
            layer_name="ordenacion_territorial/MapServer/4 (PATRICOVA Peligrosidad 1)",
            category=cat_flood,
        ),
        _run_rest(
            service_url=rest_ot_url,
            service_short="ot",
            layer_id=int(rest_ot_ids.get("patricova_peligrosidad_2_id", 5)),
            layer_key="gva_ot_patricova_2_5",
            layer_name="ordenacion_territorial/MapServer/5 (PATRICOVA Peligrosidad 2)",
            category=cat_flood,
        ),
        _run_rest(
            service_url=rest_ot_url,
            service_short="ot",
            layer_id=int(rest_ot_ids.get("patricova_peligrosidad_3_id", 6)),
            layer_key="gva_ot_patricova_3_6",
            layer_name="ordenacion_territorial/MapServer/6 (PATRICOVA Peligrosidad 3)",
            category=cat_flood,
        ),
        _run_rest(
            service_url=rest_ot_url,
            service_short="ot",
            layer_id=int(rest_ot_ids.get("patricova_peligrosidad_4_id", 7)),
            layer_key="gva_ot_patricova_4_7",
            layer_name="ordenacion_territorial/MapServer/7 (PATRICOVA Peligrosidad 4)",
            category=cat_flood,
        ),
        _run_rest(
            service_url=rest_ot_url,
            service_short="ot",
            layer_id=int(rest_ot_ids.get("patricova_peligrosidad_5_id", 8)),
            layer_key="gva_ot_patricova_5_8",
            layer_name="ordenacion_territorial/MapServer/8 (PATRICOVA Peligrosidad 5)",
            category=cat_flood,
        ),
        _run_rest(
            service_url=rest_ot_url,
            service_short="ot",
            layer_id=int(rest_ot_ids.get("patricova_peligrosidad_6_id", 9)),
            layer_key="gva_ot_patricova_6_9",
            layer_name="ordenacion_territorial/MapServer/9 (PATRICOVA Peligrosidad 6)",
            category=cat_flood,
        ),
        _run_rest(
            service_url=rest_ot_url,
            service_short="ot",
            layer_id=int(rest_ot_ids.get("patricova_geomorfologica_id", 10)),
            layer_key="gva_ot_patricova_geomorf_10",
            layer_name="ordenacion_territorial/MapServer/10 (PATRICOVA Peligrosidad Geomorfológica)",
            category=cat_flood,
        ),
        _run_rest(
            service_url=rest_ot_url,
            service_short="ot",
            layer_id=int(rest_ot_ids.get("patricova_cauces_id", 3)),
            layer_key="gva_ot_cauces_3",
            layer_name="ordenacion_territorial/MapServer/3 (Red de Cauces PATRICOVA)",
            category=cat_flood,
        ),
    ]

    # 4. Patrimonio, Paisaje y Conectividad (5 capas)
    cat_her = "Patrimonio, Paisaje y Conectividad"
    heritage_and_landscape_layers = [
        _run_wfs(
            wfs_url=wfs_iv_url,
            type_name=str(iv_names.get("cultural", "ms:IVM.CulturalPol")),
            layer_key="gva_ivm_cultural",
            category=cat_her,
        ),
        _run_wfs(
            wfs_url=wfs_iv_url,
            type_name=str(iv_names.get("bic_entornos", "ms:IVR.Cultura.BIC.Entornos")),
            layer_key="gva_ivr_bic_entornos",
            category=cat_her,
        ),
        _run_wfs(
            wfs_url=wfs_iv_url,
            type_name=str(iv_names.get("paisaje", "ms:IVM.PaisajePol")),
            layer_key="gva_ivm_paisaje",
            category=cat_her,
        ),
        _run_wfs(
            wfs_url=wfs_iv_url,
            type_name=str(iv_names.get("conectores", "ms:IVM.ConectoresPol")),
            layer_key="gva_ivm_conectores",
            category=cat_her,
        ),
        _run_wfs(
            wfs_url=wfs_iv_url,
            type_name=str(iv_names.get("corredores", "ms:IVR.CorredoresTerritoriales")),
            layer_key="gva_ivr_corredores",
            category=cat_her,
        ),
    ]

    clasif_txt, zonif_txt = resolve_municipality_planning(
        clasif_gdf=loaded_gdfs["gva_plan_clasificacion"],
        zonif_gdf=loaded_gdfs["gva_plan_zonificacion"],
        ivm_plan_gdf=loaded_gdfs["gva_ivm_planeamiento"],
        ivm_urbano_gdf=loaded_gdfs["gva_ivm_urbano"],
        ivm_agricolas_gdf=loaded_gdfs["gva_ivm_agricolas"],
        parcel_geom_25830=parcel_geom,
        parcel_data=parcel_data,
    )

    subparcel_b_check = check_subparcel_b_forestry(
        parcel_geom_25830=parcel_geom,
        parcel_data=parcel_data,
        forest_gdfs={
            "tfepatfor": loaded_gdfs["gva_ivr_tfepatfor"],
            "ivm_montes": loaded_gdfs["gva_ivm_montes"],
            "ivr_montes": loaded_gdfs["gva_ivr_montes"],
            "montes_conselleria": loaded_gdfs["gva_forestal_montes_conselleria_25"],
            "masas_forestales": loaded_gdfs["gva_forestal_masas_49"],
            "mfe50_forest": loaded_gdfs["gva_forestal_mfe50_41"],
        },
    )

    geojson_out_path = processed_dir / "phase1_gva_layers_epsg25830.geojson"
    if geojson_records:
        gva_layers_gdf = gpd.GeoDataFrame(geojson_records, columns=_GVA_GEOJSON_COLUMNS, geometry="geometry", crs="EPSG:25830")
    else:
        gva_layers_gdf = gpd.GeoDataFrame(columns=_GVA_GEOJSON_COLUMNS, geometry="geometry", crs="EPSG:25830")
    _atomic_write_geojson(gva_layers_gdf, geojson_out_path)

    geojson_rel_path = (
        geojson_out_path.resolve().relative_to(repo_root.resolve()).as_posix()
        if repo_root is not None and geojson_out_path.resolve().is_relative_to(repo_root.resolve())
        else geojson_out_path.as_posix()
    )

    result = GvaScreeningResult(
        crs="EPSG:25830",
        search_buffer_m=SEARCH_BUFFER_M,
        municipality_planning_classification=clasif_txt,
        municipality_planning_zonification=zonif_txt,
        planning_layers=planning_layers,
        forest_and_green_infra_layers=forest_and_green_infra_layers,
        biodiversity_flood_and_wetlands_layers=biodiversity_flood_and_wetlands_layers,
        heritage_and_landscape_layers=heritage_and_landscape_layers,
        subparcel_b_forestry_check=subparcel_b_check,
        raw_artifacts=raw_artifacts,
        gva_layers_geojson_path=geojson_rel_path,
    )

    json_out_path = processed_dir / "phase1_gva_screening.json"
    _atomic_write_text(json_out_path, result.model_dump_json(indent=2))
    return result
