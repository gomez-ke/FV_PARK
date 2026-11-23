"""Tests TDD (100 % offline) para T4.3 (RF-042): Flujos de caja a 30 años, KPIs financieros y 12 CSVs."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

import numpy as np
import numpy_financial as npf
import pandas as pd
import pytest
import yaml

from fv_dani.finance.cashflow_model import (
    CASHFLOW_CSV_COLUMNS,
    compute_lcoe_metrics,
    compute_payback_years,
    compute_safe_irr_pct,
    run_phase4_cashflows,
    simulate_scenario_cashflows,
)
from fv_dani.finance.inputs_loader import load_phase4_inputs
from fv_dani.schemas import (
    AnnualCashflowRow,
    CommercialScenarioId,
    ExceedanceLevel,
    Phase4CashflowsIntermediate,
    ScenarioFinancialResult,
)


REPO_ROOT = Path(__file__).resolve().parent.parent


def _load_real_financial_cfg() -> tuple[dict[str, Any], dict[str, Any]]:
    params = yaml.safe_load((REPO_ROOT / "config" / "project_params.yaml").read_text(encoding="utf-8"))
    return copy.deepcopy(params["financial_defaults"]), copy.deepcopy(params["financial_phase4"])


# ---------------------------------------------------------------------------
# Tests unitarios: compute_safe_irr_pct y compute_payback_years (RF-042)
# ---------------------------------------------------------------------------


@pytest.mark.rf("RF-042")
def test_compute_safe_irr_pct_valid_and_edge_cases() -> None:
    """Valida TIR real exacta, filtro de flujos negativos/sin raíz/terminales y cero NaN o complejos."""
    # Caso estándar bien comportado
    cf_valid = [-100.0, 60.0, 60.0]
    irr_pct = compute_safe_irr_pct(cf_valid)
    assert irr_pct is not None
    assert np.isfinite(irr_pct)
    assert irr_pct == pytest.approx(float(npf.irr(cf_valid)) * 100.0, abs=1e-6)

    # Flujos todos negativos, todos positivos, vacíos o suma operativa <= 0 -> None
    assert compute_safe_irr_pct([]) is None
    assert compute_safe_irr_pct([-100.0]) is None
    assert compute_safe_irr_pct([-100.0, -10.0, -5.0]) is None
    assert compute_safe_irr_pct([100.0, 10.0, 5.0]) is None
    assert compute_safe_irr_pct([-100.0, 0.0, 0.0]) is None
    assert compute_safe_irr_pct([-100.0, 20.0, -25.0]) is None

    # Flujo terminal negativo fuerte sin cambio de signo en [-0.95, 10.0] (filtro alineado con Monte Carlo)
    cf_terminal_neg = [-100.0, 80.0, 80.0, -70.0]
    assert compute_safe_irr_pct(cf_terminal_neg) is None

    # Entrada con NaN/inf -> None sin excepción
    assert compute_safe_irr_pct([-100.0, float("nan"), 80.0]) is None
    assert compute_safe_irr_pct([-100.0, float("inf"), 80.0]) is None


@pytest.mark.rf("RF-042")
def test_compute_payback_years_zero_fractional_dip_and_unrecoverable() -> None:
    """Valida payback 0.0, interpolación fraccional, caída post-Año 15, no recuperación y descuento."""
    # Acumulado >= 0 desde t=0 y durante toda la vida -> 0.0
    assert compute_payback_years([0.0, 10.0, 20.0]) == 0.0
    assert compute_payback_years([50.0, 10.0, 10.0]) == 0.0
    assert compute_payback_years([50.0, 10.0, 10.0], wacc_nominal=0.075) == 0.0

    # Interpolación fraccional exacta: -100 -> -60 -> -20 -> +20 => 2 + 20/40 = 2.5
    pb_simple = compute_payback_years([-100.0, 40.0, 40.0, 40.0], wacc_nominal=None)
    assert pb_simple == pytest.approx(2.5, rel=1e-12)

    # Con WACC == 0.0 coincide exactamente con payback simple
    pb_disc_zero = compute_payback_years([-100.0, 40.0, 40.0, 40.0], wacc_nominal=0.0)
    assert pb_disc_zero == pytest.approx(pb_simple, rel=1e-12)

    # Con WACC > 0 el payback descontado es estrictamente mayor que el simple
    pb_disc_pos = compute_payback_years([-100.0, 40.0, 40.0, 40.0, 40.0], wacc_nominal=0.075)
    assert pb_disc_pos is not None
    assert pb_disc_pos > pb_simple

    # Cruce temprano que vuelve a caer por debajo de 0 en Año 15 y se recupera en Año 16
    cf_dip_recover = [-100.0] + [10.0] * 14 + [-60.0, 40.0, 20.0]
    # Acumulado: t=14 -> +40; t=15 -> -20; t=16 -> +20 => 15 + 20/40 = 15.5
    assert compute_payback_years(cf_dip_recover) == pytest.approx(15.5, rel=1e-12)

    # Cruce temprano que cae bajo 0 en Año 15 y NO se vuelve a recuperar -> None
    cf_dip_never_recover = [-100.0] + [10.0] * 14 + [-80.0, 10.0, 10.0]
    assert compute_payback_years(cf_dip_never_recover) is None

    # Nunca recupera -> None
    assert compute_payback_years([-100.0, 10.0, 10.0]) is None
    assert compute_payback_years([]) is None


# ---------------------------------------------------------------------------
# Casos límite del motor simulate_scenario_cashflows (RF-042)
# ---------------------------------------------------------------------------


@pytest.mark.rf("RF-042")
def test_simulate_scenario_edge_cases_wacc_zero_price_zero_and_energy_zero() -> None:
    """Verifica casos límite: WACC == 0.0, precio 0 €/MWh y energía 0 MWh sin ZeroDivisionError ni NaN."""
    fin_def, fin_p4 = _load_real_financial_cfg()
    energy_30yr = np.array([412.0 * (0.9955**i) for i in range(30)], dtype=np.float64)

    # 1. WACC == 0.0: VAN == suma algebraica FCF y payback descontado == payback simple
    res_wacc0, rows_wacc0 = simulate_scenario_cashflows(
        layout_id="B2_TRACKER",
        structure_type="TRACKER_1AX_NS_1V",
        power_kwp=211.12,
        power_kwac=175.9333,
        parcel_area_ha=0.6855,
        evacuation_mt_length_m=3004.087,
        energy_series_mwh=energy_30yr,
        commercial_scenario=CommercialScenarioId.AUTOCONSUMO_LOCAL,
        exceedance_level=ExceedanceLevel.P50,
        fin_defaults=fin_def,
        fin_phase4=fin_p4,
        wacc_nominal_override=0.0,
    )
    assert len(rows_wacc0) == 31
    assert res_wacc0.wacc_nominal_pct == 0.0
    assert res_wacc0.npv_eur == pytest.approx(res_wacc0.total_fcf_30yr_eur, rel=1e-12)
    assert res_wacc0.npv_eur == pytest.approx(sum(r.fcf_eur for r in rows_wacc0), rel=1e-12)
    assert all(r.discount_factor == 1.0 for r in rows_wacc0)
    assert res_wacc0.payback_simple_years is not None
    assert res_wacc0.payback_discounted_years == pytest.approx(res_wacc0.payback_simple_years, rel=1e-12)

    # 2. Precio 0,0 €/MWh (price_mult == 0.0): VAN < 0, TIR is None, paybacks None
    res_p0, rows_p0 = simulate_scenario_cashflows(
        layout_id="B2_TRACKER",
        structure_type="TRACKER_1AX_NS_1V",
        power_kwp=211.12,
        power_kwac=175.9333,
        parcel_area_ha=0.6855,
        evacuation_mt_length_m=3004.087,
        energy_series_mwh=energy_30yr,
        commercial_scenario=CommercialScenarioId.PPA_10Y_MERCHANT_20Y,
        exceedance_level=ExceedanceLevel.P50,
        fin_defaults=fin_def,
        fin_phase4=fin_p4,
        price_mult=0.0,
    )
    assert res_p0.total_revenue_30yr_eur == 0.0
    assert res_p0.total_ivpee_30yr_eur == 0.0
    assert res_p0.npv_eur < 0.0
    assert res_p0.irr_pct is None
    assert res_p0.payback_simple_years is None
    assert res_p0.payback_discounted_years is None
    assert len(rows_p0) == 31

    # 3. Energía nula (0,0 MWh en los 30 años): LCOE pre/post = None sin ZeroDivisionError ni NaN
    zero_energy = np.zeros(30, dtype=np.float64)
    res_e0, rows_e0 = simulate_scenario_cashflows(
        layout_id="B2_FIXED",
        structure_type="FIXED_SOUTH_2V",
        power_kwp=203.0,
        power_kwac=169.1667,
        parcel_area_ha=0.6855,
        evacuation_mt_length_m=3004.087,
        energy_series_mwh=zero_energy,
        commercial_scenario=CommercialScenarioId.AUTOCONSUMO_LOCAL,
        exceedance_level=ExceedanceLevel.P50,
        fin_defaults=fin_def,
        fin_phase4=fin_p4,
    )
    assert res_e0.total_energy_30yr_mwh == 0.0
    assert res_e0.discounted_energy_30yr_mwh == 0.0
    assert res_e0.lcoe_pre_tax_eur_per_mwh is None
    assert res_e0.lcoe_eur_per_mwh is None
    assert res_e0.irr_pct is None
    assert res_e0.payback_simple_years is None
    assert res_e0.payback_discounted_years is None
    assert all(np.isfinite(r.effective_price_eur_per_mwh) for r in rows_e0)
    # También validar compute_lcoe_metrics directo con energía cero
    e_disc, lcoe_pre, lcoe_post = compute_lcoe_metrics(res_e0.capex, rows_e0, wacc_nominal=0.075)
    assert e_disc == 0.0
    assert lcoe_pre is None
    assert lcoe_post is None


@pytest.mark.rf("RF-042")
def test_simulate_scenario_financial_identities_pi_npv_and_p90_vs_p50() -> None:
    """Verifica identidades financieras fundamentales: FCFF anual, reposición Año 15, PI vs VAN y VAN(P90) <= VAN(P50)."""
    loaded = load_phase4_inputs(REPO_ROOT)
    tracker_p3 = loaded.scenarios_phase3_by_layout["B2_TRACKER"]

    for cs in CommercialScenarioId:
        res_p50, rows_p50 = simulate_scenario_cashflows(
            layout_id="B2_TRACKER",
            structure_type=tracker_p3.structure_type,
            power_kwp=tracker_p3.power_kwp,
            power_kwac=tracker_p3.power_kwac,
            parcel_area_ha=loaded.verified_inputs.parcel_area_ha,
            evacuation_mt_length_m=loaded.verified_inputs.evacuation_mt_length_m,
            energy_series_mwh=loaded.energy_series_by_layout["B2_TRACKER"][ExceedanceLevel.P50],
            commercial_scenario=cs,
            exceedance_level=ExceedanceLevel.P50,
            fin_defaults=loaded.fin_defaults,
            fin_phase4=loaded.fin_phase4,
        )
        res_p90, _ = simulate_scenario_cashflows(
            layout_id="B2_TRACKER",
            structure_type=tracker_p3.structure_type,
            power_kwp=tracker_p3.power_kwp,
            power_kwac=tracker_p3.power_kwac,
            parcel_area_ha=loaded.verified_inputs.parcel_area_ha,
            evacuation_mt_length_m=loaded.verified_inputs.evacuation_mt_length_m,
            energy_series_mwh=loaded.energy_series_by_layout["B2_TRACKER"][ExceedanceLevel.P90],
            commercial_scenario=cs,
            exceedance_level=ExceedanceLevel.P90,
            fin_defaults=loaded.fin_defaults,
            fin_phase4=loaded.fin_phase4,
        )

        assert isinstance(res_p50, ScenarioFinancialResult)
        assert len(rows_p50) == 31
        assert all(isinstance(r, AnnualCashflowRow) for r in rows_p50)

        # Coherencia anual: fcf == ebitda - corporate_tax - capex_year y reposición exactamente en Año 15
        for row in rows_p50[1:]:
            assert row.fcf_eur == pytest.approx(
                row.ebitda_eur - row.corporate_tax_eur - row.capex_year_eur, abs=1e-9
            )
            if row.year == 15:
                assert row.capex_year_eur == pytest.approx(
                    res_p50.capex.inverter_replacement_nominal_eur, rel=1e-12
                )
            else:
                assert row.capex_year_eur == 0.0

        # Identidad PI > 1.0 <=> VAN > 0.0
        assert res_p50.profitability_index is not None
        assert (res_p50.profitability_index > 1.0) == (res_p50.npv_eur > 0.0)
        assert res_p90.profitability_index is not None
        assert (res_p90.profitability_index > 1.0) == (res_p90.npv_eur > 0.0)

        # Identidad exacta LCOE post-impuestos vs VAN:
        # PV(Ingresos) - E_disc * LCOE_post_tax == VAN
        pv_rev = sum(r.gross_revenue_eur * r.discount_factor for r in rows_p50[1:])
        assert res_p50.lcoe_eur_per_mwh is not None
        assert res_p50.lcoe_pre_tax_eur_per_mwh is not None
        assert res_p50.lcoe_eur_per_mwh >= res_p50.lcoe_pre_tax_eur_per_mwh - 1e-12
        assert pv_rev - res_p50.discounted_energy_30yr_mwh * res_p50.lcoe_eur_per_mwh == pytest.approx(
            res_p50.npv_eur, abs=1e-6
        )

        # VAN(P90) <= VAN(P50)
        assert res_p90.npv_eur <= res_p50.npv_eur


# ---------------------------------------------------------------------------
# Integración real sobre Torás: 12 escenarios, 12 CSVs y JSON intermedio
# ---------------------------------------------------------------------------


@pytest.mark.rf("RF-042")
def test_run_phase4_cashflows_integration_real_toras_12_scenarios_and_csvs() -> None:
    """Ejecuta run_phase4_cashflows(REPO_ROOT), valida 12 CSV (31 filas, 27 cols, 0 NaN) y phase4_cashflows_summary.json."""
    intermediate = run_phase4_cashflows(REPO_ROOT)
    assert isinstance(intermediate, Phase4CashflowsIntermediate)
    assert len(intermediate.scenarios) == 12

    summary_path = REPO_ROOT / "data" / "processed" / "phase4_cashflows_summary.json"
    assert summary_path.is_file()
    persisted = Phase4CashflowsIntermediate.model_validate(
        json.loads(summary_path.read_text(encoding="utf-8"))
    )
    assert len(persisted.scenarios) == 12
    assert all(not s.layout_id.startswith("B1") for s in persisted.scenarios)

    expected_csv_names = {
        f"data/processed/phase4_cashflows_{layout_slug}_{scenario_slug}_{ex_slug}.csv"
        for layout_slug in ("b2_fixed", "b2_tracker")
        for scenario_slug in ("ppa", "merchant", "autoconsumo")
        for ex_slug in ("p50", "p90")
    }
    actual_csv_names = {s.cashflow_csv_path for s in persisted.scenarios}
    assert actual_csv_names == expected_csv_names

    # Validar todos los 12 CSV generados en disco
    for sc in persisted.scenarios:
        csv_file = REPO_ROOT / sc.cashflow_csv_path
        assert csv_file.is_file(), f"Falta CSV de flujos de caja: {csv_file}"
        df = pd.read_csv(csv_file)
        assert tuple(df.columns) == CASHFLOW_CSV_COLUMNS
        assert len(df.columns) == 27
        assert len(df) == 31
        assert list(df["year"]) == list(range(31))
        numeric_vals = df.to_numpy(dtype=np.float64)
        assert np.all(np.isfinite(numeric_vals)), f"NaN o inf detectado en {csv_file}"
        assert float(df.loc[df["year"] == 0, "capex_year_eur"].iloc[0]) == pytest.approx(
            sc.capex.total_capex_year0_eur, rel=1e-9
        )
        assert float(df.loc[df["year"] == 15, "capex_year_eur"].iloc[0]) == pytest.approx(
            sc.capex.inverter_replacement_nominal_eur, rel=1e-9
        )
        assert float(df["cumulative_discounted_fcf_eur"].iloc[-1]) == pytest.approx(
            sc.npv_eur, abs=1e-4
        )

    # Coherencia económica sobre los datos reales de Torás
    by_key = {(s.layout_id, s.commercial_scenario, s.exceedance_level): s for s in persisted.scenarios}
    for lid in ("B2_FIXED", "B2_TRACKER"):
        for cs in CommercialScenarioId:
            s_p50 = by_key[(lid, cs, ExceedanceLevel.P50)]
            s_p90 = by_key[(lid, cs, ExceedanceLevel.P90)]
            assert s_p90.npv_eur <= s_p50.npv_eur
            assert s_p50.profitability_index is not None
            assert (s_p50.profitability_index > 1.0) == (s_p50.npv_eur > 0.0)

        # Impacto decisivo de la línea MT de 3,00 km: PPA y Merchant en pérdidas vs Autoconsumo rentable
        ppa_p50 = by_key[(lid, CommercialScenarioId.PPA_10Y_MERCHANT_20Y, ExceedanceLevel.P50)]
        merch_p50 = by_key[(lid, CommercialScenarioId.MERCHANT_100, ExceedanceLevel.P50)]
        auto_p50 = by_key[(lid, CommercialScenarioId.AUTOCONSUMO_LOCAL, ExceedanceLevel.P50)]

        assert ppa_p50.capex.evacuation_share_of_capex_pct > 40.0
        assert ppa_p50.npv_eur < 0.0
        assert merch_p50.npv_eur < 0.0
        assert auto_p50.npv_eur > 0.0
        assert auto_p50.irr_pct is not None and auto_p50.irr_pct > auto_p50.wacc_nominal_pct
        assert auto_p50.payback_simple_years is not None
        assert auto_p50.payback_discounted_years is not None
        assert auto_p50.payback_discounted_years >= auto_p50.payback_simple_years
