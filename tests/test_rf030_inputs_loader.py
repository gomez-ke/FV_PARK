"""Tests TDD (100 % offline) para T3.2 / RF-030: Carga, normalización temporal y validación de entradas Fase 3."""

from __future__ import annotations

import copy
import json
import math
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pytest

from fv_dani.schemas import LayoutScenarioResult, MeteoInputSummary
from fv_dani.simulation.inputs_loader import (
    Phase3LoadedInputs,
    adjust_wind_speed_height,
    interpolate_horizon_elevation_deg,
    load_approved_b2_layouts,
    load_phase3_inputs,
    parse_and_normalize_tmy_payload,
    parse_horizon_profile_compass,
)


REPO_ROOT = Path(__file__).resolve().parent.parent


def _make_synthetic_tmy_payload(
    *,
    years_by_month: dict[int, int] | None = None,
    irradiance_time_offset: float | None = 0.1699,
) -> dict[str, Any]:
    """Genera un payload sintético tipo PVGIS TMY de 8.760 h con años mezclados por mes."""
    month_year_map = years_by_month or {
        1: 2016,
        2: 2016,
        3: 2005,
        4: 2018,
        5: 2023,
        6: 2009,
        7: 2017,
        8: 2007,
        9: 2012,
        10: 2014,
        11: 2015,
        12: 2017,
    }
    base_idx = pd.date_range("2019-01-01 00:00", periods=8760, freq="1h", tz="UTC")
    records: list[dict[str, Any]] = []
    for ts in base_idx:
        src_year = month_year_map[ts.month]
        ts_str = f"{src_year:04d}{ts.month:02d}{ts.day:02d}:{ts.hour:02d}{ts.minute:02d}"
        is_day = 8 <= ts.hour <= 16
        records.append(
            {
                "time(UTC)": ts_str,
                "T2m": 15.0 if is_day else 6.0,
                "RH": 55.0,
                "G(h)": 500.0 if is_day else 0.0,
                "Gb(n)": 700.0 if is_day else 0.0,
                "Gd(h)": 100.0 if is_day else 0.0,
                "WS10m": 3.0,
                "SP": 92500.0,
            }
        )

    location: dict[str, Any] = {
        "latitude": 39.945692,
        "longitude": -0.68103,
        "elevation": 915.0,
    }
    if irradiance_time_offset is not None:
        location["irradiance_time_offset"] = irradiance_time_offset

    return {
        "inputs": {
            "location": location,
            "meteo_data": {
                "radiation_db": "PVGIS-SARAH3",
                "meteo_db": "ERA5",
            },
        },
        "outputs": {
            "tmy_hourly": records,
        },
    }


# ---------------------------------------------------------------------------
# 1. TMY: normalización temporal, unidades y validaciones físicas (RF-030)
# ---------------------------------------------------------------------------


@pytest.mark.rf("RF-030")
def test_parse_and_normalize_tmy_mixed_years_to_2019_utc() -> None:
    """Normaliza años mezclados YYYYMMDD:HHMM a 2019 UTC con 8.760 filas monótonas y cero NaN."""
    payload = _make_synthetic_tmy_payload()
    tmy_df, meta = parse_and_normalize_tmy_payload(payload, reference_year_utc=2019)

    assert len(tmy_df) == 8760
    assert isinstance(tmy_df.index, pd.DatetimeIndex)
    assert str(tmy_df.index.tz) == "UTC"
    assert tmy_df.index.is_monotonic_increasing
    assert not tmy_df.index.has_duplicates
    assert tmy_df.index[0] == pd.Timestamp("2019-01-01 00:00:00+00:00")
    assert tmy_df.index[-1] == pd.Timestamp("2019-12-31 23:00:00+00:00")

    expected_cols = {
        "ghi_w_m2",
        "dni_raw_w_m2",
        "dhi_w_m2",
        "temp_air_c",
        "rh_pct",
        "wind_speed_10m_m_s",
        "pressure_pa",
    }
    assert expected_cols.issubset(set(tmy_df.columns))
    assert not tmy_df.isna().any().any()
    assert np.all(np.isfinite(tmy_df.to_numpy(dtype=float)))

    assert meta["latitude_deg"] == pytest.approx(39.945692)
    assert meta["longitude_deg"] == pytest.approx(-0.68103)
    assert meta["elevation_m"] == pytest.approx(915.0)
    assert meta["irradiance_time_offset_h"] == pytest.approx(0.1699)
    assert meta["radiation_db"] == "PVGIS-SARAH3"
    assert meta["meteo_db"] == "ERA5"


