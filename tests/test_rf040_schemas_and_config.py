"""Tests unitarios TDD (sin red) para T4.1: Contratos Pydantic Fase 4, YAML financial_phase4 e inicialización de finance."""

from __future__ import annotations

import ast
from pathlib import Path
from typing import Any, List, Optional

import pytest
import yaml
from pydantic import ValidationError

import fv_dani.finance as finance_pkg
from fv_dani.schemas import (
    AnnualCashflowRow,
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
    Phase4CashflowsIntermediate,
    Phase4FileDigest,
    Phase4RiskIntermediate,
    Phase4Summary,
    Phase4VerifiedInputsSummary,
    ScenarioFinancialResult,
    TornadoAnalysisResult,
    TornadoSensitivityItem,
    audit_harness,
)


REPO_ROOT = Path(__file__).resolve().parent.parent


def _make_verified_inputs(**overrides: Any) -> Phase4VerifiedInputsSummary:
    payload: dict[str, Any] = {
        "cadastral_reference_20": "12114A002001050000QP",
        "municipality_name": "TORAS",
        "province_name": "CASTELLON",
        "autonomous_community": "Comunitat Valenciana",
        "parcel_area_ha": 0.6855,
        "evacuation_mt_length_m": 3004.087,
        "evacuation_mt_target": "OSM way/362296924",
        "evacuation_mt_crossed_layers_count": 14,
        "lifetime_years": 30,
        "wacc_nominal_pct": 7.5,
        "ppa_duration_years": 10,
        "ivpee_tax_rate_pct": 7.0,
        "corporate_tax_rate_pct": 25.0,
        "b2_fixed_power_kwp": 203.0,
        "b2_fixed_power_kwac": 169.1667,
        "b2_fixed_year1_p50_mwh": 352.49,
        "b2_fixed_year1_p90_mwh": 327.72,
        "b2_fixed_lifetime_p50_mwh": 9912.72,
        "b2_fixed_lifetime_p90_mwh": 9371.23,
        "b2_fixed_sigma_lifetime_pct": 4.26,
        "b2_tracker_power_kwp": 211.12,
        "b2_tracker_power_kwac": 175.9333,
        "b2_tracker_year1_p50_mwh": 412.03,
        "b2_tracker_year1_p90_mwh": 382.60,
        "b2_tracker_lifetime_p50_mwh": 11587.26,
        "b2_tracker_lifetime_p90_mwh": 10953.72,
        "b2_tracker_sigma_lifetime_pct": 4.27,
    }
    payload.update(overrides)
    return Phase4VerifiedInputsSummary(**payload)


def _make_capex_breakdown(
    layout_id: str = "B2_TRACKER",
    commercial_scenario: CommercialScenarioId = CommercialScenarioId.PPA_10Y_MERCHANT_20Y,
    **overrides: Any,
) -> CapexBreakdown:
    is_tracker = layout_id == "B2_TRACKER"
    power_kwp = 211.12 if is_tracker else 203.0
    modules_eur = power_kwp * 220.0
    inverters_eur = power_kwp * 95.0
    structure_eur = power_kwp * (205.0 if is_tracker else 115.0)
    bos_civil_fencing_eur = power_kwp * 195.0
    ct_transformer_eur = 32000.0
    direct_epc_plant_eur = (
        modules_eur + inverters_eur + structure_eur + bos_civil_fencing_eur + ct_transformer_eur
    )
    engineering_dev_eur = direct_epc_plant_eur * 0.06
    if commercial_scenario == CommercialScenarioId.AUTOCONSUMO_LOCAL:
        evacuation_mt_line_eur = 0.0
        evacuation_csm_eur = 0.0
        self_consumption_connection_eur = 12000.0
    else:
        evacuation_mt_line_eur = 3004.087 * 55.0
        evacuation_csm_eur = 30000.0
        self_consumption_connection_eur = 0.0
    evacuation_total_eur = (
        evacuation_mt_line_eur + evacuation_csm_eur + self_consumption_connection_eur
    )
    contingency_eur = (direct_epc_plant_eur + engineering_dev_eur + evacuation_total_eur) * 0.05
    icio_base_pem_eur = (direct_epc_plant_eur + evacuation_total_eur) * 0.75
    icio_tax_eur = icio_base_pem_eur * 0.04
    total_capex_year0_eur = (
        direct_epc_plant_eur
        + engineering_dev_eur
        + evacuation_total_eur
        + contingency_eur
        + icio_tax_eur
    )
    total_capex_eur_per_kwp = total_capex_year0_eur / power_kwp
    evacuation_share_of_capex_pct = (evacuation_total_eur / total_capex_year0_eur) * 100.0
    inv_real = power_kwp * 70.0
    inv_nom = inv_real * (1.02**14)

    payload: dict[str, Any] = {
        "layout_id": layout_id,
        "commercial_scenario": commercial_scenario,
        "power_kwp": power_kwp,
        "modules_eur": modules_eur,
        "inverters_eur": inverters_eur,
        "structure_eur": structure_eur,
        "bos_civil_fencing_eur": bos_civil_fencing_eur,
        "ct_transformer_eur": ct_transformer_eur,
        "direct_epc_plant_eur": direct_epc_plant_eur,
        "engineering_dev_eur": engineering_dev_eur,
        "evacuation_mt_line_eur": evacuation_mt_line_eur,
        "evacuation_csm_eur": evacuation_csm_eur,
        "self_consumption_connection_eur": self_consumption_connection_eur,
        "evacuation_total_eur": evacuation_total_eur,
        "contingency_eur": contingency_eur,
        "icio_base_pem_eur": icio_base_pem_eur,
        "icio_tax_eur": icio_tax_eur,
        "total_capex_year0_eur": total_capex_year0_eur,
        "total_capex_eur_per_kwp": total_capex_eur_per_kwp,
        "evacuation_share_of_capex_pct": evacuation_share_of_capex_pct,
        "inverter_replacement_year": 15,
        "inverter_replacement_real_eur": inv_real,
        "inverter_replacement_nominal_eur": inv_nom,
    }
    payload.update(overrides)
    return CapexBreakdown(**payload)


