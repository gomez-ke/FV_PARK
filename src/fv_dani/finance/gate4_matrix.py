"""Matriz de decisión Gate 4 (doble veredicto), comparativa económica B2_FIXED vs. B2_TRACKER,
manifiesto criptográfico SHA-256 (17 artefactos) y contrato consolidado phase4_summary.json (RF-044).

Operación 100 % offline y estrictamente no destructiva sobre los artefactos verificados de
Fases 0, 1, 2, 3 y los resultados intermedios de Fase 4 (T4.3 y T4.4).
"""

from __future__ import annotations

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import tempfile
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from fv_dani.finance.inputs_loader import load_phase4_inputs
from fv_dani.regulatory.ogc_clients import compute_sha256
from fv_dani.schemas import (
    CommercialScenarioId,
    ExceedanceLevel,
    Gate4Assessment,
    Gate4CriterionEvaluation,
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


MANIFEST_REL_PATH: str = "data/processed/phase4_inputs_manifest.json"
SUMMARY_REL_PATH: str = "data/processed/phase4_summary.json"
CASHFLOWS_INTERMEDIATE_REL_PATH: str = "data/processed/phase4_cashflows_summary.json"
RISK_INTERMEDIATE_REL_PATH: str = "data/processed/phase4_risk_analysis.json"

CANONICAL_FIGURE_PATHS: Tuple[str, ...] = (
    "reports/figures/04_desglose_capex_lcoe_b2.png",
    "reports/figures/04_flujos_caja_acumulados_30a.png",
    "reports/figures/04_sensibilidad_tornado_van.png",
    "reports/figures/04_montecarlo_van_distribucion.png",
)
DIDACTIC_REPORT_REL_PATH: str = "reports/04_informe_fase4.md"

DEFAULT_GATE4_THRESHOLDS: Dict[str, float] = {
    "min_npv_go_eur": 0.0,
    "min_npv_cond_pct_of_capex": -15.0,
    "min_irr_spread_go_pp": 1.5,
    "min_irr_spread_cond_pp": 0.0,
    "max_lcoe_to_price_ratio_go": 1.00,
    "max_lcoe_to_price_ratio_cond": 1.25,
    "max_discounted_payback_go_years": 15.0,
    "max_discounted_payback_cond_years": 22.0,
    "min_mc_prob_npv_positive_go_pct": 75.0,
    "min_mc_prob_npv_positive_cond_pct": 40.0,
}

_APPROVED_B2_LAYOUTS: Tuple[str, str] = ("B2_FIXED", "B2_TRACKER")

_COMMERCIAL_SCENARIO_ORDER: Tuple[CommercialScenarioId, ...] = (
    CommercialScenarioId.PPA_10Y_MERCHANT_20Y,
    CommercialScenarioId.MERCHANT_100,
    CommercialScenarioId.AUTOCONSUMO_LOCAL,
)

_EXCEEDANCE_ORDER: Tuple[ExceedanceLevel, ...] = (
    ExceedanceLevel.P50,
    ExceedanceLevel.P90,
)

# Exactamente los 17 artefactos sellados por el manifiesto SHA-256 de Fase 4 (plan.md §3.1)
_MANIFEST_ARTIFACT_SPECS: Tuple[Tuple[str, str, str], ...] = (
    ("phase0_summary", "INPUT_PHASE0_PROCESSED", "data/processed/phase0_summary.json"),
    ("phase2_summary", "INPUT_PHASE2_PROCESSED", "data/processed/phase2_summary.json"),
    ("phase3_summary", "INPUT_PHASE3_PROCESSED", "data/processed/phase3_summary.json"),
    ("project_params_yaml", "INPUT_CONFIG", "config/project_params.yaml"),
    (
        "phase4_cashflows_b2_fixed_ppa_p50",
        "OUTPUT_CASHFLOW_CSV",
        "data/processed/phase4_cashflows_b2_fixed_ppa_p50.csv",
    ),
    (
        "phase4_cashflows_b2_fixed_ppa_p90",
        "OUTPUT_CASHFLOW_CSV",
        "data/processed/phase4_cashflows_b2_fixed_ppa_p90.csv",
    ),
    (
        "phase4_cashflows_b2_fixed_merchant_p50",
        "OUTPUT_CASHFLOW_CSV",
        "data/processed/phase4_cashflows_b2_fixed_merchant_p50.csv",
    ),
    (
        "phase4_cashflows_b2_fixed_merchant_p90",
        "OUTPUT_CASHFLOW_CSV",
        "data/processed/phase4_cashflows_b2_fixed_merchant_p90.csv",
    ),
    (
        "phase4_cashflows_b2_fixed_autoconsumo_p50",
        "OUTPUT_CASHFLOW_CSV",
        "data/processed/phase4_cashflows_b2_fixed_autoconsumo_p50.csv",
    ),
    (
        "phase4_cashflows_b2_fixed_autoconsumo_p90",
        "OUTPUT_CASHFLOW_CSV",
        "data/processed/phase4_cashflows_b2_fixed_autoconsumo_p90.csv",
    ),
    (
        "phase4_cashflows_b2_tracker_ppa_p50",
        "OUTPUT_CASHFLOW_CSV",
        "data/processed/phase4_cashflows_b2_tracker_ppa_p50.csv",
    ),
    (
        "phase4_cashflows_b2_tracker_ppa_p90",
        "OUTPUT_CASHFLOW_CSV",
        "data/processed/phase4_cashflows_b2_tracker_ppa_p90.csv",
    ),
    (
        "phase4_cashflows_b2_tracker_merchant_p50",
        "OUTPUT_CASHFLOW_CSV",
        "data/processed/phase4_cashflows_b2_tracker_merchant_p50.csv",
    ),
    (
        "phase4_cashflows_b2_tracker_merchant_p90",
        "OUTPUT_CASHFLOW_CSV",
        "data/processed/phase4_cashflows_b2_tracker_merchant_p90.csv",
    ),
    (
        "phase4_cashflows_b2_tracker_autoconsumo_p50",
        "OUTPUT_CASHFLOW_CSV",
        "data/processed/phase4_cashflows_b2_tracker_autoconsumo_p50.csv",
    ),
    (
        "phase4_cashflows_b2_tracker_autoconsumo_p90",
        "OUTPUT_CASHFLOW_CSV",
        "data/processed/phase4_cashflows_b2_tracker_autoconsumo_p90.csv",
    ),
    (
        "phase4_montecarlo_samples",
        "OUTPUT_MONTECARLO_CSV",
        "data/processed/phase4_montecarlo_samples.csv",
    ),
)


def _atomic_write_text(target_path: Path, text: str) -> None:
    """Escribe un archivo de texto UTF-8 de forma atómica (tmp + fsync + replace)."""
    target_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path: Optional[Path] = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=target_path.parent,
            prefix=f".{target_path.name}.",
            suffix=".tmp",
            delete=False,
        ) as fh:
            tmp_path = Path(fh.name)
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_path, target_path)
    except Exception:
        if tmp_path is not None and tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise


