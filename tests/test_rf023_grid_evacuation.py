"""Tests TDD unitarios (sin red) e integración real para T2.5: Infraestructura eléctrica, GVA 2601 y evacuación (RF-023)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List
from unittest.mock import Mock

import geopandas as gpd
import pandas as pd
import pytest
import requests
from pyproj import Transformer
from shapely.geometry import LineString, Point, Polygon

from fv_dani.engineering.grid_evacuation import (
    discover_gva_fotovoltaicas_layers,
    evaluate_evacuation_corridors_25830,
    fetch_gva_fotovoltaicas_assets,
    fetch_osm_power_elements,
    generate_bbox_tiles_4326,
    ingest_local_capacity_file_if_present,
    parse_osm_power_elements,
    parse_voltage_kv,
    run_grid_and_evacuation_analysis,
)
from fv_dani.schemas import (
    GridAndEvacuationResult,
    GridCapacityStatus,
)


REPO_ROOT = Path(__file__).resolve().parent.parent
_TO_4326 = Transformer.from_crs("EPSG:25830", "EPSG:4326", always_xy=True)


def _pt_4326(x_25830: float, y_25830: float) -> tuple[float, float]:
    lon, lat = _TO_4326.transform(x_25830, y_25830)
    return float(lon), float(lat)


def _mock_response(
    status_code: int = 200,
    content: bytes = b"",
    json_payload: Any = None,
) -> Mock:
    resp = Mock()
    resp.status_code = status_code
    if json_payload is not None:
        raw = json.dumps(json_payload).encode("utf-8")
        resp.content = raw
        resp.text = raw.decode("utf-8")
        resp.json.return_value = json_payload
    else:
        resp.content = content
        resp.text = content.decode("utf-8", errors="replace")
        resp.json.side_effect = ValueError("No JSON payload")
    if status_code >= 400:
        err = requests.HTTPError(f"HTTP {status_code}")
        err.response = resp
        resp.raise_for_status.side_effect = err
    else:
        resp.raise_for_status.return_value = None
    return resp


# ---------------------------------------------------------------------------
# 1. Teselado OSM <= 0.08°, subdivisión recursiva HTTP 400 hasta 0.01° y caché
# ---------------------------------------------------------------------------


@pytest.mark.rf("RF-023")
def test_generate_bbox_tiles_and_recursive_400_subdivision_and_cache(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Valida teselado <= 0,08°, subdivisión recursiva en 4 cuadrantes ante HTTP 400 y lectura offline."""
    tiles = generate_bbox_tiles_4326((-0.80, 39.85, -0.55, 40.05), max_tile_deg=0.08)
    assert len(tiles) >= 12
    for w, s, e, n in tiles:
        assert w < e and s < n
        assert (e - w) <= 0.08 + 1e-9
        assert (n - s) <= 0.08 + 1e-9

    with pytest.raises(ValueError):
        generate_bbox_tiles_4326((-0.55, 39.85, -0.80, 40.05), max_tile_deg=0.08)

    # Caja pequeña de 0.04° x 0.04° (1 sola tesela inicial) que devuelve HTTP 400 en 0.04°,
    # obliga a subdividir en 4 subteselas de 0.02° x 0.02°, y una subtesela vuelve a dar HTTP 400
    # subdividiendo hasta 0.01° x 0.01°.
    bbox_4326 = (-0.70, 39.92, -0.66, 39.96)
    requested_widths: List[float] = []

    lon_sub, lat_sub = _pt_4326(698500.0, 4424500.0)

    def fake_get(url: str, params: Dict[str, Any] | None = None, **kwargs: Any) -> Mock:
        assert "map.json" in url
        bbox_str = str((params or {}).get("bbox", ""))
        w, s, e, n = [float(v) for v in bbox_str.split(",")]
        width = round(e - w, 6)
        height = round(n - s, 6)
        requested_widths.append(width)
        assert width >= 0.01 - 1e-6 and height >= 0.01 - 1e-6

        if width > 0.025:
            return _mock_response(status_code=400, content=b"You requested too many nodes (limit is 50000).")
        # Primera subtesela (SW: w ~= -0.70, s ~= 39.92) de 0.02° también excede 50.000 nodos
        if width > 0.015 and abs(w - (-0.70)) < 1e-4 and abs(s - 39.92) < 1e-4:
            return _mock_response(status_code=400, content=b"Too many nodes")
        if abs(w - (-0.68)) < 1e-4 and abs(s - 39.94) < 1e-4:
            return _mock_response(
                status_code=200,
                json_payload={
                    "elements": [
                        {
                            "type": "node",
                            "id": 9001,
                            "lat": lat_sub,
                            "lon": lon_sub,
                            "tags": {"power": "substation", "name": "ST Torás Mock", "voltage": "66000"},
                        }
                    ]
                },
            )
        # Tesela válida vacía sin elementos eléctricos
        return _mock_response(status_code=200, json_payload={"elements": []})

    monkeypatch.setattr("fv_dani.engineering.grid_evacuation.requests.get", fake_get)

    osm_dir = tmp_path / "data" / "raw" / "phase2" / "osm"
    elements, artifacts = fetch_osm_power_elements(
        bbox_4326=bbox_4326,
        osm_dir=osm_dir,
        map_api_url="https://api.openstreetmap.org/api/0.6/map.json",
        overpass_api_url="https://overpass-api.de/api/interpreter",
        max_tile_deg=0.08,
        min_tile_deg=0.01,
        force_refresh=True,
        repo_root=tmp_path,
        retry_backoff_s=0.0,
    )

    assert any(w == pytest.approx(0.04, abs=1e-4) for w in requested_widths)
    assert any(w == pytest.approx(0.02, abs=1e-4) for w in requested_widths)
    assert any(w == pytest.approx(0.01, abs=1e-4) for w in requested_widths)
    assert len(elements) == 1
    assert elements[0]["id"] == 9001
    assert len(artifacts) == 7  # 3 subteselas de 0.02° + 4 subteselas de 0.01°
    assert all(len(a.sha256) == 64 for a in artifacts)
    assert not (osm_dir / "overpass_power_15km.json").exists()

    # Relectura 100% offline desde caché con force_refresh=False
    def fail_network(*args: Any, **kwargs: Any) -> Mock:
        raise AssertionError("No debe realizarse ninguna llamada de red con force_refresh=False y caché completa.")

    monkeypatch.setattr("fv_dani.engineering.grid_evacuation.requests.get", fail_network)
    monkeypatch.setattr("fv_dani.engineering.grid_evacuation.requests.post", fail_network)

    cached_elements, cached_artifacts = fetch_osm_power_elements(
        bbox_4326=bbox_4326,
        osm_dir=osm_dir,
        map_api_url="https://api.openstreetmap.org/api/0.6/map.json",
        overpass_api_url="https://overpass-api.de/api/interpreter",
        max_tile_deg=0.08,
        min_tile_deg=0.01,
        force_refresh=False,
        repo_root=tmp_path,
        retry_backoff_s=0.0,
    )
    assert len(cached_elements) == 1
    assert cached_elements[0]["id"] == 9001
    assert len(cached_artifacts) == 7
    assert {a.sha256 for a in cached_artifacts} == {a.sha256 for a in artifacts}


