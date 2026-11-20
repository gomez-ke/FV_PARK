"""Cálculo de retranqueos físicos y envolventes edificables netas B1 y B2 en EPSG:25830 (RF-020)."""

from __future__ import annotations

from dataclasses import dataclass
import json
import os
from pathlib import Path
import re
import tempfile
from typing import Any, Dict, Iterable, List, Mapping, Optional

import geopandas as gpd
from pyproj import CRS
from shapely.geometry import GeometryCollection, MultiPolygon, Polygon
from shapely.geometry.base import BaseGeometry
from shapely.ops import unary_union
from shapely.validation import make_valid
import yaml

from fv_dani.schemas import GateVerdict, ScenarioEnvelopeMetrics, SetbacksAnalysisResult


CRS_METRIC = "EPSG:25830"
_AREA_EPSILON_M2 = 1e-4
_VIAL_REFCAT_PATTERN = re.compile(r"090\d{2}$")

SETBACKS_COLUMNS = ["zone_type", "description", "area_m2", "area_ha", "geometry"]
NET_ENVELOPE_COLUMNS = ["scenario_id", "part_id", "area_m2", "area_ha", "pct_of_parcel", "geometry"]


@dataclass(frozen=True)
class NetEnvelopesComputation:
    """Resultado completo en memoria de compute_net_envelopes_25830."""

    parcel_gross_area_m2: float
    mfe25_overlap_area_m2: float
    mfe50_overlap_area_m2: float
    mfe_union_area_m2: float
    scenario_b1: ScenarioEnvelopeMetrics
    scenario_b2: ScenarioEnvelopeMetrics
    setbacks_gdf: gpd.GeoDataFrame
    net_b1_gdf: gpd.GeoDataFrame
    net_b2_gdf: gpd.GeoDataFrame
    detected_vial_neighbor_refs: List[str]
    detected_road_names: List[str]


def _repair_valid_geom(geom: Optional[BaseGeometry]) -> Optional[BaseGeometry]:
    if geom is None or geom.is_empty:
        return None
    if not geom.is_valid:
        geom = make_valid(geom)
    return None if geom is None or geom.is_empty else geom


def _extract_polygonal_geometry(geom: Optional[BaseGeometry]) -> Optional[BaseGeometry]:
    """Extrae únicamente componentes poligonales válidas con área > _AREA_EPSILON_M2."""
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
        return sorted(
            (p for p in poly_geom.geoms if not p.is_empty and p.area > _AREA_EPSILON_M2),
            key=lambda p: p.area,
            reverse=True,
        )
    return []


def _is_epsg25830(crs_value: Any) -> bool:
    parsed = CRS.from_user_input(crs_value)
    return parsed.to_epsg() == 25830 or parsed == CRS.from_epsg(25830)


def _ensure_epsg25830_gdf(
    gdf: Optional[gpd.GeoDataFrame],
    *,
    layer_label: str,
    allow_reproject: bool = True,
) -> gpd.GeoDataFrame:
    """Valida CRS explícito EPSG:25830 (reproyecta si procede o lanza ValueError si falta o está prohibido)."""
    if gdf is None:
        return gpd.GeoDataFrame(geometry=[], crs=CRS_METRIC)
    if gdf.crs is None:
        raise ValueError(
            f"La capa '{layer_label}' carece de CRS explícito; se requiere EPSG:25830 antes de operar."
        )
    work = gdf.copy()
    if not _is_epsg25830(work.crs):
        if not allow_reproject:
            raise ValueError(
                f"La capa '{layer_label}' está en {work.crs}, prohibido para cálculos métricos: "
                "se exige EPSG:25830."
            )
        work = work.to_crs(CRS_METRIC)

    valid_mask = work.geometry.notna() & (~work.geometry.is_empty)
    work = work.loc[valid_mask].copy()
    if len(work) == 0:
        cols = [c for c in work.columns if c != work.geometry.name]
        return gpd.GeoDataFrame(columns=cols + ["geometry"], geometry="geometry", crs=CRS_METRIC)
    if work.geometry.name != "geometry":
        work = work.rename_geometry("geometry")
    return work.reset_index(drop=True)


