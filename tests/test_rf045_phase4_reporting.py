"""Tests TDD para T4.6: 4 Figuras matplotlib e Informe Didáctico Obligatorio Final de Fase 4 (RF-045)."""

from __future__ import annotations

import json
from pathlib import Path
import re
from typing import Any, Dict, List, Optional
import warnings

import numpy as np
import pandas as pd
import pytest

from fv_dani.finance.phase4_reporting import (
    CANONICAL_FIGURE_REL_PATHS,
    DIDACTIC_REPORT_REL_PATH,
    generate_phase4_didactic_report,
    generate_phase4_figures,
    run_phase4_reporting,
)
from fv_dani.regulatory.ogc_clients import compute_sha256
from fv_dani.schemas import (
    CapexBreakdown,
    CommercialScenarioId,
    DistributionStats,
    ExceedanceLevel,
    Gate4Assessment,
    Gate4CriterionEvaluation,
    GateVerdict,
    LayoutEconomicComparisonItem,
    MarketAssumptionRecord,
    MonteCarloResult,
    OpexYear1Breakdown,
    Phase4Summary,
    Phase4VerifiedInputsSummary,
    ScenarioFinancialResult,
    TornadoAnalysisResult,
    TornadoSensitivityItem,
)


REPO_ROOT = Path(__file__).resolve().parents[1]
PNG_MAGIC = b"\x89PNG\r\n\x1a\n"

_CASHFLOW_COLUMNS: List[str] = [
    "year",
    "energy_mwh",
    "effective_price_eur_per_mwh",
    "gross_revenue_eur",
    "revenue_self_consumed_eur",
    "revenue_surplus_eur",
    "ivpee_tax_eur",
    "opex_om_eur",
    "opex_insurance_eur",
    "opex_asset_mgmt_eur",
    "opex_land_lease_eur",
    "opex_ibi_bice_eur",
    "total_opex_eur",
    "ebitda_eur",
    "depreciation_eur",
    "ebit_eur",
    "bin_pool_start_eur",
    "bin_applied_eur",
    "bin_pool_end_eur",
    "taxable_income_eur",
    "corporate_tax_eur",
    "capex_year_eur",
    "fcf_eur",
    "cumulative_fcf_eur",
    "discount_factor",
    "discounted_fcf_eur",
    "cumulative_discounted_fcf_eur",
]


def _fmt_es(value: float, decimals: int = 2) -> str:
    raw = f"{float(value):,.{decimals}f}"
    return raw.replace(",", "__TMP__").replace(".", ",").replace("__TMP__", ".")


def _write_synthetic_cashflow_csv(
    csv_path: Path,
    *,
    capex0: float,
    inv_rep_nom: float,
    inv_rep_year: int,
    annual_fcf: float,
    wacc: float = 0.08,
    lifetime: int = 30,
) -> None:
    """Escribe un CSV sintético de 31 filas (year 0..30) con las 27 columnas exactas de Fase 4."""
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    rows: List[Dict[str, float | int]] = []
    cum_fcf = 0.0
    cum_disc = 0.0
    for yr in range(0, lifetime + 1):
        df = 1.0 / ((1.0 + wacc) ** yr)
        if yr == 0:
            fcf = -capex0
            capex_y = capex0
            energy = 0.0
            price = 0.0
            rev = 0.0
            opex = 0.0
        else:
            capex_y = inv_rep_nom if yr == inv_rep_year else 0.0
            fcf = annual_fcf - capex_y
            energy = 450.0 * (0.995 ** (yr - 1))
            price = 52.0 if annual_fcf < 15_000 else 112.0
            rev = energy * price
            opex = 8_500.0 * (1.02 ** (yr - 1))
        cum_fcf += fcf
        disc_fcf = fcf * df
        cum_disc += disc_fcf
        rows.append(
            {
                "year": yr,
                "energy_mwh": energy,
                "effective_price_eur_per_mwh": price,
                "gross_revenue_eur": rev,
                "revenue_self_consumed_eur": 0.0,
                "revenue_surplus_eur": 0.0,
                "ivpee_tax_eur": rev * 0.07 if annual_fcf < 15_000 else 0.0,
                "opex_om_eur": opex * 0.5,
                "opex_insurance_eur": opex * 0.15,
                "opex_asset_mgmt_eur": opex * 0.15,
                "opex_land_lease_eur": opex * 0.10,
                "opex_ibi_bice_eur": opex * 0.10,
                "total_opex_eur": opex,
                "ebitda_eur": rev - opex,
                "depreciation_eur": (capex0 / 20.0) if 1 <= yr <= 20 else 0.0,
                "ebit_eur": rev - opex - ((capex0 / 20.0) if 1 <= yr <= 20 else 0.0),
                "bin_pool_start_eur": 0.0,
                "bin_applied_eur": 0.0,
                "bin_pool_end_eur": 0.0,
                "taxable_income_eur": max(0.0, rev - opex),
                "corporate_tax_eur": max(0.0, (rev - opex) * 0.25) if annual_fcf >= 15_000 else 0.0,
                "capex_year_eur": capex_y,
                "fcf_eur": fcf,
                "cumulative_fcf_eur": cum_fcf,
                "discount_factor": df,
                "discounted_fcf_eur": disc_fcf,
                "cumulative_discounted_fcf_eur": cum_disc,
            }
        )
    pd.DataFrame(rows, columns=_CASHFLOW_COLUMNS).to_csv(csv_path, index=False)


