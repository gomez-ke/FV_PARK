"""Infraestructura eléctrica (OSM + GVA 2601_Fotovoltaicas), corredor de evacuación y capacidad Zero-Hallucination (RF-023)."""

from __future__ import annotations

from datetime import datetime, timezone
import json
import math
import os
from pathlib import Path
import re
import tempfile
import time
import unicodedata
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

import geopandas as gpd
from lxml import etree
import pandas as pd
from pyproj import Transformer
import requests
from shapely import make_valid
from shapely.geometry import LineString, MultiLineString, MultiPolygon, Point, Polygon
from shapely.geometry.base import BaseGeometry
from shapely.ops import nearest_points, polygonize, unary_union
import yaml

from fv_dani.regulatory.ogc_clients import (
    _raise_if_ogc_or_esri_error,
    compute_sha256,
    fetch_wfs_gml_layer,
    http_get_with_retries,
    save_raw_payload_with_artifact,
)
from fv_dani.schemas import (
    EvacuationCorridorOption,
    GridAndEvacuationResult,
    GridAssetSummary,
    GridCapacityStatus,
    RawLayerArtifact,
)


_DEFAULT_HEADERS = {
    "User-Agent": "FV_DANI-SDD-SolarViability/0.1 (Python requests; EPSG:25830)",
    "Accept": "*/*",
}

_SECONDARY_OVERPASS_URL = "https://lz4.overpass-api.de/api/interpreter"

_GRID_INFRA_COLUMNS = [
    "osm_id",
    "asset_category",
    "power_tag",
    "name",
    "voltage_kv",
    "distance_m",
    "geometry",
]

_GVA_FV_COLUMNS = [
    "layer_name",
    "stage",
    "asset_category",
    "feature_name",
    "power_mw",
    "voltage_kv",
    "distance_m",
    "geometry",
]

_CORRIDOR_COLUMNS = [
    "option_id",
    "feature_role",
    "target_description",
    "length_m",
    "corridor_area_m2",
    "crossed_layers",
    "geometry",
]

_ACCEPTED_CAPACITY_KEYS = (
    "available_capacity_mw",
    "capacidad_disponible_mw",
    "capacidad_mw",
    "mw_disponibles",
    "available_mw",
    "capacity_mw",
)

_PHASE1_2KM_LIMIT_M = 2000.0
_NUMBER_RE = re.compile(r"-?\d+(?:[.,]\d+)?")

_TO_4326 = Transformer.from_crs("EPSG:25830", "EPSG:4326", always_xy=True)
_TO_25830 = Transformer.from_crs("EPSG:4326", "EPSG:25830", always_xy=True)


class _OsmOverpassFallbackTrigger(RuntimeError):
    """Señal interna para conmutar a Overpass API tras error de map.json."""


def _strip_accents(value: Any) -> str:
    if value is None:
        return ""
    text = str(value).strip()
    if not text or text.lower() == "nan":
        return ""
    norm = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in norm if not unicodedata.combining(ch)).lower().strip()


def _rel_path(path: Path, repo_root: Optional[Path]) -> str:
    if repo_root is not None:
        try:
            return path.resolve().relative_to(repo_root.resolve()).as_posix()
        except ValueError:
            pass
    return path.as_posix()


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


def _parcel_buffer_bbox_4326(
    parcel_geom_25830: BaseGeometry,
    radius_m: float,
) -> Tuple[float, float, float, float]:
    """Calcula el BBOX envolvente en EPSG:4326 a partir de parcel_bounds ± radius_m en EPSG:25830."""
    minx, miny, maxx, maxy = (float(v) for v in parcel_geom_25830.bounds)
    corners_25830 = [
        (minx - radius_m, miny - radius_m),
        (maxx + radius_m, miny - radius_m),
        (maxx + radius_m, maxy + radius_m),
        (minx - radius_m, maxy + radius_m),
    ]
    transformed = [_TO_4326.transform(x, y) for x, y in corners_25830]
    lons = [float(lon) for lon, _ in transformed]
    lats = [float(lat) for _, lat in transformed]
    return (min(lons), min(lats), max(lons), max(lats))


# ---------------------------------------------------------------------------
# 1. OpenStreetMap API v0.6 (map.json teselado + subdivisión 400) + Overpass
# ---------------------------------------------------------------------------


def generate_bbox_tiles_4326(
    bbox_4326: Sequence[float],
    max_tile_deg: float = 0.08,
) -> List[Tuple[float, float, float, float]]:
    """Divide un BBOX (west, south, east, north) en teselas uniformes <= max_tile_deg."""
    if len(bbox_4326) < 4:
        raise ValueError("bbox_4326 debe contener 4 coordenadas: (west, south, east, north).")
    west, south, east, north = (float(v) for v in bbox_4326[:4])
    if west >= east or south >= north:
        raise ValueError(f"BBOX inválido en EPSG:4326: {bbox_4326}")
    if max_tile_deg <= 0.0:
        raise ValueError("max_tile_deg debe ser > 0.")

    n_cols = max(1, math.ceil((east - west) / max_tile_deg))
    n_rows = max(1, math.ceil((north - south) / max_tile_deg))
    col_step = (east - west) / n_cols
    row_step = (north - south) / n_rows

    tiles: List[Tuple[float, float, float, float]] = []
    for r in range(n_rows):
        s = south + r * row_step
        n = north if r == n_rows - 1 else south + (r + 1) * row_step
        for c in range(n_cols):
            w = west + c * col_step
            e = east if c == n_cols - 1 else west + (c + 1) * col_step
            tiles.append((w, s, e, n))
    return tiles


def _build_cached_artifact(
    file_path: Path,
    layer_key: str,
    layer_name: str,
    source_agency: str,
    service_type: str,
    endpoint_url: str,
    feature_count: int,
    repo_root: Optional[Path],
) -> RawLayerArtifact:
    return RawLayerArtifact(
        layer_key=layer_key,
        layer_name=layer_name,
        source_agency=source_agency,
        service_type=service_type,
        endpoint_url=endpoint_url,
        raw_file_path=_rel_path(file_path, repo_root),
        sha256=compute_sha256(file_path),
        downloaded_at_utc=datetime.fromtimestamp(
            file_path.stat().st_mtime, tz=timezone.utc
        ).isoformat(),
        http_status=200,
        feature_count=feature_count,
    )


