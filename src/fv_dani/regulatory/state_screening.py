"""Cruce espacial estatal (MITECO, IEPNB, Hidrología SNCZI/DPH y Vías Pecuarias) en EPSG:25830 (RF-010, RF-011)."""

from __future__ import annotations

import math
from pathlib import Path
import re
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple
import unicodedata

import geopandas as gpd
import pandas as pd
from shapely.geometry import (
    GeometryCollection,
    LineString,
    MultiLineString,
    MultiPolygon,
    Point,
    Polygon,
    box,
)
from shapely.geometry.base import BaseGeometry
from shapely.ops import unary_union

from fv_dani.regulatory.ogc_clients import (
    fetch_arcgis_rest_layer,
    fetch_wfs_geojson_layer,
    fetch_wms_getfeatureinfo_json,
)
from fv_dani.schemas import (
    DroveRoadEvaluation,
    GateVerdict,
    LayerScreeningResult,
    MitecoSensitivityResult,
    RawLayerArtifact,
    RestrictionSeverity,
    StateScreeningResult,
    WmsSensitivitySample,
)


MITECO_GRAY_INDEX_LABELS: Dict[int, str] = {
    0: "Máxima (no recomendado)",
    1: "Muy alta",
    2: "Alta",
    3: "Moderada",
    4: "Baja",
}

STATE_LAYERS_COLUMNS: List[str] = [
    "layer_key",
    "layer_title",
    "source_provider",
    "category",
    "feature_name",
    "restriction_severity",
    "geometry",
]

DROVE_ROADS_BANDS_COLUMNS: List[str] = [
    "name",
    "source_layer",
    "category",
    "legal_width_m",
    "half_buffer_applied_m",
    "is_canada_de_benabal",
    "geometry",
]

_DROVE_ROAD_LEGAL_WIDTHS_M: Dict[str, float] = {
    "Cañada": 75.0,
    "Cordel": 37.5,
    "Vereda": 20.0,
}

_CANDIDATE_NAME_KEYS: Tuple[str, ...] = (
    "sitename",
    "site_name",
    "nomb_vp",
    "nb_via",
    "nombre",
    "monte",
    "nom_rio",
    "nom_cau",
    "cau_nom",
    "nom_monte",
    "nom_mup",
    "denominaci",
    "denominacion",
    "nom_vp",
    "etiqueta",
    "nb_tipestr",
    "des_uso",
    "tipo_bosque",
    "indicador",
    "descripcion",
    "sitecode",
    "codigo",
    "cod_rna",
    "tipo",
    "clase",
    "name",
    "label",
)

_MFE25_USE_COL_HINTS: Tuple[str, ...] = (
    "uso",
    "bosque",
    "estrato",
    "formac",
    "veget",
    "cubierta",
    "clasif",
    "desc",
    "tipo",
    "ocup",
)

_MFE25_NON_FOREST_KEYWORDS: Tuple[str, ...] = (
    "agricola",
    "cultivo",
    "artificial",
    "urbano",
    "infraestructura",
    "agua",
    "embalse",
    "improductivo",
    "mineria",
    "cantera",
    "edific",
    "viario",
)

_MFE25_FOREST_KEYWORDS: Tuple[str, ...] = (
    "forestal",
    "arbolado",
    "desarbolado",
    "matorral",
    "monte",
    "pinar",
    "encinar",
    "conifera",
    "frondosa",
    "bosque",
    "dehesa",
    "pastizal",
    "ribera",
    "soto",
)


def _normalize_text(value: Any) -> str:
    """Normaliza texto eliminando tildes/diacríticos y pasando a mayúsculas limpias."""
    if value is None:
        return ""
    text = str(value).strip()
    decomposed = unicodedata.normalize("NFKD", text)
    ascii_text = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", ascii_text).strip().upper()


def _to_json_scalar(value: Any) -> Any:
    """Convierte valores de atributos GeoDataFrame/pandas a escalares compatibles con JSON."""
    if value is None:
        return None
    if isinstance(value, (str, bool, int)):
        return value
    if isinstance(value, float):
        return None if (math.isnan(value) or math.isinf(value)) else value
    if hasattr(value, "item"):
        try:
            scalar = value.item()
            if isinstance(scalar, float) and (math.isnan(scalar) or math.isinf(scalar)):
                return None
            return scalar
        except Exception:
            pass
    try:
        if pd.isna(value):
            return None
    except Exception:
        pass
    return str(value)


def _row_to_clean_dict(row_series: pd.Series, geom_col: str = "geometry") -> Dict[str, Any]:
    """Extrae atributos no geométricos limpios de una fila de GeoDataFrame."""
    out: Dict[str, Any] = {}
    for col, val in row_series.items():
        if col == geom_col:
            continue
        clean_val = _to_json_scalar(val)
        if clean_val is not None and clean_val != "":
            out[str(col)] = clean_val
    return out


def _extract_feature_name(attrs: Dict[str, Any], fallback: str) -> str:
    """Obtiene un nombre descriptivo legible desde un diccionario de atributos."""
    lower_map = {str(k).lower(): v for k, v in attrs.items()}
    active_inds = [
        str(k)
        for k, v in attrs.items()
        if str(k).lower().startswith("ind_") and v not in (None, 0, 0.0, False, "", "0")
    ]
    if active_inds:
        return ", ".join(active_inds)
    for key in _CANDIDATE_NAME_KEYS:
        val = lower_map.get(key)
        if val is not None and str(val).strip() != "":
            return str(val).strip()
    for val in attrs.values():
        if isinstance(val, str) and val.strip() != "":
            return val.strip()
    return fallback


