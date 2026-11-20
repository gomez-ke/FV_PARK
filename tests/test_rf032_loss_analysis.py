"""Tests TDD (100 % offline) para T3.4 / RF-032: Árbol de pérdidas, PR IEC 61724, degradación 30 años y comparativa B2."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pytest
import yaml

from fv_dani.schemas import (
    ExceedanceAnalysisResult,
    LayoutScenarioResult,
    Phase3AnalyticsIntermediate,
)
from fv_dani.simulation.loss_analysis import (
    EXPECTED_WATERFALL_STAGE_IDS,
    build_scenario_simulation_summary,
    compare_fixed_vs_tracker,
    compute_degradation_factors,
    compute_loss_tree,
    compute_monthly_summary,
    run_phase3_analytics,
)
from fv_dani.simulation.uncertainty import compute_exceedance_analysis


REPO_ROOT = Path(__file__).resolve().parent.parent


def _load_sim_cfg() -> dict[str, Any]:
    params = yaml.safe_load((REPO_ROOT / "config" / "project_params.yaml").read_text(encoding="utf-8"))
    return dict(params["simulation_phase3"])


def _make_layout(
    *,
    layout_id: str = "B2_FIXED",
    structure_type: str = "FIXED_SOUTH_2V",
    tilt_deg: float = 28.0,
    azimuth_deg: float = 180.0,
    tracker_max_tilt_deg: float | None = None,
    gcr: float = 0.4378947368421053,
    n_tables: int = 25,
    n_modules: int = 350,
    power_kwp: float = 203.0,
    power_kwac: float = 169.1667,
) -> LayoutScenarioResult:
    n_strings = n_modules // 14
    return LayoutScenarioResult(
        layout_id=layout_id,
        envelope_scenario="B2",
        structure_type=structure_type,
        crs="EPSG:25830",
        module_model_reference="Utility 580 Wp",
        module_power_wp=580.0,
        modules_per_table=14,
        modules_per_string=14,
        tilt_deg=tilt_deg,
        azimuth_deg=azimuth_deg,
        tracker_max_tilt_deg=tracker_max_tilt_deg,
        pitch_m=10.45 if structure_type == "FIXED_SOUTH_2V" else 5.994736842105263,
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
        table_footprint_area_m2=813.93,
        usable_envelope_area_m2=3472.78,
        usable_envelope_area_ha=0.347278,
        power_density_mwp_per_ha=(power_kwp / 1000.0) / 0.347278,
        all_tables_within_envelope=True,
        geojson_path="data/processed/dummy.geojson",
    )


def _make_synthetic_annual_hourly_df(
    layout: LayoutScenarioResult,
    losses_cfg: dict[str, Any],
    *,
    poa_day_w_m2: float = 550.0,
    horizon_loss_frac: float = 0.01,
    iam_factor: float = 0.975,
    temp_cell_day_c: float = 42.0,
    temp_cell_night_c: float = 10.0,
    gamma_pdc_per_c: float = -0.0030,
    force_clipping_peak_date: str | None = None,
    zero_month: int | None = None,
) -> pd.DataFrame:
    """Construye un DataFrame horario 8.760 h físicamente consistente con la cadena de pvlib_engine."""
    idx = pd.date_range("2019-01-01 00:00", periods=8760, freq="1h", tz="UTC")
    hour = idx.hour.to_numpy(dtype=int)
    month = idx.month.to_numpy(dtype=int)
    date_str = idx.strftime("%Y-%m-%d").to_numpy()

    is_day = (hour >= 8) & (hour <= 16)
    if zero_month is not None:
        is_day = is_day & (month != zero_month)

    poa_unshaded = np.where(is_day, poa_day_w_m2, 0.0).astype(float)
    if force_clipping_peak_date is not None:
        # Inyecta un pico fuerte en dos días distintos para verificar selección de peak_day_clipping_date_utc
        peak_mask = (date_str == force_clipping_peak_date) & (hour >= 10) & (hour <= 14)
        second_mask = (date_str == "2019-04-10") & (hour == 12)
        poa_unshaded = np.where(peak_mask, 1180.0, poa_unshaded)
        poa_unshaded = np.where(second_mask, 1060.0, poa_unshaded)

    horizon_shaded = is_day & (hour == 8) & (poa_unshaded > 0.0)
    dni_raw = np.where(is_day & (poa_unshaded > 0.0), 400.0, 0.0)
    poa_global = poa_unshaded * (1.0 - horizon_loss_frac)
    poa_after_iam = poa_global * iam_factor
    poa_effective = poa_after_iam * (1.0 - float(losses_cfg["soiling_pct"]) / 100.0)

    temp_cell = np.where(poa_global > 0.0, temp_cell_day_c, temp_cell_night_c).astype(float)

    p_after_soiling = float(layout.power_kwp) * (poa_effective / 1000.0)
    p_dc_after_temp = np.maximum(0.0, p_after_soiling * (1.0 + gamma_pdc_per_c * (temp_cell - 25.0)))
    p_dc_after_lid = p_dc_after_temp * (1.0 - float(losses_cfg["lid_pct"]) / 100.0)
    p_dc_after_mismatch = p_dc_after_lid * (1.0 - float(losses_cfg["mismatch_pct"]) / 100.0)
    p_dc_net = p_dc_after_mismatch * (1.0 - float(losses_cfg["dc_wiring_pct"]) / 100.0)

    p_ac_unclipped = p_dc_net * (float(losses_cfg["inverter_efficiency_pct"]) / 100.0)
    p_ac_after_clipping = np.minimum(p_ac_unclipped, float(layout.power_kwac))
    p_clipping_loss = p_ac_unclipped - p_ac_after_clipping

    p_ac_after_wiring = p_ac_after_clipping * (1.0 - float(losses_cfg["ac_wiring_pct"]) / 100.0)
    p_ac_after_trafo = p_ac_after_wiring * (1.0 - float(losses_cfg["transformer_loss_pct"]) / 100.0)
    p_ac_net = p_ac_after_trafo * (1.0 - float(losses_cfg["availability_loss_pct"]) / 100.0)

    return pd.DataFrame(
        {
            "timestamp_utc": idx.strftime("%Y-%m-%dT%H:%M:%S+00:00"),
            "month": month,
            "hour_utc": hour,
            "dni_raw_w_m2": dni_raw,
            "horizon_shaded": horizon_shaded,
            "poa_unshaded_w_m2": poa_unshaded,
            "poa_global_w_m2": poa_global,
            "poa_after_iam_w_m2": poa_after_iam,
            "poa_effective_w_m2": poa_effective,
            "temp_cell_c": temp_cell,
            "p_dc_after_temp_kw": p_dc_after_temp,
            "p_dc_net_kw": p_dc_net,
            "p_ac_unclipped_kw": p_ac_unclipped,
            "p_ac_after_clipping_kw": p_ac_after_clipping,
            "p_clipping_loss_kw": p_clipping_loss,
            "p_ac_net_kw": p_ac_net,
        }
    )


def _make_dummy_exceedance(
    p50_mwh: float,
    power_kwp: float,
    sim_cfg: dict[str, Any],
    sigma_interannual_pct: float = 3.54,
) -> ExceedanceAnalysisResult:
    return compute_exceedance_analysis(
        annual_p50_mwh=p50_mwh,
        power_kwp=power_kwp,
        sigma_interannual_pct=sigma_interannual_pct,
        interannual_source_variable="GII_design",
        interannual_proxy_note="Serie de prueba unitaria.",
        sigma_dni_reference_pct=5.32,
        uncertainty_cfg=sim_cfg["uncertainty_pct"],
        lifetime_years=30,
        annual_degradation_pct=float(sim_cfg["annual_degradation_pct"]),
    )


# ---------------------------------------------------------------------------
# 1. Árbol de pérdidas (12 etapas telescópicas) y PR IEC 61724-1 (RF-032)
# ---------------------------------------------------------------------------


@pytest.mark.rf("RF-032")
def test_compute_loss_tree_12_stages_exact_telescopic_conservation_and_pr() -> None:
    """Verifica 12 etapas telescópicas, conservación <= 1e-3 kWh (>= 4 decimales) y fórmula PR IEC 61724-1."""
    sim_cfg = _load_sim_cfg()
    losses_cfg = sim_cfg["losses_pct"]
    layout = _make_layout()
    hourly_df = _make_synthetic_annual_hourly_df(
        layout,
        losses_cfg,
        poa_day_w_m2=612.34567,
        temp_cell_day_c=41.5,
        force_clipping_peak_date="2019-05-18",
    )

    tree = compute_loss_tree(hourly_df, layout, losses_cfg)

    assert len(tree.steps) == 12
    assert tuple(s.stage_id for s in tree.steps) == EXPECTED_WATERFALL_STAGE_IDS
    assert EXPECTED_WATERFALL_STAGE_IDS == (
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

    # Encadenamiento telescópico exacto y conservación en cada paso
    assert abs(tree.steps[0].energy_in_kwh - tree.poa_unshaded_energy_kwh) <= 1e-6
    assert abs(tree.steps[0].energy_out_kwh - tree.poa_nominal_energy_kwh) <= 1e-6
    for i in range(len(tree.steps) - 1):
        assert abs(tree.steps[i].energy_out_kwh - tree.steps[i + 1].energy_in_kwh) <= 1e-9
    for step in tree.steps:
        assert abs(step.loss_kwh - (step.energy_in_kwh - step.energy_out_kwh)) <= 1e-9
        expected_prev_pct = (step.loss_kwh / step.energy_in_kwh) * 100.0
        expected_nom_pct = (step.loss_kwh / tree.poa_nominal_energy_kwh) * 100.0
        assert step.loss_pct_of_prev == pytest.approx(expected_prev_pct, rel=1e-9)
        assert step.loss_pct_of_nominal == pytest.approx(expected_nom_pct, rel=1e-9)

    assert abs(tree.steps[-1].energy_out_kwh - tree.annual_energy_net_kwh) <= 1e-6

    # Conservación global exacta <= 1e-3 kWh (sin redondeo agresivo a 2 decimales)
    sum_losses = sum(s.loss_kwh for s in tree.steps)
    expected_total_diff = tree.poa_unshaded_energy_kwh - tree.annual_energy_net_kwh
    assert abs(sum_losses - expected_total_diff) <= 1e-3
    assert abs(tree.poa_unshaded_energy_kwh - round(tree.poa_unshaded_energy_kwh, 2)) > 1e-4

    # Fórmula exacta PR IEC 61724-1: E_AC_net / (P_DC_nom * H_POA) * 100
    h_poa_kwh_m2 = float(hourly_df["poa_global_w_m2"].sum() / 1000.0)
    expected_e_poa_nom = layout.power_kwp * h_poa_kwh_m2
    expected_e_ac_net = float(hourly_df["p_ac_net_kw"].sum())
    expected_pr_pct = (expected_e_ac_net / expected_e_poa_nom) * 100.0

    assert tree.poa_nominal_energy_kwh == pytest.approx(expected_e_poa_nom, rel=1e-12)
    assert tree.annual_energy_net_kwh == pytest.approx(expected_e_ac_net, rel=1e-12)
    assert tree.performance_ratio_pct == pytest.approx(expected_pr_pct, rel=1e-12)
    assert tree.total_loss_from_nominal_kwh == pytest.approx(expected_e_poa_nom - expected_e_ac_net, rel=1e-12)
    assert tree.total_loss_from_nominal_pct == pytest.approx(
        ((expected_e_poa_nom - expected_e_ac_net) / expected_e_poa_nom) * 100.0,
        rel=1e-12,
    )


@pytest.mark.rf("RF-032")
def test_compute_loss_tree_cold_climate_negative_thermal_loss_gain() -> None:
    """En clima frío (T_cell < 25 °C), la etapa térmica admite pérdida negativa (ganancia) conservando energía."""
    sim_cfg = _load_sim_cfg()
    losses_cfg = sim_cfg["losses_pct"]
    layout = _make_layout()
    hourly_cold = _make_synthetic_annual_hourly_df(
        layout,
        losses_cfg,
        poa_day_w_m2=500.0,
        temp_cell_day_c=-5.0,
        temp_cell_night_c=-12.0,
    )

    tree = compute_loss_tree(hourly_cold, layout, losses_cfg)
    temp_step = tree.steps[3]
    assert temp_step.stage_id == "temperature"
    assert temp_step.loss_kwh < 0.0
    assert temp_step.loss_pct_of_prev < 0.0
    assert temp_step.loss_pct_of_nominal < 0.0
    assert temp_step.energy_out_kwh > temp_step.energy_in_kwh

    sum_losses = sum(s.loss_kwh for s in tree.steps)
    assert abs(sum_losses - (tree.poa_unshaded_energy_kwh - tree.annual_energy_net_kwh)) <= 1e-3


@pytest.mark.rf("RF-032")
def test_zero_poa_edge_case_no_division_by_zero_and_thermal_fallbacks() -> None:
    """Con H_POA == 0: PR=0, yield=0, CF=0, loss_pct=0 sin ZeroDivisionError ni NaN y fallback térmico."""
    sim_cfg = _load_sim_cfg()
    losses_cfg = sim_cfg["losses_pct"]
    layout = _make_layout()
    hourly_zero = _make_synthetic_annual_hourly_df(
        layout,
        losses_cfg,
        poa_day_w_m2=0.0,
        temp_cell_day_c=14.2,
        temp_cell_night_c=11.8,
    )

    tree = compute_loss_tree(hourly_zero, layout, losses_cfg)
    assert tree.poa_unshaded_energy_kwh == 0.0
    assert tree.poa_nominal_energy_kwh == 0.0
    assert tree.annual_energy_net_kwh == 0.0
    assert tree.total_loss_from_nominal_kwh == 0.0
    assert tree.total_loss_from_nominal_pct == 0.0
    assert tree.performance_ratio_pct == 0.0
    for step in tree.steps:
        assert step.energy_in_kwh == 0.0
        assert step.energy_out_kwh == 0.0
        assert step.loss_kwh == 0.0
        assert step.loss_pct_of_prev == 0.0
        assert step.loss_pct_of_nominal == 0.0

    monthly = compute_monthly_summary(hourly_zero, layout)
    assert len(monthly) == 12
    for m in monthly:
        assert m.poa_kwh_m2 == 0.0
        assert m.energy_net_kwh == 0.0
        assert m.specific_yield_kwh_kwp == 0.0
        assert m.performance_ratio_pct == 0.0
        assert m.mean_temp_cell_c == pytest.approx(11.8, abs=1e-9)

    exc_zero = _make_dummy_exceedance(0.0, layout.power_kwp, sim_cfg)
    summary = build_scenario_simulation_summary(
        hourly_df=hourly_zero,
        layout=layout,
        losses_cfg=losses_cfg,
        hourly_csv_path="data/processed/phase3_hourly_b2_fixed.csv",
        exceedance=exc_zero,
    )
    assert summary.performance_ratio_pct == 0.0
    assert summary.specific_yield_kwh_kwp_yr == 0.0
    assert summary.equivalent_hours_dc_h == 0.0
    assert summary.equivalent_hours_ac_h == 0.0
    assert summary.capacity_factor_dc_pct == 0.0
    assert summary.capacity_factor_ac_pct == 0.0
    assert summary.clipping_hours_count == 0
    assert summary.clipping_loss_kwh == 0.0
    assert summary.clipping_loss_pct_of_ac_preclip == 0.0
    assert summary.peak_day_clipping_date_utc is None
    assert summary.mean_daytime_temp_cell_c == pytest.approx(float(hourly_zero["temp_cell_c"].mean()), abs=1e-9)
    assert np.isfinite(summary.mean_daytime_temp_cell_c)


# ---------------------------------------------------------------------------
# 2. Desglose mensual, KPIs exactos, clipping y degradación 30 años (RF-032)
# ---------------------------------------------------------------------------


@pytest.mark.rf("RF-032")
def test_compute_monthly_summary_12_months_sum_matches_annual_and_dark_month_fallback() -> None:
    """Los 12 meses suman exactamente la energía anual neta y aplican fallback térmico si un mes carece de POA > 0."""
    sim_cfg = _load_sim_cfg()
    layout = _make_layout()
    hourly_df = _make_synthetic_annual_hourly_df(
        layout,
        sim_cfg["losses_pct"],
        poa_day_w_m2=600.0,
        temp_cell_day_c=38.0,
        temp_cell_night_c=7.5,
        zero_month=12,
    )

    monthly = compute_monthly_summary(hourly_df, layout)
    assert len(monthly) == 12
    assert [m.month for m in monthly] == list(range(1, 13))

    assert sum(m.energy_net_kwh for m in monthly) == pytest.approx(float(hourly_df["p_ac_net_kw"].sum()), rel=1e-12)
    assert sum(m.energy_net_mwh for m in monthly) == pytest.approx(
        float(hourly_df["p_ac_net_kw"].sum()) / 1000.0, rel=1e-12
    )
    assert sum(m.poa_kwh_m2 for m in monthly) == pytest.approx(
        float(hourly_df["poa_global_w_m2"].sum()) / 1000.0, rel=1e-12
    )
    assert sum(m.clipping_loss_kwh for m in monthly) == pytest.approx(
        float(hourly_df["p_clipping_loss_kw"].sum()), rel=1e-12
    )

    # Meses 1..11 con horas diurnas: media térmica estrictamente sobre POA > 0 (38.0 °C)
    for m in monthly[:11]:
        assert m.mean_temp_cell_c == pytest.approx(38.0, abs=1e-9)
    # Mes 12 sin POA > 0: fallback a media mensual total (7.5 °C)
    assert monthly[11].energy_net_kwh == 0.0
    assert monthly[11].performance_ratio_pct == 0.0
    assert monthly[11].mean_temp_cell_c == pytest.approx(7.5, abs=1e-9)


@pytest.mark.rf("RF-032")
def test_scenario_kpis_exact_formulas_clipping_threshold_and_peak_day() -> None:
    """Verifica horas equivalentes DC/AC, factores de capacidad, umbral > 1e-6 kW en clipping y peak_day."""
    sim_cfg = _load_sim_cfg()
    losses_cfg = sim_cfg["losses_pct"]
    layout = _make_layout(power_kwp=203.0, power_kwac=169.1667)
    hourly_df = _make_synthetic_annual_hourly_df(
        layout,
        losses_cfg,
        poa_day_w_m2=550.0,
        force_clipping_peak_date="2019-06-14",
    )
    # Añade un residuo numérico sub-umbral (5e-7 kW <= 1e-6 kW) en una hora sin clipping
    quiet_idx = int(hourly_df.index[hourly_df["p_clipping_loss_kw"] == 0.0][0])
    hourly_df.loc[quiet_idx, "p_clipping_loss_kw"] = 5e-7
    hourly_df.loc[quiet_idx, "p_ac_unclipped_kw"] += 5e-7

    annual_net_kwh = float(hourly_df["p_ac_net_kw"].sum())
    exc = _make_dummy_exceedance(annual_net_kwh / 1000.0, layout.power_kwp, sim_cfg)
    summary = build_scenario_simulation_summary(
        hourly_df=hourly_df,
        layout=layout,
        losses_cfg=losses_cfg,
        hourly_csv_path="data/processed/phase3_hourly_b2_fixed.csv",
        exceedance=exc,
    )

    assert summary.equivalent_hours_dc_h == pytest.approx(annual_net_kwh / layout.power_kwp, rel=1e-12)
    assert summary.equivalent_hours_ac_h == pytest.approx(annual_net_kwh / layout.power_kwac, rel=1e-12)
    assert summary.capacity_factor_dc_pct == pytest.approx(
        (annual_net_kwh / (layout.power_kwp * 8760.0)) * 100.0, rel=1e-12
    )
    assert summary.capacity_factor_ac_pct == pytest.approx(
        (annual_net_kwh / (layout.power_kwac * 8760.0)) * 100.0, rel=1e-12
    )

    # 5 horas el 2019-06-14 + 1 hora el 2019-04-10 = 6 horas (excluye el residuo 5e-7 <= 1e-6 kW)
    assert summary.clipping_hours_count == 6
    assert summary.peak_day_clipping_date_utc == "2019-06-14"
    expected_clip_kwh = float(hourly_df["p_clipping_loss_kw"].sum())
    expected_ac_preclip_kwh = float(hourly_df["p_ac_unclipped_kw"].sum())
    assert summary.clipping_loss_kwh == pytest.approx(expected_clip_kwh, rel=1e-12)
    assert summary.clipping_loss_pct_of_ac_preclip == pytest.approx(
        (expected_clip_kwh / expected_ac_preclip_kwh) * 100.0, rel=1e-12
    )


@pytest.mark.rf("RF-032")
def test_compute_degradation_factors_decay_zero_and_validation() -> None:
    """Verifica 30 años decrecientes con d=0.45 %/año, constante con d=0.0 % y rechazo de entradas inválidas."""
    factors = compute_degradation_factors(lifetime_years=30, annual_degradation_pct=0.45)
    assert len(factors) == 30
    assert factors[0] == pytest.approx(1.0, abs=1e-12)
    assert all(factors[i + 1] < factors[i] for i in range(29))
    assert factors[-1] == pytest.approx((1.0 - 0.0045) ** 29, rel=1e-12)
    assert factors[-1] * 100.0 == pytest.approx(87.7401, abs=1e-3)

    flat = compute_degradation_factors(lifetime_years=30, annual_degradation_pct=0.0)
    assert len(flat) == 30
    assert all(f == pytest.approx(1.0, abs=1e-12) for f in flat)

    with pytest.raises(ValueError):
        compute_degradation_factors(lifetime_years=0, annual_degradation_pct=0.45)
    with pytest.raises(ValueError):
        compute_degradation_factors(lifetime_years=30, annual_degradation_pct=-0.1)
    with pytest.raises(ValueError):
        compute_degradation_factors(lifetime_years=30, annual_degradation_pct=100.0)


# ---------------------------------------------------------------------------
# 3. Comparativa B2_FIXED vs. B2_TRACKER y regla determinista (RF-032)
# ---------------------------------------------------------------------------


@pytest.mark.rf("RF-032")
def test_compare_fixed_vs_tracker_deltas_and_tiebreak_to_b2_fixed() -> None:
    """Verifica deltas exactos y recomendación por mayor P90 Año 1 con desempate determinista a favor de B2_FIXED."""
    sim_cfg = _load_sim_cfg()
    losses_cfg = sim_cfg["losses_pct"]
    fixed_layout = _make_layout(layout_id="B2_FIXED", power_kwp=203.0, power_kwac=169.1667)
    tracker_layout = _make_layout(
        layout_id="B2_TRACKER",
        structure_type="TRACKER_1AX_NS_1V",
        tilt_deg=0.0,
        tracker_max_tilt_deg=55.0,
        gcr=0.38,
        n_tables=26,
        n_modules=364,
        power_kwp=211.12,
        power_kwac=175.9333,
    )

    df_fixed = _make_synthetic_annual_hourly_df(fixed_layout, losses_cfg, poa_day_w_m2=550.0)
    df_tracker = _make_synthetic_annual_hourly_df(tracker_layout, losses_cfg, poa_day_w_m2=650.0)

    s_fixed = build_scenario_simulation_summary(
        hourly_df=df_fixed,
        layout=fixed_layout,
        losses_cfg=losses_cfg,
        hourly_csv_path="data/processed/phase3_hourly_b2_fixed.csv",
        exceedance=_make_dummy_exceedance(float(df_fixed["p_ac_net_kw"].sum()) / 1000.0, 203.0, sim_cfg, 3.54),
    )
    s_tracker = build_scenario_simulation_summary(
        hourly_df=df_tracker,
        layout=tracker_layout,
        losses_cfg=losses_cfg,
        hourly_csv_path="data/processed/phase3_hourly_b2_tracker.csv",
        exceedance=_make_dummy_exceedance(float(df_tracker["p_ac_net_kw"].sum()) / 1000.0, 211.12, sim_cfg, 3.68),
    )

    comp = compare_fixed_vs_tracker(s_fixed, s_tracker)
    assert comp.fixed_layout_id == "B2_FIXED"
    assert comp.tracker_layout_id == "B2_TRACKER"
    assert comp.recommended_technical_layout_id == "B2_TRACKER"
    assert comp.delta_power_kwp == pytest.approx(211.12 - 203.0, rel=1e-12)
    assert comp.delta_power_pct == pytest.approx(((211.12 - 203.0) / 203.0) * 100.0, rel=1e-12)
    assert comp.delta_poa_kwh_m2 == pytest.approx(s_tracker.annual_poa_kwh_m2 - s_fixed.annual_poa_kwh_m2, rel=1e-12)
    assert comp.poa_gain_pct == pytest.approx(
        ((s_tracker.annual_poa_kwh_m2 - s_fixed.annual_poa_kwh_m2) / s_fixed.annual_poa_kwh_m2) * 100.0,
        rel=1e-12,
    )
    assert comp.delta_specific_yield_kwh_kwp == pytest.approx(
        s_tracker.specific_yield_kwh_kwp_yr - s_fixed.specific_yield_kwh_kwp_yr,
        rel=1e-12,
    )
    assert comp.delta_annual_energy_p50_mwh == pytest.approx(
        s_tracker.exceedance.year1.p50_mwh - s_fixed.exceedance.year1.p50_mwh,
        rel=1e-12,
    )
    assert comp.delta_annual_energy_p90_mwh == pytest.approx(
        s_tracker.exceedance.year1.p90_mwh - s_fixed.exceedance.year1.p90_mwh,
        rel=1e-12,
    )
    assert comp.delta_pr_pct_points == pytest.approx(
        s_tracker.performance_ratio_pct - s_fixed.performance_ratio_pct,
        rel=1e-12,
    )
    assert comp.delta_lifetime_30yr_p50_mwh == pytest.approx(
        s_tracker.exceedance.lifetime_total_p50_mwh - s_fixed.exceedance.lifetime_total_p50_mwh,
        rel=1e-12,
    )
    assert comp.delta_lifetime_30yr_p90_mwh == pytest.approx(
        s_tracker.exceedance.lifetime_total_p90_mwh - s_fixed.exceedance.lifetime_total_p90_mwh,
        rel=1e-12,
    )

    # Desempate exacto en P90 Año 1 -> favorece deterministamente a B2_FIXED
    s_tracker_tie = s_tracker.model_copy(update={"exceedance": s_fixed.exceedance})
    comp_tie = compare_fixed_vs_tracker(s_fixed, s_tracker_tie)
    assert comp_tie.delta_annual_energy_p90_mwh == pytest.approx(0.0, abs=1e-12)
    assert comp_tie.recommended_technical_layout_id == "B2_FIXED"

    # Si B2_FIXED tiene mayor P90 Año 1 -> recomienda B2_FIXED
    higher_exc = _make_dummy_exceedance(s_tracker.exceedance.year1.p50_mwh + 50.0, 203.0, sim_cfg, 3.54)
    s_fixed_win = s_fixed.model_copy(update={"exceedance": higher_exc})
    comp_fixed_win = compare_fixed_vs_tracker(s_fixed_win, s_tracker)
    assert comp_fixed_win.recommended_technical_layout_id == "B2_FIXED"


# ---------------------------------------------------------------------------
# 4. Integración offline real sobre CSVs de Torás y phase3_analytics_b2.json
# ---------------------------------------------------------------------------


@pytest.mark.rf("RF-032")
def test_run_phase3_analytics_real_toras_waterfall_pr_and_json_contract() -> None:
    """Ejecuta run_phase3_analytics(REPO_ROOT) y valida phase3_analytics_b2.json sobre los CSV reales de Torás."""
    analytics = run_phase3_analytics(REPO_ROOT)
    out_path = REPO_ROOT / "data" / "processed" / "phase3_analytics_b2.json"
    assert out_path.is_file()

    reloaded = Phase3AnalyticsIntermediate.model_validate(json.loads(out_path.read_text(encoding="utf-8")))
    assert reloaded.model_dump() == analytics.model_dump()

    by_id = {sc.layout_id: sc for sc in reloaded.scenarios}
    assert set(by_id.keys()) == {"B2_FIXED", "B2_TRACKER"}

    for lid, sc in by_id.items():
        # Árbol de 12 etapas y conservación exacta <= 1e-3 kWh
        assert len(sc.loss_tree.steps) == 12
        assert tuple(s.stage_id for s in sc.loss_tree.steps) == EXPECTED_WATERFALL_STAGE_IDS
        sum_losses = sum(s.loss_kwh for s in sc.loss_tree.steps)
        assert abs(sum_losses - (sc.loss_tree.poa_unshaded_energy_kwh - sc.loss_tree.annual_energy_net_kwh)) <= 1e-3

        # PR IEC 61724-1 coherente y en rango físico realista
        expected_pr = (sc.annual_energy_net_kwh / sc.loss_tree.poa_nominal_energy_kwh) * 100.0
        assert sc.performance_ratio_pct == pytest.approx(expected_pr, rel=1e-9)
        assert 75.0 < sc.performance_ratio_pct < 92.0

        # 12 meses cuya suma coincide exactamente con la energía anual neta
        assert len(sc.monthly) == 12
        assert sum(m.energy_net_kwh for m in sc.monthly) == pytest.approx(sc.annual_energy_net_kwh, rel=1e-9)

        # Degradación 30 años estrictamente decreciente con retención final ~87.74 %
        assert sc.exceedance.lifetime_years == 30
        assert len(sc.exceedance.annual_series) == 30
        p50_vals = [e.p50_mwh for e in sc.exceedance.annual_series]
        assert all(p50_vals[i + 1] < p50_vals[i] for i in range(29))
        assert sc.exceedance.year_final_retention_pct == pytest.approx(((1.0 - 0.0045) ** 29) * 100.0, rel=1e-9)

        # Consistencia de horas equivalentes y factores de capacidad
        assert sc.equivalent_hours_dc_h == pytest.approx(sc.specific_yield_kwh_kwp_yr, rel=1e-12)
        assert sc.equivalent_hours_ac_h == pytest.approx(sc.annual_energy_net_kwh / sc.power_kwac, rel=1e-12)
        assert sc.capacity_factor_dc_pct == pytest.approx(
            (sc.annual_energy_net_kwh / (sc.power_kwp * 8760.0)) * 100.0, rel=1e-12
        )
        assert sc.capacity_factor_ac_pct == pytest.approx(
            (sc.annual_energy_net_kwh / (sc.power_kwac * 8760.0)) * 100.0, rel=1e-12
        )
        assert sc.hours_simulated == 8760, f"Horas inesperadas en {lid}"

    # B2_TRACKER supera a B2_FIXED en Torás
    assert by_id["B2_TRACKER"].specific_yield_kwh_kwp_yr > by_id["B2_FIXED"].specific_yield_kwh_kwp_yr
    assert by_id["B2_TRACKER"].annual_energy_net_mwh > by_id["B2_FIXED"].annual_energy_net_mwh
    assert reloaded.comparison.recommended_technical_layout_id == "B2_TRACKER"
    assert reloaded.comparison.annual_energy_p90_gain_pct > 0.0
