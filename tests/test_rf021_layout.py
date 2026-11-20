"""Tests TDD (unitarios deterministas e integración no destructiva) para T2.3: Layout Fija vs. Seguidor 1 Eje (RF-021)."""

from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
from typing import Any

import geopandas as gpd
import pytest
import yaml
from shapely.geometry import Point, Polygon, box

from fv_dani.engineering.layout import (
    LAYOUT_COLUMNS,
    compute_backtracking_critical_angle_deg,
    compute_min_no_shading_pitch_m,
    place_tables_in_envelope_25830,
    run_layout_sizing,
    select_recommended_layout,
)
from fv_dani.schemas import (
    LayoutComparisonResult,
    LayoutScenarioResult,
    SolsticeShadingAnalysis,
)


REPO_ROOT = Path(__file__).resolve().parents[1]


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _make_envelope_gdf(geom: Any, crs: str = "EPSG:25830") -> gpd.GeoDataFrame:
    if geom is None:
        return gpd.GeoDataFrame(columns=["scenario_id", "geometry"], geometry="geometry", crs=crs)
    return gpd.GeoDataFrame(
        [{"scenario_id": "SYNTH", "geometry": geom}],
        geometry="geometry",
        crs=crs,
    )


def _make_dummy_scenario(
    layout_id: str,
    *,
    n_tables: int,
    power_kwp: float,
    tracker: bool = False,
) -> LayoutScenarioResult:
    envelope = "B1" if layout_id.startswith("B1") else "B2"
    modules_per_table = 14
    modules_per_string = 14
    n_modules = n_tables * modules_per_table
    n_strings = n_tables
    if n_tables > 0:
        # Asegura coherencia exacta con power_kwp proporcionado vía module_power_wp ajustado o estándar
        module_power_wp = (power_kwp * 1000.0) / n_modules
        power_kwac = round(power_kwp / 1.20, 4)
        dc_ac_ratio = round(power_kwp / power_kwac, 4)
    else:
        module_power_wp = 580.0
        power_kwp = 0.0
        power_kwac = 0.0
        dc_ac_ratio = 0.0
    power_mwp = round(power_kwp / 1000.0, 6)
    power_mwac = round(power_kwac / 1000.0, 6)
    return LayoutScenarioResult(
        layout_id=layout_id,
        envelope_scenario=envelope,
        structure_type="TRACKER_1AX_NS_1V" if tracker else "FIXED_SOUTH_2V",
        crs="EPSG:25830",
        module_model_reference="Utility 580 Wp",
        module_power_wp=module_power_wp,
        modules_per_table=modules_per_table,
        modules_per_string=modules_per_string,
        tilt_deg=0.0 if tracker else 28.0,
        azimuth_deg=180.0,
        tracker_max_tilt_deg=55.0 if tracker else None,
        pitch_m=5.9947 if tracker else 10.45,
        gcr=0.38 if tracker else 4.576 / 10.45,
        backtracking_critical_angle_deg=math.degrees(math.acos(0.38)) if tracker else None,
        ct_pad_placed=True,
        ct_pad_area_m2=24.0,
        n_tables=n_tables,
        n_strings=n_strings,
        n_modules=n_modules,
        power_kwp=power_kwp,
        power_mwp=power_mwp,
        power_kwac=power_kwac,
        power_mwac=power_mwac,
        dc_ac_ratio=dc_ac_ratio,
        table_footprint_area_m2=float(n_tables * 32.0),
        usable_envelope_area_m2=3000.0,
        usable_envelope_area_ha=0.3,
        power_density_mwp_per_ha=round(power_mwp / 0.3, 4) if power_mwp > 0 else 0.0,
        all_tables_within_envelope=True,
        geojson_path=f"data/processed/phase2_layout_{layout_id.lower()}_epsg25830.geojson",
    )


# ---------------------------------------------------------------------------
# 1. Tests unitarios deterministas (100 % sin red ni artefactos externos)
# ---------------------------------------------------------------------------


