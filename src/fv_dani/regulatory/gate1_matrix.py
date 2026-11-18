"""Evaluación normativa (EIA + CV), unión geométrica de exclusiones sin doble conteo y Matriz Gate 1 (RF-013)."""

from __future__ import annotations

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import tempfile
import unicodedata
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Set, Tuple

import geopandas as gpd
import pandas as pd
from shapely import make_valid
from shapely.geometry import GeometryCollection, MultiPolygon, Polygon
from shapely.geometry.base import BaseGeometry
from shapely.ops import unary_union

from fv_dani.regulatory.ogc_clients import compute_sha256
from fv_dani.schemas import (
    CadastralParcelData,
    EiaAssessment,
    EiaCategory,
    Gate1Assessment,
    Gate1CriterionEvaluation,
    GateVerdict,
    GvaScreeningResult,
    LayerScreeningResult,
    Phase0Summary,
    Phase1Summary,
    RawLayerArtifact,
    RestrictionSeverity,
    StateScreeningResult,
    ValencianRegulatoryAssessment,
)


EXCLUSION_ZONES_COLUMNS: List[str] = [
    "layer_key",
    "layer_title",
    "source_provider",
    "category",
    "area_m2",
    "area_ha",
    "geometry",
]

NET_BUILDABLE_COLUMNS: List[str] = [
    "zone_id",
    "area_m2",
    "area_ha",
    "pct_of_parcel",
    "geometry",
]

_FOREST_LAYER_KEYS: Set[str] = {
    "propiedad_montes",
    "mfe25_uso",
    "gva_ivr_tfepatfor",
    "gva_ivm_montes",
    "gva_ivr_montes",
    "gva_forestal_montes_conselleria_25",
    "gva_forestal_masas_49",
    "gva_forestal_mfe50_41",
}

_BINDING_BIODIVERSITY_LAYER_KEYS: Set[str] = {
    "red_natura_2000",
    "enp",
    "gva_ivm_rn2000",
    "gva_ivm_enp",
    "gva_ivm_humedales",
}

_HARD_HYDROLOGY_LAYER_KEYS: Set[str] = {
    "dph_deslindado",
    "dph_estimado",
    "snczi_zfp",
    "snczi_q10",
    "gva_ot_patricova_1_4",
    "gva_ot_patricova_2_5",
    "gva_ivr_inundacion",
}

_CONDITIONAL_FLOOD_LAYER_KEYS: Set[str] = {
    "snczi_q100",
    "snczi_q500",
    "rios_mdt100",
    "gva_ivr_inundacion",
    "gva_ot_patricova_3_6",
    "gva_ot_patricova_4_7",
    "gva_ot_patricova_5_8",
    "gva_ot_patricova_6_9",
    "gva_ot_patricova_geomorf_10",
    "gva_ot_cauces_3",
}

_POLICE_ZONE_WATERCOURSE_KEYS: Set[str] = {
    "dph_deslindado",
    "dph_estimado",
    "rios_mdt100",
    "gva_ot_cauces_3",
}

_INCOMPATIBLE_PLANNING_LAYER_KEYS: Set[str] = {
    "gva_plan_clasificacion",
    "gva_plan_zonificacion",
    "gva_ivm_urbano",
}

_AREA_EPSILON_M2 = 1e-6


def _strip_accents_lower(value: Any) -> str:
    if value is None:
        return ""
    text = str(value).strip()
    if not text or text.lower() == "nan":
        return ""
    norm = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in norm if not unicodedata.combining(ch)).lower().strip()


def _repair_valid_geom(geom: Optional[BaseGeometry]) -> Optional[BaseGeometry]:
    if geom is None or geom.is_empty:
        return None
    if not geom.is_valid:
        geom = make_valid(geom)
    return None if geom is None or geom.is_empty else geom


def _extract_polygonal_geometry(geom: Optional[BaseGeometry]) -> Optional[BaseGeometry]:
    """Extrae únicamente componentes de dimensión 2 (Polygon/MultiPolygon) con área > _AREA_EPSILON_M2."""
    fixed = _repair_valid_geom(geom)
    if fixed is None:
        return None
    if isinstance(fixed, Polygon):
        return fixed if fixed.area > _AREA_EPSILON_M2 else None
    if isinstance(fixed, MultiPolygon):
        polys = [p for p in fixed.geoms if not p.is_empty and p.area > _AREA_EPSILON_M2]
        if not polys:
            return None
        return polys[0] if len(polys) == 1 else MultiPolygon(polys)
    if isinstance(fixed, GeometryCollection):
        polys: List[Polygon] = []
        for sub in fixed.geoms:
            extracted = _extract_polygonal_geometry(sub)
            if isinstance(extracted, Polygon):
                polys.append(extracted)
            elif isinstance(extracted, MultiPolygon):
                polys.extend(list(extracted.geoms))
        if not polys:
            return None
        return polys[0] if len(polys) == 1 else MultiPolygon(polys)
    return None


def _split_polygons(geom: Optional[BaseGeometry]) -> List[Polygon]:
    poly_geom = _extract_polygonal_geometry(geom)
    if poly_geom is None:
        return []
    if isinstance(poly_geom, Polygon):
        return [poly_geom]
    if isinstance(poly_geom, MultiPolygon):
        return [p for p in poly_geom.geoms if not p.is_empty and p.area > _AREA_EPSILON_M2]
    return []


def _ensure_epsg25830_gdf(gdf: Optional[gpd.GeoDataFrame]) -> gpd.GeoDataFrame:
    if gdf is None or len(gdf) == 0:
        return gpd.GeoDataFrame(geometry=[], crs="EPSG:25830")
    work = gdf.copy()
    if work.crs is None:
        work = work.set_crs("EPSG:25830")
    elif str(work.crs).upper() != "EPSG:25830":
        work = work.to_crs("EPSG:25830")
    valid_mask = work.geometry.notna() & (~work.geometry.is_empty)
    work = work.loc[valid_mask].copy()
    if len(work) == 0:
        return gpd.GeoDataFrame(geometry=[], crs="EPSG:25830")
    return work.reset_index(drop=True)


def _atomic_write_text(output_path: Path, text: str) -> None:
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