def _make_opex_year1(
    *,
    is_tracker: bool = True,
    power_kwp: float = 211.12,
    autoconsumo: bool = False,
    **overrides: Any,
) -> OpexYear1Breakdown:
    om_eur = power_kwp * (24.0 if is_tracker else 18.0)
    insurance_eur = power_kwp * 6.0
    asset_mgmt_eur = 600.0 if autoconsumo else 1800.0
    land_lease_eur = 1500.0
    ibi_bice_eur = power_kwp * 4.5
    total = om_eur + insurance_eur + asset_mgmt_eur + land_lease_eur + ibi_bice_eur
    payload: dict[str, Any] = {
        "om_eur": om_eur,
        "insurance_eur": insurance_eur,
        "asset_mgmt_eur": asset_mgmt_eur,
        "land_lease_eur": land_lease_eur,
        "ibi_bice_eur": ibi_bice_eur,
        "total_opex_year1_eur": total,
        "total_opex_year1_eur_per_kwp": total / power_kwp,
    }
    payload.update(overrides)
    return OpexYear1Breakdown(**payload)


def _make_scenario_result(
    layout_id: str = "B2_TRACKER",
    commercial_scenario: CommercialScenarioId = CommercialScenarioId.PPA_10Y_MERCHANT_20Y,
    exceedance_level: ExceedanceLevel = ExceedanceLevel.P50,
    **overrides: Any,
) -> ScenarioFinancialResult:
    is_tracker = layout_id == "B2_TRACKER"
    is_auto = commercial_scenario == CommercialScenarioId.AUTOCONSUMO_LOCAL
    power_kwp = 211.12 if is_tracker else 203.0
    power_kwac = 175.9333 if is_tracker else 169.1667
    capex = _make_capex_breakdown(layout_id=layout_id, commercial_scenario=commercial_scenario)
    opex_y1 = _make_opex_year1(is_tracker=is_tracker, power_kwp=power_kwp, autoconsumo=is_auto)
    scenario_slug = {
        CommercialScenarioId.PPA_10Y_MERCHANT_20Y: "ppa",
        CommercialScenarioId.MERCHANT_100: "merchant",
        CommercialScenarioId.AUTOCONSUMO_LOCAL: "autoconsumo",
    }[commercial_scenario]
    payload: dict[str, Any] = {
        "scenario_key": f"{layout_id}_{commercial_scenario.value}_{exceedance_level.value}",
        "layout_id": layout_id,
        "commercial_scenario": commercial_scenario,
        "exceedance_level": exceedance_level,
        "power_kwp": power_kwp,
        "power_kwac": power_kwac,
        "wacc_nominal_pct": 7.5,
        "total_energy_30yr_mwh": 11587.26 if is_tracker else 9912.72,
        "discounted_energy_30yr_mwh": 4600.0 if is_tracker else 3950.0,
        "capex": capex,
        "opex_year1": opex_y1,
        "total_revenue_30yr_eur": 1200000.0 if is_auto else 580000.0,
        "total_ivpee_30yr_eur": 4500.0 if is_auto else 40600.0,
        "total_opex_30yr_eur": 320000.0,
        "total_corporate_tax_30yr_eur": 150000.0 if is_auto else 0.0,
        "total_fcf_30yr_eur": 500000.0 if is_auto else -200000.0,
        "lcoe_pre_tax_eur_per_mwh": 65.0 if is_auto else 118.0,
        "lcoe_eur_per_mwh": 78.0 if is_auto else 126.0,
        "npv_eur": 160000.0 if is_auto else -290000.0,
        "irr_pct": 14.5 if is_auto else None,
        "payback_simple_years": 6.8 if is_auto else None,
        "payback_discounted_years": 9.4 if is_auto else None,
        "profitability_index": 1.72 if is_auto else 0.30,
        "cashflow_csv_path": (
            f"data/processed/phase4_cashflows_{layout_id.lower()}_{scenario_slug}_{exceedance_level.value.lower()}.csv"
        ),
    }
    payload.update(overrides)
    return ScenarioFinancialResult(**payload)


def _make_all_12_scenarios() -> List[ScenarioFinancialResult]:
    return [
        _make_scenario_result(layout_id=lid, commercial_scenario=cs, exceedance_level=ex)
        for lid in ("B2_FIXED", "B2_TRACKER")
        for cs in CommercialScenarioId
        for ex in ExceedanceLevel
    ]


