"""Tests TDD (100 % offline) para T4.4 (RF-043): Sensibilidad Tornado ±20 % y Monte Carlo determinista N = 5.000."""

from __future__ import annotations

import copy
from dataclasses import replace
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from fv_dani.finance.cashflow_model import simulate_scenario_cashflows
from fv_dani.finance.inputs_loader import Phase4LoadedInputs, load_phase4_inputs
from fv_dani.finance.risk_analysis import (
    MONTECARLO_SAMPLES_CSV_COLUMNS,
    MONTECARLO_SAMPLES_CSV_REL_PATH,
    RISK_ANALYSIS_JSON_REL_PATH,
    evaluate_vectorized_monte_carlo,
    run_monte_carlo_simulation,
    run_phase4_risk_analysis,
    run_tornado_sensitivity,
)
from fv_dani.schemas import (
    CommercialScenarioId,
    ExceedanceLevel,
    MonteCarloResult,
    Phase4RiskIntermediate,
    TornadoAnalysisResult,
)


REPO_ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="module")
def loaded_inputs() -> Phase4LoadedInputs:
    """Carga 100 % offline las entradas reales verificadas de Torás para Fase 4."""
    return load_phase4_inputs(REPO_ROOT)


# ---------------------------------------------------------------------------
# Tests unitarios: Análisis de sensibilidad Tornado ±20 % (RF-043)
# ---------------------------------------------------------------------------


@pytest.mark.rf("RF-043")
def test_run_tornado_sensitivity_six_levers_ordering_and_monotonicity(
    loaded_inputs: Phase4LoadedInputs,
) -> None:
    """Comprueba las 6 palancas ordenadas por swing_eur, desempate bilineal y monotonicidad económica."""
    expected_keys = {
        "plant_capex",
        "evacuation_capex",
        "electricity_price",
        "annual_energy",
        "opex",
        "wacc",
    }

    for scenario in (
        CommercialScenarioId.PPA_10Y_MERCHANT_20Y,
        CommercialScenarioId.AUTOCONSUMO_LOCAL,
    ):
        tornado = run_tornado_sensitivity(
            loaded_inputs=loaded_inputs,
            layout_id="B2_TRACKER",
            commercial_scenario=scenario,
            delta_pct=20.0,
        )
        assert isinstance(tornado, TornadoAnalysisResult)
        assert tornado.layout_id == "B2_TRACKER"
        assert tornado.commercial_scenario == scenario
        assert tornado.exceedance_level == ExceedanceLevel.P50
        assert tornado.delta_pct == pytest.approx(20.0)
        assert len(tornado.items) == 6
        assert {item.variable_key for item in tornado.items} == expected_keys

        # Orden estrictamente descendente por swing_eur (con tolerancia numérica)
        swings = [item.swing_eur for item in tornado.items]
        for i in range(len(swings) - 1):
            assert swings[i] >= swings[i + 1] - 1e-6

        # Consistencia min/max/swing en cada palanca
        by_key = {item.variable_key: item for item in tornado.items}
        for item in tornado.items:
            assert item.base_npv_eur == pytest.approx(tornado.base_npv_eur, abs=1e-9)
            assert item.min_npv_eur == pytest.approx(
                min(item.npv_low_input_eur, item.npv_high_input_eur), abs=1e-9
            )
            assert item.max_npv_eur == pytest.approx(
                max(item.npv_low_input_eur, item.npv_high_input_eur), abs=1e-9
            )
            assert item.swing_eur == pytest.approx(
                abs(item.npv_high_input_eur - item.npv_low_input_eur), abs=1e-9
            )

        # Desempate determinista del empate bilineal (electricity_price antes que annual_energy)
        assert by_key["electricity_price"].swing_eur == pytest.approx(
            by_key["annual_energy"].swing_eur, abs=1e-6
        )
        keys_order = [item.variable_key for item in tornado.items]
        assert keys_order.index("electricity_price") < keys_order.index("annual_energy")

        # Monotonicidad económica:
        # Mayor precio o mayor energía incrementan el VAN
        for pos_key in ("electricity_price", "annual_energy"):
            it = by_key[pos_key]
            assert it.npv_high_input_eur > it.base_npv_eur > it.npv_low_input_eur

        # Mayor CAPEX, mayor OPEX o mayor WACC (con flujos operativos positivos netos) reducen el VAN
        for neg_key in ("plant_capex", "evacuation_capex", "opex", "wacc"):
            it = by_key[neg_key]
            assert it.npv_low_input_eur > it.base_npv_eur > it.npv_high_input_eur