def _resolve_thresholds(thresholds: Optional[Mapping[str, Any]]) -> Dict[str, float]:
    """Combina umbrales proporcionados con DEFAULT_GATE4_THRESHOLDS."""
    resolved = dict(DEFAULT_GATE4_THRESHOLDS)
    if thresholds is not None:
        for key, value in thresholds.items():
            if key in resolved and value is not None:
                resolved[key] = float(value)
    return resolved


def _consolidate_verdicts(verdicts: Sequence[GateVerdict]) -> GateVerdict:
    """Aplica la prioridad determinista estricta NO_GO > CONDICIONADO > GO."""
    if GateVerdict.NO_GO in verdicts:
        return GateVerdict.NO_GO
    if GateVerdict.CONDICIONADO in verdicts:
        return GateVerdict.CONDICIONADO
    return GateVerdict.GO


def _index_12_b2_scenarios(
    scenarios: Sequence[ScenarioFinancialResult],
) -> Dict[Tuple[str, CommercialScenarioId, ExceedanceLevel], ScenarioFinancialResult]:
    """Indexa exactamente las 12 combinaciones B2 (2×3×2) rechazando B1 o conjuntos incompletos."""
    by_key: Dict[Tuple[str, CommercialScenarioId, ExceedanceLevel], ScenarioFinancialResult] = {}
    for scenario in scenarios:
        if scenario.layout_id.startswith("B1") or scenario.layout_id not in _APPROVED_B2_LAYOUTS:
            raise ValueError(
                f"Escenario no aprobado en Fase 4: '{scenario.layout_id}' "
                f"(solo se permiten {list(_APPROVED_B2_LAYOUTS)})."
            )
        key = (scenario.layout_id, scenario.commercial_scenario, scenario.exceedance_level)
        if key in by_key:
            raise ValueError(f"Combinación financiera duplicada en Gate 4: {key}.")
        by_key[key] = scenario

    expected_keys = {
        (lid, cs, ex)
        for lid in _APPROVED_B2_LAYOUTS
        for cs in _COMMERCIAL_SCENARIO_ORDER
        for ex in _EXCEEDANCE_ORDER
    }
    if set(by_key.keys()) != expected_keys:
        raise ValueError(
            f"Se requieren exactamente las 12 combinaciones financieras B2 (2×3×2); "
            f"recibidas {len(by_key)}."
        )
    return by_key


def compute_self_consumption_reference_price_year1(prices_cfg: Mapping[str, Any]) -> float:
    """Calcula puramente desde ``prices_cfg`` el precio efectivo Año 1 en AUTOCONSUMO_LOCAL (€/MWh)."""
    sc_ratio = float(prices_cfg["self_consumption_ratio"])
    sc_tariff = float(prices_cfg["self_consumption_tariff_eur_per_mwh"])
    sc_surplus = float(prices_cfg["self_consumption_surplus_eur_per_mwh"])
    return sc_ratio * sc_tariff + (1.0 - sc_ratio) * sc_surplus