def _make_tornado(
    commercial_scenario: CommercialScenarioId = CommercialScenarioId.PPA_10Y_MERCHANT_20Y,
    **overrides: Any,
) -> TornadoAnalysisResult:
    swings = [120000.0, 95000.0, 82000.0, 64000.0, 41000.0, 28000.0]
    keys = [
        ("price", "Precio electricidad"),
        ("evacuation_capex", "CAPEX evacuación MT / acometida"),
        ("plant_capex", "CAPEX planta"),
        ("energy", "Producción anual"),
        ("opex", "OPEX anual"),
        ("wacc", "WACC nominal"),
    ]
    items = [
        TornadoSensitivityItem(
            variable_key=k,
            variable_label=lbl,
            delta_pct=20.0,
            base_npv_eur=-250000.0,
            npv_low_input_eur=-250000.0 - s / 2.0,
            npv_high_input_eur=-250000.0 + s / 2.0,
            min_npv_eur=-250000.0 - s / 2.0,
            max_npv_eur=-250000.0 + s / 2.0,
            swing_eur=s,
        )
        for (k, lbl), s in zip(keys, swings, strict=True)
    ]
    payload: dict[str, Any] = {
        "layout_id": "B2_TRACKER",
        "commercial_scenario": commercial_scenario,
        "exceedance_level": ExceedanceLevel.P50,
        "delta_pct": 20.0,
        "base_npv_eur": -250000.0,
        "items": items,
    }
    payload.update(overrides)
    return TornadoAnalysisResult(**payload)


def _make_dist_stats(
    *,
    min_val: float = -350000.0,
    p10: float = -310000.0,
    p50: float = -260000.0,
    p90: float = -210000.0,
    max_val: float = -150000.0,
    mean: float = -260000.0,
    std: float = 38000.0,
) -> DistributionStats:
    return DistributionStats(
        mean=mean,
        std=std,
        p10=p10,
        p50=p50,
        p90=p90,
        min_val=min_val,
        max_val=max_val,
    )


def _make_montecarlo(
    commercial_scenario: CommercialScenarioId = CommercialScenarioId.PPA_10Y_MERCHANT_20Y,
    *,
    with_valid_irr: bool = False,
    **overrides: Any,
) -> MonteCarloResult:
    irr_stats: Optional[DistributionStats] = (
        _make_dist_stats(min_val=8.0, p10=11.0, p50=14.5, p90=18.0, max_val=22.0, mean=14.5, std=2.5)
        if with_valid_irr
        else None
    )
    payload: dict[str, Any] = {
        "layout_id": "B2_TRACKER",
        "commercial_scenario": commercial_scenario,
        "n_iterations": 5000,
        "seed": 42,
        "energy_sigma_used_pct": 4.27,
        "price_sigma_pct": 15.0,
        "npv_stats": _make_dist_stats(),
        "lcoe_stats": _make_dist_stats(
            min_val=95.0, p10=110.0, p50=125.0, p90=140.0, max_val=165.0, mean=125.5, std=11.2
        ),
        "irr_stats": irr_stats,
        "valid_irr_count": 5000 if with_valid_irr else 0,
        "invalid_irr_count": 0 if with_valid_irr else 5000,
        "prob_npv_positive_pct": 98.5 if with_valid_irr else 0.0,
        "prob_irr_gt_wacc_pct": 98.5 if with_valid_irr else 0.0,
        "samples_csv_path": "data/processed/phase4_montecarlo_samples.csv",
    }
    payload.update(overrides)
    return MonteCarloResult(**payload)


def _make_market_assumptions(n: int = 40) -> List[MarketAssumptionRecord]:
    return [
        MarketAssumptionRecord(
            parameter_key=f"financial_phase4.param_{i}",
            label=f"Supuesto de mercado {i}",
            value=float(i + 1),
            unit="€/kWp",
            rationale="Referencia de mercado España sin oferta vinculante.",
        )
        for i in range(n)
    ]


def _make_layout_comparisons() -> List[LayoutEconomicComparisonItem]:
    return [
        LayoutEconomicComparisonItem(
            commercial_scenario=cs,
            exceedance_level=ex,
            fixed_capex_eur=410000.0,
            tracker_capex_eur=440000.0,
            delta_capex_eur=30000.0,
            fixed_lcoe_eur_per_mwh=128.0,
            tracker_lcoe_eur_per_mwh=120.0,
            delta_lcoe_eur_per_mwh=-8.0,
            fixed_npv_eur=-300000.0,
            tracker_npv_eur=-290000.0,
            delta_npv_eur=10000.0,
            fixed_irr_pct=None,
            tracker_irr_pct=None,
            better_npv_layout_id="B2_TRACKER",
        )
        for cs in CommercialScenarioId
        for ex in ExceedanceLevel
    ]


def _make_gate4(**overrides: Any) -> Gate4Assessment:
    criteria = [
        Gate4CriterionEvaluation(
            criterion_name=f"Criterio financiero Gate 4 #{i}",
            verdict=GateVerdict.NO_GO,
            measured_value="Valor medido",
            threshold_reference="Umbral YAML",
            justification="No supera umbral mínimo.",
        )
        for i in range(1, 6)
    ]
    self_criteria = [
        Gate4CriterionEvaluation(
            criterion_name=f"Criterio autoconsumo Gate 4 #{i}",
            verdict=GateVerdict.GO,
            measured_value="Valor medido",
            threshold_reference="Umbral YAML",
            justification="Supera umbral GO.",
        )
        for i in range(1, 6)
    ]
    payload: dict[str, Any] = {
        "inherited_phase1_verdict": GateVerdict.NO_GO,
        "inherited_phase1_net_free_area_m2": 0.0,
        "inherited_phase2_technical_verdict": GateVerdict.CONDICIONADO,
        "inherited_phase2_overall_verdict": GateVerdict.NO_GO,
        "inherited_phase3_technical_verdict": GateVerdict.CONDICIONADO,
        "inherited_phase3_overall_verdict": GateVerdict.NO_GO,
        "financial_phase4_verdict": GateVerdict.NO_GO,
        "self_consumption_sensitivity_verdict": GateVerdict.GO,
        "overall_verdict": GateVerdict.NO_GO,
        "reference_layout_id": "B2_TRACKER",
        "reference_commercial_scenario": CommercialScenarioId.PPA_10Y_MERCHANT_20Y,
        "criteria": criteria,
        "self_consumption_criteria": self_criteria,
        "strategic_recommendations": ["Descartar venta a red con línea MT de 3,00 km."],
        "summary_explanation": "NO_GO financiero en venta a red y NO_GO regulatorio heredado de Fase 1.",
    }
    payload.update(overrides)
    return Gate4Assessment(**payload)