@pytest.mark.rf("RF-030")
def test_parse_tmy_rejects_leap_year_and_invalid_lengths() -> None:
    """Rechaza año de referencia bisiesto (2020) y TMY con número de horas distinto de 8.760."""
    payload = _make_synthetic_tmy_payload()

    with pytest.raises(ValueError, match="bisiesto"):
        parse_and_normalize_tmy_payload(payload, reference_year_utc=2020)

    truncated = copy.deepcopy(payload)
    truncated["outputs"]["tmy_hourly"] = truncated["outputs"]["tmy_hourly"][:-1]
    with pytest.raises(ValueError, match="8760"):
        parse_and_normalize_tmy_payload(truncated, reference_year_utc=2019)

    oversized = copy.deepcopy(payload)
    oversized["outputs"]["tmy_hourly"].append(oversized["outputs"]["tmy_hourly"][-1])
    with pytest.raises(ValueError, match="8760"):
        parse_and_normalize_tmy_payload(oversized, reference_year_utc=2019)


@pytest.mark.rf("RF-030")
def test_parse_tmy_rejects_duplicates_and_non_monotonic_timestamps() -> None:
    """Rechaza marcas temporales duplicadas o desordenadas tras la normalización a 2019."""
    dup_payload = _make_synthetic_tmy_payload()
    dup_payload["outputs"]["tmy_hourly"][1]["time(UTC)"] = dup_payload["outputs"]["tmy_hourly"][0]["time(UTC)"]
    with pytest.raises(ValueError):
        parse_and_normalize_tmy_payload(dup_payload, reference_year_utc=2019)

    swapped = _make_synthetic_tmy_payload()
    swapped["outputs"]["tmy_hourly"][10], swapped["outputs"]["tmy_hourly"][11] = (
        swapped["outputs"]["tmy_hourly"][11],
        swapped["outputs"]["tmy_hourly"][10],
    )
    with pytest.raises(ValueError):
        parse_and_normalize_tmy_payload(swapped, reference_year_utc=2019)


@pytest.mark.rf("RF-030")
@pytest.mark.parametrize(
    ("field_name", "bad_value"),
    [
        ("G(h)", float("nan")),
        ("Gb(n)", float("inf")),
        ("Gd(h)", float("-inf")),
        ("G(h)", -1.0),
        ("Gb(n)", -0.5),
        ("Gd(h)", -10.0),
        ("WS10m", -0.1),
        ("SP", 0.0),
        ("SP", -100.0),
        ("T2m", -65.0),
        ("T2m", 75.0),
        ("T2m", None),
    ],
)
def test_parse_tmy_rejects_nan_inf_and_invalid_physical_bounds(
    field_name: str,
    bad_value: Any,
) -> None:
    """Rechaza NaN, infinitos, irradiancias/viento negativos, presión <= 0 y temperaturas imposibles."""
    payload = _make_synthetic_tmy_payload()
    payload["outputs"]["tmy_hourly"][100][field_name] = bad_value
    with pytest.raises(ValueError):
        parse_and_normalize_tmy_payload(payload, reference_year_utc=2019)


@pytest.mark.rf("RF-030")
def test_parse_tmy_rejects_missing_required_key() -> None:
    """Rechaza registros horarios sin alguna clave meteorológica obligatoria."""
    payload = _make_synthetic_tmy_payload()
    del payload["outputs"]["tmy_hourly"][5]["SP"]
    with pytest.raises(ValueError, match="SP"):
        parse_and_normalize_tmy_payload(payload, reference_year_utc=2019)


# ---------------------------------------------------------------------------
# 2. Ley potencial de velocidad de viento 10 m -> 2 m (RF-030)
# ---------------------------------------------------------------------------


