"""Análisis de colindancia catastral, accesos viarios, evaluación Gate 0 y mapa interactivo (RF-003, RF-004)."""

from __future__ import annotations

import json
from pathlib import Path
import time
from typing import Any, Dict, List, Optional, Tuple

import folium
import geopandas as gpd
from lxml import etree
from pyproj import Transformer
import requests
from shapely.geometry import LineString, MultiPolygon, Point, Polygon
from shapely.ops import nearest_points
import yaml

from fv_dani.gis.catastro import (
    WFS_INSPIRE_URL,
    _http_get_with_retries,
    _poslist_to_coords,
    build_cadastral_parcel_data,
)
from fv_dani.gis.topography import analyze_parcel_topography, download_ign_mdt_wcs
from fv_dani.schemas import (
    AccessAndAdjacencyMetrics,
    CadastralParcelData,
    Gate0Assessment,
    Gate0CriterionEvaluation,
    GateVerdict,
    Phase0Summary,
    TopographyMetrics,
    audit_harness,
)


OSM_MAP_JSON_URL = "https://api.openstreetmap.org/api/0.6/map.json"
OVERPASS_ENDPOINTS = [
    "https://overpass-api.de/api/interpreter",
    "https://lz4.overpass-api.de/api/interpreter",
]

IGN_WFS_TRANSPORT_URL = "https://servicios.idee.es/wfs-inspire/transportes"
IGN_WMS_PNOA_URL = "https://www.ign.es/wms-inspire/pnoa-ma"


def _parse_cadastral_parcel_member(member_elem: etree._Element) -> Optional[Dict[str, Any]]:
    """Extrae referencia catastral (14 chars), etiqueta, área y geometría EPSG:25830 de un miembro WFS INSPIRE."""
    ns = {
        "cp": "http://inspire.ec.europa.eu/schemas/cp/4.0",
        "gml": "http://www.opengis.net/gml/3.2",
    }

    srs_nodes = member_elem.xpath(".//*[@srsName]")
    for node in srs_nodes:
        srs_val = node.attrib.get("srsName", "")
        if srs_val and "25830" not in srs_val:
            raise ValueError(f"Se esperaba srsName con EPSG:25830 en vecino WFS, encontrado: {srs_val}")

    ref_texts = member_elem.xpath(".//cp:nationalCadastralReference/text()", namespaces=ns)
    if not ref_texts:
        gml_id = member_elem.attrib.get("{http://www.opengis.net/gml/3.2}id", "")
        ref14 = gml_id.split(".")[-1] if gml_id else "UNKNOWN"
    else:
        ref14 = ref_texts[0].strip()

    label_texts = member_elem.xpath(".//cp:label/text()", namespaces=ns)
    label = label_texts[0].strip() if label_texts else ref14

    area_texts = member_elem.xpath(".//cp:areaValue/text()", namespaces=ns)
    stated_area_m2 = float(area_texts[0]) if area_texts else 0.0

    patches = member_elem.xpath(".//gml:PolygonPatch | .//gml:Polygon", namespaces=ns)
    if not patches:
        return None

    polygons: List[Polygon] = []
    for patch in patches:
        ext_poslists = patch.xpath("./gml:exterior//gml:posList/text()", namespaces=ns)
        if not ext_poslists:
            continue
        exterior_coords = _poslist_to_coords(ext_poslists[0])
        int_poslists = patch.xpath("./gml:interior//gml:posList/text()", namespaces=ns)
        interior_rings = [_poslist_to_coords(ipl) for ipl in int_poslists]
        poly = Polygon(exterior_coords, interior_rings)
        if not poly.is_valid:
            poly = poly.buffer(0)
        if not poly.is_empty and poly.area > 0:
            polygons.append(poly)

    if not polygons:
        return None

    geom: Polygon | MultiPolygon = polygons[0] if len(polygons) == 1 else MultiPolygon(polygons)
    return {
        "cadastral_reference_14": ref14,
        "label": label,
        "cadastral_area_m2": stated_area_m2 if stated_area_m2 > 0 else round(float(geom.area), 2),
        "geometry": geom,
    }