# ---------------------------------------------------------------------------
# Subpaquete fv_dani.finance & Configuración YAML Retrocompatible
# ---------------------------------------------------------------------------


@pytest.mark.rf("RF-040")
@pytest.mark.rf("RF-041")
@pytest.mark.rf("RF-042")
@pytest.mark.rf("RF-043")
@pytest.mark.rf("RF-044")
@pytest.mark.rf("RF-045")
def test_finance_init_isolated_with_empty_all() -> None:
    """El __init__.py de finance solo debe exponer docstring y __all__ = [] sin imports."""
    assert isinstance(finance_pkg.__doc__, str) and len(finance_pkg.__doc__.strip()) > 0
    assert finance_pkg.__all__ == []

    init_path = Path(finance_pkg.__file__ or "")
    source = init_path.read_text(encoding="utf-8")
    tree = ast.parse(source)
    for node in ast.walk(tree):
        assert not isinstance(node, (ast.Import, ast.ImportFrom))
    for forbidden in (
        "inputs_loader",
        "capex_opex_tax",
        "cashflow_model",
        "risk_analysis",
        "gate4_matrix",
        "phase4_reporting",
    ):
        assert forbidden not in source


@pytest.mark.rf("RF-040")
@pytest.mark.rf("RF-041")
@pytest.mark.rf("RF-042")
@pytest.mark.rf("RF-043")
@pytest.mark.rf("RF-044")
def test_backward_compatible_yaml_and_financial_phase4_block() -> None:
    """Verifica audit_harness(REPO_ROOT), claves intactas Fases 0–3 y bloque literal financial_phase4."""
    audit = audit_harness(REPO_ROOT)
    assert audit.agents_md_exists is True
    assert audit.memory_md_exists is True
    assert 1 <= audit.memory_md_line_count <= 50
    assert audit.cadastral_reference == "12114A002001050000QP"
    assert audit.crs_metric == "EPSG:25830"
    assert audit.crs_web == "EPSG:4326"
    assert audit.required_dirs_exist is True

    params = yaml.safe_load((REPO_ROOT / "config" / "project_params.yaml").read_text(encoding="utf-8"))

    # Conserva 100 % bloques y claves de Fases 0, 1, 2 y 3
    assert params["project"]["name"] == "FV_DANI"
    assert params["project"]["cadastral_reference"] == "12114A002001050000QP"
    assert params["technical_thresholds"]["default_setback_boundaries_m"] == pytest.approx(5.0)
    assert params["engineering_phase2"]["module_power_wp"] == pytest.approx(580.0)
    assert params["simulation_phase3"]["allowed_layout_ids"] == ["B2_FIXED", "B2_TRACKER"]
    assert params["simulation_phase3"]["annual_degradation_pct"] == pytest.approx(0.45)

    # Conserva intacto financial_defaults
    fin_def = params["financial_defaults"]
    assert fin_def["lifetime_years"] == 30
    assert fin_def["wacc_nominal"] == pytest.approx(0.075)
    assert fin_def["ppa_duration_years"] == 10
    assert fin_def["ivpee_tax_rate"] == pytest.approx(0.07)
    assert fin_def["corporate_tax_rate"] == pytest.approx(0.25)

    # Bloque exacto financial_phase4 de plan.md §3.0
    fin4 = params["financial_phase4"]
    assert fin4["allowed_layout_ids"] == ["B2_FIXED", "B2_TRACKER"]
    assert fin4["discarded_layout_ids"] == ["B1_FIXED", "B1_TRACKER"]

    capex = fin4["capex"]
    assert capex["modules_eur_per_kwp"] == pytest.approx(220.0)
    assert capex["inverters_eur_per_kwp"] == pytest.approx(95.0)
    assert capex["structure_fixed_eur_per_kwp"] == pytest.approx(115.0)
    assert capex["structure_tracker_eur_per_kwp"] == pytest.approx(205.0)
    assert capex["bos_civil_fencing_eur_per_kwp"] == pytest.approx(195.0)
    assert capex["ct_transformer_fixed_eur"] == pytest.approx(32000.0)
    assert capex["engineering_dev_pct_of_epc"] == pytest.approx(6.0)
    assert capex["contingency_pct_of_capex"] == pytest.approx(5.0)
    assert capex["mt_line_eur_per_m"] == pytest.approx(55.0)
    assert capex["csm_metering_center_eur"] == pytest.approx(30000.0)
    assert capex["self_consumption_connection_eur"] == pytest.approx(12000.0)
    assert capex["icio_tax_rate"] == pytest.approx(0.04)
    assert capex["icio_pem_eligible_share"] == pytest.approx(0.75)
    assert capex["inverter_replacement_year"] == 15
    assert capex["inverter_replacement_eur_per_kwp"] == pytest.approx(70.0)

    opex = fin4["opex"]
    assert opex["inflation_pct"] == pytest.approx(2.0)
    assert opex["om_fixed_eur_per_kwp_yr"] == pytest.approx(18.0)
    assert opex["om_tracker_eur_per_kwp_yr"] == pytest.approx(24.0)
    assert opex["insurance_eur_per_kwp_yr"] == pytest.approx(6.0)
    assert opex["asset_mgmt_market_rep_eur_yr"] == pytest.approx(1800.0)
    assert opex["self_consumption_mgmt_eur_yr"] == pytest.approx(600.0)
    assert opex["land_lease_eur_per_ha_yr"] == pytest.approx(0.0)
    assert opex["land_lease_min_eur_yr"] == pytest.approx(0.0)
    assert opex["ibi_bice_eur_per_kwp_yr"] == pytest.approx(4.5)

    tax = fin4["tax"]
    assert tax["depreciation_years"] == 20
    assert tax["bin_offset_limit_pct"] == pytest.approx(70.0)
    assert tax["bin_min_offset_eur"] == pytest.approx(1000000.0)
    assert tax["apply_ivpee_on_surplus"] is True

    prices = fin4["prices"]
    assert prices["ppa_price_eur_per_mwh"] == pytest.approx(48.0)
    assert prices["ppa_escalation_pct"] == pytest.approx(0.0)
    assert prices["merchant_price_eur_per_mwh"] == pytest.approx(42.0)
    assert prices["merchant_escalation_pct"] == pytest.approx(1.5)
    assert prices["self_consumption_tariff_eur_per_mwh"] == pytest.approx(115.0)
    assert prices["self_consumption_surplus_eur_per_mwh"] == pytest.approx(35.0)
    assert prices["self_consumption_ratio"] == pytest.approx(0.85)

    assert fin4["sensitivity_delta_pct"] == pytest.approx(20.0)

    mc = fin4["monte_carlo"]
    assert mc["n_iterations"] == 5000
    assert mc["seed"] == 42
    assert mc["price_sigma_pct"] == pytest.approx(15.0)
    assert mc["capex_min_mult"] == pytest.approx(0.90)
    assert mc["capex_mode_mult"] == pytest.approx(1.00)
    assert mc["capex_max_mult"] == pytest.approx(1.20)
    assert mc["opex_min_mult"] == pytest.approx(0.90)
    assert mc["opex_mode_mult"] == pytest.approx(1.00)
    assert mc["opex_max_mult"] == pytest.approx(1.15)

    g4 = fin4["gate4_thresholds"]
    assert g4["min_npv_go_eur"] == pytest.approx(0.0)
    assert g4["min_npv_cond_pct_of_capex"] == pytest.approx(-15.0)
    assert g4["min_irr_spread_go_pp"] == pytest.approx(1.5)
    assert g4["min_irr_spread_cond_pp"] == pytest.approx(0.0)
    assert g4["max_lcoe_to_price_ratio_go"] == pytest.approx(1.00)
    assert g4["max_lcoe_to_price_ratio_cond"] == pytest.approx(1.25)
    assert g4["max_discounted_payback_go_years"] == pytest.approx(15.0)
    assert g4["max_discounted_payback_cond_years"] == pytest.approx(22.0)
    assert g4["min_mc_prob_npv_positive_go_pct"] == pytest.approx(75.0)
    assert g4["min_mc_prob_npv_positive_cond_pct"] == pytest.approx(40.0)


