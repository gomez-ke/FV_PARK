"""Tests TDD para la Tarea T4.5 (RF-044): Matriz de Decisión Gate 4 (Doble Veredicto),
Comparativa Económica B2_FIXED vs. B2_TRACKER, Manifiesto SHA-256 (17 artefactos)
y Contrato Consolidado phase4_summary.json.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List

import pytest
import yaml

from fv_dani.finance.gate4_matrix import (
    CANONICAL_FIGURE_PATHS,
    DIDACTIC_REPORT_REL_PATH,
    MANIFEST_REL_PATH,
    SUMMARY_REL_PATH,
    build_layout_economic_comparisons,
    build_phase4_inputs_manifest,
    compute_self_consumption_reference_price_year1,
    evaluate_gate4_criteria_for_case,
    evaluate_gate4_matrix,
    run_gate4_evaluation,
)
from fv_dani.regulatory.ogc_clients import compute_sha256
from fv_dani.schemas import (
    CommercialScenarioId,
    ExceedanceLevel,
    Gate4Assessment,
    GateVerdict,
    LayoutEconomicComparisonItem,
    MonteCarloResult,
    Phase3Summary,
    Phase4CashflowsIntermediate,
    Phase4FileDigest,
    Phase4RiskIntermediate,
    Phase4Summary,
    ScenarioFinancialResult,
)


REPO_ROOT = Path(__file__).resolve().parents[1]

EXPECTED_17_MANIFEST_PATHS: List[str] = [
    "data/processed/phase0_summary.json",
    "data/processed/phase2_summary.json",
    "data/processed/phase3_summary.json",
    "config/project_params.yaml",
    "data/processed/phase4_cashflows_b2_fixed_ppa_p50.csv",
    "data/processed/phase4_cashflows_b2_fixed_ppa_p90.csv",
    "data/processed/phase4_cashflows_b2_fixed_merchant_p50.csv",
    "data/processed/phase4_cashflows_b2_fixed_merchant_p90.csv",
    "data/processed/phase4_cashflows_b2_fixed_autoconsumo_p50.csv",
    "data/processed/phase4_cashflows_b2_fixed_autoconsumo_p90.csv",
    "data/processed/phase4_cashflows_b2_tracker_ppa_p50.csv",
    "data/processed/phase4_cashflows_b2_tracker_ppa_p90.csv",
    "data/processed/phase4_cashflows_b2_tracker_merchant_p50.csv",
    "data/processed/phase4_cashflows_b2_tracker_merchant_p90.csv",
    "data/processed/phase4_cashflows_b2_tracker_autoconsumo_p50.csv",
    "data/processed/phase4_cashflows_b2_tracker_autoconsumo_p90.csv",
    "data/processed/phase4_montecarlo_samples.csv",
]

EXPECTED_CANONICAL_FIGURES: List[str] = [
    "reports/figures/04_desglose_capex_lcoe_b2.png",
    "reports/figures/04_flujos_caja_acumulados_30a.png",
    "reports/figures/04_sensibilidad_tornado_van.png",
    "reports/figures/04_montecarlo_van_distribucion.png",
]


def _load_fin_phase4_cfg() -> Dict[str, Any]:
    raw = yaml.safe_load((REPO_ROOT / "config" / "project_params.yaml").read_text(encoding="utf-8"))
    return raw["financial_phase4"]


def _load_real_cashflows() -> Phase4CashflowsIntermediate:
    return Phase4CashflowsIntermediate.model_validate_json(
        (REPO_ROOT / "data" / "processed" / "phase4_cashflows_summary.json").read_text(encoding="utf-8")
    )


def _load_real_risk() -> Phase4RiskIntermediate:
    return Phase4RiskIntermediate.model_validate_json(
        (REPO_ROOT / "data" / "processed" / "phase4_risk_analysis.json").read_text(encoding="utf-8")
    )


def _load_real_phase3() -> Phase3Summary:
    return Phase3Summary.model_validate_json(
        (REPO_ROOT / "data" / "processed" / "phase3_summary.json").read_text(encoding="utf-8")
    )


def _make_all_go_case() -> tuple[
    ScenarioFinancialResult,
    MonteCarloResult,
    float,
    Dict[str, float],
]:
    """Construye una pareja sintética (escenario, Monte Carlo) con los 5 criterios en GO."""
    cfg = _load_fin_phase4_cfg()
    thresholds = {k: float(v) for k, v in cfg["gate4_thresholds"].items()}
    cashflows = _load_real_cashflows()
    risk = _load_real_risk()

    sc = next(
        s
        for s in cashflows.scenarios
        if s.layout_id == "B2_TRACKER"
        and s.commercial_scenario == CommercialScenarioId.PPA_10Y_MERCHANT_20Y
        and s.exceedance_level == ExceedanceLevel.P50
    ).model_copy(deep=True)
    mc = risk.montecarlo_ppa.model_copy(deep=True)

    ref_price = float(cfg["prices"]["ppa_price_eur_per_mwh"])  # 48.0 €/MWh
    sc.npv_eur = 50_000.0  # > 0.0 -> GO
    sc.irr_pct = 10.5  # >= 7.5 + 1.5 = 9.0 -> GO
    sc.lcoe_pre_tax_eur_per_mwh = 40.0
    sc.lcoe_eur_per_mwh = 45.0  # <= 1.00 * 48.0 -> GO
    sc.payback_simple_years = 9.0
    sc.payback_discounted_years = 12.5  # <= 15.0 -> GO
    mc.prob_npv_positive_pct = 85.0  # >= 75.0 -> GO
    return sc, mc, ref_price, thresholds


def _make_all_go_matrix_inputs() -> tuple[
    List[ScenarioFinancialResult],
    Phase4RiskIntermediate,
    Phase3Summary,
    Dict[str, Any],
    Dict[str, float],
]:
    """Construye entradas sintéticas para evaluate_gate4_matrix donde PPA P50 y Autoconsumo son GO."""
    cfg = _load_fin_phase4_cfg()
    prices_cfg = dict(cfg["prices"])
    thresholds = {k: float(v) for k, v in cfg["gate4_thresholds"].items()}
    cashflows = _load_real_cashflows().model_copy(deep=True)
    risk = _load_real_risk().model_copy(deep=True)
    phase3 = _load_real_phase3().model_copy(deep=True)

    for sc in cashflows.scenarios:
        if (
            sc.layout_id == "B2_TRACKER"
            and sc.commercial_scenario == CommercialScenarioId.PPA_10Y_MERCHANT_20Y
            and sc.exceedance_level == ExceedanceLevel.P50
        ):
            sc.npv_eur = 65_000.0
            sc.irr_pct = 11.2
            sc.lcoe_pre_tax_eur_per_mwh = 39.0
            sc.lcoe_eur_per_mwh = 44.0  # <= 48.0
            sc.payback_simple_years = 8.5
            sc.payback_discounted_years = 11.8

    risk.montecarlo_ppa.prob_npv_positive_pct = 88.0
    risk.montecarlo_autoconsumo.prob_npv_positive_pct = 96.64
    return cashflows.scenarios, risk, phase3, prices_cfg, thresholds


# ---------------------------------------------------------------------------
# 1. Comparativa económica B2_FIXED vs. B2_TRACKER (6 combinaciones)
# ---------------------------------------------------------------------------


@pytest.mark.rf("RF-044")
def test_build_layout_economic_comparisons_generates_6_items_and_exact_deltas() -> None:
    cashflows = _load_real_cashflows()
    comparisons = build_layout_economic_comparisons(cashflows.scenarios)

    assert len(comparisons) == 6
    expected_pairs = [
        (CommercialScenarioId.PPA_10Y_MERCHANT_20Y, ExceedanceLevel.P50),
        (CommercialScenarioId.PPA_10Y_MERCHANT_20Y, ExceedanceLevel.P90),
        (CommercialScenarioId.MERCHANT_100, ExceedanceLevel.P50),
        (CommercialScenarioId.MERCHANT_100, ExceedanceLevel.P90),
        (CommercialScenarioId.AUTOCONSUMO_LOCAL, ExceedanceLevel.P50),
        (CommercialScenarioId.AUTOCONSUMO_LOCAL, ExceedanceLevel.P90),
    ]
    assert [(c.commercial_scenario, c.exceedance_level) for c in comparisons] == expected_pairs

    by_key = {(s.layout_id, s.commercial_scenario, s.exceedance_level): s for s in cashflows.scenarios}
    for item in comparisons:
        assert isinstance(item, LayoutEconomicComparisonItem)
        fixed = by_key[("B2_FIXED", item.commercial_scenario, item.exceedance_level)]
        tracker = by_key[("B2_TRACKER", item.commercial_scenario, item.exceedance_level)]

        assert item.fixed_capex_eur == pytest.approx(fixed.capex.total_capex_year0_eur)
        assert item.tracker_capex_eur == pytest.approx(tracker.capex.total_capex_year0_eur)
        assert item.delta_capex_eur == pytest.approx(
            tracker.capex.total_capex_year0_eur - fixed.capex.total_capex_year0_eur
        )
        assert item.fixed_lcoe_eur_per_mwh == pytest.approx(fixed.lcoe_eur_per_mwh)
        assert item.tracker_lcoe_eur_per_mwh == pytest.approx(tracker.lcoe_eur_per_mwh)
        assert item.delta_lcoe_eur_per_mwh == pytest.approx(
            tracker.lcoe_eur_per_mwh - fixed.lcoe_eur_per_mwh  # type: ignore[operator]
        )
        assert item.fixed_npv_eur == pytest.approx(fixed.npv_eur)
        assert item.tracker_npv_eur == pytest.approx(tracker.npv_eur)
        assert item.delta_npv_eur == pytest.approx(tracker.npv_eur - fixed.npv_eur)
        expected_better = "B2_TRACKER" if tracker.npv_eur > fixed.npv_eur else "B2_FIXED"
        assert item.better_npv_layout_id == expected_better

    # En datos reales de Torás: venta a red -> B2_FIXED pierde menos VAN; autoconsumo -> B2_TRACKER gana más VAN
    comp_by_pair = {(c.commercial_scenario, c.exceedance_level): c for c in comparisons}
    assert comp_by_pair[(CommercialScenarioId.PPA_10Y_MERCHANT_20Y, ExceedanceLevel.P50)].better_npv_layout_id == "B2_FIXED"
    assert comp_by_pair[(CommercialScenarioId.AUTOCONSUMO_LOCAL, ExceedanceLevel.P50)].better_npv_layout_id == "B2_TRACKER"


@pytest.mark.rf("RF-044")
def test_build_layout_economic_comparisons_tie_breaks_to_fixed_and_handles_none_lcoe() -> None:
    cashflows = _load_real_cashflows().model_copy(deep=True)
    fixed_ppa = next(
        s
        for s in cashflows.scenarios
        if s.layout_id == "B2_FIXED"
        and s.commercial_scenario == CommercialScenarioId.PPA_10Y_MERCHANT_20Y
        and s.exceedance_level == ExceedanceLevel.P50
    )
    tracker_ppa = next(
        s
        for s in cashflows.scenarios
        if s.layout_id == "B2_TRACKER"
        and s.commercial_scenario == CommercialScenarioId.PPA_10Y_MERCHANT_20Y
        and s.exceedance_level == ExceedanceLevel.P50
    )
    # Empate exacto de VAN -> debe elegir B2_FIXED
    tracker_ppa.npv_eur = fixed_ppa.npv_eur
    tracker_ppa.lcoe_eur_per_mwh = None

    comparisons = build_layout_economic_comparisons(cashflows.scenarios)
    ppa_p50 = next(
        c
        for c in comparisons
        if c.commercial_scenario == CommercialScenarioId.PPA_10Y_MERCHANT_20Y
        and c.exceedance_level == ExceedanceLevel.P50
    )
    assert ppa_p50.delta_npv_eur == pytest.approx(0.0)
    assert ppa_p50.better_npv_layout_id == "B2_FIXED"
    assert ppa_p50.delta_lcoe_eur_per_mwh is None


@pytest.mark.rf("RF-044")
def test_build_layout_economic_comparisons_rejects_incomplete_scenarios() -> None:
    cashflows = _load_real_cashflows()
    with pytest.raises(ValueError, match="12"):
        build_layout_economic_comparisons(cashflows.scenarios[:6])


# ---------------------------------------------------------------------------
# 2. Precio de referencia de autoconsumo calculado puramente desde prices_cfg
# ---------------------------------------------------------------------------


@pytest.mark.rf("RF-044")
def test_compute_self_consumption_reference_price_year1_pure() -> None:
    prices_cfg = _load_fin_phase4_cfg()["prices"]
    # 0.85 * 115.0 + 0.15 * 35.0 = 97.75 + 5.25 = 103.0
    assert compute_self_consumption_reference_price_year1(prices_cfg) == pytest.approx(103.0)

    custom = {
        "self_consumption_ratio": 0.70,
        "self_consumption_tariff_eur_per_mwh": 120.0,
        "self_consumption_surplus_eur_per_mwh": 40.0,
    }
    assert compute_self_consumption_reference_price_year1(custom) == pytest.approx(96.0)


# ---------------------------------------------------------------------------
# 3. Evaluación determinista de los 5 criterios (límites GO / CONDICIONADO / NO_GO)
# ---------------------------------------------------------------------------


@pytest.mark.rf("RF-044")
def test_evaluate_gate4_criteria_for_case_all_go_and_contextual_notes() -> None:
    sc, mc, ref_price, thresholds = _make_all_go_case()
    p90 = sc.model_copy(deep=True)
    p90.exceedance_level = ExceedanceLevel.P90
    p90.npv_eur = 38_500.0
    auto = sc.model_copy(deep=True)
    auto.commercial_scenario = CommercialScenarioId.AUTOCONSUMO_LOCAL
    auto.npv_eur = 134_196.02

    verdict, criteria = evaluate_gate4_criteria_for_case(
        sc,
        mc,
        reference_price_eur_per_mwh=ref_price,
        thresholds=thresholds,
        p90_scenario=p90,
        autoconsumo_scenario=auto,
    )
    assert verdict == GateVerdict.GO
    assert len(criteria) == 5
    assert all(c.verdict == GateVerdict.GO for c in criteria)
    # Justificación de Criterio 1 incluye VAN P90 y VAN AUTOCONSUMO_LOCAL
    assert "P90" in criteria[0].justification
    assert "AUTOCONSUMO" in criteria[0].justification.upper()


@pytest.mark.rf("RF-044")
def test_evaluate_gate4_criteria_boundaries_npv() -> None:
    sc, mc, ref_price, thresholds = _make_all_go_case()
    capex0 = sc.capex.total_capex_year0_eur
    cond_floor = -0.15 * capex0

    # Exactamente 0.0 -> CONDICIONADO (regla: GO si > 0.0; CONDICIONADO si [-15%*CAPEX0, 0.0])
    sc.npv_eur = 0.0
    v_zero, c_zero = evaluate_gate4_criteria_for_case(sc, mc, ref_price, thresholds)
    assert c_zero[0].verdict == GateVerdict.CONDICIONADO
    assert v_zero == GateVerdict.CONDICIONADO

    # Exactamente en el límite inferior -15 % * CAPEX_0 -> CONDICIONADO
    sc.npv_eur = cond_floor
    v_floor, c_floor = evaluate_gate4_criteria_for_case(sc, mc, ref_price, thresholds)
    assert c_floor[0].verdict == GateVerdict.CONDICIONADO
    assert v_floor == GateVerdict.CONDICIONADO

    # Ligeramente por debajo de -15 % * CAPEX_0 -> NO_GO
    sc.npv_eur = cond_floor - 1.0
    v_nogo, c_nogo = evaluate_gate4_criteria_for_case(sc, mc, ref_price, thresholds)
    assert c_nogo[0].verdict == GateVerdict.NO_GO
    assert v_nogo == GateVerdict.NO_GO


@pytest.mark.rf("RF-044")
def test_evaluate_gate4_criteria_boundaries_irr_vs_wacc() -> None:
    sc, mc, ref_price, thresholds = _make_all_go_case()
    # WACC = 7.5 %, GO >= 9.0 %, CONDICIONADO [7.5 %, 9.0 %), NO_GO < 7.5 % o None
    sc.irr_pct = 9.0
    v_go, c_go = evaluate_gate4_criteria_for_case(sc, mc, ref_price, thresholds)
    assert c_go[1].verdict == GateVerdict.GO
    assert v_go == GateVerdict.GO

    sc.irr_pct = 8.99
    v_cond_hi, c_cond_hi = evaluate_gate4_criteria_for_case(sc, mc, ref_price, thresholds)
    assert c_cond_hi[1].verdict == GateVerdict.CONDICIONADO
    assert v_cond_hi == GateVerdict.CONDICIONADO

    sc.irr_pct = 7.5
    v_cond_lo, c_cond_lo = evaluate_gate4_criteria_for_case(sc, mc, ref_price, thresholds)
    assert c_cond_lo[1].verdict == GateVerdict.CONDICIONADO
    assert v_cond_lo == GateVerdict.CONDICIONADO

    sc.irr_pct = 7.49
    v_nogo, c_nogo = evaluate_gate4_criteria_for_case(sc, mc, ref_price, thresholds)
    assert c_nogo[1].verdict == GateVerdict.NO_GO
    assert v_nogo == GateVerdict.NO_GO

    sc.irr_pct = None
    v_none, c_none = evaluate_gate4_criteria_for_case(sc, mc, ref_price, thresholds)
    assert c_none[1].verdict == GateVerdict.NO_GO
    assert v_none == GateVerdict.NO_GO
    assert "None" not in c_none[1].measured_value
    assert "None" not in c_none[1].justification


@pytest.mark.rf("RF-044")
def test_evaluate_gate4_criteria_lcoe_uses_post_tax_and_boundaries() -> None:
    sc, mc, ref_price, thresholds = _make_all_go_case()
    # ref_price = 48.0 €/MWh -> GO <= 48.0, CONDICIONADO (48.0, 60.0], NO_GO > 60.0 o None

    # Caso crítico RF-044: LCOE pre-impuestos sería GO (45.0 <= 48.0), pero LCOE post-impuestos es > 60.0 -> NO_GO!
    sc.lcoe_pre_tax_eur_per_mwh = 45.0
    sc.lcoe_eur_per_mwh = 61.0
    v_post, c_post = evaluate_gate4_criteria_for_case(sc, mc, ref_price, thresholds)
    assert c_post[2].verdict == GateVerdict.NO_GO
    assert v_post == GateVerdict.NO_GO

    # Frontera exacta GO: LCOE == 1.00 * ref_price
    sc.lcoe_eur_per_mwh = ref_price * 1.00
    v_go, c_go = evaluate_gate4_criteria_for_case(sc, mc, ref_price, thresholds)
    assert c_go[2].verdict == GateVerdict.GO
    assert v_go == GateVerdict.GO

    # Frontera exacta CONDICIONADO: LCOE == 1.25 * ref_price
    sc.lcoe_eur_per_mwh = ref_price * 1.25
    v_cond, c_cond = evaluate_gate4_criteria_for_case(sc, mc, ref_price, thresholds)
    assert c_cond[2].verdict == GateVerdict.CONDICIONADO
    assert v_cond == GateVerdict.CONDICIONADO

    # LCOE == None -> NO_GO sin "None"
    sc.lcoe_eur_per_mwh = None
    v_none, c_none = evaluate_gate4_criteria_for_case(sc, mc, ref_price, thresholds)
    assert c_none[2].verdict == GateVerdict.NO_GO
    assert v_none == GateVerdict.NO_GO
    assert "None" not in c_none[2].measured_value


@pytest.mark.rf("RF-044")
def test_evaluate_gate4_criteria_boundaries_payback_and_montecarlo() -> None:
    sc, mc, ref_price, thresholds = _make_all_go_case()

    # Payback descontado: GO <= 15.0, CONDICIONADO (15.0, 22.0], NO_GO > 22.0 o None
    sc.payback_discounted_years = 15.0
    assert evaluate_gate4_criteria_for_case(sc, mc, ref_price, thresholds)[1][3].verdict == GateVerdict.GO

    sc.payback_discounted_years = 15.01
    assert evaluate_gate4_criteria_for_case(sc, mc, ref_price, thresholds)[1][3].verdict == GateVerdict.CONDICIONADO

    sc.payback_discounted_years = 22.0
    assert evaluate_gate4_criteria_for_case(sc, mc, ref_price, thresholds)[1][3].verdict == GateVerdict.CONDICIONADO

    sc.payback_discounted_years = 22.01
    assert evaluate_gate4_criteria_for_case(sc, mc, ref_price, thresholds)[1][3].verdict == GateVerdict.NO_GO

    sc.payback_discounted_years = None
    _, c_pb_none = evaluate_gate4_criteria_for_case(sc, mc, ref_price, thresholds)
    assert c_pb_none[3].verdict == GateVerdict.NO_GO
    assert "None" not in c_pb_none[3].measured_value

    # Restaurar payback a GO y probar Monte Carlo P(VAN > 0): GO >= 75 %, CONDICIONADO [40 %, 75 %), NO_GO < 40 %
    sc.payback_discounted_years = 12.0
    mc.prob_npv_positive_pct = 75.0
    assert evaluate_gate4_criteria_for_case(sc, mc, ref_price, thresholds)[1][4].verdict == GateVerdict.GO

    mc.prob_npv_positive_pct = 74.99
    assert evaluate_gate4_criteria_for_case(sc, mc, ref_price, thresholds)[1][4].verdict == GateVerdict.CONDICIONADO

    mc.prob_npv_positive_pct = 40.0
    assert evaluate_gate4_criteria_for_case(sc, mc, ref_price, thresholds)[1][4].verdict == GateVerdict.CONDICIONADO

    mc.prob_npv_positive_pct = 39.99
    assert evaluate_gate4_criteria_for_case(sc, mc, ref_price, thresholds)[1][4].verdict == GateVerdict.NO_GO


# ---------------------------------------------------------------------------
# 4. Doble Veredicto Obligatorio y Prioridad NO_GO > CONDICIONADO > GO
# ---------------------------------------------------------------------------


@pytest.mark.rf("RF-044")
def test_evaluate_gate4_matrix_financial_go_still_nogo_when_phase1_is_nogo() -> None:
    scenarios, risk, phase3, prices_cfg, thresholds = _make_all_go_matrix_inputs()
    assert phase3.gate3.inherited_phase1_verdict == GateVerdict.NO_GO

    gate4 = evaluate_gate4_matrix(scenarios, risk, phase3, prices_cfg, thresholds)
    assert isinstance(gate4, Gate4Assessment)
    assert gate4.financial_phase4_verdict == GateVerdict.GO
    assert gate4.self_consumption_sensitivity_verdict == GateVerdict.GO
    assert gate4.inherited_phase1_verdict == GateVerdict.NO_GO
    assert gate4.inherited_phase1_net_free_area_m2 == pytest.approx(0.0)
    # Caso límite RF-044: incluso con finanzas GO, el bloqueo heredado de Fase 1 impone overall_verdict == NO_GO
    assert gate4.overall_verdict == GateVerdict.NO_GO
    assert gate4.reference_layout_id == "B2_TRACKER"
    assert gate4.reference_commercial_scenario == CommercialScenarioId.PPA_10Y_MERCHANT_20Y
    assert len(gate4.criteria) == 5
    assert len(gate4.self_consumption_criteria) == 5


@pytest.mark.rf("RF-044")
@pytest.mark.parametrize(
    ("inh_p1", "inh_p2_ov", "inh_p3_ov", "fin_override", "expected_overall"),
    [
        (GateVerdict.GO, GateVerdict.GO, GateVerdict.GO, "GO", GateVerdict.GO),
        (GateVerdict.GO, GateVerdict.GO, GateVerdict.GO, "CONDICIONADO", GateVerdict.CONDICIONADO),
        (GateVerdict.GO, GateVerdict.GO, GateVerdict.GO, "NO_GO", GateVerdict.NO_GO),
        (GateVerdict.CONDICIONADO, GateVerdict.GO, GateVerdict.GO, "GO", GateVerdict.CONDICIONADO),
        (GateVerdict.GO, GateVerdict.CONDICIONADO, GateVerdict.GO, "GO", GateVerdict.CONDICIONADO),
        (GateVerdict.GO, GateVerdict.GO, GateVerdict.CONDICIONADO, "GO", GateVerdict.CONDICIONADO),
        (GateVerdict.NO_GO, GateVerdict.GO, GateVerdict.GO, "GO", GateVerdict.NO_GO),
        (GateVerdict.GO, GateVerdict.NO_GO, GateVerdict.GO, "GO", GateVerdict.NO_GO),
        (GateVerdict.GO, GateVerdict.GO, GateVerdict.NO_GO, "GO", GateVerdict.NO_GO),
    ],
)
def test_evaluate_gate4_matrix_overall_verdict_priority(
    inh_p1: GateVerdict,
    inh_p2_ov: GateVerdict,
    inh_p3_ov: GateVerdict,
    fin_override: str,
    expected_overall: GateVerdict,
) -> None:
    scenarios, risk, phase3, prices_cfg, thresholds = _make_all_go_matrix_inputs()
    phase3.gate3.inherited_phase1_verdict = inh_p1
    phase3.gate3.inherited_phase2_overall_verdict = inh_p2_ov
    phase3.gate3.overall_verdict = inh_p3_ov

    if fin_override == "CONDICIONADO":
        risk.montecarlo_ppa.prob_npv_positive_pct = 55.0
    elif fin_override == "NO_GO":
        risk.montecarlo_ppa.prob_npv_positive_pct = 10.0

    gate4 = evaluate_gate4_matrix(scenarios, risk, phase3, prices_cfg, thresholds)
    assert gate4.financial_phase4_verdict == GateVerdict(fin_override)
    assert gate4.overall_verdict == expected_overall


@pytest.mark.rf("RF-044")
def test_build_phase4_inputs_manifest_missing_file_raises(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        build_phase4_inputs_manifest(tmp_path, cadastral_reference_20="12114A002001050000QP")


# ---------------------------------------------------------------------------
# 5. Integración offline no destructiva sobre REPO_ROOT
# ---------------------------------------------------------------------------


@pytest.mark.rf("RF-044")
def test_run_gate4_evaluation_offline_nondestructive_and_valid_outputs() -> None:
    protected_files: List[Path] = [
        REPO_ROOT / "data" / "processed" / "phase0_summary.json",
        REPO_ROOT / "data" / "processed" / "phase1_summary.json",
        REPO_ROOT / "data" / "processed" / "phase2_summary.json",
        REPO_ROOT / "data" / "processed" / "phase3_summary.json",
        REPO_ROOT / "data" / "processed" / "phase4_cashflows_summary.json",
        REPO_ROOT / "data" / "processed" / "phase4_risk_analysis.json",
        REPO_ROOT / "data" / "processed" / "phase4_montecarlo_samples.csv",
        REPO_ROOT / "config" / "project_params.yaml",
    ]
    hashes_before = {p: compute_sha256(p) for p in protected_files}

    summary = run_gate4_evaluation(REPO_ROOT)

    # 1) Verificación estricta de no destructividad sobre Fases 0–3 e intermedios
    for path, expected_hash in hashes_before.items():
        assert compute_sha256(path) == expected_hash, f"Se modificó indebidamente el archivo protegido: {path}"

    # 2) Verificación del manifiesto SHA-256 (17 archivos exactos)
    manifest_path = REPO_ROOT / MANIFEST_REL_PATH
    assert manifest_path.is_file()
    manifest_payload = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert manifest_payload["phase"] == "SPEC-04-modelo-financiero"
    assert manifest_payload["cadastral_reference_20"] == "12114A002001050000QP"
    assert manifest_payload["total_artifacts"] == 17
    assert len(manifest_payload["artifacts"]) == 17

    digests = [Phase4FileDigest.model_validate(item) for item in manifest_payload["artifacts"]]
    assert [d.file_path for d in digests] == EXPECTED_17_MANIFEST_PATHS
    for digest in digests:
        disk_path = REPO_ROOT / digest.file_path
        assert disk_path.is_file()
        assert digest.sha256 == compute_sha256(disk_path)
        assert digest.size_bytes == disk_path.stat().st_size

    # 3) Verificación del contrato consolidado phase4_summary.json
    summary_path = REPO_ROOT / SUMMARY_REL_PATH
    assert summary_path.is_file()
    disk_summary = Phase4Summary.model_validate_json(summary_path.read_text(encoding="utf-8"))
    assert disk_summary == summary

    assert disk_summary.phase == "SPEC-04-modelo-financiero"
    assert disk_summary.cadastral_reference_20 == "12114A002001050000QP"
    assert disk_summary.evaluated_layout_ids == ["B2_FIXED", "B2_TRACKER"]
    assert disk_summary.discarded_layout_ids == ["B1_FIXED", "B1_TRACKER"]
    assert len(disk_summary.market_assumptions) == 40
    assert all(a.classification == "assumption_market_benchmark" for a in disk_summary.market_assumptions)
    assert len(disk_summary.scenarios) == 12
    assert len(disk_summary.layout_comparisons) == 6
    assert disk_summary.inputs_manifest_path == MANIFEST_REL_PATH
    assert disk_summary.figure_paths == EXPECTED_CANONICAL_FIGURES
    assert disk_summary.figure_paths == list(CANONICAL_FIGURE_PATHS)
    assert disk_summary.didactic_report_md_path == DIDACTIC_REPORT_REL_PATH
    assert disk_summary.didactic_report_md_path == "reports/04_informe_fase4.md"

    # 4) Veredicto real de Torás (doble veredicto + contraste venta a red vs. autoconsumo)
    g4 = disk_summary.gate4
    assert g4.inherited_phase1_verdict == GateVerdict.NO_GO
    assert g4.inherited_phase1_net_free_area_m2 == pytest.approx(0.0)
    assert g4.inherited_phase2_technical_verdict == GateVerdict.CONDICIONADO
    assert g4.inherited_phase2_overall_verdict == GateVerdict.NO_GO
    assert g4.inherited_phase3_technical_verdict == GateVerdict.CONDICIONADO
    assert g4.inherited_phase3_overall_verdict == GateVerdict.NO_GO
    assert g4.reference_layout_id == "B2_TRACKER"
    assert g4.reference_commercial_scenario == CommercialScenarioId.PPA_10Y_MERCHANT_20Y
    assert g4.financial_phase4_verdict == GateVerdict.NO_GO
    assert g4.self_consumption_sensitivity_verdict == GateVerdict.GO
    assert g4.overall_verdict == GateVerdict.NO_GO
    assert len(g4.criteria) == 5
    assert len(g4.self_consumption_criteria) == 5
    assert all(c.verdict == GateVerdict.NO_GO for c in g4.criteria)
    assert all(c.verdict == GateVerdict.GO for c in g4.self_consumption_criteria)
    assert len(g4.strategic_recommendations) >= 3
    assert len(g4.summary_explanation.strip()) > 40
