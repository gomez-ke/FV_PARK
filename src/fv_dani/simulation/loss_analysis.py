"""Árbol de pérdidas (12 etapas), PR IEC 61724-1, degradación 30 años y comparativa B2 (RF-032).

Orquesta además `run_phase3_analytics(repo_root)` en modo 100 % offline sobre los CSV horarios
de `T3.3` (`phase3_hourly_b2_fixed.csv`, `phase3_hourly_b2_tracker.csv`), los layouts `B2` de
`phase2_layout_comparison.json` y el recurso solar `phase2_pvgis_resource.json`, generando el
contrato intermedio `data/processed/phase3_analytics_b2.json` (`Phase3AnalyticsIntermediate`).
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from fv_dani.schemas import (
    ExceedanceAnalysisResult,
    FixedVsTrackerComparison,
    LayoutScenarioResult,
    LossTreeResult,
    LossWaterfallStep,
    MonthlySimulationEntry,
    Phase3AnalyticsIntermediate,
    PvgisSolarResourceResult,
    ScenarioSimulationSummary,
)
from fv_dani.simulation.inputs_loader import load_phase3_inputs
from fv_dani.simulation.pvlib_engine import HOURLY_CSV_REL_PATHS
from fv_dani.simulation.uncertainty import (
    compute_exceedance_analysis,
    resolve_interannual_uncertainty,
)


EXPECTED_WATERFALL_STAGE_IDS: tuple[str, ...] = (
    "horizon_dem",
    "iam_optical",
    "soiling",
    "temperature",
    "lid",
    "mismatch",
    "dc_wiring",
    "inverter_efficiency",
    "inverter_clipping",
    "ac_wiring",
    "transformer",
    "availability",
)

_WATERFALL_STAGE_LABELS: dict[str, str] = {
    "horizon_dem": "Sombreado por horizonte topográfico DEM",
    "iam_optical": "Pérdidas ópticas por ángulo de incidencia (IAM)",
    "soiling": "Pérdidas por suciedad superficial (soiling)",
    "temperature": "Efecto térmico de temperatura de célula (γ_pdc)",
    "lid": "Degradación inducida por la luz inicial (LID)",
    "mismatch": "Desajuste eléctrico entre módulos/strings (mismatch)",
    "dc_wiring": "Pérdidas óhmicas en cableado DC",
    "inverter_efficiency": "Eficiencia de conversión del inversor DC/AC",
    "inverter_clipping": "Recorte de potencia por saturación del inversor (clipping AC)",
    "ac_wiring": "Pérdidas óhmicas en cableado AC",
    "transformer": "Pérdidas en centro de transformación BT/MT",
    "availability": "Indisponibilidad técnica y mantenimiento",
}

_REQUIRED_LOSS_TREE_COLUMNS: tuple[str, ...] = (
    "poa_unshaded_w_m2",
    "poa_global_w_m2",
    "poa_after_iam_w_m2",
    "poa_effective_w_m2",
    "p_dc_after_temp_kw",
    "p_dc_net_kw",
    "p_ac_unclipped_kw",
    "p_ac_after_clipping_kw",
    "p_ac_net_kw",
)

_REQUIRED_MONTHLY_COLUMNS: tuple[str, ...] = (
    "month",
    "poa_global_w_m2",
    "p_ac_net_kw",
    "p_clipping_loss_kw",
    "temp_cell_c",
)

_REQUIRED_SUMMARY_COLUMNS: tuple[str, ...] = (
    "timestamp_utc",
    "month",
    "dni_raw_w_m2",
    "horizon_shaded",
    "poa_unshaded_w_m2",
    "poa_global_w_m2",
    "poa_after_iam_w_m2",
    "poa_effective_w_m2",
    "temp_cell_c",
    "p_dc_after_temp_kw",
    "p_dc_net_kw",
    "p_ac_unclipped_kw",
    "p_ac_after_clipping_kw",
    "p_clipping_loss_kw",
    "p_ac_net_kw",
)

_REQUIRED_LOSS_CFG_KEYS: tuple[str, ...] = (
    "lid_pct",
    "mismatch_pct",
    "ac_wiring_pct",
    "transformer_loss_pct",
)

_CLIPPING_HOUR_THRESHOLD_KW: float = 1e-6
_ANNUAL_HOURS: float = 8760.0

PVGIS_RESOURCE_REL_PATH = "data/processed/phase2_pvgis_resource.json"
ANALYTICS_OUTPUT_REL_PATH = "data/processed/phase3_analytics_b2.json"


def _validate_columns(hourly_df: pd.DataFrame, required_cols: tuple[str, ...], context: str) -> None:
    """Valida que hourly_df no esté vacío y contenga todas las columnas requeridas."""
    if not isinstance(hourly_df, pd.DataFrame) or len(hourly_df) == 0:
        raise ValueError(f"hourly_df debe ser un DataFrame no vacío en {context}.")
    missing = [col for col in required_cols if col not in hourly_df.columns]
    if missing:
        raise ValueError(f"Faltan columnas obligatorias en hourly_df ({context}): {missing}.")


def _safe_non_negative(value: float) -> float:
    """Normaliza -0.0 a 0.0 y garantiza finitud y no negatividad."""
    val = float(value)
    if not math.isfinite(val):
        raise ValueError(f"Valor no finito detectado durante cálculo energético: {val!r}.")
    if val < 0.0 and val > -1e-9:
        return 0.0
    if val < 0.0:
        raise ValueError(f"Energía negativa inesperada en el árbol de pérdidas: {val}.")
    return 0.0 if val == 0.0 else val


def _validate_pct(value: Any, key: str) -> float:
    """Valida un porcentaje de pérdida en [0.0, 100.0]."""
    if value is None or isinstance(value, bool):
        raise ValueError(f"Valor inválido para '{key}': {value!r}.")
    val = float(value)
    if not math.isfinite(val) or val < 0.0 or val > 100.0:
        raise ValueError(f"Porcentaje fuera de rango [0, 100] en '{key}': {val}.")
    return val


def _pct_delta(new_val: float, base_val: float) -> float:
    """Calcula ((new_val - base_val) / base_val) * 100 con guarda segura para base_val == 0."""
    if base_val == 0.0:
        return 0.0
    return ((new_val - base_val) / base_val) * 100.0


def compute_degradation_factors(lifetime_years: int, annual_degradation_pct: float) -> list[float]:
    """Calcula la curva de factores de retención por degradación anual compuesta f(y) = (1 - d/100)^(y-1)."""
    if isinstance(lifetime_years, bool) or not isinstance(lifetime_years, int) or lifetime_years < 1:
        raise ValueError(f"lifetime_years debe ser un entero >= 1; recibido {lifetime_years!r}.")
    if isinstance(annual_degradation_pct, bool):
        raise ValueError(f"annual_degradation_pct inválido: {annual_degradation_pct!r}.")
    d_pct = float(annual_degradation_pct)
    if not math.isfinite(d_pct) or d_pct < 0.0 or d_pct >= 100.0:
        raise ValueError(
            f"annual_degradation_pct debe estar en [0.0, 100.0); recibido {annual_degradation_pct!r}."
        )
    retention = 1.0 - (d_pct / 100.0)
    return [1.0 if y == 1 else float(retention ** (y - 1)) for y in range(1, lifetime_years + 1)]


def compute_loss_tree(
    hourly_df: pd.DataFrame,
    layout: LayoutScenarioResult,
    losses_cfg: dict[str, Any],
) -> LossTreeResult:
    """Construye el árbol completo de 12 etapas telescópicas de pérdidas y el PR IEC 61724-1 (RF-032)."""
    _validate_columns(hourly_df, _REQUIRED_LOSS_TREE_COLUMNS, "compute_loss_tree")
    if layout.power_kwp <= 0.0:
        raise ValueError(f"layout.power_kwp debe ser > 0.0; recibido {layout.power_kwp}.")
    if not isinstance(losses_cfg, dict):
        raise ValueError("losses_cfg debe ser un diccionario válido.")
    missing_cfg = [k for k in _REQUIRED_LOSS_CFG_KEYS if k not in losses_cfg]
    if missing_cfg:
        raise ValueError(f"Faltan claves obligatorias en losses_cfg: {missing_cfg}.")

    power_kwp = float(layout.power_kwp)
    lid_pct = _validate_pct(losses_cfg["lid_pct"], "lid_pct")
    mismatch_pct = _validate_pct(losses_cfg["mismatch_pct"], "mismatch_pct")
    ac_wiring_pct = _validate_pct(losses_cfg["ac_wiring_pct"], "ac_wiring_pct")
    trafo_pct = _validate_pct(losses_cfg["transformer_loss_pct"], "transformer_loss_pct")

    # Energías secuenciales en kWh (Δt = 1 h) preservando precisión completa float64
    e_poa_unshaded = _safe_non_negative(power_kwp * float(hourly_df["poa_unshaded_w_m2"].sum()) / 1000.0)
    e_poa_nom = _safe_non_negative(power_kwp * float(hourly_df["poa_global_w_m2"].sum()) / 1000.0)
    e_after_iam = _safe_non_negative(power_kwp * float(hourly_df["poa_after_iam_w_m2"].sum()) / 1000.0)
    e_after_soiling = _safe_non_negative(power_kwp * float(hourly_df["poa_effective_w_m2"].sum()) / 1000.0)
    e_after_temp = _safe_non_negative(float(hourly_df["p_dc_after_temp_kw"].sum()))
    e_after_lid = _safe_non_negative(e_after_temp * (1.0 - lid_pct / 100.0))
    e_after_mismatch = _safe_non_negative(e_after_lid * (1.0 - mismatch_pct / 100.0))
    e_dc_net = _safe_non_negative(float(hourly_df["p_dc_net_kw"].sum()))
    e_ac_unclipped = _safe_non_negative(float(hourly_df["p_ac_unclipped_kw"].sum()))
    e_ac_clipped = _safe_non_negative(float(hourly_df["p_ac_after_clipping_kw"].sum()))
    e_ac_wired = _safe_non_negative(e_ac_clipped * (1.0 - ac_wiring_pct / 100.0))
    e_ac_trafo = _safe_non_negative(e_ac_wired * (1.0 - trafo_pct / 100.0))
    e_ac_net = _safe_non_negative(float(hourly_df["p_ac_net_kw"].sum()))

    stage_transitions: list[tuple[str, float, float]] = [
        ("horizon_dem", e_poa_unshaded, e_poa_nom),
        ("iam_optical", e_poa_nom, e_after_iam),
        ("soiling", e_after_iam, e_after_soiling),
        ("temperature", e_after_soiling, e_after_temp),
        ("lid", e_after_temp, e_after_lid),
        ("mismatch", e_after_lid, e_after_mismatch),
        ("dc_wiring", e_after_mismatch, e_dc_net),
        ("inverter_efficiency", e_dc_net, e_ac_unclipped),
        ("inverter_clipping", e_ac_unclipped, e_ac_clipped),
        ("ac_wiring", e_ac_clipped, e_ac_wired),
        ("transformer", e_ac_wired, e_ac_trafo),
        ("availability", e_ac_trafo, e_ac_net),
    ]

    steps: list[LossWaterfallStep] = []
    for stage_id, e_in, e_out in stage_transitions:
        loss_kwh = e_in - e_out
        if loss_kwh == 0.0:
            loss_kwh = 0.0
        loss_pct_prev = 0.0 if e_in == 0.0 else (loss_kwh / e_in) * 100.0
        loss_pct_nom = 0.0 if e_poa_nom == 0.0 else (loss_kwh / e_poa_nom) * 100.0
        steps.append(
            LossWaterfallStep(
                stage_id=stage_id,
                stage_label=_WATERFALL_STAGE_LABELS[stage_id],
                energy_in_kwh=e_in,
                loss_kwh=loss_kwh,
                loss_pct_of_prev=loss_pct_prev,
                loss_pct_of_nominal=loss_pct_nom,
                energy_out_kwh=e_out,
            )
        )

    total_loss_from_nominal_kwh = e_poa_nom - e_ac_net
    if total_loss_from_nominal_kwh == 0.0:
        total_loss_from_nominal_kwh = 0.0
    total_loss_from_nominal_pct = (
        0.0 if e_poa_nom == 0.0 else (total_loss_from_nominal_kwh / e_poa_nom) * 100.0
    )
    performance_ratio_pct = 0.0 if e_poa_nom == 0.0 else (e_ac_net / e_poa_nom) * 100.0

    return LossTreeResult(
        poa_unshaded_energy_kwh=e_poa_unshaded,
        poa_nominal_energy_kwh=e_poa_nom,
        annual_energy_net_kwh=e_ac_net,
        total_loss_from_nominal_kwh=total_loss_from_nominal_kwh,
        total_loss_from_nominal_pct=total_loss_from_nominal_pct,
        performance_ratio_pct=performance_ratio_pct,
        steps=steps,
    )


def compute_monthly_summary(
    hourly_df: pd.DataFrame,
    layout: LayoutScenarioResult,
) -> list[MonthlySimulationEntry]:
    """Calcula el desglose mensual exacto (12 meses) con fallback térmico cuando un mes carece de POA > 0."""
    _validate_columns(hourly_df, _REQUIRED_MONTHLY_COLUMNS, "compute_monthly_summary")
    power_kwp = float(layout.power_kwp)
    if power_kwp <= 0.0:
        raise ValueError(f"layout.power_kwp debe ser > 0.0; recibido {power_kwp}.")

    global_temp_mean = float(hourly_df["temp_cell_c"].mean())
    entries: list[MonthlySimulationEntry] = []

    for month_num in range(1, 13):
        month_df = hourly_df[hourly_df["month"] == month_num]
        if len(month_df) == 0:
            entries.append(
                MonthlySimulationEntry(
                    month=month_num,
                    poa_kwh_m2=0.0,
                    energy_net_kwh=0.0,
                    energy_net_mwh=0.0,
                    specific_yield_kwh_kwp=0.0,
                    performance_ratio_pct=0.0,
                    clipping_loss_kwh=0.0,
                    mean_temp_cell_c=global_temp_mean,
                )
            )
            continue

        poa_kwh_m2 = _safe_non_negative(float(month_df["poa_global_w_m2"].sum()) / 1000.0)
        energy_net_kwh = _safe_non_negative(float(month_df["p_ac_net_kw"].sum()))
        energy_net_mwh = energy_net_kwh / 1000.0
        specific_yield = energy_net_kwh / power_kwp
        poa_nom_kwh = power_kwp * poa_kwh_m2
        pr_pct = 0.0 if poa_nom_kwh == 0.0 else (energy_net_kwh / poa_nom_kwh) * 100.0
        clipping_kwh = _safe_non_negative(float(month_df["p_clipping_loss_kw"].sum()))

        daytime_temps = month_df.loc[month_df["poa_global_w_m2"] > 0.0, "temp_cell_c"]
        if len(daytime_temps) > 0:
            mean_temp_c = float(daytime_temps.mean())
        else:
            mean_temp_c = float(month_df["temp_cell_c"].mean())

        entries.append(
            MonthlySimulationEntry(
                month=month_num,
                poa_kwh_m2=poa_kwh_m2,
                energy_net_kwh=energy_net_kwh,
                energy_net_mwh=energy_net_mwh,
                specific_yield_kwh_kwp=specific_yield,
                performance_ratio_pct=pr_pct,
                clipping_loss_kwh=clipping_kwh,
                mean_temp_cell_c=mean_temp_c,
            )
        )

    return entries


def build_scenario_simulation_summary(
    hourly_df: pd.DataFrame,
    layout: LayoutScenarioResult,
    losses_cfg: dict[str, Any],
    hourly_csv_path: str,
    exceedance: ExceedanceAnalysisResult,
) -> ScenarioSimulationSummary:
    """Consolida KPIs técnicos, árbol de pérdidas, desglose mensual y excedencia para un escenario B2."""
    _validate_columns(hourly_df, _REQUIRED_SUMMARY_COLUMNS, "build_scenario_simulation_summary")
    if layout.power_kwp <= 0.0 or layout.power_kwac <= 0.0:
        raise ValueError(
            f"Layout '{layout.layout_id}' con potencia inválida: "
            f"power_kwp={layout.power_kwp}, power_kwac={layout.power_kwac}."
        )

    loss_tree = compute_loss_tree(hourly_df, layout, losses_cfg)
    monthly = compute_monthly_summary(hourly_df, layout)

    power_kwp = float(layout.power_kwp)
    power_kwac = float(layout.power_kwac)
    annual_energy_net_kwh = loss_tree.annual_energy_net_kwh
    annual_energy_net_mwh = annual_energy_net_kwh / 1000.0
    specific_yield_kwh_kwp_yr = annual_energy_net_kwh / power_kwp
    equivalent_hours_dc_h = specific_yield_kwh_kwp_yr
    equivalent_hours_ac_h = annual_energy_net_kwh / power_kwac
    capacity_factor_dc_pct = (annual_energy_net_kwh / (power_kwp * _ANNUAL_HOURS)) * 100.0
    capacity_factor_ac_pct = (annual_energy_net_kwh / (power_kwac * _ANNUAL_HOURS)) * 100.0

    horizon_shaded_mask = hourly_df["horizon_shaded"].astype(bool) & (hourly_df["dni_raw_w_m2"] > 0.0)
    horizon_shaded_hours_with_raw_dni = int(horizon_shaded_mask.sum())

    annual_poa_unshaded_kwh_m2 = _safe_non_negative(float(hourly_df["poa_unshaded_w_m2"].sum()) / 1000.0)
    annual_poa_kwh_m2 = _safe_non_negative(float(hourly_df["poa_global_w_m2"].sum()) / 1000.0)

    clipping_series = hourly_df["p_clipping_loss_kw"].astype(float)
    clipping_hours_count = int((clipping_series > _CLIPPING_HOUR_THRESHOLD_KW).sum())
    clipping_loss_kwh = _safe_non_negative(float(clipping_series.sum()))
    ac_preclip_kwh = _safe_non_negative(float(hourly_df["p_ac_unclipped_kw"].sum()))
    clipping_loss_pct_of_ac_preclip = (
        0.0 if ac_preclip_kwh == 0.0 else (clipping_loss_kwh / ac_preclip_kwh) * 100.0
    )

    if clipping_hours_count == 0:
        peak_day_clipping_date_utc: str | None = None
    else:
        dates_utc = hourly_df["timestamp_utc"].astype(str).str.slice(0, 10)
        daily_clipping = clipping_series.groupby(dates_utc).sum()
        peak_day_clipping_date_utc = str(daily_clipping.idxmax())

    daytime_temps = hourly_df.loc[hourly_df["poa_global_w_m2"] > 0.0, "temp_cell_c"]
    if len(daytime_temps) > 0:
        mean_daytime_temp_cell_c = float(daytime_temps.mean())
    else:
        mean_daytime_temp_cell_c = float(hourly_df["temp_cell_c"].mean())
    max_temp_cell_c = float(hourly_df["temp_cell_c"].max())

    return ScenarioSimulationSummary(
        layout_id=layout.layout_id,
        envelope_scenario=layout.envelope_scenario,
        structure_type=layout.structure_type,
        n_tables=layout.n_tables,
        n_modules=layout.n_modules,
        power_kwp=power_kwp,
        power_kwac=power_kwac,
        dc_ac_ratio=float(layout.dc_ac_ratio),
        tilt_deg=float(layout.tilt_deg),
        azimuth_deg=float(layout.azimuth_deg),
        gcr=float(layout.gcr),
        tracker_max_tilt_deg=layout.tracker_max_tilt_deg,
        backtracking_enabled=(layout.structure_type == "TRACKER_1AX_NS_1V"),
        hourly_csv_path=str(hourly_csv_path),
        hours_simulated=len(hourly_df),
        horizon_shaded_hours_with_raw_dni=horizon_shaded_hours_with_raw_dni,
        annual_poa_unshaded_kwh_m2=annual_poa_unshaded_kwh_m2,
        annual_poa_kwh_m2=annual_poa_kwh_m2,
        annual_energy_net_kwh=annual_energy_net_kwh,
        annual_energy_net_mwh=annual_energy_net_mwh,
        specific_yield_kwh_kwp_yr=specific_yield_kwh_kwp_yr,
        performance_ratio_pct=loss_tree.performance_ratio_pct,
        equivalent_hours_dc_h=equivalent_hours_dc_h,
        equivalent_hours_ac_h=equivalent_hours_ac_h,
        capacity_factor_dc_pct=capacity_factor_dc_pct,
        capacity_factor_ac_pct=capacity_factor_ac_pct,
        clipping_hours_count=clipping_hours_count,
        clipping_loss_kwh=clipping_loss_kwh,
        clipping_loss_pct_of_ac_preclip=clipping_loss_pct_of_ac_preclip,
        peak_day_clipping_date_utc=peak_day_clipping_date_utc,
        mean_daytime_temp_cell_c=mean_daytime_temp_cell_c,
        max_temp_cell_c=max_temp_cell_c,
        monthly=monthly,
        loss_tree=loss_tree,
        exceedance=exceedance,
    )


def compare_fixed_vs_tracker(
    fixed: ScenarioSimulationSummary,
    tracker: ScenarioSimulationSummary,
) -> FixedVsTrackerComparison:
    """Compara cuantitativamente B2_TRACKER vs. B2_FIXED y aplica recomendación determinista por P90 Año 1."""
    if fixed.layout_id != "B2_FIXED":
        raise ValueError(f"El primer argumento debe ser 'B2_FIXED'; recibido '{fixed.layout_id}'.")
    if tracker.layout_id != "B2_TRACKER":
        raise ValueError(f"El segundo argumento debe ser 'B2_TRACKER'; recibido '{tracker.layout_id}'.")

    delta_power_kwp = tracker.power_kwp - fixed.power_kwp
    delta_power_pct = _pct_delta(tracker.power_kwp, fixed.power_kwp)

    delta_poa_kwh_m2 = tracker.annual_poa_kwh_m2 - fixed.annual_poa_kwh_m2
    poa_gain_pct = _pct_delta(tracker.annual_poa_kwh_m2, fixed.annual_poa_kwh_m2)

    delta_specific_yield = tracker.specific_yield_kwh_kwp_yr - fixed.specific_yield_kwh_kwp_yr
    specific_yield_gain_pct = _pct_delta(tracker.specific_yield_kwh_kwp_yr, fixed.specific_yield_kwh_kwp_yr)

    fixed_p50 = fixed.exceedance.year1.p50_mwh
    tracker_p50 = tracker.exceedance.year1.p50_mwh
    delta_p50 = tracker_p50 - fixed_p50
    p50_gain_pct = _pct_delta(tracker_p50, fixed_p50)

    fixed_p90 = fixed.exceedance.year1.p90_mwh
    tracker_p90 = tracker.exceedance.year1.p90_mwh
    delta_p90 = tracker_p90 - fixed_p90
    p90_gain_pct = _pct_delta(tracker_p90, fixed_p90)

    delta_pr_pct_points = tracker.performance_ratio_pct - fixed.performance_ratio_pct
    delta_lifetime_p50 = tracker.exceedance.lifetime_total_p50_mwh - fixed.exceedance.lifetime_total_p50_mwh
    delta_lifetime_p90 = tracker.exceedance.lifetime_total_p90_mwh - fixed.exceedance.lifetime_total_p90_mwh

    # Regla determinista RF-032 / RF-034: mayor P90 Año 1; empate favorece a B2_FIXED
    if tracker_p90 > fixed_p90:
        recommended_id = "B2_TRACKER"
        recommendation_note = (
            f"Se recomienda técnicamente B2_TRACKER por mayor energía anual bancable P90 Año 1 "
            f"({tracker_p90:.2f} MWh/año frente a {fixed_p90:.2f} MWh/año en B2_FIXED; "
            f"{delta_p90:+.2f} MWh/año, {p90_gain_pct:+.2f} %), manteniendo la envolvente B2 respetuosa "
            "con la mancha forestal MFE."
        )
    elif tracker_p90 == fixed_p90:
        recommended_id = "B2_FIXED"
        recommendation_note = (
            f"Empate exacto en energía anual P90 Año 1 ({fixed_p90:.2f} MWh/año): se selecciona "
            "deterministamente B2_FIXED por menor complejidad mecánica y menor riesgo de O&M."
        )
    else:
        recommended_id = "B2_FIXED"
        recommendation_note = (
            f"Se recomienda técnicamente B2_FIXED por mayor energía anual bancable P90 Año 1 "
            f"({fixed_p90:.2f} MWh/año frente a {tracker_p90:.2f} MWh/año en B2_TRACKER; "
            f"{delta_p90:+.2f} MWh/año)."
        )

    return FixedVsTrackerComparison(
        fixed_layout_id="B2_FIXED",
        tracker_layout_id="B2_TRACKER",
        delta_power_kwp=delta_power_kwp,
        delta_power_pct=delta_power_pct,
        delta_poa_kwh_m2=delta_poa_kwh_m2,
        poa_gain_pct=poa_gain_pct,
        delta_specific_yield_kwh_kwp=delta_specific_yield,
        specific_yield_gain_pct=specific_yield_gain_pct,
        delta_annual_energy_p50_mwh=delta_p50,
        annual_energy_p50_gain_pct=p50_gain_pct,
        delta_annual_energy_p90_mwh=delta_p90,
        annual_energy_p90_gain_pct=p90_gain_pct,
        delta_pr_pct_points=delta_pr_pct_points,
        delta_lifetime_30yr_p50_mwh=delta_lifetime_p50,
        delta_lifetime_30yr_p90_mwh=delta_lifetime_p90,
        recommended_technical_layout_id=recommended_id,
        recommendation_note=recommendation_note,
    )


def run_phase3_analytics(repo_root: Path) -> Phase3AnalyticsIntermediate:
    """Ejecuta el análisis de pérdidas, PR, degradación 30 años y P50/P75/P90/P99 y persiste phase3_analytics_b2.json."""
    root = Path(repo_root)
    loaded = load_phase3_inputs(root)

    pvgis_resource_path = root / PVGIS_RESOURCE_REL_PATH
    if not pvgis_resource_path.is_file():
        raise ValueError(f"No existe el recurso solar oficial de Fase 2: {pvgis_resource_path}")
    solar_resource = PvgisSolarResourceResult.model_validate(
        json.loads(pvgis_resource_path.read_text(encoding="utf-8"))
    )

    losses_cfg = loaded.sim_cfg["losses_pct"]
    uncertainty_cfg = loaded.sim_cfg["uncertainty_pct"]
    annual_degradation_pct = float(loaded.sim_cfg["annual_degradation_pct"])

    summaries_by_id: dict[str, ScenarioSimulationSummary] = {}
    for layout_id in ("B2_FIXED", "B2_TRACKER"):
        layout = loaded.layouts_b2[layout_id]
        csv_rel_path = HOURLY_CSV_REL_PATHS[layout_id]
        csv_path = root / csv_rel_path
        if not csv_path.is_file():
            raise ValueError(f"No existe la serie horaria CSV requerida para '{layout_id}': {csv_path}")

        hourly_df = pd.read_csv(csv_path)
        if len(hourly_df) != 8760:
            raise ValueError(
                f"La serie horaria '{csv_rel_path}' tiene {len(hourly_df)} filas (esperadas 8760)."
            )
        if hourly_df.isna().any().any():
            raise ValueError(f"La serie horaria '{csv_rel_path}' contiene valores NaN.")

        annual_p50_mwh = float(hourly_df["p_ac_net_kw"].sum()) / 1000.0
        source_var, sigma_inter, sigma_dni_ref, proxy_note = resolve_interannual_uncertainty(
            layout_id,
            solar_resource,
        )
        exceedance = compute_exceedance_analysis(
            annual_p50_mwh=annual_p50_mwh,
            power_kwp=float(layout.power_kwp),
            sigma_interannual_pct=sigma_inter,
            interannual_source_variable=source_var,
            interannual_proxy_note=proxy_note,
            sigma_dni_reference_pct=sigma_dni_ref,
            uncertainty_cfg=uncertainty_cfg,
            lifetime_years=loaded.lifetime_years,
            annual_degradation_pct=annual_degradation_pct,
        )

        summaries_by_id[layout_id] = build_scenario_simulation_summary(
            hourly_df=hourly_df,
            layout=layout,
            losses_cfg=losses_cfg,
            hourly_csv_path=csv_rel_path,
            exceedance=exceedance,
        )

    comparison = compare_fixed_vs_tracker(
        summaries_by_id["B2_FIXED"],
        summaries_by_id["B2_TRACKER"],
    )

    analytics = Phase3AnalyticsIntermediate(
        meteo_inputs=loaded.meteo_summary,
        scenarios=[summaries_by_id["B2_FIXED"], summaries_by_id["B2_TRACKER"]],
        comparison=comparison,
    )

    out_path = root / ANALYTICS_OUTPUT_REL_PATH
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(analytics.model_dump_json(indent=2) + "\n", encoding="utf-8")

    return analytics


if __name__ == "__main__":
    _repo = Path(__file__).resolve().parents[3]
    _res = run_phase3_analytics(_repo)
    print(f"Generado {ANALYTICS_OUTPUT_REL_PATH} | Recomendado: {_res.comparison.recommended_technical_layout_id}")