@pytest.mark.rf("RF-030")
def test_adjust_wind_speed_height_exact_power_law_and_types() -> None:
    """Comprueba la ley potencial (z_target / z_ref) ** alpha para float, ndarray y Series."""
    expected_factor = (2.0 / 10.0) ** 0.143
    assert expected_factor == pytest.approx(0.794433, rel=1e-4)

    # Escalar
    res_scalar = adjust_wind_speed_height(5.0, z_ref_m=10.0, z_target_m=2.0, shear_exponent=0.143)
    assert isinstance(res_scalar, float)
    assert res_scalar == pytest.approx(5.0 * expected_factor)

    # NumPy ndarray
    arr = np.array([0.0, 2.5, 10.0])
    res_arr = adjust_wind_speed_height(arr, z_ref_m=10.0, z_target_m=2.0, shear_exponent=0.143)
    assert isinstance(res_arr, np.ndarray)
    np.testing.assert_allclose(res_arr, arr * expected_factor)

    # Pandas Series (preserva índice)
    idx = pd.date_range("2019-01-01", periods=3, freq="1h", tz="UTC")
    ser = pd.Series([1.0, 3.0, 6.0], index=idx)
    res_ser = adjust_wind_speed_height(ser, z_ref_m=10.0, z_target_m=2.0, shear_exponent=0.143)
    assert isinstance(res_ser, pd.Series)
    assert res_ser.index.equals(idx)
    np.testing.assert_allclose(res_ser.to_numpy(), ser.to_numpy() * expected_factor)


@pytest.mark.rf("RF-030")
def test_adjust_wind_speed_height_rejects_invalid_inputs() -> None:
    """Rechaza alturas <= 0, exponente negativo o velocidades negativas / NaN."""
    with pytest.raises(ValueError):
        adjust_wind_speed_height(3.0, z_ref_m=0.0, z_target_m=2.0)
    with pytest.raises(ValueError):
        adjust_wind_speed_height(3.0, z_ref_m=-10.0, z_target_m=2.0)
    with pytest.raises(ValueError):
        adjust_wind_speed_height(3.0, z_ref_m=10.0, z_target_m=0.0)
    with pytest.raises(ValueError):
        adjust_wind_speed_height(3.0, z_ref_m=10.0, z_target_m=-2.0)
    with pytest.raises(ValueError):
        adjust_wind_speed_height(3.0, z_ref_m=10.0, z_target_m=2.0, shear_exponent=-0.1)
    with pytest.raises(ValueError):
        adjust_wind_speed_height(-0.5, z_ref_m=10.0, z_target_m=2.0)
    with pytest.raises(ValueError):
        adjust_wind_speed_height(np.array([1.0, -0.2, 3.0]))
    with pytest.raises(ValueError):
        adjust_wind_speed_height(pd.Series([1.0, float("nan")]))


# ---------------------------------------------------------------------------
# 3. Horizonte DEM: conversión PVGIS -> brújula e interpolación cíclica (RF-030)
# ---------------------------------------------------------------------------


@pytest.mark.rf("RF-030")
def test_parse_horizon_profile_compass_conversion_and_cyclic_interpolation() -> None:
    """Verifica (A + 180) % 360 (0->180 S, -90->90 E, +90->270 W, ±180->0 N) y continuidad 0/359.9/360."""
    payload = {
        "outputs": {
            "horizon_profile": [
                {"A": -180.0, "H_hor": 4.0},  # Norte -> 0°
                {"A": -90.0, "H_hor": 1.0},   # Este  -> 90°
                {"A": 0.0, "H_hor": 2.0},     # Sur   -> 180°
                {"A": 90.0, "H_hor": 6.0},    # Oeste -> 270°
                {"A": 180.0, "H_hor": 4.0},   # Norte -> 0° (duplicado cerrado en 360°)
            ]
        }
    }
    az_grid, h_grid = parse_horizon_profile_compass(payload)

    np.testing.assert_allclose(az_grid, [0.0, 90.0, 180.0, 270.0, 360.0])
    np.testing.assert_allclose(h_grid, [4.0, 1.0, 2.0, 6.0, 4.0])

    # Puntos cardinales exactos
    cardinals = interpolate_horizon_elevation_deg(np.array([0.0, 90.0, 180.0, 270.0, 360.0]), az_grid, h_grid)
    np.testing.assert_allclose(cardinals, [4.0, 1.0, 2.0, 6.0, 4.0])

    # Continuidad cíclica exacta en la frontera Norte 0° / 359.9° / 360° / -0.1°
    h_0 = float(interpolate_horizon_elevation_deg(0.0, az_grid, h_grid))
    h_360 = float(interpolate_horizon_elevation_deg(360.0, az_grid, h_grid))
    h_359_9 = float(interpolate_horizon_elevation_deg(359.9, az_grid, h_grid))
    h_neg_0_1 = float(interpolate_horizon_elevation_deg(-0.1, az_grid, h_grid))

    assert h_0 == pytest.approx(h_360) == pytest.approx(4.0)
    assert h_359_9 == pytest.approx(h_neg_0_1)
    # Entre 270° (6.0°) y 360° (4.0°), a 359.9° la pendiente es -2/90 -> 4.0 + 2 * (0.1/90)
    expected_359_9 = 4.0 + (6.0 - 4.0) * (0.1 / 90.0)
    assert h_359_9 == pytest.approx(expected_359_9, abs=1e-9)
    assert abs(h_359_9 - h_0) < 0.01

    # Soporta pandas.Series
    ser_out = interpolate_horizon_elevation_deg(pd.Series([45.0, 180.0]), az_grid, h_grid)
    np.testing.assert_allclose(ser_out, [2.5, 2.0])