def _ensure_epsg25830_gdf(gdf: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    """Asegura que un GeoDataFrame está en EPSG:25830 y filtra geometrías vacías/nulas."""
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
    return work


def _extract_polygonal_geometry(geom: BaseGeometry) -> Optional[BaseGeometry]:
    """Extrae únicamente componentes de dimensión 2 (Polygon/MultiPolygon) de una geometría."""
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
        polys = []
        for sub in geom.geoms:
            extracted = _extract_polygonal_geometry(sub)
            if isinstance(extracted, Polygon):
                polys.append(extracted)
            elif isinstance(extracted, MultiPolygon):
                polys.extend(extracted.geoms)
        if not polys:
            return None
        return polys[0] if len(polys) == 1 else MultiPolygon(polys)
    return None


def _is_polygonal(geom: BaseGeometry) -> bool:
    return geom.geom_type in ("Polygon", "MultiPolygon") or (
        isinstance(geom, GeometryCollection)
        and any(g.geom_type in ("Polygon", "MultiPolygon") for g in geom.geoms)
    )


def _is_linear(geom: BaseGeometry) -> bool:
    return geom.geom_type in ("LineString", "MultiLineString")


def compute_layer_intersection_metrics(
    parcel_geom_25830: BaseGeometry,
    layer_gdf_25830: gpd.GeoDataFrame,
    *,
    layer_key: str,
    layer_name: str,
    source_agency: str,
    category: str,
    search_buffer_m: float = 2000.0,
    restriction_severity_on_intersect: RestrictionSeverity = RestrictionSeverity.CONDITIONAL,
    nearby_conditional_distance_m: Optional[float] = None,
    raw_artifact_paths: Optional[List[str]] = None,
) -> LayerScreeningResult:
    """Calcula métricas espaciales exactas en EPSG:25830 respetando contacto tangencial (touches)."""
    if parcel_geom_25830 is None or parcel_geom_25830.is_empty or parcel_geom_25830.area <= 0.0:
        raise ValueError("La geometría de la parcela en EPSG:25830 debe ser un polígono válido con área > 0.")

    parcel_area_m2 = float(parcel_geom_25830.area)
    gdf_25830 = _ensure_epsg25830_gdf(layer_gdf_25830)
    geom_col = gdf_25830.geometry.name if len(gdf_25830) > 0 else "geometry"

    in_buffer_records: List[Tuple[float, BaseGeometry, Dict[str, Any]]] = []
    for idx, row in gdf_25830.iterrows():
        geom = row.geometry
        if geom is None or geom.is_empty:
            continue
        dist_m = float(geom.distance(parcel_geom_25830))
        if dist_m <= search_buffer_m + 1e-6:
            attrs = _row_to_clean_dict(row, geom_col=geom_col)
            in_buffer_records.append((dist_m, geom, attrs))

    if not in_buffer_records:
        return LayerScreeningResult(
            layer_key=layer_key,
            layer_name=layer_name,
            source_agency=source_agency,
            category=category,
            crs="EPSG:25830",
            search_buffer_m=float(search_buffer_m),
            features_in_buffer_count=0,
            intersects=False,
            affected_area_m2=0.0,
            affected_area_ha=0.0,
            affected_pct=0.0,
            min_distance_m=None,
            restriction_severity=RestrictionSeverity.NONE,
            verdict=GateVerdict.GO,
            intersecting_attributes=[],
            nearby_attributes=[],
            raw_artifact_paths=list(raw_artifact_paths or []),
        )

    min_distance_m = round(min(item[0] for item in in_buffer_records), 3)
    intersecting_poly_parts: List[BaseGeometry] = []
    any_linear_or_point_intersect = False
    intersecting_attrs: List[Dict[str, Any]] = []
    nearby_items: List[Tuple[float, Dict[str, Any]]] = []

    for dist_m, geom, attrs in in_buffer_records:
        feat_intersects = False

        if _is_polygonal(geom):
            if not geom.touches(parcel_geom_25830):
                inter = geom.intersection(parcel_geom_25830)
                poly_inter = _extract_polygonal_geometry(inter)
                if poly_inter is not None and poly_inter.area > 1e-9:
                    feat_intersects = True
                    intersecting_poly_parts.append(poly_inter)
        elif _is_linear(geom):
            inter = geom.intersection(parcel_geom_25830)
            if not inter.is_empty and inter.length > 1e-6:
                feat_intersects = True
                any_linear_or_point_intersect = True
        else:
            # Puntos u otras geometrías de dimensión 0
            if not geom.touches(parcel_geom_25830) and geom.intersects(parcel_geom_25830):
                feat_intersects = True
                any_linear_or_point_intersect = True

        if feat_intersects:
            intersecting_attrs.append(attrs)
        else:
            nearby_entry = dict(attrs)
            nearby_entry["_distance_m"] = round(dist_m, 2)
            nearby_items.append((dist_m, nearby_entry))

    nearby_items.sort(key=lambda pair: pair[0])
    nearby_attrs = [pair[1] for pair in nearby_items[:50]]

    if intersecting_poly_parts:
        union_inter = unary_union(intersecting_poly_parts)
        affected_area_m2 = round(float(union_inter.area), 4)
        intersects = affected_area_m2 > 0.0
    else:
        affected_area_m2 = 0.0
        intersects = any_linear_or_point_intersect

    affected_area_ha = round(affected_area_m2 / 10_000.0, 6)
    affected_pct = round(min(100.0, (affected_area_m2 / parcel_area_m2) * 100.0), 4)

    if intersects:
        restriction_severity = restriction_severity_on_intersect
        if restriction_severity == RestrictionSeverity.HARD_EXCLUSION:
            verdict = GateVerdict.NO_GO if affected_pct >= 80.0 else GateVerdict.CONDICIONADO
        elif restriction_severity == RestrictionSeverity.CONDITIONAL:
            verdict = GateVerdict.CONDICIONADO
        else:
            verdict = GateVerdict.GO
    elif (
        nearby_conditional_distance_m is not None
        and min_distance_m is not None
        and min_distance_m <= nearby_conditional_distance_m
    ):
        restriction_severity = RestrictionSeverity.CONDITIONAL
        verdict = GateVerdict.CONDICIONADO
    else:
        restriction_severity = RestrictionSeverity.NONE
        verdict = GateVerdict.GO

    return LayerScreeningResult(
        layer_key=layer_key,
        layer_name=layer_name,
        source_agency=source_agency,
        category=category,
        crs="EPSG:25830",
        search_buffer_m=float(search_buffer_m),
        features_in_buffer_count=len(in_buffer_records),
        intersects=intersects,
        affected_area_m2=affected_area_m2,
        affected_area_ha=affected_area_ha,
        affected_pct=affected_pct,
        min_distance_m=min_distance_m,
        restriction_severity=restriction_severity,
        verdict=verdict,
        intersecting_attributes=intersecting_attrs,
        nearby_attributes=nearby_attrs,
        raw_artifact_paths=list(raw_artifact_paths or []),
    )


def filter_active_sensitivity_indicators(gdf: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    """Filtra polígonos de indicadores MITECO conservando solo teselas con algún indicador ind_* activo."""
    gdf_25830 = _ensure_epsg25830_gdf(gdf)
    if gdf_25830.empty:
        return gdf_25830

    ind_cols = [
        col
        for col in gdf_25830.columns
        if col != gdf_25830.geometry.name and str(col).lower().startswith("ind_")
    ]
    if not ind_cols:
        return gdf_25830

    keep_indices: List[Any] = []
    for idx, row in gdf_25830.iterrows():
        if any(_to_json_scalar(row[col]) not in (None, 0, 0.0, False, "", "0") for col in ind_cols):
            keep_indices.append(idx)

    if not keep_indices:
        return gpd.GeoDataFrame(columns=gdf_25830.columns, geometry=gdf_25830.geometry.name, crs="EPSG:25830")
    return gdf_25830.loc[keep_indices].copy()


def filter_mfe25_forest_features(gdf: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    """Filtra MFE25 (mfe25:mfe25_uso) conservando coberturas forestales y excluyendo usos agrícolas/artificiales."""
    gdf_25830 = _ensure_epsg25830_gdf(gdf)
    if gdf_25830.empty:
        return gdf_25830

    candidate_cols = [
        col
        for col in gdf_25830.columns
        if col != gdf_25830.geometry.name
        and any(hint in str(col).lower() for hint in _MFE25_USE_COL_HINTS)
    ]
    if not candidate_cols:
        return gdf_25830

    keep_indices: List[Any] = []
    for idx, row in gdf_25830.iterrows():
        combined_text = " ".join(
            _normalize_text(row[col]) for col in candidate_cols if row[col] is not None
        ).lower()
        if not combined_text.strip():
            continue
        has_forest_kw = any(kw in combined_text for kw in _MFE25_FOREST_KEYWORDS)
        has_non_forest_kw = any(kw in combined_text for kw in _MFE25_NON_FOREST_KEYWORDS)
        if has_forest_kw and not has_non_forest_kw:
            keep_indices.append(idx)
        elif has_forest_kw and ("arbolado" in combined_text or "forestal" in combined_text):
            keep_indices.append(idx)

    if not keep_indices:
        return gpd.GeoDataFrame(columns=gdf_25830.columns, geometry=gdf_25830.geometry.name, crs="EPSG:25830")
    return gdf_25830.loc[keep_indices].copy()


def _interior_point_for_geom(geom: BaseGeometry, container: BaseGeometry) -> Optional[Point]:
    """Devuelve un punto estrictamente contenido dentro de `container` a partir de `geom`."""
    if geom is None or geom.is_empty:
        return None
    c = geom.centroid
    if container.contains(c):
        return c
    rep = geom.representative_point()
    if container.contains(rep):
        return rep
    # Fallback hacia el interior real si cae en frontera por redondeo
    shrunk = geom.buffer(-0.1)
    if not shrunk.is_empty:
        rep_shrunk = shrunk.representative_point()
        if container.contains(rep_shrunk):
            return rep_shrunk
    return rep


def generate_parcel_sample_points_25830(parcel_geom_25830: BaseGeometry) -> List[Tuple[str, float, float]]:
    """Genera centroide + 4 puntos interiores en cuadrantes de la parcela en EPSG:25830."""
    if parcel_geom_25830 is None or parcel_geom_25830.is_empty:
        raise ValueError("La geometría de la parcela está vacía.")

    center_pt = _interior_point_for_geom(parcel_geom_25830, parcel_geom_25830)
    if center_pt is None:
        center_pt = parcel_geom_25830.representative_point()

    cx, cy = float(center_pt.x), float(center_pt.y)
    minx, miny, maxx, maxy = parcel_geom_25830.bounds

    quadrants: List[Tuple[str, BaseGeometry]] = [
        ("cuadrante_ne", box(cx, cy, maxx, maxy)),
        ("cuadrante_nw", box(minx, cy, cx, maxy)),
        ("cuadrante_sw", box(minx, miny, cx, cy)),
        ("cuadrante_se", box(cx, miny, maxx, cy)),
    ]

    points: List[Tuple[str, float, float]] = [("centroide", round(cx, 3), round(cy, 3))]
    for label, q_box in quadrants:
        sub = parcel_geom_25830.intersection(q_box)
        if sub.is_empty or sub.area <= 0.0:
            continue
        pt = _interior_point_for_geom(sub, parcel_geom_25830)
        if pt is not None:
            points.append((label, round(float(pt.x), 3), round(float(pt.y), 3)))

    return points


def evaluate_miteco_sensitivity(
    samples: Sequence[WmsSensitivitySample],
    exclusion_indicators_intersecting: Sequence[str] = (),
    weighted_indicators_intersecting: Sequence[str] = (),
) -> MitecoSensitivityResult:
    """Consolida muestras WMS MITECO (GRAY_INDEX 0..4 + NODATA) e indicadores WFS FTV."""
    sample_list = list(samples)
    if not sample_list:
        raise ValueError("Se requiere al menos una muestra WMS de sensibilidad MITECO.")

    valid_grays = [s.gray_index for s in sample_list if s.status == "OK" and s.gray_index is not None]
    valid_indices = [
        float(s.sensitivity_index_value)
        for s in sample_list
        if s.sensitivity_index_value is not None
    ]

    excl_list = list(dict.fromkeys(str(x) for x in exclusion_indicators_intersecting if str(x).strip()))
    weighted_list = list(dict.fromkeys(str(x) for x in weighted_indicators_intersecting if str(x).strip()))

    if valid_grays:
        worst_gray_index: Optional[int] = min(valid_grays)
        worst_class_label = MITECO_GRAY_INDEX_LABELS[worst_gray_index]
    else:
        worst_gray_index = None
        worst_class_label = "NODATA"

    sensitivity_index_max: Optional[float] = round(max(valid_indices), 4) if valid_indices else None
    has_excl = len(excl_list) > 0

    if worst_gray_index is None:
        verdict = GateVerdict.CONDICIONADO
        note = (
            "Todas las muestras WMS de sensibilidad fotovoltaica devolvieron NODATA; "
            "dictamen preventivo CONDICIONADO."
        )
    elif worst_gray_index == 0 and has_excl:
        verdict = GateVerdict.NO_GO
        note = (
            f"Sensibilidad Máxima (GRAY_INDEX=0) con indicador WFS de exclusión coincidente "
            f"({', '.join(excl_list)})."
        )
    elif worst_gray_index == 0:
        verdict = GateVerdict.CONDICIONADO
        note = (
            "Sensibilidad Máxima (GRAY_INDEX=0) sin solape directo en WFS ea_indicador_excl_ftv; "
            "requiere evaluación ambiental reforzada (CONDICIONADO)."
        )
    elif worst_gray_index in (1, 2):
        verdict = GateVerdict.CONDICIONADO
        note = (
            f"Sensibilidad {worst_class_label} (GRAY_INDEX={worst_gray_index}); "
            "requiere medidas preventivas/evaluación ambiental."
        )
    elif has_excl:
        verdict = GateVerdict.CONDICIONADO
        note = (
            f"Clase WMS {worst_class_label} (GRAY_INDEX={worst_gray_index}), pero existe intersección "
            f"con ea_indicador_excl_ftv ({', '.join(excl_list)}); dictamen CONDICIONADO."
        )
    else:
        verdict = GateVerdict.GO
        note = (
            f"Sensibilidad {worst_class_label} (GRAY_INDEX={worst_gray_index}) sin indicadores de exclusión."
        )

    nodata_count = sum(1 for s in sample_list if s.status == "NODATA")
    if nodata_count > 0 and worst_gray_index is not None:
        note += f" ({nodata_count}/{len(sample_list)} muestras puntuales devolvieron NODATA)."

    return MitecoSensitivityResult(
        worst_gray_index=worst_gray_index,
        worst_class_label=worst_class_label,
        sensitivity_index_max=sensitivity_index_max,
        samples=sample_list,
        exclusion_indicators_intersecting=excl_list,
        weighted_indicators_intersecting=weighted_list,
        verdict=verdict,
        note=note,
    )


def _classify_drove_road_category(raw_cat: str, name: str) -> str:
    """Clasifica una vía pecuaria en Cañada, Cordel, Vereda, Colada u Otros."""
    text = f"{_normalize_text(raw_cat)} {_normalize_text(name)}"
    if "CANADA" in text:
        return "Cañada"
    if "CORDEL" in text:
        return "Cordel"
    if "VEREDA" in text:
        return "Vereda"
    if "COLADA" in text:
        return "Colada"
    return "Otros"


def _parse_positive_float(val: Any) -> Optional[float]:
    if val is None:
        return None
    try:
        num = float(str(val).replace(",", "."))
        if math.isfinite(num) and num > 0.0:
            return num
    except (TypeError, ValueError):
        return None
    return None


def _normalize_drove_road_name_for_dedup(name: str) -> str:
    """Normaliza nombre para detectar equivalencias entre ICV MapServer/9 y IEPNB rgvp_2024."""
    norm = _normalize_text(name)
    if norm in ("", "SIN NOMBRE", "VIA PECUARIA ICV", "VIA PECUARIA RGVP"):
        return ""
    tokens = [
        tok
        for tok in re.split(r"[^A-Z0-9]+", norm)
        if tok and tok not in {"DE", "DEL", "LA", "LAS", "EL", "LOS", "Y"}
    ]
    return " ".join(tokens)


def _extract_drove_road_records(
    gdf: gpd.GeoDataFrame,
    parcel_geom_25830: BaseGeometry,
    source_layer: str,
    search_buffer_m: float,
) -> List[Dict[str, Any]]:
    """Extrae registros normalizados y agrupa tramos homónimos de la misma fuente dentro del buffer."""
    gdf_25830 = _ensure_epsg25830_gdf(gdf)
    if gdf_25830.empty:
        return []

    geom_col = gdf_25830.geometry.name
    raw_items: List[Dict[str, Any]] = []
    for idx, row in gdf_25830.iterrows():
        geom = row.geometry
        if geom is None or geom.is_empty:
            continue
        if geom.distance(parcel_geom_25830) > search_buffer_m + 1e-6:
            continue

        attrs = _row_to_clean_dict(row, geom_col=geom_col)
        lower_attrs = {k.lower(): v for k, v in attrs.items()}

        name = ""
        for k in ("nomb_vp", "nb_via", "nombre", "denominaci", "denominacion", "nom_vp", "etiqueta", "name"):
            if lower_attrs.get(k):
                name = str(lower_attrs[k]).strip()
                break
        if not name:
            name = f"Vía Pecuaria ({source_layer}) #{idx}"
            is_generic_name = True
        else:
            is_generic_name = False

        raw_cat = ""
        for k in ("tipo_leyen", "nb_tipo_vp", "categoria", "tipo_vp", "clasificac", "tipo", "clase"):
            if lower_attrs.get(k):
                raw_cat = str(lower_attrs[k]).strip()
                break
        category = _classify_drove_road_category(raw_cat, name)

        width_attr: Optional[float] = None
        for k in ("legal_1", "legal_2", "anchura", "anch_legal", "ancho_legal", "ancho"):
            parsed_w = _parse_positive_float(lower_attrs.get(k))
            if parsed_w is not None:
                width_attr = parsed_w
                break

        deslinde_val = str(lower_attrs.get("deslinde") or "").strip()

        raw_items.append(
            {
                "name": name,
                "is_generic_name": is_generic_name,
                "norm_name": _normalize_drove_road_name_for_dedup(name),
                "source_layer": source_layer,
                "category": category,
                "width_attr": width_attr,
                "deslinde": deslinde_val,
                "geom": geom,
                "is_polygonal": _is_polygonal(geom),
            }
        )

    # Agrupar segmentos homónimos de la misma fuente y misma geometría dimensional
    grouped: Dict[Tuple[str, str, bool], List[Dict[str, Any]]] = {}
    passthrough: List[Dict[str, Any]] = []
    for item in raw_items:
        if item["is_generic_name"] or not item["norm_name"]:
            passthrough.append(item)
            continue
        key = (item["norm_name"], item["category"], item["is_polygonal"])
        grouped.setdefault(key, []).append(item)

    merged: List[Dict[str, Any]] = list(passthrough)
    for group_items in grouped.values():
        if len(group_items) == 1:
            merged.append(group_items[0])
            continue
        widths = [it["width_attr"] for it in group_items if it["width_attr"] is not None]
        deslindes = [it["deslinde"] for it in group_items if it["deslinde"]]
        merged.append(
            {
                "name": group_items[0]["name"],
                "is_generic_name": False,
                "norm_name": group_items[0]["norm_name"],
                "source_layer": source_layer,
                "category": group_items[0]["category"],
                "width_attr": max(widths) if widths else None,
                "deslinde": deslindes[0] if deslindes else "",
                "geom": unary_union([it["geom"] for it in group_items]),
                "is_polygonal": group_items[0]["is_polygonal"],
            }
        )

    return merged


def _names_match_for_dedup(norm_a: str, norm_b: str) -> bool:
    if not norm_a or not norm_b:
        return False
    if norm_a == norm_b:
        return True
    shorter, longer = (norm_a, norm_b) if len(norm_a) <= len(norm_b) else (norm_b, norm_a)
    return len(shorter) >= 6 and shorter in longer


def evaluate_drove_roads_and_benabal(
    parcel_geom_25830: BaseGeometry,
    rgvp_gdf_25830: gpd.GeoDataFrame,
    icv_gdf_25830: gpd.GeoDataFrame,
    search_buffer_m: float = 2000.0,
) -> Tuple[List[DroveRoadEvaluation], gpd.GeoDataFrame, bool, float, str]:
    """Deduplica vías pecuarias (prioridad ICV MapServer/9), genera bandas legales y verifica Cañada de Benabal."""
    icv_items = _extract_drove_road_records(
        icv_gdf_25830, parcel_geom_25830, "ICV MapServer/9", search_buffer_m
    )
    rgvp_items = _extract_drove_road_records(
        rgvp_gdf_25830, parcel_geom_25830, "IEPNB rgvp_2024", search_buffer_m
    )

    dedup_items: List[Dict[str, Any]] = list(icv_items)
    for rgvp in rgvp_items:
        is_duplicate = False
        for icv in icv_items:
            compatible_cat = (
                rgvp["category"] == icv["category"]
                or "Otros" in (rgvp["category"], icv["category"])
            )
            if not compatible_cat:
                continue
            name_matches = _names_match_for_dedup(rgvp["norm_name"], icv["norm_name"])
            prox_matches = float(rgvp["geom"].distance(icv["geom"])) <= 25.0
            if name_matches or prox_matches:
                is_duplicate = True
                break
        if not is_duplicate:
            dedup_items.append(rgvp)

    evaluations: List[DroveRoadEvaluation] = []
    band_records: List[Dict[str, Any]] = []
    benabal_band_geoms: List[BaseGeometry] = []

    for item in dedup_items:
        geom: BaseGeometry = item["geom"]
        cat: str = item["category"]
        width_attr: Optional[float] = item["width_attr"]
        is_poly: bool = bool(item["is_polygonal"])

        if cat in _DROVE_ROAD_LEGAL_WIDTHS_M:
            legal_width_m = _DROVE_ROAD_LEGAL_WIDTHS_M[cat]
        elif width_attr is not None:
            legal_width_m = float(width_attr)
        else:
            legal_width_m = 0.0 if is_poly else 10.0

        if is_poly:
            half_buffer_m = 0.0
            band_geom = geom
        else:
            if cat in _DROVE_ROAD_LEGAL_WIDTHS_M:
                half_buffer_m = legal_width_m / 2.0
            elif width_attr is not None:
                half_buffer_m = float(width_attr) / 2.0
            else:
                half_buffer_m = 5.0
                legal_width_m = 10.0
            band_geom = geom.buffer(half_buffer_m)

        dist_official = round(float(geom.distance(parcel_geom_25830)), 3)
        dist_band = round(float(band_geom.distance(parcel_geom_25830)), 3)

        if is_poly:
            official_intersects = (
                not geom.touches(parcel_geom_25830)
                and geom.intersection(parcel_geom_25830).area > 1e-9
            )
        else:
            official_intersects = (
                not geom.intersection(parcel_geom_25830).is_empty
                and geom.intersection(parcel_geom_25830).length > 1e-6
            )

        if band_geom.touches(parcel_geom_25830):
            band_overlap_m2 = 0.0
        else:
            inter_band = band_geom.intersection(parcel_geom_25830)
            poly_band_inter = _extract_polygonal_geometry(inter_band)
            band_overlap_m2 = round(float(poly_band_inter.area), 4) if poly_band_inter is not None else 0.0

        band_intersects = band_overlap_m2 > 0.0
        is_benabal = "BENABAL" in _normalize_text(item["name"])
        if is_benabal:
            benabal_band_geoms.append(band_geom)

        status_parts = [
            f"Fuente: {item['source_layer']}",
            f"Categoría: {cat}",
            f"Anchura legal estimada: {legal_width_m:.1f} m (semiancho aplicado: {half_buffer_m:.2f} m)",
        ]
        if item["deslinde"]:
            status_parts.append(f"Deslinde: {item['deslinde']}")
        if band_intersects:
            status_parts.append(f"La banda legal solapa {band_overlap_m2:.2f} m² con la parcela.")
        else:
            status_parts.append(f"Sin solape con la parcela (distancia a banda legal: {dist_band:.2f} m).")

        evaluations.append(
            DroveRoadEvaluation(
                name=item["name"],
                source_layer=item["source_layer"],
                category=cat,
                legal_width_m=round(legal_width_m, 2),
                half_buffer_applied_m=round(half_buffer_m, 2),
                geometry_type_official=geom.geom_type,
                distance_to_official_geom_m=dist_official,
                distance_to_legal_band_m=dist_band,
                official_geom_intersects_parcel=official_intersects,
                legal_band_intersects_parcel=band_intersects,
                band_affected_area_m2=band_overlap_m2,
                band_affected_area_ha=round(band_overlap_m2 / 10_000.0, 6),
                is_canada_de_benabal=is_benabal,
                legal_status_note=" | ".join(status_parts),
            )
        )
        band_records.append(
            {
                "name": item["name"],
                "source_layer": item["source_layer"],
                "category": cat,
                "legal_width_m": round(legal_width_m, 2),
                "half_buffer_applied_m": round(half_buffer_m, 2),
                "is_canada_de_benabal": is_benabal,
                "geometry": band_geom,
            }
        )

    evaluations.sort(key=lambda e: (e.distance_to_legal_band_m, e.distance_to_official_geom_m, e.name))

    if band_records:
        bands_gdf = gpd.GeoDataFrame(band_records, geometry="geometry", crs="EPSG:25830")[DROVE_ROADS_BANDS_COLUMNS]
    else:
        bands_gdf = gpd.GeoDataFrame(
            columns=DROVE_ROADS_BANDS_COLUMNS, geometry="geometry", crs="EPSG:25830"
        )

    benabal_evals = [e for e in evaluations if e.is_canada_de_benabal]
    canada_de_benabal_verified = len(benabal_evals) > 0
    if canada_de_benabal_verified:
        benabal_union = unary_union(benabal_band_geoms)
        if benabal_union.touches(parcel_geom_25830):
            benabal_band_overlap_m2 = 0.0
        else:
            inter = _extract_polygonal_geometry(benabal_union.intersection(parcel_geom_25830))
            benabal_band_overlap_m2 = round(float(inter.area), 4) if inter is not None else 0.0
        primary = benabal_evals[0]
        if benabal_band_overlap_m2 > 0.0:
            benabal_summary = (
                f"Verificada en {primary.source_layer} como '{primary.name}' ({primary.category}, "
                f"anchura legal {primary.legal_width_m:.1f} m / semiancho {primary.half_buffer_applied_m:.2f} m). "
                f"Distancia al eje/trazo oficial: {primary.distance_to_official_geom_m:.2f} m. "
                f"Su banda de protección legal solapa {benabal_band_overlap_m2:.2f} m² con la parcela."
            )
        else:
            benabal_summary = (
                f"Verificada en {primary.source_layer} como '{primary.name}' ({primary.category}, "
                f"anchura legal {primary.legal_width_m:.1f} m / semiancho {primary.half_buffer_applied_m:.2f} m). "
                f"Distancia al trazado oficial: {primary.distance_to_official_geom_m:.2f} m "
                f"(distancia a banda legal: {primary.distance_to_legal_band_m:.2f} m). "
                "No solapa con la parcela (0,00 m² de afección)."
            )
    else:
        benabal_band_overlap_m2 = 0.0
        benabal_summary = (
            "No consta ningún registro oficial con 'BENABAL' en ICV MapServer/9 ni IEPNB rgvp_2024 "
            "dentro de 2.000 m; contraste pendiente respecto al trazado OSM detectado en Fase 0 a 69,07 m."
        )

    return evaluations, bands_gdf, canada_de_benabal_verified, benabal_band_overlap_m2, benabal_summary


def _infer_repo_root(raw_dir: Path, processed_dir: Path) -> Optional[Path]:
    """Infiere la raíz del proyecto si raw_dir y processed_dir siguen la estructura data/raw/phase1 y data/processed."""
    if processed_dir.name == "processed" and processed_dir.parent.name == "data":
        candidate = processed_dir.parent.parent
        if raw_dir.resolve().is_relative_to(candidate.resolve()):
            return candidate
    return None


def _path_for_contract(path: Path, repo_root: Optional[Path]) -> str:
    if repo_root is not None:
        try:
            return path.resolve().relative_to(repo_root.resolve()).as_posix()
        except ValueError:
            pass
    return path.as_posix()


def _write_geojson_25830(gdf: gpd.GeoDataFrame, output_path: Path, required_columns: List[str]) -> None:
    """Exporta un GeoDataFrame en EPSG:25830 garantizando columnas mínimas y CRS explícito incluso vacío."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    if len(gdf) == 0:
        empty_payload = {
            "type": "FeatureCollection",
            "name": output_path.stem,
            "crs": {"type": "name", "properties": {"name": "urn:ogc:def:crs:EPSG::25830"}},
            "features": [],
        }
        import json

        output_path.write_text(json.dumps(empty_payload, ensure_ascii=False, indent=2), encoding="utf-8")
        return

    export_gdf = gdf[required_columns].copy()
    if export_gdf.crs is None:
        export_gdf = export_gdf.set_crs("EPSG:25830")
    elif str(export_gdf.crs).upper() != "EPSG:25830":
        export_gdf = export_gdf.to_crs("EPSG:25830")
    export_gdf.to_file(output_path, driver="GeoJSON")


def _append_state_features(
    records: List[Dict[str, Any]],
    gdf: gpd.GeoDataFrame,
    parcel_geom_25830: BaseGeometry,
    *,
    layer_key: str,
    layer_title: str,
    source_provider: str,
    category: str,
    restriction_severity: RestrictionSeverity,
    search_buffer_m: float,
) -> None:
    """Añade las geometrías dentro del buffer al listado unificado para phase1_state_layers_epsg25830.geojson."""
    gdf_25830 = _ensure_epsg25830_gdf(gdf)
    if gdf_25830.empty:
        return
    geom_col = gdf_25830.geometry.name
    for idx, row in gdf_25830.iterrows():
        geom = row.geometry
        if geom is None or geom.is_empty:
            continue
        if geom.distance(parcel_geom_25830) > search_buffer_m + 1e-6:
            continue
        attrs = _row_to_clean_dict(row, geom_col=geom_col)
        feat_name = _extract_feature_name(attrs, fallback=f"{layer_key}#{idx}")
        records.append(
            {
                "layer_key": layer_key,
                "layer_title": layer_title,
                "source_provider": source_provider,
                "category": category,
                "feature_name": feat_name,
                "restriction_severity": restriction_severity.value,
                "geometry": geom,
            }
        )


def _extract_indicator_labels(layer_res: LayerScreeningResult, fallback: str) -> List[str]:
    """Extrae etiquetas descriptivas de indicadores WFS FTV que intersectan la parcela."""
    if not layer_res.intersects:
        return []
    labels: List[str] = []
    for attrs in layer_res.intersecting_attributes:
        active_inds = [
            str(k)
            for k, v in attrs.items()
            if str(k).lower().startswith("ind_") and v not in (None, 0, 0.0, False, "", "0")
        ]
        if active_inds:
            for ind in active_inds:
                if ind not in labels:
                    labels.append(ind)
        else:
            label = _extract_feature_name(attrs, fallback=fallback)
            if label not in labels:
                labels.append(label)
    return labels or [fallback]


def run_state_screening(
    parcel_gdf_25830: gpd.GeoDataFrame,
    catalog_cfg: Dict[str, Any],
    raw_dir: Path,
    processed_dir: Path,
    force_refresh: bool = False,
) -> StateScreeningResult:
    """Ejecuta el cruce estatal completo MITECO/IEPNB, Hidrología SNCZI y Vías Pecuarias (RF-010, RF-011)."""
    search_buffer_m = 2000.0
    parcel_gdf = _ensure_epsg25830_gdf(parcel_gdf_25830)
    if parcel_gdf.empty:
        raise ValueError("parcel_gdf_25830 no contiene geometrías válidas.")
    parcel_geom_25830 = unary_union(list(parcel_gdf.geometry))

    repo_root = _infer_repo_root(raw_dir, processed_dir)
    raw_dir.mkdir(parents=True, exist_ok=True)
    processed_dir.mkdir(parents=True, exist_ok=True)
    miteco_raw_dir = raw_dir / "miteco"
    iepnb_raw_dir = raw_dir / "iepnb"
    miteco_raw_dir.mkdir(parents=True, exist_ok=True)
    iepnb_raw_dir.mkdir(parents=True, exist_ok=True)

    bbox_25830 = parcel_geom_25830.buffer(search_buffer_m).bounds
    services = catalog_cfg["services"]
    miteco_cfg = services["miteco"]
    iepnb_cfg = services["iepnb_miteco"]
    gva_cfg = services["gva_icv"]

    raw_artifacts: List[RawLayerArtifact] = []
    state_geo_records: List[Dict[str, Any]] = []

    # ------------------------------------------------------------------
    # 1. Sensibilidad MITECO: WMS multipunto (5 puntos x 2 capas) + WFS FTV
    # ------------------------------------------------------------------
    sample_pts = generate_parcel_sample_points_25830(parcel_geom_25830)
    wms_clasif_url = miteco_cfg["wms_sensibilidad_ftv_clasif"]
    wms_clasif_layer = miteco_cfg["wms_sensibilidad_ftv_clasif_layer"]
    wms_indice_url = miteco_cfg["wms_sensibilidad_ftv_indice"]
    wms_indice_layer = miteco_cfg["wms_sensibilidad_ftv_indice_layer"]

    wms_samples: List[WmsSensitivitySample] = []
    for label, x_val, y_val in sample_pts:
        clasif_path = miteco_raw_dir / f"wms_{wms_clasif_layer}_{label}.json"
        clasif_info, clasif_art = fetch_wms_getfeatureinfo_json(
            wms_url=wms_clasif_url,
            layer_name=wms_clasif_layer,
            x_epsg25830=x_val,
            y_epsg25830=y_val,
            output_path=clasif_path,
            layer_key=f"wms_{wms_clasif_layer}_{label}",
            source_agency="MITECO",
            force_refresh=force_refresh,
            repo_root=repo_root,
        )
        raw_artifacts.append(clasif_art)

        indice_path = miteco_raw_dir / f"wms_{wms_indice_layer}_{label}.json"
        indice_info, indice_art = fetch_wms_getfeatureinfo_json(
            wms_url=wms_indice_url,
            layer_name=wms_indice_layer,
            x_epsg25830=x_val,
            y_epsg25830=y_val,
            output_path=indice_path,
            layer_key=f"wms_{wms_indice_layer}_{label}",
            source_agency="MITECO",
            force_refresh=force_refresh,
            repo_root=repo_root,
        )
        raw_artifacts.append(indice_art)

        gray_val = clasif_info.get("gray_index")
        gray_int = int(gray_val) if clasif_info.get("status") == "OK" and gray_val is not None else None
        class_lbl = MITECO_GRAY_INDEX_LABELS[gray_int] if gray_int is not None else "NODATA"
        idx_raw = indice_info.get("gray_index")
        idx_float = float(idx_raw) if indice_info.get("status") == "OK" and idx_raw is not None else None

        wms_samples.append(
            WmsSensitivitySample(
                sample_label=label,
                x_epsg25830=x_val,
                y_epsg25830=y_val,
                status="OK" if gray_int is not None else "NODATA",
                gray_index=gray_int,
                class_label=class_lbl,
                sensitivity_index_value=idx_float,
            )
        )

    miteco_wfs_url = miteco_cfg["geoserver_wfs"]
    miteco_layers = miteco_cfg["layers_wfs"]
    sensitivity_specs = [
        ("ea_excl_ftv", miteco_layers["ea_excl_ftv"], "Indicador Exclusión Fotovoltaica MITECO"),
        ("ea_pond_ftv", miteco_layers["ea_pond_ftv"], "Indicador Ponderado Fotovoltaico MITECO"),
    ]
    sensitivity_indicator_layers: List[LayerScreeningResult] = []
    for layer_key, type_name, layer_title in sensitivity_specs:
        out_path = miteco_raw_dir / f"{layer_key}.json"
        gdf_raw, art = fetch_wfs_geojson_layer(
            wfs_url=miteco_wfs_url,
            type_name=type_name,
            bbox_25830=bbox_25830,
            output_path=out_path,
            layer_key=layer_key,
            source_agency="MITECO",
            force_refresh=force_refresh,
            repo_root=repo_root,
        )
        raw_artifacts.append(art)
        gdf_eval = filter_active_sensitivity_indicators(gdf_raw)
        res = compute_layer_intersection_metrics(
            parcel_geom_25830,
            gdf_eval,
            layer_key=layer_key,
            layer_name=type_name,
            source_agency="MITECO",
            category="Sensibilidad Ambiental",
            search_buffer_m=search_buffer_m,
            restriction_severity_on_intersect=RestrictionSeverity.CONDITIONAL,
            raw_artifact_paths=[art.raw_file_path],
        )
        sensitivity_indicator_layers.append(res)
        _append_state_features(
            state_geo_records,
            gdf_eval,
            parcel_geom_25830,
            layer_key=layer_key,
            layer_title=layer_title,
            source_provider="MITECO",
            category="Sensibilidad Ambiental",
            restriction_severity=res.restriction_severity,
            search_buffer_m=search_buffer_m,
        )

    excl_labels = _extract_indicator_labels(
        sensitivity_indicator_layers[0], "evaluacionambiental:ea_indicador_excl_ftv"
    )
    pond_labels = _extract_indicator_labels(
        sensitivity_indicator_layers[1], "evaluacionambiental:ea_indicador_pond_ftv"
    )
    miteco_sensitivity = evaluate_miteco_sensitivity(
        wms_samples,
        exclusion_indicators_intersecting=excl_labels,
        weighted_indicators_intersecting=pond_labels,
    )

    # ------------------------------------------------------------------
    # 2. IEPNB: Biodiversidad y Montes (RN2000, ENP, IBAs, Montes Públicos, MFE25)
    # ------------------------------------------------------------------
    iepnb_wfs_url = iepnb_cfg["geoserver_wfs"]
    iepnb_layers = iepnb_cfg["layers_wfs"]
    bio_forest_specs = [
        (
            "red_natura_2000",
            iepnb_layers["red_natura_2000"],
            "Red Natura 2000 (LIC/ZEC/ZEPA)",
            "Biodiversidad",
            RestrictionSeverity.HARD_EXCLUSION,
            500.0,
            False,
        ),
        (
            "enp",
            iepnb_layers["enp"],
            "Espacios Naturales Protegidos (ENP)",
            "Biodiversidad",
            RestrictionSeverity.HARD_EXCLUSION,
            500.0,
            False,
        ),
        (
            "ibas",
            iepnb_layers["ibas"],
            "Áreas Importantes para las Aves (IBAs)",
            "Biodiversidad",
            RestrictionSeverity.CONDITIONAL,
            None,
            False,
        ),
        (
            "propiedad_montes",
            iepnb_layers["propiedad_montes"],
            "Montes Públicos y Catalogados",
            "Forestal",
            RestrictionSeverity.HARD_EXCLUSION,
            None,
            False,
        ),
        (
            "mfe25_uso",
            iepnb_layers["mfe25_uso"],
            "Mapa Forestal de España MFE25 (Usos Forestales)",
            "Forestal",
            RestrictionSeverity.HARD_EXCLUSION,
            None,
            True,
        ),
    ]

    biodiversity_and_forest_layers: List[LayerScreeningResult] = []
    for layer_key, type_name, layer_title, category, sev, prox_dist, is_mfe25 in bio_forest_specs:
        out_path = iepnb_raw_dir / f"{layer_key}.json"
        gdf_raw, art = fetch_wfs_geojson_layer(
            wfs_url=iepnb_wfs_url,
            type_name=type_name,
            bbox_25830=bbox_25830,
            output_path=out_path,
            layer_key=layer_key,
            source_agency="IEPNB",
            force_refresh=force_refresh,
            repo_root=repo_root,
        )
        raw_artifacts.append(art)
        gdf_eval = filter_mfe25_forest_features(gdf_raw) if is_mfe25 else gdf_raw
        res = compute_layer_intersection_metrics(
            parcel_geom_25830,
            gdf_eval,
            layer_key=layer_key,
            layer_name=type_name,
            source_agency="IEPNB",
            category=category,
            search_buffer_m=search_buffer_m,
            restriction_severity_on_intersect=sev,
            nearby_conditional_distance_m=prox_dist,
            raw_artifact_paths=[art.raw_file_path],
        )
        biodiversity_and_forest_layers.append(res)
        _append_state_features(
            state_geo_records,
            gdf_eval,
            parcel_geom_25830,
            layer_key=layer_key,
            layer_title=layer_title,
            source_provider="IEPNB",
            category=category,
            restriction_severity=res.restriction_severity,
            search_buffer_m=search_buffer_m,
        )

    # ------------------------------------------------------------------
    # 3. MITECO Hidrología (DPH, SNCZI Q10/Q100/Q500/ZFP y rios_mdt100)
    # ------------------------------------------------------------------
    hydro_specs = [
        (
            "dph_deslindado",
            miteco_layers["dph_deslindado"],
            "Dominio Público Hidráulico Deslindado",
            RestrictionSeverity.HARD_EXCLUSION,
            100.0,
        ),
        (
            "dph_estimado",
            miteco_layers["dph_estimado"],
            "Dominio Público Hidráulico Estimado",
            RestrictionSeverity.HARD_EXCLUSION,
            100.0,
        ),
        (
            "snczi_zfp",
            miteco_layers["snczi_zfp"],
            "SNCZI Zona de Flujo Preferente (ZFP)",
            RestrictionSeverity.HARD_EXCLUSION,
            None,
        ),
        (
            "snczi_q10",
            miteco_layers["snczi_q10"],
            "SNCZI Lámina Inundación T=10 años (Q10)",
            RestrictionSeverity.HARD_EXCLUSION,
            None,
        ),
        (
            "snczi_q100",
            miteco_layers["snczi_q100"],
            "SNCZI Lámina Inundación T=100 años (Q100)",
            RestrictionSeverity.CONDITIONAL,
            None,
        ),
        (
            "snczi_q500",
            miteco_layers["snczi_q500"],
            "SNCZI Lámina Inundación T=500 años (Q500)",
            RestrictionSeverity.CONDITIONAL,
            None,
        ),
        (
            "rios_mdt100",
            miteco_layers["rios_mdt100"],
            "Red Hidrográfica MITECO (rios_mdt100)",
            RestrictionSeverity.CONDITIONAL,
            100.0,
        ),
    ]

    hydrology_layers: List[LayerScreeningResult] = []
    for layer_key, type_name, layer_title, sev, prox_dist in hydro_specs:
        out_path = miteco_raw_dir / f"{layer_key}.json"
        gdf, art = fetch_wfs_geojson_layer(
            wfs_url=miteco_wfs_url,
            type_name=type_name,
            bbox_25830=bbox_25830,
            output_path=out_path,
            layer_key=layer_key,
            source_agency="MITECO",
            force_refresh=force_refresh,
            repo_root=repo_root,
        )
        raw_artifacts.append(art)
        res = compute_layer_intersection_metrics(
            parcel_geom_25830,
            gdf,
            layer_key=layer_key,
            layer_name=type_name,
            source_agency="MITECO",
            category="Hidrología",
            search_buffer_m=search_buffer_m,
            restriction_severity_on_intersect=sev,
            nearby_conditional_distance_m=prox_dist,
            raw_artifact_paths=[art.raw_file_path],
        )
        hydrology_layers.append(res)
        _append_state_features(
            state_geo_records,
            gdf,
            parcel_geom_25830,
            layer_key=layer_key,
            layer_title=layer_title,
            source_provider="MITECO",
            category="Hidrología",
            restriction_severity=res.restriction_severity,
            search_buffer_m=search_buffer_m,
        )

    # ------------------------------------------------------------------
    # 4. Vías Pecuarias: IEPNB rgvp_2024 + ICV REST forestal/MapServer/9
    # ------------------------------------------------------------------
    rgvp_path = iepnb_raw_dir / "vias_pecuarias.json"
    rgvp_gdf, rgvp_art = fetch_wfs_geojson_layer(
        wfs_url=iepnb_wfs_url,
        type_name=iepnb_layers["vias_pecuarias"],
        bbox_25830=bbox_25830,
        output_path=rgvp_path,
        layer_key="vias_pecuarias",
        source_agency="IEPNB",
        force_refresh=force_refresh,
        repo_root=repo_root,
    )
    raw_artifacts.append(rgvp_art)

    icv_vp_path = raw_dir / "icv_vias_pecuarias_rest.json"
    icv_payload, icv_art = fetch_arcgis_rest_layer(
        service_url=gva_cfg["rest_forestal"],
        layer_id=int(gva_cfg["layers_rest_forestal"]["vias_pecuarias_id"]),
        bbox_25830=bbox_25830,
        output_path=icv_vp_path,
        layer_key="icv_vias_pecuarias_9",
        layer_name="tm_medio_ambiente/forestal/MapServer/9",
        source_agency="GVA_ICV",
        force_refresh=force_refresh,
        repo_root=repo_root,
    )
    raw_artifacts.append(icv_art)

    from fv_dani.regulatory.ogc_clients import parse_esri_json_to_gdf

    icv_vp_gdf = parse_esri_json_to_gdf(icv_payload, target_crs="EPSG:25830")

    rgvp_layer_res = compute_layer_intersection_metrics(
        parcel_geom_25830,
        rgvp_gdf,
        layer_key="vias_pecuarias",
        layer_name=iepnb_layers["vias_pecuarias"],
        source_agency="IEPNB",
        category="Vías Pecuarias",
        search_buffer_m=search_buffer_m,
        restriction_severity_on_intersect=RestrictionSeverity.HARD_EXCLUSION,
        nearby_conditional_distance_m=37.5,
        raw_artifact_paths=[rgvp_art.raw_file_path],
    )
    icv_vp_layer_res = compute_layer_intersection_metrics(
        parcel_geom_25830,
        icv_vp_gdf,
        layer_key="icv_vias_pecuarias_9",
        layer_name="tm_medio_ambiente/forestal/MapServer/9",
        source_agency="GVA_ICV",
        category="Vías Pecuarias",
        search_buffer_m=search_buffer_m,
        restriction_severity_on_intersect=RestrictionSeverity.HARD_EXCLUSION,
        nearby_conditional_distance_m=37.5,
        raw_artifact_paths=[icv_art.raw_file_path],
    )
    drove_road_layers = [rgvp_layer_res, icv_vp_layer_res]

    _append_state_features(
        state_geo_records,
        rgvp_gdf,
        parcel_geom_25830,
        layer_key="vias_pecuarias",
        layer_title="Red General de Vías Pecuarias (IEPNB)",
        source_provider="IEPNB",
        category="Vías Pecuarias",
        restriction_severity=rgvp_layer_res.restriction_severity,
        search_buffer_m=search_buffer_m,
    )
    _append_state_features(
        state_geo_records,
        icv_vp_gdf,
        parcel_geom_25830,
        layer_key="icv_vias_pecuarias_9",
        layer_title="Vías Pecuarias Comunitat Valenciana (ICV MapServer/9)",
        source_provider="GVA_ICV",
        category="Vías Pecuarias",
        restriction_severity=icv_vp_layer_res.restriction_severity,
        search_buffer_m=search_buffer_m,
    )

    (
        drove_roads_detected,
        bands_gdf,
        benabal_verified,
        benabal_overlap_m2,
        benabal_summary,
    ) = evaluate_drove_roads_and_benabal(
        parcel_geom_25830=parcel_geom_25830,
        rgvp_gdf_25830=rgvp_gdf,
        icv_gdf_25830=icv_vp_gdf,
        search_buffer_m=search_buffer_m,
    )

    # ------------------------------------------------------------------
    # 5. Exportar GeoJSONs y JSON consolidado StateScreeningResult
    # ------------------------------------------------------------------
    state_layers_path = processed_dir / "phase1_state_layers_epsg25830.geojson"
    if state_geo_records:
        state_layers_gdf = gpd.GeoDataFrame(
            state_geo_records, geometry="geometry", crs="EPSG:25830"
        )[STATE_LAYERS_COLUMNS]
    else:
        state_layers_gdf = gpd.GeoDataFrame(
            columns=STATE_LAYERS_COLUMNS, geometry="geometry", crs="EPSG:25830"
        )
    _write_geojson_25830(state_layers_gdf, state_layers_path, STATE_LAYERS_COLUMNS)

    bands_path = processed_dir / "phase1_drove_roads_bands_epsg25830.geojson"
    _write_geojson_25830(bands_gdf, bands_path, DROVE_ROADS_BANDS_COLUMNS)

    result = StateScreeningResult(
        crs="EPSG:25830",
        search_buffer_m=search_buffer_m,
        miteco_sensitivity=miteco_sensitivity,
        sensitivity_indicator_layers=sensitivity_indicator_layers,
        biodiversity_and_forest_layers=biodiversity_and_forest_layers,
        hydrology_layers=hydrology_layers,
        drove_road_layers=drove_road_layers,
        drove_roads_detected=drove_roads_detected,
        canada_de_benabal_verified=benabal_verified,
        benabal_band_overlap_m2=benabal_overlap_m2,
        canada_de_benabal_summary=benabal_summary,
        raw_artifacts=raw_artifacts,
        state_layers_geojson_path=_path_for_contract(state_layers_path, repo_root),
        drove_roads_bands_geojson_path=_path_for_contract(bands_path, repo_root),
    )

    out_json_path = processed_dir / "phase1_state_screening.json"
    out_json_path.write_text(result.model_dump_json(indent=2), encoding="utf-8")

    return result