def _filter_mfe_layer(gdf: gpd.GeoDataFrame, expected_layer_key: str) -> gpd.GeoDataFrame:
    if len(gdf) == 0 or "layer_key" not in gdf.columns:
        return gdf
    keys = set(gdf["layer_key"].dropna().astype(str))
    if expected_layer_key in keys:
        return gdf[gdf["layer_key"].astype(str) == expected_layer_key].copy()
    if len(keys) > 1:
        return gdf.iloc[0:0].copy()
    return gdf


def _is_vial_row(row: Mapping[str, Any]) -> bool:
    for col in ("cadastral_reference_14", "cadastral_reference_20", "refcat"):
        val = row.get(col)
        if val is not None and _VIAL_REFCAT_PATTERN.search(str(val).strip()):
            return True
    label_val = row.get("label")
    if label_val is not None and re.fullmatch(r"090\d{2}", str(label_val).strip()):
        return True
    for bool_col in ("is_vial", "is_road"):
        raw = row.get(bool_col)
        if isinstance(raw, bool) and raw:
            return True
        if isinstance(raw, (int, float)) and raw == 1:
            return True
        if isinstance(raw, str) and raw.strip().lower() in {"true", "1", "si", "sí", "yes"}:
            return True
    for text_col in ("road_type", "zone_type", "uso", "tipo", "land_use", "description"):
        val = row.get(text_col)
        if val is not None and any(tok in str(val).lower() for tok in ("vial", "viario", "camino", "carretera")):
            return True
    return False