@pytest.mark.rf("RF-043")
def test_run_tornado_evacuation_capex_contrast_ppa_vs_autoconsumo(
    loaded_inputs: Phase4LoadedInputs,
) -> None:
    """Contrasta el peso crítico de evacuation_capex en PPA (línea MT 3 km) frente a AUTOCONSUMO_LOCAL."""
    tornado_ppa = run_tornado_sensitivity(
        loaded_inputs=loaded_inputs,
        layout_id="B2_TRACKER",
        commercial_scenario=CommercialScenarioId.PPA_10Y_MERCHANT_20Y,
        delta_pct=20.0,
    )
    tornado_auto = run_tornado_sensitivity(
        loaded_inputs=loaded_inputs,
        layout_id="B2_TRACKER",
        commercial_scenario=CommercialScenarioId.AUTOCONSUMO_LOCAL,
        delta_pct=20.0,
    )

    evac_ppa = next(i for i in tornado_ppa.items if i.variable_key == "evacuation_capex")
    evac_auto = next(i for i in tornado_auto.items if i.variable_key == "evacuation_capex")

    # 3,00 km de línea MT + CSM (~195 k€) frente a acometida corta (12 k€): impacto > 10x superior
    assert evac_ppa.swing_eur > 10.0 * evac_auto.swing_eur
    assert evac_ppa.swing_eur > 70_000.0
    assert evac_auto.swing_eur < 10_000.0


@pytest.mark.rf("RF-043")
def test_run_tornado_rejects_discarded_b1_and_invalid_delta(
    loaded_inputs: Phase4LoadedInputs,
) -> None:
    """Rechaza escenarios B1 descartados y perturbaciones delta_pct fuera de (0, 100)."""
    with pytest.raises(ValueError, match="B1"):
        run_tornado_sensitivity(
            loaded_inputs, "B1_TRACKER", CommercialScenarioId.PPA_10Y_MERCHANT_20Y, delta_pct=20.0
        )
    with pytest.raises(ValueError):
        run_tornado_sensitivity(
            loaded_inputs, "B2_TRACKER", CommercialScenarioId.PPA_10Y_MERCHANT_20Y, delta_pct=0.0
        )
    with pytest.raises(ValueError):
        run_tornado_sensitivity(
            loaded_inputs, "B2_TRACKER", CommercialScenarioId.PPA_10Y_MERCHANT_20Y, delta_pct=100.0
        )


# ---------------------------------------------------------------------------
# Tests unitarios: Motor vectorizado y Simulación Monte Carlo (RF-043)
# ---------------------------------------------------------------------------