@pytest.mark.rf("RF-021")
def test_compute_min_no_shading_pitch_solstice_toras() -> None:
    """Valida cálculo analítico del pitch mínimo el 21 de diciembre (09:00-15:00 hora solar) en Torás."""
    res = compute_min_no_shading_pitch_m(
        latitude_deg=39.945692,
        table_chord_m=4.576,
        tilt_deg=28.0,
        azimuth_deg=180.0,
        start_hour=9.0,
        end_hour=15.0,
        step_hours=0.25,
    )
    assert isinstance(res, SolsticeShadingAnalysis)
    assert res.latitude_deg == pytest.approx(39.945692)
    assert res.noon_solar_altitude_deg == pytest.approx(90.0 - 39.945692 - 23.44, abs=1e-4)
    assert 0.0 < res.min_solar_altitude_deg < res.noon_solar_altitude_deg
    assert res.min_pitch_m > res.table_chord_m
    assert 0.0 < res.max_gcr_no_shading <= 1.0
    assert res.max_gcr_no_shading == pytest.approx(res.table_chord_m / res.min_pitch_m, rel=1e-6)

    # Comprobación contra cálculo trigonométrico directo a las 09:00 hora solar
    lat_r = math.radians(39.945692)
    dec_r = math.radians(-23.44)
    omega_r = math.radians(15.0 * (9.0 - 12.0))
    alt_9h = math.asin(math.sin(lat_r) * math.sin(dec_r) + math.cos(lat_r) * math.cos(dec_r) * math.cos(omega_r))
    s_east = -math.cos(dec_r) * math.sin(omega_r)
    s_north = math.cos(lat_r) * math.sin(dec_r) - math.sin(lat_r) * math.cos(dec_r) * math.cos(omega_r)
    az_9h = math.atan2(s_east, s_north) % (2.0 * math.pi)
    expected_pitch_9h = 4.576 * (
        math.cos(math.radians(28.0))
        + (math.sin(math.radians(28.0)) / math.tan(alt_9h)) * max(0.0, math.cos(az_9h - math.pi))
    )
    assert res.min_pitch_m == pytest.approx(expected_pitch_9h, rel=1e-5)

    # Mayor inclinación requiere mayor pitch mínimo
    steeper = compute_min_no_shading_pitch_m(latitude_deg=39.945692, table_chord_m=4.576, tilt_deg=35.0)
    assert steeper.min_pitch_m > res.min_pitch_m


@pytest.mark.rf("RF-021")
def test_compute_min_no_shading_pitch_rejects_nonpositive_altitude_and_invalid_inputs() -> None:
    """Rechaza con ValueError explícito elevación solar <= 0° (latitud polar 70°) y tilt fuera de (0°, 90°)."""
    # Latitud polar norte el 21 de diciembre (noche polar: elevación < 0°)
    with pytest.raises(ValueError, match=r"(?i)altitud|elevaci[oó]n|<= 0|polar"):
        compute_min_no_shading_pitch_m(latitude_deg=70.0, table_chord_m=4.576, tilt_deg=28.0)

    # Ventana nocturna en latitud media (05:00 antes del amanecer)
    with pytest.raises(ValueError):
        compute_min_no_shading_pitch_m(
            latitude_deg=39.945692, table_chord_m=4.576, tilt_deg=28.0, start_hour=5.0, end_hour=15.0
        )

    # Inclinación fuera de (0°, 90°)
    for bad_tilt in (0.0, -10.0, 90.0, 95.0):
        with pytest.raises(ValueError):
            compute_min_no_shading_pitch_m(latitude_deg=39.945692, table_chord_m=4.576, tilt_deg=bad_tilt)

    # Cuerda o ventana inválida
    with pytest.raises(ValueError):
        compute_min_no_shading_pitch_m(latitude_deg=39.945692, table_chord_m=0.0, tilt_deg=28.0)
    with pytest.raises(ValueError):
        compute_min_no_shading_pitch_m(
            latitude_deg=39.945692, table_chord_m=4.576, tilt_deg=28.0, start_hour=15.0, end_hour=9.0
        )