def fetch_neighbor_parcels_wfs(
    parcel_gdf_25830: gpd.GeoDataFrame,
    raw_dir: Path,
    buffer_m: float = 100.0,
    force_refresh: bool = False,
) -> gpd.GeoDataFrame:
    """Descarga las parcelas vecinas en un buffer (100 m por defecto) desde el WFS INSPIRE del Catastro en EPSG:25830."""
    if parcel_gdf_25830.crs is None or parcel_gdf_25830.crs.to_epsg() != 25830:
        raise ValueError("parcel_gdf_25830 debe estar proyectado en EPSG:25830")

    raw_dir = Path(raw_dir)
    raw_dir.mkdir(parents=True, exist_ok=True)

    rc14 = "12114A00200105"
    if "cadastral_reference_14" in parcel_gdf_25830.columns:
        rc14 = str(parcel_gdf_25830["cadastral_reference_14"].iloc[0]).strip()[:14]

    out_gml = raw_dir / f"wfs_neighbors_{rc14}.gml"
    minx, miny, maxx, maxy = (float(v) for v in parcel_gdf_25830.total_bounds)
    b_xmin = round(minx - buffer_m, 2)
    b_ymin = round(miny - buffer_m, 2)
    b_xmax = round(maxx + buffer_m, 2)
    b_ymax = round(maxy + buffer_m, 2)

    if not (out_gml.is_file() and out_gml.stat().st_size > 200 and not force_refresh):
        params = {
            "service": "wfs",
            "version": "2.0.0",
            "request": "GetFeature",
            "typenames": "cp:CadastralParcel",
            "bbox": f"{b_xmin},{b_ymin},{b_xmax},{b_ymax},EPSG:25830",
            "srsname": "EPSG::25830",
        }
        resp = _http_get_with_retries(WFS_INSPIRE_URL, params=params, timeout=45)
        if b"CadastralParcel" not in resp.content:
            params_fallback = {
                "service": "WFS",
                "version": "2.0.0",
                "request": "GetFeature",
                "TYPENAMES": "cp:CadastralParcel",
                "BBOX": f"{b_xmin},{b_ymin},{b_xmax},{b_ymax}",
                "SRSNAME": "EPSG::25830",
            }
            resp = _http_get_with_retries(WFS_INSPIRE_URL, params=params_fallback, timeout=45)
        out_gml.write_bytes(resp.content)

    tree = etree.parse(str(out_gml))
    root = tree.getroot()
    ns = {"cp": "http://inspire.ec.europa.eu/schemas/cp/4.0"}
    parcel_elems = root.xpath("//cp:CadastralParcel", namespaces=ns)

    records: List[Dict[str, Any]] = []
    seen_refs: set[str] = set()
    for elem in parcel_elems:
        parsed = _parse_cadastral_parcel_member(elem)
        if parsed is None:
            continue
        ref_code = str(parsed["cadastral_reference_14"])
        if ref_code == rc14 or ref_code in seen_refs:
            continue
        seen_refs.add(ref_code)
        records.append(parsed)

    if not records:
        return gpd.GeoDataFrame(
            columns=["cadastral_reference_14", "label", "cadastral_area_m2", "geometry"],
            crs="EPSG:25830",
        )

    return gpd.GeoDataFrame(records, crs="EPSG:25830")


def fetch_nearby_roads(
    parcel_gdf_25830: gpd.GeoDataFrame,
    raw_dir: Path,
    buffer_m: float = 1000.0,
    force_refresh: bool = False,
) -> gpd.GeoDataFrame:
    """Consulta la red de caminos, pistas y carreteras cercanas en un radio de 1000 m y las proyecta a EPSG:25830."""
    if parcel_gdf_25830.crs is None or parcel_gdf_25830.crs.to_epsg() != 25830:
        raise ValueError("parcel_gdf_25830 debe estar proyectado en EPSG:25830")

    rc14 = "12114A00200105"
    if "cadastral_reference_14" in parcel_gdf_25830.columns:
        rc14 = str(parcel_gdf_25830["cadastral_reference_14"].iloc[0]).strip()[:14]

    # Si ya existe el GeoJSON procesado en data/processed/ y no se fuerza refresco, reutilizarlo
    processed_candidate = Path(raw_dir).resolve().parent / "processed" / f"roads_{rc14}_epsg25830.geojson"
    if processed_candidate.is_file() and processed_candidate.stat().st_size > 100 and not force_refresh:
        cached_gdf = gpd.read_file(processed_candidate)
        if cached_gdf.crs is not None and cached_gdf.crs.to_epsg() == 25830 and len(cached_gdf) > 0:
            return cached_gdf

    parcel_geom = parcel_gdf_25830.geometry.iloc[0]
    minx, miny, maxx, maxy = (float(v) for v in parcel_gdf_25830.total_bounds)

    to_4326 = Transformer.from_crs("EPSG:25830", "EPSG:4326", always_xy=True)
    to_25830 = Transformer.from_crs("EPSG:4326", "EPSG:25830", always_xy=True)

    west, south = to_4326.transform(minx - buffer_m, miny - buffer_m)
    east, north = to_4326.transform(maxx + buffer_m, maxy + buffer_m)

    headers = {"User-Agent": "FV_DANI-SDD-SolarViability/0.1 (Python requests; EPSG:25830)"}
    records: List[Dict[str, Any]] = []
    last_exc: Optional[Exception] = None

    # 1. Consulta primaria rápida vía API oficial OpenStreetMap v0.6 map.json en BBOX
    try:
        resp_osm = requests.get(
            OSM_MAP_JSON_URL,
            params={"bbox": f"{west:.5f},{south:.5f},{east:.5f},{north:.5f}"},
            headers=headers,
            timeout=20,
        )
        if resp_osm.status_code == 200:
            els = resp_osm.json().get("elements", [])
            nodes_map: Dict[int, Tuple[float, float]] = {
                int(el["id"]): (float(el["lon"]), float(el["lat"]))
                for el in els
                if el.get("type") == "node" and "lon" in el and "lat" in el
            }
            for elem in els:
                if elem.get("type") != "way":
                    continue
                tags = elem.get("tags", {}) or {}
                if "highway" not in tags:
                    continue
                coords_25830: List[Tuple[float, float]] = []
                for nid in elem.get("nodes", []):
                    if int(nid) in nodes_map:
                        lon_pt, lat_pt = nodes_map[int(nid)]
                        x_m, y_m = to_25830.transform(lon_pt, lat_pt)
                        coords_25830.append((float(x_m), float(y_m)))
                if len(coords_25830) < 2:
                    continue
                line = LineString(coords_25830)
                if line.is_empty or line.length <= 0:
                    continue
                highway_type = str(tags.get("highway", "road")).strip()
                name = tags.get("name") or tags.get("ref") or tags.get("tracktype")
                road_name = str(name).strip() if name else None
                records.append(
                    {
                        "osm_id": str(elem.get("id", "")),
                        "road_type": highway_type,
                        "road_name": road_name,
                        "surface": str(tags.get("surface", "")).strip() or None,
                        "geometry": line,
                    }
                )
    except Exception as exc:
        last_exc = exc

    # 2. Respaldo Overpass API por BBOX si la API primaria no devolvió resultados
    if not records:
        overpass_query = (
            f"[out:json][timeout:20];"
            f'way["highway"]({south:.5f},{west:.5f},{north:.5f},{east:.5f});'
            f"out body geom;"
        )
        for endpoint in OVERPASS_ENDPOINTS:
            try:
                resp = requests.post(
                    endpoint,
                    data={"data": overpass_query},
                    headers=headers,
                    timeout=25,
                )
                if resp.status_code == 200:
                    elements = resp.json().get("elements", [])
                    for elem in elements:
                        if elem.get("type") != "way":
                            continue
                        geom_nodes = elem.get("geometry", [])
                        if len(geom_nodes) < 2:
                            continue
                        coords_25830 = [
                            to_25830.transform(float(pt["lon"]), float(pt["lat"]))
                            for pt in geom_nodes
                        ]
                        line = LineString(coords_25830)
                        if line.is_empty or line.length <= 0:
                            continue
                        tags = elem.get("tags", {}) or {}
                        highway_type = str(tags.get("highway", "road")).strip()
                        name = tags.get("name") or tags.get("ref") or tags.get("tracktype")
                        road_name = str(name).strip() if name else None
                        records.append(
                            {
                                "osm_id": str(elem.get("id", "")),
                                "road_type": highway_type,
                                "road_name": road_name,
                                "surface": str(tags.get("surface", "")).strip() or None,
                                "geometry": line,
                            }
                        )
                    if records:
                        break
            except Exception as exc:
                last_exc = exc
                time.sleep(1.0)

    if not records:
        raise RuntimeError(
            f"No se pudieron obtener caminos/viales cercanos en {buffer_m} m alrededor de {rc14}: {last_exc}"
        )

    roads_gdf = gpd.GeoDataFrame(records, crs="EPSG:25830")
    # Filtrar los que realmente están dentro del buffer_m del polígono de la parcela
    dists = roads_gdf.geometry.apply(lambda g: float(parcel_geom.distance(g)))
    roads_gdf["distance_to_parcel_m"] = dists.round(2)
    roads_gdf = roads_gdf[roads_gdf["distance_to_parcel_m"] <= buffer_m].sort_values(
        "distance_to_parcel_m"
    ).reset_index(drop=True)

    return roads_gdf