@pytest.mark.rf("RF-030")
def test_parse_horizon_profile_rejects_invalid_payloads() -> None:
    """Rechaza perfiles con < 2 puntos, azimut fuera de [-180, 180] o altura fuera de [0, 90]."""
    with pytest.raises(ValueError):
        parse_horizon_profile_compass({"outputs": {"horizon_profile": [{"A": 0.0, "H_hor": 2.0}]}})
    with pytest.raises(ValueError):
        parse_horizon_profile_compass(
            {"outputs": {"horizon_profile": [{"A": -185.0, "H_hor": 2.0}, {"A": 0.0, "H_hor": 2.0}]}}
        )
    with pytest.raises(ValueError):
        parse_horizon_profile_compass(
            {"outputs": {"horizon_profile": [{"A": -90.0, "H_hor": -0.5}, {"A": 90.0, "H_hor": 2.0}]}}
        )
    with pytest.raises(ValueError):
        parse_horizon_profile_compass(
            {"outputs": {"horizon_profile": [{"A": -90.0, "H_hor": 95.0}, {"A": 90.0, "H_hor": 2.0}]}}
        )


# ---------------------------------------------------------------------------
# 4. Layouts aprobados B2 y rechazo explícito de B1 (RF-030)
# ---------------------------------------------------------------------------


@pytest.mark.rf("RF-030")
def test_load_approved_b2_layouts_loads_only_b2_and_rejects_b1() -> None:
    """Carga exclusivamente B2_FIXED y B2_TRACKER y rechaza cualquier solicitud de B1."""
    layout_path = REPO_ROOT / "data" / "processed" / "phase2_layout_comparison.json"
    layouts = load_approved_b2_layouts(layout_path)

    assert set(layouts.keys()) == {"B2_FIXED", "B2_TRACKER"}
    assert all(isinstance(v, LayoutScenarioResult) for v in layouts.values())
    assert all(v.envelope_scenario == "B2" for v in layouts.values())
    assert "B1_FIXED" not in layouts
    assert "B1_TRACKER" not in layouts

    # Rechazo explícito de cualquier escenario B1
    for forbidden_request in (
        ("B1_FIXED",),
        ("B1_TRACKER",),
        ("B1_FIXED", "B2_FIXED"),
        ("B2_FIXED", "B2_TRACKER", "B1_TRACKER"),
        ("B1",),
    ):
        with pytest.raises(ValueError, match="B1"):
            load_approved_b2_layouts(layout_path, allowed_layout_ids=forbidden_request)


@pytest.mark.rf("RF-030")
def test_load_approved_b2_layouts_rejects_corrupted_b1_envelope_in_json(tmp_path: Path) -> None:
    """Rechaza un JSON manipulado donde un escenario B2 declare envelope_scenario == 'B1'."""
    src_path = REPO_ROOT / "data" / "processed" / "phase2_layout_comparison.json"
    raw = json.loads(src_path.read_text(encoding="utf-8"))
    for sc in raw["scenarios"]:
        if sc["layout_id"] == "B2_FIXED":
            sc["envelope_scenario"] = "B1"
    bad_path = tmp_path / "bad_layouts.json"
    bad_path.write_text(json.dumps(raw), encoding="utf-8")

    with pytest.raises(ValueError, match="B1"):
        load_approved_b2_layouts(bad_path)


# ---------------------------------------------------------------------------
# 5. Integración 100 % offline sobre caché real de Fase 2 (RF-030)
# ---------------------------------------------------------------------------