# ---------------------------------------------------------------------------
# Contratos Pydantic v2 Fase 4 y Validadores (RF-040 a RF-045)
# ---------------------------------------------------------------------------


@pytest.mark.rf("RF-040")
@pytest.mark.rf("RF-044")
def test_rf040_rf044_verified_inputs_digest_and_market_assumption_contracts() -> None:
    """Valida Phase4VerifiedInputsSummary, Phase4FileDigest y etiqueta estricta assumption_market_benchmark."""
    verified = _make_verified_inputs()
    assert verified.parcel_area_ha == pytest.approx(0.6855)
    assert verified.evacuation_mt_length_m == pytest.approx(3004.087)

    with pytest.raises(ValidationError):
        _make_verified_inputs(cadastral_reference_20="SHORT")
    with pytest.raises(ValidationError):
        _make_verified_inputs(parcel_area_ha=0.0)
    with pytest.raises(ValidationError):
        _make_verified_inputs(ivpee_tax_rate_pct=105.0)

    digest = Phase4FileDigest(
        artifact_key="phase3_summary",
        role="INPUT_PHASE3_PROCESSED",
        file_path="data/processed/phase3_summary.json",
        sha256="b" * 64,
        size_bytes=4096,
        verified_at_utc="2026-11-22T19:00:00+00:00",
    )
    assert len(digest.sha256) == 64

    with pytest.raises(ValidationError):
        Phase4FileDigest(
            artifact_key="bad",
            role="INPUT_CONFIG",
            file_path="config/project_params.yaml",
            sha256="too_short",
            size_bytes=10,
            verified_at_utc="2026-11-22T19:00:00+00:00",
        )
    with pytest.raises(ValidationError):
        Phase4FileDigest(
            artifact_key="bad",
            role="INPUT_CONFIG",
            file_path="config/project_params.yaml",
            sha256="b" * 64,
            size_bytes=-1,
            verified_at_utc="2026-11-22T19:00:00+00:00",
        )

    rec = MarketAssumptionRecord(
        parameter_key="financial_phase4.capex.mt_line_eur_per_m",
        label="Coste lineal línea MT",
        value=55.0,
        unit="€/m",
        rationale="Referencia EPC mercado España sin oferta vinculante.",
    )
    assert rec.classification == "assumption_market_benchmark"
    assert rec.yaml_section == "financial_phase4"

    for bad_cls in (
        "verified",
        "binding_quote",
        "assumption",
        "assumption_not_datasheet",
        "assumption_market_benchmark_extra",
    ):
        with pytest.raises(ValidationError):
            MarketAssumptionRecord(
                parameter_key="financial_phase4.capex.mt_line_eur_per_m",
                label="Coste lineal línea MT",
                value=55.0,
                unit="€/m",
                classification=bad_cls,
                rationale="Inválido.",
            )