def build_layout_economic_comparisons(
    scenarios: Sequence[ScenarioFinancialResult],
) -> List[LayoutEconomicComparisonItem]:
    """Compara B2_FIXED vs. B2_TRACKER en las 6 combinaciones (escenario comercial × P50/P90).

    Selecciona ``better_npv_layout_id`` por mayor ``npv_eur``, resolviendo cualquier empate
    exacto a favor de ``"B2_FIXED"``.
    """
    by_key = _index_12_b2_scenarios(scenarios)
    comparisons: List[LayoutEconomicComparisonItem] = []

    for cs in _COMMERCIAL_SCENARIO_ORDER:
        for ex in _EXCEEDANCE_ORDER:
            fixed = by_key[("B2_FIXED", cs, ex)]
            tracker = by_key[("B2_TRACKER", cs, ex)]

            fixed_capex = float(fixed.capex.total_capex_year0_eur)
            tracker_capex = float(tracker.capex.total_capex_year0_eur)
            delta_capex = tracker_capex - fixed_capex

            fixed_lcoe = float(fixed.lcoe_eur_per_mwh) if fixed.lcoe_eur_per_mwh is not None else None
            tracker_lcoe = float(tracker.lcoe_eur_per_mwh) if tracker.lcoe_eur_per_mwh is not None else None
            delta_lcoe = (
                tracker_lcoe - fixed_lcoe
                if (fixed_lcoe is not None and tracker_lcoe is not None)
                else None
            )

            fixed_npv = float(fixed.npv_eur)
            tracker_npv = float(tracker.npv_eur)
            delta_npv = tracker_npv - fixed_npv

            better_layout = "B2_TRACKER" if tracker_npv > fixed_npv else "B2_FIXED"

            comparisons.append(
                LayoutEconomicComparisonItem(
                    commercial_scenario=cs,
                    exceedance_level=ex,
                    fixed_capex_eur=fixed_capex,
                    tracker_capex_eur=tracker_capex,
                    delta_capex_eur=delta_capex,
                    fixed_lcoe_eur_per_mwh=fixed_lcoe,
                    tracker_lcoe_eur_per_mwh=tracker_lcoe,
                    delta_lcoe_eur_per_mwh=delta_lcoe,
                    fixed_npv_eur=fixed_npv,
                    tracker_npv_eur=tracker_npv,
                    delta_npv_eur=delta_npv,
                    fixed_irr_pct=float(fixed.irr_pct) if fixed.irr_pct is not None else None,
                    tracker_irr_pct=float(tracker.irr_pct) if tracker.irr_pct is not None else None,
                    better_npv_layout_id=better_layout,
                )
            )

    return comparisons


def _evaluate_criterion_npv(
    scenario: ScenarioFinancialResult,
    cfg: Mapping[str, float],
    p90_scenario: Optional[ScenarioFinancialResult] = None,
    autoconsumo_scenario: Optional[ScenarioFinancialResult] = None,
) -> Gate4CriterionEvaluation:
    """Criterio 1: Rentabilidad VAN (P50)."""
    npv = float(scenario.npv_eur)
    capex0 = float(scenario.capex.total_capex_year0_eur)
    min_go = cfg["min_npv_go_eur"]
    cond_pct = cfg["min_npv_cond_pct_of_capex"]
    cond_floor = (cond_pct / 100.0) * capex0
    npv_pct_capex = (npv / capex0) * 100.0

    if npv > min_go:
        verdict = GateVerdict.GO
        base_msg = (
            f"El VAN P50 de {scenario.layout_id} ({scenario.commercial_scenario.value}) es positivo "
            f"({npv:+,.2f} €, {npv_pct_capex:+.2f} % sobre CAPEX Año 0), creando valor neto por encima del WACC."
        )
    elif npv >= cond_floor:
        verdict = GateVerdict.CONDICIONADO
        base_msg = (
            f"El VAN P50 ({npv:+,.2f} €, {npv_pct_capex:+.2f} % sobre CAPEX Año 0) se sitúa en banda "
            f"condicionada [{cond_floor:,.2f} €, {min_go:,.2f} €], próximo al punto de equilibrio."
        )
    else:
        verdict = GateVerdict.NO_GO
        base_msg = (
            f"El VAN P50 ({npv:+,.2f} €, {npv_pct_capex:+.2f} % sobre CAPEX Año 0) cae muy por debajo "
            f"del límite mínimo condicionado ({cond_floor:,.2f} €, {cond_pct:.1f} % del CAPEX Año 0), "
            f"destruyendo valor neto al WACC del {scenario.wacc_nominal_pct:.2f} %."
        )

    extra_parts: List[str] = []
    if p90_scenario is not None:
        extra_parts.append(f"VAN P90 bancable: {p90_scenario.npv_eur:+,.2f} €")
    if autoconsumo_scenario is not None:
        extra_parts.append(
            f"Referencia sensibilidad AUTOCONSUMO_LOCAL (P50): {autoconsumo_scenario.npv_eur:+,.2f} €"
        )
    justification = f"{base_msg} {' | '.join(extra_parts)}." if extra_parts else base_msg

    measured_parts = [f"VAN P50: {npv:+,.2f} € ({npv_pct_capex:+.1f} % de CAPEX_0)"]
    if p90_scenario is not None:
        measured_parts.append(f"VAN P90: {p90_scenario.npv_eur:+,.2f} €")

    return Gate4CriterionEvaluation(
        criterion_name=f"Rentabilidad VAN ({scenario.exceedance_level.value} — {scenario.commercial_scenario.value})",
        verdict=verdict,
        measured_value=" | ".join(measured_parts),
        threshold_reference=(
            f"GO: VAN > {min_go:,.2f} € | "
            f"CONDICIONADO: [{cond_pct:.1f} %·CAPEX_0 ({cond_floor:,.2f} €), {min_go:,.2f} €] | "
            f"NO_GO: < {cond_floor:,.2f} €"
        ),
        justification=justification,
    )