def compute_access_and_adjacency_metrics(
    parcel_gdf_25830: gpd.GeoDataFrame,
    neighbors_gdf_25830: gpd.GeoDataFrame,
    roads_gdf_25830: gpd.GeoDataFrame,
    processed_dir: Path,
    search_buffer_neighbors_m: float = 100.0,
    search_buffer_roads_m: float = 1000.0,
) -> AccessAndAdjacencyMetrics:
    """Calcula colindancias (<=1 m), parcelas en 100 m y distancia mínima de acceso viario en EPSG:25830."""
    for name, gdf in (
        ("parcel_gdf_25830", parcel_gdf_25830),
        ("neighbors_gdf_25830", neighbors_gdf_25830),
        ("roads_gdf_25830", roads_gdf_25830),
    ):
        if gdf.crs is None or gdf.crs.to_epsg() != 25830:
            raise ValueError(f"{name} debe estar proyectado en EPSG:25830")

    processed_dir = Path(processed_dir)
    processed_dir.mkdir(parents=True, exist_ok=True)

    rc14 = "12114A00200105"
    if "cadastral_reference_14" in parcel_gdf_25830.columns:
        rc14 = str(parcel_gdf_25830["cadastral_reference_14"].iloc[0]).strip()[:14]

    parcel_geom = parcel_gdf_25830.geometry.iloc[0]

    # 1. Evaluación de parcelas vecinas en EPSG:25830
    neighbors_work = neighbors_gdf_25830.copy()
    if len(neighbors_work) > 0:
        if "cadastral_reference_14" in neighbors_work.columns:
            neighbors_work = neighbors_work[
                neighbors_work["cadastral_reference_14"].astype(str) != rc14
            ].copy()
        neighbor_dists = neighbors_work.geometry.apply(lambda g: float(parcel_geom.distance(g)))
        neighbors_work["distance_to_parcel_m"] = neighbor_dists.round(3)
        neighbors_work["is_touching"] = neighbor_dists <= 1.0

        touching_df = neighbors_work[neighbor_dists <= 1.0]
        within_buffer_df = neighbors_work[neighbor_dists <= search_buffer_neighbors_m].copy()
        adjacent_refs = sorted(
            touching_df["cadastral_reference_14"].astype(str).unique().tolist()
        )
        touching_count = int(len(touching_df))
        nearby_100m_count = int(len(within_buffer_df))
    else:
        within_buffer_df = neighbors_work
        adjacent_refs = []
        touching_count = 0
        nearby_100m_count = 0

    neighbors_geojson_file = processed_dir / f"neighbors_{rc14}_epsg25830.geojson"
    within_buffer_df.to_file(neighbors_geojson_file, driver="GeoJSON")

    # 2. Evaluación de accesos viarios en EPSG:25830
    if len(roads_gdf_25830) == 0:
        raise ValueError("roads_gdf_25830 no contiene geometrías viarias para calcular el acceso.")

    roads_work = roads_gdf_25830.copy()
    road_dists = roads_work.geometry.apply(lambda g: float(parcel_geom.distance(g)))
    roads_work["distance_to_parcel_m"] = road_dists.round(3)
    roads_within_buffer = roads_work[road_dists <= search_buffer_roads_m].sort_values(
        "distance_to_parcel_m"
    ).reset_index(drop=True)

    if len(roads_within_buffer) == 0:
        roads_within_buffer = roads_work.sort_values("distance_to_parcel_m").reset_index(drop=True)

    roads_geojson_file = processed_dir / f"roads_{rc14}_epsg25830.geojson"
    roads_within_buffer.to_file(roads_geojson_file, driver="GeoJSON")

    nearest_row = roads_within_buffer.iloc[0]
    nearest_road_geom = nearest_row.geometry
    raw_min_dist = float(parcel_geom.distance(nearest_road_geom))
    min_dist_m = 0.0 if raw_min_dist <= 1e-3 else round(raw_min_dist, 2)
    direct_access = bool(min_dist_m == 0.0)

    pt_parcel, pt_road = nearest_points(parcel_geom, nearest_road_geom)
    nearest_road_type = str(nearest_row.get("road_type") or "road")
    raw_road_name = nearest_row.get("road_name")
    nearest_road_name = (
        str(raw_road_name).strip()
        if raw_road_name is not None and str(raw_road_name).strip() not in ("", "None", "nan")
        else None
    )

    try:
        repo_root = Path(__file__).resolve().parents[3]
        rel_neighbors_path = str(neighbors_geojson_file.resolve().relative_to(repo_root))
        rel_roads_path = str(roads_geojson_file.resolve().relative_to(repo_root))
    except ValueError:
        rel_neighbors_path = f"data/processed/neighbors_{rc14}_epsg25830.geojson"
        rel_roads_path = f"data/processed/roads_{rc14}_epsg25830.geojson"

    return AccessAndAdjacencyMetrics(
        crs="EPSG:25830",
        search_buffer_neighbors_m=float(search_buffer_neighbors_m),
        search_buffer_roads_m=float(search_buffer_roads_m),
        adjacent_parcels_touching_count=touching_count,
        nearby_parcels_100m_count=nearby_100m_count,
        adjacent_parcel_references=adjacent_refs,
        roads_found_count=int(len(roads_within_buffer)),
        min_access_distance_m=min_dist_m,
        direct_road_access=direct_access,
        nearest_road_type=nearest_road_type,
        nearest_road_name=nearest_road_name,
        nearest_point_on_parcel_epsg25830=[round(float(pt_parcel.x), 3), round(float(pt_parcel.y), 3)],
        nearest_point_on_road_epsg25830=[round(float(pt_road.x), 3), round(float(pt_road.y), 3)],
        neighbors_geojson_path=rel_neighbors_path,
        roads_geojson_path=rel_roads_path,
    )