@pytest.mark.rf("RF-041")
def test_rf041_capex_and_opex_breakdown_sum_validators() -> None:
    """Valida sumas exactas y rechazo ante descuadre en CapexBreakdown y OpexYear1Breakdown."""
    capex_ppa = _make_capex_breakdown("B2_TRACKER", CommercialScenarioId.PPA_10Y_MERCHANT_20Y)
    capex_auto = _make_capex_breakdown("B2_FIXED", CommercialScenarioId.AUTOCONSUMO_LOCAL)
    assert capex_ppa.evacuation_total_eur > capex_auto.evacuation_total_eur
    assert capex_auto.evacuation_mt_line_eur == 0.0
    assert capex_auto.evacuation_csm_eur == 0.0

    # Rechazo de layout B1 en CapexBreakdown
    for bad_lid in ("B1_FIXED", "B1_TRACKER"):
        with pytest.raises(ValidationError):
            _make_capex_breakdown(layout_id=bad_lid)

    # Descuadre en direct_epc_plant_eur -> rechazo
    with pytest.raises(ValidationError, match="direct_epc_plant_eur"):
        _make_capex_breakdown(direct_epc_plant_eur=capex_ppa.direct_epc_plant_eur + 50.0)

    # Descuadre en evacuation_total_eur -> rechazo
    with pytest.raises(ValidationError, match="evacuation_total_eur"):
        _make_capex_breakdown(evacuation_total_eur=capex_ppa.evacuation_total_eur + 10.0)

    # Descuadre en total_capex_year0_eur -> rechazo
    with pytest.raises(ValidationError, match="total_capex_year0_eur"):
        _make_capex_breakdown(total_capex_year0_eur=capex_ppa.total_capex_year0_eur + 100.0)

    # Descuadre en total_capex_eur_per_kwp -> rechazo
    with pytest.raises(ValidationError, match="total_capex_eur_per_kwp"):
        _make_capex_breakdown(total_capex_eur_per_kwp=capex_ppa.total_capex_eur_per_kwp + 5.0)

    # OpexYear1Breakdown válido y rechazo ante descuadre
    opex = _make_opex_year1()
    assert opex.total_opex_year1_eur > 0.0
    with pytest.raises(ValidationError, match="total_opex_year1_eur"):
        _make_opex_year1(total_opex_year1_eur=opex.total_opex_year1_eur + 25.0)