def _evaluate_criterion_irr(
    scenario: ScenarioFinancialResult,
    cfg: Mapping[str, float],
) -> Gate4CriterionEvaluation:
    """Criterio 2: TIR frente a WACC."""
    wacc_pct = float(scenario.wacc_nominal_pct)
    spread_go = cfg["min_irr_spread_go_pp"]
    spread_cond = cfg["min_irr_spread_cond_pp"]
    irr_go_min = wacc_pct + spread_go
    irr_cond_min = wacc_pct + spread_cond

    if scenario.irr_pct is None:
        verdict = GateVerdict.NO_GO
        measured = f"N/A (sin TIR real) vs. WACC {wacc_pct:.2f} %"
        justification = (
            f"Los flujos de caja en {scenario.commercial_scenario.value} ({scenario.layout_id}) no admiten "
            f"una TIR real financieramente válida, resultando inviable frente al WACC del {wacc_pct:.2f} %."
        )
    else:
        irr = float(scenario.irr_pct)
        spread = irr - wacc_pct
        measured = f"TIR: {irr:.2f} % vs. WACC: {wacc_pct:.2f} % (spread: {spread:+.2f} p.p.)"
        if irr >= irr_go_min:
            verdict = GateVerdict.GO
            justification = (
                f"La TIR del proyecto ({irr:.2f} %) supera holgadamente el coste de capital "
                f"(WACC {wacc_pct:.2f} % + {spread_go:.1f} p.p. = {irr_go_min:.2f} %), "
                f"ofreciendo un margen de rentabilidad de {spread:+.2f} p.p."
            )
        elif irr >= irr_cond_min:
            verdict = GateVerdict.CONDICIONADO
            justification = (
                f"La TIR ({irr:.2f} %) iguala o supera ligeramente el WACC ({wacc_pct:.2f} %), pero con un "
                f"spread ajustado ({spread:+.2f} p.p. < {spread_go:.1f} p.p.), en rango condicionado."
            )
        else:
            verdict = GateVerdict.NO_GO
            justification = (
                f"La TIR del proyecto ({irr:.2f} %) queda por debajo del WACC ({wacc_pct:.2f} %, "
                f"spread {spread:+.2f} p.p.), insuficiente para remunerar el capital invertido."
            )

    return Gate4CriterionEvaluation(
        criterion_name=f"TIR frente a WACC ({wacc_pct:.2f} %)",
        verdict=verdict,
        measured_value=measured,
        threshold_reference=(
            f"GO: TIR >= {irr_go_min:.2f} % (WACC + {spread_go:.1f} p.p.) | "
            f"CONDICIONADO: [{irr_cond_min:.2f} %, {irr_go_min:.2f} %) | "
            f"NO_GO: sin TIR real o < {irr_cond_min:.2f} %"
        ),
        justification=justification,
    )


def _evaluate_criterion_lcoe(
    scenario: ScenarioFinancialResult,
    reference_price_eur_per_mwh: float,
    cfg: Mapping[str, float],
) -> Gate4CriterionEvaluation:
    """Criterio 3: Competitividad LCOE total post-impuestos (lcoe_eur_per_mwh) frente a precio de referencia."""
    ratio_go = cfg["max_lcoe_to_price_ratio_go"]
    ratio_cond = cfg["max_lcoe_to_price_ratio_cond"]
    max_lcoe_go = ratio_go * reference_price_eur_per_mwh
    max_lcoe_cond = ratio_cond * reference_price_eur_per_mwh

    if scenario.lcoe_eur_per_mwh is None or reference_price_eur_per_mwh <= 0.0:
        verdict = GateVerdict.NO_GO
        measured = (
            f"N/A (LCOE post-impuestos no calculable) vs. P_ref: {reference_price_eur_per_mwh:.2f} €/MWh"
        )
        justification = (
            "No es posible verificar competitividad económica: el LCOE total post-impuestos no está definido "
            "(producción energética nula) o el precio de referencia es no positivo."
        )
    else:
        lcoe_post = float(scenario.lcoe_eur_per_mwh)
        ratio = lcoe_post / reference_price_eur_per_mwh
        pre_tax_txt = (
            f" | LCOE pre-impuestos: {scenario.lcoe_pre_tax_eur_per_mwh:.2f} €/MWh"
            if scenario.lcoe_pre_tax_eur_per_mwh is not None
            else ""
        )
        measured = (
            f"LCOE post-impuestos: {lcoe_post:.2f} €/MWh vs. P_ref: {reference_price_eur_per_mwh:.2f} €/MWh "
            f"(ratio: {ratio:.2f}×){pre_tax_txt}"
        )
        if lcoe_post <= max_lcoe_go:
            verdict = GateVerdict.GO
            justification = (
                f"El LCOE total post-impuestos ({lcoe_post:.2f} €/MWh) es igual o inferior al precio de "
                f"referencia ({reference_price_eur_per_mwh:.2f} €/MWh, ratio {ratio:.2f}× <= {ratio_go:.2f}×), "
                "confirmando competitividad económica neta de fiscalidad."
            )
        elif lcoe_post <= max_lcoe_cond:
            verdict = GateVerdict.CONDICIONADO
            justification = (
                f"El LCOE total post-impuestos ({lcoe_post:.2f} €/MWh) supera el precio de referencia "
                f"({reference_price_eur_per_mwh:.2f} €/MWh) en rango condicionado "
                f"(ratio {ratio:.2f}× en ({ratio_go:.2f}×, {ratio_cond:.2f}×])."
            )
        else:
            verdict = GateVerdict.NO_GO
            justification = (
                f"El LCOE total post-impuestos ({lcoe_post:.2f} €/MWh) excede ampliamente el precio de "
                f"referencia ({reference_price_eur_per_mwh:.2f} €/MWh, ratio {ratio:.2f}× > {ratio_cond:.2f}×), "
                "haciendo estructuralmente antieconómica la venta a ese precio."
            )

    return Gate4CriterionEvaluation(
        criterion_name="Competitividad LCOE (Post-Impuestos) frente a Precio de Referencia",
        verdict=verdict,
        measured_value=measured,
        threshold_reference=(
            f"GO: LCOE <= {ratio_go:.2f}×P_ref ({max_lcoe_go:.2f} €/MWh) | "
            f"CONDICIONADO: ({max_lcoe_go:.2f}, {max_lcoe_cond:.2f}] €/MWh | "
            f"NO_GO: > {max_lcoe_cond:.2f} €/MWh o N/A"
        ),
        justification=justification,
    )


