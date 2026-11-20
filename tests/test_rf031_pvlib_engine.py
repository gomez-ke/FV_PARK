"""Tests TDD (100 % offline) para T3.3 / RF-031: Motor físico horario 8.760 h con pvlib 0.16.1 y CSV."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pvlib
import pytest
import yaml

from fv_dani.schemas import LayoutScenarioResult
from fv_dani.simulation import inputs_loader
from fv_dani.simulation import pvlib_engine
from fv_dani.simulation.pvlib_engine import (
    HOURLY_CSV_COLUMNS,
    run_phase3_hourly_simulations,
    simulate_scenario_hourly,
)


REPO_ROOT = Path(__file__).resolve().parent.parent

EXPECTED_34_COLUMNS: tuple[str, ...] = (
    "timestamp_utc",
    "month",
    "hour_utc",
    "ghi_w_m2",
    "dni_raw_w_m2",
    "dni_effective_w_m2",
    "dhi_w_m2",
    "temp_air_c",
    "wind_speed_10m_m_s",
    "wind_speed_2m_m_s",
    "pressure_pa",
    "apparent_zenith_deg",
    "apparent_elevation_deg",
    "solar_azimuth_deg",
    "horizon_height_deg",
    "horizon_shaded",
    "surface_tilt_deg",
    "surface_azimuth_deg",
    "tracker_theta_deg",
    "aoi_deg",
    "poa_unshaded_w_m2",
    "poa_global_w_m2",
    "poa_direct_w_m2",
    "poa_diffuse_w_m2",
    "poa_after_iam_w_m2",
    "poa_effective_w_m2",
    "iam_beam_factor",
    "temp_cell_c",
    "p_dc_after_temp_kw",
    "p_dc_net_kw",
    "p_ac_unclipped_kw",
    "p_ac_after_clipping_kw",
    "p_clipping_loss_kw",
    "p_ac_net_kw",
)


def _load_sim_cfg() -> dict[str, Any]:
    params = yaml.safe_load((REPO_ROOT / "config" / "project_params.yaml").read_text(encoding="utf-8"))
    return dict(params["simulation_phase3"])


def _toras_location_meta(offset_h: float = 0.1699) -> dict[str, Any]:
    return {
        "latitude_deg": 39.945692,
        "longitude_deg": -0.68103,
        "elevation_m": 915.0,
        "irradiance_time_offset_h": offset_h,
        "radiation_db": "PVGIS-SARAH3",
        "meteo_db": "ERA5",
    }


def _flat_horizon(height_deg: float = 0.0) -> tuple[np.ndarray, np.ndarray]:
    az = np.array([0.0, 90.0, 180.0, 270.0, 360.0], dtype=float)
    h = np.full_like(az, float(height_deg))
    return az, h


def _make_layout(
    *,
    layout_id: str = "B2_FIXED",
    envelope_scenario: str = "B2",
    structure_type: str = "FIXED_SOUTH_2V",
    tilt_deg: float = 28.0,
    azimuth_deg: float = 180.0,
    tracker_max_tilt_deg: float | None = None,
    gcr: float = 0.45,
    n_tables: int = 25,
    n_modules: int = 350,
    power_kwp: float = 203.0,
    power_kwac: float = 169.1667,
) -> LayoutScenarioResult:
    n_strings = n_modules // 14
    return LayoutScenarioResult(
        layout_id=layout_id,
        envelope_scenario=envelope_scenario,
        structure_type=structure_type,
        crs="EPSG:25830",
        module_model_reference="Utility 580 Wp",
        module_power_wp=580.0,
        modules_per_table=14,
        modules_per_string=14,
        tilt_deg=tilt_deg,
        azimuth_deg=azimuth_deg,
        tracker_max_tilt_deg=tracker_max_tilt_deg,
        pitch_m=6.0,
        gcr=gcr,
        backtracking_critical_angle_deg=None,
        ct_pad_placed=True,
        ct_pad_area_m2=24.0,
        n_tables=n_tables,
        n_strings=n_strings,
        n_modules=n_modules,
        power_kwp=power_kwp,
        power_mwp=power_kwp / 1000.0,
        power_kwac=power_kwac,
        power_mwac=power_kwac / 1000.0,
        dc_ac_ratio=power_kwp / power_kwac,
        table_footprint_area_m2=900.0,
        usable_envelope_area_m2=2000.0,
        usable_envelope_area_ha=0.20,
        power_density_mwp_per_ha=(power_kwp / 1000.0) / 0.20,
        all_tables_within_envelope=True,
        geojson_path="data/processed/dummy.geojson",
    )


def _make_synthetic_day_tmy(
    *,
    date_str: str = "2019-06-21",
    ghi_day: float = 750.0,
    dni_day: float = 800.0,
    dhi_day: float = 120.0,
    temp_air_c: float = 20.0,
    wind_10m_m_s: float = 3.0,
    pressure_pa: float = 91500.0,
) -> pd.DataFrame:
    """Construye un día sintético de 24 h UTC con irradiancia en horas solares."""
    idx = pd.date_range(f"{date_str} 00:00", periods=24, freq="1h", tz="UTC", name="timestamp_utc")
    loc = _toras_location_meta()
    solpos = pvlib.solarposition.get_solarposition(
        time=idx + pd.to_timedelta(loc["irradiance_time_offset_h"], unit="h"),
        latitude=loc["latitude_deg"],
        longitude=loc["longitude_deg"],
        altitude=loc["elevation_m"],
        pressure=pressure_pa,
        temperature=temp_air_c,
        method="nrel_numpy",
    )
    solpos.index = idx
    is_day = solpos["apparent_elevation"] > 0.0
    sin_el = np.maximum(0.0, np.sin(np.radians(solpos["apparent_elevation"])))

    if ghi_day == 0.0 and dni_day == 0.0 and dhi_day == 0.0:
        ghi = np.zeros(len(idx), dtype=float)
        dni = np.zeros(len(idx), dtype=float)
        dhi = np.zeros(len(idx), dtype=float)
    else:
        dni = np.where(is_day, dni_day, 0.0)
        dhi = np.where(is_day, dhi_day, 0.0)
        # Coherencia física GHI = DNI * sin(el) + DHI escalado si se solicita ghi_day explícito
        ghi_phys = dni * sin_el + dhi
        ghi = np.where(is_day, np.maximum(ghi_phys, dhi), 0.0)

    return pd.DataFrame(
        {
            "ghi_w_m2": ghi,
            "dni_raw_w_m2": dni,
            "dhi_w_m2": dhi,
            "temp_air_c": np.full(len(idx), temp_air_c, dtype=float),
            "rh_pct": np.full(len(idx), 50.0, dtype=float),
            "wind_speed_10m_m_s": np.full(len(idx), wind_10m_m_s, dtype=float),
            "pressure_pa": np.full(len(idx), pressure_pa, dtype=float),
        },
        index=idx,
    )


# ---------------------------------------------------------------------------
# 1. Esquema de 34 columnas y reutilización de inputs_loader (RF-031)
# ---------------------------------------------------------------------------


@pytest.mark.rf("RF-031")
def test_hourly_csv_columns_exact_34_schema() -> None:
    """Verifica el esquema exacto de 34 columnas definido en plan.md §3.1."""
    assert len(HOURLY_CSV_COLUMNS) == 34
    assert tuple(HOURLY_CSV_COLUMNS) == EXPECTED_34_COLUMNS
    assert pvlib_engine.adjust_wind_speed_height is inputs_loader.adjust_wind_speed_height
    assert pvlib_engine.interpolate_horizon_elevation_deg is inputs_loader.interpolate_horizon_elevation_deg


# ---------------------------------------------------------------------------
# 2. Efecto térmico real del viento en pvsyst_cell (RF-031)
# ---------------------------------------------------------------------------


@pytest.mark.rf("RF-031")
def test_wind_cooling_strictly_reduces_cell_temperature_in_pvsyst_cell() -> None:
    """Mayor velocidad de viento (ajustada 10 m -> 2 m) reduce estrictamente temp_cell_c con u_c=25, u_v=1.2."""
    sim_cfg = _load_sim_cfg()
    layout = _make_layout()
    az_grid, h_grid = _flat_horizon(0.0)
    meta = _toras_location_meta()

    df_low_wind = simulate_scenario_hourly(
        tmy_df=_make_synthetic_day_tmy(wind_10m_m_s=1.0, temp_air_c=25.0),
        location_meta=meta,
        az_compass_grid=az_grid,
        horizon_deg_grid=h_grid,
        layout=layout,
        sim_cfg=sim_cfg,
    )
    df_high_wind = simulate_scenario_hourly(
        tmy_df=_make_synthetic_day_tmy(wind_10m_m_s=8.0, temp_air_c=25.0),
        location_meta=meta,
        az_compass_grid=az_grid,
        horizon_deg_grid=h_grid,
        layout=layout,
        sim_cfg=sim_cfg,
    )

    expected_factor = (2.0 / 10.0) ** 0.143
    np.testing.assert_allclose(df_low_wind["wind_speed_2m_m_s"], 1.0 * expected_factor)
    np.testing.assert_allclose(df_high_wind["wind_speed_2m_m_s"], 8.0 * expected_factor)

    sunny = df_low_wind["poa_effective_w_m2"] > 50.0
    assert sunny.sum() >= 6
    assert (df_high_wind.loc[sunny, "temp_cell_c"] < df_low_wind.loc[sunny, "temp_cell_c"]).all()
    assert (df_high_wind.loc[sunny, "p_dc_after_temp_kw"] > df_low_wind.loc[sunny, "p_dc_after_temp_kw"]).all()


# ---------------------------------------------------------------------------
# 3. Máscara de horizonte DEM y saneamiento por componentes Perez (RF-031)
# ---------------------------------------------------------------------------


@pytest.mark.rf("RF-031")
def test_horizon_dem_mask_zeros_dni_preserves_dhi_and_sanitizes_poa_components() -> None:
    """Con apparent_elevation < horizon_height_deg: dni_effective == 0, dhi conservada, POA saneado por componentes."""
    sim_cfg = _load_sim_cfg()
    layout = _make_layout()
    meta = _toras_location_meta()
    tmy = _make_synthetic_day_tmy(date_str="2019-06-21", dni_day=750.0, dhi_day=110.0)
    az_grid, h_grid = _flat_horizon(35.0)

    df = simulate_scenario_hourly(
        tmy_df=tmy,
        location_meta=meta,
        az_compass_grid=az_grid,
        horizon_deg_grid=h_grid,
        layout=layout,
        sim_cfg=sim_cfg,
    )

    is_day = df["apparent_elevation_deg"] > 0.0
    shaded = df["horizon_shaded"]
    unshaded_day = is_day & (~shaded)

    assert shaded.sum() >= 2
    assert unshaded_day.sum() >= 4

    # En horas sombreadas por el horizonte DEM: DNI efectiva nula, DHI intacta, POA directa nula
    assert (df.loc[shaded, "dni_effective_w_m2"] == 0.0).all()
    np.testing.assert_allclose(df.loc[shaded, "dhi_w_m2"], 110.0)
    assert (df.loc[shaded, "poa_direct_w_m2"] == 0.0).all()
    assert (df.loc[shaded, "poa_diffuse_w_m2"] > 0.0).all()
    assert (df.loc[shaded, "poa_unshaded_w_m2"] > df.loc[shaded, "poa_global_w_m2"]).all()

    # En horas diurnas sobre el horizonte: DNI efectiva coincide con DNI bruta
    np.testing.assert_allclose(df.loc[unshaded_day, "dni_effective_w_m2"], df.loc[unshaded_day, "dni_raw_w_m2"])

    # Invariantes de saneamiento por componentes en TODAS las horas
    np.testing.assert_allclose(
        df["poa_global_w_m2"],
        df["poa_direct_w_m2"] + df["poa_diffuse_w_m2"],
        atol=1e-9,
    )
    assert (df["poa_unshaded_w_m2"] >= df["poa_global_w_m2"] - 1e-12).all()


# ---------------------------------------------------------------------------
# 4. Seguimiento singleaxis con backtracking y cero NaN nocturnos (RF-031)
# ---------------------------------------------------------------------------


@pytest.mark.rf("RF-031")
def test_singleaxis_tracker_angle_bounds_backtracking_and_zero_night_nans() -> None:
    """Verifica singleaxis (axis_tilt=0, axis_azimuth=180, max_angle=55, backtrack=True, gcr=0.38)."""
    sim_cfg = _load_sim_cfg()
    tracker_layout = _make_layout(
        layout_id="B2_TRACKER",
        envelope_scenario="B2",
        structure_type="TRACKER_1AX_NS_1V",
        tilt_deg=0.0,
        azimuth_deg=180.0,
        tracker_max_tilt_deg=55.0,
        gcr=0.38,
        n_tables=26,
        n_modules=364,
        power_kwp=211.12,
        power_kwac=175.9333,
    )
    az_grid, h_grid = _flat_horizon(0.0)
    tmy = _make_synthetic_day_tmy(date_str="2019-06-21")

    df = simulate_scenario_hourly(
        tmy_df=tmy,
        location_meta=_toras_location_meta(),
        az_compass_grid=az_grid,
        horizon_deg_grid=h_grid,
        layout=tracker_layout,
        sim_cfg=sim_cfg,
    )

    assert tuple(df.columns) == EXPECTED_34_COLUMNS
    assert not df.isna().any().any()

    # Límites estrictos de giro [-55°, +55°]
    assert (df["tracker_theta_deg"] >= -55.0 - 1e-9).all()
    assert (df["tracker_theta_deg"] <= 55.0 + 1e-9).all()

    # Movimiento real Este -> Oeste a lo largo del día
    assert df["tracker_theta_deg"].min() < -15.0
    assert df["tracker_theta_deg"].max() > 15.0

    # Cero NaN y reposo seguro en horas nocturnas
    night = df["apparent_zenith_deg"] >= 90.0
    assert night.sum() >= 6
    assert (df.loc[night, "tracker_theta_deg"] == 0.0).all()
    assert (df.loc[night, "surface_tilt_deg"] == 0.0).all()
    assert (df.loc[night, "surface_azimuth_deg"] == 180.0).all()
    assert (df.loc[night, "aoi_deg"] == 90.0).all()
    assert (df.loc[night, "p_ac_net_kw"] == 0.0).all()

    # Verificar que backtracking reduce |tracker_theta| respecto a true-tracking en ángulos bajos solares
    solpos_idx = tmy.index + pd.to_timedelta(0.1699, unit="h")
    solpos = pvlib.solarposition.get_solarposition(
        time=solpos_idx,
        latitude=39.945692,
        longitude=-0.68103,
        altitude=915.0,
        pressure=91500.0,
        temperature=20.0,
        method="nrel_numpy",
    )
    solpos.index = tmy.index
    no_bt = pvlib.tracking.singleaxis(
        apparent_zenith=solpos["apparent_zenith"],
        solar_azimuth=solpos["azimuth"],
        axis_tilt=0.0,
        axis_azimuth=180.0,
        max_angle=55.0,
        backtrack=False,
        gcr=0.38,
    )
    day_mask = (df["apparent_elevation_deg"] > 0.0).to_numpy()
    no_bt_abs = no_bt["tracker_theta"].fillna(0.0).abs().to_numpy()
    bt_abs = df["tracker_theta_deg"].abs().to_numpy()
    assert (bt_abs[day_mask] <= no_bt_abs[day_mask] + 1e-6).all()
    assert (bt_abs[day_mask] < no_bt_abs[day_mask] - 1.0).any()


# ---------------------------------------------------------------------------
# 5. Ganancia térmica en día frío, clipping AC exacto e irradiancia nula (RF-031)
# ---------------------------------------------------------------------------


@pytest.mark.rf("RF-031")
def test_cold_day_thermal_gain_not_truncated_to_unity() -> None:
    """En día frío (T_cell < 25 °C con gamma=-0.0030), el factor térmico > 1.0 no se trunca a 1.0."""
    sim_cfg = _load_sim_cfg()
    layout = _make_layout()
    az_grid, h_grid = _flat_horizon(0.0)
    tmy_cold = _make_synthetic_day_tmy(
        date_str="2019-01-15",
        dni_day=500.0,
        dhi_day=80.0,
        temp_air_c=-15.0,
        wind_10m_m_s=5.0,
    )

    df = simulate_scenario_hourly(
        tmy_df=tmy_cold,
        location_meta=_toras_location_meta(),
        az_compass_grid=az_grid,
        horizon_deg_grid=h_grid,
        layout=layout,
        sim_cfg=sim_cfg,
    )

    cold_sunny = (df["poa_effective_w_m2"] > 100.0) & (df["temp_cell_c"] < 25.0)
    assert cold_sunny.sum() >= 4

    p_stc_nom = layout.power_kwp * (df.loc[cold_sunny, "poa_effective_w_m2"] / 1000.0)
    expected_thermal = p_stc_nom * (1.0 + sim_cfg["gamma_pdc_per_c"] * (df.loc[cold_sunny, "temp_cell_c"] - 25.0))

    # Ganancia térmica real estrictamente superior a potencia STC nominal
    assert (df.loc[cold_sunny, "p_dc_after_temp_kw"] > p_stc_nom).all()
    np.testing.assert_allclose(df.loc[cold_sunny, "p_dc_after_temp_kw"], expected_thermal, rtol=1e-9)


@pytest.mark.rf("RF-031")
def test_inverter_clipping_exact_cap_and_loss_conservation() -> None:
    """Recorte exacto por clipping: p_ac_after_clipping_kw <= power_kwac y pérdida conservada."""
    sim_cfg = _load_sim_cfg()
    layout = _make_layout(power_kwp=203.0, power_kwac=169.1667)
    az_grid, h_grid = _flat_horizon(0.0)
    # Irradiancia intensa + aire frío para forzar saturación clara del inversor (DC/AC = 1.20)
    tmy_bright = _make_synthetic_day_tmy(
        date_str="2019-05-15",
        dni_day=1050.0,
        dhi_day=140.0,
        temp_air_c=5.0,
        wind_10m_m_s=6.0,
    )

    df = simulate_scenario_hourly(
        tmy_df=tmy_bright,
        location_meta=_toras_location_meta(),
        az_compass_grid=az_grid,
        horizon_deg_grid=h_grid,
        layout=layout,
        sim_cfg=sim_cfg,
    )

    clipped = df["p_ac_unclipped_kw"] > layout.power_kwac
    assert clipped.sum() >= 2

    # Límite estricto del inversor en todas las horas
    assert (df["p_ac_after_clipping_kw"] <= layout.power_kwac + 1e-9).all()
    np.testing.assert_allclose(df.loc[clipped, "p_ac_after_clipping_kw"], layout.power_kwac, atol=1e-9)

    # Conservación exacta del recorte
    np.testing.assert_allclose(
        df["p_clipping_loss_kw"],
        df["p_ac_unclipped_kw"] - df["p_ac_after_clipping_kw"],
        atol=1e-12,
    )
    assert (df["p_clipping_loss_kw"] >= 0.0).all()
    assert (df.loc[clipped, "p_clipping_loss_kw"] > 0.0).all()


@pytest.mark.rf("RF-031")
def test_zero_irradiance_produces_exact_zero_powers_and_no_nans() -> None:
    """Con GHI=DNI=DHI=0 todo el día, todas las potencias y pérdidas son 0.0 kW sin NaN."""
    sim_cfg = _load_sim_cfg()
    layout = _make_layout()
    az_grid, h_grid = _flat_horizon(0.0)
    tmy_zero = _make_synthetic_day_tmy(
        date_str="2019-12-21",
        ghi_day=0.0,
        dni_day=0.0,
        dhi_day=0.0,
        temp_air_c=10.0,
    )

    df = simulate_scenario_hourly(
        tmy_df=tmy_zero,
        location_meta=_toras_location_meta(),
        az_compass_grid=az_grid,
        horizon_deg_grid=h_grid,
        layout=layout,
        sim_cfg=sim_cfg,
    )

    assert not df.isna().any().any()
    for col in (
        "poa_unshaded_w_m2",
        "poa_global_w_m2",
        "poa_direct_w_m2",
        "poa_diffuse_w_m2",
        "poa_after_iam_w_m2",
        "poa_effective_w_m2",
        "p_dc_after_temp_kw",
        "p_dc_net_kw",
        "p_ac_unclipped_kw",
        "p_ac_after_clipping_kw",
        "p_clipping_loss_kw",
        "p_ac_net_kw",
    ):
        assert (df[col] == 0.0).all(), f"Columna {col} no es 0.0 con irradiancia nula."

    np.testing.assert_allclose(df["temp_cell_c"], df["temp_air_c"], atol=1e-12)


# ---------------------------------------------------------------------------
# 6. Rechazo explícito de layouts B1 (RF-031)
# ---------------------------------------------------------------------------


@pytest.mark.rf("RF-031")
@pytest.mark.parametrize(
    ("layout_id", "envelope_scenario", "structure_type"),
    [
        ("B1_FIXED", "B1", "FIXED_SOUTH_2V"),
        ("B1_TRACKER", "B1", "TRACKER_1AX_NS_1V"),
        ("B2_FIXED", "B1", "FIXED_SOUTH_2V"),
    ],
)
def test_simulate_scenario_hourly_rejects_b1_layouts(
    layout_id: str,
    envelope_scenario: str,
    structure_type: str,
) -> None:
    """Rechaza explícitamente con ValueError cualquier layout del escenario descartado B1."""
    sim_cfg = _load_sim_cfg()
    bad_layout = _make_layout(
        layout_id=layout_id,
        envelope_scenario=envelope_scenario,
        structure_type=structure_type,
        tilt_deg=0.0 if structure_type == "TRACKER_1AX_NS_1V" else 28.0,
        tracker_max_tilt_deg=55.0 if structure_type == "TRACKER_1AX_NS_1V" else None,
    )
    az_grid, h_grid = _flat_horizon(0.0)
    tmy = _make_synthetic_day_tmy()

    with pytest.raises(ValueError, match="B1"):
        simulate_scenario_hourly(
            tmy_df=tmy,
            location_meta=_toras_location_meta(),
            az_compass_grid=az_grid,
            horizon_deg_grid=h_grid,
            layout=bad_layout,
            sim_cfg=sim_cfg,
        )


# ---------------------------------------------------------------------------
# 7. Integración 100 % offline sobre datos reales de Torás (RF-031)
# ---------------------------------------------------------------------------


@pytest.mark.rf("RF-031")
def test_run_phase3_hourly_simulations_real_toras_csvs() -> None:
    """Ejecuta la simulación real 8.760 h para B2_FIXED y B2_TRACKER y valida ambos CSV en disco."""
    csv_paths = run_phase3_hourly_simulations(REPO_ROOT)

    assert set(csv_paths.keys()) == {"B2_FIXED", "B2_TRACKER"}
    fixed_path = REPO_ROOT / "data" / "processed" / "phase3_hourly_b2_fixed.csv"
    tracker_path = REPO_ROOT / "data" / "processed" / "phase3_hourly_b2_tracker.csv"
    assert csv_paths["B2_FIXED"] == fixed_path
    assert csv_paths["B2_TRACKER"] == tracker_path
    assert fixed_path.is_file()
    assert tracker_path.is_file()

    loaded = inputs_loader.load_phase3_inputs(REPO_ROOT)
    df_fixed = pd.read_csv(fixed_path)
    df_tracker = pd.read_csv(tracker_path)

    for layout_id, df in (("B2_FIXED", df_fixed), ("B2_TRACKER", df_tracker)):
        layout = loaded.layouts_b2[layout_id]

        # 8.760 filas y exactamente 34 columnas de plan.md §3.1
        assert len(df) == 8760
        assert tuple(df.columns) == EXPECTED_34_COLUMNS
        assert not df.isna().any().any()

        # Cero infinitos en todas las columnas numéricas
        num_df = df.select_dtypes(include=[np.number])
        assert np.all(np.isfinite(num_df.to_numpy(dtype=float)))

        # Extremos temporales exactos en año 2019 UTC
        assert df["timestamp_utc"].iloc[0] == "2019-01-01T00:00:00+00:00"
        assert df["timestamp_utc"].iloc[-1] == "2019-12-31T23:00:00+00:00"

        # Potencia estrictamente nula por la noche (apparent_zenith_deg >= 90°)
        night = df["apparent_zenith_deg"] >= 90.0
        assert night.sum() > 3500
        assert (df.loc[night, "p_ac_net_kw"] == 0.0).all()
        assert (df.loc[night, "poa_global_w_m2"] == 0.0).all()

        # Límite del inversor y conservación del recorte por clipping
        assert (df["p_ac_after_clipping_kw"] <= layout.power_kwac + 1e-6).all()
        assert (df["p_clipping_loss_kw"] >= -1e-9).all()
        np.testing.assert_allclose(
            df["p_clipping_loss_kw"],
            df["p_ac_unclipped_kw"] - df["p_ac_after_clipping_kw"],
            atol=1e-6,
        )

        # Saneamiento por componentes Perez
        np.testing.assert_allclose(
            df["poa_global_w_m2"],
            df["poa_direct_w_m2"] + df["poa_diffuse_w_m2"],
            atol=1e-6,
        )
        assert (df["poa_unshaded_w_m2"] >= df["poa_global_w_m2"] - 1e-6).all()

    # Geometría específica de fija vs. seguidor
    assert (df_fixed["tracker_theta_deg"] == 0.0).all()
    assert (df_fixed["surface_tilt_deg"] == 28.0).all()
    assert (df_tracker["tracker_theta_deg"] >= -55.0 - 1e-9).all()
    assert (df_tracker["tracker_theta_deg"] <= 55.0 + 1e-9).all()
    assert df_tracker["tracker_theta_deg"].abs().max() > 40.0

    # Coherencia energética en Torás: B2_TRACKER produce más energía anual neta y mayor rendimiento específico
    e_fixed_kwh = float(df_fixed["p_ac_net_kw"].sum())
    e_tracker_kwh = float(df_tracker["p_ac_net_kw"].sum())
    yield_fixed = e_fixed_kwh / loaded.layouts_b2["B2_FIXED"].power_kwp
    yield_tracker = e_tracker_kwh / loaded.layouts_b2["B2_TRACKER"].power_kwp

    assert e_tracker_kwh > e_fixed_kwh
    assert yield_tracker > yield_fixed
    assert 1400.0 < yield_fixed < 2100.0
    assert 1700.0 < yield_tracker < 2400.0