def _try_load_osm_json(file_path: Path) -> Optional[List[Dict[str, Any]]]:
    if not (file_path.is_file() and file_path.stat().st_size > 2):
        return None
    try:
        payload = json.loads(file_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return None
    if not isinstance(payload, dict) or not isinstance(payload.get("elements"), list):
        return None
    return list(payload["elements"])


def _load_osm_tile_from_cache_recursive(
    osm_dir: Path,
    row: int,
    col: int,
    sub_path: str,
    map_api_url: str,
    repo_root: Optional[Path],
    depth: int = 0,
) -> Optional[Tuple[List[Dict[str, Any]], List[RawLayerArtifact]]]:
    if depth > 6:
        return None
    suffix = f"_sub{sub_path}" if sub_path else ""
    tile_path = osm_dir / f"osm_tile_r{row}_c{col}{suffix}.json"
    direct_elements = _try_load_osm_json(tile_path)
    if direct_elements is not None:
        artifact = _build_cached_artifact(
            file_path=tile_path,
            layer_key=f"osm_tile_r{row}_c{col}{suffix}",
            layer_name=f"OSM map.json r{row}_c{col}{suffix}",
            source_agency="OSM",
            service_type="OSM_MAP_JSON",
            endpoint_url=map_api_url,
            feature_count=len(direct_elements),
            repo_root=repo_root,
        )
        return direct_elements, [artifact]

    # Comprobar si los 4 cuadrantes hijos están cacheados recursivamente
    child_elements: List[Dict[str, Any]] = []
    child_artifacts: List[RawLayerArtifact] = []
    for quad in ("0", "1", "2", "3"):
        sub_res = _load_osm_tile_from_cache_recursive(
            osm_dir=osm_dir,
            row=row,
            col=col,
            sub_path=f"{sub_path}{quad}",
            map_api_url=map_api_url,
            repo_root=repo_root,
            depth=depth + 1,
        )
        if sub_res is None:
            return None
        sub_els, sub_arts = sub_res
        child_elements.extend(sub_els)
        child_artifacts.extend(sub_arts)
    return child_elements, child_artifacts


def _fetch_overpass_power_elements(
    bbox_4326: Tuple[float, float, float, float],
    osm_dir: Path,
    overpass_api_url: str,
    repo_root: Optional[Path],
    timeout: int = 35,
) -> Tuple[List[Dict[str, Any]], List[RawLayerArtifact]]:
    west, south, east, north = bbox_4326
    query = (
        f"[out:json][timeout:25];"
        f'(nwr["power"="substation"]({south:.6f},{west:.6f},{north:.6f},{east:.6f});'
        f'way["power"~"^(line|minor_line|cable)$"]({south:.6f},{west:.6f},{north:.6f},{east:.6f}););'
        f"out body geom;"
    )

    endpoints = [overpass_api_url]
    if _SECONDARY_OVERPASS_URL not in endpoints:
        endpoints.append(_SECONDARY_OVERPASS_URL)

    last_exc: Optional[Exception] = None
    for endpoint in endpoints:
        try:
            resp = requests.post(
                endpoint,
                data={"data": query},
                headers=_DEFAULT_HEADERS,
                timeout=timeout,
            )
            if resp.status_code >= 400:
                last_exc = RuntimeError(f"Overpass HTTP {resp.status_code} en {endpoint}")
                continue
            payload = resp.json()
            if not isinstance(payload, dict) or not isinstance(payload.get("elements"), list):
                last_exc = RuntimeError(f"Respuesta Overpass inesperada en {endpoint}")
                continue
            elements = list(payload["elements"])
            overpass_path = osm_dir / "overpass_power_15km.json"
            artifact = save_raw_payload_with_artifact(
                raw_bytes=resp.content,
                output_path=overpass_path,
                layer_key="osm_overpass_power_15km",
                layer_name="OSM Overpass power 15km",
                source_agency="OSM",
                service_type="OSM_OVERPASS",
                endpoint_url=endpoint,
                http_status=int(resp.status_code),
                feature_count=len(elements),
                repo_root=repo_root,
            )
            return elements, [artifact]
        except Exception as exc:
            last_exc = exc

    raise RuntimeError(f"Fallo al consultar respaldo Overpass API: {last_exc}") from last_exc


def fetch_osm_power_elements(
    bbox_4326: Sequence[float],
    osm_dir: Path,
    map_api_url: str,
    overpass_api_url: str,
    max_tile_deg: float = 0.08,
    min_tile_deg: float = 0.01,
    force_refresh: bool = False,
    repo_root: Optional[Path] = None,
    timeout: int = 30,
    max_retries: int = 2,
    retry_backoff_s: float = 0.5,
) -> Tuple[List[Dict[str, Any]], List[RawLayerArtifact]]:
    """Descarga elementos OSM teselados via map.json con subdivisión HTTP 400 y respaldo Overpass."""
    osm_dir = Path(osm_dir)
    osm_dir.mkdir(parents=True, exist_ok=True)
    overpass_path = osm_dir / "overpass_power_15km.json"

    if not force_refresh:
        cached_overpass = _try_load_osm_json(overpass_path)
        if cached_overpass is not None:
            artifact = _build_cached_artifact(
                file_path=overpass_path,
                layer_key="osm_overpass_power_15km",
                layer_name="OSM Overpass power 15km",
                source_agency="OSM",
                service_type="OSM_OVERPASS",
                endpoint_url=overpass_api_url,
                feature_count=len(cached_overpass),
                repo_root=repo_root,
            )
            return cached_overpass, [artifact]

    west, south, east, north = (float(v) for v in bbox_4326[:4])
    tiles = generate_bbox_tiles_4326((west, south, east, north), max_tile_deg=max_tile_deg)
    n_cols = max(1, math.ceil((east - west) / max_tile_deg))

    def _fetch_tile_recursive(
        tile_bbox: Tuple[float, float, float, float],
        row: int,
        col: int,
        sub_path: str = "",
    ) -> Tuple[List[Dict[str, Any]], List[RawLayerArtifact]]:
        if not force_refresh:
            cached = _load_osm_tile_from_cache_recursive(
                osm_dir=osm_dir,
                row=row,
                col=col,
                sub_path=sub_path,
                map_api_url=map_api_url,
                repo_root=repo_root,
            )
            if cached is not None:
                return cached

        tw, ts, te, tn = tile_bbox
        suffix = f"_sub{sub_path}" if sub_path else ""
        tile_path = osm_dir / f"osm_tile_r{row}_c{col}{suffix}.json"

        last_exc: Optional[Exception] = None
        for attempt in range(1, max_retries + 1):
            try:
                resp = requests.get(
                    map_api_url,
                    params={"bbox": f"{tw:.6f},{ts:.6f},{te:.6f},{tn:.6f}"},
                    headers=_DEFAULT_HEADERS,
                    timeout=timeout,
                )
            except requests.RequestException as exc:
                last_exc = exc
                if attempt < max_retries and retry_backoff_s > 0.0:
                    time.sleep(retry_backoff_s * attempt)
                continue

            if resp.status_code == 400:
                can_subdivide = (
                    ((te - tw) / 2.0 >= min_tile_deg - 1e-9)
                    and ((tn - ts) / 2.0 >= min_tile_deg - 1e-9)
                )
                if not can_subdivide:
                    raise _OsmOverpassFallbackTrigger(
                        f"OSM map.json HTTP 400 incluso en tamaño mínimo ({te - tw:.4f}° x {tn - ts:.4f}°)."
                    )
                mid_lon = (tw + te) / 2.0
                mid_lat = (ts + tn) / 2.0
                quadrants = [
                    ("0", (tw, ts, mid_lon, mid_lat)),
                    ("1", (mid_lon, ts, te, mid_lat)),
                    ("2", (tw, mid_lat, mid_lon, tn)),
                    ("3", (mid_lon, mid_lat, te, tn)),
                ]
                sub_elements: List[Dict[str, Any]] = []
                sub_artifacts: List[RawLayerArtifact] = []
                for q_id, q_bbox in quadrants:
                    q_els, q_arts = _fetch_tile_recursive(q_bbox, row, col, f"{sub_path}{q_id}")
                    sub_elements.extend(q_els)
                    sub_artifacts.extend(q_arts)
                return sub_elements, sub_artifacts

            if resp.status_code == 429:
                raise _OsmOverpassFallbackTrigger("OSM map.json devolvió HTTP 429 (Too Many Requests).")

            if resp.status_code >= 500 or resp.status_code == 408:
                last_exc = RuntimeError(f"OSM map.json HTTP {resp.status_code}")
                if attempt < max_retries and retry_backoff_s > 0.0:
                    time.sleep(retry_backoff_s * attempt)
                continue

            if resp.status_code >= 400:
                raise _OsmOverpassFallbackTrigger(f"OSM map.json HTTP {resp.status_code}")

            try:
                payload = resp.json()
            except ValueError as exc:
                raise _OsmOverpassFallbackTrigger(f"Respuesta no JSON en OSM map.json: {exc}") from exc

            if not isinstance(payload, dict) or not isinstance(payload.get("elements"), list):
                raise _OsmOverpassFallbackTrigger("Respuesta map.json sin lista 'elements'.")

            els = list(payload["elements"])
            artifact = save_raw_payload_with_artifact(
                raw_bytes=resp.content,
                output_path=tile_path,
                layer_key=f"osm_tile_r{row}_c{col}{suffix}",
                layer_name=f"OSM map.json r{row}_c{col}{suffix}",
                source_agency="OSM",
                service_type="OSM_MAP_JSON",
                endpoint_url=map_api_url,
                http_status=int(resp.status_code),
                feature_count=len(els),
                repo_root=repo_root,
            )
            return els, [artifact]

        raise _OsmOverpassFallbackTrigger(f"Error persistente en OSM map.json: {last_exc}")

    all_elements: List[Dict[str, Any]] = []
    all_artifacts: List[RawLayerArtifact] = []
    try:
        for idx, tile_bbox in enumerate(tiles):
            row = idx // n_cols
            col = idx % n_cols
            t_els, t_arts = _fetch_tile_recursive(tile_bbox, row, col, "")
            all_elements.extend(t_els)
            all_artifacts.extend(t_arts)
        return all_elements, all_artifacts
    except _OsmOverpassFallbackTrigger:
        return _fetch_overpass_power_elements(
            bbox_4326=(west, south, east, north),
            osm_dir=osm_dir,
            overpass_api_url=overpass_api_url,
            repo_root=repo_root,
        )


def parse_voltage_kv(raw_voltage: Any) -> Optional[float]:
    """Convierte cadenas de tensión OSM ('20000', '132000;66000', '20 kV') a kV máximos."""
    if raw_voltage is None or isinstance(raw_voltage, bool):
        return None
    if isinstance(raw_voltage, (int, float)):
        if not math.isfinite(float(raw_voltage)) or float(raw_voltage) <= 0.0:
            return None
        return round(float(raw_voltage) / 1000.0, 4)

    text = str(raw_voltage).strip()
    if not text:
        return None

    global_has_kv = "kv" in text.lower()
    parts = re.split(r"[;/|]+", text)
    parsed_values: List[float] = []

    for part in parts:
        cleaned = part.strip()
        if not cleaned:
            continue
        part_lower = cleaned.lower()
        part_has_kv = "kv" in part_lower or (
            global_has_kv and not re.search(r"(?<![mk])v\b", part_lower)
        )
        for match in _NUMBER_RE.findall(cleaned):
            num_str = match.replace(",", ".")
            try:
                val = float(num_str)
            except ValueError:
                continue
            if not math.isfinite(val) or val <= 0.0:
                continue
            kv = val if part_has_kv else (val / 1000.0)
            parsed_values.append(round(kv, 4))

    return max(parsed_values) if parsed_values else None


def _clean_osm_name(tags: Mapping[str, Any]) -> Optional[str]:
    for key in ("name", "name:es", "ref", "operator"):
        val = tags.get(key)
        if val is not None and str(val).strip():
            return str(val).strip()
    return None


def _reproject_coords_4326_to_25830(
    coords_4326: Sequence[Tuple[float, float]],
) -> List[Tuple[float, float]]:
    if not coords_4326:
        return []
    lons = [float(pt[0]) for pt in coords_4326]
    lats = [float(pt[1]) for pt in coords_4326]
    xs, ys = _TO_25830.transform(lons, lats)
    return [(float(x), float(y)) for x, y in zip(xs, ys)]


def _build_osm_way_geometry(
    coords_25830: Sequence[Tuple[float, float]],
    power_tag: str,
) -> Optional[BaseGeometry]:
    if not coords_25830:
        return None
    if len(coords_25830) == 1:
        return Point(coords_25830[0]) if power_tag == "substation" else None
    if power_tag == "substation" and len(coords_25830) >= 4 and coords_25830[0] == coords_25830[-1]:
        poly = Polygon(coords_25830)
        if not poly.is_valid:
            poly = make_valid(poly)
        if not poly.is_empty and poly.area > 0.0:
            return poly
    line = LineString(coords_25830)
    return line if not line.is_empty else None


def _build_osm_relation_geometry(
    elem: Mapping[str, Any],
    nodes_map: Mapping[int, Tuple[float, float]],
    ways_map: Mapping[int, List[Tuple[float, float]]],
) -> Optional[BaseGeometry]:
    lines_25830: List[LineString] = []
    points_25830: List[Point] = []

    for member in elem.get("members") or []:
        if not isinstance(member, Mapping):
            continue
        m_geom = member.get("geometry")
        coords_4326: List[Tuple[float, float]] = []
        if isinstance(m_geom, list):
            coords_4326 = [
                (float(pt["lon"]), float(pt["lat"]))
                for pt in m_geom
                if isinstance(pt, Mapping) and "lon" in pt and "lat" in pt
            ]
        elif member.get("type") == "way" and member.get("ref") is not None:
            coords_4326 = list(ways_map.get(int(member["ref"]), []))
        elif member.get("type") == "node" and member.get("ref") is not None:
            npt = nodes_map.get(int(member["ref"]))
            if npt is not None:
                coords_4326 = [npt]
        elif "lon" in member and "lat" in member:
            coords_4326 = [(float(member["lon"]), float(member["lat"]))]

        coords_25830 = _reproject_coords_4326_to_25830(coords_4326)
        if len(coords_25830) >= 2:
            lines_25830.append(LineString(coords_25830))
        elif len(coords_25830) == 1:
            points_25830.append(Point(coords_25830[0]))

    if lines_25830:
        polys = list(polygonize(lines_25830))
        if polys:
            geom = unary_union(polys)
            return geom if not geom.is_empty else None
        geom = MultiLineString(lines_25830) if len(lines_25830) > 1 else lines_25830[0]
        return geom if not geom.is_empty else None
    if points_25830:
        return points_25830[0]
    return None


def parse_osm_power_elements(
    elements: Sequence[Dict[str, Any]],
    parcel_geom_25830: BaseGeometry,
    radius_m: float = 15000.0,
) -> gpd.GeoDataFrame:
    """Convierte elementos OSM (map.json u Overpass) a GeoDataFrame EPSG:25830 deduplicado y <= radius_m."""
    nodes_map: Dict[int, Tuple[float, float]] = {}
    ways_map: Dict[int, List[Tuple[float, float]]] = {}

    for elem in elements:
        etype = elem.get("type")
        eid = elem.get("id")
        if eid is None:
            continue
        eid_int = int(eid)
        if etype == "node" and "lon" in elem and "lat" in elem:
            nodes_map[eid_int] = (float(elem["lon"]), float(elem["lat"]))

    for elem in elements:
        if elem.get("type") != "way" or elem.get("id") is None:
            continue
        eid_int = int(elem["id"])
        if isinstance(elem.get("geometry"), list):
            coords_4326 = [
                (float(pt["lon"]), float(pt["lat"]))
                for pt in elem["geometry"]
                if isinstance(pt, Mapping) and "lon" in pt and "lat" in pt
            ]
        else:
            coords_4326 = [
                nodes_map[int(nid)]
                for nid in (elem.get("nodes") or [])
                if int(nid) in nodes_map
            ]
        if coords_4326:
            ways_map[eid_int] = coords_4326

    seen_keys: set[Tuple[str, int]] = set()
    records: List[Dict[str, Any]] = []

    for elem in elements:
        etype = str(elem.get("type") or "").strip().lower()
        eid_raw = elem.get("id")
        if etype not in ("node", "way", "relation") or eid_raw is None:
            continue
        eid_int = int(eid_raw)
        dedup_key = (etype, eid_int)
        if dedup_key in seen_keys:
            continue

        tags = elem.get("tags") or {}
        if not isinstance(tags, Mapping):
            continue
        power_tag = str(tags.get("power") or "").strip().lower()
        if power_tag not in ("substation", "line", "minor_line", "cable"):
            continue
        seen_keys.add(dedup_key)

        geom_25830: Optional[BaseGeometry] = None
        if etype == "node":
            pt_4326 = (
                (float(elem["lon"]), float(elem["lat"]))
                if "lon" in elem and "lat" in elem
                else nodes_map.get(eid_int)
            )
            if pt_4326 is not None:
                x_m, y_m = _TO_25830.transform(pt_4326[0], pt_4326[1])
                geom_25830 = Point(float(x_m), float(y_m))
        elif etype == "way":
            coords_25830 = _reproject_coords_4326_to_25830(ways_map.get(eid_int, []))
            geom_25830 = _build_osm_way_geometry(coords_25830, power_tag=power_tag)
        elif etype == "relation":
            geom_25830 = _build_osm_relation_geometry(elem, nodes_map=nodes_map, ways_map=ways_map)

        if geom_25830 is None or geom_25830.is_empty:
            continue

        distance_m = round(float(geom_25830.distance(parcel_geom_25830)), 3)
        if distance_m > radius_m:
            continue

        voltage_kv = parse_voltage_kv(tags.get("voltage"))
        if power_tag == "substation":
            asset_category = "substation"
        elif power_tag in ("minor_line", "cable") or (voltage_kv is not None and voltage_kv < 66.0):
            asset_category = "line_mt"
        else:
            asset_category = "line_at"

        records.append(
            {
                "osm_id": f"{etype}/{eid_int}",
                "asset_category": asset_category,
                "power_tag": power_tag,
                "name": _clean_osm_name(tags),
                "voltage_kv": voltage_kv,
                "distance_m": distance_m,
                "geometry": geom_25830,
            }
        )

    if not records:
        return gpd.GeoDataFrame(columns=_GRID_INFRA_COLUMNS, geometry="geometry", crs="EPSG:25830")

    gdf = gpd.GeoDataFrame(records, columns=_GRID_INFRA_COLUMNS, geometry="geometry", crs="EPSG:25830")
    return gdf.sort_values("distance_m", ascending=True).reset_index(drop=True)


# ---------------------------------------------------------------------------
# 2. GVA 2601_Fotovoltaicas (GetCapabilities + WFS GML via ogc_clients.py)
# ---------------------------------------------------------------------------


def discover_gva_fotovoltaicas_layers(capabilities_xml: bytes) -> List[str]:
    """Extrae todos los <FeatureType><Name> de GetCapabilities WFS 2601_Fotovoltaicas."""
    _raise_if_ogc_or_esri_error(capabilities_xml, context="WFS 2601 GetCapabilities")
    root = etree.fromstring(capabilities_xml)
    raw_names = root.xpath(
        "//*[local-name()='FeatureTypeList']/*[local-name()='FeatureType']/*[local-name()='Name']/text()"
    )
    if not raw_names:
        raw_names = root.xpath("//*[local-name()='FeatureType']/*[local-name()='Name']/text()")

    layers: List[str] = []
    for name in raw_names:
        cleaned = str(name).strip()
        if cleaned and cleaned not in layers:
            layers.append(cleaned)

    if not layers:
        raise RuntimeError(
            "No se encontraron capas <FeatureType><Name> en GetCapabilities de 2601_Fotovoltaicas."
        )
    return layers


def _normalize_gva_layer_key(type_name: str) -> str:
    return type_name.strip().replace(":", "_").replace(".", "_")


def _infer_gva_stage(layer_name: str, row: Mapping[str, Any]) -> str:
    bare = layer_name.split(":", 1)[-1].strip()
    if "." in bare:
        return bare.split(".", 1)[0].strip()
    for key in row.keys():
        kl = _strip_accents(key)
        if kl in ("estado", "fase", "situacion", "tramite", "etapa"):
            val = row.get(key)
            if val is not None and str(val).strip():
                return str(val).strip()
    return bare or layer_name


def _infer_gva_asset_category(
    layer_name: str,
    geom: BaseGeometry,
    voltage_kv: Optional[float],
) -> str:
    ll = _strip_accents(layer_name)
    if "subest" in ll:
        return "substation"
    if "seccion" in ll or "medida" in ll:
        return "switching_center"
    if "linea" in ll or "evac" in ll or geom.geom_type in ("LineString", "MultiLineString"):
        if voltage_kv is not None and voltage_kv < 66.0:
            return "line_mt"
        return "line_at"
    return "pv_plant"


def _extract_gva_feature_name(row: Mapping[str, Any], fallback: str) -> str:
    preferred_keys = (
        "nombre_se",
        "nombre_fv",
        "nombre",
        "denominacion",
        "denominaci",
        "proyecto",
        "nombre_proyecto",
        "nom",
        "expdte_instalacion",
        "expediente",
        "num_exp",
        "cod_exp",
        "clave",
        "titulo",
        "descripcion",
    )
    ignored = {"-", "--", "nan", "none", "null", "n/a", "sin dato"}
    norm_map = {_strip_accents(k): row[k] for k in row.keys() if k != "geometry"}
    for pref in preferred_keys:
        for k_norm, val in norm_map.items():
            if (k_norm == pref or pref in k_norm) and val is not None and not pd.isna(val):
                txt = str(val).strip()
                if txt and txt.lower() not in ignored:
                    return txt
    return fallback


def _extract_gva_power_mw(row: Mapping[str, Any]) -> Optional[float]:
    for key, val in row.items():
        if key == "geometry" or val is None:
            continue
        kl = _strip_accents(key)
        if any(tok in kl for tok in ("potencia", "pot_", "mw", "pwr")):
            match = _NUMBER_RE.search(str(val))
            if not match:
                continue
            try:
                num = float(match.group(0).replace(",", "."))
            except ValueError:
                continue
            if not math.isfinite(num) or num < 0.0:
                continue
            if "kw" in kl and "mw" not in kl:
                return round(num / 1000.0, 4)
            return round(num, 4)
    return None


def _extract_gva_voltage_kv(row: Mapping[str, Any]) -> Optional[float]:
    for key, val in row.items():
        if key == "geometry" or val is None:
            continue
        kl = _strip_accents(key)
        if any(tok in kl for tok in ("tension", "volt", "kv")):
            raw_str = str(val).strip()
            if not raw_str:
                continue
            if "kv" in kl and "kv" not in raw_str.lower():
                raw_str = f"{raw_str} kV"
            parsed = parse_voltage_kv(raw_str)
            if parsed is not None:
                return parsed
    return None


def fetch_gva_fotovoltaicas_assets(
    wfs_url: str,
    parcel_geom_25830: BaseGeometry,
    gva_fv_dir: Path,
    radius_m: float = 20000.0,
    force_refresh: bool = False,
    repo_root: Optional[Path] = None,
) -> Tuple[gpd.GeoDataFrame, List[RawLayerArtifact]]:
    """Descubre capas de GVA 2601_Fotovoltaicas, descarga GML en 20 km y normaliza a EPSG:25830."""
    gva_fv_dir = Path(gva_fv_dir)
    gva_fv_dir.mkdir(parents=True, exist_ok=True)
    cap_path = gva_fv_dir / "wfs_2601_capabilities.xml"

    artifacts: List[RawLayerArtifact] = []
    if cap_path.is_file() and cap_path.stat().st_size > 20 and not force_refresh:
        cap_bytes = cap_path.read_bytes()
        layers = discover_gva_fotovoltaicas_layers(cap_bytes)
        cap_artifact = _build_cached_artifact(
            file_path=cap_path,
            layer_key="gva_2601_capabilities",
            layer_name="WFS 2601_Fotovoltaicas GetCapabilities",
            source_agency="GVA_ICV",
            service_type="WFS_CAPABILITIES",
            endpoint_url=wfs_url,
            feature_count=len(layers),
            repo_root=repo_root,
        )
    else:
        resp = http_get_with_retries(
            wfs_url,
            params={"SERVICE": "WFS", "VERSION": "1.1.0", "REQUEST": "GetCapabilities"},
            timeout=45,
        )
        cap_bytes = resp.content
        layers = discover_gva_fotovoltaicas_layers(cap_bytes)
        cap_artifact = save_raw_payload_with_artifact(
            raw_bytes=cap_bytes,
            output_path=cap_path,
            layer_key="gva_2601_capabilities",
            layer_name="WFS 2601_Fotovoltaicas GetCapabilities",
            source_agency="GVA_ICV",
            service_type="WFS_CAPABILITIES",
            endpoint_url=wfs_url,
            http_status=int(resp.status_code),
            feature_count=len(layers),
            repo_root=repo_root,
        )
    artifacts.append(cap_artifact)

    minx, miny, maxx, maxy = (float(v) for v in parcel_geom_25830.bounds)
    bbox_25830 = (minx - radius_m, miny - radius_m, maxx + radius_m, maxy + radius_m)

    records: List[Dict[str, Any]] = []
    for layer_name in layers:
        layer_key = _normalize_gva_layer_key(layer_name)
        gml_path = gva_fv_dir / f"wfs_{layer_key}.gml"
        layer_gdf, layer_art = fetch_wfs_gml_layer(
            wfs_url=wfs_url,
            type_name=layer_name,
            bbox_25830=bbox_25830,
            output_path=gml_path,
            layer_key=layer_key,
            source_agency="GVA_ICV",
            wfs_version="1.1.0",
            force_refresh=force_refresh,
            repo_root=repo_root,
        )
        artifacts.append(layer_art)

        if layer_gdf.empty:
            continue

        for _, row in layer_gdf.iterrows():
            geom = row.get("geometry")
            if geom is None or geom.is_empty:
                continue
            distance_m = round(float(geom.distance(parcel_geom_25830)), 3)
            if distance_m > radius_m:
                continue

            voltage_kv = _extract_gva_voltage_kv(row)
            power_mw = _extract_gva_power_mw(row)
            stage = _infer_gva_stage(layer_name, row)
            asset_category = _infer_gva_asset_category(layer_name, geom, voltage_kv)
            feature_name = _extract_gva_feature_name(row, fallback=layer_name)

            records.append(
                {
                    "layer_name": layer_name,
                    "stage": stage,
                    "asset_category": asset_category,
                    "feature_name": feature_name,
                    "power_mw": power_mw,
                    "voltage_kv": voltage_kv,
                    "distance_m": distance_m,
                    "geometry": geom,
                }
            )

    if not records:
        return gpd.GeoDataFrame(columns=_GVA_FV_COLUMNS, geometry="geometry", crs="EPSG:25830"), artifacts

    gdf = gpd.GeoDataFrame(records, columns=_GVA_FV_COLUMNS, geometry="geometry", crs="EPSG:25830")
    gdf = gdf.sort_values("distance_m", ascending=True).reset_index(drop=True)
    return gdf, artifacts


# ---------------------------------------------------------------------------
# 3. Capacidad de Acceso Zero-Hallucination (i-DE / REE)
# ---------------------------------------------------------------------------


def _extract_capacity_from_dict(record: Mapping[str, Any]) -> Tuple[Optional[float], Optional[str]]:
    norm_keys = {_strip_accents(k): k for k in record.keys()}
    found_mw: Optional[float] = None
    for accepted in _ACCEPTED_CAPACITY_KEYS:
        if accepted in norm_keys:
            raw_val = record[norm_keys[accepted]]
            if isinstance(raw_val, bool) or raw_val is None:
                raise ValueError(f"Valor inválido de capacidad MW en clave '{norm_keys[accepted]}'.")
            try:
                num = float(raw_val)
            except (TypeError, ValueError) as exc:
                raise ValueError(f"Valor no numérico de capacidad MW: {raw_val!r}") from exc
            if not math.isfinite(num) or num < 0.0:
                raise ValueError(f"Capacidad MW negativa o no finita prohibida: {num}")
            found_mw = float(num)
            break

    node_name: Optional[str] = None
    for label_key in ("substation", "subestacion", "node", "nudo", "name", "nombre"):
        if label_key in norm_keys and record[norm_keys[label_key]] is not None:
            txt = str(record[norm_keys[label_key]]).strip()
            if txt:
                node_name = txt
                break
    return found_mw, node_name


def ingest_local_capacity_file_if_present(
    capacity_dir: Path,
    repo_root: Optional[Path] = None,
) -> Tuple[GridCapacityStatus, Optional[float], str, Optional[RawLayerArtifact]]:
    """Aplica política Zero-Hallucination sobre capacidad de acceso i-DE/REE en data/raw/phase2/capacity/."""
    capacity_dir = Path(capacity_dir)
    if not capacity_dir.is_dir():
        note = (
            "Sin fichero oficial local de capacidad en data/raw/phase2/capacity/. "
            "Política Zero-Hallucination: available_capacity_mw=None. Requiere consulta en portal oficial "
            "de i-DE Redes Eléctricas Inteligentes (distribución MT) o Red Eléctrica de España - REE "
            "(transporte AT) conforme al RD 1183/2020 y la Circular 1/2021 de la CNMC."
        )
        return GridCapacityStatus.CONSULTA_PORTAL_REQUERIDA, None, note, None

    candidate_files = sorted(
        p for p in capacity_dir.iterdir() if p.is_file() and not p.name.startswith(".")
    )
    if not candidate_files:
        note = (
            "Sin fichero oficial local de capacidad en data/raw/phase2/capacity/. "
            "Política Zero-Hallucination: available_capacity_mw=None. Requiere consulta en portal oficial "
            "de i-DE Redes Eléctricas Inteligentes (distribución MT) o Red Eléctrica de España - REE "
            "(transporte AT) conforme al RD 1183/2020 y la Circular 1/2021 de la CNMC."
        )
        return GridCapacityStatus.CONSULTA_PORTAL_REQUERIDA, None, note, None

    file_path = candidate_files[0]
    ext = file_path.suffix.lower()
    available_mw: Optional[float] = None
    node_desc: Optional[str] = None
    row_count = 0

    if ext == ".csv":
        try:
            df = pd.read_csv(file_path)
        except Exception as exc:
            raise ValueError(f"Error al leer CSV local de capacidad {file_path.name}: {exc}") from exc
        if df.empty:
            raise ValueError(f"El fichero CSV de capacidad {file_path.name} está vacío.")
        col_map = {_strip_accents(c): c for c in df.columns}
        matched_col = next((col_map[k] for k in _ACCEPTED_CAPACITY_KEYS if k in col_map), None)
        if matched_col is None:
            raise ValueError(
                f"El fichero {file_path.name} carece de columna válida de capacidad MW "
                f"(esperadas: {', '.join(_ACCEPTED_CAPACITY_KEYS)})."
            )
        series = pd.to_numeric(df[matched_col], errors="coerce")
        if series.isna().any():
            raise ValueError(f"El fichero {file_path.name} contiene valores nulos o no numéricos en '{matched_col}'.")
        if (series < 0.0).any():
            raise ValueError(f"El fichero {file_path.name} contiene valores negativos de capacidad MW.")
        available_mw = float(series.max())
        row_count = len(df)
        for label_key in ("substation", "subestacion", "node", "nudo", "name", "nombre"):
            if label_key in col_map:
                best_idx = int(series.idxmax())
                val = df.loc[best_idx, col_map[label_key]]
                if pd.notna(val) and str(val).strip():
                    node_desc = str(val).strip()
                    break
    elif ext == ".json":
        try:
            payload = json.loads(file_path.read_text(encoding="utf-8"))
        except Exception as exc:
            raise ValueError(f"JSON de capacidad malformado en {file_path.name}: {exc}") from exc

        records: List[Mapping[str, Any]] = []
        if isinstance(payload, dict):
            if any(isinstance(payload.get(k), list) for k in ("nodes", "data", "records", "substations")):
                for k in ("nodes", "data", "records", "substations"):
                    if isinstance(payload.get(k), list):
                        records = [r for r in payload[k] if isinstance(r, Mapping)]
                        break
            else:
                records = [payload]
        elif isinstance(payload, list):
            records = [r for r in payload if isinstance(r, Mapping)]

        if not records:
            raise ValueError(f"JSON de capacidad sin registros válidos en {file_path.name}.")

        values_mw: List[float] = []
        for rec in records:
            mw_val, n_name = _extract_capacity_from_dict(rec)
            if mw_val is None:
                raise ValueError(
                    f"Registro en {file_path.name} carece de campo válido de capacidad MW."
                )
            values_mw.append(mw_val)
            if node_desc is None and n_name:
                node_desc = n_name

        available_mw = max(values_mw)
        row_count = len(records)
    elif ext in (".xlsx", ".xls"):
        try:
            df = pd.read_excel(file_path)
        except Exception as exc:
            raise ValueError(f"No se pudo leer fichero Excel de capacidad {file_path.name}: {exc}") from exc
        if df.empty:
            raise ValueError(f"El fichero Excel {file_path.name} está vacío.")
        col_map = {_strip_accents(c): c for c in df.columns}
        matched_col = next((col_map[k] for k in _ACCEPTED_CAPACITY_KEYS if k in col_map), None)
        if matched_col is None:
            raise ValueError(f"El fichero {file_path.name} carece de columna válida de capacidad MW.")
        series = pd.to_numeric(df[matched_col], errors="coerce")
        if series.isna().any() or (series < 0.0).any():
            raise ValueError(f"Valores inválidos o negativos en '{matched_col}' de {file_path.name}.")
        available_mw = float(series.max())
        row_count = len(df)
    else:
        raise ValueError(f"Formato no soportado para capacidad local: {file_path.name}")

    artifact = _build_cached_artifact(
        file_path=file_path,
        layer_key="local_capacity_official",
        layer_name=file_path.name,
        source_agency="USER_LOCAL_OFFICIAL",
        service_type=f"LOCAL_{ext.lstrip('.').upper()}",
        endpoint_url=f"file://{_rel_path(file_path, repo_root)}",
        feature_count=row_count,
        repo_root=repo_root,
    )
    target_txt = f" en nudo '{node_desc}'" if node_desc else ""
    note = (
        f"Capacidad verificada desde archivo oficial local '{file_path.name}'{target_txt}: "
        f"{available_mw:.3f} MW disponibles ({row_count} registros). Sujeta a confirmación formal RD 1183/2020."
    )
    return GridCapacityStatus.VERIFICADA_ARCHIVO_LOCAL, available_mw, note, artifact


# ---------------------------------------------------------------------------
# 4. Corredor Preliminar de Evacuación y Cruce Fase 1 (EPSG:25830)
# ---------------------------------------------------------------------------


def _ensure_epsg25830(gdf: Optional[gpd.GeoDataFrame]) -> gpd.GeoDataFrame:
    if gdf is None or gdf.empty:
        return gpd.GeoDataFrame(geometry=[], crs="EPSG:25830")
    work = gdf.copy()
    if work.crs is None:
        raise ValueError("GeoDataFrame de entrada sin CRS definido; se exige EPSG:25830.")
    if str(work.crs).upper() != "EPSG:25830":
        work = work.to_crs("EPSG:25830")
    return work[work.geometry.notna() & (~work.geometry.is_empty)].copy()


def _append_unique(target: List[str], item: str) -> None:
    if item and item not in target:
        target.append(item)


def _evaluate_single_corridor(
    option_id: str,
    target_info: Mapping[str, Any],
    parcel_geom_25830: BaseGeometry,
    corridor_buffer_m: float,
    drove_bands_gdf: gpd.GeoDataFrame,
    state_layers_gdf: gpd.GeoDataFrame,
    gva_layers_gdf: gpd.GeoDataFrame,
    roads_gdf: gpd.GeoDataFrame,
) -> Tuple[EvacuationCorridorOption, List[Dict[str, Any]]]:
    target_geom: BaseGeometry = target_info["geom"]
    target_desc = str(target_info.get("description") or option_id)
    target_kv = target_info.get("voltage_kv")

    p_parcel, p_target = nearest_points(parcel_geom_25830, target_geom)
    line_length_m = round(float(p_parcel.distance(p_target)), 3)
    if line_length_m > 1e-6:
        line_geom: BaseGeometry = LineString([p_parcel, p_target])
        corridor_geom = line_geom.buffer(corridor_buffer_m)
    else:
        line_geom = LineString([(p_parcel.x, p_parcel.y), (p_parcel.x + 0.01, p_parcel.y)])
        corridor_geom = Point(p_parcel.x, p_parcel.y).buffer(corridor_buffer_m)

    corridor_area_m2 = round(float(corridor_geom.area), 3)
    exceeds_2km = bool(line_length_m > _PHASE1_2KM_LIMIT_M)

    crossed_layers: List[str] = []
    permits: List[str] = []
    crosses_benabal = False
    crosses_rn2000 = False
    crosses_forest = False

    # 1. Vías Pecuarias con banda legal (Cañada de Benabal, Coladas, Cordeles)
    if not drove_bands_gdf.empty:
        hits = drove_bands_gdf[drove_bands_gdf.geometry.intersects(corridor_geom)]
        for _, row in hits.iterrows():
            vp_name = str(row.get("name") or "Vía Pecuaria").strip()
            is_benabal = bool(row.get("is_canada_de_benabal")) or ("benabal" in _strip_accents(vp_name))
            if is_benabal:
                crosses_benabal = True
                _append_unique(crossed_layers, vp_name)
                _append_unique(
                    permits,
                    "Autorización de ocupación/cruzamiento de Vía Pecuaria (Cañada de Benabal, Ley 3/2014 CV)",
                )
            else:
                _append_unique(crossed_layers, f"Vía Pecuaria: {vp_name}")
                _append_unique(
                    permits,
                    "Autorización de cruzamiento de Vía Pecuaria (Ley 3/2014 CV)",
                )

    # 2. Capas Estatales (RN2000, MFE25, Montes Públicos, Hidrología, Sensibilidad)
    if not state_layers_gdf.empty:
        hits = state_layers_gdf[state_layers_gdf.geometry.intersects(corridor_geom)]
        for _, row in hits.iterrows():
            lkey = str(row.get("layer_key") or "").strip()
            ltitle = str(row.get("layer_title") or lkey).strip()
            feat_name = str(row.get("feature_name") or "").strip()

            if lkey == "red_natura_2000":
                crosses_rn2000 = True
                _append_unique(crossed_layers, ltitle or lkey)
                _append_unique(
                    permits,
                    "Evaluación de repercusiones sobre Red Natura 2000 (Art. 46 Ley 42/2007)",
                )
            elif lkey in ("mfe25_uso", "propiedad_montes"):
                crosses_forest = True
                _append_unique(crossed_layers, ltitle or lkey)
                _append_unique(
                    permits,
                    "Autorización forestal / ocupación de monte (Ley 3/1993 Forestal CV / PATFOR)",
                )
            elif lkey in ("vias_pecuarias", "icv_vias_pecuarias_9"):
                if "benabal" in _strip_accents(feat_name):
                    crosses_benabal = True
                _append_unique(crossed_layers, ltitle or lkey)
                _append_unique(
                    permits,
                    "Autorización de cruzamiento de Vía Pecuaria (Ley 3/2014 CV)",
                )
            elif lkey.startswith(("dph_", "snczi_", "rios_")):
                _append_unique(crossed_layers, ltitle or lkey)
                _append_unique(
                    permits,
                    "Autorización de cruzamiento de Dominio Público Hidráulico (Confederación Hidrográfica del Júcar)",
                )
            elif lkey in ("enp", "ibas", "ea_excl_ftv"):
                _append_unique(crossed_layers, ltitle or lkey)
                _append_unique(
                    permits,
                    "Evaluación ambiental / compatibilidad con espacio o indicador MITECO",
                )

    # 3. Capas Autonómicas GVA (IVM.Montes, MFE50, RN2000, Cauces, SNU-P)
    if not gva_layers_gdf.empty:
        hits = gva_layers_gdf[gva_layers_gdf.geometry.intersects(corridor_geom)]
        for _, row in hits.iterrows():
            lkey = str(row.get("layer_key") or "").strip()
            ltitle = str(row.get("layer_title") or lkey).strip()
            severity = str(row.get("restriction_severity") or "").strip().upper()

            if lkey in ("gva_plan_clasificacion", "gva_plan_zonificacion") and severity == "NONE":
                continue

            if lkey == "gva_ivm_rn2000":
                crosses_rn2000 = True
                _append_unique(crossed_layers, ltitle or lkey)
                _append_unique(
                    permits,
                    "Evaluación de repercusiones sobre Red Natura 2000 (Art. 46 Ley 42/2007)",
                )
            elif lkey in (
                "gva_ivm_montes",
                "gva_ivr_montes",
                "gva_ivr_tfepatfor",
                "gva_forestal_montes_conselleria_25",
                "gva_forestal_masas_49",
                "gva_forestal_mfe50_41",
            ):
                crosses_forest = True
                _append_unique(crossed_layers, ltitle or lkey)
                _append_unique(
                    permits,
                    "Autorización forestal / ocupación de monte (Ley 3/1993 Forestal CV / PATFOR)",
                )
            elif lkey in ("gva_ivr_inundacion", "gva_ot_cauces_3") or lkey.startswith("gva_ot_patricova"):
                _append_unique(crossed_layers, ltitle or lkey)
                _append_unique(
                    permits,
                    "Autorización de cruzamiento de cauces / compatibilidad PATRICOVA",
                )
            elif lkey in ("gva_plan_clasificacion", "gva_plan_zonificacion", "gva_ivm_planeamiento", "gva_ivm_agricolas", "gva_ivm_urbano"):
                _append_unique(crossed_layers, ltitle or lkey)
                _append_unique(
                    permits,
                    "Compatibilidad urbanística en Suelo No Urbanizable Protegido (LOTUP / Ayuntamiento)",
                )
            elif lkey in ("gva_ivm_paisaje", "gva_ivm_cultural", "gva_ivr_bic_entornos", "gva_ivm_conectores", "gva_ivr_corredores"):
                if severity != "NONE":
                    _append_unique(crossed_layers, ltitle or lkey)
                    _append_unique(
                        permits,
                        "Informe de integración paisajística / patrimonio o conectividad territorial",
                    )

    # 4. Viales / Carreteras Fase 0
    if not roads_gdf.empty:
        hits = roads_gdf[roads_gdf.geometry.intersects(corridor_geom)]
        for _, row in hits.iterrows():
            raw_r_name = row.get("road_name")
            raw_r_type = row.get("road_type")
            r_name = "" if raw_r_name is None or pd.isna(raw_r_name) else str(raw_r_name).strip()
            r_type = "vial" if raw_r_type is None or pd.isna(raw_r_type) else str(raw_r_type).strip() or "vial"
            label = f"Vial: {r_name} ({r_type})" if r_name else f"Vial ({r_type})"
            _append_unique(crossed_layers, label)
            _append_unique(
                permits,
                "Autorización de cruzamiento de carretera / dominio público viario (titular de la vía)",
            )

    if exceeds_2km:
        _append_unique(
            permits,
            "Ampliación de inventario ambiental/territorial más allá del radio de 2.000 m de Fase 1 (Zero-Hallucination)",
        )

    option = EvacuationCorridorOption(
        option_id=option_id,
        target_description=target_desc,
        target_voltage_kv=float(target_kv) if target_kv is not None else None,
        line_length_m=line_length_m,
        corridor_buffer_m=float(corridor_buffer_m),
        corridor_area_m2=corridor_area_m2,
        exceeds_phase1_2km_buffer=exceeds_2km,
        crossed_phase1_layers=crossed_layers,
        crosses_canada_de_benabal_band=crosses_benabal,
        crosses_rn2000=crosses_rn2000,
        crosses_forest_ivm_or_mfe=crosses_forest,
        required_crossing_permits=permits,
    )

    crossed_str = "; ".join(crossed_layers)
    geo_records = [
        {
            "option_id": option_id,
            "feature_role": "LINE",
            "target_description": target_desc,
            "length_m": line_length_m,
            "corridor_area_m2": corridor_area_m2,
            "crossed_layers": crossed_str,
            "geometry": line_geom,
        },
        {
            "option_id": option_id,
            "feature_role": "CORRIDOR_BUFFER",
            "target_description": target_desc,
            "length_m": line_length_m,
            "corridor_area_m2": corridor_area_m2,
            "crossed_layers": crossed_str,
            "geometry": corridor_geom,
        },
    ]
    return option, geo_records


def evaluate_evacuation_corridors_25830(
    parcel_geom_25830: BaseGeometry,
    mt_target: Optional[Mapping[str, Any]],
    at_target: Optional[Mapping[str, Any]],
    corridor_buffer_m: float = 5.0,
    drove_bands_gdf: Optional[gpd.GeoDataFrame] = None,
    state_layers_gdf: Optional[gpd.GeoDataFrame] = None,
    gva_layers_gdf: Optional[gpd.GeoDataFrame] = None,
    roads_gdf: Optional[gpd.GeoDataFrame] = None,
) -> Tuple[Optional[EvacuationCorridorOption], Optional[EvacuationCorridorOption], gpd.GeoDataFrame]:
    """Traza los corredores preliminares MT y AT en EPSG:25830 y evalúa cruzamientos con Fase 1."""
    drove_25830 = _ensure_epsg25830(drove_bands_gdf)
    state_25830 = _ensure_epsg25830(state_layers_gdf)
    gva_25830 = _ensure_epsg25830(gva_layers_gdf)
    roads_25830 = _ensure_epsg25830(roads_gdf)

    mt_option: Optional[EvacuationCorridorOption] = None
    at_option: Optional[EvacuationCorridorOption] = None
    geo_records: List[Dict[str, Any]] = []

    if mt_target is not None:
        mt_option, mt_recs = _evaluate_single_corridor(
            option_id="MT_DISTRIBUTION",
            target_info=mt_target,
            parcel_geom_25830=parcel_geom_25830,
            corridor_buffer_m=corridor_buffer_m,
            drove_bands_gdf=drove_25830,
            state_layers_gdf=state_25830,
            gva_layers_gdf=gva_25830,
            roads_gdf=roads_25830,
        )
        geo_records.extend(mt_recs)

    if at_target is not None:
        at_option, at_recs = _evaluate_single_corridor(
            option_id="AT_SUBSTATION",
            target_info=at_target,
            parcel_geom_25830=parcel_geom_25830,
            corridor_buffer_m=corridor_buffer_m,
            drove_bands_gdf=drove_25830,
            state_layers_gdf=state_25830,
            gva_layers_gdf=gva_25830,
            roads_gdf=roads_25830,
        )
        geo_records.extend(at_recs)

    if not geo_records:
        corr_gdf = gpd.GeoDataFrame(columns=_CORRIDOR_COLUMNS, geometry="geometry", crs="EPSG:25830")
    else:
        corr_gdf = gpd.GeoDataFrame(geo_records, columns=_CORRIDOR_COLUMNS, geometry="geometry", crs="EPSG:25830")
    return mt_option, at_option, corr_gdf


# ---------------------------------------------------------------------------
# 5. Orquestador completo T2.5 (RF-023)
# ---------------------------------------------------------------------------


def _row_to_osm_summary(row: Mapping[str, Any]) -> GridAssetSummary:
    raw_v = row.get("voltage_kv")
    voltage_kv = None if raw_v is None or pd.isna(raw_v) else float(raw_v)
    name_val = row.get("name")
    name = None if name_val is None or pd.isna(name_val) else str(name_val)
    return GridAssetSummary(
        source="OSM",
        asset_category=str(row["asset_category"]),
        stage_or_tag=f"power={row['power_tag']}",
        name=name,
        voltage_kv=voltage_kv,
        power_mw=None,
        distance_m=float(row["distance_m"]),
    )


def _row_to_gva_summary(row: Mapping[str, Any]) -> GridAssetSummary:
    raw_v = row.get("voltage_kv")
    voltage_kv = None if raw_v is None or pd.isna(raw_v) else float(raw_v)
    raw_p = row.get("power_mw")
    power_mw = None if raw_p is None or pd.isna(raw_p) else float(raw_p)
    fname = row.get("feature_name")
    name = None if fname is None or pd.isna(fname) else str(fname)
    return GridAssetSummary(
        source="GVA_2601",
        asset_category=str(row["asset_category"]),
        stage_or_tag=str(row["stage"]),
        name=name,
        voltage_kv=voltage_kv,
        power_mw=power_mw,
        distance_m=float(row["distance_m"]),
    )


def _read_optional_geojson(path: Path) -> Optional[gpd.GeoDataFrame]:
    if not (path.is_file() and path.stat().st_size > 2):
        return None
    gdf = gpd.read_file(path)
    if gdf.crs is None:
        gdf = gdf.set_crs("EPSG:25830")
    elif str(gdf.crs).upper() != "EPSG:25830":
        gdf = gdf.to_crs("EPSG:25830")
    return gdf


def run_grid_and_evacuation_analysis(
    repo_root: Path,
    force_refresh: bool = False,
) -> GridAndEvacuationResult:
    """Ejecuta el inventario OSM + GVA 2601_Fotovoltaicas, capacidad Zero-Hallucination y corredor MT/AT."""
    repo_root = Path(repo_root)
    params_cfg = yaml.safe_load((repo_root / "config" / "project_params.yaml").read_text(encoding="utf-8")) or {}
    catalog_cfg = yaml.safe_load((repo_root / "config" / "wfs_wms_catalog.yaml").read_text(encoding="utf-8")) or {}

    eng_cfg = params_cfg.get("engineering_phase2") or {}
    osm_radius_m = float(eng_cfg.get("osm_search_radius_m", 15000.0))
    osm_max_tile_deg = float(eng_cfg.get("osm_max_tile_deg", 0.08))
    osm_min_tile_deg = float(eng_cfg.get("osm_min_tile_deg", 0.01))
    gva_radius_m = float(eng_cfg.get("gva_fv_search_radius_m", 20000.0))
    corridor_buffer_m = float(eng_cfg.get("corridor_buffer_m", 5.0))

    services_cfg = catalog_cfg.get("services") or {}
    osm_services = services_cfg.get("osm") or {}
    gva_services = services_cfg.get("gva_icv") or {}
    map_api_url = str(osm_services.get("map_api", "https://api.openstreetmap.org/api/0.6/map.json"))
    overpass_api_url = str(osm_services.get("overpass_api", "https://overpass-api.de/api/interpreter"))
    gva_fv_wfs_url = str(gva_services.get("wfs_fotovoltaicas", "https://terramapas.icv.gva.es/2601_Fotovoltaicas"))

    processed_dir = repo_root / "data" / "processed"
    phase0_path = processed_dir / "phase0_summary.json"
    roads_rel = "data/processed/roads_12114A00200105_epsg25830.geojson"
    if phase0_path.is_file():
        p0_data = json.loads(phase0_path.read_text(encoding="utf-8"))
        parcel_rel = str((p0_data.get("parcel") or {}).get("processed_geojson_path") or "")
        roads_rel = str((p0_data.get("access_and_adjacency") or {}).get("roads_geojson_path") or roads_rel)
        parcel_path = repo_root / parcel_rel
    else:
        candidates = sorted(processed_dir.glob("parcel_*_epsg25830.geojson"))
        if not candidates:
            raise FileNotFoundError(f"No se encontró GeoJSON de parcela en {processed_dir}")
        parcel_path = candidates[0]

    parcel_gdf = gpd.read_file(parcel_path)
    if parcel_gdf.crs is None:
        raise ValueError("La parcela de entrada no tiene CRS.")
    if str(parcel_gdf.crs).upper() != "EPSG:25830":
        parcel_gdf = parcel_gdf.to_crs("EPSG:25830")
    parcel_geom = parcel_gdf.geometry.iloc[0]

    # 1. Infraestructura eléctrica OpenStreetMap (15 km)
    osm_dir = repo_root / "data" / "raw" / "phase2" / "osm"
    osm_bbox_4326 = _parcel_buffer_bbox_4326(parcel_geom, osm_radius_m)
    osm_elements, osm_artifacts = fetch_osm_power_elements(
        bbox_4326=osm_bbox_4326,
        osm_dir=osm_dir,
        map_api_url=map_api_url,
        overpass_api_url=overpass_api_url,
        max_tile_deg=osm_max_tile_deg,
        min_tile_deg=osm_min_tile_deg,
        force_refresh=force_refresh,
        repo_root=repo_root,
    )
    osm_gdf = parse_osm_power_elements(osm_elements, parcel_geom_25830=parcel_geom, radius_m=osm_radius_m)

    # 2. GVA 2601_Fotovoltaicas (20 km)
    gva_fv_dir = repo_root / "data" / "raw" / "phase2" / "gva_fv"
    gva_gdf, gva_artifacts = fetch_gva_fotovoltaicas_assets(
        wfs_url=gva_fv_wfs_url,
        parcel_geom_25830=parcel_geom,
        gva_fv_dir=gva_fv_dir,
        radius_m=gva_radius_m,
        force_refresh=force_refresh,
        repo_root=repo_root,
    )

    # 3. Capacidad de acceso (Zero-Hallucination)
    capacity_dir = repo_root / "data" / "raw" / "phase2" / "capacity"
    capacity_dir.mkdir(parents=True, exist_ok=True)
    capacity_status, available_capacity_mw, capacity_note, cap_artifact = ingest_local_capacity_file_if_present(
        capacity_dir=capacity_dir,
        repo_root=repo_root,
    )

    # 4. Resúmenes y selección de objetivos MT / AT
    osm_subs = osm_gdf[osm_gdf["asset_category"] == "substation"] if not osm_gdf.empty else osm_gdf
    osm_at = osm_gdf[osm_gdf["asset_category"] == "line_at"] if not osm_gdf.empty else osm_gdf
    osm_mt = osm_gdf[osm_gdf["asset_category"] == "line_mt"] if not osm_gdf.empty else osm_gdf

    nearest_osm_sub = _row_to_osm_summary(osm_subs.iloc[0]) if len(osm_subs) > 0 else None
    nearest_osm_at = _row_to_osm_summary(osm_at.iloc[0]) if len(osm_at) > 0 else None
    nearest_osm_mt = _row_to_osm_summary(osm_mt.iloc[0]) if len(osm_mt) > 0 else None

    gva_counts_by_stage: Dict[str, int] = {}
    if not gva_gdf.empty:
        for stage_val, cnt in gva_gdf["stage"].value_counts().items():
            gva_counts_by_stage[str(stage_val)] = int(cnt)

    gva_subs = gva_gdf[gva_gdf["asset_category"] == "substation"] if not gva_gdf.empty else gva_gdf
    gva_lines = gva_gdf[gva_gdf["asset_category"].isin(["line_at", "line_mt"])] if not gva_gdf.empty else gva_gdf
    gva_plants = gva_gdf[gva_gdf["asset_category"] == "pv_plant"] if not gva_gdf.empty else gva_gdf

    nearest_gva_sub = _row_to_gva_summary(gva_subs.iloc[0]) if len(gva_subs) > 0 else None
    nearest_gva_line = _row_to_gva_summary(gva_lines.iloc[0]) if len(gva_lines) > 0 else None
    nearest_gva_expedientes = [
        _row_to_gva_summary(row) for _, row in gva_plants.head(15).iterrows()
    ]

    # Selección de entronque MT más próximo (OSM line_mt o GVA line_mt/switching_center)
    mt_candidates: List[Tuple[float, Dict[str, Any]]] = []
    if len(osm_mt) > 0:
        r = osm_mt.iloc[0]
        kv = None if pd.isna(r["voltage_kv"]) else float(r["voltage_kv"])
        name_txt = str(r["name"]) if r["name"] is not None and not pd.isna(r["name"]) else str(r["osm_id"])
        kv_txt = f" ({kv:g} kV)" if kv is not None else ""
        mt_candidates.append(
            (
                float(r["distance_m"]),
                {
                    "geom": r["geometry"],
                    "description": f"Línea MT OSM {name_txt}{kv_txt}",
                    "voltage_kv": kv,
                },
            )
        )
    if not gva_gdf.empty:
        gva_mt_rows = gva_gdf[gva_gdf["asset_category"].isin(["line_mt", "switching_center"])]
        if len(gva_mt_rows) > 0:
            r = gva_mt_rows.iloc[0]
            kv = None if pd.isna(r["voltage_kv"]) else float(r["voltage_kv"])
            name_txt = str(r["feature_name"]) if r["feature_name"] is not None else str(r["layer_name"])
            mt_candidates.append(
                (
                    float(r["distance_m"]),
                    {
                        "geom": r["geometry"],
                        "description": f"Infraestructura MT GVA {name_txt}",
                        "voltage_kv": kv,
                    },
                )
            )
    mt_target = min(mt_candidates, key=lambda x: x[0])[1] if mt_candidates else None

    # Selección de subestación AT más próxima (OSM o GVA)
    sub_candidates: List[Tuple[float, Dict[str, Any]]] = []
    if len(osm_subs) > 0:
        r = osm_subs.iloc[0]
        kv = None if pd.isna(r["voltage_kv"]) else float(r["voltage_kv"])
        name_txt = str(r["name"]) if r["name"] is not None and not pd.isna(r["name"]) else str(r["osm_id"])
        kv_txt = f" ({kv:g} kV)" if kv is not None else ""
        sub_candidates.append(
            (
                float(r["distance_m"]),
                {
                    "geom": r["geometry"],
                    "description": f"Subestación OSM {name_txt}{kv_txt}",
                    "voltage_kv": kv,
                },
            )
        )
    if len(gva_subs) > 0:
        r = gva_subs.iloc[0]
        kv = None if pd.isna(r["voltage_kv"]) else float(r["voltage_kv"])
        name_txt = str(r["feature_name"]) if r["feature_name"] is not None else str(r["layer_name"])
        kv_txt = f" ({kv:g} kV)" if kv is not None else ""
        sub_candidates.append(
            (
                float(r["distance_m"]),
                {
                    "geom": r["geometry"],
                    "description": f"Subestación GVA {name_txt}{kv_txt}",
                    "voltage_kv": kv,
                },
            )
        )
    at_target = min(sub_candidates, key=lambda x: x[0])[1] if sub_candidates else None

    # 5. Cruce territorial de corredores con capas Fase 1
    drove_bands_gdf = _read_optional_geojson(processed_dir / "phase1_drove_roads_bands_epsg25830.geojson")
    state_layers_gdf = _read_optional_geojson(processed_dir / "phase1_state_layers_epsg25830.geojson")
    gva_layers_gdf = _read_optional_geojson(processed_dir / "phase1_gva_layers_epsg25830.geojson")
    roads_gdf = _read_optional_geojson(repo_root / roads_rel)

    mt_option, at_option, corr_gdf = evaluate_evacuation_corridors_25830(
        parcel_geom_25830=parcel_geom,
        mt_target=mt_target,
        at_target=at_target,
        corridor_buffer_m=corridor_buffer_m,
        drove_bands_gdf=drove_bands_gdf,
        state_layers_gdf=state_layers_gdf,
        gva_layers_gdf=gva_layers_gdf,
        roads_gdf=roads_gdf,
    )

    # 6. Exportación de GeoJSON EPSG:25830 y phase2_grid_evacuation.json
    grid_infra_rel = "data/processed/phase2_grid_infra_epsg25830.geojson"
    gva_fv_rel = "data/processed/phase2_gva_fv_epsg25830.geojson"
    corridor_rel = "data/processed/phase2_evacuation_corridor_epsg25830.geojson"

    _atomic_write_geojson_25830(osm_gdf, repo_root / grid_infra_rel, _GRID_INFRA_COLUMNS)
    _atomic_write_geojson_25830(gva_gdf, repo_root / gva_fv_rel, _GVA_FV_COLUMNS)
    _atomic_write_geojson_25830(corr_gdf, repo_root / corridor_rel, _CORRIDOR_COLUMNS)

    all_artifacts = [*osm_artifacts, *gva_artifacts]
    if cap_artifact is not None:
        all_artifacts.append(cap_artifact)

    result = GridAndEvacuationResult(
        crs="EPSG:25830",
        osm_search_radius_m=osm_radius_m,
        gva_search_radius_m=gva_radius_m,
        osm_substations_count=int(len(osm_subs)),
        osm_at_lines_count=int(len(osm_at)),
        osm_mt_lines_cables_count=int(len(osm_mt)),
        gva_fv_counts_by_stage=gva_counts_by_stage,
        nearest_osm_substation=nearest_osm_sub,
        nearest_osm_at_line=nearest_osm_at,
        nearest_osm_mt_line=nearest_osm_mt,
        nearest_gva_substation=nearest_gva_sub,
        nearest_gva_line=nearest_gva_line,
        nearest_gva_expedientes=nearest_gva_expedientes,
        capacity_status=capacity_status,
        available_capacity_mw=available_capacity_mw,
        capacity_note=capacity_note,
        evacuation_mt_option=mt_option,
        evacuation_at_option=at_option,
        grid_infra_geojson_path=grid_infra_rel,
        gva_fv_geojson_path=gva_fv_rel,
        evacuation_corridor_geojson_path=corridor_rel,
        raw_artifacts=all_artifacts,
    )

    _atomic_write_text(processed_dir / "phase2_grid_evacuation.json", result.model_dump_json(indent=2))
    return result