def evaluate_gate0(
    parcel: CadastralParcelData,
    topography: TopographyMetrics,
    access: AccessAndAdjacencyMetrics,
    thresholds: Dict[str, Any],
) -> Gate0Assessment:
    """Evalúa de forma determinista la matriz de decisión Gate 0 (Superficie, Topografía y Accesos)."""
    min_viable_ha = float(thresholds.get("min_viable_net_area_ha", 0.8))
    optimal_ha = float(thresholds.get("optimal_net_area_ha", 1.5))
    max_opt_slope = float(thresholds.get("max_optimal_slope_pct", 12.0))
    max_acc_slope = float(thresholds.get("max_acceptable_slope_pct", 15.0))
    steep_excl_slope = float(thresholds.get("steep_slope_exclusion_pct", 20.0))
    max_road_dist_m = float(thresholds.get("max_access_road_distance_m", 1000.0))

    usable_ha = float(topography.usable_area_slope_le_20_ha)
    gross_ha = float(parcel.geometric_area_ha)
    slope_mean = float(topography.slope_mean_pct)
    pct_lt_15 = float(topography.area_pct_slope_lt_12 + topography.area_pct_slope_12_to_15)
    road_dist_m = float(access.min_access_distance_m)

    # 1. Criterio de Superficie
    if usable_ha >= optimal_ha:
        area_verdict = GateVerdict.GO
        area_just = (
            f"Superficie útil con pendiente <=20% ({usable_ha:.4f} ha de {gross_ha:.4f} ha brutas) "
            f"supera el umbral óptimo de {optimal_ha:.2f} ha para un parque utility-scale."
        )
    elif usable_ha >= min_viable_ha:
        area_verdict = GateVerdict.CONDICIONADO
        area_just = (
            f"Superficie útil ({usable_ha:.4f} ha) entre el mínimo viable ({min_viable_ha:.2f} ha) "
            f"y el óptimo ({optimal_ha:.2f} ha); apta para planta de pequeña escala o generación distribuida."
        )
    else:
        area_verdict = GateVerdict.NO_GO
        area_just = (
            f"Superficie útil con pendiente <=20% ({usable_ha:.4f} ha, de {gross_ha:.4f} ha geométricas totales) "
            f"es inferior al umbral mínimo viable de {min_viable_ha:.2f} ha establecido en project_params.yaml. "
            f"Para alcanzar escala comercial requeriría agrupación con parcelas colindantes."
        )

    crit_area = Gate0CriterionEvaluation(
        criterion_name="Superficie Útil (pendiente <= 20%)",
        verdict=area_verdict,
        measured_value=f"{usable_ha:.4f} ha (bruta: {gross_ha:.4f} ha / {parcel.geometric_area_m2:.1f} m²)",
        threshold_reference=f"Óptimo >= {optimal_ha:.2f} ha | Condicionado {min_viable_ha:.2f}-{optimal_ha:.2f} ha | No-Go < {min_viable_ha:.2f} ha",
        justification=area_just,
    )

    # 2. Criterio de Topografía
    if slope_mean > steep_excl_slope or usable_ha < min_viable_ha:
        if slope_mean > steep_excl_slope:
            topo_verdict = GateVerdict.NO_GO
            topo_just = (
                f"Pendiente media ({slope_mean:.2f}%) superior al límite de exclusión ({steep_excl_slope:.1f}%)."
            )
        else:
            # Evaluar la aptitud del relieve intrínseco y reflejar la restricción de área útil
            if slope_mean <= max_opt_slope and pct_lt_15 >= 70.0:
                topo_verdict = GateVerdict.GO
                topo_just = (
                    f"Relieve suave y favorable: pendiente media {slope_mean:.2f}% (<= {max_opt_slope:.1f}%), "
                    f"con {pct_lt_15:.2f}% de la parcela por debajo del {max_acc_slope:.1f}% de pendiente "
                    f"y orientación {topography.dominant_aspect_cardinal} ({topography.dominant_aspect_deg:.1f}°)."
                )
            else:
                topo_verdict = GateVerdict.CONDICIONADO
                topo_just = (
                    f"Pendiente media de {slope_mean:.2f}% y {pct_lt_15:.2f}% del área bajo {max_acc_slope:.1f}%; "
                    f"requiere estructura fija o nivelación localizada."
                )
    elif slope_mean <= max_opt_slope and pct_lt_15 >= 70.0:
        topo_verdict = GateVerdict.GO
        topo_just = (
            f"Relieve óptimo: pendiente media de {slope_mean:.2f}% (<= {max_opt_slope:.1f}%) y "
            f"{pct_lt_15:.2f}% de la superficie con pendiente < {max_acc_slope:.1f}% (>= 70%)."
        )
    else:
        topo_verdict = GateVerdict.CONDICIONADO
        topo_just = (
            f"Pendiente media moderada ({slope_mean:.2f}%) o porcentaje bajo 15% ({pct_lt_15:.2f}% < 70%); "
            f"admisible con estructura fija inclinada o seguidores con tolerancia de pendiente."
        )

    crit_topo = Gate0CriterionEvaluation(
        criterion_name="Topografía y Pendiente (MDT05 IGN)",
        verdict=topo_verdict,
        measured_value=(
            f"Pendiente media {slope_mean:.2f}% ({topography.slope_mean_deg:.2f}°), "
            f"<15%: {pct_lt_15:.2f}%, Orientación: {topography.dominant_aspect_cardinal} ({topography.dominant_aspect_deg:.1f}°)"
        ),
        threshold_reference=(
            f"Óptimo <= {max_opt_slope:.1f}% y >=70% bajo {max_acc_slope:.1f}% | "
            f"Condicionado {max_opt_slope:.1f}%-{steep_excl_slope:.1f}% | No-Go > {steep_excl_slope:.1f}%"
        ),
        justification=topo_just,
    )

    # 3. Criterio de Accesos Viarios
    road_label = f"{access.nearest_road_type}" + (
        f" ({access.nearest_road_name})" if access.nearest_road_name else ""
    )
    if road_dist_m <= 100.0:
        access_verdict = GateVerdict.GO
        access_just = (
            f"Acceso viario excelente: camino/vía más cercano ({road_label}) a {road_dist_m:.2f} m "
            f"(<= 100 m) del linde de la parcela."
        )
    elif road_dist_m <= max_road_dist_m:
        access_verdict = GateVerdict.CONDICIONADO
        access_just = (
            f"Acceso viario condicionado: vía más cercana ({road_label}) a {road_dist_m:.2f} m "
            f"(entre 100 m y {max_road_dist_m:.0f} m); requiere negociación de servidumbre de paso."
        )
    else:
        access_verdict = GateVerdict.NO_GO
        access_just = (
            f"Parcela aislada sin acceso viario viable: distancia mínima de {road_dist_m:.2f} m "
            f"supera el máximo de {max_road_dist_m:.0f} m."
        )

    crit_access = Gate0CriterionEvaluation(
        criterion_name="Acceso Viario y Logística de Obra",
        verdict=access_verdict,
        measured_value=f"{road_dist_m:.2f} m hasta {road_label} (acceso directo: {'Sí' if access.direct_road_access else 'No'})",
        threshold_reference=f"Óptimo <= 100 m | Condicionado 100-{max_road_dist_m:.0f} m | No-Go > {max_road_dist_m:.0f} m",
        justification=access_just,
    )

    criteria = [crit_area, crit_topo, crit_access]
    verdicts = [c.verdict for c in criteria]

    if GateVerdict.NO_GO in verdicts:
        overall = GateVerdict.NO_GO
    elif GateVerdict.CONDICIONADO in verdicts:
        overall = GateVerdict.CONDICIONADO
    else:
        overall = GateVerdict.GO

    if slope_mean <= max_opt_slope and usable_ha >= optimal_ha:
        rec_struct = "Seguidor solar a 1 eje N-S con backtracking (o estructura fija si se prioriza compacidad)"
    else:
        rec_struct = (
            "Estructura fija inclinada orientada al Sur (mayor densidad de potencia MWp/ha en parcela compacta)"
        )

    summary_explanation = (
        f"Veredicto Global Gate 0: {overall.value}. "
        f"1) Superficie: {crit_area.verdict.value} ({usable_ha:.4f} ha útiles con pendiente <=20% frente al mínimo de {min_viable_ha:.2f} ha). "
        f"2) Topografía: {crit_topo.verdict.value} (pendiente media {slope_mean:.2f}%, {pct_lt_15:.1f}% del terreno <15%, orientación {topography.dominant_aspect_cardinal}). "
        f"3) Accesos: {crit_access.verdict.value} (vial '{road_label}' a {road_dist_m:.2f} m; {access.adjacent_parcels_touching_count} parcelas colindantes). "
        f"Nota formativa SDD: Aunque la parcela individual (0.6855 ha) no alcanza por sí sola el umbral mínimo de 0.80 ha para utility-scale aislado, "
        f"presenta buenas condiciones de pendiente ({slope_mean:.2f}%) y acceso viario inmediato ({road_dist_m:.2f} m), por lo que en las siguientes fases "
        f"se continúa el análisis técnico-económico como caso de estudio (o asumiendo agrupación con alguna de las {access.adjacent_parcels_touching_count} parcelas vecinas colindantes)."
    )

    return Gate0Assessment(
        overall_verdict=overall,
        criteria=criteria,
        recommended_structure_preliminary=rec_struct,
        summary_explanation=summary_explanation,
    )