@pytest.mark.rf("RF-030")
def test_load_phase3_inputs_integration_real_phase2_cache() -> None:
    """Valida carga integrada offline de TMY real, horizonte DEM 49 pts y layouts B2 de Torás."""
    loaded = load_phase3_inputs(REPO_ROOT)
    assert isinstance(loaded, Phase3LoadedInputs)

    # TMY 8.760 h normalizado a 2019 UTC sin NaN
    assert len(loaded.tmy_df) == 8760
    assert loaded.tmy_df.index[0] == pd.Timestamp("2019-01-01 00:00:00+00:00")
    assert loaded.tmy_df.index[-1] == pd.Timestamp("2019-12-31 23:00:00+00:00")
    assert not loaded.tmy_df.isna().any().any()

    # Metadata oficial PVGIS-SARAH3 / ERA5 de Torás
    assert loaded.location_meta["latitude_deg"] == pytest.approx(39.945692)
    assert loaded.location_meta["longitude_deg"] == pytest.approx(-0.68103)
    assert loaded.location_meta["elevation_m"] == pytest.approx(915.0)
    assert loaded.location_meta["irradiance_time_offset_h"] == pytest.approx(0.1699)

    # MeteoInputSummary validado con Pydantic
    summary = loaded.meteo_summary
    assert isinstance(summary, MeteoInputSummary)
    assert summary.tmy_hours_count == 8760
    assert summary.reference_year_utc == 2019
    assert summary.radiation_db == "PVGIS-SARAH3"
    assert summary.meteo_db == "ERA5"
    assert summary.latitude_deg == pytest.approx(39.945692)
    assert summary.longitude_deg == pytest.approx(-0.68103)
    assert summary.elevation_m == pytest.approx(915.0)
    assert summary.irradiance_time_offset_h == pytest.approx(0.1699)
    assert summary.solar_time_offset_applied_h == pytest.approx(0.1699)
    assert summary.annual_ghi_kwh_m2 == pytest.approx(float(loaded.tmy_df["ghi_w_m2"].sum() / 1000.0))
    assert summary.annual_dni_kwh_m2 == pytest.approx(float(loaded.tmy_df["dni_raw_w_m2"].sum() / 1000.0))
    assert summary.annual_dhi_kwh_m2 == pytest.approx(float(loaded.tmy_df["dhi_w_m2"].sum() / 1000.0))

    expected_ws2m = summary.wind_speed_10m_mean_m_s * ((2.0 / 10.0) ** 0.143)
    assert summary.wind_speed_2m_mean_m_s == pytest.approx(expected_ws2m, rel=1e-6)

    # Horizonte DEM real (49 puntos, max=5.0°, mean≈2.33°, cierre cíclico 0°/360°)
    assert summary.horizon_points_count == 49
    assert summary.horizon_max_deg == pytest.approx(5.0)
    assert summary.horizon_mean_deg == pytest.approx(2.33, abs=0.01)
    assert loaded.az_compass_grid[0] == pytest.approx(0.0)
    assert loaded.az_compass_grid[-1] == pytest.approx(360.0)
    assert loaded.horizon_deg_grid[0] == pytest.approx(loaded.horizon_deg_grid[-1])
    assert float(interpolate_horizon_elevation_deg(0.0, loaded.az_compass_grid, loaded.horizon_deg_grid)) == (
        pytest.approx(float(interpolate_horizon_elevation_deg(360.0, loaded.az_compass_grid, loaded.horizon_deg_grid)))
    )

    # Layouts aprobados B2 leídos dinámicamente del JSON de Fase 2 (sin B1)
    assert set(loaded.layouts_b2.keys()) == {"B2_FIXED", "B2_TRACKER"}
    b2_fixed = loaded.layouts_b2["B2_FIXED"]
    b2_tracker = loaded.layouts_b2["B2_TRACKER"]

    assert b2_fixed.power_kwp == pytest.approx(203.0)
    assert b2_fixed.power_kwac == pytest.approx(169.1667, rel=1e-4)
    assert b2_fixed.n_tables == 25
    assert b2_fixed.n_modules == 350
    assert b2_fixed.tilt_deg == pytest.approx(28.0)
    assert b2_fixed.azimuth_deg == pytest.approx(180.0)

    assert b2_tracker.power_kwp == pytest.approx(211.12)
    assert b2_tracker.power_kwac == pytest.approx(175.9333, rel=1e-4)
    assert b2_tracker.n_tables == 26
    assert b2_tracker.n_modules == 364
    assert b2_tracker.tilt_deg == pytest.approx(0.0)
    assert b2_tracker.azimuth_deg == pytest.approx(180.0)
    assert b2_tracker.gcr == pytest.approx(0.38)
    assert b2_tracker.tracker_max_tilt_deg == pytest.approx(55.0)

    # Configuración YAML cargada
    assert loaded.lifetime_years == 30
    assert loaded.sim_cfg["reference_year_utc"] == 2019
    assert math.isclose(loaded.sim_cfg["albedo"], 0.20)