@pytest.mark.rf("RF-042")
def test_rf042_cashflow_row_scenario_payback_and_exact_12_b2_combinations() -> None:
    """Valida AnnualCashflowRow, orden payback_discounted >= payback_simple y 12 combinaciones B2."""
    row = AnnualCashflowRow(
        year=1,
        energy_mwh=412.03,
        effective_price_eur_per_mwh=48.0,
        gross_revenue_eur=19777.44,
        revenue_self_consumed_eur=0.0,
        revenue_surplus_eur=0.0,
        ivpee_tax_eur=1384.42,
        opex_om_eur=5066.88,
        opex_insurance_eur=1266.72,
        opex_asset_mgmt_eur=1800.0,
        opex_land_lease_eur=1500.0,
        opex_ibi_bice_eur=950.04,
        total_opex_eur=10583.64,
        ebitda_eur=7809.38,
        depreciation_eur=21000.0,
        ebit_eur=-13190.62,
        bin_pool_start_eur=0.0,
        bin_applied_eur=0.0,
        bin_pool_end_eur=13190.62,
        taxable_income_eur=0.0,
        corporate_tax_eur=0.0,
        capex_year_eur=0.0,
        fcf_eur=7809.38,
        cumulative_fcf_eur=-412190.62,
        discount_factor=1.0 / 1.075,
        discounted_fcf_eur=7264.54,
        cumulative_discounted_fcf_eur=-412735.46,
    )
    assert row.year == 1
    assert 0.0 < row.discount_factor <= 1.0

    with pytest.raises(ValidationError):
        AnnualCashflowRow(**{**row.model_dump(), "discount_factor": 1.05})
    with pytest.raises(ValidationError):
        AnnualCashflowRow(**{**row.model_dump(), "year": -1})

    # ScenarioFinancialResult: payback descontado >= simple permitido; invertido rechazado
    res_ok = _make_scenario_result(
        commercial_scenario=CommercialScenarioId.AUTOCONSUMO_LOCAL,
        payback_simple_years=6.5,
        payback_discounted_years=9.2,
    )
    assert res_ok.payback_discounted_years >= res_ok.payback_simple_years

    # Caso WACC == 0: payback descontado == simple es válido
    res_eq = _make_scenario_result(
        commercial_scenario=CommercialScenarioId.AUTOCONSUMO_LOCAL,
        wacc_nominal_pct=0.0,
        payback_simple_years=6.5,
        payback_discounted_years=6.5,
    )
    assert res_eq.payback_discounted_years == pytest.approx(res_eq.payback_simple_years)

    with pytest.raises(ValidationError, match="Payback descontado"):
        _make_scenario_result(
            commercial_scenario=CommercialScenarioId.AUTOCONSUMO_LOCAL,
            payback_simple_years=8.0,
            payback_discounted_years=7.5,
        )

    # Rechazo de B1 en ScenarioFinancialResult
    with pytest.raises(ValidationError):
        _make_scenario_result(layout_id="B1_TRACKER")

    # Phase4CashflowsIntermediate exige exactamente las 12 combinaciones B2 (2x3x2)
    scenarios_12 = _make_all_12_scenarios()
    inter = Phase4CashflowsIntermediate(
        verified_inputs=_make_verified_inputs(),
        scenarios=scenarios_12,
    )
    assert len(inter.scenarios) == 12

    # Si falta una combinación y se duplica otra (siguen siendo 12 elementos) -> rechazo
    dup_scenarios = list(scenarios_12[:-1]) + [scenarios_12[0]]
    with pytest.raises(ValidationError, match="12 combinaciones B2"):
        Phase4CashflowsIntermediate(
            verified_inputs=_make_verified_inputs(),
            scenarios=dup_scenarios,
        )

    # Menos de 12 elementos -> rechazo
    with pytest.raises(ValidationError):
        Phase4CashflowsIntermediate(
            verified_inputs=_make_verified_inputs(),
            scenarios=scenarios_12[:11],
        )


@pytest.mark.rf("RF-043")
def test_rf043_tornado_distribution_and_montecarlo_validators() -> None:
    """Valida orden Tornado, cuantiles DistributionStats y validador simétrico IRR en MonteCarloResult."""
    tornado_ok = _make_tornado()
    assert len(tornado_ok.items) == 6

    # Orden no descendente en Tornado -> rechazo
    unsorted_items = list(tornado_ok.items)
    unsorted_items[0], unsorted_items[1] = unsorted_items[1], unsorted_items[0]
    with pytest.raises(ValidationError, match="descendentemente"):
        _make_tornado(items=unsorted_items)

    # Número de palancas != 6 -> rechazo
    with pytest.raises(ValidationError):
        _make_tornado(items=tornado_ok.items[:5])

    # Rechazo de B1 en TornadoAnalysisResult
    with pytest.raises(ValidationError):
        _make_tornado(layout_id="B1_FIXED")

    # DistributionStats válido (normal y colapso determinista std == 0)
    stats_ok = _make_dist_stats()
    assert stats_ok.min_val <= stats_ok.p10 <= stats_ok.p50 <= stats_ok.p90 <= stats_ok.max_val
    stats_det = _make_dist_stats(
        min_val=100.0, p10=100.0, p50=100.0, p90=100.0, max_val=100.0, mean=100.0, std=0.0
    )
    assert stats_det.std == 0.0

    # Violaciones de orden de cuantiles -> rechazo
    with pytest.raises(ValidationError, match="Orden de cuantiles"):
        _make_dist_stats(min_val=-200000.0, p10=-250000.0)
    with pytest.raises(ValidationError, match="Orden de cuantiles"):
        _make_dist_stats(p10=-200000.0, p50=-260000.0)
    with pytest.raises(ValidationError, match="Orden de cuantiles"):
        _make_dist_stats(p50=-200000.0, p90=-250000.0)
    with pytest.raises(ValidationError, match="Orden de cuantiles"):
        _make_dist_stats(p90=-100000.0, max_val=-150000.0)

    # MonteCarloResult válido sin TIR real y con TIR real
    mc_no_irr = _make_montecarlo(CommercialScenarioId.PPA_10Y_MERCHANT_20Y, with_valid_irr=False)
    assert mc_no_irr.valid_irr_count == 0
    assert mc_no_irr.irr_stats is None

    mc_with_irr = _make_montecarlo(CommercialScenarioId.AUTOCONSUMO_LOCAL, with_valid_irr=True)
    assert mc_with_irr.valid_irr_count == 5000
    assert mc_with_irr.irr_stats is not None

    # Suma valid_irr_count + invalid_irr_count != n_iterations -> rechazo
    with pytest.raises(ValidationError, match="n_iterations"):
        _make_montecarlo(valid_irr_count=100, invalid_irr_count=4800, irr_stats=_make_dist_stats())

    # Validador simétrico: valid_irr_count == 0 con irr_stats != None -> rechazo
    with pytest.raises(ValidationError, match="irr_stats debe ser None"):
        _make_montecarlo(valid_irr_count=0, invalid_irr_count=5000, irr_stats=_make_dist_stats())

    # Validador simétrico: valid_irr_count > 0 con irr_stats is None -> rechazo
    with pytest.raises(ValidationError, match="irr_stats no puede ser None"):
        _make_montecarlo(valid_irr_count=250, invalid_irr_count=4750, irr_stats=None)

    # Phase4RiskIntermediate válido
    risk = Phase4RiskIntermediate(
        tornado_ppa=_make_tornado(CommercialScenarioId.PPA_10Y_MERCHANT_20Y),
        tornado_autoconsumo=_make_tornado(CommercialScenarioId.AUTOCONSUMO_LOCAL),
        montecarlo_ppa=mc_no_irr,
        montecarlo_autoconsumo=mc_with_irr,
        samples_csv_path="data/processed/phase4_montecarlo_samples.csv",
    )
    assert risk.montecarlo_ppa.n_iterations == 5000