@pytest.mark.rf("RF-021")
def test_compute_backtracking_critical_angle_deg_and_validation() -> None:
    """Valida ángulo crítico de backtracking arccos(GCR) y rechazo fuera de (0, 1]."""
    assert compute_backtracking_critical_angle_deg(0.38) == pytest.approx(math.degrees(math.acos(0.38)), rel=1e-6)
    assert compute_backtracking_critical_angle_deg(0.5) == pytest.approx(60.0, rel=1e-6)
    assert compute_backtracking_critical_angle_deg(1.0) == pytest.approx(0.0, abs=1e-9)

    for bad_gcr in (0.0, -0.1, 1.01, float("nan")):
        with pytest.raises(ValueError):
            compute_backtracking_critical_angle_deg(bad_gcr)


@pytest.mark.rf("RF-021")
def test_place_tables_horizontal_projection_ct_pad_and_electrical_consistency() -> None:
    """Valida colocación CT cerca de acceso, proyección horizontal en planta, contención y coherencia eléctrica."""
    x0, y0 = 698000.0, 4424200.0
    env_geom = box(x0, y0, x0 + 80.0, y0 + 50.0)  # 4.000 m²
    env_gdf = _make_envelope_gdf(env_geom)
    access_pt = (x0, y0)

    # 1. Estructura Fija Sur 2V (28°)
    fixed_chord = 2 * 2.278 + 0.02  # 4.576 m
    fixed_width_ew = 7 * 1.134 + 6 * 0.02  # 8.058 m
    fixed_depth_ns_proj = fixed_chord * math.cos(math.radians(28.0))
    fixed_pitch = 10.45

    res_fixed = place_tables_in_envelope_25830(
        env_gdf,
        layout_id="B1_FIXED",
        envelope_scenario="B1",
        structure_type="FIXED_SOUTH_2V",
        pitch_m=fixed_pitch,
        access_point_epsg25830=access_pt,
        geojson_path="data/processed/phase2_layout_b1_fixed_epsg25830.geojson",
    )

    sf = res_fixed.scenario
    assert sf.crs == "EPSG:25830"
    assert sf.ct_pad_placed is True
    assert sf.ct_pad_area_m2 == pytest.approx(24.0, abs=1e-4)
    assert res_fixed.ct_pad_geom is not None
    assert res_fixed.ct_pad_geom.within(env_geom)
    assert res_fixed.ct_pad_geom.distance(Point(access_pt)) < 2.0
    assert sf.usable_envelope_area_m2 == pytest.approx(env_geom.area - 24.0, abs=0.05)
    assert sf.usable_envelope_area_ha == pytest.approx(sf.usable_envelope_area_m2 / 10000.0, abs=1e-6)
    assert sf.gcr == pytest.approx(fixed_chord / fixed_pitch, rel=1e-6)
    assert sf.n_tables > 0
    assert sf.n_modules == sf.n_strings * sf.modules_per_string
    assert sf.all_tables_within_envelope is True
    assert sf.backtracking_critical_angle_deg is None
    assert sf.tracker_max_tilt_deg is None

    tables_f = res_fixed.layout_gdf[res_fixed.layout_gdf["feature_role"] == "SOLAR_TABLE"]
    ct_f = res_fixed.layout_gdf[res_fixed.layout_gdf["feature_role"] == "CT_INVERTER_PAD"]
    assert list(res_fixed.layout_gdf.columns) == LAYOUT_COLUMNS
    assert len(ct_f) == 1
    assert len(tables_f) == sf.n_tables
    assert res_fixed.usable_geom is not None

    for geom in tables_f.geometry:
        assert geom.within(res_fixed.usable_geom)
        assert not geom.intersects(res_fixed.ct_pad_geom)
        minx, miny, maxx, maxy = geom.bounds
        assert (maxx - minx) == pytest.approx(fixed_width_ew, abs=1e-4)
        assert (maxy - miny) == pytest.approx(fixed_depth_ns_proj, abs=1e-4)

    # Sin solape entre mesas
    table_geoms_f = list(tables_f.geometry)
    for i in range(len(table_geoms_f)):
        for j in range(i + 1, len(table_geoms_f)):
            assert not table_geoms_f[i].intersects(table_geoms_f[j])

    assert sf.table_footprint_area_m2 == pytest.approx(
        sf.n_tables * fixed_width_ew * fixed_depth_ns_proj, abs=0.1
    )

    # 2. Seguidor 1 Eje N-S 1V (0° eje, GCR=0.38)
    trk_chord = 2.278
    trk_len_ns = 14 * 1.134 + 13 * 0.02  # 16.136 m
    trk_pitch = trk_chord / 0.38

    res_trk = place_tables_in_envelope_25830(
        env_gdf,
        layout_id="B1_TRACKER",
        envelope_scenario="B1",
        structure_type="TRACKER_1AX_NS_1V",
        pitch_m=trk_pitch,
        tilt_deg=0.0,
        azimuth_deg=180.0,
        tracker_max_tilt_deg=55.0,
        access_point_epsg25830=access_pt,
        geojson_path="data/processed/phase2_layout_b1_tracker_epsg25830.geojson",
    )

    st = res_trk.scenario
    assert st.tilt_deg == 0.0
    assert st.azimuth_deg == 180.0
    assert st.tracker_max_tilt_deg == 55.0
    assert st.gcr == pytest.approx(0.38, rel=1e-6)
    assert st.backtracking_critical_angle_deg == pytest.approx(math.degrees(math.acos(0.38)), rel=1e-5)
    assert st.n_tables > 0
    assert st.n_modules == st.n_strings * st.modules_per_string
    assert st.all_tables_within_envelope is True

    tables_t = res_trk.layout_gdf[res_trk.layout_gdf["feature_role"] == "SOLAR_TABLE"]
    for geom in tables_t.geometry:
        assert geom.within(res_trk.usable_geom)
        assert not geom.intersects(res_trk.ct_pad_geom)
        minx, miny, maxx, maxy = geom.bounds
        assert (maxx - minx) == pytest.approx(trk_chord, abs=1e-4)
        assert (maxy - miny) == pytest.approx(trk_len_ns, abs=1e-4)

    # 3. Ajuste a strings completos cuando modules_per_table != modules_per_string
    res_half = place_tables_in_envelope_25830(
        env_gdf,
        layout_id="B1_FIXED",
        envelope_scenario="B1",
        structure_type="FIXED_SOUTH_2V",
        pitch_m=fixed_pitch,
        modules_per_table=7,
        rows_per_table=1,
        cols_per_table=7,
        modules_per_string=14,
        access_point_epsg25830=access_pt,
    )
    assert res_half.scenario.n_tables % 2 == 0
    assert res_half.scenario.n_modules == res_half.scenario.n_strings * 14

    # 4. Rechazo de CRS distinto a EPSG:25830 o faltante
    with pytest.raises(ValueError, match="EPSG:25830"):
        place_tables_in_envelope_25830(
            env_gdf.to_crs("EPSG:4326"),
            layout_id="B1_FIXED",
            envelope_scenario="B1",
            structure_type="FIXED_SOUTH_2V",
            pitch_m=fixed_pitch,
            allow_reproject=False,
        )
    no_crs_gdf = gpd.GeoDataFrame([{"geometry": Polygon([(0, 0), (10, 0), (10, 10), (0, 10)])}])
    with pytest.raises(ValueError, match="CRS"):
        place_tables_in_envelope_25830(
            no_crs_gdf,
            layout_id="B1_FIXED",
            envelope_scenario="B1",
            structure_type="FIXED_SOUTH_2V",
            pitch_m=fixed_pitch,
        )