def _atomic_write_geojson_25830(
    gdf: gpd.GeoDataFrame,
    output_path: Path,
    required_columns: List[str],
) -> None:
    """Exporta GeoJSON en EPSG:25830 de forma atómica preservando CRS explícito incluso vacío."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    if len(gdf) == 0:
        empty_payload = {
            "type": "FeatureCollection",
            "name": output_path.stem,
            "crs": {"type": "name", "properties": {"name": "urn:ogc:def:crs:EPSG::25830"}},
            "features": [],
        }
        _atomic_write_text(output_path, json.dumps(empty_payload, ensure_ascii=False, indent=2))
        return

    export_gdf = gdf[required_columns].copy()
    if export_gdf.crs is None:
        export_gdf = export_gdf.set_crs("EPSG:25830")
    elif str(export_gdf.crs).upper() != "EPSG:25830":
        export_gdf = export_gdf.to_crs("EPSG:25830")

    tmp_path: Optional[Path] = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=output_path.parent,
            prefix=f".{output_path.name}.",
            suffix=".tmp.geojson",
            delete=False,
        ) as tmp_fh:
            tmp_path = Path(tmp_fh.name)
        export_gdf.to_file(tmp_path, driver="GeoJSON")
        os.replace(tmp_path, output_path)
    except Exception:
        if tmp_path is not None and tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise


def _severity_str(val: Any) -> str:
    if isinstance(val, RestrictionSeverity):
        return val.value
    return str(getattr(val, "value", val)).strip().upper()


def _is_planning_attr_incompatible(attrs: Mapping[str, Any]) -> bool:
    clas = _strip_accents_lower(attrs.get("clas_suelo"))
    zon = _strip_accents_lower(attrs.get("zon_suelo"))
    desc = _strip_accents_lower(attrs.get("descripcio") or attrs.get("descripcion"))
    info = _strip_accents_lower(attrs.get("info_adici") or attrs.get("infoadicio"))

    if clas in ("su", "suz", "snu-p", "snup") or clas.startswith(("su-", "suz-", "snu-p", "urb")):
        return True
    if "urbano" in desc or "urbanizable" in desc or "protegida" in desc or "proteccion" in info:
        return True
    if zon.startswith(("zrp-", "zru-")):
        return True
    return False


def evaluate_eia_thresholds(
    gross_parcel_area_ha: float,
    net_free_area_ha: float,
    rn2000_or_enp_direct_overlap: bool = False,
    worst_gray_index: Optional[int] = None,
) -> EiaAssessment:
    """Evalúa el encuadre estatal de Evaluación de Impacto Ambiental (Ley 21/2013 + RD 445/2023)."""
    if gross_parcel_area_ha <= 0.0:
        raise ValueError("gross_parcel_area_ha debe ser estrictamente positivo.")

    annex_iii_triggered = worst_gray_index in (0, 1, 2)

    if gross_parcel_area_ha > 100.0:
        category = EiaCategory.ORDINARIA_ANEXO_I
        base_reason = (
            f"La superficie bruta ({gross_parcel_area_ha:.4f} ha) supera el umbral de 100 ha del Anexo I "
            "de la Ley 21/2013 (modificada por RD 445/2023): sujeta a EIA Ordinaria."
        )
    elif gross_parcel_area_ha > 5.0 or rn2000_or_enp_direct_overlap:
        category = EiaCategory.SIMPLIFICADA_ANEXO_II
        triggers = []
        if gross_parcel_area_ha > 5.0:
            triggers.append(f"superficie > 5 ha ({gross_parcel_area_ha:.4f} ha)")
        if rn2000_or_enp_direct_overlap:
            triggers.append("solape directo con Red Natura 2000 o Espacio Natural Protegido")
        base_reason = (
            f"Encuadrada en EIA Simplificada (Anexo II de la Ley 21/2013 + RD 445/2023) por: "
            f"{' y '.join(triggers)}."
        )
    else:
        category = EiaCategory.EXENTA_UMBRAL_ESTATAL
        base_reason = (
            f"Por superficie bruta ({gross_parcel_area_ha:.4f} ha <= 5,0 ha; neta libre: {net_free_area_ha:.4f} ha) "
            "y ausencia de solape directo con Red Natura 2000 / ENP, resulta exenta de EIA reglada por umbral "
            "estatal bajo el Anexo I/II de la Ley 21/2013 modificada por RD 445/2023."
        )

    if annex_iii_triggered:
        sens_note = (
            f" No obstante, se activa la alerta discrecional del Anexo III (sensibilidad MITECO "
            f"GRAY_INDEX={worst_gray_index} Alta/Muy alta/Máxima), por lo que el órgano ambiental "
            "autonómico/estatal puede requerir evaluación simplificada o informe de repercusiones."
        )
    elif worst_gray_index is None:
        sens_note = (
            " Sensibilidad WMS MITECO sin dato (NODATA): mantener cautela en evaluación ambiental "
            "bajo los criterios del Anexo III."
        )
    else:
        sens_note = (
            f" Sensibilidad WMS MITECO favorable (GRAY_INDEX={worst_gray_index}), sin activación "
            "de alerta de sensibilidad extrema del Anexo III."
        )

    return EiaAssessment(
        gross_parcel_area_ha=round(float(gross_parcel_area_ha), 6),
        net_free_area_ha=round(float(net_free_area_ha), 6),
        eia_category=category,
        rn2000_or_enp_direct_overlap=rn2000_or_enp_direct_overlap,
        annex_iii_sensitivity_triggered=annex_iii_triggered,
        justification=base_reason + sens_note,
    )


def compute_exclusion_union_and_net_area(
    parcel_geom_25830: BaseGeometry,
    candidate_layers_gdf: gpd.GeoDataFrame,
) -> Tuple[gpd.GeoDataFrame, gpd.GeoDataFrame, float, float]:
    """Recorta exclusiones duras poligonales (area > 0), aplica unary_union sin doble conteo y calcula área libre."""
    parcel_poly = _extract_polygonal_geometry(parcel_geom_25830)
    if parcel_poly is None or parcel_poly.area <= 0.0:
        raise ValueError("parcel_geom_25830 debe ser una geometría poligonal válida con área > 0 en EPSG:25830.")

    parcel_area_m2 = round(float(parcel_poly.area), 2)
    work = _ensure_epsg25830_gdf(candidate_layers_gdf)

    has_severity_col = "restriction_severity" in work.columns
    clipped_records: List[Dict[str, Any]] = []
    clipped_polys: List[BaseGeometry] = []

    if len(work) > 0:
        for idx, row in work.iterrows():
            if has_severity_col and _severity_str(row["restriction_severity"]) != RestrictionSeverity.HARD_EXCLUSION.value:
                continue

            geom_poly = _extract_polygonal_geometry(row.geometry)
            if geom_poly is None:
                continue
            if geom_poly.touches(parcel_poly):
                continue

            inter_poly = _extract_polygonal_geometry(geom_poly.intersection(parcel_poly))
            if inter_poly is None or inter_poly.area <= _AREA_EPSILON_M2:
                continue

            area_raw = float(inter_poly.area)
            area_m2 = round(area_raw, 2) if area_raw >= 0.01 else round(area_raw, 4)
            area_ha = round(area_raw / 10000.0, 6)

            layer_key = str(row.get("layer_key") or f"exclusion_{idx}")
            layer_title = str(row.get("layer_title") or layer_key)
            source_provider = str(row.get("source_provider") or "UNKNOWN")
            category = str(row.get("category") or "Exclusión")

            clipped_polys.append(inter_poly)
            clipped_records.append(
                {
                    "layer_key": layer_key,
                    "layer_title": layer_title,
                    "source_provider": source_provider,
                    "category": category,
                    "area_m2": area_m2,
                    "area_ha": area_ha,
                    "geometry": inter_poly,
                }
            )

    if clipped_records:
        exclusion_zones_gdf = gpd.GeoDataFrame(
            clipped_records,
            columns=EXCLUSION_ZONES_COLUMNS,
            geometry="geometry",
            crs="EPSG:25830",
        )
        union_raw = _extract_polygonal_geometry(unary_union(clipped_polys))
        if union_raw is not None:
            union_clipped = _extract_polygonal_geometry(union_raw.intersection(parcel_poly))
        else:
            union_clipped = None
    else:
        exclusion_zones_gdf = gpd.GeoDataFrame(
            columns=EXCLUSION_ZONES_COLUMNS,
            geometry="geometry",
            crs="EPSG:25830",
        )
        union_clipped = None

    if union_clipped is None:
        hard_exclusion_area_m2 = 0.0
        net_geom_raw: Optional[BaseGeometry] = parcel_poly
    else:
        hard_exclusion_area_m2 = min(round(float(union_clipped.area), 2), parcel_area_m2)
        net_geom_raw = parcel_poly.difference(union_clipped)

    net_parts = _split_polygons(net_geom_raw)
    net_parts.sort(key=lambda p: p.area, reverse=True)

    if net_parts:
        net_records: List[Dict[str, Any]] = []
        raw_net_total = 0.0
        for idx, poly_part in enumerate(net_parts, start=1):
            part_area_raw = float(poly_part.area)
            raw_net_total += part_area_raw
            part_area_m2 = round(part_area_raw, 2) if part_area_raw >= 0.01 else round(part_area_raw, 4)
            net_records.append(
                {
                    "zone_id": f"ZONA_LIBRE_{idx:02d}",
                    "area_m2": part_area_m2,
                    "area_ha": round(part_area_raw / 10000.0, 6),
                    "pct_of_parcel": round(min(100.0, (part_area_raw / float(parcel_poly.area)) * 100.0), 2),
                    "geometry": poly_part,
                }
            )
        net_buildable_gdf = gpd.GeoDataFrame(
            net_records,
            columns=NET_BUILDABLE_COLUMNS,
            geometry="geometry",
            crs="EPSG:25830",
        )
        net_free_area_m2 = min(round(raw_net_total, 2), parcel_area_m2)
    else:
        net_buildable_gdf = gpd.GeoDataFrame(
            columns=NET_BUILDABLE_COLUMNS,
            geometry="geometry",
            crs="EPSG:25830",
        )
        net_free_area_m2 = 0.0
        if union_clipped is not None:
            hard_exclusion_area_m2 = parcel_area_m2

    return exclusion_zones_gdf, net_buildable_gdf, hard_exclusion_area_m2, net_free_area_m2


def _index_layers(
    state_screening: StateScreeningResult,
    gva_screening: GvaScreeningResult,
) -> Dict[str, LayerScreeningResult]:
    layers: Dict[str, LayerScreeningResult] = {}
    for grp in (
        state_screening.sensitivity_indicator_layers,
        state_screening.biodiversity_and_forest_layers,
        state_screening.hydrology_layers,
        state_screening.drove_road_layers,
        gva_screening.planning_layers,
        gva_screening.forest_and_green_infra_layers,
        gva_screening.biodiversity_flood_and_wetlands_layers,
        gva_screening.heritage_and_landscape_layers,
    ):
        for layer in grp:
            layers[layer.layer_key] = layer
    return layers


def _union_area_for_layer_keys(
    parcel_geom_25830: BaseGeometry,
    layers_gdf: Optional[gpd.GeoDataFrame],
    layer_keys: Set[str],
    *,
    require_hard_severity: bool = False,
) -> float:
    """Calcula el área de unión geométrica dentro de la parcela para un subconjunto de capas."""
    parcel_poly = _extract_polygonal_geometry(parcel_geom_25830)
    if parcel_poly is None or layers_gdf is None or len(layers_gdf) == 0:
        return 0.0

    work = _ensure_epsg25830_gdf(layers_gdf)
    if "layer_key" not in work.columns:
        return 0.0

    polys: List[BaseGeometry] = []
    for _, row in work.iterrows():
        if str(row.get("layer_key") or "") not in layer_keys:
            continue
        if require_hard_severity and "restriction_severity" in work.columns:
            if _severity_str(row["restriction_severity"]) != RestrictionSeverity.HARD_EXCLUSION.value:
                continue
        geom_poly = _extract_polygonal_geometry(row.geometry)
        if geom_poly is None or geom_poly.touches(parcel_poly):
            continue
        clipped = _extract_polygonal_geometry(geom_poly.intersection(parcel_poly))
        if clipped is not None and clipped.area > _AREA_EPSILON_M2:
            polys.append(clipped)

    if not polys:
        return 0.0
    union_poly = _extract_polygonal_geometry(unary_union(polys))
    if union_poly is None:
        return 0.0
    return min(round(float(union_poly.area), 2), round(float(parcel_poly.area), 2))


def _min_distance(values: Iterable[Optional[float]]) -> Optional[float]:
    valid = [float(v) for v in values if v is not None]
    return min(valid) if valid else None


def _estimate_incompatible_planning_m2(
    layers: Mapping[str, LayerScreeningResult],
    parcel_area_m2: float,
) -> float:
    plan_areas: List[float] = []
    for key in ("gva_plan_clasificacion", "gva_plan_zonificacion"):
        layer = layers.get(key)
        if layer is None or not layer.intersects:
            continue
        if layer.intersecting_attributes:
            incompat_sum = sum(
                float(attr.get("overlap_area_m2") or 0.0)
                for attr in layer.intersecting_attributes
                if _is_planning_attr_incompatible(attr)
            )
            if incompat_sum > 0.0:
                plan_areas.append(incompat_sum)
            elif layer.restriction_severity == RestrictionSeverity.HARD_EXCLUSION and all(
                not any(k in attr for k in ("clas_suelo", "zon_suelo", "descripcio"))
                for attr in layer.intersecting_attributes
            ):
                plan_areas.append(layer.affected_area_m2)
        elif layer.restriction_severity == RestrictionSeverity.HARD_EXCLUSION:
            plan_areas.append(layer.affected_area_m2)

    ivm_urbano = layers.get("gva_ivm_urbano")
    urb_m2 = ivm_urbano.affected_area_m2 if (ivm_urbano is not None and ivm_urbano.intersects) else 0.0
    return min(parcel_area_m2, max([urb_m2, *plan_areas], default=0.0))


def _has_high_hazard_inundacion(layer: Optional[LayerScreeningResult]) -> bool:
    if layer is None or not layer.intersects:
        return False
    if layer.restriction_severity == RestrictionSeverity.HARD_EXCLUSION:
        return True
    for attr in layer.intersecting_attributes:
        try:
            if attr.get("n_pelig") is not None and int(float(attr["n_pelig"])) in (1, 2):
                return True
        except (TypeError, ValueError):
            continue
    return False


def evaluate_gate1_matrix(
    *,
    parcel_data: CadastralParcelData,
    parcel_geometric_area_m2: float,
    hard_exclusion_area_m2: float,
    net_free_area_m2: float,
    state_screening: StateScreeningResult,
    gva_screening: GvaScreeningResult,
    combined_forest_union_area_m2: Optional[float] = None,
    combined_binding_biodiversity_area_m2: Optional[float] = None,
    combined_hard_hydrology_area_m2: Optional[float] = None,
    combined_drove_band_overlap_m2: Optional[float] = None,
    combined_incompatible_planning_area_m2: Optional[float] = None,
) -> Tuple[EiaAssessment, ValencianRegulatoryAssessment, Gate1Assessment]:
    """Evalúa de forma determinista los 8 criterios del Gate 1, el encuadre EIA y la normativa CV."""
    parcel_area_m2 = round(float(parcel_geometric_area_m2), 2)
    parcel_area_ha = round(parcel_area_m2 / 10000.0, 6)
    hard_m2 = min(round(float(hard_exclusion_area_m2), 2), parcel_area_m2)
    hard_ha = round(hard_m2 / 10000.0, 6)
    hard_pct = round(min(100.0, (hard_m2 / parcel_area_m2) * 100.0), 2)
    net_m2 = min(round(float(net_free_area_m2), 2), parcel_area_m2)
    net_ha = round(net_m2 / 10000.0, 6)
    net_pct = round(min(100.0, (net_m2 / parcel_area_m2) * 100.0), 2)

    layers = _index_layers(state_screening, gva_screening)
    sector_authorizations: List[str] = []
    conditions_for_phase2: List[str] = []

    # ------------------------------------------------------------------
    # Criterio 1: Biodiversidad y Espacios Protegidos
    # ------------------------------------------------------------------
    binding_bio_layers = [layers[k] for k in _BINDING_BIODIVERSITY_LAYER_KEYS if k in layers]
    rn2000_enp_direct_overlap = any(
        layers[k].intersects and layers[k].affected_area_m2 > 0.0
        for k in ("red_natura_2000", "enp", "gva_ivm_rn2000", "gva_ivm_enp")
        if k in layers
    )
    if combined_binding_biodiversity_area_m2 is not None:
        bio_hard_m2 = min(parcel_area_m2, round(float(combined_binding_biodiversity_area_m2), 2))
    else:
        bio_hard_m2 = min(
            parcel_area_m2,
            max((lyr.affected_area_m2 for lyr in binding_bio_layers if lyr.intersects), default=0.0),
        )
    bio_hard_pct = round((bio_hard_m2 / parcel_area_m2) * 100.0, 2)
    bio_min_dist = _min_distance(lyr.min_distance_m for lyr in binding_bio_layers)
    ibas_layer = layers.get("ibas")
    ibas_intersects = bool(ibas_layer and ibas_layer.intersects)

    if bio_hard_pct >= 80.0 or (bio_hard_m2 > 0.0 and parcel_area_m2 - bio_hard_m2 <= 0.0):
        c1_verdict = GateVerdict.NO_GO
        c1_just = (
            f"Solape severo ({bio_hard_m2:.2f} m² / {bio_hard_pct:.2f} %) con figuras vinculantes "
            "(Red Natura 2000 / ENP / Humedales), superando el umbral de exclusión >= 80 %."
        )
    elif bio_hard_m2 > 0.0 or (bio_min_dist is not None and bio_min_dist <= 500.0) or ibas_intersects:
        c1_verdict = GateVerdict.CONDICIONADO
        reasons_bio: List[str] = []
        if bio_hard_m2 > 0.0:
            reasons_bio.append(f"solape parcial ({bio_hard_m2:.2f} m² / {bio_hard_pct:.2f} %)")
        if bio_min_dist is not None and bio_min_dist <= 500.0:
            reasons_bio.append(f"proximidad de figura vinculante a {bio_min_dist:.2f} m (<= 500 m)")
        if ibas_intersects:
            reasons_bio.append(f"solape con IBAs ({ibas_layer.affected_area_m2:.2f} m²)")
        c1_just = (
            "Condicionado en Biodiversidad por " + "; ".join(reasons_bio) +
            ". Exige estudio de repercusiones indirectas sobre Red Natura 2000 / hábitats."
        )
        sector_authorizations.append(
            "Evaluación de repercusiones sobre Red Natura 2000 / Espacios Protegidos (Ley 42/2007 y órgano ambiental GVA)."
        )
        conditions_for_phase2.append(
            f"Criterio Biodiversidad: verificar afección indirecta a RN2000 (distancia {bio_min_dist:.2f} m)."
            if bio_min_dist is not None
            else "Criterio Biodiversidad: incorporar medidas preventivas por solape con IBA."
        )
    else:
        c1_verdict = GateVerdict.GO
        c1_just = (
            "Sin solape directo ni proximidad crítica (<= 500 m) con Red Natura 2000, ENP, Humedales ni IBAs."
        )

    c1_dist_txt = f"{bio_min_dist:.2f} m" if bio_min_dist is not None else "> 2.000 m"
    c1 = Gate1CriterionEvaluation(
        criterion_name="Biodiversidad y Espacios Protegidos",
        verdict=c1_verdict,
        measured_value=f"Solape vinculante: {bio_hard_m2:.2f} m² ({bio_hard_pct:.2f} %) | Dist. mín.: {c1_dist_txt}",
        threshold_or_legal_reference="Ley 42/2007 y Red Natura 2000 | NO_GO >= 80% | CONDICIONADO < 80% o <= 500 m / IBAs",
        justification=c1_just,
    )

    # ------------------------------------------------------------------
    # Criterio 2: Sensibilidad Ambiental MITECO (Orientativa)
    # ------------------------------------------------------------------
    sens = state_screening.miteco_sensitivity
    ea_excl_layer = layers.get("ea_excl_ftv")
    has_ea_excl = bool(
        (ea_excl_layer is not None and ea_excl_layer.intersects)
        or len(sens.exclusion_indicators_intersecting) > 0
    )
    worst_gray = sens.worst_gray_index

    if worst_gray is None:
        c2_verdict = GateVerdict.CONDICIONADO
        c2_just = "Muestreo WMS MITECO devolvió NODATA completo: se aplica dictamen preventivo CONDICIONADO."
    elif worst_gray == 0 and has_ea_excl:
        c2_verdict = GateVerdict.NO_GO
        c2_just = (
            f"Sensibilidad ambiental MITECO Máxima (GRAY_INDEX=0) coincidente con indicador WFS de exclusión "
            f"ea_indicador_excl_ftv ({', '.join(sens.exclusion_indicators_intersecting) or 'activo'})."
        )
    elif worst_gray == 0:
        c2_verdict = GateVerdict.CONDICIONADO
        c2_just = (
            "Sensibilidad ambiental MITECO Máxima (GRAY_INDEX=0) sin solape directo en ea_indicador_excl_ftv: "
            "condicionado a justificación ambiental reforzada."
        )
    elif worst_gray in (1, 2):
        c2_verdict = GateVerdict.CONDICIONADO
        c2_just = f"Sensibilidad ambiental MITECO {sens.worst_class_label} (GRAY_INDEX={worst_gray})."
    elif has_ea_excl:
        c2_verdict = GateVerdict.CONDICIONADO
        c2_just = (
            f"Índice WMS MITECO {sens.worst_class_label} (GRAY_INDEX={worst_gray}), pero intersecta con "
            f"ea_indicador_excl_ftv ({', '.join(sens.exclusion_indicators_intersecting)})."
        )
    else:
        c2_verdict = GateVerdict.GO
        c2_just = f"Sensibilidad ambiental MITECO favorable ({sens.worst_class_label}, GRAY_INDEX={worst_gray}) sin indicadores de exclusión."

    ea_excl_area = ea_excl_layer.affected_area_m2 if ea_excl_layer is not None else 0.0
    c2_measured = (
        f"Peor GRAY_INDEX: {worst_gray if worst_gray is not None else 'NODATA'} ({sens.worst_class_label}) | "
        f"ea_excl_ftv: {ea_excl_area:.2f} m²"
    )
    c2 = Gate1CriterionEvaluation(
        criterion_name="Sensibilidad Ambiental MITECO (Orientativa)",
        verdict=c2_verdict,
        measured_value=c2_measured,
        threshold_or_legal_reference="Zonificación Ambiental MITECO | GO: 3-4 sin ea_excl | CONDICIONADO: 1-2/NODATA/0 solo | NO_GO: 0 + ea_excl",
        justification=c2_just,
    )

    # ------------------------------------------------------------------
    # Criterio 3: Hidrología e Inundabilidad
    # ------------------------------------------------------------------
    hard_hydro_layers = [layers[k] for k in _HARD_HYDROLOGY_LAYER_KEYS if k in layers]
    if combined_hard_hydrology_area_m2 is not None:
        hydro_hard_m2 = min(parcel_area_m2, round(float(combined_hard_hydrology_area_m2), 2))
    else:
        inund_layer = layers.get("gva_ivr_inundacion")
        inund_hard_m2 = inund_layer.affected_area_m2 if _has_high_hazard_inundacion(inund_layer) else 0.0
        other_hard_hydro = [
            lyr.affected_area_m2
            for lyr in hard_hydro_layers
            if lyr.layer_key != "gva_ivr_inundacion" and lyr.intersects
        ]
        hydro_hard_m2 = min(parcel_area_m2, max([inund_hard_m2, *other_hard_hydro], default=0.0))

    hydro_hard_pct = round((hydro_hard_m2 / parcel_area_m2) * 100.0, 2)
    cond_flood_hit = any(
        layers[k].intersects
        for k in _CONDITIONAL_FLOOD_LAYER_KEYS
        if k in layers
    )
    police_min_dist = _min_distance(
        layers[k].min_distance_m for k in _POLICE_ZONE_WATERCOURSE_KEYS if k in layers
    )
    in_police_zone = police_min_dist is not None and police_min_dist <= 100.0

    if hydro_hard_pct >= 80.0 or (hydro_hard_m2 > 0.0 and parcel_area_m2 - hydro_hard_m2 <= 0.0):
        c3_verdict = GateVerdict.NO_GO
        c3_just = (
            f"Incompatibilidad hidrológica grave: DPH / ZFP / Q10 / PATRICOVA 1-2 cubre "
            f"{hydro_hard_m2:.2f} m² ({hydro_hard_pct:.2f} % >= 80 %)."
        )
    elif hydro_hard_m2 > 0.0 or cond_flood_hit or in_police_zone:
        c3_verdict = GateVerdict.CONDICIONADO
        hydro_reasons: List[str] = []
        if hydro_hard_m2 > 0.0:
            hydro_reasons.append(f"solape parcial duro ({hydro_hard_m2:.2f} m² / {hydro_hard_pct:.2f} %)")
        if cond_flood_hit:
            hydro_reasons.append("solape con lámina Q100/Q500, PATRICOVA 3-6/Geomorfológica o cauce")
        if in_police_zone:
            hydro_reasons.append(f"parcela en Zona de Policía hidráulica (<= 100 m; cauce/DPH a {police_min_dist:.2f} m)")
        c3_just = "Condicionado hidrológico por " + "; ".join(hydro_reasons) + "."
        sector_authorizations.append(
            "Autorización / informe del Organismo de Cuenca (Confederación Hidrográfica) por afección hidráulica o Zona de Policía."
        )
        conditions_for_phase2.append(
            "Criterio Hidrología: tramitar autorización de Confederación Hidrográfica y verificar cota de equipos."
        )
    else:
        c3_verdict = GateVerdict.GO
        c3_just = (
            "Sin solape con DPH, láminas SNCZI (ZFP/Q10/Q100/Q500) ni PATRICOVA 1-6/Geomorfológica; "
            f"cauce/DPH más próximo a {f'{police_min_dist:.2f} m' if police_min_dist is not None else '> 2.000 m'} (> 100 m)."
        )

    c3_dist_txt = f"{police_min_dist:.2f} m" if police_min_dist is not None else "> 2.000 m"
    c3 = Gate1CriterionEvaluation(
        criterion_name="Hidrología e Inundabilidad",
        verdict=c3_verdict,
        measured_value=f"Solape duro: {hydro_hard_m2:.2f} m² ({hydro_hard_pct:.2f} %) | Dist. cauce/DPH: {c3_dist_txt}",
        threshold_or_legal_reference="TRLA (DPH y Zona Policía <= 100 m), SNCZI y PATRICOVA | NO_GO >= 80% duro",
        justification=c3_just,
    )

    # ------------------------------------------------------------------
    # Criterio 4: Vías Pecuarias
    # ------------------------------------------------------------------
    drove_list = state_screening.drove_roads_detected
    if combined_drove_band_overlap_m2 is not None:
        drove_band_m2 = min(parcel_area_m2, round(float(combined_drove_band_overlap_m2), 2))
    else:
        drove_band_m2 = min(
            parcel_area_m2,
            round(sum(dr.band_affected_area_m2 for dr in drove_list), 2),
        )
    drove_band_pct = round((drove_band_m2 / parcel_area_m2) * 100.0, 2)
    min_band_dist = min((dr.distance_to_legal_band_m for dr in drove_list), default=None)
    official_vp_hit = any(dr.official_geom_intersects_parcel for dr in drove_list) or any(
        lyr.intersects for lyr in state_screening.drove_road_layers
    )

    if drove_band_pct >= 80.0 or (drove_band_m2 > 0.0 and parcel_area_m2 - drove_band_m2 <= 0.0):
        c4_verdict = GateVerdict.NO_GO
        c4_just = (
            f"Banda de protección legal de vías pecuarias cubre {drove_band_m2:.2f} m² "
            f"({drove_band_pct:.2f} % >= 80 %)."
        )
    elif drove_band_m2 > 0.0 or official_vp_hit or (min_band_dist is not None and min_band_dist < 5.0):
        c4_verdict = GateVerdict.CONDICIONADO
        c4_just = (
            f"Afección o proximidad crítica de vía pecuaria (solape banda: {drove_band_m2:.2f} m²; "
            f"distancia mínima a banda legal: {f'{min_band_dist:.2f} m' if min_band_dist is not None else '0.00 m'} < 5,0 m)."
        )
        sector_authorizations.append(
            "Autorización sectorial / deslinde de Vías Pecuarias ante Conselleria competente (Ley 3/2014 CV)."
        )
        conditions_for_phase2.append(
            "Criterio Vías Pecuarias: respetar servidumbre demanial y solicitar autorización de cruce/retranco."
        )
    else:
        c4_verdict = GateVerdict.GO
        if drove_list:
            benabal_note = (
                f"Cañada de Benabal verificada oficialmente (banda legal a {min_band_dist:.2f} m >= 5,0 m)."
                if state_screening.canada_de_benabal_verified
                else f"Vía pecuaria más próxima a {min_band_dist:.2f} m >= 5,0 m."
            )
            c4_just = (
                f"Sin solape con banda legal de vías pecuarias (0,00 m²; distancia mínima {min_band_dist:.2f} m >= 5,0 m). "
                f"{benabal_note} Nota para Fase 2: considerar las {len(drove_list)} vías pecuarias en < 2.000 m para logística y evacuación."
            )
            conditions_for_phase2.append(
                f"Seguimiento Fase 2 (Vías Pecuarias): mantener retranqueo de vallado/zanjas respecto a Cañada de Benabal (banda legal a {min_band_dist:.2f} m)."
            )
        else:
            c4_just = "Sin vías pecuarias detectadas en el radio de 2.000 m (0,00 m² de afección)."

    c4_dist_txt = f"{min_band_dist:.2f} m" if min_band_dist is not None else "> 2.000 m"
    c4 = Gate1CriterionEvaluation(
        criterion_name="Vías Pecuarias",
        verdict=c4_verdict,
        measured_value=f"Solape banda legal: {drove_band_m2:.2f} m² | Dist. banda mín.: {c4_dist_txt}",
        threshold_or_legal_reference="Ley 3/1995 y Ley 3/2014 CV | GO: 0 m² y >= 5,0 m | CONDICIONADO: > 0 m² o < 5,0 m | NO_GO >= 80%",
        justification=c4_just,
    )

    # ------------------------------------------------------------------
    # Criterio 5: Urbanismo y Planeamiento (Torás)
    # ------------------------------------------------------------------
    clasif_txt = gva_screening.municipality_planning_classification
    zonif_txt = gva_screening.municipality_planning_zonification
    plan_unavailable = (
        "NO_DISPONIBLE_EN_WFS_GVA" in clasif_txt.upper()
        or "NO_DISPONIBLE_EN_WFS_GVA" in zonif_txt.upper()
    )
    if combined_incompatible_planning_area_m2 is not None:
        incompat_plan_m2 = min(parcel_area_m2, round(float(combined_incompatible_planning_area_m2), 2))
    else:
        incompat_plan_m2 = round(_estimate_incompatible_planning_m2(layers, parcel_area_m2), 2)
    incompat_plan_pct = round((incompat_plan_m2 / parcel_area_m2) * 100.0, 2)

    if incompat_plan_pct >= 80.0 or (incompat_plan_m2 > 0.0 and parcel_area_m2 - incompat_plan_m2 <= 0.0):
        c5_verdict = GateVerdict.NO_GO
        c5_just = (
            f"Clasificación/zonificación urbanística incompatible (Urbano / Urbanizable / SNU Protegido) "
            f"cubre {incompat_plan_m2:.2f} m² ({incompat_plan_pct:.2f} % >= 80 %)."
        )
    elif incompat_plan_m2 > 0.0 or plan_unavailable:
        c5_verdict = GateVerdict.CONDICIONADO
        if plan_unavailable and incompat_plan_m2 == 0.0:
            c5_just = (
                "Planeamiento detallado no disponible en WFS GVA (NO_DISPONIBLE_EN_WFS_GVA); "
                "exige certificado/informe de compatibilidad urbanística del Ayuntamiento."
            )
        else:
            c5_just = (
                f"Solape parcial incompatible con planeamiento ({incompat_plan_m2:.2f} m² / {incompat_plan_pct:.2f} % < 80 %, "
                f"SNU-P protegido forestal/carreteras en Torás frente a resto SNU-C por ajuste de linde municipal). "
                "Exige informe de compatibilidad urbanística municipal y verificación bajo PGOU."
            )
        sector_authorizations.append(
            f"Informe de compatibilidad urbanística municipal ({parcel_data.municipality_name}) y tramitación territorial DL 14/2020 / Ley 6/2024."
        )
        conditions_for_phase2.append(
            f"Criterio Urbanismo: obtener certificado de compatibilidad urbanística en {parcel_data.municipality_name} para SNU-P/SNU-C."
        )
    else:
        c5_verdict = GateVerdict.GO
        c5_just = (
            "Suelo No Urbanizable Común (SNU-C) confirmado compatible en WFS Planeamiento GVA, "
            "sin afección por suelo urbano ni SNU protegido incompatible."
        )

    c5 = Gate1CriterionEvaluation(
        criterion_name="Urbanismo y Planeamiento (Torás)",
        verdict=c5_verdict,
        measured_value=f"Superficie incompatible (SNU-P/Urbano): {incompat_plan_m2:.2f} m² ({incompat_plan_pct:.2f} %)",
        threshold_or_legal_reference="LOTUP / PGOU Torás y DL 14/2020 + Ley 6/2024 | GO: SNU-C | CONDICIONADO < 80% o N/D | NO_GO >= 80%",
        justification=c5_just,
    )

    # ------------------------------------------------------------------
    # Criterio 6: Forestal, PATFOR y Subparcela b
    # ------------------------------------------------------------------
    montes_pub_layer = layers.get("propiedad_montes")
    mfe25_layer = layers.get("mfe25_uso")
    state_montes_m2 = round(montes_pub_layer.affected_area_m2, 2) if montes_pub_layer else 0.0
    state_mfe25_m2 = round(mfe25_layer.affected_area_m2, 2) if mfe25_layer else 0.0
    gva_forest_m2 = round(gva_screening.subparcel_b_forestry_check.union_gva_forest_inside_parcel_m2, 2)

    if combined_forest_union_area_m2 is not None:
        combined_forest_m2 = min(parcel_area_m2, round(float(combined_forest_union_area_m2), 2))
    else:
        combined_forest_m2 = min(parcel_area_m2, max(gva_forest_m2, state_montes_m2, state_mfe25_m2))

    combined_forest_pct = round((combined_forest_m2 / parcel_area_m2) * 100.0, 2)
    scale_warn = gva_screening.subparcel_b_forestry_check.scale_discrepancy_warning
    has_cadastral_forest = any(
        sp.crop_code.upper() == "MM"
        or "PINAR" in sp.crop_description.upper()
        or "FOREST" in sp.crop_description.upper()
        for sp in parcel_data.subparcels
    )
    cautionary_subparcel_b_m2 = (
        gva_screening.subparcel_b_forestry_check.cadastral_area_m2
        if scale_warn
        else 0.0
    )

    if combined_forest_pct >= 80.0 or (combined_forest_m2 > 0.0 and parcel_area_m2 - combined_forest_m2 <= 0.0):
        c6_verdict = GateVerdict.NO_GO
        c6_just = (
            f"La unión combinada de cartografía forestal oficial (Estatal MFE25/Montes Públicos + GVA IVM.Montes/MFE50/PATFOR) "
            f"cubre {combined_forest_m2:.2f} m² ({combined_forest_pct:.2f} % >= 80 %) de la parcela "
            f"[Montes Públicos: {state_montes_m2:.2f} m²; MFE25: {state_mfe25_m2:.2f} m²; Unión GVA: {gva_forest_m2:.2f} m²], "
            f"englobando la subparcela catastral 'b' (PINAR MADERABLE, {gva_screening.subparcel_b_forestry_check.cadastral_area_m2:.0f} m²). "
            "Incompatibilidad forestal severa bajo Ley 3/1993 Forestal CV y PATFOR (Decreto 58/2013)."
        )
        sector_authorizations.append(
            "Autorización excepcional de cambio de uso forestal / informe vinculante de Conselleria (Ley 3/1993 Forestal CV y PATFOR)."
        )
    elif combined_forest_m2 > 0.0 or scale_warn or has_cadastral_forest:
        c6_verdict = GateVerdict.CONDICIONADO
        if combined_forest_m2 > 0.0:
            c6_just = (
                f"Solape forestal oficial parcial ({combined_forest_m2:.2f} m² / {combined_forest_pct:.2f} % < 80 %) "
                f"[Montes Públicos: {state_montes_m2:.2f} m²; MFE25: {state_mfe25_m2:.2f} m²; Unión GVA: {gva_forest_m2:.2f} m²]. "
                "Requiere exclusión de rodal arbolado o autorización forestal expresa (Ley 3/1993 y PATFOR)."
            )
        else:
            c6_just = (
                f"Discrepancia de escala cartográfica (scale_discrepancy_warning=True): 0,00 m² en capas forestales oficiales, "
                f"pero el Catastro recoge {gva_screening.subparcel_b_forestry_check.cadastral_area_m2:.0f} m² en subparcela 'b' "
                "(MM — PINAR MADERABLE). Requiere deslinde/verificación forestal cautelar bajo Ley 3/1993."
            )
        sector_authorizations.append(
            "Informe / autorización forestal de la Conselleria competente bajo Ley 3/1993 Forestal CV y PATFOR (D 58/2013)."
        )
        conditions_for_phase2.append(
            "Criterio Forestal: retranquear/excluir superficie de pinar maderable o tramitar autorización forestal."
        )
    else:
        c6_verdict = GateVerdict.GO
        c6_just = "Sin afección por montes públicos, PATFOR, MFE25/MFE50 ni subparcela forestal catastral."

    c6 = Gate1CriterionEvaluation(
        criterion_name="Forestal, PATFOR y Subparcela b",
        verdict=c6_verdict,
        measured_value=(
            f"Unión forestal estatal+GVA: {combined_forest_m2:.2f} m² ({combined_forest_pct:.2f} %) | "
            f"MFE25: {state_mfe25_m2:.2f} m² | GVA: {gva_forest_m2:.2f} m²"
        ),
        threshold_or_legal_reference="Ley 43/2003, Ley 3/1993 Forestal CV y PATFOR (D 58/2013) | NO_GO >= 80%",
        justification=c6_just,
    )

    # ------------------------------------------------------------------
    # Criterio 7: Patrimonio Cultural, Paisaje y Conectividad
    # ------------------------------------------------------------------
    bic_layer = layers.get("gva_ivr_bic_entornos")
    cultural_layer = layers.get("gva_ivm_cultural")
    paisaje_layer = layers.get("gva_ivm_paisaje")
    conectores_layer = layers.get("gva_ivm_conectores")
    corredores_layer = layers.get("gva_ivr_corredores")

    bic_m2 = round(bic_layer.affected_area_m2, 2) if bic_layer else 0.0
    bic_pct = round((bic_m2 / parcel_area_m2) * 100.0, 2)
    other_her_hits = [
        lyr
        for lyr in (cultural_layer, paisaje_layer, conectores_layer, corredores_layer)
        if lyr is not None and lyr.intersects
    ]

    if bic_pct >= 80.0 or (bic_m2 > 0.0 and parcel_area_m2 - bic_m2 <= 0.0):
        c7_verdict = GateVerdict.NO_GO
        c7_just = f"BIC / Entorno de Protección BIC cubre {bic_m2:.2f} m² ({bic_pct:.2f} % >= 80 %)."
    elif bic_m2 > 0.0 or other_her_hits:
        c7_verdict = GateVerdict.CONDICIONADO
        hit_names = [lyr.layer_name for lyr in other_her_hits]
        if bic_m2 > 0.0:
            hit_names.insert(0, f"BIC/Entornos ({bic_m2:.2f} m²)")
        c7_just = "Solape parcial con Patrimonio / Paisaje / Conectividad: " + ", ".join(hit_names) + "."
        sector_authorizations.append(
            "Informe de Patrimonio Cultural / Estudio de Integración Paisajística (Conselleria competente)."
        )
        conditions_for_phase2.append(
            "Criterio Patrimonio/Paisaje: incorporar medidas de integración paisajística y prospección arqueológica si procede."
        )
    else:
        c7_verdict = GateVerdict.GO
        her_min_dist = _min_distance(
            lyr.min_distance_m
            for lyr in (bic_layer, cultural_layer, paisaje_layer, conectores_layer, corredores_layer)
            if lyr is not None
        )
        c7_just = (
            "Sin solape con BIC, patrimonio cultural, paisaje protegido ni corredores ecológicos "
            f"(elemento más cercano a {f'{her_min_dist:.2f} m' if her_min_dist is not None else '> 2.000 m'})."
        )

    c7 = Gate1CriterionEvaluation(
        criterion_name="Patrimonio Cultural, Paisaje y Conectividad",
        verdict=c7_verdict,
        measured_value=f"Solape BIC: {bic_m2:.2f} m² ({bic_pct:.2f} %) | Otras capas: {len(other_her_hits)} solape(s)",
        threshold_or_legal_reference="Ley 4/1998 Patrimonio Cultural CV y Estrategia Territorial CV | NO_GO >= 80% BIC",
        justification=c7_just,
    )

    # ------------------------------------------------------------------
    # Encuadre EIA y Criterio 8: Encaje EIA y Normativa Valenciana
    # ------------------------------------------------------------------
    eia_assessment = evaluate_eia_thresholds(
        gross_parcel_area_ha=parcel_area_ha,
        net_free_area_ha=net_ha,
        rn2000_or_enp_direct_overlap=rn2000_enp_direct_overlap,
        worst_gray_index=worst_gray,
    )

    if (
        c2_verdict != GateVerdict.GO
        or eia_assessment.annex_iii_sensitivity_triggered
        or eia_assessment.eia_category != EiaCategory.EXENTA_UMBRAL_ESTATAL
    ):
        sector_authorizations.append(
            "Estudio de Integración Paisajística (EIP) y documento ambiental para valoración del Anexo III (Ley 21/2013 y DL 14/2020)."
        )

    snu_10pct_note = (
        f"Regla municipal del 10 % del SNU (DL 14/2020 modificado por Ley 6/2024): la ocupación de la parcela "
        f"({parcel_area_ha:.4f} ha) debe computarse dentro del límite máximo de ocupación municipal del 10 % "
        f"del Suelo No Urbanizable de {parcel_data.municipality_name} (verificación en tramitación municipal/GVA). "
        "Aunque la Ley 6/2024 flexibilizó restricciones por capacidad agrológica, mantiene intactas las exclusiones "
        "sectoriales vinculantes (forestal/PATFOR, vías pecuarias, cauces/PATRICOVA y RN2000)."
    )

    territorial_no_go = (
        net_m2 <= 0.0
        or c1_verdict == GateVerdict.NO_GO
        or c3_verdict == GateVerdict.NO_GO
        or c4_verdict == GateVerdict.NO_GO
        or c5_verdict == GateVerdict.NO_GO
        or c6_verdict == GateVerdict.NO_GO
        or c7_verdict == GateVerdict.NO_GO
    )

    if territorial_no_go:
        c8_verdict = GateVerdict.NO_GO
        c8_just = (
            f"Incompatibilidad territorial absoluta en la situación actual: superficie libre neta = {net_m2:.2f} m² "
            f"y veredicto forestal/PATFOR = {c6_verdict.value} (encuadre EIA estatal: {eia_assessment.eia_category.value}). "
            "No es viable implantar paneles sin desclasificación/autorización sectorial previa o cambio de emplazamiento."
        )
    elif (
        eia_assessment.eia_category != EiaCategory.EXENTA_UMBRAL_ESTATAL
        or eia_assessment.annex_iii_sensitivity_triggered
        or len(sector_authorizations) > 0
        or any(c.verdict != GateVerdict.GO for c in (c1, c2, c3, c4, c5, c6, c7))
    ):
        c8_verdict = GateVerdict.CONDICIONADO
        c8_just = (
            f"Encaje EIA: {eia_assessment.eia_category.value} "
            f"(Anexo III sensibilidad: {'Sí' if eia_assessment.annex_iii_sensitivity_triggered else 'No'}). "
            f"Requiere {len(sector_authorizations)} autorización(es)/informe(s) sectorial(es) o EIP bajo DL 14/2020 y Ley 6/2024."
        )
    else:
        c8_verdict = GateVerdict.GO
        c8_just = (
            f"Cumple sin condicionantes: {eia_assessment.eia_category.value}, sin alerta Anexo III "
            "y sin restricciones territoriales ni autorizaciones sectoriales restrictivas."
        )

    c8 = Gate1CriterionEvaluation(
        criterion_name="Encaje EIA y Normativa Valenciana",
        verdict=c8_verdict,
        measured_value=(
            f"EIA: {eia_assessment.eia_category.value} | Área neta libre: {net_m2:.2f} m² ({net_pct:.2f} %)"
        ),
        threshold_or_legal_reference="Ley 21/2013 + RD 445/2023 y DL 14/2020 + Ley 6/2024",
        justification=c8_just,
    )

    criteria = [c1, c2, c3, c4, c5, c6, c7, c8]
    dedup_auths = list(dict.fromkeys(sector_authorizations))
    dedup_conds = list(dict.fromkeys(conditions_for_phase2))

    valencian_regulatory = ValencianRegulatoryAssessment(
        state_montes_publicos_affected_area_m2=state_montes_m2,
        state_mfe25_forest_affected_area_m2=state_mfe25_m2,
        combined_forest_union_area_m2=combined_forest_m2,
        snu_municipal_10pct_rule_note=snu_10pct_note,
        urban_compatibility_verdict=c5_verdict,
        forestry_patfor_verdict=c6_verdict,
        sector_authorizations_required=dedup_auths,
        justification=(
            f"Evaluación combinada CV + Estatal: compatibilidad urbanística {c5_verdict.value} "
            f"(SNU incompatible: {incompat_plan_m2:.2f} m² / {incompat_plan_pct:.2f} %), "
            f"régimen forestal/PATFOR {c6_verdict.value} (unión estatal+GVA: {combined_forest_m2:.2f} m² / {combined_forest_pct:.2f} %)."
        ),
    )

    if any(c.verdict == GateVerdict.NO_GO for c in criteria) or net_m2 <= 0.0:
        overall_verdict = GateVerdict.NO_GO
    elif any(c.verdict == GateVerdict.CONDICIONADO for c in criteria):
        overall_verdict = GateVerdict.CONDICIONADO
    else:
        overall_verdict = GateVerdict.GO

    no_go_names = [c.criterion_name for c in criteria if c.verdict == GateVerdict.NO_GO]
    cond_names = [c.criterion_name for c in criteria if c.verdict == GateVerdict.CONDICIONADO]
    summary_explanation = (
        f"Veredicto Global Gate 1: {overall_verdict.value}. "
        f"Superficie bruta geométrica: {parcel_area_m2:.2f} m² ({parcel_area_ha:.4f} ha); "
        f"exclusiones duras sin doble conteo (unary_union): {hard_m2:.2f} m² ({hard_pct:.2f} %); "
        f"superficie libre neta resultante: {net_m2:.2f} m² ({net_pct:.2f} %). "
        f"Criterios NO_GO ({len(no_go_names)}): {', '.join(no_go_names) if no_go_names else 'Ninguno'}. "
        f"Criterios CONDICIONADO ({len(cond_names)}): {', '.join(cond_names) if cond_names else 'Ninguno'}."
    )

    gate1_assessment = Gate1Assessment(
        overall_verdict=overall_verdict,
        criteria=criteria,
        parcel_geometric_area_m2=parcel_area_m2,
        parcel_geometric_area_ha=parcel_area_ha,
        hard_exclusion_area_m2=hard_m2,
        hard_exclusion_area_ha=hard_ha,
        hard_exclusion_pct=hard_pct,
        net_free_area_after_phase1_m2=net_m2,
        net_free_area_after_phase1_ha=net_ha,
        net_free_pct=net_pct,
        cautionary_subparcel_b_area_m2=round(float(cautionary_subparcel_b_m2), 2),
        conditions_for_phase2=dedup_conds,
        summary_explanation=summary_explanation,
    )

    return eia_assessment, valencian_regulatory, gate1_assessment


def _drove_bands_to_exclusion_candidates(bands_gdf: Optional[gpd.GeoDataFrame]) -> gpd.GeoDataFrame:
    work = _ensure_epsg25830_gdf(bands_gdf)
    if len(work) == 0:
        return gpd.GeoDataFrame(
            columns=["layer_key", "layer_title", "source_provider", "category", "restriction_severity", "geometry"],
            geometry="geometry",
            crs="EPSG:25830",
        )
    rows: List[Dict[str, Any]] = []
    for _, row in work.iterrows():
        name = str(row.get("name") or "Vía Pecuaria")
        source_layer = str(row.get("source_layer") or "Vías Pecuarias")
        rows.append(
            {
                "layer_key": "drove_roads_legal_band",
                "layer_title": f"Banda Legal Vía Pecuaria ({name})",
                "source_provider": source_layer,
                "category": "Vías Pecuarias",
                "restriction_severity": RestrictionSeverity.HARD_EXCLUSION.value,
                "geometry": row.geometry,
            }
        )
    return gpd.GeoDataFrame(rows, geometry="geometry", crs="EPSG:25830")


def _consolidate_manifest(
    *,
    repo_root: Path,
    cadastral_reference_20: str,
    state_artifacts: Sequence[RawLayerArtifact],
    gva_artifacts: Sequence[RawLayerArtifact],
    manifest_out_path: Path,
) -> Dict[str, Any]:
    seen_paths: Set[str] = set()
    consolidated: List[Dict[str, Any]] = []

    for art in [*state_artifacts, *gva_artifacts]:
        if art.raw_file_path in seen_paths:
            continue
        seen_paths.add(art.raw_file_path)
        raw_abs = repo_root / art.raw_file_path
        if raw_abs.is_file():
            actual_sha = compute_sha256(raw_abs)
            if actual_sha != art.sha256:
                raise ValueError(
                    f"Inconsistencia SHA-256 en artefacto bruto '{art.raw_file_path}': "
                    f"esperado {art.sha256}, en disco {actual_sha}."
                )
        consolidated.append(art.model_dump())

    manifest_payload = {
        "phase": "SPEC-01-urban-ambiental",
        "cadastral_reference_20": cadastral_reference_20,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "total_artifacts": len(consolidated),
        "state_artifacts_count": len(state_artifacts),
        "gva_artifacts_count": len(gva_artifacts),
        "artifacts": consolidated,
    }
    _atomic_write_text(manifest_out_path, json.dumps(manifest_payload, ensure_ascii=False, indent=2))
    return manifest_payload


def run_gate1_evaluation(repo_root: Path, force_refresh: bool = False) -> Phase1Summary:
    """Lee resultados de T1.2 y T1.3 de forma no destructiva, calcula exclusiones y genera Gate 1."""
    _ = force_refresh  # T1.4 lee de forma no destructiva los artefactos de T1.2/T1.3 y regenera los de T1.4.

    processed_dir = repo_root / "data" / "processed"
    raw_phase1_dir = repo_root / "data" / "raw" / "phase1"

    phase0_path = processed_dir / "phase0_summary.json"
    state_json_path = processed_dir / "phase1_state_screening.json"
    gva_json_path = processed_dir / "phase1_gva_screening.json"

    for req_path in (phase0_path, state_json_path, gva_json_path):
        if not req_path.is_file():
            raise FileNotFoundError(f"Falta artefacto previo requerido para Gate 1: {req_path}")

    phase0 = Phase0Summary.model_validate_json(phase0_path.read_text(encoding="utf-8"))
    state_screening = StateScreeningResult.model_validate_json(state_json_path.read_text(encoding="utf-8"))
    gva_screening = GvaScreeningResult.model_validate_json(gva_json_path.read_text(encoding="utf-8"))

    parcel_geojson_rel = phase0.parcel.processed_geojson_path
    parcel_geojson_abs = repo_root / parcel_geojson_rel
    if not parcel_geojson_abs.is_file():
        raise FileNotFoundError(f"No existe el GeoJSON de parcela en {parcel_geojson_abs}")

    parcel_gdf = _ensure_epsg25830_gdf(gpd.read_file(parcel_geojson_abs))
    if len(parcel_gdf) == 0:
        raise ValueError(f"GeoJSON de parcela vacío: {parcel_geojson_abs}")
    parcel_geom_25830 = unary_union(list(parcel_gdf.geometry))

    state_layers_gdf = _ensure_epsg25830_gdf(gpd.read_file(repo_root / state_screening.state_layers_geojson_path))
    drove_bands_gdf = _ensure_epsg25830_gdf(gpd.read_file(repo_root / state_screening.drove_roads_bands_geojson_path))
    gva_layers_gdf = _ensure_epsg25830_gdf(gpd.read_file(repo_root / gva_screening.gva_layers_geojson_path))

    drove_excl_gdf = _drove_bands_to_exclusion_candidates(drove_bands_gdf)
    all_candidates = gpd.GeoDataFrame(
        pd.concat([state_layers_gdf, drove_excl_gdf, gva_layers_gdf], ignore_index=True),
        geometry="geometry",
        crs="EPSG:25830",
    )

    exclusion_zones_gdf, net_buildable_gdf, hard_excl_m2, net_free_m2 = compute_exclusion_union_and_net_area(
        parcel_geom_25830=parcel_geom_25830,
        candidate_layers_gdf=all_candidates,
    )

    # Uniones geométricas exactas sin doble conteo entre capas estatales + autonómicas
    combined_forest_m2 = _union_area_for_layer_keys(
        parcel_geom_25830,
        all_candidates,
        _FOREST_LAYER_KEYS,
    )
    combined_bio_m2 = _union_area_for_layer_keys(
        parcel_geom_25830,
        all_candidates,
        _BINDING_BIODIVERSITY_LAYER_KEYS,
    )
    combined_hydro_m2 = _union_area_for_layer_keys(
        parcel_geom_25830,
        all_candidates,
        _HARD_HYDROLOGY_LAYER_KEYS,
        require_hard_severity=True,
    )
    combined_drove_m2 = _union_area_for_layer_keys(
        parcel_geom_25830,
        drove_excl_gdf,
        {"drove_roads_legal_band"},
    )
    combined_plan_m2 = _union_area_for_layer_keys(
        parcel_geom_25830,
        gva_layers_gdf,
        _INCOMPATIBLE_PLANNING_LAYER_KEYS,
        require_hard_severity=True,
    )

    eia_assessment, valencian_regulatory, gate1_assessment = evaluate_gate1_matrix(
        parcel_data=phase0.parcel,
        parcel_geometric_area_m2=round(float(parcel_geom_25830.area), 2),
        hard_exclusion_area_m2=hard_excl_m2,
        net_free_area_m2=net_free_m2,
        state_screening=state_screening,
        gva_screening=gva_screening,
        combined_forest_union_area_m2=combined_forest_m2,
        combined_binding_biodiversity_area_m2=combined_bio_m2,
        combined_hard_hydrology_area_m2=combined_hydro_m2,
        combined_drove_band_overlap_m2=combined_drove_m2,
        combined_incompatible_planning_area_m2=combined_plan_m2,
    )

    manifest_rel = "data/raw/phase1/manifest_phase1.json"
    exclusion_rel = "data/processed/phase1_exclusion_zones_epsg25830.geojson"
    net_rel = "data/processed/phase1_net_buildable_epsg25830.geojson"
    map_rel = "reports/maps/01_afecciones_ambientales.html"
    report_rel = "reports/01_informe_fase1.md"

    _consolidate_manifest(
        repo_root=repo_root,
        cadastral_reference_20=phase0.parcel.cadastral_reference_20,
        state_artifacts=state_screening.raw_artifacts,
        gva_artifacts=gva_screening.raw_artifacts,
        manifest_out_path=repo_root / manifest_rel,
    )
    _atomic_write_geojson_25830(exclusion_zones_gdf, repo_root / exclusion_rel, EXCLUSION_ZONES_COLUMNS)
    _atomic_write_geojson_25830(net_buildable_gdf, repo_root / net_rel, NET_BUILDABLE_COLUMNS)

    phase1_summary = Phase1Summary(
        cadastral_reference_20=phase0.parcel.cadastral_reference_20,
        crs_metric="EPSG:25830",
        parcel_geojson_path=parcel_geojson_rel,
        state_screening=state_screening,
        gva_screening=gva_screening,
        eia_assessment=eia_assessment,
        valencian_regulatory=valencian_regulatory,
        gate1=gate1_assessment,
        raw_manifest_path=manifest_rel,
        exclusion_zones_geojson_path=exclusion_rel,
        net_buildable_geojson_path=net_rel,
        interactive_map_html_path=map_rel,
        didactic_report_md_path=report_rel,
    )

    summary_out_path = processed_dir / "phase1_summary.json"
    _atomic_write_text(summary_out_path, phase1_summary.model_dump_json(indent=2))
    return phase1_summary