@pytest.mark.rf("RF-044")
@pytest.mark.rf("RF-045")
def test_rf044_rf045_gate4_and_phase4_summary_b1_rejection() -> None:
    """Valida Gate4Assessment, LayoutEconomicComparisonItem y rechazo de B1 en Phase4Summary."""
    gate4 = _make_gate4()
    assert gate4.inherited_phase1_verdict == GateVerdict.NO_GO
    assert gate4.overall_verdict == GateVerdict.NO_GO
    assert len(gate4.criteria) == 5
    assert len(gate4.self_consumption_criteria) == 5

    # Rechazo de B1 y de longitud != 5 en Gate4Assessment
    with pytest.raises(ValidationError):
        _make_gate4(reference_layout_id="B1_TRACKER")
    with pytest.raises(ValidationError):
        _make_gate4(criteria=gate4.criteria[:4])
    with pytest.raises(ValidationError):
        _make_gate4(self_consumption_criteria=gate4.self_consumption_criteria[:4])

    # Rechazo de B1 en LayoutEconomicComparisonItem
    with pytest.raises(ValidationError):
        LayoutEconomicComparisonItem(
            commercial_scenario=CommercialScenarioId.PPA_10Y_MERCHANT_20Y,
            exceedance_level=ExceedanceLevel.P50,
            fixed_capex_eur=410000.0,
            tracker_capex_eur=440000.0,
            delta_capex_eur=30000.0,
            fixed_npv_eur=-300000.0,
            tracker_npv_eur=-290000.0,
            delta_npv_eur=10000.0,
            better_npv_layout_id="B1_FIXED",
        )

    figures = [
        "reports/figures/04_desglose_capex_lcoe_b2.png",
        "reports/figures/04_flujos_caja_acumulados_30a.png",
        "reports/figures/04_sensibilidad_tornado_van.png",
        "reports/figures/04_montecarlo_van_distribucion.png",
    ]
    summary_payload: dict[str, Any] = {
        "cadastral_reference_20": "12114A002001050000QP",
        "evaluated_layout_ids": ["B2_FIXED", "B2_TRACKER"],
        "discarded_layout_ids": ["B1_FIXED", "B1_TRACKER"],
        "discarded_scenarios_note": "Escenario B1 descartado definitivamente por el usuario.",
        "verified_inputs": _make_verified_inputs(),
        "market_assumptions": _make_market_assumptions(40),
        "scenarios": _make_all_12_scenarios(),
        "layout_comparisons": _make_layout_comparisons(),
        "tornado_ppa": _make_tornado(CommercialScenarioId.PPA_10Y_MERCHANT_20Y),
        "tornado_autoconsumo": _make_tornado(CommercialScenarioId.AUTOCONSUMO_LOCAL),
        "montecarlo_ppa": _make_montecarlo(CommercialScenarioId.PPA_10Y_MERCHANT_20Y, with_valid_irr=False),
        "montecarlo_autoconsumo": _make_montecarlo(CommercialScenarioId.AUTOCONSUMO_LOCAL, with_valid_irr=True),
        "gate4": gate4,
        "inputs_manifest_path": "data/processed/phase4_inputs_manifest.json",
        "figure_paths": figures,
        "didactic_report_md_path": "reports/04_informe_fase4.md",
    }
    summary = Phase4Summary(**summary_payload)
    assert summary.phase == "SPEC-04-modelo-financiero"
    assert set(summary.evaluated_layout_ids) == {"B2_FIXED", "B2_TRACKER"}
    assert set(summary.discarded_layout_ids) == {"B1_FIXED", "B1_TRACKER"}
    assert len(summary.market_assumptions) == 40
    assert len(summary.scenarios) == 12
    assert len(summary.layout_comparisons) == 6
    assert len(summary.figure_paths) == 4

    # Rechazo explícito de B1 en evaluated_layout_ids
    with pytest.raises(ValidationError, match="B2_FIXED y B2_TRACKER"):
        Phase4Summary(**{**summary_payload, "evaluated_layout_ids": ["B1_FIXED", "B2_TRACKER"]})

    # Rechazo si discarded_layout_ids != {"B1_FIXED", "B1_TRACKER"}
    with pytest.raises(ValidationError, match="discarded_layout_ids"):
        Phase4Summary(**{**summary_payload, "discarded_layout_ids": ["B1_FIXED", "B2_FIXED"]})

    # Rechazo si market_assumptions < 30, layout_comparisons != 6 o figure_paths != 4
    with pytest.raises(ValidationError):
        Phase4Summary(**{**summary_payload, "market_assumptions": _make_market_assumptions(29)})
    with pytest.raises(ValidationError):
        Phase4Summary(**{**summary_payload, "layout_comparisons": _make_layout_comparisons()[:5]})
    with pytest.raises(ValidationError):
        Phase4Summary(**{**summary_payload, "figure_paths": figures[:3]})