def _evaluate_criterion_payback(
    scenario: ScenarioFinancialResult,
    cfg: Mapping[str, float],
) -> Gate4CriterionEvaluation:
    """Criterio 4: Recuperación de Inversión (Payback Descontado)."""
    max_go = cfg["max_discounted_payback_go_years"]
    max_cond = cfg["max_discounted_payback_cond_years"]

    simple_txt = (
        f"{scenario.payback_simple_years:.2f} años"
        if scenario.payback_simple_years is not None
        else "N/A (no recuperable)"
    )

    if scenario.payback_discounted_years is None:
        verdict = GateVerdict.NO_GO
        measured = f"Descontado: N/A (no recuperable en 30 años) | Simple: {simple_txt}"
        justification = (
            f"La inversión inicial ({scenario.capex.total_capex_year0_eur:,.2f} €) no se recupera en términos "
            f"descontados al WACC del {scenario.wacc_nominal_pct:.2f} % durante los 30 años de vida útil."
        )
    else:
        pb_disc = float(scenario.payback_discounted_years)
        measured = f"Descontado: {pb_disc:.2f} años | Simple: {simple_txt}"
        if pb_disc <= max_go:
            verdict = GateVerdict.GO
            justification = (
                f"El Payback descontado ({pb_disc:.2f} años) es inferior o igual al umbral óptimo de "
                f"{max_go:.1f} años (Payback simple: {simple_txt}), garantizando recuperación ágil."
            )
        elif pb_disc <= max_cond:
            verdict = GateVerdict.CONDICIONADO
            justification = (
                f"El Payback descontado ({pb_disc:.2f} años) se sitúa en banda condicionada "
                f"({max_go:.1f}, {max_cond:.1f}] años, exigiendo horizonte largo de tenencia."
            )
        else:
            verdict = GateVerdict.NO_GO
            justification = (
                f"El Payback descontado ({pb_disc:.2f} años) supera el máximo aceptable de {max_cond:.1f} años, "
                "exponiendo la recuperación de capital al tramo final de vida útil."
            )

    return Gate4CriterionEvaluation(
        criterion_name="Recuperación de Inversión (Payback Descontado)",
        verdict=verdict,
        measured_value=measured,
        threshold_reference=(
            f"GO <= {max_go:.1f} años | CONDICIONADO ({max_go:.1f}, {max_cond:.1f}] años | "
            f"NO_GO: > {max_cond:.1f} años o no recuperable"
        ),
        justification=justification,
    )


def _evaluate_criterion_montecarlo(
    mc_result: MonteCarloResult,
    cfg: Mapping[str, float],
) -> Gate4CriterionEvaluation:
    """Criterio 5: Robustez al Riesgo (Monte Carlo P(VAN > 0))."""
    prob_pos = float(mc_result.prob_npv_positive_pct)
    prob_irr = float(mc_result.prob_irr_gt_wacc_pct)
    min_go = cfg["min_mc_prob_npv_positive_go_pct"]
    min_cond = cfg["min_mc_prob_npv_positive_cond_pct"]

    if prob_pos >= min_go:
        verdict = GateVerdict.GO
        justification = (
            f"Alta robustez probabilística en {mc_result.n_iterations:,} simulaciones deterministas "
            f"(seed={mc_result.seed}): {prob_pos:.2f} % de escenarios con VAN > 0 € (>= {min_go:.1f} %; "
            f"P10 VAN = {mc_result.npv_stats.p10:+,.2f} €, P50 VAN = {mc_result.npv_stats.p50:+,.2f} €)."
        )
    elif prob_pos >= min_cond:
        verdict = GateVerdict.CONDICIONADO
        justification = (
            f"Robustez probabilística moderada ({prob_pos:.2f} % con VAN > 0 € en {mc_result.n_iterations:,} "
            f"iteraciones), en rango condicionado [{min_cond:.1f} %, {min_go:.1f} %); riesgo relevante a la baja "
            f"(P10 VAN = {mc_result.npv_stats.p10:+,.2f} €)."
        )
    else:
        verdict = GateVerdict.NO_GO
        justification = (
            f"Probabilidad de rentabilidad inaceptable: solo {prob_pos:.2f} % de las {mc_result.n_iterations:,} "
            f"iteraciones Monte Carlo obtienen VAN > 0 € (< {min_cond:.1f} %; "
            f"P50 VAN = {mc_result.npv_stats.p50:+,.2f} €, P90 VAN = {mc_result.npv_stats.p90:+,.2f} €)."
        )

    return Gate4CriterionEvaluation(
        criterion_name="Robustez al Riesgo (Monte Carlo P(VAN > 0))",
        verdict=verdict,
        measured_value=(
            f"P(VAN > 0): {prob_pos:.2f} % | P(TIR > WACC): {prob_irr:.2f} % "
            f"(N={mc_result.n_iterations}, seed={mc_result.seed})"
        ),
        threshold_reference=(
            f"GO >= {min_go:.1f} % | CONDICIONADO [{min_cond:.1f} %, {min_go:.1f} %) | NO_GO < {min_cond:.1f} %"
        ),
        justification=justification,
    )