def _build_synthetic_phase4_fixture(
    tmp_path: Path,
    *,
    zero_dispersion_mc: bool = False,
) -> Phase4Summary:
    """Construye un Phase4Summary sintético completo (sin datos de Torás) + CSVs en tmp_path.

    Incluye deliberadamente escenarios con irr_pct=None, payback=None y montecarlo_ppa.irr_stats=None
    para verificar el manejo seguro sin 'None' literal ni errores matplotlib.
    """
    verified = Phase4VerifiedInputsSummary(
        cadastral_reference_20="99999A001000010000ZZ",
        municipality_name="VILLATEST",
        province_name="TERUEL",
        autonomous_community="Aragón",
        parcel_area_ha=1.2500,
        evacuation_mt_length_m=1850.0,
        evacuation_mt_target="Línea MT Sintética way/999999",
        evacuation_mt_crossed_layers_count=6,
        lifetime_years=30,
        wacc_nominal_pct=8.0,
        ppa_duration_years=10,
        ivpee_tax_rate_pct=7.0,
        corporate_tax_rate_pct=25.0,
        b2_fixed_power_kwp=280.0,
        b2_fixed_power_kwac=233.33,
        b2_fixed_year1_p50_mwh=490.0,
        b2_fixed_year1_p90_mwh=455.0,
        b2_fixed_lifetime_p50_mwh=13800.0,
        b2_fixed_lifetime_p90_mwh=13050.0,
        b2_fixed_sigma_lifetime_pct=4.10,
        b2_tracker_power_kwp=310.0,
        b2_tracker_power_kwac=258.33,
        b2_tracker_year1_p50_mwh=575.0,
        b2_tracker_year1_p90_mwh=534.0,
        b2_tracker_lifetime_p50_mwh=16150.0,
        b2_tracker_lifetime_p90_mwh=15270.0,
        b2_tracker_sigma_lifetime_pct=4.15,
    )

    # Exactamente 40 supuestos de mercado incluyendo las claves de precios reales para líneas de referencia
    price_overrides = {
        0: ("financial_defaults.wacc_nominal", "WACC nominal sintético", 0.08, "proporción anual", "financial_defaults"),
        26: ("financial_phase4.prices.ppa_price_eur_per_mwh", "Precio PPA sintético", 52.0, "€/MWh", "financial_phase4.prices"),
        27: ("financial_phase4.prices.ppa_escalation_pct", "Escalado PPA sintético", 0.0, "%/año", "financial_phase4.prices"),
        28: ("financial_phase4.prices.merchant_price_eur_per_mwh", "Precio Merchant sintético", 45.0, "€/MWh", "financial_phase4.prices"),
        29: ("financial_phase4.prices.merchant_escalation_pct", "Escalado Merchant sintético", 1.5, "%/año", "financial_phase4.prices"),
        30: ("financial_phase4.prices.self_consumption_tariff_eur_per_mwh", "Tarifa autoconsumo sintética", 122.0, "€/MWh", "financial_phase4.prices"),
        31: ("financial_phase4.prices.self_consumption_surplus_eur_per_mwh", "Excedentes autoconsumo sintéticos", 38.0, "€/MWh", "financial_phase4.prices"),
        32: ("financial_phase4.prices.self_consumption_ratio", "Ratio autoconsumo sintético", 0.80, "proporción (0-1)", "financial_phase4.prices"),
    }
    assumptions: List[MarketAssumptionRecord] = []
    for idx in range(40):
        if idx in price_overrides:
            pkey, lbl, val, unit, sec = price_overrides[idx]
        else:
            pkey = f"financial_phase4.synth.param_{idx:02d}"
            lbl = f"Supuesto sintético de mercado {idx:02d}"
            val = float(idx + 1) * 1.25
            unit = "€/kWp"
            sec = "financial_phase4.capex"
        assumptions.append(
            MarketAssumptionRecord(
                parameter_key=pkey,
                label=lbl,
                value=val,
                unit=unit,
                classification="assumption_market_benchmark",
                yaml_section=sec,
                rationale=f"Justificación sintética del supuesto {idx:02d}.",
            )
        )

    scenarios: List[ScenarioFinancialResult] = []
    slug_map = {
        CommercialScenarioId.PPA_10Y_MERCHANT_20Y: "ppa",
        CommercialScenarioId.MERCHANT_100: "merchant",
        CommercialScenarioId.AUTOCONSUMO_LOCAL: "autoconsumo",
    }

    for layout_id in ("B2_FIXED", "B2_TRACKER"):
        is_trk = layout_id == "B2_TRACKER"
        kwp = verified.b2_tracker_power_kwp if is_trk else verified.b2_fixed_power_kwp
        kwac = verified.b2_tracker_power_kwac if is_trk else verified.b2_fixed_power_kwac
        for cs in CommercialScenarioId:
            is_auto = cs == CommercialScenarioId.AUTOCONSUMO_LOCAL
            modules = kwp * 210.0
            inverters = kwp * 90.0
            structure = kwp * (200.0 if is_trk else 110.0)
            bos = kwp * 185.0
            ct = 30_000.0
            direct = modules + inverters + structure + bos + ct
            eng = direct * 0.06
            evac_mt = 0.0 if is_auto else verified.evacuation_mt_length_m * 60.0
            evac_csm = 0.0 if is_auto else 28_000.0
            evac_sc = 11_000.0 if is_auto else 0.0
            evac_tot = evac_mt + evac_csm + evac_sc
            cont = (direct + eng + evac_tot) * 0.05
            pem = (direct + evac_tot) * 0.75
            icio = pem * 0.04
            capex0 = direct + eng + evac_tot + cont + icio
            inv_rep_real = kwp * 70.0
            inv_rep_nom = inv_rep_real * (1.02 ** 14)

            capex = CapexBreakdown(
                layout_id=layout_id,
                commercial_scenario=cs,
                power_kwp=kwp,
                modules_eur=modules,
                inverters_eur=inverters,
                structure_eur=structure,
                bos_civil_fencing_eur=bos,
                ct_transformer_eur=ct,
                direct_epc_plant_eur=direct,
                engineering_dev_eur=eng,
                evacuation_mt_line_eur=evac_mt,
                evacuation_csm_eur=evac_csm,
                self_consumption_connection_eur=evac_sc,
                evacuation_total_eur=evac_tot,
                contingency_eur=cont,
                icio_base_pem_eur=pem,
                icio_tax_eur=icio,
                total_capex_year0_eur=capex0,
                total_capex_eur_per_kwp=capex0 / kwp,
                evacuation_share_of_capex_pct=(evac_tot / capex0) * 100.0,
                inverter_replacement_year=15,
                inverter_replacement_real_eur=inv_rep_real,
                inverter_replacement_nominal_eur=inv_rep_nom,
            )

            om = kwp * (23.0 if is_trk else 17.0)
            ins = kwp * 5.5
            mgmt = 650.0 if is_auto else 1900.0
            lease = 2250.0
            ibi = kwp * 4.0
            opex_tot = om + ins + mgmt + lease + ibi
            opex1 = OpexYear1Breakdown(
                om_eur=om,
                insurance_eur=ins,
                asset_mgmt_eur=mgmt,
                land_lease_eur=lease,
                ibi_bice_eur=ibi,
                total_opex_year1_eur=opex_tot,
                total_opex_year1_eur_per_kwp=opex_tot / kwp,
            )

            for ex in ExceedanceLevel:
                is_p90 = ex == ExceedanceLevel.P90
                e30 = (
                    (verified.b2_tracker_lifetime_p90_mwh if is_p90 else verified.b2_tracker_lifetime_p50_mwh)
                    if is_trk
                    else (verified.b2_fixed_lifetime_p90_mwh if is_p90 else verified.b2_fixed_lifetime_p50_mwh)
                )
                edisc = e30 * 0.40
                csv_rel = f"data/processed/phase4_cashflows_{layout_id.lower()}_{slug_map[cs]}_{ex.value.lower()}.csv"

                if is_auto:
                    npv = (165_000.0 if is_trk else 135_000.0) * (0.85 if is_p90 else 1.0)
                    irr: Optional[float] = (14.20 if is_trk else 13.50) - (0.80 if is_p90 else 0.0)
                    pb_s: Optional[float] = (6.80 if is_trk else 7.10) + (0.45 if is_p90 else 0.0)
                    pb_d: Optional[float] = (10.40 if is_trk else 10.90) + (0.95 if is_p90 else 0.0)
                    lcoe_pre = 71.50 + (3.20 if is_p90 else 0.0)
                    lcoe_post = 88.40 + (3.80 if is_p90 else 0.0)
                    annual_fcf = 38_000.0 if is_trk else 33_000.0
                else:
                    # Escenarios de venta a red con TIR=None y Payback=None para validar manejo seguro
                    penalty = 12_000.0 if cs == CommercialScenarioId.MERCHANT_100 else 0.0
                    npv = -((285_000.0 if is_trk else 268_000.0) + penalty + (14_000.0 if is_p90 else 0.0))
                    irr = None
                    pb_s = None
                    pb_d = None
                    lcoe_pre = (114.20 if is_trk else 121.80) + (6.50 if is_p90 else 0.0)
                    lcoe_post = lcoe_pre + 3.60
                    annual_fcf = 6_500.0 if is_trk else 5_500.0

                _write_synthetic_cashflow_csv(
                    tmp_path / csv_rel,
                    capex0=capex0,
                    inv_rep_nom=inv_rep_nom,
                    inv_rep_year=15,
                    annual_fcf=annual_fcf,
                    wacc=0.08,
                    lifetime=30,
                )

                scenarios.append(
                    ScenarioFinancialResult(
                        scenario_key=f"{layout_id}_{cs.value}_{ex.value}",
                        layout_id=layout_id,
                        commercial_scenario=cs,
                        exceedance_level=ex,
                        power_kwp=kwp,
                        power_kwac=kwac,
                        wacc_nominal_pct=8.0,
                        total_energy_30yr_mwh=e30,
                        discounted_energy_30yr_mwh=edisc,
                        capex=capex,
                        opex_year1=opex1,
                        total_revenue_30yr_eur=1_650_000.0 if is_auto else 690_000.0,
                        total_ivpee_30yr_eur=4_800.0 if is_auto else 48_300.0,
                        total_opex_30yr_eur=410_000.0,
                        total_corporate_tax_30yr_eur=235_000.0 if is_auto else 0.0,
                        total_fcf_30yr_eur=780_000.0 if is_auto else -240_000.0,
                        lcoe_pre_tax_eur_per_mwh=lcoe_pre,
                        lcoe_eur_per_mwh=lcoe_post,
                        npv_eur=npv,
                        irr_pct=irr,
                        payback_simple_years=pb_s,
                        payback_discounted_years=pb_d,
                        profitability_index=1.0 + npv / capex0,
                        cashflow_csv_path=csv_rel,
                    )
                )

    sc_idx = {(s.layout_id, s.commercial_scenario, s.exceedance_level): s for s in scenarios}
    comparisons: List[LayoutEconomicComparisonItem] = []
    for cs in CommercialScenarioId:
        for ex in ExceedanceLevel:
            sf = sc_idx[("B2_FIXED", cs, ex)]
            st = sc_idx[("B2_TRACKER", cs, ex)]
            comparisons.append(
                LayoutEconomicComparisonItem(
                    commercial_scenario=cs,
                    exceedance_level=ex,
                    fixed_capex_eur=sf.capex.total_capex_year0_eur,
                    tracker_capex_eur=st.capex.total_capex_year0_eur,
                    delta_capex_eur=st.capex.total_capex_year0_eur - sf.capex.total_capex_year0_eur,
                    fixed_lcoe_eur_per_mwh=sf.lcoe_eur_per_mwh,
                    tracker_lcoe_eur_per_mwh=st.lcoe_eur_per_mwh,
                    delta_lcoe_eur_per_mwh=(st.lcoe_eur_per_mwh or 0.0) - (sf.lcoe_eur_per_mwh or 0.0),
                    fixed_npv_eur=sf.npv_eur,
                    tracker_npv_eur=st.npv_eur,
                    delta_npv_eur=st.npv_eur - sf.npv_eur,
                    fixed_irr_pct=sf.irr_pct,
                    tracker_irr_pct=st.irr_pct,
                    better_npv_layout_id="B2_TRACKER" if st.npv_eur > sf.npv_eur else "B2_FIXED",
                )
            )

    def _make_tornado(cs: CommercialScenarioId, base_npv: float, swings: List[tuple[str, str, float, bool]]) -> TornadoAnalysisResult:
        items: List[TornadoSensitivityItem] = []
        for vkey, vlbl, sw, pos_corr in swings:
            half = sw / 2.0
            low_in = base_npv - half if pos_corr else base_npv + half
            high_in = base_npv + half if pos_corr else base_npv - half
            items.append(
                TornadoSensitivityItem(
                    variable_key=vkey,
                    variable_label=vlbl,
                    delta_pct=20.0,
                    base_npv_eur=base_npv,
                    npv_low_input_eur=low_in,
                    npv_high_input_eur=high_in,
                    min_npv_eur=min(low_in, high_in),
                    max_npv_eur=max(low_in, high_in),
                    swing_eur=sw,
                )
            )
        return TornadoAnalysisResult(
            layout_id="B2_TRACKER",
            commercial_scenario=cs,
            exceedance_level=ExceedanceLevel.P50,
            delta_pct=20.0,
            base_npv_eur=base_npv,
            items=items,
        )

    base_ppa_npv = sc_idx[("B2_TRACKER", CommercialScenarioId.PPA_10Y_MERCHANT_20Y, ExceedanceLevel.P50)].npv_eur
    base_auto_npv = sc_idx[("B2_TRACKER", CommercialScenarioId.AUTOCONSUMO_LOCAL, ExceedanceLevel.P50)].npv_eur

    tornado_ppa = _make_tornado(
        CommercialScenarioId.PPA_10Y_MERCHANT_20Y,
        base_ppa_npv,
        [
            ("electricity_price", "Precio electricidad (PPA / Merchant / Tarifa)", 95_000.0, True),
            ("annual_energy", "Producción energética anual (30 años)", 95_000.0, True),
            ("plant_capex", "CAPEX planta EPC e ingeniería", 88_000.0, False),
            ("evacuation_capex", "CAPEX evacuación MT / acometida", 62_000.0, False),
            ("opex", "OPEX operativo anual", 54_000.0, False),
            ("wacc", "Tasa de descuento WACC", 15_000.0, False),
        ],
    )
    tornado_auto = _make_tornado(
        CommercialScenarioId.AUTOCONSUMO_LOCAL,
        base_auto_npv,
        [
            ("electricity_price", "Precio electricidad (PPA / Merchant / Tarifa)", 185_000.0, True),
            ("annual_energy", "Producción energética anual (30 años)", 185_000.0, True),
            ("wacc", "Tasa de descuento WACC", 118_000.0, False),
            ("plant_capex", "CAPEX planta EPC e ingeniería", 79_000.0, False),
            ("opex", "OPEX operativo anual", 42_000.0, False),
            ("evacuation_capex", "CAPEX evacuación MT / acometida", 4_400.0, False),
        ],
    )

    # Muestras Monte Carlo sintéticas
    n_mc = 500
    rng = np.random.default_rng(7)
    if zero_dispersion_mc:
        ppa_npv_arr = np.full(n_mc, base_ppa_npv, dtype=float)
        auto_npv_arr = np.full(n_mc, base_auto_npv, dtype=float)
        ppa_lcoe_arr = np.full(n_mc, 117.80, dtype=float)
        auto_lcoe_arr = np.full(n_mc, 88.40, dtype=float)
        auto_irr_arr = np.full(n_mc, 14.20, dtype=float)
    else:
        ppa_npv_arr = rng.normal(base_ppa_npv, 35_000.0, n_mc)
        auto_npv_arr = rng.normal(base_auto_npv, 55_000.0, n_mc)
        ppa_lcoe_arr = rng.normal(118.0, 6.5, n_mc)
        auto_lcoe_arr = rng.normal(89.0, 5.2, n_mc)
        auto_irr_arr = rng.normal(14.0, 2.2, n_mc)

    ppa_irr_arr = np.full(n_mc, np.nan, dtype=float)
    mc_csv_rel = "data/processed/phase4_montecarlo_samples.csv"
    mc_csv_abs = tmp_path / mc_csv_rel
    mc_csv_abs.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(
        {
            "iteration": np.arange(1, n_mc + 1),
            "ppa_npv_eur": ppa_npv_arr,
            "ppa_irr_pct": ppa_irr_arr,
            "ppa_lcoe_eur_per_mwh": ppa_lcoe_arr,
            "autoconsumo_npv_eur": auto_npv_arr,
            "autoconsumo_irr_pct": auto_irr_arr,
            "autoconsumo_lcoe_eur_per_mwh": auto_lcoe_arr,
        }
    ).to_csv(mc_csv_abs, index=False)

    def _stats(arr: np.ndarray) -> DistributionStats:
        return DistributionStats(
            mean=float(np.mean(arr)),
            std=float(np.std(arr)),
            p10=float(np.percentile(arr, 10)),
            p50=float(np.percentile(arr, 50)),
            p90=float(np.percentile(arr, 90)),
            min_val=float(np.min(arr)),
            max_val=float(np.max(arr)),
        )

    mc_ppa = MonteCarloResult(
        layout_id="B2_TRACKER",
        commercial_scenario=CommercialScenarioId.PPA_10Y_MERCHANT_20Y,
        n_iterations=n_mc,
        seed=42,
        energy_sigma_used_pct=4.15,
        price_sigma_pct=15.0,
        npv_stats=_stats(ppa_npv_arr),
        lcoe_stats=_stats(ppa_lcoe_arr),
        irr_stats=None,
        valid_irr_count=0,
        invalid_irr_count=n_mc,
        prob_npv_positive_pct=float(np.mean(ppa_npv_arr > 0.0) * 100.0),
        prob_irr_gt_wacc_pct=0.0,
        samples_csv_path=mc_csv_rel,
    )
    mc_auto = MonteCarloResult(
        layout_id="B2_TRACKER",
        commercial_scenario=CommercialScenarioId.AUTOCONSUMO_LOCAL,
        n_iterations=n_mc,
        seed=42,
        energy_sigma_used_pct=4.15,
        price_sigma_pct=15.0,
        npv_stats=_stats(auto_npv_arr),
        lcoe_stats=_stats(auto_lcoe_arr),
        irr_stats=_stats(auto_irr_arr),
        valid_irr_count=n_mc,
        invalid_irr_count=0,
        prob_npv_positive_pct=float(np.mean(auto_npv_arr > 0.0) * 100.0),
        prob_irr_gt_wacc_pct=float(np.mean(auto_irr_arr > 8.0) * 100.0),
        samples_csv_path=mc_csv_rel,
    )

    ppa_criteria = [
        Gate4CriterionEvaluation(
            criterion_name=f"Criterio Base {i}",
            verdict=GateVerdict.NO_GO,
            measured_value="N/A (sin TIR real)" if i == 2 else f"Valor sintético {i}",
            threshold_reference="Umbral sintético",
            justification=f"Justificación sintética base {i}.",
        )
        for i in range(1, 6)
    ]
    auto_criteria = [
        Gate4CriterionEvaluation(
            criterion_name=f"Criterio Autoconsumo {i}",
            verdict=GateVerdict.GO,
            measured_value=f"Valor positivo sintético {i}",
            threshold_reference="Umbral sintético",
            justification=f"Justificación sintética autoconsumo {i}.",
        )
        for i in range(1, 6)
    ]

    gate4 = Gate4Assessment(
        inherited_phase1_verdict=GateVerdict.NO_GO,
        inherited_phase1_net_free_area_m2=0.0,
        inherited_phase2_technical_verdict=GateVerdict.CONDICIONADO,
        inherited_phase2_overall_verdict=GateVerdict.NO_GO,
        inherited_phase3_technical_verdict=GateVerdict.CONDICIONADO,
        inherited_phase3_overall_verdict=GateVerdict.NO_GO,
        financial_phase4_verdict=GateVerdict.NO_GO,
        self_consumption_sensitivity_verdict=GateVerdict.GO,
        overall_verdict=GateVerdict.NO_GO,
        reference_layout_id="B2_TRACKER",
        reference_commercial_scenario=CommercialScenarioId.PPA_10Y_MERCHANT_20Y,
        criteria=ppa_criteria,
        self_consumption_criteria=auto_criteria,
        strategic_recommendations=[
            "Reubicar el proyecto fuera de zona forestal (bloqueo heredado Gate 1).",
            "Explorar autoconsumo industrial local sin línea MT de larga distancia.",
        ],
        summary_explanation="Resumen sintético Gate 4: venta a red NO_GO, autoconsumo GO, global NO_GO.",
    )

    manifest_rel = "data/processed/phase4_inputs_manifest.json"
    manifest_abs = tmp_path / manifest_rel
    manifest_abs.parent.mkdir(parents=True, exist_ok=True)
    manifest_abs.write_text(
        json.dumps(
            {
                "phase": "SPEC-04-modelo-financiero",
                "cadastral_reference_20": "99999A001000010000ZZ",
                "generated_at_utc": "2026-01-01T00:00:00+00:00",
                "total_artifacts": 2,
                "artifacts": [
                    {
                        "artifact_key": "synth_input_01",
                        "role": "INPUT_CONFIG",
                        "file_path": "config/project_params.yaml",
                        "sha256": "a" * 64,
                        "size_bytes": 1234,
                        "verified_at_utc": "2026-01-01T00:00:00+00:00",
                    },
                    {
                        "artifact_key": "synth_mc_csv",
                        "role": "OUTPUT_MONTECARLO_CSV",
                        "file_path": mc_csv_rel,
                        "sha256": "b" * 64,
                        "size_bytes": 5678,
                        "verified_at_utc": "2026-01-01T00:00:00+00:00",
                    },
                ],
            },
            indent=2,
        ),
        encoding="utf-8",
    )

    return Phase4Summary(
        cadastral_reference_20="99999A001000010000ZZ",
        evaluated_layout_ids=["B2_FIXED", "B2_TRACKER"],
        discarded_layout_ids=["B1_FIXED", "B1_TRACKER"],
        discarded_scenarios_note="Escenarios B1_FIXED y B1_TRACKER descartados definitivamente en prueba sintética.",
        verified_inputs=verified,
        market_assumptions=assumptions,
        scenarios=scenarios,
        layout_comparisons=comparisons,
        tornado_ppa=tornado_ppa,
        tornado_autoconsumo=tornado_auto,
        montecarlo_ppa=mc_ppa,
        montecarlo_autoconsumo=mc_auto,
        gate4=gate4,
        inputs_manifest_path=manifest_rel,
        figure_paths=list(CANONICAL_FIGURE_REL_PATHS),
        didactic_report_md_path=DIDACTIC_REPORT_REL_PATH,
    )


