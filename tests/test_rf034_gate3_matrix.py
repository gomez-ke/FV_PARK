"""Tests TDD para la Tarea T3.5 (RF-034): Validación Cruzada pvlib vs. PVGIS,
Matriz Gate 3, Registro de Supuestos assumption_not_datasheet, Manifiesto SHA-256
y Contrato Consolidado phase3_summary.json.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any, Dict, List

import pvlib
import pytest
import yaml

from fv_dani.regulatory.ogc_clients import compute_sha256
from fv_dani.schemas import (
    EngineeringAssumptionRecord,
    Gate3Assessment,
    GateVerdict,
    Phase2Summary,
    Phase3AnalyticsIntermediate,
    Phase3FileDigest,
    Phase3Summary,
    PvgisCrossValidationItem,
    PvgisSolarResourceResult,
)
from fv_dani.simulation.gate3_matrix import (
    CANONICAL_FIGURE_PATHS,
    DIDACTIC_REPORT_REL_PATH,
    MANIFEST_REL_PATH,
    SUMMARY_REL_PATH,
    build_engineering_assumptions_registry,
    build_phase3_inputs_manifest,
    compute_pvgis_cross_validation,
    evaluate_gate3_matrix,
    run_gate3_evaluation,
)


REPO_ROOT = Path(__file__).resolve().parents[1]

EXPECTED_27_ASSUMPTION_KEYS = [
    "albedo",
    "iam_physical_n",
    "iam_physical_k",
    "iam_physical_l",
    "iam_physical_n_ar",
    "iam_diffuse_factor",
    "pvsyst_u_c",
    "pvsyst_u_v",
    "alpha_absorption",
    "module_efficiency_stc",
    "gamma_pdc_per_c",
    "wind_module_height_m",
    "wind_shear_exponent",
    "losses_pct.soiling_pct",
    "losses_pct.lid_pct",
    "losses_pct.mismatch_pct",
    "losses_pct.dc_wiring_pct",
    "losses_pct.inverter_efficiency_pct",
    "losses_pct.ac_wiring_pct",
    "losses_pct.transformer_loss_pct",
    "losses_pct.availability_loss_pct",
    "annual_degradation_pct",
    "uncertainty_pct.sigma_satellite_data_pct",
    "uncertainty_pct.sigma_transposition_pct",
    "uncertainty_pct.sigma_pv_model_pct",
    "uncertainty_pct.sigma_soiling_availability_pct",
    "uncertainty_pct.sigma_degradation_pct",
]

EXPECTED_8_MANIFEST_PATHS = [
    "data/raw/phase2/pvgis/pvgis_tmy_8760h.json",
    "data/raw/phase2/pvgis/pvgis_printhorizon.json",
    "data/processed/phase2_layout_comparison.json",
    "data/processed/phase2_pvgis_resource.json",
    "data/processed/phase2_summary.json",
    "config/project_params.yaml",
    "data/processed/phase3_hourly_b2_fixed.csv",
    "data/processed/phase3_hourly_b2_tracker.csv",
]


def _load_sim_cfg() -> Dict[str, Any]:
    raw = yaml.safe_load((REPO_ROOT / "config" / "project_params.yaml").read_text(encoding="utf-8"))
    return raw["simulation_phase3"]


def _load_real_phase2_summary() -> Phase2Summary:
    return Phase2Summary.model_validate_json(
        (REPO_ROOT / "data" / "processed" / "phase2_summary.json").read_text(encoding="utf-8")
    )


def _load_real_solar_resource() -> PvgisSolarResourceResult:
    return PvgisSolarResourceResult.model_validate_json(
        (REPO_ROOT / "data" / "processed" / "phase2_pvgis_resource.json").read_text(encoding="utf-8")
    )


def _load_real_analytics() -> Phase3AnalyticsIntermediate:
    return Phase3AnalyticsIntermediate.model_validate_json(
        (REPO_ROOT / "data" / "processed" / "phase3_analytics_b2.json").read_text(encoding="utf-8")
    )


def _clone_all_go_fixtures() -> tuple[
    Phase3AnalyticsIntermediate,
    List[PvgisCrossValidationItem],
    Phase2Summary,
    Dict[str, float],
]:
    """Construye una copia sintética en memoria donde los 5 criterios técnicos son GO."""
    sim_cfg = _load_sim_cfg()
    thresholds = {k: float(v) for k, v in sim_cfg["gate3_thresholds"].items()}
    analytics = _load_real_analytics().model_copy(deep=True)
    phase2 = _load_real_phase2_summary().model_copy(deep=True)
    solar = _load_real_solar_resource().model_copy(deep=True)

    # Ajustar POA del tracker ligeramente dentro de ±5 % respecto a PVGIS para caso 100 % GO
    for sc in analytics.scenarios:
        if sc.layout_id == "B2_TRACKER":
            sc.annual_poa_kwh_m2 = solar.tracker_1axis.h_i_y_kwh_m2 * 0.97  # -3.0 % (GO)
            sc.specific_yield_kwh_kwp_yr = solar.tracker_1axis.e_y_kwh_kwp * 1.02  # +2.0 % (GO)
            sc.performance_ratio_pct = 84.5
            sc.clipping_loss_pct_of_ac_preclip = 0.5
            sc.exceedance.uncertainty_budget.sigma_total_year1_pct = 5.5
        else:
            sc.annual_poa_kwh_m2 = solar.fixed_design.h_i_y_kwh_m2 * 1.01  # +1.0 % (GO)
            sc.specific_yield_kwh_kwp_yr = solar.fixed_design.e_y_kwh_kwp * 1.05  # +5.0 % (GO)
            sc.performance_ratio_pct = 84.0
            sc.clipping_loss_pct_of_ac_preclip = 0.8
            sc.exceedance.uncertainty_budget.sigma_total_year1_pct = 5.4

    cv = compute_pvgis_cross_validation(analytics.scenarios, solar, thresholds)
    return analytics, cv, phase2, thresholds


# ---------------------------------------------------------------------------
# 1. Registro de supuestos de ingeniería (assumption_not_datasheet)
# ---------------------------------------------------------------------------


@pytest.mark.rf("RF-034")
def test_build_engineering_assumptions_registry_exact_27_params() -> None:
    sim_cfg = _load_sim_cfg()
    records = build_engineering_assumptions_registry(sim_cfg)

    assert len(records) == 27
    keys = [r.parameter_key for r in records]
    assert len(set(keys)) == 27
    assert keys == EXPECTED_27_ASSUMPTION_KEYS

    # Incluye cizalladura de viento, excluye altura oficial de referencia 10 m
    assert "wind_module_height_m" in keys
    assert "wind_shear_exponent" in keys
    assert "wind_ref_height_m" not in keys
    assert all("wind_ref_height_m" not in k for k in keys)

    by_key = {r.parameter_key: r for r in records}
    for rec in records:
        assert isinstance(rec, EngineeringAssumptionRecord)
        assert rec.classification == "assumption_not_datasheet"
        assert rec.yaml_section.startswith("simulation_phase3")
        assert len(rec.label.strip()) > 3
        assert len(rec.unit.strip()) > 0
        assert len(rec.rationale.strip()) > 10

    assert by_key["albedo"].value == pytest.approx(float(sim_cfg["albedo"]))
    assert by_key["iam_physical_n"].value == pytest.approx(float(sim_cfg["iam_physical_n"]))
    assert by_key["iam_physical_n_ar"].value == pytest.approx(float(sim_cfg["iam_physical_n_ar"]))
    assert by_key["pvsyst_u_c"].value == pytest.approx(float(sim_cfg["pvsyst_u_c"]))
    assert by_key["pvsyst_u_v"].value == pytest.approx(float(sim_cfg["pvsyst_u_v"]))
    assert by_key["gamma_pdc_per_c"].value == pytest.approx(float(sim_cfg["gamma_pdc_per_c"]))
    assert by_key["wind_module_height_m"].value == pytest.approx(float(sim_cfg["wind_module_height_m"]))
    assert by_key["wind_shear_exponent"].value == pytest.approx(float(sim_cfg["wind_shear_exponent"]))
    assert by_key["losses_pct.soiling_pct"].value == pytest.approx(float(sim_cfg["losses_pct"]["soiling_pct"]))
    assert by_key["losses_pct.inverter_efficiency_pct"].value == pytest.approx(
        float(sim_cfg["losses_pct"]["inverter_efficiency_pct"])
    )
    assert by_key["annual_degradation_pct"].value == pytest.approx(float(sim_cfg["annual_degradation_pct"]))
    assert by_key["uncertainty_pct.sigma_satellite_data_pct"].value == pytest.approx(
        float(sim_cfg["uncertainty_pct"]["sigma_satellite_data_pct"])
    )
    assert by_key["uncertainty_pct.sigma_degradation_pct"].value == pytest.approx(
        float(sim_cfg["uncertainty_pct"]["sigma_degradation_pct"])
    )


@pytest.mark.rf("RF-034")
def test_build_engineering_assumptions_registry_missing_key_raises() -> None:
    sim_cfg = copy.deepcopy(_load_sim_cfg())
    del sim_cfg["wind_shear_exponent"]
    with pytest.raises(ValueError, match="wind_shear_exponent"):
        build_engineering_assumptions_registry(sim_cfg)


# ---------------------------------------------------------------------------
# 2. Validación cruzada pvlib vs. PVGIS
# ---------------------------------------------------------------------------


@pytest.mark.rf("RF-034")
def test_compute_pvgis_cross_validation_exact_deltas_and_sign_convention() -> None:
    sim_cfg = _load_sim_cfg()
    thresholds = sim_cfg["gate3_thresholds"]
    analytics = _load_real_analytics()
    solar = _load_real_solar_resource()

    items = compute_pvgis_cross_validation(analytics.scenarios, solar, thresholds)
    assert len(items) == 2
    assert [it.layout_id for it in items] == ["B2_FIXED", "B2_TRACKER"]

    scenarios_by_id = {s.layout_id: s for s in analytics.scenarios}
    cv_by_id = {it.layout_id: it for it in items}

    # B2_FIXED vs fixed_design
    f_sc = scenarios_by_id["B2_FIXED"]
    f_ref = solar.fixed_design
    f_cv = cv_by_id["B2_FIXED"]
    assert f_cv.pvgis_config_id == "fixed_design"
    assert f_cv.poa_pvlib_kwh_m2 == pytest.approx(f_sc.annual_poa_kwh_m2)
    assert f_cv.poa_pvgis_kwh_m2 == pytest.approx(f_ref.h_i_y_kwh_m2)
    assert f_cv.poa_delta_kwh_m2 == pytest.approx(f_sc.annual_poa_kwh_m2 - f_ref.h_i_y_kwh_m2)
    assert f_cv.poa_delta_pct == pytest.approx(
        ((f_sc.annual_poa_kwh_m2 - f_ref.h_i_y_kwh_m2) / f_ref.h_i_y_kwh_m2) * 100.0
    )
    assert f_cv.yield_pvlib_kwh_kwp == pytest.approx(f_sc.specific_yield_kwh_kwp_yr)
    assert f_cv.yield_pvgis_kwh_kwp == pytest.approx(f_ref.e_y_kwh_kwp)
    assert f_cv.yield_delta_kwh_kwp == pytest.approx(f_sc.specific_yield_kwh_kwp_yr - f_ref.e_y_kwh_kwp)
    assert f_cv.yield_delta_pct == pytest.approx(
        ((f_sc.specific_yield_kwh_kwp_yr - f_ref.e_y_kwh_kwp) / f_ref.e_y_kwh_kwp) * 100.0
    )
    # Convención de signo negativo estilo PVGIS
    assert f_cv.pvgis_loss_total_pct == pytest.approx(f_ref.loss_total_pct)
    assert f_cv.pvgis_loss_total_pct < 0.0
    assert f_cv.pvlib_loss_total_pct == pytest.approx(-f_sc.loss_tree.total_loss_from_nominal_pct)
    assert f_cv.pvlib_loss_total_pct < 0.0
    assert f_cv.within_poa_go_tolerance is (abs(f_cv.poa_delta_pct) <= thresholds["max_poa_pvgis_delta_go_pct"])
    assert f_cv.within_yield_go_tolerance is (abs(f_cv.yield_delta_pct) <= thresholds["max_yield_pvgis_delta_go_pct"])

    # B2_TRACKER vs tracker_1axis
    t_sc = scenarios_by_id["B2_TRACKER"]
    t_ref = solar.tracker_1axis
    t_cv = cv_by_id["B2_TRACKER"]
    assert t_cv.pvgis_config_id == "tracker_1axis"
    assert t_cv.poa_delta_pct == pytest.approx(
        ((t_sc.annual_poa_kwh_m2 - t_ref.h_i_y_kwh_m2) / t_ref.h_i_y_kwh_m2) * 100.0
    )
    assert t_cv.yield_delta_pct == pytest.approx(
        ((t_sc.specific_yield_kwh_kwp_yr - t_ref.e_y_kwh_kwp) / t_ref.e_y_kwh_kwp) * 100.0
    )
    assert t_cv.pvgis_loss_total_pct == pytest.approx(t_ref.loss_total_pct)
    assert t_cv.pvlib_loss_total_pct == pytest.approx(-t_sc.loss_tree.total_loss_from_nominal_pct)
    assert t_cv.pvlib_loss_total_pct < 0.0
    # Explicación física obligatoria del límite ±55° y backtracking en seguidor
    expl_lower = t_cv.discrepancy_explanation.lower()
    assert "55" in expl_lower
    assert "backtracking" in expl_lower
    assert "perez" in expl_lower or "tmy" in expl_lower


@pytest.mark.rf("RF-034")
def test_compute_pvgis_cross_validation_rejects_incomplete_scenarios() -> None:
    sim_cfg = _load_sim_cfg()
    analytics = _load_real_analytics()
    solar = _load_real_solar_resource()

    with pytest.raises(ValueError, match="B2_FIXED"):
        compute_pvgis_cross_validation([analytics.scenarios[0]], solar, sim_cfg["gate3_thresholds"])


# ---------------------------------------------------------------------------
# 3. Matriz Gate 3 determinista: GO / CONDICIONADO / NO_GO + doble veredicto
# ---------------------------------------------------------------------------


@pytest.mark.rf("RF-034")
def test_evaluate_gate3_matrix_all_technical_go_preserves_inherited_nogo() -> None:
    analytics, cv, phase2, thresholds = _clone_all_go_fixtures()

    gate3 = evaluate_gate3_matrix(analytics, cv, phase2, thresholds)
    assert isinstance(gate3, Gate3Assessment)
    assert len(gate3.criteria) == 5
    assert all(c.verdict == GateVerdict.GO for c in gate3.criteria)
    assert gate3.technical_phase3_verdict == GateVerdict.GO
    assert gate3.inherited_phase1_verdict == GateVerdict.NO_GO
    assert gate3.inherited_phase1_net_free_area_m2 == pytest.approx(0.0)
    assert gate3.inherited_phase2_technical_verdict == GateVerdict.CONDICIONADO
    assert gate3.inherited_phase2_overall_verdict == GateVerdict.NO_GO
    # Prioridad NO_GO > CONDICIONADO > GO: el NO_GO heredado prevalece en overall_verdict
    assert gate3.overall_verdict == GateVerdict.NO_GO
    assert gate3.recommended_technical_option == "B2_TRACKER"


@pytest.mark.rf("RF-034")
@pytest.mark.parametrize(
    ("inh_p1", "inh_p2", "tech_override", "expected_overall"),
    [
        (GateVerdict.GO, GateVerdict.GO, "GO", GateVerdict.GO),
        (GateVerdict.GO, GateVerdict.CONDICIONADO, "GO", GateVerdict.CONDICIONADO),
        (GateVerdict.CONDICIONADO, GateVerdict.GO, "GO", GateVerdict.CONDICIONADO),
        (GateVerdict.GO, GateVerdict.GO, "CONDICIONADO", GateVerdict.CONDICIONADO),
        (GateVerdict.GO, GateVerdict.GO, "NO_GO", GateVerdict.NO_GO),
        (GateVerdict.NO_GO, GateVerdict.GO, "GO", GateVerdict.NO_GO),
        (GateVerdict.GO, GateVerdict.NO_GO, "GO", GateVerdict.NO_GO),
    ],
)
def test_evaluate_gate3_matrix_overall_verdict_priority(
    inh_p1: GateVerdict,
    inh_p2: GateVerdict,
    tech_override: str,
    expected_overall: GateVerdict,
) -> None:
    analytics, cv, phase2, thresholds = _clone_all_go_fixtures()
    phase2.gate2.inherited_phase1_verdict = inh_p1
    phase2.gate2.overall_verdict = inh_p2
    phase2.gate2.technical_phase2_verdict = inh_p2

    if tech_override == "CONDICIONADO":
        analytics.scenarios[0].clipping_loss_pct_of_ac_preclip = 4.5
    elif tech_override == "NO_GO":
        analytics.scenarios[0].clipping_loss_pct_of_ac_preclip = 7.0

    gate3 = evaluate_gate3_matrix(analytics, cv, phase2, thresholds)
    assert gate3.technical_phase3_verdict == GateVerdict(tech_override)
    assert gate3.overall_verdict == expected_overall


@pytest.mark.rf("RF-034")
def test_evaluate_gate3_matrix_nogo_and_condicionado_triggers_per_criterion() -> None:
    # 1) PR > 92 % dispara NO_GO (anomalía física)
    analytics, cv, phase2, thresholds = _clone_all_go_fixtures()
    analytics.scenarios[1].performance_ratio_pct = 95.0
    g_pr_hi = evaluate_gate3_matrix(analytics, cv, phase2, thresholds)
    assert g_pr_hi.criteria[1].verdict == GateVerdict.NO_GO
    assert g_pr_hi.technical_phase3_verdict == GateVerdict.NO_GO

    # PR < 72 % dispara NO_GO
    analytics, cv, phase2, thresholds = _clone_all_go_fixtures()
    analytics.scenarios[0].performance_ratio_pct = 70.5
    g_pr_lo = evaluate_gate3_matrix(analytics, cv, phase2, thresholds)
    assert g_pr_lo.criteria[1].verdict == GateVerdict.NO_GO
    assert g_pr_lo.technical_phase3_verdict == GateVerdict.NO_GO

    # PR en (90 %, 92 %] o [72 %, 78 %) dispara CONDICIONADO
    analytics, cv, phase2, thresholds = _clone_all_go_fixtures()
    analytics.scenarios[1].performance_ratio_pct = 91.2
    g_pr_cond = evaluate_gate3_matrix(analytics, cv, phase2, thresholds)
    assert g_pr_cond.criteria[1].verdict == GateVerdict.CONDICIONADO
    assert g_pr_cond.technical_phase3_verdict == GateVerdict.CONDICIONADO

    # 2) |ΔE_y| > 15 % dispara NO_GO en validación cruzada
    analytics, cv, phase2, thresholds = _clone_all_go_fixtures()
    cv[0].yield_delta_pct = 16.5
    g_cv_ey = evaluate_gate3_matrix(analytics, cv, phase2, thresholds)
    assert g_cv_ey.criteria[2].verdict == GateVerdict.NO_GO
    assert g_cv_ey.technical_phase3_verdict == GateVerdict.NO_GO

    # |ΔPOA| > 10 % dispara NO_GO en validación cruzada
    analytics, cv, phase2, thresholds = _clone_all_go_fixtures()
    cv[1].poa_delta_pct = -11.2
    g_cv_poa = evaluate_gate3_matrix(analytics, cv, phase2, thresholds)
    assert g_cv_poa.criteria[2].verdict == GateVerdict.NO_GO
    assert g_cv_poa.technical_phase3_verdict == GateVerdict.NO_GO

    # 3) Clipping > 6 % dispara NO_GO; en (3 %, 6 %] dispara CONDICIONADO
    analytics, cv, phase2, thresholds = _clone_all_go_fixtures()
    analytics.scenarios[0].clipping_loss_pct_of_ac_preclip = 6.4
    g_clip_nogo = evaluate_gate3_matrix(analytics, cv, phase2, thresholds)
    assert g_clip_nogo.criteria[3].verdict == GateVerdict.NO_GO
    assert g_clip_nogo.technical_phase3_verdict == GateVerdict.NO_GO

    analytics, cv, phase2, thresholds = _clone_all_go_fixtures()
    analytics.scenarios[0].clipping_loss_pct_of_ac_preclip = 4.2
    g_clip_cond = evaluate_gate3_matrix(analytics, cv, phase2, thresholds)
    assert g_clip_cond.criteria[3].verdict == GateVerdict.CONDICIONADO
    assert g_clip_cond.technical_phase3_verdict == GateVerdict.CONDICIONADO

    # 4) σ_total Año 1 > 10 % dispara NO_GO; en (7 %, 10 %] dispara CONDICIONADO
    analytics, cv, phase2, thresholds = _clone_all_go_fixtures()
    analytics.scenarios[1].exceedance.uncertainty_budget.sigma_total_year1_pct = 10.8
    g_sig_nogo = evaluate_gate3_matrix(analytics, cv, phase2, thresholds)
    assert g_sig_nogo.criteria[4].verdict == GateVerdict.NO_GO
    assert g_sig_nogo.technical_phase3_verdict == GateVerdict.NO_GO

    analytics, cv, phase2, thresholds = _clone_all_go_fixtures()
    analytics.scenarios[1].exceedance.uncertainty_budget.sigma_total_year1_pct = 8.4
    g_sig_cond = evaluate_gate3_matrix(analytics, cv, phase2, thresholds)
    assert g_sig_cond.criteria[4].verdict == GateVerdict.CONDICIONADO
    assert g_sig_cond.technical_phase3_verdict == GateVerdict.CONDICIONADO

    # 5) Rendimiento específico P50 < 1300 dispara NO_GO; en [1300, 1500) dispara CONDICIONADO
    analytics, cv, phase2, thresholds = _clone_all_go_fixtures()
    analytics.scenarios[1].specific_yield_kwh_kwp_yr = 1250.0
    g_ey_nogo = evaluate_gate3_matrix(analytics, cv, phase2, thresholds)
    assert g_ey_nogo.criteria[0].verdict == GateVerdict.NO_GO
    assert g_ey_nogo.technical_phase3_verdict == GateVerdict.NO_GO

    analytics, cv, phase2, thresholds = _clone_all_go_fixtures()
    analytics.scenarios[1].specific_yield_kwh_kwp_yr = 1420.0
    g_ey_cond = evaluate_gate3_matrix(analytics, cv, phase2, thresholds)
    assert g_ey_cond.criteria[0].verdict == GateVerdict.CONDICIONADO
    assert g_ey_cond.technical_phase3_verdict == GateVerdict.CONDICIONADO


@pytest.mark.rf("RF-034")
def test_evaluate_gate3_matrix_recommended_option_tie_breaks_to_fixed() -> None:
    analytics, cv, phase2, thresholds = _clone_all_go_fixtures()
    fixed_sc = next(s for s in analytics.scenarios if s.layout_id == "B2_FIXED")
    tracker_sc = next(s for s in analytics.scenarios if s.layout_id == "B2_TRACKER")
    # Empate exacto en P90 Año 1 -> debe resolver a favor de B2_FIXED
    tracker_sc.exceedance.year1.p90_mwh = fixed_sc.exceedance.year1.p90_mwh

    gate3 = evaluate_gate3_matrix(analytics, cv, phase2, thresholds)
    assert gate3.recommended_technical_option == "B2_FIXED"


@pytest.mark.rf("RF-034")
def test_build_phase3_inputs_manifest_missing_file_raises(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        build_phase3_inputs_manifest(tmp_path, cadastral_reference_20="12114A002001050000QP")


# ---------------------------------------------------------------------------
# 4. Integración offline no destructiva sobre REPO_ROOT
# ---------------------------------------------------------------------------


@pytest.mark.rf("RF-034")
def test_run_gate3_evaluation_offline_nondestructive_and_valid_outputs() -> None:
    protected_files: List[Path] = [
        REPO_ROOT / "data" / "processed" / "phase0_summary.json",
        REPO_ROOT / "data" / "processed" / "phase1_summary.json",
        REPO_ROOT / "data" / "processed" / "phase2_summary.json",
        REPO_ROOT / "data" / "processed" / "phase2_pvgis_resource.json",
        REPO_ROOT / "data" / "processed" / "phase2_layout_comparison.json",
        REPO_ROOT / "data" / "processed" / "phase3_analytics_b2.json",
        *sorted((REPO_ROOT / "data" / "raw" / "phase2" / "pvgis").glob("*.json")),
    ]
    hashes_before = {p: compute_sha256(p) for p in protected_files}

    summary = run_gate3_evaluation(REPO_ROOT)

    # Verificación estricta de no destructividad
    for p, expected_hash in hashes_before.items():
        assert compute_sha256(p) == expected_hash, f"Se alteró indebidamente el archivo protegido {p}"

    # Manifiesto SHA-256 en disco
    manifest_path = REPO_ROOT / MANIFEST_REL_PATH
    assert manifest_path.is_file()
    manifest_payload = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert manifest_payload["phase"] == "SPEC-03-simulacion-pvlib"
    assert manifest_payload["cadastral_reference_20"] == "12114A002001050000QP"
    assert manifest_payload["total_artifacts"] == 8
    assert len(manifest_payload["artifacts"]) == 8

    digests = [Phase3FileDigest.model_validate(item) for item in manifest_payload["artifacts"]]
    assert [d.file_path for d in digests] == EXPECTED_8_MANIFEST_PATHS
    for d in digests:
        disk_path = REPO_ROOT / d.file_path
        assert disk_path.is_file()
        assert d.sha256 == compute_sha256(disk_path)
        assert d.size_bytes == disk_path.stat().st_size

    # Coherencia de hashes TMY y horizonte con phase2_pvgis_resource.json
    solar = _load_real_solar_resource()
    p2_raw_by_path = {a.raw_file_path: a.sha256 for a in solar.raw_artifacts}
    for d in digests:
        if d.file_path in p2_raw_by_path:
            assert d.sha256 == p2_raw_by_path[d.file_path]

    # Contrato consolidado phase3_summary.json en disco
    summary_path = REPO_ROOT / SUMMARY_REL_PATH
    assert summary_path.is_file()
    disk_summary = Phase3Summary.model_validate_json(summary_path.read_text(encoding="utf-8"))
    assert disk_summary == summary

    assert disk_summary.phase == "SPEC-03-simulacion-pvlib"
    assert disk_summary.cadastral_reference_20 == "12114A002001050000QP"
    assert disk_summary.pvlib_version == pvlib.__version__
    assert disk_summary.evaluated_layout_ids == ["B2_FIXED", "B2_TRACKER"]
    assert disk_summary.discarded_layout_ids == ["B1_FIXED", "B1_TRACKER"]
    assert len(disk_summary.engineering_assumptions) == 27
    assert all(a.classification == "assumption_not_datasheet" for a in disk_summary.engineering_assumptions)
    assert len(disk_summary.pvgis_cross_validation) == 2
    assert disk_summary.inputs_manifest_path == MANIFEST_REL_PATH
    assert disk_summary.figure_paths == list(CANONICAL_FIGURE_PATHS)
    assert disk_summary.didactic_report_md_path == DIDACTIC_REPORT_REL_PATH

    # Veredicto doble real de Torás
    assert disk_summary.gate3.inherited_phase1_verdict == GateVerdict.NO_GO
    assert disk_summary.gate3.inherited_phase1_net_free_area_m2 == pytest.approx(0.0)
    assert disk_summary.gate3.inherited_phase2_technical_verdict == GateVerdict.CONDICIONADO
    assert disk_summary.gate3.inherited_phase2_overall_verdict == GateVerdict.NO_GO
    assert disk_summary.gate3.overall_verdict == GateVerdict.NO_GO
    assert disk_summary.gate3.recommended_technical_option == "B2_TRACKER"
    assert len(disk_summary.gate3.criteria) == 5
