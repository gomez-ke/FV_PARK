"""Tests TDD (unitarios deterministas e integración no destructiva) para T2.2: Retranqueos B1/B2 en EPSG:25830 (RF-020)."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Dict

import geopandas as gpd
import pytest
import yaml
from shapely.geometry import LineString, Polygon, box

from fv_dani.engineering.setbacks import (
    NET_ENVELOPE_COLUMNS,
    SETBACKS_COLUMNS,
    compute_net_envelopes_25830,
    extract_cadastral_building_area_m2,
    run_setbacks_analysis,
)
from fv_dani.schemas import GateVerdict, SetbacksAnalysisResult


REPO_ROOT = Path(__file__).resolve().parents[1]


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _make_rect_parcel_gdf(
    xmin: float = 698000.0,
    ymin: float = 4424200.0,
    width_m: float = 100.0,
    height_m: float = 60.0,
    crs: str = "EPSG:25830",
) -> gpd.GeoDataFrame:
    geom = box(xmin, ymin, xmin + width_m, ymin + height_m)
    return gpd.GeoDataFrame(
        [{"cadastral_reference_20": "12114A002001050000QP", "geometry": geom}],
        geometry="geometry",
        crs=crs,
    )


# ---------------------------------------------------------------------------
# 1. Tests unitarios deterministas (100 % offline / sintéticos)
# ---------------------------------------------------------------------------


@pytest.mark.rf("RF-020")
def test_compute_net_envelopes_synthetic_setbacks_090xx_and_mfe_balance() -> None:
    """Valida retranqueos B1/B2, detección de vial 090xx, MFE y balance exacto sin doble conteo."""
    x0, y0 = 698000.0, 4424200.0
    parcel_gdf = _make_rect_parcel_gdf(x0, y0, 100.0, 60.0)  # 6.000,00 m²

    # Vecinos: 1 colindante agrario normal al Norte (solo retranqueo lindero 5 m),
    # 1 vial catastral 09019 colindante al Sur (retranqueo viario 10 m) y 1 vial 09004 lejano (80 m).
    neighbors_gdf = gpd.GeoDataFrame(
        [
            {
                "cadastral_reference_14": "12114A00200104",
                "label": "00104",
                "geometry": box(x0, y0 + 60.0, x0 + 100.0, y0 + 90.0),
            },
            {
                "cadastral_reference_14": "12114A00209019",
                "label": "09019",
                "geometry": box(x0, y0 - 8.0, x0 + 100.0, y0),
            },
            {
                "cadastral_reference_14": "12140A03209004",
                "label": "09004",
                "geometry": box(x0, y0 - 100.0, x0 + 100.0, y0 - 80.0),
            },
        ],
        geometry="geometry",
        crs="EPSG:25830",
    )

    # Eje de carretera OSM dentro del vial Sur (a 2 m del linde Sur) y otro camino lejano
    roads_gdf = gpd.GeoDataFrame(
        [
            {
                "osm_id": "1429555721",
                "road_type": "tertiary",
                "road_name": "Carretera de la Estación",
                "geometry": LineString([(x0 - 10.0, y0 - 2.0), (x0 + 110.0, y0 - 2.0)]),
            },
            {
                "osm_id": "9999999",
                "road_type": "track",
                "road_name": "Camino lejano",
                "geometry": LineString([(x0 - 10.0, y0 - 60.0), (x0 + 110.0, y0 - 60.0)]),
            },
        ],
        geometry="geometry",
        crs="EPSG:25830",
    )

    # Manchas forestales MFE25 y MFE50 parcialmente solapadas en la franja Norte [y0+45, y0+60]
    mfe25_gdf = gpd.GeoDataFrame(
        [{"layer_key": "mfe25_uso", "geometry": box(x0, y0 + 45.0, x0 + 100.0, y0 + 60.0)}],
        geometry="geometry",
        crs="EPSG:25830",
    )
    mfe50_gdf = gpd.GeoDataFrame(
        [{"layer_key": "gva_forestal_mfe50_41", "geometry": box(x0, y0 + 45.0, x0 + 50.0, y0 + 60.0)}],
        geometry="geometry",
        crs="EPSG:25830",
    )

    result = compute_net_envelopes_25830(
        parcel_gdf,
        neighbors_gdf=neighbors_gdf,
        roads_gdf=roads_gdf,
        mfe25_gdf=mfe25_gdf,
        mfe50_gdf=mfe50_gdf,
        setback_boundaries_m=5.0,
        setback_roads_m=10.0,
    )

    assert "12114A00209019" in result.detected_vial_neighbor_refs
    assert "12114A00200104" not in result.detected_vial_neighbor_refs
    assert "12140A03209004" not in result.detected_vial_neighbor_refs
    assert "Carretera de la Estación" in result.detected_road_names

    b1 = result.scenario_b1
    b2 = result.scenario_b2

    # Geometría esperada B1: [x0+5, x0+95] x [y0+10, y0+55] = 90 * 45 = 4.050 m²
    assert b1.crs == "EPSG:25830"
    assert b1.parcel_gross_area_m2 == pytest.approx(6000.0, abs=1e-6)
    assert b1.boundary_excluded_area_m2 == pytest.approx(1500.0, abs=1e-6)  # 6000 - (90 * 50)
    assert b1.road_excluded_area_m2 == pytest.approx(450.0, abs=1e-6)       # 4500 - 4050 (sin doble conteo)
    assert b1.mfe_forest_excluded_area_m2 == 0.0
    assert b1.net_area_m2 == pytest.approx(4050.0, abs=1e-6)
    assert b1.net_area_ha == pytest.approx(0.405, abs=1e-6)
    assert b1.polygon_count == 1
    assert b1.is_empty is False
    assert b1.parcel_gross_area_m2 - b1.boundary_excluded_area_m2 - b1.road_excluded_area_m2 == pytest.approx(
        b1.net_area_m2, abs=1e-9
    )

    # Geometría esperada B2: [x0+5, x0+95] x [y0+10, y0+45] = 90 * 35 = 3.150 m²
    assert result.mfe25_overlap_area_m2 == pytest.approx(1500.0, abs=1e-6)
    assert result.mfe50_overlap_area_m2 == pytest.approx(750.0, abs=1e-6)
    assert result.mfe_union_area_m2 == pytest.approx(1500.0, abs=1e-6)  # Unión sin doble conteo
    assert b2.mfe_forest_excluded_area_m2 == pytest.approx(900.0, abs=1e-6)
    assert b2.net_area_m2 == pytest.approx(3150.0, abs=1e-6)
    assert b2.mfe_forest_excluded_area_m2 == pytest.approx(b1.net_area_m2 - b2.net_area_m2, abs=1e-9)
    assert b2.polygon_count == 1
    assert b2.is_empty is False

    # Columnas y CRS de GeoDataFrames generados
    assert str(result.setbacks_gdf.crs) == "EPSG:25830"
    assert set(SETBACKS_COLUMNS).issubset(set(result.setbacks_gdf.columns))
    assert str(result.net_b1_gdf.crs) == "EPSG:25830"
    assert set(NET_ENVELOPE_COLUMNS).issubset(set(result.net_b1_gdf.columns))
    assert str(result.net_b2_gdf.crs) == "EPSG:25830"
    assert set(NET_ENVELOPE_COLUMNS).issubset(set(result.net_b2_gdf.columns))


@pytest.mark.rf("RF-020")
def test_compute_net_envelopes_multipolygon_fragmentation_by_mfe() -> None:
    """Si la mancha MFE divide B1 en varios polígonos, B2 conserva todas las partes sin doble conteo."""
    x0, y0 = 698000.0, 4424200.0
    parcel_gdf = _make_rect_parcel_gdf(x0, y0, 100.0, 60.0)
    mfe25_gdf = gpd.GeoDataFrame(
        [{"geometry": box(x0 + 45.0, y0, x0 + 55.0, y0 + 60.0)}],  # Banda central 10 m
        geometry="geometry",
        crs="EPSG:25830",
    )

    result = compute_net_envelopes_25830(
        parcel_gdf,
        mfe25_gdf=mfe25_gdf,
        setback_boundaries_m=5.0,
        setback_roads_m=10.0,
    )

    b1 = result.scenario_b1
    b2 = result.scenario_b2
    assert b1.net_area_m2 == pytest.approx(4500.0, abs=1e-6)
    # Quedan dos bloques de [40 m x 50 m] = 2000 m² cada uno -> 4000 m²
    assert b2.polygon_count == 2
    assert len(result.net_b2_gdf) == 2
    assert b2.is_empty is False
    assert b2.net_area_m2 == pytest.approx(4000.0, abs=1e-6)
    assert float(result.net_b2_gdf["area_m2"].sum()) == pytest.approx(b2.net_area_m2, abs=1e-6)
    assert b2.mfe_forest_excluded_area_m2 == pytest.approx(b1.net_area_m2 - b2.net_area_m2, abs=1e-9)


@pytest.mark.rf("RF-020")
def test_empty_net_envelope_edge_case_and_valid_empty_geojson(tmp_path: Path) -> None:
    """Retranqueos superiores al ancho de la parcela producen is_empty=True, 0.0 m² y GeoJSON válido con 0 entidades."""
    x0, y0 = 698000.0, 4424200.0
    narrow_parcel_gdf = _make_rect_parcel_gdf(x0, y0, 100.0, 8.0)  # 8 m ancho < 2 * 5 m retranqueo

    result = compute_net_envelopes_25830(
        narrow_parcel_gdf,
        setback_boundaries_m=5.0,
        setback_roads_m=10.0,
    )

    for scenario in (result.scenario_b1, result.scenario_b2):
        assert scenario.is_empty is True
        assert scenario.net_area_m2 == 0.0
        assert scenario.net_area_ha == 0.0
        assert scenario.net_area_pct_of_parcel == 0.0
        assert scenario.polygon_count == 0

    assert result.scenario_b1.boundary_excluded_area_m2 == pytest.approx(800.0, abs=1e-6)
    assert result.scenario_b1.road_excluded_area_m2 == 0.0
    assert result.scenario_b2.mfe_forest_excluded_area_m2 == 0.0
    assert len(result.net_b1_gdf) == 0
    assert len(result.net_b2_gdf) == 0

    # Validar flujo completo run_setbacks_analysis sobre tmp_path con envolvente vacía
    rc20 = "12114A002001050000QP"
    rc14 = "12114A00200105"
    (tmp_path / "config").mkdir(parents=True)
    (tmp_path / "data" / "processed").mkdir(parents=True)
    (tmp_path / "data" / "raw" / "catastro").mkdir(parents=True)

    (tmp_path / "config" / "project_params.yaml").write_text(
        yaml.safe_dump(
            {
                "project": {"cadastral_reference": rc20, "crs_metric": "EPSG:25830", "crs_web": "EPSG:4326"},
                "technical_thresholds": {"default_setback_boundaries_m": 5.0, "default_setback_roads_m": 10.0},
            }
        ),
        encoding="utf-8",
    )
    narrow_parcel_gdf.to_file(tmp_path / f"data/processed/parcel_{rc20}_epsg25830.geojson", driver="GeoJSON")
    gpd.GeoDataFrame(
        columns=["cadastral_reference_14", "geometry"], geometry="geometry", crs="EPSG:25830"
    ).to_file(tmp_path / f"data/processed/neighbors_{rc14}_epsg25830.geojson", driver="GeoJSON")
    gpd.GeoDataFrame(
        columns=["osm_id", "road_name", "geometry"], geometry="geometry", crs="EPSG:25830"
    ).to_file(tmp_path / f"data/processed/roads_{rc14}_epsg25830.geojson", driver="GeoJSON")
    gpd.GeoDataFrame(
        columns=["layer_key", "geometry"], geometry="geometry", crs="EPSG:25830"
    ).to_file(tmp_path / "data/processed/phase1_state_layers_epsg25830.geojson", driver="GeoJSON")
    gpd.GeoDataFrame(
        columns=["layer_key", "geometry"], geometry="geometry", crs="EPSG:25830"
    ).to_file(tmp_path / "data/processed/phase1_gva_layers_epsg25830.geojson", driver="GeoJSON")
    (tmp_path / f"data/raw/catastro/ovc_dnprc_{rc20}.json").write_text(
        json.dumps({"consulta_dnprcResult": {"bico": {"lcons": []}}}), encoding="utf-8"
    )
    (tmp_path / "data/processed/phase1_summary.json").write_text(
        json.dumps(
            {
                "parcel_geojson_path": f"data/processed/parcel_{rc20}_epsg25830.geojson",
                "state_screening": {"state_layers_geojson_path": "data/processed/phase1_state_layers_epsg25830.geojson"},
                "gva_screening": {"gva_layers_geojson_path": "data/processed/phase1_gva_layers_epsg25830.geojson"},
                "gate1": {"overall_verdict": "NO_GO", "net_free_area_after_phase1_m2": 0.0},
            }
        ),
        encoding="utf-8",
    )

    summary = run_setbacks_analysis(tmp_path)
    assert summary.scenario_b1.is_empty is True
    assert summary.scenario_b1.net_area_m2 == 0.0
    assert summary.scenario_b2.is_empty is True
    assert summary.scenario_b2.net_area_m2 == 0.0

    for rel_path in (summary.scenario_b1.geojson_path, summary.scenario_b2.geojson_path):
        raw_geojson = json.loads((tmp_path / rel_path).read_text(encoding="utf-8"))
        assert raw_geojson["type"] == "FeatureCollection"
        assert raw_geojson["features"] == []
        assert "25830" in raw_geojson["crs"]["properties"]["name"]
        loaded_gdf = gpd.read_file(tmp_path / rel_path)
        assert len(loaded_gdf) == 0
        assert str(loaded_gdf.crs) == "EPSG:25830"


@pytest.mark.rf("RF-020")
def test_crs_guard_reprojects_4326_to_25830_and_rejects_missing_or_strict_crs() -> None:
    """Prohíbe cálculo métrico en EPSG:4326: reproyecta explícitamente o rechaza si falta CRS."""
    parcel_25830 = _make_rect_parcel_gdf(698000.0, 4424200.0, 100.0, 60.0, crs="EPSG:25830")
    parcel_4326 = parcel_25830.to_crs("EPSG:4326")

    # 1. Con allow_reproject=True (por defecto), reproyecta explícitamente a EPSG:25830 antes de operar
    res_from_4326 = compute_net_envelopes_25830(parcel_4326, setback_boundaries_m=5.0, setback_roads_m=10.0)
    assert res_from_4326.scenario_b1.crs == "EPSG:25830"
    assert res_from_4326.scenario_b1.parcel_gross_area_m2 == pytest.approx(6000.0, abs=0.5)
    assert res_from_4326.scenario_b1.net_area_m2 == pytest.approx(4500.0, abs=0.5)

    # 2. Con allow_reproject=False, rechaza geometrías en EPSG:4326
    with pytest.raises(ValueError, match="EPSG:25830"):
        compute_net_envelopes_25830(parcel_4326, allow_reproject=False)

    # 3. Sin CRS declarado, rechaza siempre
    parcel_no_crs = gpd.GeoDataFrame([{"geometry": Polygon([(0, 0), (10, 0), (10, 10), (0, 10)])}])
    with pytest.raises(ValueError, match="CRS"):
        compute_net_envelopes_25830(parcel_no_crs)

    # 4. Capa auxiliar en EPSG:4326 con allow_reproject=False también se rechaza
    roads_4326 = gpd.GeoDataFrame(
        [{"road_name": "Test", "geometry": LineString([(697990.0, 4424198.0), (698110.0, 4424198.0)])}],
        crs="EPSG:25830",
    ).to_crs("EPSG:4326")
    with pytest.raises(ValueError, match="EPSG:25830"):
        compute_net_envelopes_25830(parcel_25830, roads_gdf=roads_4326, allow_reproject=False)


@pytest.mark.rf("RF-020")
def test_extract_cadastral_building_area_and_explicit_vial_attribute() -> None:
    """Verifica extracción de edificación catastral en OVC y detección por atributo explícito de vial."""
    ovc_real = json.loads(
        (REPO_ROOT / "data/raw/catastro/ovc_dnprc_12114A002001050000QP.json").read_text(encoding="utf-8")
    )
    assert extract_cadastral_building_area_m2(ovc_real) == 20.0
    assert extract_cadastral_building_area_m2({"consulta_dnprcResult": {"bico": {"lcons": {"dfcons": {"stl": "35"}}}}}) == 35.0
    assert extract_cadastral_building_area_m2({"consulta_dnprcResult": {"bico": {}}}) == 0.0

    # Atributo explícito de vial en vecinos sin código 090xx
    x0, y0 = 698000.0, 4424200.0
    parcel_gdf = _make_rect_parcel_gdf(x0, y0, 100.0, 60.0)
    neighbors_attr = gpd.GeoDataFrame(
        [
            {
                "cadastral_reference_14": "CUSTOMVIAL001",
                "is_vial": True,
                "geometry": box(x0, y0 - 5.0, x0 + 100.0, y0),
            }
        ],
        geometry="geometry",
        crs="EPSG:25830",
    )
    res = compute_net_envelopes_25830(parcel_gdf, neighbors_gdf=neighbors_attr, setback_boundaries_m=5.0, setback_roads_m=10.0)
    assert "CUSTOMVIAL001" in res.detected_vial_neighbor_refs
    assert res.scenario_b1.net_area_m2 == pytest.approx(4050.0, abs=1e-6)


# ---------------------------------------------------------------------------
# 2. Test de integración real no destructivo sobre 12114A002001050000QP
# ---------------------------------------------------------------------------


@pytest.mark.rf("RF-020")
def test_run_setbacks_analysis_real_parcel_integration() -> None:
    """Ejecuta T2.2 sobre 12114A002001050000QP preservando Fase 0/1 y validando los 3 GeoJSON + JSON."""
    upstream_files = [
        REPO_ROOT / "data/processed/phase0_summary.json",
        REPO_ROOT / "data/processed/phase1_summary.json",
        REPO_ROOT / "data/processed/parcel_12114A002001050000QP_epsg25830.geojson",
        REPO_ROOT / "data/processed/neighbors_12114A00200105_epsg25830.geojson",
        REPO_ROOT / "data/processed/roads_12114A00200105_epsg25830.geojson",
        REPO_ROOT / "data/processed/phase1_state_layers_epsg25830.geojson",
        REPO_ROOT / "data/processed/phase1_gva_layers_epsg25830.geojson",
        REPO_ROOT / "data/raw/catastro/ovc_dnprc_12114A002001050000QP.json",
    ]
    hashes_before = {p: _sha256(p) for p in upstream_files}

    result = run_setbacks_analysis(REPO_ROOT)

    # Lectura estrictamente no destructiva
    for path, digest in hashes_before.items():
        assert _sha256(path) == digest, f"Archivo previo modificado indebidamente: {path}"

    summary_path = REPO_ROOT / "data/processed/phase2_setbacks_summary.json"
    assert summary_path.is_file()
    loaded = SetbacksAnalysisResult.model_validate_json(summary_path.read_text(encoding="utf-8"))
    assert loaded == result

    # Preservación del dictamen Gate 1 + referencia edificación catastral 20 m²
    assert loaded.crs == "EPSG:25830"
    assert loaded.phase1_gate1_verdict == GateVerdict.NO_GO
    assert loaded.phase1_net_free_area_m2 == 0.0
    assert loaded.cadastral_building_area_m2 == 20.0
    assert "WFS INSPIRE" in loaded.cadastral_building_note
    assert "cp:CadastralParcel" in loaded.cadastral_building_note

    # Métricas MFE y balance superficial B1 / B2 en EPSG:25830
    assert loaded.mfe25_overlap_area_m2 == pytest.approx(1391.79, abs=0.5)
    assert loaded.mfe50_overlap_area_m2 == pytest.approx(1394.32, abs=0.5)
    assert loaded.mfe_union_area_m2 >= max(loaded.mfe25_overlap_area_m2, loaded.mfe50_overlap_area_m2)

    b1 = loaded.scenario_b1
    b2 = loaded.scenario_b2
    assert b1.parcel_gross_area_m2 == pytest.approx(6854.64, abs=0.05)
    assert b1.boundary_setback_m == 5.0
    assert b1.road_setback_m == 10.0
    assert 0.0 < b2.net_area_m2 <= b1.net_area_m2 <= b1.parcel_gross_area_m2
    assert b1.road_excluded_area_m2 > 0.0
    assert b2.mfe_forest_excluded_area_m2 > 0.0

    assert b1.parcel_gross_area_m2 - b1.boundary_excluded_area_m2 - b1.road_excluded_area_m2 == pytest.approx(
        b1.net_area_m2, abs=1e-6
    )
    assert b2.mfe_forest_excluded_area_m2 == pytest.approx(b1.net_area_m2 - b2.net_area_m2, abs=1e-6)

    # Validación de los 3 GeoJSON de salida en EPSG:25830
    setbacks_path = REPO_ROOT / loaded.setbacks_geojson_path
    b1_path = REPO_ROOT / b1.geojson_path
    b2_path = REPO_ROOT / b2.geojson_path
    for p in (setbacks_path, b1_path, b2_path):
        assert p.is_file(), f"Falta GeoJSON de salida: {p}"

    setbacks_gdf = gpd.read_file(setbacks_path)
    assert str(setbacks_gdf.crs) == "EPSG:25830"
    assert set(SETBACKS_COLUMNS).issubset(set(setbacks_gdf.columns))
    assert len(setbacks_gdf) >= 2
    assert {"BOUNDARY_SETBACK", "ROAD_SETBACK", "MFE_FOREST_EXCLUSION"}.issubset(set(setbacks_gdf["zone_type"]))

    b1_gdf = gpd.read_file(b1_path)
    assert str(b1_gdf.crs) == "EPSG:25830"
    assert set(NET_ENVELOPE_COLUMNS).issubset(set(b1_gdf.columns))
    assert len(b1_gdf) == b1.polygon_count >= 1
    assert float(b1_gdf["area_m2"].sum()) == pytest.approx(b1.net_area_m2, abs=0.1)

    b2_gdf = gpd.read_file(b2_path)
    assert str(b2_gdf.crs) == "EPSG:25830"
    assert set(NET_ENVELOPE_COLUMNS).issubset(set(b2_gdf.columns))
    assert len(b2_gdf) == b2.polygon_count >= 1
    assert float(b2_gdf["area_m2"].sum()) == pytest.approx(b2.net_area_m2, abs=0.1)