@pytest.mark.rf("RF-043")
@pytest.mark.parametrize(
    "commercial_scenario",
    [
        CommercialScenarioId.PPA_10Y_MERCHANT_20Y,
        CommercialScenarioId.MERCHANT_100,
        CommercialScenarioId.AUTOCONSUMO_LOCAL,
    ],
)
def test_vectorized_mc_exact_equivalence_with_cashflow_model_unit_multipliers(
    loaded_inputs: Phase4LoadedInputs,
    commercial_scenario: CommercialScenarioId,
) -> None:
    """Equivalencia exacta (< 1e-6 € en VAN y < 1e-6 €/MWh en LCOE post-impuestos) con multiplicadores 1.0."""
    layout_id = "B2_TRACKER"
    p3_sc = loaded_inputs.scenarios_phase3_by_layout[layout_id]
    energy_p50 = loaded_inputs.energy_series_by_layout[layout_id][ExceedanceLevel.P50]

    ref_result, _ = simulate_scenario_cashflows(
        layout_id=layout_id,
        structure_type=p3_sc.structure_type,
        power_kwp=p3_sc.power_kwp,
        power_kwac=p3_sc.power_kwac,
        parcel_area_ha=loaded_inputs.verified_inputs.parcel_area_ha,
        evacuation_mt_length_m=loaded_inputs.verified_inputs.evacuation_mt_length_m,
        energy_series_mwh=energy_p50,
        commercial_scenario=commercial_scenario,
        exceedance_level=ExceedanceLevel.P50,
        fin_defaults=loaded_inputs.fin_defaults,
        fin_phase4=loaded_inputs.fin_phase4,
    )

    ones = np.ones(100, dtype=np.float64)
    npv_vec, lcoe_vec, irr_vec = evaluate_vectorized_monte_carlo(
        loaded_inputs=loaded_inputs,
        layout_id=layout_id,
        commercial_scenario=commercial_scenario,
        energy_mult=ones,
        price_mult=ones,
        capex_mult=ones,
        opex_mult=ones,
    )

    assert np.all(np.abs(npv_vec - ref_result.npv_eur) < 1e-6)
    assert ref_result.lcoe_eur_per_mwh is not None
    assert np.all(np.abs(lcoe_vec - ref_result.lcoe_eur_per_mwh) < 1e-6)

    if ref_result.irr_pct is not None:
        assert np.all(np.isfinite(irr_vec))
        assert np.all(np.abs(irr_vec - ref_result.irr_pct) < 1e-4)
    else:
        assert np.all(~np.isfinite(irr_vec))


@pytest.mark.rf("RF-043")
def test_vectorized_mc_uniform_capex_mult_includes_year15_inverter_replacement(
    loaded_inputs: Phase4LoadedInputs,
) -> None:
    """Verifica que capex_mult escala uniformemente CAPEX Año 0 (planta + evacuación) y reemplazo Año 15."""
    layout_id = "B2_TRACKER"
    p3_sc = loaded_inputs.scenarios_phase3_by_layout[layout_id]
    energy_p50 = loaded_inputs.energy_series_by_layout[layout_id][ExceedanceLevel.P50]

    for scenario in (
        CommercialScenarioId.PPA_10Y_MERCHANT_20Y,
        CommercialScenarioId.AUTOCONSUMO_LOCAL,
    ):
        c_mult = 1.18
        e_mult = 0.96
        p_mult = 1.07
        o_mult = 1.11

        ref_result, _ = simulate_scenario_cashflows(
            layout_id=layout_id,
            structure_type=p3_sc.structure_type,
            power_kwp=p3_sc.power_kwp,
            power_kwac=p3_sc.power_kwac,
            parcel_area_ha=loaded_inputs.verified_inputs.parcel_area_ha,
            evacuation_mt_length_m=loaded_inputs.verified_inputs.evacuation_mt_length_m,
            energy_series_mwh=energy_p50,
            commercial_scenario=scenario,
            exceedance_level=ExceedanceLevel.P50,
            fin_defaults=loaded_inputs.fin_defaults,
            fin_phase4=loaded_inputs.fin_phase4,
            plant_capex_mult=c_mult,
            evacuation_capex_mult=c_mult,
            opex_mult=o_mult,
            price_mult=p_mult,
            energy_mult=e_mult,
        )

        # Contrasta que difiere de escalar solo Año 0 sin escalar reemplazo Año 15
        npv_vec, lcoe_vec, _ = evaluate_vectorized_monte_carlo(
            loaded_inputs=loaded_inputs,
            layout_id=layout_id,
            commercial_scenario=scenario,
            energy_mult=np.full(10, e_mult, dtype=np.float64),
            price_mult=np.full(10, p_mult, dtype=np.float64),
            capex_mult=np.full(10, c_mult, dtype=np.float64),
            opex_mult=np.full(10, o_mult, dtype=np.float64),
        )

        assert np.all(np.abs(npv_vec - ref_result.npv_eur) < 1e-6)
        assert ref_result.lcoe_eur_per_mwh is not None
        assert np.all(np.abs(lcoe_vec - ref_result.lcoe_eur_per_mwh) < 1e-6)