@pytest.mark.rf("RF-021")
def test_empty_and_too_narrow_envelopes_edge_cases(tmp_path: Path) -> None:
    """Envolvente vacía o demasiado estrecha devuelve 0 mesas, métricas 0.0 y GeoJSON válido en EPSG:25830."""
    # Caso A: Envolvente completamente vacía
    empty_gdf = _make_envelope_gdf(None)
    res_empty = place_tables_in_envelope_25830(
        empty_gdf,
        layout_id="B2_FIXED",
        envelope_scenario="B2",
        structure_type="FIXED_SOUTH_2V",
        pitch_m=10.45,
    )
    se = res_empty.scenario
    assert se.ct_pad_placed is False
    assert se.ct_pad_area_m2 == 0.0
    assert se.n_tables == 0
    assert se.n_strings == 0
    assert se.n_modules == 0
    assert se.power_kwp == 0.0
    assert se.power_mwp == 0.0
    assert se.power_kwac == 0.0
    assert se.power_mwac == 0.0
    assert se.dc_ac_ratio == 0.0
    assert se.table_footprint_area_m2 == 0.0
    assert se.power_density_mwp_per_ha == 0.0
    assert se.gcr > 0.0
    assert se.all_tables_within_envelope is True
    assert len(res_empty.layout_gdf) == 0

    # Caso B: Franja demasiado estrecha (60 x 3.5 m: no cabe CT 6x4 ni ninguna mesa)
    narrow_gdf = _make_envelope_gdf(box(698000.0, 4424200.0, 698060.0, 4424203.5))
    res_narrow = place_tables_in_envelope_25830(
        narrow_gdf,
        layout_id="B2_TRACKER",
        envelope_scenario="B2",
        structure_type="TRACKER_1AX_NS_1V",
        pitch_m=2.278 / 0.38,
        tilt_deg=0.0,
    )
    sn = res_narrow.scenario
    assert sn.ct_pad_placed is False
    assert sn.n_tables == 0
    assert sn.power_kwp == 0.0
    assert sn.power_kwac == 0.0
    assert sn.dc_ac_ratio == 0.0
    assert sn.power_density_mwp_per_ha == 0.0
    assert len(res_narrow.layout_gdf) == 0

    # Caso C: Cabe CT (10 x 5 m) pero no cabe seguidor (16.136 m de largo N-S)
    ct_only_gdf = _make_envelope_gdf(box(698000.0, 4424200.0, 698010.0, 4424205.0))
    res_ct_only = place_tables_in_envelope_25830(
        ct_only_gdf,
        layout_id="B2_TRACKER",
        envelope_scenario="B2",
        structure_type="TRACKER_1AX_NS_1V",
        pitch_m=2.278 / 0.38,
        tilt_deg=0.0,
    )
    assert res_ct_only.scenario.ct_pad_placed is True
    assert res_ct_only.scenario.n_tables == 0
    assert res_ct_only.scenario.power_kwp == 0.0
    assert res_ct_only.scenario.dc_ac_ratio == 0.0
    assert len(res_ct_only.layout_gdf) == 1
    assert list(res_ct_only.layout_gdf["feature_role"]) == ["CT_INVERTER_PAD"]

    # Caso D: Flujo completo run_layout_sizing sobre envolventes vacías en tmp_path
    (tmp_path / "config").mkdir(parents=True)
    (tmp_path / "data" / "processed").mkdir(parents=True)
    real_params = yaml.safe_load((REPO_ROOT / "config" / "project_params.yaml").read_text(encoding="utf-8"))
    (tmp_path / "config" / "project_params.yaml").write_text(yaml.safe_dump(real_params), encoding="utf-8")
    (tmp_path / "data" / "processed" / "phase0_summary.json").write_text(
        json.dumps(
            {
                "parcel": {"centroid_epsg4326_lat": 39.945692},
                "access_and_adjacency": {"nearest_point_on_parcel_epsg25830": [698009.953, 4424259.577]},
            }
        ),
        encoding="utf-8",
    )
    empty_b1 = "data/processed/phase2_net_b1_epsg25830.geojson"
    empty_b2 = "data/processed/phase2_net_b2_epsg25830.geojson"
    for rel in (empty_b1, empty_b2):
        (tmp_path / rel).write_text(
            json.dumps(
                {
                    "type": "FeatureCollection",
                    "name": Path(rel).stem,
                    "crs": {"type": "name", "properties": {"name": "urn:ogc:def:crs:EPSG::25830"}},
                    "features": [],
                }
            ),
            encoding="utf-8",
        )
    (tmp_path / "data" / "processed" / "phase2_setbacks_summary.json").write_text(
        json.dumps(
            {
                "scenario_b1": {"geojson_path": empty_b1},
                "scenario_b2": {"geojson_path": empty_b2},
            }
        ),
        encoding="utf-8",
    )

    cmp_empty = run_layout_sizing(tmp_path)
    assert all(s.n_tables == 0 and s.power_kwp == 0.0 and s.dc_ac_ratio == 0.0 for s in cmp_empty.scenarios)
    for s in cmp_empty.scenarios:
        gj = json.loads((tmp_path / s.geojson_path).read_text(encoding="utf-8"))
        assert gj["type"] == "FeatureCollection"
        assert gj["features"] == []
        assert "25830" in gj["crs"]["properties"]["name"]
        loaded = gpd.read_file(tmp_path / s.geojson_path)
        assert len(loaded) == 0
        assert str(loaded.crs) == "EPSG:25830"