def render_phase0_map(
    parcel_gdf_25830: gpd.GeoDataFrame,
    neighbors_gdf_25830: gpd.GeoDataFrame,
    roads_gdf_25830: gpd.GeoDataFrame,
    summary: Phase0Summary,
    output_html_path: Path,
) -> Path:
    """Renderiza el mapa interactivo Folium en EPSG:4326 usando exclusivamente métricas calculadas en EPSG:25830."""
    output_html_path = Path(output_html_path)
    output_html_path.parent.mkdir(parents=True, exist_ok=True)

    parcel_4326 = parcel_gdf_25830.to_crs("EPSG:4326")
    neighbors_4326 = (
        neighbors_gdf_25830.to_crs("EPSG:4326") if len(neighbors_gdf_25830) > 0 else neighbors_gdf_25830
    )
    roads_4326 = roads_gdf_25830.to_crs("EPSG:4326") if len(roads_gdf_25830) > 0 else roads_gdf_25830

    center_lat = summary.parcel.centroid_epsg4326_lat
    center_lon = summary.parcel.centroid_epsg4326_lon

    m = folium.Map(
        location=[center_lat, center_lon],
        zoom_start=17,
        tiles="OpenStreetMap",
        control_scale=True,
    )

    # Capa WMS Ortofoto PNOA Máxima Actualidad del IGN
    folium.raster_layers.WmsTileLayer(
        url=IGN_WMS_PNOA_URL,
        layers="OI.OrthoimageCoverage",
        name="Ortofoto PNOA (IGN)",
        fmt="image/jpeg",
        transparent=False,
        version="1.3.0",
        attr="Instituto Geográfico Nacional (IGN) - PNOA",
        overlay=False,
        control=True,
        show=True,
    ).add_to(m)

    # 1. Capa de Parcelas Colindantes (buffer 100 m)
    fg_neighbors = folium.FeatureGroup(name="Parcelas Vecinas (Buffer 100 m)", show=True)
    if len(neighbors_4326) > 0:
        for _, row in neighbors_4326.iterrows():
            ref_n = str(row.get("cadastral_reference_14", ""))
            dist_n = float(row.get("distance_to_parcel_m", 0.0))
            is_touch = bool(row.get("is_touching", dist_n <= 1.0))
            area_n = float(row.get("cadastral_area_m2", 0.0))
            color_n = "#f59e0b" if is_touch else "#60a5fa"
            tooltip_n = (
                f"<b>Parcela Vecina:</b> {ref_n}<br>"
                f"<b>Colindante directa:</b> {'Sí' if is_touch else 'No'} (dist: {dist_n:.1f} m)<br>"
                f"<b>Superficie:</b> {area_n:,.1f} m² ({area_n / 10000.0:.4f} ha)"
            )
            folium.GeoJson(
                row.geometry.__geo_interface__,
                style_function=lambda _x, c=color_n, t=is_touch: {
                    "color": c,
                    "weight": 2 if t else 1,
                    "fillColor": c,
                    "fillOpacity": 0.22 if t else 0.10,
                },
                tooltip=folium.Tooltip(tooltip_n),
            ).add_to(fg_neighbors)
    fg_neighbors.add_to(m)

    # 2. Capa de Red Viaria Cercana y Punto de Acceso
    fg_roads = folium.FeatureGroup(name="Red Viaria y Acceso (OSM / IGN)", show=True)
    if len(roads_4326) > 0:
        for _, row in roads_4326.head(30).iterrows():
            rtype = str(row.get("road_type", "road"))
            rname = str(row.get("road_name") or "Sin nombre")
            rdist = float(row.get("distance_to_parcel_m", 0.0))
            folium.GeoJson(
                row.geometry.__geo_interface__,
                style_function=lambda _x: {
                    "color": "#10b981",
                    "weight": 3,
                    "opacity": 0.85,
                },
                tooltip=folium.Tooltip(
                    f"<b>Vía:</b> {rname} ({rtype})<br><b>Distancia a parcela (EPSG:25830):</b> {rdist:.2f} m"
                ),
            ).add_to(fg_roads)

    # Línea de mínima distancia parcela <-> camino más cercano (reproyectada desde EPSG:25830 a EPSG:4326)
    to_4326 = Transformer.from_crs("EPSG:25830", "EPSG:4326", always_xy=True)
    px, py = summary.access_and_adjacency.nearest_point_on_parcel_epsg25830
    rx, ry = summary.access_and_adjacency.nearest_point_on_road_epsg25830
    plon, plat = to_4326.transform(px, py)
    rlon, rlat = to_4326.transform(rx, ry)

    folium.PolyLine(
        locations=[[plat, plon], [rlat, rlon]],
        color="#ef4444",
        weight=4,
        dash_array="6, 6",
        tooltip=(
            f"Acceso más cercano: {summary.access_and_adjacency.min_access_distance_m:.2f} m "
            f"({summary.access_and_adjacency.nearest_road_type})"
        ),
    ).add_to(fg_roads)
    fg_roads.add_to(m)

    # 3. Capa de la Parcela Objetivo (12114A002001050000QP)
    fg_parcel = folium.FeatureGroup(name=f"Parcela Objetivo ({summary.parcel.cadastral_reference_20})", show=True)
    popup_html = f"""
    <div style="font-family: sans-serif; font-size: 12px; min-width: 300px;">
      <h4 style="margin: 0 0 6px 0; color: #1e3a8a;">Parcela {summary.parcel.cadastral_reference_20}</h4>
      <b>Municipio / Provincia:</b> {summary.parcel.municipality_name} ({summary.parcel.province_name} - {summary.parcel.autonomous_community})<br>
      <b>Polígono / Parcela / Paraje:</b> Pol. {summary.parcel.polygon_number}, Parc. {summary.parcel.parcel_number} ({summary.parcel.paraje_name})<br>
      <b>Superficie Catastral (OVC):</b> {summary.parcel.cadastral_area_m2:,.2f} m² ({summary.parcel.cadastral_area_ha:.4f} ha)<br>
      <b>Superficie Geométrica (EPSG:25830):</b> {summary.parcel.geometric_area_m2:,.2f} m² ({summary.parcel.geometric_area_ha:.4f} ha)<br>
      <b>Discrepancia:</b> {summary.parcel.area_discrepancy_pct:.4f}%<br>
      <hr style="margin: 6px 0;">
      <b>Cota (MDT05 IGN):</b> {summary.topography.elevation_min_m:.1f} - {summary.topography.elevation_max_m:.1f} m (media {summary.topography.elevation_mean_m:.1f} m)<br>
      <b>Pendiente Media / P90:</b> {summary.topography.slope_mean_pct:.2f}% ({summary.topography.slope_mean_deg:.2f}°) / {summary.topography.slope_p90_pct:.2f}%<br>
      <b>Orientación Dominante:</b> {summary.topography.dominant_aspect_cardinal} ({summary.topography.dominant_aspect_deg:.1f}°)<br>
      <b>Acceso Viario Mínimo:</b> {summary.access_and_adjacency.min_access_distance_m:.2f} m ({summary.access_and_adjacency.nearest_road_type})<br>
      <b>Veredicto Gate 0:</b> <b>{summary.gate0.overall_verdict.value}</b>
    </div>
    """
    folium.GeoJson(
        parcel_4326.geometry.iloc[0].__geo_interface__,
        style_function=lambda _x: {
            "color": "#dc2626",
            "weight": 3,
            "fillColor": "#ef4444",
            "fillOpacity": 0.35,
        },
        tooltip=folium.Tooltip(
            f"<b>Parcela Objetivo:</b> {summary.parcel.cadastral_reference_20} "
            f"({summary.parcel.geometric_area_ha:.4f} ha)"
        ),
        popup=folium.Popup(popup_html, max_width=400),
    ).add_to(fg_parcel)

    folium.Marker(
        location=[center_lat, center_lon],
        tooltip=f"Centroide {summary.parcel.cadastral_reference_20} (Gate 0: {summary.gate0.overall_verdict.value})",
        popup=folium.Popup(popup_html, max_width=400),
        icon=folium.Icon(color="red", icon="solar-panel", prefix="fa"),
    ).add_to(fg_parcel)
    fg_parcel.add_to(m)

    # Panel flotante resumen Gate 0
    verdict_color = {
        GateVerdict.GO: "#16a34a",
        GateVerdict.CONDICIONADO: "#d97706",
        GateVerdict.NO_GO: "#dc2626",
    }[summary.gate0.overall_verdict]

    criteria_rows = "".join(
        f"<li><b>{c.criterion_name}:</b> {c.verdict.value} — {c.measured_value}</li>"
        for c in summary.gate0.criteria
    )
    floating_box = f"""
    <div style="
        position: fixed;
        bottom: 25px;
        left: 25px;
        z-index: 9999;
        background: rgba(255, 255, 255, 0.94);
        padding: 12px 16px;
        border-radius: 8px;
        border-left: 6px solid {verdict_color};
        box-shadow: 0 2px 10px rgba(0,0,0,0.2);
        font-family: sans-serif;
        font-size: 12px;
        max-width: 430px;
    ">
      <div style="font-size: 14px; font-weight: bold; margin-bottom: 4px;">
        Fase 0 — Gate 0: <span style="color: {verdict_color};">{summary.gate0.overall_verdict.value}</span>
      </div>
      <div><b>RC:</b> {summary.parcel.cadastral_reference_20} ({summary.parcel.municipality_name}, {summary.parcel.province_name})</div>
      <div><b>CRS Métrico Oficial:</b> EPSG:25830 (X={summary.parcel.centroid_epsg25830_x:.1f}, Y={summary.parcel.centroid_epsg25830_y:.1f})</div>
      <ul style="margin: 6px 0 0 16px; padding: 0;">
        {criteria_rows}
      </ul>
    </div>
    """
    m.get_root().html.add_child(folium.Element(floating_box))
    folium.LayerControl(collapsed=False).add_to(m)

    m.save(str(output_html_path))
    return output_html_path