@pytest.mark.rf("RF-043")
def test_run_monte_carlo_reproducibility_seed42_vs_seed99_and_real_sigma(
    loaded_inputs: Phase4LoadedInputs,
) -> None:
    """Reproducibilidad exacta bit a bit con seed=42, divergencia con seed=99 y uso de sigma real Fase 3."""
    res_a, samples_a = run_monte_carlo_simulation(
        loaded_inputs=loaded_inputs,
        layout_id="B2_TRACKER",
        commercial_scenario=CommercialScenarioId.AUTOCONSUMO_LOCAL,
        n_iterations=500,
        seed=42,
    )
    res_b, samples_b = run_monte_carlo_simulation(
        loaded_inputs=loaded_inputs,
        layout_id="B2_TRACKER",
        commercial_scenario=CommercialScenarioId.AUTOCONSUMO_LOCAL,
        n_iterations=500,
        seed=42,
    )
    res_99, samples_99 = run_monte_carlo_simulation(
        loaded_inputs=loaded_inputs,
        layout_id="B2_TRACKER",
        commercial_scenario=CommercialScenarioId.AUTOCONSUMO_LOCAL,
        n_iterations=500,
        seed=99,
    )

    # Uso efectivo de sigma_lifetime_avg_pct real leída de phase3_summary.json
    expected_sigma = loaded_inputs.verified_inputs.b2_tracker_sigma_lifetime_pct
    assert res_a.energy_sigma_used_pct == pytest.approx(expected_sigma, rel=1e-12)
    assert res_a.price_sigma_pct == pytest.approx(
        float(loaded_inputs.fin_phase4["monte_carlo"]["price_sigma_pct"]), rel=1e-12
    )

    # Reproducibilidad bit a bit con seed = 42
    assert res_a.model_dump() == res_b.model_dump()
    for key in ("npv_eur", "lcoe_eur_per_mwh", "irr_pct", "energy_mult", "price_mult", "capex_mult", "opex_mult"):
        assert np.array_equal(samples_a[key], samples_b[key], equal_nan=True)

    # Divergencia con seed = 99 pero coherencia estadística
    assert not np.array_equal(samples_a["npv_eur"], samples_99["npv_eur"])
    assert abs(res_a.npv_stats.mean - res_99.npv_stats.mean) < 25_000.0

    # Fórmula exacta de probabilidades
    wacc_pct = loaded_inputs.verified_inputs.wacc_nominal_pct
    expected_prob_npv = 100.0 * float(np.mean(samples_a["npv_eur"] > 0.0))
    expected_prob_irr = 100.0 * float(
        np.mean(np.isfinite(samples_a["irr_pct"]) & (samples_a["irr_pct"] > wacc_pct))
    )
    assert res_a.prob_npv_positive_pct == pytest.approx(expected_prob_npv, abs=1e-12)
    assert res_a.prob_irr_gt_wacc_pct == pytest.approx(expected_prob_irr, abs=1e-12)