@pytest.mark.rf("RF-021")
def test_select_recommended_layout_deterministic_rules() -> None:
    """Valida regla determinista: prioriza B2 si tiene mesas (>0), luego mayor kWp, empate FIXED > TRACKER."""
    # 1. B2 tiene mesas y B1 tiene más kWp -> gana B2 por prioridad forestal
    rec1, _ = select_recommended_layout(
        [
            _make_dummy_scenario("B1_FIXED", n_tables=30, power_kwp=243.6, tracker=False),
            _make_dummy_scenario("B1_TRACKER", n_tables=30, power_kwp=243.6, tracker=True),
            _make_dummy_scenario("B2_FIXED", n_tables=20, power_kwp=162.4, tracker=False),
            _make_dummy_scenario("B2_TRACKER", n_tables=22, power_kwp=178.64, tracker=True),
        ]
    )
    assert rec1 == "B2_TRACKER"

    # 2. Empate exacto de kWp en B2 -> FIXED sobre TRACKER
    rec2, _ = select_recommended_layout(
        [
            _make_dummy_scenario("B1_FIXED", n_tables=30, power_kwp=243.6, tracker=False),
            _make_dummy_scenario("B1_TRACKER", n_tables=30, power_kwp=243.6, tracker=True),
            _make_dummy_scenario("B2_FIXED", n_tables=20, power_kwp=162.4, tracker=False),
            _make_dummy_scenario("B2_TRACKER", n_tables=20, power_kwp=162.4, tracker=True),
        ]
    )
    assert rec2 == "B2_FIXED"

    # 3. Sin mesas en B2 -> fallback a B1 con empate FIXED > TRACKER
    rec3, _ = select_recommended_layout(
        [
            _make_dummy_scenario("B1_FIXED", n_tables=15, power_kwp=121.8, tracker=False),
            _make_dummy_scenario("B1_TRACKER", n_tables=15, power_kwp=121.8, tracker=True),
            _make_dummy_scenario("B2_FIXED", n_tables=0, power_kwp=0.0, tracker=False),
            _make_dummy_scenario("B2_TRACKER", n_tables=0, power_kwp=0.0, tracker=True),
        ]
    )
    assert rec3 == "B1_FIXED"

    # 4. Sin mesas en ningún escenario -> fallback determinista
    rec4, _ = select_recommended_layout(
        [
            _make_dummy_scenario("B1_FIXED", n_tables=0, power_kwp=0.0, tracker=False),
            _make_dummy_scenario("B1_TRACKER", n_tables=0, power_kwp=0.0, tracker=True),
            _make_dummy_scenario("B2_FIXED", n_tables=0, power_kwp=0.0, tracker=False),
            _make_dummy_scenario("B2_TRACKER", n_tables=0, power_kwp=0.0, tracker=True),
        ]
    )
    assert rec4 == "B2_FIXED"


