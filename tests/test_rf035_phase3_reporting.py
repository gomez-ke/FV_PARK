"""Tests TDD para T3.6: 4 Figuras matplotlib e Informe Didáctico Obligatorio de Fase 3 (RF-035)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Optional
import warnings

import numpy as np
import pandas as pd
import pytest

from fv_dani.regulatory.ogc_clients import compute_sha256
from fv_dani.schemas import (
    AnnualDegradationExceedanceEntry,
    EngineeringAssumptionRecord,
    ExceedanceAnalysisResult,
    ExceedanceMetrics,
    FixedVsTrackerComparison,
    Gate3Assessment,
    Gate3CriterionEvaluation,
    GateVerdict,
    LossTreeResult,
    LossWaterfallStep,
    MeteoInputSummary,
    MonthlySimulationEntry,
    Phase3Summary,
    PvgisCrossValidationItem,
    ScenarioSimulationSummary,
    UncertaintyBudget,
)
from fv_dani.simulation.phase3_reporting import (
    CANONICAL_FIGURE_REL_PATHS,
    DIDACTIC_REPORT_REL_PATH,
    generate_phase3_didactic_report,
    generate_phase3_figures,
    run_phase3_reporting,
)


REPO_ROOT = Path(__file__).resolve().parents[1]
PNG_MAGIC = b"\x89PNG\r\n\x1a\n"


def _fmt_es(value: float, decimals: int = 2) -> str:
    raw = f"{float(value):,.{decimals}f}"
    return raw.replace(",", "__TMP__").replace(".", ",").replace("__TMP__", ".")


def _build_synthetic_hourly_df(
    *,
    power_kwp: float,
    power_kwac: float,
    with_clipping: bool,
    reference_year: int = 2019,
    is_tracker: bool = False,
) -> pd.DataFrame:
    """Construye una serie horaria sintética de 8.760 h coherente con el esquema CSV de Fase 3."""
    idx = pd.date_range(f"{reference_year}-01-01 00:00:00", periods=8760, freq="1h", tz="UTC")
    hours = idx.hour.to_numpy()
    months = idx.month.to_numpy()
    doy = idx.day_of_year.to_numpy()

    # Perfil solar diurno simple con estacionalidad suave
    day_factor = np.clip(np.sin((hours - 6.0) * np.pi / 12.0), 0.0, 1.0)
    seasonal = 0.70 + 0.30 * np.sin((doy - 80.0) * 2.0 * np.pi / 365.0)
    if is_tracker:
        # El seguidor ensancha la campana diaria
        day_factor = np.where(day_factor > 0.0, np.power(day_factor, 0.70), 0.0)

    peak_irrad = 1050.0 if with_clipping else 720.0
    poa_global = peak_irrad * day_factor * seasonal
    if with_clipping:
        # Garantiza pico claro en el 16 de mayo (doy 136) y en solsticio de verano (doy 172)
        mask_peak = (idx.strftime("%Y-%m-%d") == f"{reference_year}-05-16") & (day_factor > 0.5)
        poa_global = np.where(mask_peak, 1180.0 * day_factor, poa_global)

    poa_direct = poa_global * 0.75
    poa_diffuse = poa_global * 0.25
    poa_after_iam = poa_global * 0.98
    poa_effective = poa_after_iam * 0.98

    p_dc_after_temp = power_kwp * (poa_effective / 1000.0) * 0.97
    p_dc_net = p_dc_after_temp * 0.96
    p_ac_unclipped = p_dc_net * 0.98
    if with_clipping:
        p_ac_after_clip = np.minimum(p_ac_unclipped, power_kwac)
    else:
        p_ac_after_clip = p_ac_unclipped.copy()
    p_clip_loss = p_ac_unclipped - p_ac_after_clip
    p_ac_net = p_ac_after_clip * 0.975

    return pd.DataFrame(
        {
            "timestamp_utc": idx.strftime("%Y-%m-%dT%H:%M:%S+00:00"),
            "month": months,
            "hour_utc": hours,
            "ghi_w_m2": poa_global * 0.85,
            "dni_raw_w_m2": poa_direct,
            "dni_effective_w_m2": poa_direct,
            "dhi_w_m2": poa_diffuse,
            "temp_air_c": 15.0 + 10.0 * seasonal,
            "wind_speed_10m_m_s": np.full(8760, 2.5),
            "wind_speed_2m_m_s": np.full(8760, 1.98),
            "pressure_pa": np.full(8760, 92000.0),
            "apparent_zenith_deg": np.where(day_factor > 0.0, 45.0, 120.0),
            "apparent_elevation_deg": np.where(day_factor > 0.0, 45.0, -30.0),
            "solar_azimuth_deg": np.full(8760, 180.0),
            "horizon_height_deg": np.full(8760, 2.0),
            "horizon_shaded": np.zeros(8760, dtype=bool),
            "surface_tilt_deg": np.full(8760, 0.0 if is_tracker else 28.0),
            "surface_azimuth_deg": np.full(8760, 180.0),
            "tracker_theta_deg": np.where(is_tracker & (day_factor > 0.0), 25.0, 0.0),
            "aoi_deg": np.where(day_factor > 0.0, 20.0, 90.0),
            "poa_unshaded_w_m2": poa_global,
            "poa_global_w_m2": poa_global,
            "poa_direct_w_m2": poa_direct,
            "poa_diffuse_w_m2": poa_diffuse,
            "poa_after_iam_w_m2": poa_after_iam,
            "poa_effective_w_m2": poa_effective,
            "iam_beam_factor": np.where(day_factor > 0.0, 0.98, 0.0),
            "temp_cell_c": 22.0 + 0.025 * poa_effective,
            "p_dc_after_temp_kw": p_dc_after_temp,
            "p_dc_net_kw": p_dc_net,
            "p_ac_unclipped_kw": p_ac_unclipped,
            "p_ac_after_clipping_kw": p_ac_after_clip,
            "p_clipping_loss_kw": p_clip_loss,
            "p_ac_net_kw": p_ac_net,
        }
    )


def _build_synthetic_loss_tree(
    *,
    poa_nominal_kwh: float,
    net_kwh: float,
    temp_gain_negative: bool = False,
    clipping_kwh: float = 2500.0,
) -> LossTreeResult:
    """Construye un LossTreeResult sintético de 12 etapas con conservación telescópica exacta."""
    stage_specs = [
        ("horizon_dem", "Sombreado por horizonte topográfico DEM"),
        ("iam_optical", "Pérdidas ópticas por ángulo de incidencia (IAM)"),
        ("soiling", "Pérdidas por suciedad superficial (soiling)"),
        ("temperature", "Efecto térmico de temperatura de célula (γ_pdc)"),
        ("lid", "Degradación inducida por la luz inicial (LID)"),
        ("mismatch", "Desajuste eléctrico entre módulos/strings (mismatch)"),
        ("dc_wiring", "Pérdidas óhmicas en cableado DC"),
        ("inverter_efficiency", "Eficiencia de conversión del inversor DC/AC"),
        ("inverter_clipping", "Recorte de potencia por saturación del inversor (clipping AC)"),
        ("ac_wiring", "Pérdidas óhmicas en cableado AC"),
        ("transformer", "Pérdidas en centro de transformación BT/MT"),
        ("availability", "Indisponibilidad técnica y mantenimiento"),
    ]
    total_loss = poa_nominal_kwh - net_kwh
    temp_loss = -1500.0 if temp_gain_negative else total_loss * 0.22
    remaining = total_loss - temp_loss - clipping_kwh
    weights = [0.0, 0.14, 0.13, 0.0, 0.06, 0.09, 0.09, 0.14, 0.0, 0.05, 0.15, 0.15]
    # Normalizamos pesos de etapas no especiales
    w_sum = sum(weights)
    losses = []
    for idx_s, (sid, _) in enumerate(stage_specs):
        if sid == "horizon_dem":
            losses.append(0.0)
        elif sid == "temperature":
            losses.append(temp_loss)
        elif sid == "inverter_clipping":
            losses.append(clipping_kwh)
        else:
            losses.append(remaining * (weights[idx_s] / w_sum))

    steps: List[LossWaterfallStep] = []
    curr = poa_nominal_kwh
    for (sid, label), loss_val in zip(stage_specs, losses):
        nxt = curr - loss_val
        steps.append(
            LossWaterfallStep(
                stage_id=sid,
                stage_label=label,
                energy_in_kwh=curr,
                loss_kwh=loss_val,
                loss_pct_of_prev=(loss_val / curr * 100.0) if curr > 0 else 0.0,
                loss_pct_of_nominal=(loss_val / poa_nominal_kwh * 100.0) if poa_nominal_kwh > 0 else 0.0,
                energy_out_kwh=nxt,
            )
        )
        curr = nxt

    pr_pct = (net_kwh / poa_nominal_kwh) * 100.0 if poa_nominal_kwh > 0 else 0.0
    return LossTreeResult(
        poa_unshaded_energy_kwh=poa_nominal_kwh,
        poa_nominal_energy_kwh=poa_nominal_kwh,
        annual_energy_net_kwh=net_kwh,
        total_loss_from_nominal_kwh=poa_nominal_kwh - net_kwh,
        total_loss_from_nominal_pct=(poa_nominal_kwh - net_kwh) / poa_nominal_kwh * 100.0,
        performance_ratio_pct=pr_pct,
        steps=steps,
    )


def _build_synthetic_scenario(
    *,
    layout_id: str,
    power_kwp: float,
    power_kwac: float,
    annual_p50_mwh: float,
    pr_pct: float,
    with_clipping: bool,
    temp_gain_negative: bool = False,
) -> ScenarioSimulationSummary:
    is_tracker = layout_id == "B2_TRACKER"
    net_kwh = annual_p50_mwh * 1000.0
    poa_nominal_kwh = net_kwh / (pr_pct / 100.0)
    annual_poa_kwh_m2 = poa_nominal_kwh / power_kwp
    clipping_kwh = (2100.0 if not is_tracker else 1350.0) if with_clipping else 0.0
    clipping_hours = (180 if not is_tracker else 140) if with_clipping else 0
    peak_day = ("2019-04-12" if not is_tracker else "2019-05-16") if with_clipping else None

    loss_tree = _build_synthetic_loss_tree(
        poa_nominal_kwh=poa_nominal_kwh,
        net_kwh=net_kwh,
        temp_gain_negative=temp_gain_negative,
        clipping_kwh=clipping_kwh,
    )

    month_weights = [0.055, 0.065, 0.085, 0.095, 0.105, 0.115, 0.120, 0.105, 0.085, 0.070, 0.055, 0.045]
    monthly: List[MonthlySimulationEntry] = []
    for m_idx, w in enumerate(month_weights, start=1):
        m_kwh = net_kwh * w
        m_poa = annual_poa_kwh_m2 * w
        monthly.append(
            MonthlySimulationEntry(
                month=m_idx,
                poa_kwh_m2=m_poa,
                energy_net_kwh=m_kwh,
                energy_net_mwh=m_kwh / 1000.0,
                specific_yield_kwh_kwp=m_kwh / power_kwp,
                performance_ratio_pct=pr_pct,
                clipping_loss_kwh=(clipping_kwh * w) if with_clipping else 0.0,
                mean_temp_cell_c=18.0 + m_idx * 1.5,
            )
        )

    sigma_yr1 = 5.40 if not is_tracker else 5.65
    sigma_life = 4.20 if not is_tracker else 4.30
    deg_pct = 0.45
    annual_series: List[AnnualDegradationExceedanceEntry] = []
    for yr in range(1, 31):
        factor = (1.0 - deg_pct / 100.0) ** (yr - 1)
        p50 = annual_p50_mwh * factor
        sigma_y = float(np.hypot(sigma_yr1, 0.5 * (yr - 1) / 29.0))
        annual_series.append(
            AnnualDegradationExceedanceEntry(
                year=yr,
                degradation_factor=factor,
                sigma_year_pct=sigma_y,
                p50_mwh=p50,
                p75_mwh=p50 * (1.0 - 0.67448975 * sigma_y / 100.0),
                p90_mwh=p50 * (1.0 - 1.28155157 * sigma_y / 100.0),
                p99_mwh=p50 * (1.0 - 2.32634787 * sigma_y / 100.0),
            )
        )

    y1 = annual_series[0]
    life_p50 = sum(a.p50_mwh for a in annual_series)
    exceedance = ExceedanceAnalysisResult(
        lifetime_years=30,
        annual_degradation_pct=deg_pct,
        year_final_retention_pct=annual_series[-1].degradation_factor * 100.0,
        uncertainty_budget=UncertaintyBudget(
            interannual_source_variable="GII_opt" if is_tracker else "GII_design",
            interannual_proxy_note="Nota sintética de prueba.",
            sigma_interannual_pct=3.68 if is_tracker else 3.54,
            sigma_dni_reference_pct=5.32,
            sigma_satellite_data_pct=3.0,
            sigma_transposition_pct=1.5,
            sigma_pv_model_pct=2.0,
            sigma_soiling_availability_pct=1.5,
            sigma_degradation_pct=0.5,
            sigma_total_year1_pct=sigma_yr1,
            sigma_lifetime_avg_pct=sigma_life,
        ),
        year1=ExceedanceMetrics(
            sigma_applied_pct=sigma_yr1,
            p50_mwh=y1.p50_mwh,
            p75_mwh=y1.p75_mwh,
            p90_mwh=y1.p90_mwh,
            p99_mwh=y1.p99_mwh,
            p50_specific_yield_kwh_kwp=y1.p50_mwh * 1000.0 / power_kwp,
            p75_specific_yield_kwh_kwp=y1.p75_mwh * 1000.0 / power_kwp,
            p90_specific_yield_kwh_kwp=y1.p90_mwh * 1000.0 / power_kwp,
            p99_specific_yield_kwh_kwp=y1.p99_mwh * 1000.0 / power_kwp,
            p90_to_p50_ratio=y1.p90_mwh / y1.p50_mwh,
        ),
        lifetime_total_p50_mwh=life_p50,
        lifetime_total_p75_mwh=life_p50 * (1.0 - 0.67448975 * sigma_life / 100.0),
        lifetime_total_p90_mwh=life_p50 * (1.0 - 1.28155157 * sigma_life / 100.0),
        lifetime_total_p99_mwh=life_p50 * (1.0 - 2.32634787 * sigma_life / 100.0),
        annual_series=annual_series,
    )

    spec_yield = net_kwh / power_kwp
    return ScenarioSimulationSummary(
        layout_id=layout_id,
        envelope_scenario="B2",
        structure_type="TRACKER_1AX_NS_1V" if is_tracker else "FIXED_SOUTH_2V",
        n_tables=30 if is_tracker else 28,
        n_modules=420 if is_tracker else 392,
        power_kwp=power_kwp,
        power_kwac=power_kwac,
        dc_ac_ratio=round(power_kwp / power_kwac, 4),
        tilt_deg=0.0 if is_tracker else 28.0,
        azimuth_deg=180.0,
        gcr=0.38 if is_tracker else 0.438,
        tracker_max_tilt_deg=55.0 if is_tracker else None,
        backtracking_enabled=is_tracker,
        hourly_csv_path=f"data/processed/phase3_hourly_{layout_id.lower()}.csv",
        hours_simulated=8760,
        horizon_shaded_hours_with_raw_dni=0,
        annual_poa_unshaded_kwh_m2=annual_poa_kwh_m2,
        annual_poa_kwh_m2=annual_poa_kwh_m2,
        annual_energy_net_kwh=net_kwh,
        annual_energy_net_mwh=annual_p50_mwh,
        specific_yield_kwh_kwp_yr=spec_yield,
        performance_ratio_pct=pr_pct,
        equivalent_hours_dc_h=spec_yield,
        equivalent_hours_ac_h=net_kwh / power_kwac,
        capacity_factor_dc_pct=(net_kwh / (power_kwp * 8760.0)) * 100.0,
        capacity_factor_ac_pct=(net_kwh / (power_kwac * 8760.0)) * 100.0,
        clipping_hours_count=clipping_hours,
        clipping_loss_kwh=clipping_kwh,
        clipping_loss_pct_of_ac_preclip=(clipping_kwh / (net_kwh * 1.03) * 100.0) if with_clipping else 0.0,
        peak_day_clipping_date_utc=peak_day,
        mean_daytime_temp_cell_c=28.5 if not is_tracker else 29.8,
        max_temp_cell_c=57.2 if not is_tracker else 58.1,
        monthly=monthly,
        loss_tree=loss_tree,
        exceedance=exceedance,
    )


def _build_synthetic_phase3_summary(
    *,
    with_clipping: bool = True,
    temp_gain_negative: bool = False,
) -> Phase3Summary:
    """Construye un Phase3Summary sintético completamente distinto de los datos reales de Torás."""
    fixed = _build_synthetic_scenario(
        layout_id="B2_FIXED",
        power_kwp=315.50,
        power_kwac=262.92,
        annual_p50_mwh=510.25,
        pr_pct=81.25,
        with_clipping=with_clipping,
        temp_gain_negative=temp_gain_negative,
    )
    tracker = _build_synthetic_scenario(
        layout_id="B2_TRACKER",
        power_kwp=342.80,
        power_kwac=285.67,
        annual_p50_mwh=620.40,
        pr_pct=83.60,
        with_clipping=with_clipping,
        temp_gain_negative=False,
    )

    assumptions = [
        EngineeringAssumptionRecord(
            parameter_key=f"synth_param_{i:02d}",
            label=f"Parámetro sintético {i:02d}",
            value=float(i) * 0.5,
            unit="%",
            classification="assumption_not_datasheet",
            yaml_section="simulation_phase3",
            rationale=f"Justificación sintética del supuesto {i:02d}.",
        )
        for i in range(1, 28)
    ]

    comp = FixedVsTrackerComparison(
        delta_power_kwp=tracker.power_kwp - fixed.power_kwp,
        delta_power_pct=(tracker.power_kwp - fixed.power_kwp) / fixed.power_kwp * 100.0,
        delta_poa_kwh_m2=tracker.annual_poa_kwh_m2 - fixed.annual_poa_kwh_m2,
        poa_gain_pct=(tracker.annual_poa_kwh_m2 - fixed.annual_poa_kwh_m2) / fixed.annual_poa_kwh_m2 * 100.0,
        delta_specific_yield_kwh_kwp=tracker.specific_yield_kwh_kwp_yr - fixed.specific_yield_kwh_kwp_yr,
        specific_yield_gain_pct=(
            (tracker.specific_yield_kwh_kwp_yr - fixed.specific_yield_kwh_kwp_yr)
            / fixed.specific_yield_kwh_kwp_yr
            * 100.0
        ),
        delta_annual_energy_p50_mwh=tracker.annual_energy_net_mwh - fixed.annual_energy_net_mwh,
        annual_energy_p50_gain_pct=(
            (tracker.annual_energy_net_mwh - fixed.annual_energy_net_mwh) / fixed.annual_energy_net_mwh * 100.0
        ),
        delta_annual_energy_p90_mwh=tracker.exceedance.year1.p90_mwh - fixed.exceedance.year1.p90_mwh,
        annual_energy_p90_gain_pct=(
            (tracker.exceedance.year1.p90_mwh - fixed.exceedance.year1.p90_mwh)
            / fixed.exceedance.year1.p90_mwh
            * 100.0
        ),
        delta_pr_pct_points=tracker.performance_ratio_pct - fixed.performance_ratio_pct,
        delta_lifetime_30yr_p50_mwh=(
            tracker.exceedance.lifetime_total_p50_mwh - fixed.exceedance.lifetime_total_p50_mwh
        ),
        delta_lifetime_30yr_p90_mwh=(
            tracker.exceedance.lifetime_total_p90_mwh - fixed.exceedance.lifetime_total_p90_mwh
        ),
        recommended_technical_layout_id="B2_TRACKER",
        recommendation_note="Opción sintética recomendada B2_TRACKER por mayor P90.",
    )

    cross_val = [
        PvgisCrossValidationItem(
            layout_id="B2_FIXED",
            pvgis_config_id="fixed_design",
            poa_pvlib_kwh_m2=fixed.annual_poa_kwh_m2,
            poa_pvgis_kwh_m2=1950.0,
            poa_delta_kwh_m2=fixed.annual_poa_kwh_m2 - 1950.0,
            poa_delta_pct=(fixed.annual_poa_kwh_m2 - 1950.0) / 1950.0 * 100.0,
            yield_pvlib_kwh_kwp=fixed.specific_yield_kwh_kwp_yr,
            yield_pvgis_kwh_kwp=1520.0,
            yield_delta_kwh_kwp=fixed.specific_yield_kwh_kwp_yr - 1520.0,
            yield_delta_pct=(fixed.specific_yield_kwh_kwp_yr - 1520.0) / 1520.0 * 100.0,
            pvgis_loss_total_pct=-21.5,
            pvlib_loss_total_pct=-fixed.loss_tree.total_loss_from_nominal_pct,
            within_poa_go_tolerance=True,
            within_yield_go_tolerance=True,
            discrepancy_explanation="Explicación sintética fija frente a PVGIS.",
        ),
        PvgisCrossValidationItem(
            layout_id="B2_TRACKER",
            pvgis_config_id="tracker_1axis",
            poa_pvlib_kwh_m2=tracker.annual_poa_kwh_m2,
            poa_pvgis_kwh_m2=2300.0,
            poa_delta_kwh_m2=tracker.annual_poa_kwh_m2 - 2300.0,
            poa_delta_pct=(tracker.annual_poa_kwh_m2 - 2300.0) / 2300.0 * 100.0,
            yield_pvlib_kwh_kwp=tracker.specific_yield_kwh_kwp_yr,
            yield_pvgis_kwh_kwp=1810.0,
            yield_delta_kwh_kwp=tracker.specific_yield_kwh_kwp_yr - 1810.0,
            yield_delta_pct=(tracker.specific_yield_kwh_kwp_yr - 1810.0) / 1810.0 * 100.0,
            pvgis_loss_total_pct=-20.8,
            pvlib_loss_total_pct=-tracker.loss_tree.total_loss_from_nominal_pct,
            within_poa_go_tolerance=False,
            within_yield_go_tolerance=True,
            discrepancy_explanation=(
                "Diferencia explicada por el límite mecánico ±55° y backtracking con GCR 0,38 "
                "frente al seguidor ideal de PVGIS."
            ),
        ),
    ]

    criteria = [
        Gate3CriterionEvaluation(
            criterion_name="Rendimiento Específico pvlib (P50, Año 1 — Opción Recomendada)",
            verdict=GateVerdict.GO,
            measured_value="1809.80 kWh/kWp/año",
            threshold_reference="GO >= 1500",
            justification="Criterio sintético superado.",
        ),
        Gate3CriterionEvaluation(
            criterion_name="Performance Ratio (PR IEC 61724 — Coherencia Física B2)",
            verdict=GateVerdict.GO,
            measured_value="81.25 % / 83.60 %",
            threshold_reference="GO [78, 90] %",
            justification="PR en banda óptima.",
        ),
        Gate3CriterionEvaluation(
            criterion_name="Validación Cruzada pvlib vs. PVGIS (H(i)_y y E_y)",
            verdict=GateVerdict.CONDICIONADO,
            measured_value="ΔPOA -5.90 %",
            threshold_reference="GO <= 5.0 % | COND <= 10.0 %",
            justification="Tope ±55° + backtracking.",
        ),
        Gate3CriterionEvaluation(
            criterion_name="Pérdida por Clipping AC (DC/AC = 1,20)",
            verdict=GateVerdict.GO,
            measured_value="0.35 %",
            threshold_reference="GO <= 3.0 %",
            justification="Clipping controlado.",
        ),
        Gate3CriterionEvaluation(
            criterion_name="Incerteza Probabilística Año 1 (σ_total y Ratio P90/P50)",
            verdict=GateVerdict.GO,
            measured_value="σ = 5.65 %",
            threshold_reference="GO <= 7.0 %",
            justification="Incerteza controlada.",
        ),
    ]

    gate3 = Gate3Assessment(
        inherited_phase1_verdict=GateVerdict.NO_GO,
        inherited_phase1_net_free_area_m2=0.0,
        inherited_phase2_technical_verdict=GateVerdict.CONDICIONADO,
        inherited_phase2_overall_verdict=GateVerdict.NO_GO,
        technical_phase3_verdict=GateVerdict.CONDICIONADO,
        overall_verdict=GateVerdict.NO_GO,
        criteria=criteria,
        recommended_technical_option="B2_TRACKER",
        conditions_for_phase4=[
            "Bloqueo regulatorio heredado de Fase 1 (NO_GO).",
            "Sustituir los 27 supuestos assumption_not_datasheet por datasheets comerciales.",
        ],
        summary_explanation="Resumen sintético Gate 3: global NO_GO, técnico CONDICIONADO.",
    )

    return Phase3Summary(
        cadastral_reference_20="99999A001000010000ZZ",
        pvlib_version="0.16.1",
        evaluated_layout_ids=["B2_FIXED", "B2_TRACKER"],
        discarded_layout_ids=["B1_FIXED", "B1_TRACKER"],
        discarded_scenarios_note="Escenarios B1_FIXED y B1_TRACKER descartados por decisión expresa del usuario.",
        meteo_inputs=MeteoInputSummary(
            tmy_file_path="data/raw/phase2/pvgis/pvgis_tmy_8760h.json",
            horizon_file_path="data/raw/phase2/pvgis/pvgis_printhorizon.json",
            radiation_db="PVGIS-SARAH3",
            meteo_db="ERA5",
            latitude_deg=40.500000,
            longitude_deg=-1.250000,
            elevation_m=812.0,
            reference_year_utc=2019,
            irradiance_time_offset_h=0.2500,
            solar_time_offset_applied_h=0.2500,
            solar_time_offset_justification="Desfase satelital sintético +0.2500 h.",
            tmy_hours_count=8760,
            annual_ghi_kwh_m2=1680.50,
            annual_dni_kwh_m2=1980.25,
            annual_dhi_kwh_m2=570.10,
            temp_air_mean_c=13.50,
            temp_air_min_c=-4.10,
            temp_air_max_c=36.20,
            wind_speed_10m_mean_m_s=2.80,
            wind_speed_2m_mean_m_s=2.22,
            horizon_points_count=49,
            horizon_max_deg=6.5,
            horizon_mean_deg=2.80,
        ),
        engineering_assumptions=assumptions,
        scenarios=[fixed, tracker],
        comparison=comp,
        pvgis_cross_validation=cross_val,
        gate3=gate3,
        inputs_manifest_path="data/processed/phase3_inputs_manifest.json",
        figure_paths=list(CANONICAL_FIGURE_REL_PATHS),
        didactic_report_md_path=DIDACTIC_REPORT_REL_PATH,
    )


# ---------------------------------------------------------------------------
# 1. Tests unitarios offline (headless sobre tmp_path con backend Agg)
# ---------------------------------------------------------------------------


@pytest.mark.rf("RF-035")
def test_matplotlib_uses_headless_agg_backend() -> None:
    """Al importar phase3_reporting, matplotlib debe operar en modo headless (Agg)."""
    import matplotlib

    assert matplotlib.get_backend().lower() == "agg"


@pytest.mark.rf("RF-035")
def test_generate_phase3_figures_with_clipping_headless(tmp_path: Path) -> None:
    """Genera las 4 figuras PNG válidas en tmp_path con clipping activo, sin warnings ni figuras abiertas."""
    import matplotlib.pyplot as plt

    summary = _build_synthetic_phase3_summary(with_clipping=True)
    fixed_df = _build_synthetic_hourly_df(power_kwp=315.50, power_kwac=262.92, with_clipping=True, is_tracker=False)
    tracker_df = _build_synthetic_hourly_df(power_kwp=342.80, power_kwac=285.67, with_clipping=True, is_tracker=True)

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        paths = generate_phase3_figures(summary, fixed_df, tracker_df, tmp_path)

    assert len(caught) == 0, f"Se emitieron warnings inesperados: {[str(w.message) for w in caught]}"
    assert len(plt.get_fignums()) == 0, "Todas las figuras matplotlib deben cerrarse explícitamente."
    assert len(paths) == 4

    expected_rel = list(CANONICAL_FIGURE_REL_PATHS)
    assert [p.relative_to(tmp_path).as_posix() for p in paths] == expected_rel
    for png_path in paths:
        assert png_path.is_file()
        data = png_path.read_bytes()
        assert len(data) > 5_000, f"Figura demasiado pequeña o vacía: {png_path}"
        assert data.startswith(PNG_MAGIC), f"Cabecera PNG inválida en {png_path}"


@pytest.mark.rf("RF-035")
def test_generate_phase3_figures_zero_clipping_and_thermal_gain(tmp_path: Path) -> None:
    """Tolera clipping_hours_count == 0 (peak_day_clipping_date_utc is None) y ganancia térmica negativa."""
    import matplotlib.pyplot as plt

    summary = _build_synthetic_phase3_summary(with_clipping=False, temp_gain_negative=True)
    for sc in summary.scenarios:
        assert sc.clipping_hours_count == 0
        assert sc.peak_day_clipping_date_utc is None

    fixed_df = _build_synthetic_hourly_df(power_kwp=315.50, power_kwac=262.92, with_clipping=False, is_tracker=False)
    tracker_df = _build_synthetic_hourly_df(power_kwp=342.80, power_kwac=285.67, with_clipping=False, is_tracker=True)

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        paths = generate_phase3_figures(summary, fixed_df, tracker_df, tmp_path)

    assert len(caught) == 0, f"Se emitieron warnings en escenario sin clipping: {[str(w.message) for w in caught]}"
    assert len(plt.get_fignums()) == 0
    assert len(paths) == 4
    for png_path in paths:
        assert png_path.is_file()
        raw = png_path.read_bytes()
        assert raw.startswith(PNG_MAGIC)
        assert len(raw) > 5_000


@pytest.mark.rf("RF-035")
def test_generate_phase3_didactic_report_dynamic_and_complete(tmp_path: Path) -> None:
    """El informe didáctico se genera 100 % dinámicamente (sin hardcodear Torás) y cubre todos los bloques RF-035."""
    summary = _build_synthetic_phase3_summary(with_clipping=True)
    report_path = generate_phase3_didactic_report(summary, tmp_path)

    assert report_path == tmp_path / DIDACTIC_REPORT_REL_PATH
    assert report_path.is_file()
    md = report_path.read_text(encoding="utf-8")

    # 1) Cero cifras hardcodeadas de Torás y cero plantillas sin interpolar
    assert "{_fmt_es(" not in md
    assert "99999A001000010000ZZ" in md
    assert "12114A002001050000QP" not in md
    assert "315,50" in md
    assert "342,80" in md
    assert "510,25" in md
    assert "620,40" in md
    assert "81,25" in md
    assert "83,60" in md
    assert "0,2500" in md
    assert "203,00" not in md
    assert "211,12" not in md
    assert "352,49" not in md
    assert "412,03" not in md

    # 2) Descarte explícito de B1 y doble veredicto frente al NO_GO heredado
    for token in ("B1_FIXED", "B1_TRACKER", "NO_GO", "CONDICIONADO", "Gate 1", "Gate 2", "Gate 3"):
        assert token in md, f"Falta mención obligatoria '{token}' en el informe."

    # 3) Anatomía del TMY, horizonte DEM y conversión de azimut
    for token in (
        "8.760",
        "2019",
        "UTC",
        "irradiance_time_offset",
        "pvgis_printhorizon.json",
        "180",
    ):
        assert token in md, f"Falta concepto TMY/horizonte '{token}' en el informe."

    # 4) Cadena física pvlib completa
    for token in ("backtracking", "Perez", "IAM", "10 m", "2 m", "pvsyst_cell", "clipping", "DC/AC"):
        assert token.lower() in md.lower(), f"Falta concepto físico pvlib '{token}' en el informe."

    # 5) Sección y tabla explícita separando datos oficiales verificados de los 27 supuestos assumption_not_datasheet
    assert "assumption_not_datasheet" in md
    for assumption in summary.engineering_assumptions:
        assert assumption.parameter_key in md, f"Falta supuesto '{assumption.parameter_key}' en la tabla."

    # 6) Árbol completo de 12 etapas de pérdidas y PR IEC 61724
    assert "IEC 61724" in md
    for step in summary.scenarios[0].loss_tree.steps:
        assert step.stage_id in md or step.stage_label in md, f"Falta etapa waterfall '{step.stage_id}'."

    # 7) Análisis probabilístico P50/P75/P90/P99 (por qué bancos financian con P90) y degradación 30 años
    for token in ("P50", "P75", "P90", "P99", "30", "RSS"):
        assert token in md, f"Falta bloque probabilístico '{token}'."
    assert "banco" in md.lower() or "financ" in md.lower()

    # 8) Validación cruzada PVGIS, ±55° + backtracking, e insumos Fase 4
    assert "PVGIS" in md
    assert "55" in md
    assert "Fase 4" in md

    # 9) Enlaces relativos a las 4 figuras PNG
    for rel_fig in CANONICAL_FIGURE_REL_PATHS:
        rel_from_reports = Path(rel_fig).relative_to("reports").as_posix()
        assert rel_from_reports in md, f"Falta enlace relativo a figura '{rel_from_reports}'."


# ---------------------------------------------------------------------------
# 2. Tests de integración sobre datos reales de Torás (100 % offline, no destructivo)
# ---------------------------------------------------------------------------


@pytest.mark.rf("RF-035")
def test_run_phase3_reporting_real_toras_and_non_destructive() -> None:
    """Genera las 4 figuras reales y el informe de Torás sin alterar ningún archivo previo."""
    import matplotlib.pyplot as plt

    protected_files = [
        REPO_ROOT / "data/processed/phase0_summary.json",
        REPO_ROOT / "data/processed/phase1_summary.json",
        REPO_ROOT / "data/processed/phase2_summary.json",
        REPO_ROOT / "data/processed/phase3_summary.json",
        REPO_ROOT / "data/processed/phase3_inputs_manifest.json",
        REPO_ROOT / "data/processed/phase3_hourly_b2_fixed.csv",
        REPO_ROOT / "data/processed/phase3_hourly_b2_tracker.csv",
    ]
    hashes_before = {p: compute_sha256(p) for p in protected_files}

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        result = run_phase3_reporting(REPO_ROOT)

    assert len(caught) == 0, f"Warnings inesperados en run_phase3_reporting: {[str(w.message) for w in caught]}"
    assert len(plt.get_fignums()) == 0

    # Garantía estrictamente no destructiva
    for p, expected_hash in hashes_before.items():
        assert compute_sha256(p) == expected_hash, f"Se modificó inesperadamente {p}!"

    # Verificar las 4 figuras reales
    fig_paths: List[Path] = result["figure_paths"]
    assert len(fig_paths) == 4
    for fig_path in fig_paths:
        assert fig_path.is_file(), f"No se generó la figura real: {fig_path}"
        raw = fig_path.read_bytes()
        assert raw.startswith(PNG_MAGIC)
        assert len(raw) > 20_000, f"Figura real sospechosamente pequeña: {fig_path} ({len(raw)} bytes)"

    # Verificar el informe real contra data/processed/phase3_summary.json
    report_path: Path = result["report_path"]
    assert report_path == REPO_ROOT / DIDACTIC_REPORT_REL_PATH
    assert report_path.is_file()
    md = report_path.read_text(encoding="utf-8")

    summary = Phase3Summary.model_validate(
        json.loads((REPO_ROOT / "data/processed/phase3_summary.json").read_text(encoding="utf-8"))
    )
    sc_map = {s.layout_id: s for s in summary.scenarios}
    fixed = sc_map["B2_FIXED"]
    tracker = sc_map["B2_TRACKER"]

    # Trazabilidad exacta de cifras principales de Torás
    expected_snippets = [
        summary.cadastral_reference_20,
        _fmt_es(fixed.power_kwp, 2),
        _fmt_es(fixed.power_kwac, 2),
        _fmt_es(tracker.power_kwp, 2),
        _fmt_es(tracker.power_kwac, 2),
        _fmt_es(fixed.annual_energy_net_mwh, 2),
        _fmt_es(tracker.annual_energy_net_mwh, 2),
        _fmt_es(fixed.specific_yield_kwh_kwp_yr, 2),
        _fmt_es(tracker.specific_yield_kwh_kwp_yr, 2),
        _fmt_es(fixed.performance_ratio_pct, 2),
        _fmt_es(tracker.performance_ratio_pct, 2),
        _fmt_es(fixed.exceedance.year1.p90_mwh, 2),
        _fmt_es(tracker.exceedance.year1.p90_mwh, 2),
        _fmt_es(fixed.clipping_loss_pct_of_ac_preclip, 2),
        _fmt_es(tracker.clipping_loss_pct_of_ac_preclip, 2),
        str(fixed.clipping_hours_count),
        str(tracker.clipping_hours_count),
        "-5,42",
        "0,1699",
        "B1_FIXED",
        "B1_TRACKER",
        "B2_TRACKER",
        "NO_GO",
        "CONDICIONADO",
        _fmt_es(fixed.mean_daytime_temp_cell_c, 2),
        _fmt_es(tracker.mean_daytime_temp_cell_c, 2),
    ]
    assert "{_fmt_es(" not in md
    for snippet in expected_snippets:
        assert snippet in md, f"Falta cifra/término trazable '{snippet}' en reports/03_informe_fase3.md"

    # Todos los 27 supuestos reales presentes y etiquetados
    assert len(summary.engineering_assumptions) == 27
    for rec in summary.engineering_assumptions:
        assert rec.parameter_key in md, f"Falta supuesto real '{rec.parameter_key}' en informe."
    assert md.count("assumption_not_datasheet") >= 27

    # Todos los enlaces relativos a figuras existen en disco relativo a reports/
    for rel_fig in summary.figure_paths:
        rel_from_reports = Path(rel_fig).relative_to("reports").as_posix()
        assert rel_from_reports in md
        assert (report_path.parent / rel_from_reports).is_file()