@pytest.mark.rf("RF-023")
def test_osm_overpass_fallback_on_429_timeout_and_offline_cache(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Valida respaldo Overpass API ante HTTP 429 / timeout en map.json y su lectura offline en caché."""
    bbox_4326 = (-0.70, 39.92, -0.66, 39.96)
    lon1, lat1 = _pt_4326(698300.0, 4424300.0)
    lon2, lat2 = _pt_4326(698600.0, 4424400.0)

    def fake_get_429(url: str, **kwargs: Any) -> Mock:
        return _mock_response(status_code=429, content=b"Too Many Requests")

    overpass_payload = {
        "elements": [
            {
                "type": "way",
                "id": 5501,
                "geometry": [{"lat": lat1, "lon": lon1}, {"lat": lat2, "lon": lon2}],
                "tags": {"power": "line", "voltage": "20000", "name": "LMT Torás-Viver"},
            }
        ]
    }
    post_calls: List[str] = []

    def fake_post(url: str, data: Dict[str, Any] | None = None, **kwargs: Any) -> Mock:
        post_calls.append(str((data or {}).get("data", "")))
        return _mock_response(status_code=200, json_payload=overpass_payload)

    monkeypatch.setattr("fv_dani.engineering.grid_evacuation.requests.get", fake_get_429)
    monkeypatch.setattr("fv_dani.engineering.grid_evacuation.requests.post", fake_post)

    osm_dir = tmp_path / "data" / "raw" / "phase2" / "osm"
    elements, artifacts = fetch_osm_power_elements(
        bbox_4326=bbox_4326,
        osm_dir=osm_dir,
        map_api_url="https://api.openstreetmap.org/api/0.6/map.json",
        overpass_api_url="https://overpass-api.de/api/interpreter",
        max_tile_deg=0.08,
        min_tile_deg=0.01,
        force_refresh=True,
        repo_root=tmp_path,
        retry_backoff_s=0.0,
    )

    overpass_file = osm_dir / "overpass_power_15km.json"
    assert overpass_file.is_file()
    assert len(post_calls) == 1
    assert 'nwr["power"="substation"]' in post_calls[0]
    assert 'way["power"~"^(line|minor_line|cable)$"]' in post_calls[0]
    assert len(elements) == 1
    assert elements[0]["id"] == 5501
    assert any(a.raw_file_path.endswith("overpass_power_15km.json") for a in artifacts)

    # Relectura offline desde overpass_power_15km.json sin red
    def fail_network(*args: Any, **kwargs: Any) -> Mock:
        raise AssertionError("No debe llamarse a la red si overpass_power_15km.json está cacheado.")

    monkeypatch.setattr("fv_dani.engineering.grid_evacuation.requests.get", fail_network)
    monkeypatch.setattr("fv_dani.engineering.grid_evacuation.requests.post", fail_network)

    cached_elements, cached_artifacts = fetch_osm_power_elements(
        bbox_4326=bbox_4326,
        osm_dir=osm_dir,
        map_api_url="https://api.openstreetmap.org/api/0.6/map.json",
        overpass_api_url="https://overpass-api.de/api/interpreter",
        max_tile_deg=0.08,
        min_tile_deg=0.01,
        force_refresh=False,
        repo_root=tmp_path,
        retry_backoff_s=0.0,
    )
    assert len(cached_elements) == 1
    assert cached_elements[0]["id"] == 5501
    assert cached_artifacts[0].sha256 == artifacts[0].sha256


# ---------------------------------------------------------------------------
# 2. Tensión, clasificación MT/AT, ambos formatos OSM y filtro 15 km EPSG:25830
# ---------------------------------------------------------------------------


@pytest.mark.rf("RF-023")
def test_parse_voltage_kv_and_parse_osm_power_elements_formats_dedup_radius() -> None:
    """Verifica parse_voltage_kv, clasificación MT/AT, formato map.json + Overpass, deduplicación y <= 15 km."""
    assert parse_voltage_kv("20000") == pytest.approx(20.0)
    assert parse_voltage_kv("132000;66000") == pytest.approx(132.0)
    assert parse_voltage_kv("20 kV") == pytest.approx(20.0)
    assert parse_voltage_kv("220000/132000") == pytest.approx(220.0)
    assert parse_voltage_kv("400") == pytest.approx(0.4)
    assert parse_voltage_kv(None) is None
    assert parse_voltage_kv("") is None
    assert parse_voltage_kv("sin_dato") is None

    parcel_geom = Polygon([(698000, 4424200), (698100, 4424200), (698100, 4424300), (698000, 4424300)])

    # Coordenadas reales alrededor de la parcela sintética
    lon_n1, lat_n1 = _pt_4326(698500, 4424250)  # ~400 m
    lon_n2, lat_n2 = _pt_4326(698900, 4424250)
    lon_at1, lat_at1 = _pt_4326(699500, 4424250)  # ~1400 m
    lon_at2, lat_at2 = _pt_4326(700000, 4424250)
    lon_sub, lat_sub = _pt_4326(702100, 4424250)  # ~4000 m
    lon_far, lat_far = _pt_4326(716500, 4424250)  # > 18 km (fuera de 15 km)

    elements = [
        # Nodos para map.json way
        {"type": "node", "id": 100, "lat": lat_n1, "lon": lon_n1},
        {"type": "node", "id": 101, "lat": lat_n2, "lon": lon_n2},
        # Way map.json con id=100 (mismo ID numérico que node 100 -> NO debe colisionar)
        {
            "type": "way",
            "id": 100,
            "nodes": [100, 101],
            "tags": {"power": "line", "voltage": "20 kV", "name": "Línea MT 20 kV"},
        },
        # Duplicado exacto de way 100 -> debe deduplicarse
        {
            "type": "way",
            "id": 100,
            "nodes": [100, 101],
            "tags": {"power": "line", "voltage": "20 kV", "name": "Línea MT 20 kV"},
        },
        # Way Overpass out body geom (AT 132/66 kV)
        {
            "type": "way",
            "id": 200,
            "geometry": [{"lat": lat_at1, "lon": lon_at1}, {"lat": lat_at2, "lon": lon_at2}],
            "tags": {"power": "line", "voltage": "132000;66000", "ref": "LAT-132"},
        },
        # Cable subterráneo sin voltage -> line_mt
        {
            "type": "way",
            "id": 201,
            "geometry": [{"lat": lat_n1, "lon": lon_n1}, {"lat": lat_n2, "lon": lon_n2}],
            "tags": {"power": "cable"},
        },
        # Subestación (node directo)
        {
            "type": "node",
            "id": 300,
            "lat": lat_sub,
            "lon": lon_sub,
            "tags": {"power": "substation", "name": "ST Viver", "voltage": "220000"},
        },
        # Elemento fuera de 15 km -> debe excluirse
        {
            "type": "node",
            "id": 400,
            "lat": lat_far,
            "lon": lon_far,
            "tags": {"power": "substation", "name": "ST Lejana"},
        },
        # Elemento no eléctrico (highway) -> debe ignorarse
        {
            "type": "way",
            "id": 500,
            "geometry": [{"lat": lat_n1, "lon": lon_n1}, {"lat": lat_n2, "lon": lon_n2}],
            "tags": {"highway": "track"},
        },
    ]

    gdf = parse_osm_power_elements(elements, parcel_geom_25830=parcel_geom, radius_m=15000.0)
    assert str(gdf.crs).upper() == "EPSG:25830"
    assert list(gdf.columns) == ["osm_id", "asset_category", "power_tag", "name", "voltage_kv", "distance_m", "geometry"]
    assert len(gdf) == 4  # way/100, way/200, way/201, node/300

    by_id = {row["osm_id"]: row for _, row in gdf.iterrows()}
    assert by_id["way/100"]["asset_category"] == "line_mt"
    assert by_id["way/100"]["voltage_kv"] == pytest.approx(20.0)
    assert by_id["way/200"]["asset_category"] == "line_at"
    assert by_id["way/200"]["voltage_kv"] == pytest.approx(132.0)
    assert by_id["way/201"]["asset_category"] == "line_mt"
    assert pd.isna(by_id["way/201"]["voltage_kv"])
    assert by_id["node/300"]["asset_category"] == "substation"
    assert by_id["node/300"]["distance_m"] == pytest.approx(4000.0, abs=1.0)
    assert (gdf["distance_m"] <= 15000.0).all()

    # Lista vacía -> GeoDataFrame vacío válido en EPSG:25830
    empty_gdf = parse_osm_power_elements([], parcel_geom_25830=parcel_geom, radius_m=15000.0)
    assert empty_gdf.empty
    assert str(empty_gdf.crs).upper() == "EPSG:25830"


# ---------------------------------------------------------------------------
# 3. GVA 2601_Fotovoltaicas: GetCapabilities, normalización, GML y <= 20 km
# ---------------------------------------------------------------------------


@pytest.mark.rf("RF-023")
def test_discover_gva_fotovoltaicas_layers_and_fetch_gml_mocked(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Valida descubrimiento dinámico de 2601_Fotovoltaicas, rechazo ExceptionReport, normalización y filtro <= 20 km."""
    cap_xml = b"""<?xml version="1.0" encoding="UTF-8"?>
    <wfs:WFS_Capabilities version="1.1.0"
      xmlns:wfs="http://www.opengis.net/wfs"
      xmlns:ms="http://mapserver.gis.umn.edu/mapserver">
      <FeatureTypeList>
        <FeatureType><Name>ms:LocalizacionExpedientes</Name></FeatureType>
        <FeatureType><Name>ms:Explotacion.Subestaciones</Name></FeatureType>
        <FeatureType><Name>ms:Tramitacion.Plantas</Name></FeatureType>
      </FeatureTypeList>
    </wfs:WFS_Capabilities>"""

    layers = discover_gva_fotovoltaicas_layers(cap_xml)
    assert layers == [
        "ms:LocalizacionExpedientes",
        "ms:Explotacion.Subestaciones",
        "ms:Tramitacion.Plantas",
    ]

    exception_xml = b"""<?xml version="1.0" encoding="UTF-8"?>
    <ows:ExceptionReport xmlns:ows="http://www.opengis.net/ows" version="1.1.0">
      <ows:Exception exceptionCode="InvalidParameterValue">
        <ows:ExceptionText>Layer unknown</ows:ExceptionText>
      </ows:Exception>
    </ows:ExceptionReport>"""
    with pytest.raises(RuntimeError, match="ExceptionReport"):
        discover_gva_fotovoltaicas_layers(exception_xml)

    gml_substation = b"""<?xml version="1.0" encoding="UTF-8"?>
    <wfs:FeatureCollection xmlns:wfs="http://www.opengis.net/wfs"
      xmlns:gml="http://www.opengis.net/gml"
      xmlns:ms="http://mapserver.gis.umn.edu/mapserver">
      <gml:featureMember>
        <ms:Explotacion.Subestaciones>
          <ms:msGeometry>
            <gml:Point srsName="EPSG:25830"><gml:pos>701100 4424250</gml:pos></gml:Point>
          </ms:msGeometry>
          <ms:nombre>ST Altura FV</ms:nombre>
          <ms:tension_kv>66</ms:tension_kv>
        </ms:Explotacion.Subestaciones>
      </gml:featureMember>
      <gml:featureMember>
        <ms:Explotacion.Subestaciones>
          <ms:msGeometry>
            <gml:Point srsName="EPSG:25830"><gml:pos>725000 4424250</gml:pos></gml:Point>
          </ms:msGeometry>
          <ms:nombre>ST Fuera 20km</ms:nombre>
          <ms:tension_kv>220</ms:tension_kv>
        </ms:Explotacion.Subestaciones>
      </gml:featureMember>
    </wfs:FeatureCollection>"""

    gml_plant = b"""<?xml version="1.0" encoding="UTF-8"?>
    <wfs:FeatureCollection xmlns:wfs="http://www.opengis.net/wfs"
      xmlns:gml="http://www.opengis.net/gml"
      xmlns:ms="http://mapserver.gis.umn.edu/mapserver">
      <gml:featureMember>
        <ms:Tramitacion.Plantas>
          <ms:msGeometry>
            <gml:Polygon srsName="EPSG:25830">
              <gml:exterior><gml:LinearRing>
                <gml:posList>700000 4424000 700200 4424000 700200 4424200 700000 4424200 700000 4424000</gml:posList>
              </gml:LinearRing></gml:exterior>
            </gml:Polygon>
          </ms:msGeometry>
          <ms:denominacion>PSF Viver I</ms:denominacion>
          <ms:potencia_mw>12.5</ms:potencia_mw>
        </ms:Tramitacion.Plantas>
      </gml:featureMember>
    </wfs:FeatureCollection>"""

    gml_empty = b"""<?xml version="1.0" encoding="UTF-8"?>
    <wfs:FeatureCollection xmlns:wfs="http://www.opengis.net/wfs" xmlns:gml="http://www.opengis.net/gml"/>"""

    def fake_ogc_get(url: str, params: Dict[str, Any] | None = None, **kwargs: Any) -> Mock:
        p = {k.upper(): v for k, v in (params or {}).items()}
        if p.get("REQUEST") == "GetCapabilities":
            return _mock_response(200, content=cap_xml)
        tname = str(p.get("TYPENAME") or p.get("TYPENAMES") or "")
        if tname == "ms:Explotacion.Subestaciones":
            return _mock_response(200, content=gml_substation)
        if tname == "ms:Tramitacion.Plantas":
            return _mock_response(200, content=gml_plant)
        return _mock_response(200, content=gml_empty)

    monkeypatch.setattr("fv_dani.engineering.grid_evacuation.http_get_with_retries", fake_ogc_get)
    monkeypatch.setattr("fv_dani.regulatory.ogc_clients.http_get_with_retries", fake_ogc_get)

    parcel_geom = Polygon([(698000, 4424200), (698100, 4424200), (698100, 4424300), (698000, 4424300)])
    gva_dir = tmp_path / "data" / "raw" / "phase2" / "gva_fv"

    gva_gdf, gva_artifacts = fetch_gva_fotovoltaicas_assets(
        wfs_url="https://terramapas.icv.gva.es/2601_Fotovoltaicas",
        parcel_geom_25830=parcel_geom,
        gva_fv_dir=gva_dir,
        radius_m=20000.0,
        force_refresh=True,
        repo_root=tmp_path,
    )

    assert (gva_dir / "wfs_2601_capabilities.xml").is_file()
    assert (gva_dir / "wfs_ms_Explotacion_Subestaciones.gml").is_file()
    assert (gva_dir / "wfs_ms_Tramitacion_Plantas.gml").is_file()
    assert (gva_dir / "wfs_ms_LocalizacionExpedientes.gml").is_file()
    assert len(gva_artifacts) == 4  # 1 GetCapabilities + 3 GMLs

    assert str(gva_gdf.crs).upper() == "EPSG:25830"
    assert len(gva_gdf) == 2  # ST Fuera 20km excluida (>20 km)
    assert set(gva_gdf["asset_category"]) == {"substation", "pv_plant"}
    assert set(gva_gdf["stage"]) == {"Explotacion", "Tramitacion"}

    # Relectura 100% offline con force_refresh=False
    def fail_ogc(*args: Any, **kwargs: Any) -> Mock:
        raise AssertionError("No debe consultarse red GVA WFS con force_refresh=False.")

    monkeypatch.setattr("fv_dani.engineering.grid_evacuation.http_get_with_retries", fail_ogc)
    monkeypatch.setattr("fv_dani.regulatory.ogc_clients.http_get_with_retries", fail_ogc)

    cached_gdf, cached_arts = fetch_gva_fotovoltaicas_assets(
        wfs_url="https://terramapas.icv.gva.es/2601_Fotovoltaicas",
        parcel_geom_25830=parcel_geom,
        gva_fv_dir=gva_dir,
        radius_m=20000.0,
        force_refresh=False,
        repo_root=tmp_path,
    )
    assert len(cached_gdf) == 2
    assert len(cached_arts) == 4


# ---------------------------------------------------------------------------
# 4. Política Zero-Hallucination Capacidad e ingesta local
# ---------------------------------------------------------------------------


@pytest.mark.rf("RF-023")
def test_zero_hallucination_capacity_ingestion_and_validation(tmp_path: Path) -> None:
    """Valida CONSULTA_PORTAL_REQUERIDA sin archivo, ingesta local válida y rechazo de archivo corrupto/negativo."""
    cap_dir = tmp_path / "data" / "raw" / "phase2" / "capacity"
    cap_dir.mkdir(parents=True, exist_ok=True)
    # Un .gitkeep no debe contar como archivo oficial
    (cap_dir / ".gitkeep").write_text("", encoding="utf-8")

    status, mw, note, artifact = ingest_local_capacity_file_if_present(cap_dir, repo_root=tmp_path)
    assert status == GridCapacityStatus.CONSULTA_PORTAL_REQUERIDA
    assert mw is None
    assert artifact is None
    assert "i-DE" in note and "REE" in note
    assert "RD 1183/2020" in note

    # Archivo CSV válido
    csv_file = cap_dir / "ide_capacidad_toras.csv"
    csv_file.write_text("substation,voltage_kv,available_capacity_mw\nST Viver,66,3.75\n", encoding="utf-8")
    status_csv, mw_csv, note_csv, art_csv = ingest_local_capacity_file_if_present(cap_dir, repo_root=tmp_path)
    assert status_csv == GridCapacityStatus.VERIFICADA_ARCHIVO_LOCAL
    assert mw_csv == pytest.approx(3.75)
    assert art_csv is not None and len(art_csv.sha256) == 64
    assert "ST Viver" in note_csv

    # Archivo JSON válido
    csv_file.unlink()
    json_file = cap_dir / "ree_capacidad.json"
    json_file.write_text(json.dumps({"node": "SE Segorbe 220kV", "available_capacity_mw": 14.2}), encoding="utf-8")
    status_json, mw_json, _, art_json = ingest_local_capacity_file_if_present(cap_dir, repo_root=tmp_path)
    assert status_json == GridCapacityStatus.VERIFICADA_ARCHIVO_LOCAL
    assert mw_json == pytest.approx(14.2)
    assert art_json is not None

    # Rechazo de archivo CSV sin columnas válidas
    json_file.unlink()
    csv_bad_cols = cap_dir / "bad_cols.csv"
    csv_bad_cols.write_text("col_a,col_b\n1,2\n", encoding="utf-8")
    with pytest.raises(ValueError):
        ingest_local_capacity_file_if_present(cap_dir, repo_root=tmp_path)

    # Rechazo de archivo CSV con valores negativos de MW
    csv_bad_cols.unlink()
    csv_neg = cap_dir / "neg_mw.csv"
    csv_neg.write_text("substation,available_capacity_mw\nST Viver,-2.0\n", encoding="utf-8")
    with pytest.raises(ValueError):
        ingest_local_capacity_file_if_present(cap_dir, repo_root=tmp_path)

    # Rechazo de JSON malformado
    csv_neg.unlink()
    json_corrupt = cap_dir / "corrupt.json"
    json_corrupt.write_text("{not_valid_json", encoding="utf-8")
    with pytest.raises(ValueError):
        ingest_local_capacity_file_if_present(cap_dir, repo_root=tmp_path)


# ---------------------------------------------------------------------------
# 5. Corredor preliminar de evacuación y cruce contra capas Fase 1 (2 km)
# ---------------------------------------------------------------------------


@pytest.mark.rf("RF-023")
def test_evaluate_evacuation_corridors_crossings_and_2km_flag() -> None:
    """Valida cálculo métrico EPSG:25830 del corredor MT/AT, cruzamientos Fase 1 y flag > 2.000 m."""
    parcel_geom = Polygon([(698000, 4424200), (698100, 4424200), (698100, 4424300), (698000, 4424300)])

    # Línea MT a 600 m al Este (x=698700); Subestación AT a 3500 m al Este (x=701600)
    mt_target = LineString([(698700, 4424150), (698700, 4424350)])
    at_target = Point(701600, 4424250)

    drove_bands_gdf = gpd.GeoDataFrame(
        [
            {
                "name": "Cañada de Benabal",
                "is_canada_de_benabal": True,
                "geometry": Polygon([(698200, 4424100), (698275, 4424100), (698275, 4424400), (698200, 4424400)]),
            }
        ],
        crs="EPSG:25830",
    )
    state_layers_gdf = gpd.GeoDataFrame(
        [
            {
                "layer_key": "red_natura_2000",
                "layer_title": "Red Natura 2000",
                "restriction_severity": "CONDITIONAL",
                "feature_name": "Alt Palància",
                "geometry": Polygon([(698350, 4424100), (698450, 4424100), (698450, 4424400), (698350, 4424400)]),
            }
        ],
        crs="EPSG:25830",
    )
    gva_layers_gdf = gpd.GeoDataFrame(
        [
            {
                "layer_key": "gva_ivm_montes",
                "layer_title": "ms:IVM.Montes",
                "restriction_severity": "HARD_EXCLUSION",
                "feature_name": "Monte Torás",
                "geometry": Polygon([(698500, 4424100), (698600, 4424100), (698600, 4424400), (698500, 4424400)]),
            },
            {
                "layer_key": "gva_plan_clasificacion",
                "layer_title": "ms:Planeamiento.Clasificacion",
                "restriction_severity": "NONE",
                "feature_name": "SNU-C común",
                "geometry": Polygon([(698000, 4424000), (699000, 4424000), (699000, 4424500), (698000, 4424500)]),
            },
        ],
        crs="EPSG:25830",
    )
    roads_gdf = gpd.GeoDataFrame(
        [
            {
                "road_type": "tertiary",
                "road_name": "Carretera de la Estación",
                "geometry": LineString([(698150, 4424100), (698150, 4424400)]),
            },
            {
                "road_type": "track",
                "road_name": float("nan"),
                "geometry": LineString([(698180, 4424100), (698180, 4424400)]),
            },
        ],
        crs="EPSG:25830",
    )

    mt_opt, at_opt, corr_gdf = evaluate_evacuation_corridors_25830(
        parcel_geom_25830=parcel_geom,
        mt_target={"geom": mt_target, "description": "Línea MT 20 kV OSM", "voltage_kv": 20.0},
        at_target={"geom": at_target, "description": "ST Viver 220 kV", "voltage_kv": 220.0},
        corridor_buffer_m=5.0,
        drove_bands_gdf=drove_bands_gdf,
        state_layers_gdf=state_layers_gdf,
        gva_layers_gdf=gva_layers_gdf,
        roads_gdf=roads_gdf,
    )

    assert mt_opt is not None
    assert mt_opt.option_id == "MT_DISTRIBUTION"
    assert mt_opt.line_length_m == pytest.approx(600.0, abs=0.5)
    assert mt_opt.exceeds_phase1_2km_buffer is False
    assert mt_opt.corridor_area_m2 > 6000.0
    assert mt_opt.crosses_canada_de_benabal_band is True
    assert mt_opt.crosses_rn2000 is True
    assert mt_opt.crosses_forest_ivm_or_mfe is True
    assert any("Carretera de la Estación" in item for item in mt_opt.crossed_phase1_layers)
    assert "Vial (track)" in mt_opt.crossed_phase1_layers
    assert all("nan" not in item.lower() for item in mt_opt.crossed_phase1_layers)
    assert len(mt_opt.required_crossing_permits) >= 4

    assert at_opt is not None
    assert at_opt.option_id == "AT_SUBSTATION"
    assert at_opt.line_length_m == pytest.approx(3500.0, abs=0.5)
    assert at_opt.exceeds_phase1_2km_buffer is True
    assert any("2.000 m" in p or "2000 m" in p or "2 km" in p for p in at_opt.required_crossing_permits)

    assert str(corr_gdf.crs).upper() == "EPSG:25830"
    assert set(corr_gdf["feature_role"]) == {"LINE", "CORRIDOR_BUFFER"}
    assert len(corr_gdf) == 4  # 2 opciones x (LINE + CORRIDOR_BUFFER)

    # Escenario limpio sin afecciones dentro de <= 2.000 m (solo SNU-C NONE)
    mt_clean, at_clean, _ = evaluate_evacuation_corridors_25830(
        parcel_geom_25830=parcel_geom,
        mt_target={"geom": LineString([(698300, 4424200), (698300, 4424300)]), "description": "MT limpia", "voltage_kv": 20.0},
        at_target=None,
        corridor_buffer_m=5.0,
        drove_bands_gdf=gpd.GeoDataFrame(geometry=[], crs="EPSG:25830"),
        state_layers_gdf=gpd.GeoDataFrame(geometry=[], crs="EPSG:25830"),
        gva_layers_gdf=gva_layers_gdf.iloc[[1]].copy(),  # Solo gva_plan_clasificacion NONE
        roads_gdf=gpd.GeoDataFrame(geometry=[], crs="EPSG:25830"),
    )
    assert mt_clean is not None
    assert at_clean is None
    assert mt_clean.exceeds_phase1_2km_buffer is False
    assert mt_clean.crossed_phase1_layers == []
    assert mt_clean.crosses_canada_de_benabal_band is False
    assert mt_clean.crosses_rn2000 is False
    assert mt_clean.crosses_forest_ivm_or_mfe is False
    assert mt_clean.required_crossing_permits == []


# ---------------------------------------------------------------------------
# 6. Integración real sobre parcela 12114A002001050000QP (Torás)
# ---------------------------------------------------------------------------


@pytest.mark.rf("RF-023")
def test_run_grid_and_evacuation_real_parcel_integration() -> None:
    """Ejecuta y valida el inventario real OSM (15 km) + GVA 2601_Fotovoltaicas (20 km) y evacuación."""
    result = run_grid_and_evacuation_analysis(REPO_ROOT, force_refresh=False)
    assert isinstance(result, GridAndEvacuationResult)
    assert result.crs == "EPSG:25830"
    assert result.osm_search_radius_m == pytest.approx(15000.0)
    assert result.gva_search_radius_m == pytest.approx(20000.0)

    # Zero-Hallucination: sin archivo oficial local en capacity/
    cap_dir = REPO_ROOT / "data" / "raw" / "phase2" / "capacity"
    has_real_cap_file = cap_dir.is_dir() and any(
        p.is_file() and not p.name.startswith(".") for p in cap_dir.iterdir()
    )
    if not has_real_cap_file:
        assert result.capacity_status == GridCapacityStatus.CONSULTA_PORTAL_REQUERIDA
        assert result.available_capacity_mw is None

    # Artefactos brutos con SHA-256 en data/raw/phase2/osm y data/raw/phase2/gva_fv
    assert (REPO_ROOT / "data" / "raw" / "phase2" / "gva_fv" / "wfs_2601_capabilities.xml").is_file()
    assert len(result.raw_artifacts) >= 2
    assert all(len(a.sha256) == 64 for a in result.raw_artifacts)
    assert any(a.raw_file_path.startswith("data/raw/phase2/osm/") for a in result.raw_artifacts)
    assert any(a.raw_file_path.startswith("data/raw/phase2/gva_fv/") for a in result.raw_artifacts)

    # JSON procesado
    json_path = REPO_ROOT / "data" / "processed" / "phase2_grid_evacuation.json"
    assert json_path.is_file()
    reloaded = GridAndEvacuationResult.model_validate_json(json_path.read_text(encoding="utf-8"))
    assert reloaded == result

    # Los 3 GeoJSON en EPSG:25830 y sus columnas requeridas
    grid_gdf = gpd.read_file(REPO_ROOT / result.grid_infra_geojson_path)
    assert str(grid_gdf.crs).upper() == "EPSG:25830"
    for col in ("osm_id", "asset_category", "power_tag", "name", "voltage_kv", "distance_m", "geometry"):
        assert col in grid_gdf.columns or grid_gdf.empty

    gva_gdf = gpd.read_file(REPO_ROOT / result.gva_fv_geojson_path)
    assert str(gva_gdf.crs).upper() == "EPSG:25830"
    for col in ("layer_name", "stage", "asset_category", "feature_name", "power_mw", "voltage_kv", "distance_m", "geometry"):
        assert col in gva_gdf.columns or gva_gdf.empty

    corr_gdf = gpd.read_file(REPO_ROOT / result.evacuation_corridor_geojson_path)
    assert str(corr_gdf.crs).upper() == "EPSG:25830"
    for col in ("option_id", "feature_role", "target_description", "length_m", "corridor_area_m2", "crossed_layers", "geometry"):
        assert col in corr_gdf.columns or corr_gdf.empty

    # Coherencia de conteos y distancias
    if not grid_gdf.empty:
        assert (grid_gdf["distance_m"] <= 15000.0 + 1e-6).all()
        assert result.osm_substations_count + result.osm_at_lines_count + result.osm_mt_lines_cables_count == len(grid_gdf)
    if not gva_gdf.empty:
        assert (gva_gdf["distance_m"] <= 20000.0 + 1e-6).all()
        assert sum(result.gva_fv_counts_by_stage.values()) == len(gva_gdf)