def evaluate_gate4_criteria_for_case(
    scenario: ScenarioFinancialResult,
    mc_result: MonteCarloResult,
    reference_price_eur_per_mwh: float,
    thresholds: Optional[Mapping[str, Any]] = None,
    p90_scenario: Optional[ScenarioFinancialResult] = None,
    autoconsumo_scenario: Optional[ScenarioFinancialResult] = None,
) -> Tuple[GateVerdict, List[Gate4CriterionEvaluation]]:
    """Evalúa de forma determinista los 5 criterios Gate 4 para un escenario comercial concreto."""
    cfg = _resolve_thresholds(thresholds)
    c1 = _evaluate_criterion_npv(
        scenario,
        cfg,
        p90_scenario=p90_scenario,
        autoconsumo_scenario=autoconsumo_scenario,
    )
    c2 = _evaluate_criterion_irr(scenario, cfg)
    c3 = _evaluate_criterion_lcoe(scenario, float(reference_price_eur_per_mwh), cfg)
    c4 = _evaluate_criterion_payback(scenario, cfg)
    c5 = _evaluate_criterion_montecarlo(mc_result, cfg)

    criteria = [c1, c2, c3, c4, c5]
    case_verdict = _consolidate_verdicts([c.verdict for c in criteria])
    return case_verdict, criteria