@pytest.mark.rf("RF-043")
def test_run_monte_carlo_zero_dispersion_deterministic_collapse(
    loaded_inputs: Phase4LoadedInputs,
) -> None:
    """Con dispersión nula en todas las entradas, colapsa al valor determinista base (std == 0, P10 == P50 == P90)."""
    zero_disp_cfg = {
        "energy_sigma_pct": 0.0,
        "price_sigma_pct": 0.0,
        "capex_min_mult": 1.0,
        "capex_mode_mult": 1.0,
        "capex_max_mult": 1.0,
        "opex_min_mult": 1.0,
        "opex_mode_mult": 1.0,
        "opex_max_mult": 1.0,
    }
    res, samples = run_monte_carlo_simulation(
        loaded_inputs=loaded_inputs,
        layout_id="B2_TRACKER",
        commercial_scenario=CommercialScenarioId.AUTOCONSUMO_LOCAL,
        n_iterations=200,
        seed=42,
        mc_cfg=zero_disp_cfg,
    )

    p3_sc = loaded_inputs.scenarios_phase3_by_layout["B2_TRACKER"]
    ref_result, _ = simulate_scenario_cashflows(
        layout_id="B2_TRACKER",
        structure_type=p3_sc.structure_type,
        power_kwp=p3_sc.power_kwp,
        power_kwac=p3_sc.power_kwac,
        parcel_area_ha=loaded_inputs.verified_inputs.parcel_area_ha,
        evacuation_mt_length_m=loaded_inputs.verified_inputs.evacuation_mt_length_m,
        energy_series_mwh=loaded_inputs.energy_series_by_layout["B2_TRACKER"][ExceedanceLevel.P50],
        commercial_scenario=CommercialScenarioId.AUTOCONSUMO_LOCAL,
        exceedance_level=ExceedanceLevel.P50,
        fin_defaults=loaded_inputs.fin_defaults,
        fin_phase4=loaded_inputs.fin_phase4,
    )

    assert res.energy_sigma_used_pct == 0.0
    assert res.npv_stats.std == 0.0
    assert res.npv_stats.p10 == res.npv_stats.p50 == res.npv_stats.p90 == res.npv_stats.mean
    assert res.npv_stats.mean == pytest.approx(ref_result.npv_eur, abs=1e-6)

    assert res.lcoe_stats.std == 0.0
    assert res.lcoe_stats.p10 == res.lcoe_stats.p50 == res.lcoe_stats.p90 == res.lcoe_stats.mean
    assert ref_result.lcoe_eur_per_mwh is not None
    assert res.lcoe_stats.mean == pytest.approx(ref_result.lcoe_eur_per_mwh, abs=1e-6)

    assert res.valid_irr_count == 200
    assert res.invalid_irr_count == 0
    assert res.irr_stats is not None
    assert res.irr_stats.std == 0.0
    assert res.irr_stats.p10 == res.irr_stats.p50 == res.irr_stats.p90
    assert np.all(samples["capex_mult"] == 1.0)
    assert np.all(samples["opex_mult"] == 1.0)


@pytest.mark.rf("RF-043")
def test_run_monte_carlo_zero_valid_irr_safe_handling(
    loaded_inputs: Phase4LoadedInputs,
) -> None:
    """Cuando ninguna iteración tiene TIR real, irr_stats es None, invalid_irr_count == N y prob_irr_gt_wacc == 0.0."""
    low_price_fin_p4 = copy.deepcopy(loaded_inputs.fin_phase4)
    low_price_fin_p4["prices"]["ppa_price_eur_per_mwh"] = 0.0
    low_price_fin_p4["prices"]["merchant_price_eur_per_mwh"] = 0.0
    synthetic_inputs = replace(loaded_inputs, fin_phase4=low_price_fin_p4)

    n_iter = 250
    res, samples = run_monte_carlo_simulation(
        loaded_inputs=synthetic_inputs,
        layout_id="B2_TRACKER",
        commercial_scenario=CommercialScenarioId.PPA_10Y_MERCHANT_20Y,
        n_iterations=n_iter,
        seed=42,
    )

    assert isinstance(res, MonteCarloResult)
    assert res.valid_irr_count == 0
    assert res.invalid_irr_count == n_iter
    assert res.irr_stats is None
    assert res.prob_irr_gt_wacc_pct == 0.0
    assert res.prob_npv_positive_pct == 0.0
    assert np.all(np.isnan(samples["irr_pct"]))
    assert np.all(np.isfinite(samples["npv_eur"]))
    assert np.all(np.isfinite(samples["lcoe_eur_per_mwh"]))

    # El JSON serializado no debe contener NaN ni Infinity
    serialized = res.model_dump_json()
    assert "NaN" not in serialized
    assert "Infinity" not in serialized


@pytest.mark.rf("RF-043")
def test_run_monte_carlo_rejects_discarded_b1_and_low_iterations(
    loaded_inputs: Phase4LoadedInputs,
) -> None:
    """Rechaza B1 y n_iterations < 100 con ValueError explícito."""
    with pytest.raises(ValueError, match="B1"):
        run_monte_carlo_simulation(
            loaded_inputs, "B1_FIXED", CommercialScenarioId.PPA_10Y_MERCHANT_20Y, n_iterations=500, seed=42
        )
    with pytest.raises(ValueError):
        run_monte_carlo_simulation(
            loaded_inputs, "B2_TRACKER", CommercialScenarioId.PPA_10Y_MERCHANT_20Y, n_iterations=50, seed=42
        )


# ---------------------------------------------------------------------------
# Test de integración real sobre Torás (B2_TRACKER, N = 5.000, seed = 42)
# ---------------------------------------------------------------------------