# ---------------------------------------------------------------------------
# 1. Tests unitarios 100 % offline (headless sobre tmp_path con backend Agg)
# ---------------------------------------------------------------------------


@pytest.mark.rf("RF-045")
def test_matplotlib_uses_headless_agg_backend() -> None:
    """Al importar phase4_reporting, matplotlib debe operar en modo headless (Agg)."""
    import matplotlib

    assert matplotlib.get_backend().lower() == "agg"


@pytest.mark.rf("RF-045")
def test_generate_phase4_figures_headless_handles_none_irr_and_payback(tmp_path: Path) -> None:
    """Genera las 4 figuras PNG válidas en tmp_path manejando TIR=None, Payback=None e irr_stats=None sin warnings."""
    import matplotlib.pyplot as plt

    summary = _build_synthetic_phase4_fixture(tmp_path, zero_dispersion_mc=False)
    assert summary.montecarlo_ppa.irr_stats is None
    assert any(s.irr_pct is None and s.payback_discounted_years is None for s in summary.scenarios)

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        paths = generate_phase4_figures(summary, tmp_path)

    assert len(caught) == 0, f"Se emitieron warnings inesperados: {[str(w.message) for w in caught]}"
    assert len(plt.get_fignums()) == 0, "Todas las figuras matplotlib deben cerrarse explícitamente."
    assert len(paths) == 4
    assert [p.relative_to(tmp_path).as_posix() for p in paths] == list(CANONICAL_FIGURE_REL_PATHS)

    for png_path in paths:
        assert png_path.is_file()
        raw = png_path.read_bytes()
        assert raw.startswith(PNG_MAGIC), f"Firma PNG inválida en {png_path}"
        assert len(raw) > 5_000, f"Figura demasiado pequeña o vacía: {png_path} ({len(raw)} B)"