def detect_road_public_domain_neighbors(neighbors_gdf: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    """Filtra parcelas vecinas correspondientes a dominio público viario (090xx o atributo de vial)."""
    if len(neighbors_gdf) == 0:
        return neighbors_gdf.copy()
    mask = [_is_vial_row(row) for _, row in neighbors_gdf.iterrows()]
    return neighbors_gdf.loc[mask].copy()


def extract_cadastral_building_area_m2(ovc_payload: Mapping[str, Any]) -> float:
    """Extrae la superficie construida (m²) declarada en el JSON OVC DNPRC."""
    bico = ovc_payload.get("consulta_dnprcResult", {}).get("bico", {})
    if not isinstance(bico, Mapping):
        return 0.0

    lcons = bico.get("lcons")
    if isinstance(lcons, Mapping):
        lcons_items: List[Any] = [lcons]
    elif isinstance(lcons, list):
        lcons_items = lcons
    else:
        lcons_items = []

    total_m2 = 0.0
    for item in lcons_items:
        if not isinstance(item, Mapping):
            continue
        stl = item.get("dfcons", {}).get("stl")
        if stl is not None and str(stl).strip() != "":
            total_m2 += float(stl)

    if total_m2 > 0.0:
        return round(total_m2, 2)

    sfc = bico.get("bi", {}).get("debi", {}).get("sfc")
    if sfc is not None and str(sfc).strip() != "":
        return round(float(sfc), 2)
    return 0.0


def _union_clipped_area(geoms: Iterable[BaseGeometry], clip_poly: BaseGeometry) -> Optional[BaseGeometry]:
    valid = [_repair_valid_geom(g) for g in geoms]
    valid = [g for g in valid if g is not None]
    if not valid:
        return None
    merged = _repair_valid_geom(unary_union(valid))
    if merged is None:
        return None
    return _extract_polygonal_geometry(merged.intersection(clip_poly))


def _build_envelope_gdf(
    geom: Optional[BaseGeometry],
    *,
    scenario_id: str,
    parcel_raw_area_m2: float,
    decimals: int,
) -> tuple[gpd.GeoDataFrame, int]:
    parts = _split_polygons(geom)
    if not parts:
        empty_gdf = gpd.GeoDataFrame(
            columns=NET_ENVELOPE_COLUMNS,
            geometry="geometry",
            crs=CRS_METRIC,
        )
        return empty_gdf, 0

    records: List[Dict[str, Any]] = []
    for idx, poly in enumerate(parts, start=1):
        area_raw = float(poly.area)
        records.append(
            {
                "scenario_id": scenario_id,
                "part_id": f"{scenario_id}_PART_{idx:02d}",
                "area_m2": round(area_raw, decimals),
                "area_ha": round(area_raw / 10000.0, 6),
                "pct_of_parcel": round(min(100.0, (area_raw / parcel_raw_area_m2) * 100.0), 2),
                "geometry": poly,
            }
        )
    gdf = gpd.GeoDataFrame(records, columns=NET_ENVELOPE_COLUMNS, geometry="geometry", crs=CRS_METRIC)
    return gdf, len(parts)


def compute_net_envelopes_25830(
    parcel_gdf: gpd.GeoDataFrame,
    *,
    neighbors_gdf: Optional[gpd.GeoDataFrame] = None,
    roads_gdf: Optional[gpd.GeoDataFrame] = None,
    mfe25_gdf: Optional[gpd.GeoDataFrame] = None,
    mfe50_gdf: Optional[gpd.GeoDataFrame] = None,
    setback_boundaries_m: float = 5.0,
    setback_roads_m: float = 10.0,
    allow_reproject: bool = True,
    b1_geojson_path: str = "data/processed/phase2_net_b1_epsg25830.geojson",
    b2_geojson_path: str = "data/processed/phase2_net_b2_epsg25830.geojson",
) -> NetEnvelopesComputation:
    """Calcula en EPSG:25830 los retranqueos físicos B1 y la resta forestal MFE B2 sin doble conteo."""
    if setback_boundaries_m < 0.0 or setback_roads_m < 0.0:
        raise ValueError("Los retranqueos (linderos y viario) deben ser >= 0.0 m.")

    parcel_25830 = _ensure_epsg25830_gdf(
        parcel_gdf, layer_label="parcel", allow_reproject=allow_reproject
    )
    parcel_poly = _extract_polygonal_geometry(
        unary_union(list(parcel_25830.geometry)) if len(parcel_25830) > 0 else None
    )
    if parcel_poly is None or parcel_poly.area <= 0.0:
        raise ValueError("La geometría de la parcela en EPSG:25830 debe ser poligonal válida con área > 0.")

    neighbors_25830 = _ensure_epsg25830_gdf(
        neighbors_gdf, layer_label="neighbors", allow_reproject=allow_reproject
    )
    roads_25830 = _ensure_epsg25830_gdf(
        roads_gdf, layer_label="roads", allow_reproject=allow_reproject
    )
    mfe25_25830 = _filter_mfe_layer(
        _ensure_epsg25830_gdf(mfe25_gdf, layer_label="mfe25", allow_reproject=allow_reproject),
        "mfe25_uso",
    )
    mfe50_25830 = _filter_mfe_layer(
        _ensure_epsg25830_gdf(mfe50_gdf, layer_label="mfe50", allow_reproject=allow_reproject),
        "gva_forestal_mfe50_41",
    )

    # 1. Retranqueo perimetral a linderos (buffer negativo)
    inner_after_boundary = (
        _extract_polygonal_geometry(parcel_poly.buffer(-setback_boundaries_m))
        if setback_boundaries_m > 0.0
        else parcel_poly
    )

    # 2. Detección de viales (090xx / atributos en vecinos + viales OSM dentro del radio viario)
    vial_neighbors = detect_road_public_domain_neighbors(neighbors_25830)
    if len(vial_neighbors) > 0 and setback_roads_m > 0.0:
        near_vials = vial_neighbors[vial_neighbors.geometry.distance(parcel_poly) <= setback_roads_m].copy()
    else:
        near_vials = vial_neighbors.iloc[0:0].copy()

    if len(roads_25830) > 0 and setback_roads_m > 0.0:
        near_roads = roads_25830[roads_25830.geometry.distance(parcel_poly) <= setback_roads_m].copy()
    else:
        near_roads = roads_25830.iloc[0:0].copy()

    detected_vial_refs: List[str] = []
    for _, row in near_vials.iterrows():
        ref = row.get("cadastral_reference_14") or row.get("cadastral_reference_20") or row.get("label") or "VIAL"
        if str(ref) not in detected_vial_refs:
            detected_vial_refs.append(str(ref))

    detected_road_names: List[str] = []
    for _, row in near_roads.iterrows():
        rname = row.get("road_name") or row.get("road_type") or row.get("osm_id")
        if rname is not None and str(rname).strip() and str(rname) not in detected_road_names:
            detected_road_names.append(str(rname))

    road_sources = list(near_vials.geometry) + list(near_roads.geometry)
    road_exclusion: Optional[BaseGeometry] = None
    if road_sources and setback_roads_m > 0.0:
        road_union = _repair_valid_geom(unary_union(road_sources))
        if road_union is not None:
            road_exclusion = _extract_polygonal_geometry(road_union.buffer(setback_roads_m))

    # 3. Envolvente neta B1 (descuento viario adicional neto sin doble conteo)
    if inner_after_boundary is None:
        net_b1_geom: Optional[BaseGeometry] = None
    elif road_exclusion is None:
        net_b1_geom = inner_after_boundary
    else:
        net_b1_geom = _extract_polygonal_geometry(inner_after_boundary.difference(road_exclusion))

    # 4. Solapes MFE25/MFE50 sobre la parcela y envolvente neta B2 = B1 - (MFE25 ∪ MFE50)
    mfe25_clipped = _union_clipped_area(mfe25_25830.geometry, parcel_poly)
    mfe50_clipped = _union_clipped_area(mfe50_25830.geometry, parcel_poly)
    mfe_geoms = [g for g in (mfe25_clipped, mfe50_clipped) if g is not None]
    mfe_union_clipped: Optional[BaseGeometry] = (
        _extract_polygonal_geometry(unary_union(mfe_geoms).intersection(parcel_poly)) if mfe_geoms else None
    )

    if net_b1_geom is None:
        net_b2_geom: Optional[BaseGeometry] = None
    elif mfe_union_clipped is None:
        net_b2_geom = net_b1_geom
    else:
        net_b2_geom = _extract_polygonal_geometry(net_b1_geom.difference(mfe_union_clipped))

    # 5. Contabilidad superficial consistente (precisión uniforme para evitar descuadres de redondeo)
    raw_gross = float(parcel_poly.area)
    raw_inner = float(inner_after_boundary.area) if inner_after_boundary is not None else 0.0
    raw_b1 = float(net_b1_geom.area) if net_b1_geom is not None else 0.0
    raw_b2 = float(net_b2_geom.area) if net_b2_geom is not None else 0.0
    raw_mfe25 = float(mfe25_clipped.area) if mfe25_clipped is not None else 0.0
    raw_mfe50 = float(mfe50_clipped.area) if mfe50_clipped is not None else 0.0
    raw_mfe_union = float(mfe_union_clipped.area) if mfe_union_clipped is not None else 0.0

    positive_raws = [v for v in (raw_gross, raw_inner, raw_b1, raw_b2, raw_mfe25, raw_mfe50, raw_mfe_union) if v > 0.0]
    decimals = 4 if any(v < 0.01 for v in positive_raws) else 2

    gross_m2 = round(raw_gross, decimals)
    inner_m2 = min(round(raw_inner, decimals), gross_m2)
    b1_m2 = min(round(raw_b1, decimals), inner_m2)
    b2_m2 = min(round(raw_b2, decimals), b1_m2)

    boundary_excluded_m2 = round(max(0.0, gross_m2 - inner_m2), decimals)
    road_excluded_m2 = round(max(0.0, inner_m2 - b1_m2), decimals)
    mfe_excluded_m2 = round(max(0.0, b1_m2 - b2_m2), decimals)

    mfe25_overlap_m2 = min(round(raw_mfe25, decimals), gross_m2)
    mfe50_overlap_m2 = min(round(raw_mfe50, decimals), gross_m2)
    mfe_union_m2 = min(round(raw_mfe_union, decimals), gross_m2)

    # 6. Construcción de GeoDataFrames de salida en EPSG:25830
    net_b1_gdf, b1_poly_count = _build_envelope_gdf(
        net_b1_geom, scenario_id="B1", parcel_raw_area_m2=raw_gross, decimals=decimals
    )
    net_b2_gdf, b2_poly_count = _build_envelope_gdf(
        net_b2_geom, scenario_id="B2", parcel_raw_area_m2=raw_gross, decimals=decimals
    )

    setback_records: List[Dict[str, Any]] = []
    boundary_strip = (
        _extract_polygonal_geometry(parcel_poly.difference(inner_after_boundary))
        if inner_after_boundary is not None
        else parcel_poly
    )
    if boundary_strip is not None and boundary_excluded_m2 > 0.0:
        setback_records.append(
            {
                "zone_type": "BOUNDARY_SETBACK",
                "description": f"Retranqueo perimetral a linderos ({setback_boundaries_m:.1f} m)",
                "area_m2": boundary_excluded_m2,
                "area_ha": round(boundary_excluded_m2 / 10000.0, 6),
                "geometry": boundary_strip,
            }
        )

    if inner_after_boundary is not None and road_excluded_m2 > 0.0:
        road_strip = (
            _extract_polygonal_geometry(inner_after_boundary.difference(net_b1_geom))
            if net_b1_geom is not None
            else inner_after_boundary
        )
        if road_strip is not None:
            vial_desc = ", ".join(detected_vial_refs + detected_road_names) or "viales próximos"
            setback_records.append(
                {
                    "zone_type": "ROAD_SETBACK",
                    "description": (
                        f"Retranqueo viario adicional neto ({setback_roads_m:.1f} m respecto a {vial_desc})"
                    ),
                    "area_m2": road_excluded_m2,
                    "area_ha": round(road_excluded_m2 / 10000.0, 6),
                    "geometry": road_strip,
                }
            )

    if net_b1_geom is not None and mfe_excluded_m2 > 0.0:
        mfe_strip = (
            _extract_polygonal_geometry(net_b1_geom.difference(net_b2_geom))
            if net_b2_geom is not None
            else net_b1_geom
        )
        if mfe_strip is not None:
            setback_records.append(
                {
                    "zone_type": "MFE_FOREST_EXCLUSION",
                    "description": "Mancha forestal oficial MFE25 ∪ MFE50 descontada en Escenario B2 sobre B1",
                    "area_m2": mfe_excluded_m2,
                    "area_ha": round(mfe_excluded_m2 / 10000.0, 6),
                    "geometry": mfe_strip,
                }
            )

    setbacks_gdf = (
        gpd.GeoDataFrame(setback_records, columns=SETBACKS_COLUMNS, geometry="geometry", crs=CRS_METRIC)
        if setback_records
        else gpd.GeoDataFrame(columns=SETBACKS_COLUMNS, geometry="geometry", crs=CRS_METRIC)
    )

    scenario_b1 = ScenarioEnvelopeMetrics(
        scenario_id="B1",
        scenario_name=(
            f"Escenario B1 (Retranqueo linderos {setback_boundaries_m:.1f} m + viario {setback_roads_m:.1f} m)"
        ),
        crs=CRS_METRIC,
        parcel_gross_area_m2=gross_m2,
        boundary_setback_m=setback_boundaries_m,
        road_setback_m=setback_roads_m,
        boundary_excluded_area_m2=boundary_excluded_m2,
        road_excluded_area_m2=road_excluded_m2,
        mfe_forest_excluded_area_m2=0.0,
        net_area_m2=b1_m2,
        net_area_ha=round(b1_m2 / 10000.0, 6),
        net_area_pct_of_parcel=round(min(100.0, (b1_m2 / gross_m2) * 100.0), 2) if b1_m2 > 0.0 else 0.0,
        polygon_count=b1_poly_count,
        is_empty=(b1_poly_count == 0 or b1_m2 <= 0.0),
        geojson_path=b1_geojson_path,
    )

    scenario_b2 = ScenarioEnvelopeMetrics(
        scenario_id="B2",
        scenario_name=(
            f"Escenario B2 (B1 menos mancha forestal MFE25 ∪ MFE50)"
        ),
        crs=CRS_METRIC,
        parcel_gross_area_m2=gross_m2,
        boundary_setback_m=setback_boundaries_m,
        road_setback_m=setback_roads_m,
        boundary_excluded_area_m2=boundary_excluded_m2,
        road_excluded_area_m2=road_excluded_m2,
        mfe_forest_excluded_area_m2=mfe_excluded_m2,
        net_area_m2=b2_m2,
        net_area_ha=round(b2_m2 / 10000.0, 6),
        net_area_pct_of_parcel=round(min(100.0, (b2_m2 / gross_m2) * 100.0), 2) if b2_m2 > 0.0 else 0.0,
        polygon_count=b2_poly_count,
        is_empty=(b2_poly_count == 0 or b2_m2 <= 0.0),
        geojson_path=b2_geojson_path,
    )

    return NetEnvelopesComputation(
        parcel_gross_area_m2=gross_m2,
        mfe25_overlap_area_m2=mfe25_overlap_m2,
        mfe50_overlap_area_m2=mfe50_overlap_m2,
        mfe_union_area_m2=mfe_union_m2,
        scenario_b1=scenario_b1,
        scenario_b2=scenario_b2,
        setbacks_gdf=setbacks_gdf,
        net_b1_gdf=net_b1_gdf,
        net_b2_gdf=net_b2_gdf,
        detected_vial_neighbor_refs=detected_vial_refs,
        detected_road_names=detected_road_names,
    )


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
    """Exporta GeoJSON en EPSG:25830 de forma atómica garantizando FeatureCollection válido incluso vacío."""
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
        raise ValueError(f"No se puede exportar '{output_path.name}' sin CRS explícito.")
    if not _is_epsg25830(export_gdf.crs):
        export_gdf = export_gdf.to_crs(CRS_METRIC)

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


def run_setbacks_analysis(repo_root: Path) -> SetbacksAnalysisResult:
    """Ejecuta de forma no destructiva el cálculo B1/B2 (RF-020) y persiste GeoJSON y resumen JSON."""
    params_path = repo_root / "config" / "project_params.yaml"
    phase1_summary_path = repo_root / "data" / "processed" / "phase1_summary.json"
    if not params_path.is_file():
        raise FileNotFoundError(f"Falta configuración requerida: {params_path}")
    if not phase1_summary_path.is_file():
        raise FileNotFoundError(f"Falta resumen de Fase 1 requerido: {phase1_summary_path}")

    params = yaml.safe_load(params_path.read_text(encoding="utf-8")) or {}
    rc20 = str(params["project"]["cadastral_reference"])
    rc14 = rc20[:14]
    thresholds = params["technical_thresholds"]
    setback_boundaries_m = float(thresholds["default_setback_boundaries_m"])
    setback_roads_m = float(thresholds["default_setback_roads_m"])

    phase1_data = json.loads(phase1_summary_path.read_text(encoding="utf-8"))
    phase1_verdict = GateVerdict(phase1_data["gate1"]["overall_verdict"])
    phase1_net_free_m2 = float(phase1_data["gate1"]["net_free_area_after_phase1_m2"])

    parcel_rel = phase1_data.get("parcel_geojson_path") or f"data/processed/parcel_{rc20}_epsg25830.geojson"
    state_rel = phase1_data["state_screening"]["state_layers_geojson_path"]
    gva_rel = phase1_data["gva_screening"]["gva_layers_geojson_path"]

    phase0_summary_path = repo_root / "data" / "processed" / "phase0_summary.json"
    if phase0_summary_path.is_file():
        phase0_data = json.loads(phase0_summary_path.read_text(encoding="utf-8"))
        neighbors_rel = phase0_data["access_and_adjacency"]["neighbors_geojson_path"]
        roads_rel = phase0_data["access_and_adjacency"]["roads_geojson_path"]
        ovc_rel = phase0_data["parcel"]["raw_ovc_json_path"]
    else:
        neighbors_rel = f"data/processed/neighbors_{rc14}_epsg25830.geojson"
        roads_rel = f"data/processed/roads_{rc14}_epsg25830.geojson"
        ovc_rel = f"data/raw/catastro/ovc_dnprc_{rc20}.json"

    for req_rel in (parcel_rel, state_rel, gva_rel, neighbors_rel, roads_rel, ovc_rel):
        req_path = repo_root / req_rel
        if not req_path.is_file():
            raise FileNotFoundError(f"Falta artefacto de entrada requerido para RF-020: {req_path}")

    parcel_gdf = gpd.read_file(repo_root / parcel_rel)
    neighbors_gdf = gpd.read_file(repo_root / neighbors_rel)
    roads_gdf = gpd.read_file(repo_root / roads_rel)
    state_gdf = gpd.read_file(repo_root / state_rel)
    gva_gdf = gpd.read_file(repo_root / gva_rel)

    mfe25_gdf = (
        state_gdf[state_gdf["layer_key"] == "mfe25_uso"].copy()
        if "layer_key" in state_gdf.columns
        else state_gdf
    )
    mfe50_gdf = (
        gva_gdf[gva_gdf["layer_key"] == "gva_forestal_mfe50_41"].copy()
        if "layer_key" in gva_gdf.columns
        else gva_gdf
    )

    ovc_payload = json.loads((repo_root / ovc_rel).read_text(encoding="utf-8"))
    building_area_m2 = extract_cadastral_building_area_m2(ovc_payload)

    setbacks_rel = "data/processed/phase2_setbacks_epsg25830.geojson"
    b1_rel = "data/processed/phase2_net_b1_epsg25830.geojson"
    b2_rel = "data/processed/phase2_net_b2_epsg25830.geojson"
    summary_rel = "data/processed/phase2_setbacks_summary.json"

    computation = compute_net_envelopes_25830(
        parcel_gdf,
        neighbors_gdf=neighbors_gdf,
        roads_gdf=roads_gdf,
        mfe25_gdf=mfe25_gdf,
        mfe50_gdf=mfe50_gdf,
        setback_boundaries_m=setback_boundaries_m,
        setback_roads_m=setback_roads_m,
        allow_reproject=False,
        b1_geojson_path=b1_rel,
        b2_geojson_path=b2_rel,
    )

    _atomic_write_geojson_25830(computation.setbacks_gdf, repo_root / setbacks_rel, SETBACKS_COLUMNS)
    _atomic_write_geojson_25830(computation.net_b1_gdf, repo_root / b1_rel, NET_ENVELOPE_COLUMNS)
    _atomic_write_geojson_25830(computation.net_b2_gdf, repo_root / b2_rel, NET_ENVELOPE_COLUMNS)

    vials_txt = ", ".join(computation.detected_vial_neighbor_refs) or "ningún vial catastral 090xx"
    roads_txt = ", ".join(computation.detected_road_names) or "ningún eje OSM cercano"
    didactic_override_note = (
        f"El dictamen regulatorio vinculante de Fase 1 (Gate 1) permanece en {phase1_verdict.value} "
        f"con {phase1_net_free_m2:.2f} m² libres por catalogación forestal (IVM.Montes 100 % y subparcela 'b' "
        "PINAR MADERABLE) y sensibilidad ambiental MITECO máxima (GRAY_INDEX=0). Por instrucción expresa del estudio "
        "técnico-didáctico se calculan en EPSG:25830 los escenarios físicos B1 (retranqueo a linderos "
        f"{setback_boundaries_m:.1f} m + viario {setback_roads_m:.1f} m sobre {vials_txt} y {roads_txt}) y B2 "
        "(descuento adicional de la mancha forestal MFE25 ∪ MFE50)."
    )

    cadastral_building_note = (
        f"Catastro OVC DNPRC declara una construcción agraria de {building_area_m2:.1f} m² "
        "(uso AGRARIO / INDUSTRIA NO FABRIL, año 1999). Sin embargo, el servicio WFS INSPIRE "
        "cp:CadastralParcel del Catastro únicamente entrega el contorno exterior de la parcela sin huella "
        "vectorial independiente de edificación, por lo que bajo política Zero-Hallucination no se resta una "
        "geometría inventada de B1/B2 y su implantación exacta deberá replantearse en levantamiento topográfico."
    )

    result = SetbacksAnalysisResult(
        crs=CRS_METRIC,
        phase1_gate1_verdict=phase1_verdict,
        phase1_net_free_area_m2=phase1_net_free_m2,
        didactic_override_note=didactic_override_note,
        cadastral_building_area_m2=building_area_m2,
        cadastral_building_note=cadastral_building_note,
        mfe25_overlap_area_m2=computation.mfe25_overlap_area_m2,
        mfe50_overlap_area_m2=computation.mfe50_overlap_area_m2,
        mfe_union_area_m2=computation.mfe_union_area_m2,
        scenario_b1=computation.scenario_b1,
        scenario_b2=computation.scenario_b2,
        setbacks_geojson_path=setbacks_rel,
    )

    _atomic_write_text(repo_root / summary_rel, result.model_dump_json(indent=2))
    return result