# ---------------------------------------------------------------------------
# 2. Test de integración real no destructivo sobre B1 y B2 de 12114A002001050000QP
# ---------------------------------------------------------------------------


@pytest.mark.rf("RF-021")
def test_run_layout_sizing_real_parcel_integration() -> None:
    """Ejecuta T2.3 sobre B1 y B2 reales en EPSG:25830 sin alterar entradas previas."""
    upstream_files = [
        REPO_ROOT / "config/project_params.yaml",
        REPO_ROOT / "data/processed/phase0_summary.json",
        REPO_ROOT / "data/processed/phase1_summary.json",
        REPO_ROOT / "data/processed/phase2_setbacks_summary.json",
        REPO_ROOT / "data/processed/phase2_net_b1_epsg25830.geojson",
        REPO_ROOT / "data/processed/phase2_net_b2_epsg25830.geojson",
    ]
    hashes_before = {p: _sha256(p) for p in upstream_files}

    result = run_layout_sizing(REPO_ROOT)

    for path, digest in hashes_before.items():
        assert _sha256(path) == digest, f"Archivo previo modificado indebidamente: {path}"

    json_path = REPO_ROOT / "data/processed/phase2_layout_comparison.json"
    assert json_path.is_file()
    loaded = LayoutComparisonResult.model_validate_json(json_path.read_text(encoding="utf-8"))
    assert loaded == result

    assert loaded.crs == "EPSG:25830"
    sol = loaded.solstice_design_shading
    assert sol.latitude_deg == pytest.approx(39.945692, abs=1e-5)
    assert sol.tilt_deg == pytest.approx(28.0)
    assert sol.min_solar_altitude_deg > 0.0
    assert sol.min_pitch_m > sol.table_chord_m
    assert 0.0 < sol.max_gcr_no_shading <= 1.0

    b1_geom = gpd.read_file(REPO_ROOT / "data/processed/phase2_net_b1_epsg25830.geojson").geometry.union_all()
    b2_geom = gpd.read_file(REPO_ROOT / "data/processed/phase2_net_b2_epsg25830.geojson").geometry.union_all()
    env_geoms = {"B1": b1_geom, "B2": b2_geom}

    assert len(loaded.scenarios) == 4
    ids = {s.layout_id for s in loaded.scenarios}
    assert ids == {"B1_FIXED", "B1_TRACKER", "B2_FIXED", "B2_TRACKER"}

    for sc in loaded.scenarios:
        assert sc.crs == "EPSG:25830"
        assert sc.ct_pad_placed is True
        assert sc.ct_pad_area_m2 == pytest.approx(24.0, abs=1e-4)
        assert sc.n_tables > 0
        assert sc.n_modules == sc.n_strings * sc.modules_per_string
        assert sc.all_tables_within_envelope is True
        assert 0.0 < sc.gcr <= 1.0

        if sc.structure_type == "FIXED_SOUTH_2V":
            assert sc.pitch_m >= sol.min_pitch_m
            assert sc.tilt_deg == pytest.approx(28.0)
            assert sc.azimuth_deg == pytest.approx(180.0)
            assert sc.tracker_max_tilt_deg is None
            assert sc.backtracking_critical_angle_deg is None
        else:
            assert sc.structure_type == "TRACKER_1AX_NS_1V"
            assert 0.35 <= sc.gcr <= 0.42
            assert sc.tilt_deg == pytest.approx(0.0)
            assert sc.azimuth_deg == pytest.approx(180.0)
            assert sc.tracker_max_tilt_deg == pytest.approx(55.0)
            assert sc.backtracking_critical_angle_deg == pytest.approx(math.degrees(math.acos(sc.gcr)), rel=1e-5)

        geojson_path = REPO_ROOT / sc.geojson_path
        assert geojson_path.is_file()
        gdf = gpd.read_file(geojson_path)
        assert str(gdf.crs) == "EPSG:25830"
        assert list(gdf.columns) == LAYOUT_COLUMNS

        ct_rows = gdf[gdf["feature_role"] == "CT_INVERTER_PAD"]
        table_rows = gdf[gdf["feature_role"] == "SOLAR_TABLE"]
        assert len(ct_rows) == 1
        assert len(table_rows) == sc.n_tables

        ct_geom = ct_rows.geometry.iloc[0]
        env_geom = env_geoms[sc.envelope_scenario]
        assert ct_geom.within(env_geom)
        assert ct_geom.area == pytest.approx(24.0, abs=0.05)

        usable_geom = env_geom.difference(ct_geom)
        t_geoms = list(table_rows.geometry)
        for idx_i, tg in enumerate(t_geoms):
            assert tg.within(usable_geom)
            assert not tg.intersects(ct_geom)
            for idx_j in range(idx_i + 1, len(t_geoms)):
                assert not tg.intersects(t_geoms[idx_j])

        assert int(table_rows["n_modules"].sum()) == sc.n_modules
        assert float(table_rows["power_kwp"].sum()) == pytest.approx(sc.power_kwp, abs=0.05)

    expected_rec, _ = select_recommended_layout(loaded.scenarios)
    assert loaded.recommended_layout_id == expected_rec
    assert loaded.recommended_layout_id.startswith("B2_")