@pytest.mark.rf("RF-043")
def test_run_phase4_risk_analysis_real_toras_generates_json_and_csv(
    loaded_inputs: Phase4LoadedInputs,
) -> None:
    """Ejecuta T4.4 completo sobre B2_TRACKER (N=5.000, seed=42) y valida JSON y CSV generados."""
    result = run_phase4_risk_analysis(REPO_ROOT)
    assert isinstance(result, Phase4RiskIntermediate)

    json_path = REPO_ROOT / RISK_ANALYSIS_JSON_REL_PATH
    csv_path = REPO_ROOT / MONTECARLO_SAMPLES_CSV_REL_PATH
    assert json_path.is_file()
    assert csv_path.is_file()

    # Validación Pydantic del JSON persistido en disco
    disk_data = json.loads(json_path.read_text(encoding="utf-8"))
    validated = Phase4RiskIntermediate.model_validate(disk_data)
    assert validated.samples_csv_path == MONTECARLO_SAMPLES_CSV_REL_PATH

    expected_sigma = loaded_inputs.verified_inputs.b2_tracker_sigma_lifetime_pct
    for mc in (validated.montecarlo_ppa, validated.montecarlo_autoconsumo):
        assert mc.layout_id == "B2_TRACKER"
        assert mc.n_iterations == 5000
        assert mc.seed == 42
        assert mc.energy_sigma_used_pct == pytest.approx(expected_sigma, rel=1e-12)
        assert mc.valid_irr_count + mc.invalid_irr_count == 5000
        assert 0.0 <= mc.prob_npv_positive_pct <= 100.0
        assert 0.0 <= mc.prob_irr_gt_wacc_pct <= 100.0
        assert mc.npv_stats.p10 <= mc.npv_stats.p50 <= mc.npv_stats.p90
        assert mc.lcoe_stats.p10 <= mc.lcoe_stats.p50 <= mc.lcoe_stats.p90

    # Contraste económico físico sobre Torás:
    # Venta a red con línea MT 3 km altamente deficitaria vs. autoconsumo local muy rentable
    assert validated.montecarlo_ppa.npv_stats.p50 < 0.0
    assert validated.montecarlo_ppa.prob_npv_positive_pct < 5.0
    assert validated.montecarlo_autoconsumo.npv_stats.p50 > 0.0
    assert validated.montecarlo_autoconsumo.prob_npv_positive_pct > 90.0

    # Validación estricta del CSV de 5.000 muestras y 7 columnas exactas
    df = pd.read_csv(csv_path)
    assert tuple(df.columns) == MONTECARLO_SAMPLES_CSV_COLUMNS
    assert len(df) == 5000
    assert df["iteration"].tolist() == list(range(1, 5001))

    # Cero NaN en columnas de NPV y LCOE
    for col in ("ppa_npv_eur", "ppa_lcoe_eur_per_mwh", "autoconsumo_npv_eur", "autoconsumo_lcoe_eur_per_mwh"):
        assert df[col].isna().sum() == 0
        assert np.all(np.isfinite(df[col].to_numpy(dtype=np.float64)))

    # Conteo exacto de NaN en columnas de TIR frente a invalid_irr_count
    assert int(df["ppa_irr_pct"].isna().sum()) == validated.montecarlo_ppa.invalid_irr_count
    assert int(df["autoconsumo_irr_pct"].isna().sum()) == validated.montecarlo_autoconsumo.invalid_irr_count

    # Coherencia de estadísticas CSV vs JSON
    assert float(df["ppa_npv_eur"].mean()) == pytest.approx(validated.montecarlo_ppa.npv_stats.mean, rel=1e-9)
    assert float(df["autoconsumo_npv_eur"].mean()) == pytest.approx(
        validated.montecarlo_autoconsumo.npv_stats.mean, rel=1e-9
    )
    assert float(df["ppa_lcoe_eur_per_mwh"].median()) == pytest.approx(
        validated.montecarlo_ppa.lcoe_stats.p50, rel=1e-9
    )
    assert float(df["autoconsumo_lcoe_eur_per_mwh"].median()) == pytest.approx(
        validated.montecarlo_autoconsumo.lcoe_stats.p50, rel=1e-9
    )