@pytest.mark.rf("RF-045")
def test_generate_phase4_figures_zero_dispersion_montecarlo(tmp_path: Path) -> None:
    """Tolera distribuciones Monte Carlo degeneradas (std == 0) y escenarios sin TIR/Payback sin warnings."""
    import matplotlib.pyplot as plt

    summary = _build_synthetic_phase4_fixture(tmp_path, zero_dispersion_mc=True)
    assert summary.montecarlo_ppa.npv_stats.std == 0.0

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        paths = generate_phase4_figures(summary, tmp_path)

    assert len(caught) == 0, f"Warnings en Monte Carlo degenerado: {[str(w.message) for w in caught]}"
    assert len(plt.get_fignums()) == 0
    assert len(paths) == 4
    for png_path in paths:
        raw = png_path.read_bytes()
        assert raw.startswith(PNG_MAGIC)
        assert len(raw) > 5_000


@pytest.mark.rf("RF-045")
def test_generate_phase4_didactic_report_dynamic_no_none_and_complete(tmp_path: Path) -> None:
    """El informe didáctico se genera 100 % dinámicamente, sin 'None' literal y cubriendo todo RF-045."""
    summary = _build_synthetic_phase4_fixture(tmp_path, zero_dispersion_mc=False)
    report_path = generate_phase4_didactic_report(summary, tmp_path)

    assert report_path == tmp_path / DIDACTIC_REPORT_REL_PATH
    assert report_path.is_file()
    md = report_path.read_text(encoding="utf-8")

    # 1) Prohibido imprimir 'None' literal o plantillas sin interpolar
    assert re.search(r"\bNone\b", md) is None, "El informe no debe imprimir 'None' literal."
    assert "{_fmt_es(" not in md
    assert "N/A" in md

    # 2) Trazabilidad 100 % dinámica: datos sintéticos presentes y cero cifras hardcodeadas de Torás
    for synth_token in (
        "99999A001000010000ZZ",
        "VILLATEST",
        "TERUEL",
        "1,2500",
        "1.850,00",
        "1,85 km",
        "280,00",
        "310,00",
        "52,00",
        "165.000,00",
        "-285.000,00",
    ):
        assert synth_token in md, f"Falta dato sintético dinámico '{synth_token}' en el informe."

    for forbidden_toras_token in (
        "12114A002001050000QP",
        "3.004,09",
        "0,6855",
        "419.955,53",
        "-359.812,63",
        "134.196,02",
    ):
        assert forbidden_toras_token not in md, (
            f"Se filtró dato hardcodeado de Torás '{forbidden_toras_token}' en prueba sintética."
        )

    # 3) Descarte de B1 y doble veredicto frente a Fases 0–3
    for token in ("B1_FIXED", "B1_TRACKER", "B2_FIXED", "B2_TRACKER", "Gate 1", "Gate 2", "Gate 3", "Gate 4", "NO_GO", "CONDICIONADO", "GO"):
        assert token in md, f"Falta mención obligatoria '{token}' en el informe."

    # 4) CAPEX, OPEX, línea MT y reemplazo de inversores Año 15
    for token in ("CAPEX", "OPEX", "Media Tensión", "CSM", "Año 15", "inversores"):
        assert token.lower() in md.lower(), f"Falta concepto económico '{token}'."

    # 5) Guía fiscal española completa
    for token in ("ICIO", "IBI", "BICE", "IVPEE", "7", "0 %", "20", "BIN", "art. 26", "Impuesto de Sociedades", "25"):
        assert token.lower() in md.lower(), f"Falta concepto fiscal español '{token}'."

    # 6) Definiciones financieras y 12 escenarios P50/P90
    for token in (
        "WACC",
        "LCOE",
        "pre-impuestos",
        "post-impuestos",
        "VAN",
        "TIR",
        "Payback",
        "PI",
        "PPA_10Y_MERCHANT_20Y",
        "MERCHANT_100",
        "AUTOCONSUMO_LOCAL",
        "P50",
        "P90",
    ):
        assert token.lower() in md.lower(), f"Falta indicador/escenario '{token}'."

    # 7) Política Zero-Hallucination y los 40 supuestos assumption_market_benchmark
    assert md.count("assumption_market_benchmark") >= 40
    for rec in summary.market_assumptions:
        assert rec.parameter_key in md, f"Falta supuesto de mercado '{rec.parameter_key}' en la tabla."

    # 8) Tornado (con nota didáctica del empate bilineal) y Monte Carlo
    assert "tornado" in md.lower()
    assert "bilineal" in md.lower()
    assert "electricity_price" in md and "annual_energy" in md
    assert "monte carlo" in md.lower()
    assert "P(VAN > 0)" in md or "P(VAN &gt; 0)" in md

    # 9) Conclusión integral final de todo el estudio FV_DANI (Fases 0 a 4)
    for token in ("Fase 0", "Fase 1", "Fase 2", "Fase 3", "Fase 4", "FV_DANI"):
        assert token in md, f"Falta referencia '{token}' en la conclusión integral."

    # La fila de Fase 0 no debe hardcodear GO cuando phase0_summary.json no está disponible en tmp_path
    fase0_rows = [line for line in md.splitlines() if line.startswith("| **Fase 0** |")]
    assert len(fase0_rows) == 1
    assert "N/D" in fase0_rows[0]
    assert "🟢 **GO**" not in fase0_rows[0]

    # 10) Enlaces relativos a las 4 figuras PNG
    for rel_fig in CANONICAL_FIGURE_REL_PATHS:
        rel_from_reports = Path(rel_fig).relative_to("reports").as_posix()
        assert rel_from_reports in md, f"Falta enlace relativo '{rel_from_reports}'."