def evaluate_gate4_matrix(
    scenarios: Sequence[ScenarioFinancialResult],
    risk_analysis: Phase4RiskIntermediate,
    phase3_summary: Phase3Summary,
    prices_cfg: Mapping[str, Any],
    thresholds: Optional[Mapping[str, Any]] = None,
    reference_layout_id: Optional[str] = None,
) -> Gate4Assessment:
    """Evalúa la matriz Gate 4 completa: caso base venta a red, sensibilidad autoconsumo y doble veredicto."""
    cfg = _resolve_thresholds(thresholds)
    by_key = _index_12_b2_scenarios(scenarios)

    ref_layout = reference_layout_id or phase3_summary.gate3.recommended_technical_option
    if ref_layout not in _APPROVED_B2_LAYOUTS:
        raise ValueError(
            f"reference_layout_id inválido para Gate 4: '{ref_layout}' "
            f"(esperado uno de {list(_APPROVED_B2_LAYOUTS)})."
        )

    base_ppa_p50 = by_key[(ref_layout, CommercialScenarioId.PPA_10Y_MERCHANT_20Y, ExceedanceLevel.P50)]
    base_ppa_p90 = by_key[(ref_layout, CommercialScenarioId.PPA_10Y_MERCHANT_20Y, ExceedanceLevel.P90)]
    auto_p50 = by_key[(ref_layout, CommercialScenarioId.AUTOCONSUMO_LOCAL, ExceedanceLevel.P50)]
    auto_p90 = by_key[(ref_layout, CommercialScenarioId.AUTOCONSUMO_LOCAL, ExceedanceLevel.P90)]

    ppa_ref_price = float(prices_cfg["ppa_price_eur_per_mwh"])
    auto_ref_price = compute_self_consumption_reference_price_year1(prices_cfg)

    financial_phase4_verdict, criteria = evaluate_gate4_criteria_for_case(
        scenario=base_ppa_p50,
        mc_result=risk_analysis.montecarlo_ppa,
        reference_price_eur_per_mwh=ppa_ref_price,
        thresholds=cfg,
        p90_scenario=base_ppa_p90,
        autoconsumo_scenario=auto_p50,
    )

    self_consumption_sensitivity_verdict, self_consumption_criteria = evaluate_gate4_criteria_for_case(
        scenario=auto_p50,
        mc_result=risk_analysis.montecarlo_autoconsumo,
        reference_price_eur_per_mwh=auto_ref_price,
        thresholds=cfg,
        p90_scenario=auto_p90,
    )

    # Lectura estricta de veredictos heredados desde Fase 3 (trazabilidad Fases 1 -> 2 -> 3 -> 4)
    inherited_p1 = phase3_summary.gate3.inherited_phase1_verdict
    inherited_p1_area_m2 = float(phase3_summary.gate3.inherited_phase1_net_free_area_m2)
    inherited_p2_tech = phase3_summary.gate3.inherited_phase2_technical_verdict
    inherited_p2_overall = phase3_summary.gate3.inherited_phase2_overall_verdict
    inherited_p3_tech = phase3_summary.gate3.technical_phase3_verdict
    inherited_p3_overall = phase3_summary.gate3.overall_verdict

    # Doble veredicto obligatorio: prioridad NO_GO > CONDICIONADO > GO
    overall_verdict = _consolidate_verdicts(
        (
            inherited_p1,
            inherited_p2_overall,
            inherited_p3_overall,
            financial_phase4_verdict,
        )
    )

    recommendations: List[str] = []
    if inherited_p1 != GateVerdict.GO:
        recommendations.append(
            f"Bloqueo ambiental/territorial heredado vinculante (Gate 1 = {inherited_p1.value}, "
            f"{inherited_p1_area_m2:.2f} m² libres por catalogación forestal IVM/MFE y sensibilidad MITECO): "
            "no acometer inversión en la parcela actual 12114A002001050000QP; reubicar en suelo rústico común "
            "sin catalogación forestal ni restricción ambiental."
        )
    if financial_phase4_verdict != GateVerdict.GO:
        evac_share = float(base_ppa_p50.capex.evacuation_share_of_capex_pct)
        evac_eur = float(base_ppa_p50.capex.evacuation_total_eur)
        recommendations.append(
            f"Descartar la modalidad de venta a red aislada sobre esta escala (~{base_ppa_p50.power_kwp:.1f} kWp) "
            f"con línea MT de 3,00 km: la evacuación representa {evac_eur:,.2f} € ({evac_share:.1f} % del CAPEX Año 0), "
            f"elevando el LCOE post-impuestos a {base_ppa_p50.lcoe_eur_per_mwh:.2f} €/MWh frente al PPA de {ppa_ref_price:.2f} €/MWh."
            if base_ppa_p50.lcoe_eur_per_mwh is not None
            else "Descartar venta a red aislada con línea MT de 3,00 km por deseconomía de escala."
        )
    if self_consumption_sensitivity_verdict == GateVerdict.GO:
        recommendations.append(
            f"Explorar un proyecto equivalente (~{auto_p50.power_kwp:.1f} kWp) en régimen de autoconsumo industrial "
            f"o comunidad energética local junto a un punto de consumo cercano (sin línea MT de 3 km): "
            f"en esa sensibilidad el VAN P50 pasa a {auto_p50.npv_eur:+,.2f} €, TIR = {auto_p50.irr_pct:.2f} % "
            f"y P(VAN > 0) = {risk_analysis.montecarlo_autoconsumo.prob_npv_positive_pct:.2f} %."
            if auto_p50.irr_pct is not None
            else f"Explorar autoconsumo local sin línea MT de 3 km (VAN P50 = {auto_p50.npv_eur:+,.2f} €)."
        )
    recommendations.append(
        "Si se persigue generación para venta a red (PPA/Merchant), agrupar parcelas sin afección forestal "
        "hasta alcanzar escala >= 1–2 MWp a < 500–1.000 m de línea MT/subestación con capacidad de acceso verificada en i-DE."
    )
    recommendations.append(
        "Antes de cualquier decisión real de inversión (FID), sustituir los 40 supuestos de referencia de mercado "
        "(assumption_market_benchmark) por ofertas EPC/evacuación vinculantes, ordenanzas municipales reales de ICIO/IBI "
        "y curva horaria bancaria de precios eléctricos."
    )

    no_go_names = [c.criterion_name for c in criteria if c.verdict == GateVerdict.NO_GO]
    cond_names = [c.criterion_name for c in criteria if c.verdict == GateVerdict.CONDICIONADO]
    summary_explanation = (
        f"Veredicto Global Gate 4: {overall_verdict.value} | "
        f"Heredado Fase 1 (Gate 1): {inherited_p1.value} ({inherited_p1_area_m2:.2f} m² libres) | "
        f"Heredado Fase 2 (Gate 2): técnico {inherited_p2_tech.value} / global {inherited_p2_overall.value} | "
        f"Heredado Fase 3 (Gate 3): técnico {inherited_p3_tech.value} / global {inherited_p3_overall.value} | "
        f"Dictamen Financiero Fase 4 ({ref_layout}, PPA_10Y_MERCHANT_20Y P50): {financial_phase4_verdict.value} "
        f"(VAN = {base_ppa_p50.npv_eur:+,.2f} €, P(VAN > 0) = {risk_analysis.montecarlo_ppa.prob_npv_positive_pct:.2f} %) | "
        f"Sensibilidad AUTOCONSUMO_LOCAL ({ref_layout}, P50, sin línea MT de 3 km): "
        f"{self_consumption_sensitivity_verdict.value} "
        f"(VAN = {auto_p50.npv_eur:+,.2f} €, P(VAN > 0) = {risk_analysis.montecarlo_autoconsumo.prob_npv_positive_pct:.2f} %). "
        f"Criterios financieros base NO_GO ({len(no_go_names)}): {', '.join(no_go_names) if no_go_names else 'Ninguno'}. "
        f"Criterios financieros base CONDICIONADO ({len(cond_names)}): {', '.join(cond_names) if cond_names else 'Ninguno'}."
    )

    return Gate4Assessment(
        inherited_phase1_verdict=inherited_p1,
        inherited_phase1_net_free_area_m2=round(inherited_p1_area_m2, 2),
        inherited_phase2_technical_verdict=inherited_p2_tech,
        inherited_phase2_overall_verdict=inherited_p2_overall,
        inherited_phase3_technical_verdict=inherited_p3_tech,
        inherited_phase3_overall_verdict=inherited_p3_overall,
        financial_phase4_verdict=financial_phase4_verdict,
        self_consumption_sensitivity_verdict=self_consumption_sensitivity_verdict,
        overall_verdict=overall_verdict,
        reference_layout_id=ref_layout,
        reference_commercial_scenario=CommercialScenarioId.PPA_10Y_MERCHANT_20Y,
        criteria=criteria,
        self_consumption_criteria=self_consumption_criteria,
        strategic_recommendations=recommendations,
        summary_explanation=summary_explanation,
    )


