"""Motor de simulación física horaria (8.760 h) con pvlib 0.16.1 y exportación CSV (RF-031).

Ejecuta la cadena física completa en modo 100 % offline para los dos escenarios aprobados
(`B2_FIXED` y `B2_TRACKER`), rechazando explícitamente cualquier layout del escenario descartado `B1`.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pvlib

from fv_dani.schemas import LayoutScenarioResult
from fv_dani.simulation.inputs_loader import (
    adjust_wind_speed_height,
    interpolate_horizon_elevation_deg,
    load_phase3_inputs,
)


HOURLY_CSV_COLUMNS: tuple[str, ...] = (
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

HOURLY_CSV_REL_PATHS: dict[str, str] = {
    "B2_FIXED": "data/processed/phase3_hourly_b2_fixed.csv",
    "B2_TRACKER": "data/processed/phase3_hourly_b2_tracker.csv",
}

_APPROVED_LAYOUT_IDS: frozenset[str] = frozenset({"B2_FIXED", "B2_TRACKER"})

_REQUIRED_TMY_COLUMNS: tuple[str, ...] = (
    "ghi_w_m2",
    "dni_raw_w_m2",
    "dhi_w_m2",
    "temp_air_c",
    "wind_speed_10m_m_s",
    "pressure_pa",
)


def _validate_approved_b2_layout(layout: LayoutScenarioResult) -> None:
    """Valida que el layout pertenece exclusivamente a B2_FIXED o B2_TRACKER y rechaza B1."""
    if layout.layout_id.upper().startswith("B1") or layout.envelope_scenario.upper() == "B1":
        raise ValueError(
            f"Escenario B1 descartado por decisión vigente del usuario: "
            f"el layout '{layout.layout_id}' (envelope='{layout.envelope_scenario}') está prohibido en Fase 3."
        )
    if layout.layout_id not in _APPROVED_LAYOUT_IDS or layout.envelope_scenario != "B2":
        raise ValueError(
            f"Layout '{layout.layout_id}' (envelope='{layout.envelope_scenario}') no aprobado para Fase 3. "
            "Únicamente se permiten B2_FIXED y B2_TRACKER."
        )
    if layout.power_kwp <= 0.0 or layout.power_kwac <= 0.0:
        raise ValueError(
            f"Layout '{layout.layout_id}' con potencia inválida: "
            f"power_kwp={layout.power_kwp}, power_kwac={layout.power_kwac}."
        )


def _resolve_solar_time_offset_h(location_meta: dict[str, Any], sim_cfg: dict[str, Any]) -> float:
    """Resuelve el desfase temporal solar (horas) para evaluar la posición solar."""
    offset_mode = str(sim_cfg.get("solar_time_offset_mode", "tmy_irradiance_offset"))
    fallback_offset_h = float(sim_cfg.get("fallback_time_offset_hours", 0.5))
    raw_offset = location_meta.get("irradiance_time_offset_h")

    if offset_mode == "tmy_irradiance_offset" and raw_offset is not None:
        return float(raw_offset)
    return fallback_offset_h


def simulate_scenario_hourly(
    tmy_df: pd.DataFrame,
    location_meta: dict[str, Any],
    az_compass_grid: np.ndarray,
    horizon_deg_grid: np.ndarray,
    layout: LayoutScenarioResult,
    sim_cfg: dict[str, Any],
) -> pd.DataFrame:
    """Ejecuta la cadena física horaria completa con pvlib 0.16.1 para B2_FIXED o B2_TRACKER.

    Parameters
    ----------
    tmy_df:
        DataFrame horario con índice ``DatetimeIndex`` UTC y columnas normalizadas de ``inputs_loader``.
    location_meta:
        Metadatos geográficos (`latitude_deg`, `longitude_deg`, `elevation_m`, `irradiance_time_offset_h`).
    az_compass_grid, horizon_deg_grid:
        Malla cíclica `[0°, 360°]` de horizonte DEM en convención brújula (`0° = Norte, 180° = Sur`).
    layout:
        Layout aprobado de Fase 2 (`B2_FIXED` o `B2_TRACKER`). Rechaza explícitamente `B1`.
    sim_cfg:
        Bloque ``simulation_phase3`` de ``config/project_params.yaml``.

    Returns
    -------
    pd.DataFrame
        Serie horaria completa con las 34 columnas exactas de ``HOURLY_CSV_COLUMNS`` y cero ``NaN``/``inf``.
    """
    _validate_approved_b2_layout(layout)

    if not isinstance(tmy_df.index, pd.DatetimeIndex) or tmy_df.index.tz is None:
        raise ValueError("tmy_df debe tener un DatetimeIndex con zona horaria UTC.")
    if len(tmy_df) == 0:
        raise ValueError("tmy_df no puede estar vacío.")

    missing_cols = [col for col in _REQUIRED_TMY_COLUMNS if col not in tmy_df.columns]
    if missing_cols:
        raise ValueError(f"Faltan columnas meteorológicas obligatorias en tmy_df: {missing_cols}.")

    idx = tmy_df.index.tz_convert("UTC")
    meteo = tmy_df.copy()
    meteo.index = idx

    # 1. Posición solar evaluada en timestamp_utc + irradiance_time_offset_h
    solar_time_offset_h = _resolve_solar_time_offset_h(location_meta, sim_cfg)
    solar_times = idx + pd.to_timedelta(solar_time_offset_h, unit="h")

    solpos = pvlib.solarposition.get_solarposition(
        time=solar_times,
        latitude=float(location_meta["latitude_deg"]),
        longitude=float(location_meta["longitude_deg"]),
        altitude=float(location_meta["elevation_m"]),
        pressure=meteo["pressure_pa"].to_numpy(dtype=float),
        temperature=meteo["temp_air_c"].to_numpy(dtype=float),
        method=str(sim_cfg["solar_position_method"]),
    )
    solpos.index = idx

    # 2. Máscara de horizonte topográfico DEM (anula DNI bajo horizonte manteniendo DHI)
    horizon_height_deg = pd.Series(
        interpolate_horizon_elevation_deg(solpos["azimuth"], az_compass_grid, horizon_deg_grid),
        index=idx,
        dtype=float,
    )
    is_day = (solpos["apparent_elevation"] > 0.0) & (solpos["apparent_zenith"] < 90.0)
    horizon_shaded = is_day & (solpos["apparent_elevation"] < horizon_height_deg)

    dni_raw_arr = meteo["dni_raw_w_m2"].to_numpy(dtype=float)
    ghi_raw_arr = meteo["ghi_w_m2"].to_numpy(dtype=float)
    dhi_raw_arr = meteo["dhi_w_m2"].to_numpy(dtype=float)

    dni_effective = pd.Series(
        np.where(is_day & (~horizon_shaded), dni_raw_arr, 0.0),
        index=idx,
        dtype=float,
    )
    ghi_effective = pd.Series(
        np.where(horizon_shaded, dhi_raw_arr, np.where(is_day, ghi_raw_arr, 0.0)),
        index=idx,
        dtype=float,
    )

    # 3. Orientación fija (28°, 180°) o seguimiento horizontal 1 eje N-S con backtracking
    if layout.structure_type == "FIXED_SOUTH_2V":
        surface_tilt = pd.Series(float(layout.tilt_deg), index=idx, dtype=float)
        surface_azimuth = pd.Series(float(layout.azimuth_deg), index=idx, dtype=float)
        tracker_theta = pd.Series(0.0, index=idx, dtype=float)
        aoi_raw = pvlib.irradiance.aoi(
            surface_tilt,
            surface_azimuth,
            solpos["apparent_zenith"],
            solpos["azimuth"],
        )
        aoi_deg = (
            pd.Series(aoi_raw, index=idx, dtype=float)
            .replace([np.inf, -np.inf], np.nan)
            .where(is_day, 90.0)
            .fillna(90.0)
            .clip(0.0, 180.0)
        )
    elif layout.structure_type == "TRACKER_1AX_NS_1V":
        if layout.tracker_max_tilt_deg is None or layout.tracker_max_tilt_deg <= 0.0:
            raise ValueError(
                f"El layout seguidor '{layout.layout_id}' requiere tracker_max_tilt_deg > 0; "
                f"recibido {layout.tracker_max_tilt_deg!r}."
            )
        max_angle = float(layout.tracker_max_tilt_deg)
        trk = pvlib.tracking.singleaxis(
            apparent_zenith=solpos["apparent_zenith"],
            solar_azimuth=solpos["azimuth"],
            axis_tilt=float(layout.tilt_deg),
            axis_azimuth=float(layout.azimuth_deg),
            max_angle=max_angle,
            backtrack=True,
            gcr=float(layout.gcr),
        )
        tracker_theta = (
            pd.Series(trk["tracker_theta"], index=idx, dtype=float)
            .replace([np.inf, -np.inf], np.nan)
            .where(is_day, 0.0)
            .fillna(0.0)
            .clip(-max_angle, max_angle)
        )
        surface_tilt = (
            pd.Series(trk["surface_tilt"], index=idx, dtype=float)
            .replace([np.inf, -np.inf], np.nan)
            .where(is_day, 0.0)
            .fillna(0.0)
            .clip(0.0, 90.0)
        )
        surface_azimuth = (
            pd.Series(trk["surface_azimuth"], index=idx, dtype=float)
            .replace([np.inf, -np.inf], np.nan)
            .where(is_day, float(layout.azimuth_deg))
            .fillna(float(layout.azimuth_deg))
        )
        aoi_deg = (
            pd.Series(trk["aoi"], index=idx, dtype=float)
            .replace([np.inf, -np.inf], np.nan)
            .where(is_day, 90.0)
            .fillna(90.0)
            .clip(0.0, 180.0)
        )
    else:
        raise ValueError(f"Tipo de estructura no soportado en Fase 3: '{layout.structure_type}'.")

    # 4. Irradiancia extraterrestre, masa de aire relativa y transposición Perez
    dni_extra = pd.Series(
        np.asarray(pvlib.irradiance.get_extra_radiation(solar_times.day_of_year), dtype=float),
        index=idx,
    )
    airmass_rel = pvlib.atmosphere.get_relative_airmass(
        solpos["apparent_zenith"],
        model="kastenyoung1989",
    )

    albedo = float(sim_cfg["albedo"])
    transposition_model = str(sim_cfg["transposition_model"])

    poa_unshaded = pvlib.irradiance.get_total_irradiance(
        surface_tilt=surface_tilt,
        surface_azimuth=surface_azimuth,
        solar_zenith=solpos["apparent_zenith"],
        solar_azimuth=solpos["azimuth"],
        dni=meteo["dni_raw_w_m2"],
        ghi=meteo["ghi_w_m2"],
        dhi=meteo["dhi_w_m2"],
        dni_extra=dni_extra,
        airmass=airmass_rel,
        albedo=albedo,
        model=transposition_model,
    )
    poa = pvlib.irradiance.get_total_irradiance(
        surface_tilt=surface_tilt,
        surface_azimuth=surface_azimuth,
        solar_zenith=solpos["apparent_zenith"],
        solar_azimuth=solpos["azimuth"],
        dni=dni_effective,
        ghi=ghi_effective,
        dhi=meteo["dhi_w_m2"],
        dni_extra=dni_extra,
        airmass=airmass_rel,
        albedo=albedo,
        model=transposition_model,
    )

    # Saneamiento coherente por componentes: poa_global == poa_direct + poa_diffuse
    poa_direct = (
        pd.Series(poa["poa_direct"], index=idx, dtype=float)
        .replace([np.inf, -np.inf], np.nan)
        .where(is_day, 0.0)
        .fillna(0.0)
        .clip(lower=0.0)
    )
    poa_diffuse = (
        pd.Series(poa["poa_diffuse"], index=idx, dtype=float)
        .replace([np.inf, -np.inf], np.nan)
        .where(is_day, 0.0)
        .fillna(0.0)
        .clip(lower=0.0)
    )
    poa_global = poa_direct + poa_diffuse

    poa_unshaded_direct = (
        pd.Series(poa_unshaded["poa_direct"], index=idx, dtype=float)
        .replace([np.inf, -np.inf], np.nan)
        .where(is_day, 0.0)
        .fillna(0.0)
        .clip(lower=0.0)
    )
    poa_unshaded_diffuse = (
        pd.Series(poa_unshaded["poa_diffuse"], index=idx, dtype=float)
        .replace([np.inf, -np.inf], np.nan)
        .where(is_day, 0.0)
        .fillna(0.0)
        .clip(lower=0.0)
    )
    poa_unshaded_w_m2 = pd.Series(
        np.maximum(poa_unshaded_direct + poa_unshaded_diffuse, poa_global),
        index=idx,
        dtype=float,
    )

    # 5. Pérdidas ópticas IAM físico y suciedad superficial (soiling)
    losses = sim_cfg["losses_pct"]
    iam_beam_raw = pvlib.iam.physical(
        aoi_deg,
        n=float(sim_cfg["iam_physical_n"]),
        K=float(sim_cfg["iam_physical_k"]),
        L=float(sim_cfg["iam_physical_l"]),
        n_ar=float(sim_cfg["iam_physical_n_ar"]),
    )
    iam_beam = (
        pd.Series(iam_beam_raw, index=idx, dtype=float)
        .replace([np.inf, -np.inf], np.nan)
        .where(is_day, 0.0)
        .fillna(0.0)
        .clip(0.0, 1.0)
    )
    poa_after_iam = poa_direct * iam_beam + poa_diffuse * float(sim_cfg["iam_diffuse_factor"])
    poa_effective = poa_after_iam * (1.0 - float(losses["soiling_pct"]) / 100.0)

    # 6. Ajuste de viento 10 m -> 2 m y temperatura de célula (pvsyst_cell)
    wind_2m = adjust_wind_speed_height(
        meteo["wind_speed_10m_m_s"],
        z_ref_m=float(sim_cfg["wind_ref_height_m"]),
        z_target_m=float(sim_cfg["wind_module_height_m"]),
        shear_exponent=float(sim_cfg["wind_shear_exponent"]),
    )
    temp_cell_c = pd.Series(
        pvlib.temperature.pvsyst_cell(
            poa_global=poa_effective,
            temp_air=meteo["temp_air_c"],
            wind_speed=wind_2m,
            u_c=float(sim_cfg["pvsyst_u_c"]),
            u_v=float(sim_cfg["pvsyst_u_v"]),
            module_efficiency=float(sim_cfg["module_efficiency_stc"]),
            alpha_absorption=float(sim_cfg["alpha_absorption"]),
        ),
        index=idx,
        dtype=float,
    )

    # 7. Cadena eléctrica DC -> Inversor (+ clipping en power_kwac) -> AC neta
    p_after_soiling_kw = float(layout.power_kwp) * (poa_effective / 1000.0)
    thermal_factor = 1.0 + float(sim_cfg["gamma_pdc_per_c"]) * (temp_cell_c - 25.0)
    p_dc_after_temp_kw = np.maximum(0.0, p_after_soiling_kw * thermal_factor)
    p_dc_after_lid_kw = p_dc_after_temp_kw * (1.0 - float(losses["lid_pct"]) / 100.0)
    p_dc_after_mismatch_kw = p_dc_after_lid_kw * (1.0 - float(losses["mismatch_pct"]) / 100.0)
    p_dc_net_kw = p_dc_after_mismatch_kw * (1.0 - float(losses["dc_wiring_pct"]) / 100.0)

    p_ac_unclipped_kw = p_dc_net_kw * (float(losses["inverter_efficiency_pct"]) / 100.0)
    p_ac_after_clipping_kw = np.minimum(p_ac_unclipped_kw, float(layout.power_kwac))
    p_clipping_loss_kw = p_ac_unclipped_kw - p_ac_after_clipping_kw

    p_ac_after_wiring_kw = p_ac_after_clipping_kw * (1.0 - float(losses["ac_wiring_pct"]) / 100.0)
    p_ac_after_trafo_kw = p_ac_after_wiring_kw * (1.0 - float(losses["transformer_loss_pct"]) / 100.0)
    p_ac_net_kw = p_ac_after_trafo_kw * (1.0 - float(losses["availability_loss_pct"]) / 100.0)

    result = pd.DataFrame(
        {
            "timestamp_utc": idx.strftime("%Y-%m-%dT%H:%M:%S+00:00"),
            "month": idx.month.astype(np.int64),
            "hour_utc": idx.hour.astype(np.int64),
            "ghi_w_m2": meteo["ghi_w_m2"].to_numpy(dtype=float),
            "dni_raw_w_m2": meteo["dni_raw_w_m2"].to_numpy(dtype=float),
            "dni_effective_w_m2": dni_effective.to_numpy(dtype=float),
            "dhi_w_m2": meteo["dhi_w_m2"].to_numpy(dtype=float),
            "temp_air_c": meteo["temp_air_c"].to_numpy(dtype=float),
            "wind_speed_10m_m_s": meteo["wind_speed_10m_m_s"].to_numpy(dtype=float),
            "wind_speed_2m_m_s": wind_2m.to_numpy(dtype=float),
            "pressure_pa": meteo["pressure_pa"].to_numpy(dtype=float),
            "apparent_zenith_deg": solpos["apparent_zenith"].to_numpy(dtype=float),
            "apparent_elevation_deg": solpos["apparent_elevation"].to_numpy(dtype=float),
            "solar_azimuth_deg": solpos["azimuth"].to_numpy(dtype=float),
            "horizon_height_deg": horizon_height_deg.to_numpy(dtype=float),
            "horizon_shaded": horizon_shaded.to_numpy(dtype=bool),
            "surface_tilt_deg": surface_tilt.to_numpy(dtype=float),
            "surface_azimuth_deg": surface_azimuth.to_numpy(dtype=float),
            "tracker_theta_deg": tracker_theta.to_numpy(dtype=float),
            "aoi_deg": aoi_deg.to_numpy(dtype=float),
            "poa_unshaded_w_m2": poa_unshaded_w_m2.to_numpy(dtype=float),
            "poa_global_w_m2": poa_global.to_numpy(dtype=float),
            "poa_direct_w_m2": poa_direct.to_numpy(dtype=float),
            "poa_diffuse_w_m2": poa_diffuse.to_numpy(dtype=float),
            "poa_after_iam_w_m2": poa_after_iam.to_numpy(dtype=float),
            "poa_effective_w_m2": poa_effective.to_numpy(dtype=float),
            "iam_beam_factor": iam_beam.to_numpy(dtype=float),
            "temp_cell_c": temp_cell_c.to_numpy(dtype=float),
            "p_dc_after_temp_kw": p_dc_after_temp_kw.to_numpy(dtype=float),
            "p_dc_net_kw": p_dc_net_kw.to_numpy(dtype=float),
            "p_ac_unclipped_kw": p_ac_unclipped_kw.to_numpy(dtype=float),
            "p_ac_after_clipping_kw": p_ac_after_clipping_kw.to_numpy(dtype=float),
            "p_clipping_loss_kw": p_clipping_loss_kw.to_numpy(dtype=float),
            "p_ac_net_kw": p_ac_net_kw.to_numpy(dtype=float),
        },
        columns=HOURLY_CSV_COLUMNS,
    )

    if result.isna().any().any():
        bad_cols = [c for c in result.columns if result[c].isna().any()]
        raise ValueError(f"Se detectaron valores NaN tras simular '{layout.layout_id}': {bad_cols}.")

    numeric_vals = result.select_dtypes(include=[np.number]).to_numpy(dtype=float)
    if not np.all(np.isfinite(numeric_vals)):
        raise ValueError(f"Se detectaron valores infinitos tras simular '{layout.layout_id}'.")

    return result


def run_phase3_hourly_simulations(repo_root: Path) -> dict[str, Path]:
    """Ejecuta las simulaciones horarias 8.760 h para B2_FIXED y B2_TRACKER y exporta ambos CSV."""
    root = Path(repo_root)
    loaded = load_phase3_inputs(root)

    output_paths: dict[str, Path] = {}
    for layout_id in ("B2_FIXED", "B2_TRACKER"):
        layout = loaded.layouts_b2[layout_id]
        hourly_df = simulate_scenario_hourly(
            tmy_df=loaded.tmy_df,
            location_meta=loaded.location_meta,
            az_compass_grid=loaded.az_compass_grid,
            horizon_deg_grid=loaded.horizon_deg_grid,
            layout=layout,
            sim_cfg=loaded.sim_cfg,
        )
        if len(hourly_df) != 8760:
            raise ValueError(
                f"La serie simulada para '{layout_id}' tiene {len(hourly_df)} filas (esperadas 8760)."
            )

        out_path = root / HOURLY_CSV_REL_PATHS[layout_id]
        out_path.parent.mkdir(parents=True, exist_ok=True)
        hourly_df.to_csv(out_path, index=False, encoding="utf-8")
        output_paths[layout_id] = out_path

    return output_paths


if __name__ == "__main__":
    _repo = Path(__file__).resolve().parents[3]
    _paths = run_phase3_hourly_simulations(_repo)
    for _lid, _p in _paths.items():
        print(f"{_lid}: {_p}")