# ---------------------------------------------------------------------------
# 2. Test de integración sobre datos reales de Torás (100 % offline, no destructivo)
# ---------------------------------------------------------------------------


@pytest.mark.rf("RF-045")
def test_run_phase4_reporting_real_toras_and_non_destructive() -> None:
    """Genera las 4 figuras reales y reports/04_informe_fase4.md sin alterar artefactos previos."""
    import matplotlib.pyplot as plt

    summary_path = REPO_ROOT / "data/processed/phase4_summary.json"
    summary = Phase4Summary.model_validate_json(summary_path.read_text(encoding="utf-8"))

    protected_files = [
        REPO_ROOT / "data/processed/phase0_summary.json",
        REPO_ROOT / "data/processed/phase1_summary.json",
        REPO_ROOT / "data/processed/phase2_summary.json",
        REPO_ROOT / "data/processed/phase3_summary.json",
        REPO_ROOT / "data/processed/phase4_summary.json",
        REPO_ROOT / "data/processed/phase4_inputs_manifest.json",
        REPO_ROOT / "data/processed/phase4_montecarlo_samples.csv",
        *(REPO_ROOT / sc.cashflow_csv_path for sc in summary.scenarios),
    ]
    hashes_before = {p: compute_sha256(p) for p in protected_files}

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        result = run_phase4_reporting(REPO_ROOT)

    assert len(caught) == 0, f"Warnings inesperados en run_phase4_reporting: {[str(w.message) for w in caught]}"
    assert len(plt.get_fignums()) == 0

    # Garantía estrictamente no destructiva sobre todos los artefactos previos
    for p, expected_hash in hashes_before.items():
        assert compute_sha256(p) == expected_hash, f"Se modificó inesperadamente {p}!"

    # Verificar las 4 figuras reales
    fig_paths: List[Path] = result["figure_paths"]
    assert len(fig_paths) == 4
    assert [p.relative_to(REPO_ROOT).as_posix() for p in fig_paths] == list(CANONICAL_FIGURE_REL_PATHS)
    for fig_path in fig_paths:
        assert fig_path.is_file(), f"No se generó la figura real: {fig_path}"
        raw = fig_path.read_bytes()
        assert raw.startswith(PNG_MAGIC), f"Firma PNG inválida en {fig_path}"
        assert len(raw) > 20_000, f"Figura real sospechosamente pequeña: {fig_path} ({len(raw)} B)"

    # Verificar el informe real contra data/processed/phase4_summary.json
    report_path: Path = result["report_path"]
    assert report_path == REPO_ROOT / DIDACTIC_REPORT_REL_PATH
    assert report_path.is_file()
    md = report_path.read_text(encoding="utf-8")

    assert re.search(r"\bNone\b", md) is None, "El informe real no debe contener 'None' literal."
    assert "{_fmt_es(" not in md

    sc_map = {(s.layout_id, s.commercial_scenario, s.exceedance_level): s for s in summary.scenarios}
    trk_ppa = sc_map[("B2_TRACKER", CommercialScenarioId.PPA_10Y_MERCHANT_20Y, ExceedanceLevel.P50)]
    trk_auto = sc_map[("B2_TRACKER", CommercialScenarioId.AUTOCONSUMO_LOCAL, ExceedanceLevel.P50)]
    fix_ppa = sc_map[("B2_FIXED", CommercialScenarioId.PPA_10Y_MERCHANT_20Y, ExceedanceLevel.P50)]
    fix_auto = sc_map[("B2_FIXED", CommercialScenarioId.AUTOCONSUMO_LOCAL, ExceedanceLevel.P50)]
    vi = summary.verified_inputs

    expected_snippets = [
        summary.cadastral_reference_20,
        vi.municipality_name,
        _fmt_es(vi.parcel_area_ha, 4),
        _fmt_es(vi.evacuation_mt_length_m, 2),
        _fmt_es(vi.evacuation_mt_length_m / 1000.0, 2),
        _fmt_es(fix_ppa.capex.total_capex_year0_eur, 2),
        _fmt_es(trk_ppa.capex.total_capex_year0_eur, 2),
        _fmt_es(fix_auto.capex.total_capex_year0_eur, 2),
        _fmt_es(trk_auto.capex.total_capex_year0_eur, 2),
        _fmt_es(trk_ppa.capex.evacuation_total_eur, 2),
        _fmt_es(trk_ppa.lcoe_eur_per_mwh or 0.0, 2),
        _fmt_es(trk_auto.lcoe_eur_per_mwh or 0.0, 2),
        _fmt_es(trk_ppa.npv_eur, 2),
        _fmt_es(trk_auto.npv_eur, 2),
        _fmt_es(summary.montecarlo_ppa.prob_npv_positive_pct, 2),
        _fmt_es(summary.montecarlo_autoconsumo.prob_npv_positive_pct, 2),
        _fmt_es(summary.montecarlo_ppa.n_iterations, 0),
        "B1_FIXED",
        "B1_TRACKER",
        "NO_GO",
        "CONDICIONADO",
        "GO",
    ]
    for snippet in expected_snippets:
        assert snippet in md, f"Falta cifra/término trazable '{snippet}' en reports/04_informe_fase4.md"

    # Todos los 40 supuestos de mercado reales presentes y etiquetados
    assert len(summary.market_assumptions) == 40
    for rec in summary.market_assumptions:
        assert rec.parameter_key in md, f"Falta supuesto real '{rec.parameter_key}' en el informe."
    assert md.count("assumption_market_benchmark") >= 40

    # Todos los enlaces relativos a figuras existen en disco relativo a reports/
    for rel_fig in summary.figure_paths:
        rel_from_reports = Path(rel_fig).relative_to("reports").as_posix()
        assert rel_from_reports in md
        assert (report_path.parent / rel_from_reports).is_file()

    # Trazabilidad exacta del veredicto Gate 0 en la tabla de conclusión integral (Sección 8)
    p0_raw = json.loads((REPO_ROOT / "data/processed/phase0_summary.json").read_text(encoding="utf-8"))
    expected_gate0_verdict = p0_raw["gate0"]["overall_verdict"]
    fase0_rows = [line for line in md.splitlines() if line.startswith("| **Fase 0** |")]
    assert len(fase0_rows) == 1, "Debe existir exactamente una fila de Fase 0 en la tabla integral."
    fase0_cells = [cell.strip() for cell in fase0_rows[0].strip("|").split("|")]
    assert len(fase0_cells) == 5
    # Columna 5 (Veredicto Global) debe reflejar dinámicamente gate0.overall_verdict (NO_GO en Torás)
    assert expected_gate0_verdict in fase0_cells[4], (
        f"La fila Fase 0 debe reflejar gate0.overall_verdict={expected_gate0_verdict}, recibido: {fase0_cells[4]}"
    )
    assert "🟢 **GO**" not in fase0_cells[4], "No se debe hardcodear GO en el veredicto global de Fase 0."
    # Columna 4 (Dictamen Técnico/Sectorial) refleja topografía y acceso GO + superficie NO_GO
    assert "GO" in fase0_cells[3] and "NO_GO" in fase0_cells[3]