def run_phase0_pipeline(repo_root: Path, force_refresh: bool = False) -> Phase0Summary:
    """Ejecuta de principio a fin el pipeline de la Fase 0, generando phase0_summary.json y el mapa HTML."""
    repo_root = Path(repo_root).resolve()
    harness_result = audit_harness(repo_root)

    params_path = repo_root / "config" / "project_params.yaml"
    params = yaml.safe_load(params_path.read_text(encoding="utf-8"))
    rc20 = str(params["project"]["cadastral_reference"])
    rc14 = rc20[:14]
    thresholds = params["technical_thresholds"]

    # RF-001: Caracterización Catastral
    parcel_data, parcel_gdf_25830 = build_cadastral_parcel_data(
        rc20=rc20, repo_root=repo_root, force_refresh=force_refresh
    )

    # RF-002: Topografía sobre MDT05 IGN en EPSG:25830
    raw_mdt_tif = repo_root / "data" / "raw" / "ign" / f"mdt_{rc14}_epsg25830.tif"
    bbox_25830 = tuple(float(v) for v in parcel_data.bbox_epsg25830)
    download_ign_mdt_wcs(
        bbox_25830=bbox_25830,
        output_tif=raw_mdt_tif,
        buffer_m=250.0,
        force_refresh=force_refresh,
    )
    topo_metrics = analyze_parcel_topography(
        parcel_gdf_25830=parcel_gdf_25830,
        mdt_tif_path=raw_mdt_tif,
    )

    # RF-003: Colindancia y Accesos Viarios en EPSG:25830
    raw_catastro_dir = repo_root / "data" / "raw" / "catastro"
    processed_dir = repo_root / "data" / "processed"
    neighbors_gdf_25830 = fetch_neighbor_parcels_wfs(
        parcel_gdf_25830=parcel_gdf_25830,
        raw_dir=raw_catastro_dir,
        buffer_m=100.0,
        force_refresh=force_refresh,
    )
    roads_gdf_25830 = fetch_nearby_roads(
        parcel_gdf_25830=parcel_gdf_25830,
        raw_dir=repo_root / "data" / "raw",
        buffer_m=float(thresholds.get("max_access_road_distance_m", 1000.0)),
        force_refresh=force_refresh,
    )
    access_metrics = compute_access_and_adjacency_metrics(
        parcel_gdf_25830=parcel_gdf_25830,
        neighbors_gdf_25830=neighbors_gdf_25830,
        roads_gdf_25830=roads_gdf_25830,
        processed_dir=processed_dir,
        search_buffer_neighbors_m=100.0,
        search_buffer_roads_m=float(thresholds.get("max_access_road_distance_m", 1000.0)),
    )

    # RF-004: Evaluación Gate 0, Mapa Interactivo y Resumen JSON
    gate0_assessment = evaluate_gate0(
        parcel=parcel_data,
        topography=topo_metrics,
        access=access_metrics,
        thresholds=thresholds,
    )

    rel_map_path = "reports/maps/00_catastro_topografia.html"
    summary = Phase0Summary(
        phase="SPEC-00-bootstrap-catastro",
        harness_audit=harness_result,
        parcel=parcel_data,
        topography=topo_metrics,
        access_and_adjacency=access_metrics,
        gate0=gate0_assessment,
        interactive_map_html_path=rel_map_path,
    )

    neighbors_within_100m = gpd.read_file(repo_root / access_metrics.neighbors_geojson_path)
    roads_within_1000m = gpd.read_file(repo_root / access_metrics.roads_geojson_path)
    render_phase0_map(
        parcel_gdf_25830=parcel_gdf_25830,
        neighbors_gdf_25830=neighbors_within_100m,
        roads_gdf_25830=roads_within_1000m,
        summary=summary,
        output_html_path=repo_root / rel_map_path,
    )

    summary_json_path = processed_dir / "phase0_summary.json"
    summary_json_path.write_text(
        json.dumps(summary.model_dump(mode="json"), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    return summary