def build_phase4_inputs_manifest(
    repo_root: Path,
    *,
    cadastral_reference_20: str,
    output_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Calcula y persiste los 17 digests SHA-256 de entradas y CSV de salida de Fase 4 (RF-044)."""
    root = Path(repo_root)
    verified_at = datetime.now(timezone.utc).isoformat()
    digests: List[Phase4FileDigest] = []

    for artifact_key, role, rel_path in _MANIFEST_ARTIFACT_SPECS:
        abs_path = root / rel_path
        if not abs_path.is_file():
            raise FileNotFoundError(
                f"Falta archivo requerido para el manifiesto SHA-256 de Fase 4 ({artifact_key}): {abs_path}"
            )
        digests.append(
            Phase4FileDigest(
                artifact_key=artifact_key,
                role=role,
                file_path=rel_path,
                sha256=compute_sha256(abs_path),
                size_bytes=abs_path.stat().st_size,
                verified_at_utc=verified_at,
            )
        )

    manifest_payload: Dict[str, Any] = {
        "phase": "SPEC-04-modelo-financiero",
        "cadastral_reference_20": cadastral_reference_20,
        "generated_at_utc": verified_at,
        "total_artifacts": len(digests),
        "artifacts": [d.model_dump() for d in digests],
    }

    target_path = output_path if output_path is not None else (root / MANIFEST_REL_PATH)
    _atomic_write_text(target_path, json.dumps(manifest_payload, ensure_ascii=False, indent=2) + "\n")
    return manifest_payload


def run_gate4_evaluation(repo_root: Path) -> Phase4Summary:
    """Orquesta de forma 100 % offline y no destructiva la evaluación Gate 4, el manifiesto
    SHA-256 (``phase4_inputs_manifest.json``) y el contrato raíz ``phase4_summary.json``.
    """
    root = Path(repo_root)
    loaded = load_phase4_inputs(root)

    cashflows_path = root / CASHFLOWS_INTERMEDIATE_REL_PATH
    risk_path = root / RISK_INTERMEDIATE_REL_PATH
    for req_path in (cashflows_path, risk_path):
        if not req_path.is_file():
            raise FileNotFoundError(f"Falta artefacto intermedio de Fase 4 requerido para Gate 4: {req_path}")

    cashflows = Phase4CashflowsIntermediate.model_validate_json(cashflows_path.read_text(encoding="utf-8"))
    risk_analysis = Phase4RiskIntermediate.model_validate_json(risk_path.read_text(encoding="utf-8"))

    if cashflows.verified_inputs.cadastral_reference_20 != loaded.verified_inputs.cadastral_reference_20:
        raise ValueError(
            "Descuadre de referencia catastral entre inputs_loader y phase4_cashflows_summary.json: "
            f"{loaded.verified_inputs.cadastral_reference_20} vs. "
            f"{cashflows.verified_inputs.cadastral_reference_20}."
        )

    by_key = _index_12_b2_scenarios(cashflows.scenarios)
    ordered_scenarios: List[ScenarioFinancialResult] = [
        by_key[(lid, cs, ex)]
        for lid in _APPROVED_B2_LAYOUTS
        for cs in _COMMERCIAL_SCENARIO_ORDER
        for ex in _EXCEEDANCE_ORDER
    ]

    layout_comparisons = build_layout_economic_comparisons(ordered_scenarios)
    gate4 = evaluate_gate4_matrix(
        scenarios=ordered_scenarios,
        risk_analysis=risk_analysis,
        phase3_summary=loaded.phase3_summary,
        prices_cfg=loaded.fin_phase4["prices"],
        thresholds=loaded.fin_phase4["gate4_thresholds"],
    )

    cadastral_ref = loaded.verified_inputs.cadastral_reference_20
    build_phase4_inputs_manifest(
        root,
        cadastral_reference_20=cadastral_ref,
    )

    mfe_area_m2 = float(loaded.phase2_summary.setbacks.mfe_union_area_m2)
    discarded_note = (
        "Los escenarios B1_FIXED y B1_TRACKER permanecen definitivamente descartados por decisión vigente del usuario. "
        f"El modelo económico-financiero de Fase 4 evalúa únicamente la envolvente B2 (B2_FIXED y B2_TRACKER), "
        f"respetuosa con la mancha forestal MFE25 ∪ MFE50 ({mfe_area_m2:.2f} m²), conservando explícitamente "
        "el bloqueo regulatorio heredado de Fases 1–3."
    )

    summary = Phase4Summary(
        phase="SPEC-04-modelo-financiero",
        cadastral_reference_20=cadastral_ref,
        evaluated_layout_ids=["B2_FIXED", "B2_TRACKER"],
        discarded_layout_ids=["B1_FIXED", "B1_TRACKER"],
        discarded_scenarios_note=discarded_note,
        verified_inputs=loaded.verified_inputs,
        market_assumptions=loaded.market_assumptions,
        scenarios=ordered_scenarios,
        layout_comparisons=layout_comparisons,
        tornado_ppa=risk_analysis.tornado_ppa,
        tornado_autoconsumo=risk_analysis.tornado_autoconsumo,
        montecarlo_ppa=risk_analysis.montecarlo_ppa,
        montecarlo_autoconsumo=risk_analysis.montecarlo_autoconsumo,
        gate4=gate4,
        inputs_manifest_path=MANIFEST_REL_PATH,
        figure_paths=list(CANONICAL_FIGURE_PATHS),
        didactic_report_md_path=DIDACTIC_REPORT_REL_PATH,
    )

    summary_out_path = root / SUMMARY_REL_PATH
    _atomic_write_text(summary_out_path, summary.model_dump_json(indent=2) + "\n")
    return summary


if __name__ == "__main__":
    _repo = Path(__file__).resolve().parents[3]
    _summary = run_gate4_evaluation(_repo)
    print(
        f"Generado {SUMMARY_REL_PATH} y {MANIFEST_REL_PATH} | "
        f"Financiero Fase 4 (PPA): {_summary.gate4.financial_phase4_verdict.value} | "
        f"Sensibilidad Autoconsumo: {_summary.gate4.self_consumption_sensitivity_verdict.value} | "
        f"Global Gate 4: {_summary.gate4.overall_verdict.value}"
    )
