"""Tests unitarios TDD (sin red) para T3.1: Contratos Pydantic Fase 3, YAML simulation_phase3 e inicialización de simulation."""

from __future__ import annotations

import ast
from pathlib import Path
from typing import Any, List, Optional

import pytest
import yaml
from pydantic import ValidationError

import fv_dani.simulation as simulation_pkg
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
    Phase3AnalyticsIntermediate,
    Phase3FileDigest,
    Phase3Summary,
    PvgisCrossValidationItem,
    ScenarioSimulationSummary,
    UncertaintyBudget,
    audit_harness,
)


REPO_ROOT = Path(__file__).resolve().parent.parent


def _make_meteo_summary(**overrides: Any) -> MeteoInputSummary:
    payload: dict[str, Any] = {
        "tmy_file_path": "data/raw/phase2/pvgis/pvgis_tmy_8760h.json",
        "horizon_file_path": "data/raw/phase2/pvgis/pvgis_printhorizon.json",
        "radiation_db": "PVGIS-SARAH3",
        "meteo_db": "ERA5",
        "latitude_deg": 39.945692,
        "longitude_deg": -0.68103,
        "elevation_m": 915.0,
        "reference_year_utc": 2019,
        "irradiance_time_offset_h": 0.1699,
        "solar_time_offset_applied_h": 0.1699,
        "solar_time_offset_justification": "Desfase satelital oficial PVGIS-SARAH3.",
        "tmy_hours_count": 8760,
        "annual_ghi_kwh_m2": 1690.5,
        "annual_dni_kwh_m2": 2050.2,
        "annual_dhi_kwh_m2": 530.8,
        "temp_air_mean_c": 13.4,
        "temp_air_min_c": -3.2,
        "temp_air_max_c": 35.1,
        "wind_speed_10m_mean_m_s": 2.8,
        "wind_speed_2m_mean_m_s": 2.224,
        "horizon_points_count": 49,
        "horizon_max_deg": 5.0,
        "horizon_mean_deg": 2.33,
    }
    payload.update(overrides)
    return MeteoInputSummary(**payload)


def _make_loss_tree(*, cold_thermal_gain: bool = False) -> LossTreeResult:
    """Construye un LossTreeResult telescópico exacto de 12 etapas."""
    poa_unshaded = 400000.0
    poa_nominal = 396000.0
    stage_specs = [
        ("horizon_dem", "Horizonte DEM", 4000.0),
        ("iam_optical", "Pérdida óptica IAM", 10000.0),
        ("soiling", "Suciedad superficial", 7720.0),
        ("temperature", "Efecto térmico célula", -3000.0 if cold_thermal_gain else 15000.0),
        ("lid", "LID inicial", 3700.0),
        ("mismatch", "Mismatch eléctrico", 5500.0),
        ("dc_wiring", "Cableado DC", 5400.0),
        ("inverter_efficiency", "Eficiencia inversor", 7000.0),
        ("inverter_clipping", "Clipping AC inversor", 2500.0),
        ("ac_wiring", "Cableado AC", 1700.0),
        ("transformer", "Transformador MT", 3300.0),
        ("availability", "Indisponibilidad", 3200.0),
    ]
    steps: List[LossWaterfallStep] = []
    curr = poa_unshaded
    for sid, label, loss in stage_specs:
        nxt = curr - loss
        steps.append(
            LossWaterfallStep(
                stage_id=sid,
                stage_label=label,
                energy_in_kwh=curr,
                loss_kwh=loss,
                loss_pct_of_prev=(loss / curr) * 100.0 if curr > 0 else 0.0,
                loss_pct_of_nominal=(loss / poa_nominal) * 100.0 if poa_nominal > 0 else 0.0,
                energy_out_kwh=nxt,
            )
        )
        curr = nxt

    annual_net = curr
    total_loss_nom = poa_nominal - annual_net
    return LossTreeResult(
        poa_unshaded_energy_kwh=poa_unshaded,
        poa_nominal_energy_kwh=poa_nominal,
        annual_energy_net_kwh=annual_net,
        total_loss_from_nominal_kwh=total_loss_nom,
        total_loss_from_nominal_pct=(total_loss_nom / poa_nominal) * 100.0,
        performance_ratio_pct=(annual_net / poa_nominal) * 100.0,
        steps=steps,
    )


def _make_uncertainty_budget(**overrides: Any) -> UncertaintyBudget:
    payload: dict[str, Any] = {
        "interannual_source_variable": "GII_design",
        "interannual_proxy_note": "Desviación interanual oficial MRcalc 2005-2023.",
        "sigma_interannual_pct": 3.54,
        "sigma_dni_reference_pct": 6.20,
        "sigma_satellite_data_pct": 3.0,
        "sigma_transposition_pct": 1.5,
        "sigma_pv_model_pct": 2.0,
        "sigma_soiling_availability_pct": 1.5,
        "sigma_degradation_pct": 0.5,
        "sigma_total_year1_pct": 5.48,
        "sigma_lifetime_avg_pct": 4.26,
    }
    payload.update(overrides)
    return UncertaintyBudget(**payload)


def _make_exceedance_metrics(
    *,
    p50_mwh: float = 340.0,
    sigma_pct: float = 5.48,
    power_kwp: float = 203.0,
    overrides: Optional[dict[str, Any]] = None,
) -> ExceedanceMetrics:
    if sigma_pct == 0.0:
        p75 = p90 = p99 = p50_mwh
    else:
        p75 = max(0.0, p50_mwh * (1.0 - 0.67448975 * sigma_pct / 100.0))
        p90 = max(0.0, p50_mwh * (1.0 - 1.28155157 * sigma_pct / 100.0))
        p99 = max(0.0, p50_mwh * (1.0 - 2.32634787 * sigma_pct / 100.0))
    payload: dict[str, Any] = {
        "sigma_applied_pct": sigma_pct,
        "p50_mwh": p50_mwh,
        "p75_mwh": p75,
        "p90_mwh": p90,
        "p99_mwh": p99,
        "p50_specific_yield_kwh_kwp": (p50_mwh * 1000.0) / power_kwp,
        "p75_specific_yield_kwh_kwp": (p75 * 1000.0) / power_kwp,
        "p90_specific_yield_kwh_kwp": (p90 * 1000.0) / power_kwp,
        "p99_specific_yield_kwh_kwp": (p99 * 1000.0) / power_kwp,
        "p90_to_p50_ratio": (p90 / p50_mwh) if p50_mwh > 0.0 else 0.0,
    }
    if overrides:
        payload.update(overrides)
    return ExceedanceMetrics(**payload)


def _make_exceedance_analysis(
    *,
    lifetime_years: int = 30,
    p50_year1_mwh: float = 340.0,
    power_kwp: float = 203.0,
    annual_degradation_pct: float = 0.45,
) -> ExceedanceAnalysisResult:
    year1 = _make_exceedance_metrics(p50_mwh=p50_year1_mwh, sigma_pct=5.48, power_kwp=power_kwp)
    series: List[AnnualDegradationExceedanceEntry] = []
    for yr in range(1, lifetime_years + 1):
        deg = (1.0 - annual_degradation_pct / 100.0) ** (yr - 1)
        p50 = year1.p50_mwh * deg
        p75 = year1.p75_mwh * deg
        p90 = year1.p90_mwh * deg
        p99 = year1.p99_mwh * deg
        series.append(
            AnnualDegradationExceedanceEntry(
                year=yr,
                degradation_factor=deg,
                sigma_year_pct=5.48 if yr == 1 else 5.50,
                p50_mwh=p50,
                p75_mwh=p75,
                p90_mwh=p90,
                p99_mwh=p99,
            )
        )
    tot_p50 = sum(e.p50_mwh for e in series)
    return ExceedanceAnalysisResult(
        lifetime_years=lifetime_years,
        annual_degradation_pct=annual_degradation_pct,
        year_final_retention_pct=series[-1].degradation_factor * 100.0,
        uncertainty_budget=_make_uncertainty_budget(),
        year1=year1,
        lifetime_total_p50_mwh=tot_p50,
        lifetime_total_p75_mwh=tot_p50 * 0.97,
        lifetime_total_p90_mwh=tot_p50 * 0.94,
        lifetime_total_p99_mwh=tot_p50 * 0.90,
        annual_series=series,
    )


def _make_scenario_summary(
    layout_id: str = "B2_FIXED",
    **overrides: Any,
) -> ScenarioSimulationSummary:
    is_tracker = layout_id == "B2_TRACKER"
    power_kwp = 211.12 if is_tracker else 203.0
    power_kwac = 175.9333 if is_tracker else 169.1667
    loss_tree = _make_loss_tree()
    annual_net_kwh = loss_tree.annual_energy_net_kwh
    annual_net_mwh = annual_net_kwh / 1000.0
    monthly = [
        MonthlySimulationEntry(
            month=m,
            poa_kwh_m2=165.0,
            energy_net_kwh=annual_net_kwh / 12.0,
            energy_net_mwh=annual_net_mwh / 12.0,
            specific_yield_kwh_kwp=(annual_net_kwh / 12.0) / power_kwp,
            performance_ratio_pct=loss_tree.performance_ratio_pct,
            clipping_loss_kwh=2500.0 / 12.0,
            mean_temp_cell_c=24.0,
        )
        for m in range(1, 13)
    ]
    payload: dict[str, Any] = {
        "layout_id": layout_id,
        "envelope_scenario": "B2",
        "structure_type": "TRACKER_1AX_NS_1V" if is_tracker else "FIXED_SOUTH_2V",
        "n_tables": 26 if is_tracker else 25,
        "n_modules": 364 if is_tracker else 350,
        "power_kwp": power_kwp,
        "power_kwac": power_kwac,
        "dc_ac_ratio": 1.20,
        "tilt_deg": 0.0 if is_tracker else 28.0,
        "azimuth_deg": 180.0,
        "gcr": 0.38 if is_tracker else 0.4817,
        "tracker_max_tilt_deg": 55.0 if is_tracker else None,
        "backtracking_enabled": is_tracker,
        "hourly_csv_path": f"data/processed/phase3_hourly_{layout_id.lower()}.csv",
        "hours_simulated": 8760,
        "horizon_shaded_hours_with_raw_dni": 120,
        "annual_poa_unshaded_kwh_m2": 1970.4,
        "annual_poa_kwh_m2": 1950.7,
        "annual_energy_net_kwh": annual_net_kwh,
        "annual_energy_net_mwh": annual_net_mwh,
        "specific_yield_kwh_kwp_yr": annual_net_kwh / power_kwp,
        "performance_ratio_pct": loss_tree.performance_ratio_pct,
        "equivalent_hours_dc_h": annual_net_kwh / power_kwp,
        "equivalent_hours_ac_h": annual_net_kwh / power_kwac,
        "capacity_factor_dc_pct": (annual_net_kwh / (power_kwp * 8760.0)) * 100.0,
        "capacity_factor_ac_pct": (annual_net_kwh / (power_kwac * 8760.0)) * 100.0,
        "clipping_hours_count": 140,
        "clipping_loss_kwh": 2500.0,
        "clipping_loss_pct_of_ac_preclip": 0.72,
        "peak_day_clipping_date_utc": "2019-05-18",
        "mean_daytime_temp_cell_c": 26.5,
        "max_temp_cell_c": 56.2,
        "monthly": monthly,
        "loss_tree": loss_tree,
        "exceedance": _make_exceedance_analysis(p50_year1_mwh=annual_net_mwh, power_kwp=power_kwp),
    }
    payload.update(overrides)
    return ScenarioSimulationSummary(**payload)


def _make_comparison(**overrides: Any) -> FixedVsTrackerComparison:
    payload: dict[str, Any] = {
        "fixed_layout_id": "B2_FIXED",
        "tracker_layout_id": "B2_TRACKER",
        "delta_power_kwp": 8.12,
        "delta_power_pct": 4.0,
        "delta_poa_kwh_m2": 320.0,
        "poa_gain_pct": 16.4,
        "delta_specific_yield_kwh_kwp": 240.0,
        "specific_yield_gain_pct": 14.5,
        "delta_annual_energy_p50_mwh": 64.0,
        "annual_energy_p50_gain_pct": 19.1,
        "delta_annual_energy_p90_mwh": 59.0,
        "annual_energy_p90_gain_pct": 18.8,
        "delta_pr_pct_points": -0.6,
        "delta_lifetime_30yr_p50_mwh": 1790.0,
        "delta_lifetime_30yr_p90_mwh": 1650.0,
        "recommended_technical_layout_id": "B2_TRACKER",
        "recommendation_note": "B2_TRACKER maximiza la energía anual P90 Año 1 respetando la mancha forestal.",
    }
    payload.update(overrides)
    return FixedVsTrackerComparison(**payload)


def _make_assumptions(n: int = 15) -> List[EngineeringAssumptionRecord]:
    return [
        EngineeringAssumptionRecord(
            parameter_key=f"simulation_phase3.param_{i}",
            label=f"Parámetro de ingeniería {i}",
            value=float(i + 1),
            unit="%",
            rationale="Supuesto estándar de ingeniería sin datasheet firmado.",
        )
        for i in range(n)
    ]


def _make_cross_val_item(layout_id: str = "B2_FIXED") -> PvgisCrossValidationItem:
    return PvgisCrossValidationItem(
        layout_id=layout_id,
        pvgis_config_id="fixed_design" if layout_id == "B2_FIXED" else "tracker_1axis",
        poa_pvlib_kwh_m2=1950.0,
        poa_pvgis_kwh_m2=1930.0,
        poa_delta_kwh_m2=20.0,
        poa_delta_pct=1.04,
        yield_pvlib_kwh_kwp=1630.0,
        yield_pvgis_kwh_kwp=1580.0,
        yield_delta_kwh_kwp=50.0,
        yield_delta_pct=3.16,
        pvgis_loss_total_pct=-18.1,
        pvlib_loss_total_pct=-16.4,
        within_poa_go_tolerance=True,
        within_yield_go_tolerance=True,
        discrepancy_explanation="Modelo horario pvlib detalla pérdidas frente al 14 % fijo de PVGIS.",
    )


def _make_gate3(**overrides: Any) -> Gate3Assessment:
    criteria = [
        Gate3CriterionEvaluation(
            criterion_name=f"Criterio técnico Gate 3 #{i}",
            verdict=GateVerdict.GO,
            measured_value="Valor medido",
            threshold_reference="Umbral YAML",
            justification="Dentro de especificación.",
        )
        for i in range(1, 6)
    ]
    payload: dict[str, Any] = {
        "inherited_phase1_verdict": GateVerdict.NO_GO,
        "inherited_phase1_net_free_area_m2": 0.0,
        "inherited_phase2_technical_verdict": GateVerdict.CONDICIONADO,
        "inherited_phase2_overall_verdict": GateVerdict.NO_GO,
        "technical_phase3_verdict": GateVerdict.GO,
        "overall_verdict": GateVerdict.NO_GO,
        "criteria": criteria,
        "recommended_technical_option": "B2_TRACKER",
        "conditions_for_phase4": ["Modelar CAPEX/OPEX en Fase 4 sobre P50 y P90 de B2_TRACKER y B2_FIXED."],
        "summary_explanation": "Simulación física GO; se preserva NO_GO regulatorio heredado de Fase 1/2.",
    }
    payload.update(overrides)
    return Gate3Assessment(**payload)


# ---------------------------------------------------------------------------
# Subpaquete fv_dani.simulation & Configuración YAML Retrocompatible
# ---------------------------------------------------------------------------


@pytest.mark.rf("RF-030")
@pytest.mark.rf("RF-031")
@pytest.mark.rf("RF-032")
@pytest.mark.rf("RF-033")
@pytest.mark.rf("RF-034")
@pytest.mark.rf("RF-035")
def test_simulation_init_isolated_with_empty_all() -> None:
    """El __init__.py de simulation solo debe exponer docstring y __all__ = [] sin imports."""
    assert isinstance(simulation_pkg.__doc__, str) and len(simulation_pkg.__doc__.strip()) > 0
    assert simulation_pkg.__all__ == []

    init_path = Path(simulation_pkg.__file__ or "")
    source = init_path.read_text(encoding="utf-8")
    tree = ast.parse(source)
    for node in ast.walk(tree):
        assert not isinstance(node, (ast.Import, ast.ImportFrom))
    for forbidden in (
        "inputs_loader",
        "pvlib_engine",
        "loss_analysis",
        "uncertainty",
        "gate3_matrix",
        "phase3_reporting",
    ):
        assert forbidden not in source


@pytest.mark.rf("RF-030")
@pytest.mark.rf("RF-031")
@pytest.mark.rf("RF-032")
@pytest.mark.rf("RF-033")
@pytest.mark.rf("RF-034")
def test_backward_compatible_yaml_and_simulation_phase3_block() -> None:
    """Verifica audit_harness(REPO_ROOT), claves intactas Fase 0/1/2 y bloque literal simulation_phase3."""
    audit = audit_harness(REPO_ROOT)
    assert audit.agents_md_exists is True
    assert audit.memory_md_exists is True
    assert 1 <= audit.memory_md_line_count <= 50
    assert audit.cadastral_reference == "12114A002001050000QP"
    assert audit.crs_metric == "EPSG:25830"
    assert audit.crs_web == "EPSG:4326"

    params = yaml.safe_load((REPO_ROOT / "config" / "project_params.yaml").read_text(encoding="utf-8"))

    # Conserva 100 % bloques y claves de Fase 0, 1 y 2
    assert params["project"]["name"] == "FV_DANI"
    assert params["project"]["cadastral_reference"] == "12114A002001050000QP"
    assert params["technical_thresholds"]["default_setback_boundaries_m"] == pytest.approx(5.0)
    assert params["financial_defaults"]["lifetime_years"] == 30
    assert params["engineering_phase2"]["module_power_wp"] == pytest.approx(580.0)
    assert params["engineering_phase2"]["tracker_gcr"] == pytest.approx(0.38)
    assert params["engineering_phase2"]["gate2_thresholds"]["optimal_power_kwp"] == pytest.approx(500.0)

    # Bloque exacto simulation_phase3 de plan.md §3.0
    sim = params["simulation_phase3"]
    assert sim["allowed_layout_ids"] == ["B2_FIXED", "B2_TRACKER"]
    assert sim["discarded_layout_ids"] == ["B1_FIXED", "B1_TRACKER"]
    assert sim["reference_year_utc"] == 2019
    assert sim["solar_position_method"] == "nrel_numpy"
    assert sim["solar_time_offset_mode"] == "tmy_irradiance_offset"
    assert sim["fallback_time_offset_hours"] == pytest.approx(0.5)
    assert sim["transposition_model"] == "perez"
    assert sim["albedo"] == pytest.approx(0.20)

    # Parámetros IAM
    assert sim["iam_model"] == "physical"
    assert sim["iam_physical_n"] == pytest.approx(1.526)
    assert sim["iam_physical_k"] == pytest.approx(4.0)
    assert sim["iam_physical_l"] == pytest.approx(0.002)
    assert sim["iam_physical_n_ar"] == pytest.approx(1.29)
    assert sim["iam_diffuse_factor"] == pytest.approx(0.97)

    # Parámetros térmicos pvsyst_cell y viento
    assert sim["temperature_model"] == "pvsyst_cell"
    assert sim["pvsyst_u_c"] == pytest.approx(25.0)
    assert sim["pvsyst_u_v"] == pytest.approx(1.2)
    assert sim["alpha_absorption"] == pytest.approx(0.90)
    assert sim["module_efficiency_stc"] == pytest.approx(0.2245)
    assert sim["gamma_pdc_per_c"] == pytest.approx(-0.0030)
    assert sim["wind_ref_height_m"] == pytest.approx(10.0)
    assert sim["wind_module_height_m"] == pytest.approx(2.0)
    assert sim["wind_shear_exponent"] == pytest.approx(0.143)

    # Pérdidas secuenciales
    losses = sim["losses_pct"]
    assert losses["soiling_pct"] == pytest.approx(2.0)
    assert losses["lid_pct"] == pytest.approx(1.0)
    assert losses["mismatch_pct"] == pytest.approx(1.5)
    assert losses["dc_wiring_pct"] == pytest.approx(1.5)
    assert losses["inverter_efficiency_pct"] == pytest.approx(98.0)
    assert losses["ac_wiring_pct"] == pytest.approx(0.5)
    assert losses["transformer_loss_pct"] == pytest.approx(1.0)
    assert losses["availability_loss_pct"] == pytest.approx(1.0)

    # Degradación anual e incertidumbres
    assert sim["annual_degradation_pct"] == pytest.approx(0.45)
    unc = sim["uncertainty_pct"]
    assert unc["sigma_satellite_data_pct"] == pytest.approx(3.0)
    assert unc["sigma_transposition_pct"] == pytest.approx(1.5)
    assert unc["sigma_pv_model_pct"] == pytest.approx(2.0)
    assert unc["sigma_soiling_availability_pct"] == pytest.approx(1.5)
    assert unc["sigma_degradation_pct"] == pytest.approx(0.5)

    # Umbrales Gate 3
    g3 = sim["gate3_thresholds"]
    assert g3["optimal_specific_yield_kwh_kwp"] == pytest.approx(1500.0)
    assert g3["min_acceptable_specific_yield_kwh_kwp"] == pytest.approx(1300.0)
    assert g3["min_optimal_pr_pct"] == pytest.approx(78.0)
    assert g3["max_optimal_pr_pct"] == pytest.approx(90.0)
    assert g3["min_acceptable_pr_pct"] == pytest.approx(72.0)
    assert g3["max_physical_pr_pct"] == pytest.approx(92.0)
    assert g3["max_poa_pvgis_delta_go_pct"] == pytest.approx(5.0)
    assert g3["max_poa_pvgis_delta_cond_pct"] == pytest.approx(10.0)
    assert g3["max_yield_pvgis_delta_go_pct"] == pytest.approx(10.0)
    assert g3["max_yield_pvgis_delta_cond_pct"] == pytest.approx(15.0)
    assert g3["max_clipping_go_pct"] == pytest.approx(3.0)
    assert g3["max_clipping_cond_pct"] == pytest.approx(6.0)
    assert g3["max_sigma_total_go_pct"] == pytest.approx(7.0)
    assert g3["max_sigma_total_cond_pct"] == pytest.approx(10.0)


# ---------------------------------------------------------------------------
# Contratos Pydantic v2 Fase 3 y Validadores (RF-030 a RF-035)
# ---------------------------------------------------------------------------


@pytest.mark.rf("RF-030")
@pytest.mark.rf("RF-034")
def test_rf030_rf034_meteo_digest_and_assumption_record_contracts() -> None:
    """Valida MeteoInputSummary, Phase3FileDigest y etiqueta estricta assumption_not_datasheet."""
    meteo = _make_meteo_summary()
    assert meteo.tmy_hours_count == 8760
    assert meteo.horizon_points_count == 49

    # TMY != 8760 o horizonte < 2 puntos debe fallar
    for bad_hours in (8759, 8761):
        with pytest.raises(ValidationError):
            _make_meteo_summary(tmy_hours_count=bad_hours)
    with pytest.raises(ValidationError):
        _make_meteo_summary(horizon_points_count=1)

    digest = Phase3FileDigest(
        artifact_key="pvgis_tmy_8760h",
        role="INPUT_PHASE2_RAW",
        file_path="data/raw/phase2/pvgis/pvgis_tmy_8760h.json",
        sha256="a" * 64,
        size_bytes=1024,
        verified_at_utc="2026-11-20T12:00:00+00:00",
    )
    assert len(digest.sha256) == 64

    # SHA-256 inválido o tamaño negativo debe fallar
    with pytest.raises(ValidationError):
        Phase3FileDigest(
            artifact_key="bad",
            role="INPUT_CONFIG",
            file_path="config/project_params.yaml",
            sha256="abc123",
            size_bytes=10,
            verified_at_utc="2026-11-20T12:00:00+00:00",
        )

    rec = EngineeringAssumptionRecord(
        parameter_key="simulation_phase3.albedo",
        label="Albedo del terreno",
        value=0.20,
        unit="-",
        rationale="Valor estándar de suelo agrícola/rústico sin campaña de medición.",
    )
    assert rec.classification == "assumption_not_datasheet"
    assert rec.yaml_section == "simulation_phase3"

    # Cualquier clasificación distinta de assumption_not_datasheet debe rechazarse
    for bad_cls in ("datasheet", "measured", "assumption", "assumption_not_datasheet_extra"):
        with pytest.raises(ValidationError):
            EngineeringAssumptionRecord(
                parameter_key="simulation_phase3.albedo",
                label="Albedo",
                value=0.20,
                unit="-",
                classification=bad_cls,
                rationale="Inválido.",
            )


@pytest.mark.rf("RF-032")
def test_rf032_loss_waterfall_telescopic_conservation_and_rejection() -> None:
    """Valida conservación exacta en LossWaterfallStep y LossTreeResult (incluyendo ganancia térmica negativa)."""
    tree_normal = _make_loss_tree(cold_thermal_gain=False)
    assert len(tree_normal.steps) == 12
    assert tree_normal.steps[0].energy_in_kwh == pytest.approx(tree_normal.poa_unshaded_energy_kwh)
    assert tree_normal.steps[-1].energy_out_kwh == pytest.approx(tree_normal.annual_energy_net_kwh)

    # Ganancia térmica neta en clima frío (loss_kwh < 0) permitida conservando energía
    tree_cold = _make_loss_tree(cold_thermal_gain=True)
    assert tree_cold.steps[3].loss_kwh < 0.0
    assert tree_cold.steps[3].energy_out_kwh > tree_cold.steps[3].energy_in_kwh

    # Descuadre en una sola etapa LossWaterfallStep -> rechazo
    with pytest.raises(ValidationError, match="Descuadre"):
        LossWaterfallStep(
            stage_id="soiling",
            stage_label="Suciedad",
            energy_in_kwh=1000.0,
            loss_kwh=50.0,
            loss_pct_of_prev=5.0,
            loss_pct_of_nominal=5.0,
            energy_out_kwh=960.0,
        )

    # Menos de 12 etapas -> rechazo
    with pytest.raises(ValidationError):
        LossTreeResult(
            poa_unshaded_energy_kwh=tree_normal.poa_unshaded_energy_kwh,
            poa_nominal_energy_kwh=tree_normal.poa_nominal_energy_kwh,
            annual_energy_net_kwh=tree_normal.annual_energy_net_kwh,
            total_loss_from_nominal_kwh=tree_normal.total_loss_from_nominal_kwh,
            total_loss_from_nominal_pct=tree_normal.total_loss_from_nominal_pct,
            performance_ratio_pct=tree_normal.performance_ratio_pct,
            steps=tree_normal.steps[:11],
        )

    # Descuadre en etapa 0 respecto a poa_unshaded_energy_kwh -> rechazo
    with pytest.raises(ValidationError, match="poa_unshaded_energy_kwh"):
        LossTreeResult(
            poa_unshaded_energy_kwh=tree_normal.poa_unshaded_energy_kwh + 5.0,
            poa_nominal_energy_kwh=tree_normal.poa_nominal_energy_kwh,
            annual_energy_net_kwh=tree_normal.annual_energy_net_kwh,
            total_loss_from_nominal_kwh=tree_normal.total_loss_from_nominal_kwh,
            total_loss_from_nominal_pct=tree_normal.total_loss_from_nominal_pct,
            performance_ratio_pct=tree_normal.performance_ratio_pct,
            steps=tree_normal.steps,
        )

    # Descuadre en salida de etapa 0 respecto a poa_nominal_energy_kwh -> rechazo
    with pytest.raises(ValidationError, match="poa_nominal_energy_kwh"):
        LossTreeResult(
            poa_unshaded_energy_kwh=tree_normal.poa_unshaded_energy_kwh,
            poa_nominal_energy_kwh=tree_normal.poa_nominal_energy_kwh + 5.0,
            annual_energy_net_kwh=tree_normal.annual_energy_net_kwh,
            total_loss_from_nominal_kwh=tree_normal.total_loss_from_nominal_kwh,
            total_loss_from_nominal_pct=tree_normal.total_loss_from_nominal_pct,
            performance_ratio_pct=tree_normal.performance_ratio_pct,
            steps=tree_normal.steps,
        )

    # Ruptura telescópica entre etapa i y etapa i+1 -> rechazo
    broken_steps = list(tree_normal.steps)
    s2 = broken_steps[2]
    broken_steps[2] = LossWaterfallStep(
        stage_id=s2.stage_id,
        stage_label=s2.stage_label,
        energy_in_kwh=s2.energy_in_kwh + 10.0,
        loss_kwh=s2.loss_kwh + 10.0,
        loss_pct_of_prev=s2.loss_pct_of_prev,
        loss_pct_of_nominal=s2.loss_pct_of_nominal,
        energy_out_kwh=s2.energy_out_kwh,
    )
    with pytest.raises(ValidationError, match="Ruptura telescópica"):
        LossTreeResult(
            poa_unshaded_energy_kwh=tree_normal.poa_unshaded_energy_kwh,
            poa_nominal_energy_kwh=tree_normal.poa_nominal_energy_kwh,
            annual_energy_net_kwh=tree_normal.annual_energy_net_kwh,
            total_loss_from_nominal_kwh=tree_normal.total_loss_from_nominal_kwh,
            total_loss_from_nominal_pct=tree_normal.total_loss_from_nominal_pct,
            performance_ratio_pct=tree_normal.performance_ratio_pct,
            steps=broken_steps,
        )

    # Descuadre en salida final vs annual_energy_net_kwh -> rechazo
    with pytest.raises(ValidationError, match="annual_energy_net_kwh"):
        LossTreeResult(
            poa_unshaded_energy_kwh=tree_normal.poa_unshaded_energy_kwh,
            poa_nominal_energy_kwh=tree_normal.poa_nominal_energy_kwh,
            annual_energy_net_kwh=tree_normal.annual_energy_net_kwh + 1.0,
            total_loss_from_nominal_kwh=tree_normal.total_loss_from_nominal_kwh,
            total_loss_from_nominal_pct=tree_normal.total_loss_from_nominal_pct,
            performance_ratio_pct=tree_normal.performance_ratio_pct,
            steps=tree_normal.steps,
        )

    # Descuadre acumulado en sum(loss_kwh) > 0.05 (aunque cada paso esté dentro de 1e-2) -> rechazo
    drifted_steps: List[LossWaterfallStep] = []
    for s in tree_normal.steps:
        drifted_steps.append(
            LossWaterfallStep(
                stage_id=s.stage_id,
                stage_label=s.stage_label,
                energy_in_kwh=s.energy_in_kwh,
                loss_kwh=s.loss_kwh + 0.008,  # 12 * 0.008 = 0.096 > 0.05
                loss_pct_of_prev=s.loss_pct_of_prev,
                loss_pct_of_nominal=s.loss_pct_of_nominal,
                energy_out_kwh=s.energy_out_kwh,
            )
        )
    with pytest.raises(ValidationError, match="Suma de pérdidas"):
        LossTreeResult(
            poa_unshaded_energy_kwh=tree_normal.poa_unshaded_energy_kwh,
            poa_nominal_energy_kwh=tree_normal.poa_nominal_energy_kwh,
            annual_energy_net_kwh=tree_normal.annual_energy_net_kwh,
            total_loss_from_nominal_kwh=tree_normal.total_loss_from_nominal_kwh,
            total_loss_from_nominal_pct=tree_normal.total_loss_from_nominal_pct,
            performance_ratio_pct=tree_normal.performance_ratio_pct,
            steps=drifted_steps,
        )

    # Mes inválido en MonthlySimulationEntry -> rechazo
    with pytest.raises(ValidationError):
        MonthlySimulationEntry(
            month=13,
            poa_kwh_m2=100.0,
            energy_net_kwh=1000.0,
            energy_net_mwh=1.0,
            specific_yield_kwh_kwp=5.0,
            performance_ratio_pct=82.0,
            clipping_loss_kwh=0.0,
            mean_temp_cell_c=20.0,
        )


@pytest.mark.rf("RF-033")
def test_rf033_exceedance_ordering_saturation_and_30yr_series() -> None:
    """Valida orden P99 < P90 < P75 < P50, sigma == 0, saturación en 0.0 y serie 30 años."""
    # Caso normal sigma > 0
    m = _make_exceedance_metrics(p50_mwh=340.0, sigma_pct=5.48)
    assert 0.0 <= m.p99_mwh < m.p90_mwh < m.p75_mwh < m.p50_mwh

    # Caso sigma == 0 -> igualdad exacta
    m_zero = _make_exceedance_metrics(p50_mwh=340.0, sigma_pct=0.0)
    assert m_zero.p99_mwh == m_zero.p90_mwh == m_zero.p75_mwh == m_zero.p50_mwh == pytest.approx(340.0)

    # sigma == 0 con P90 != P50 -> rechazo
    with pytest.raises(ValidationError, match="sigma_applied_pct == 0.0"):
        _make_exceedance_metrics(p50_mwh=340.0, sigma_pct=0.0, overrides={"p90_mwh": 330.0})

    # Violación de orden P75 >= P50 -> rechazo
    with pytest.raises(ValidationError, match="P75"):
        _make_exceedance_metrics(p50_mwh=340.0, sigma_pct=5.0, overrides={"p75_mwh": 340.0})

    # Violación de orden P90 >= P75 -> rechazo
    with pytest.raises(ValidationError, match="P90"):
        _make_exceedance_metrics(p50_mwh=340.0, sigma_pct=5.0, overrides={"p90_mwh": 335.0, "p75_mwh": 330.0})

    # Violación de orden P99 >= P90 -> rechazo
    with pytest.raises(ValidationError, match="P99"):
        _make_exceedance_metrics(p50_mwh=340.0, sigma_pct=5.0, overrides={"p99_mwh": 325.0, "p90_mwh": 320.0})

    # Saturación extrema válida: P90 == 0.0 y P99 == 0.0
    m_sat_p90 = _make_exceedance_metrics(
        p50_mwh=100.0,
        sigma_pct=85.0,
        overrides={
            "p75_mwh": 42.67,
            "p90_mwh": 0.0,
            "p99_mwh": 0.0,
            "p90_to_p50_ratio": 0.0,
        },
    )
    assert m_sat_p90.p90_mwh == 0.0 and m_sat_p90.p99_mwh == 0.0

    # Saturación extrema válida: P75 == 0.0, P90 == 0.0 y P99 == 0.0
    m_sat_p75 = _make_exceedance_metrics(
        p50_mwh=100.0,
        sigma_pct=160.0,
        overrides={
            "p75_mwh": 0.0,
            "p90_mwh": 0.0,
            "p99_mwh": 0.0,
            "p90_to_p50_ratio": 0.0,
        },
    )
    assert m_sat_p75.p75_mwh == 0.0 and m_sat_p75.p90_mwh == 0.0 and m_sat_p75.p99_mwh == 0.0

    # Saturación incoherente: P75 == 0.0 pero P90 > 0.0 -> rechazo
    with pytest.raises(ValidationError, match="P75 saturado"):
        _make_exceedance_metrics(
            p50_mwh=100.0,
            sigma_pct=160.0,
            overrides={"p75_mwh": 0.0, "p90_mwh": 10.0, "p99_mwh": 0.0},
        )

    # Saturación incoherente: P90 == 0.0 pero P99 > 0.0 -> rechazo
    with pytest.raises(ValidationError, match="P90 saturado"):
        _make_exceedance_metrics(
            p50_mwh=100.0,
            sigma_pct=90.0,
            overrides={"p75_mwh": 20.0, "p90_mwh": 0.0, "p99_mwh": 5.0},
        )

    # Sigma negativa en UncertaintyBudget -> rechazo
    with pytest.raises(ValidationError):
        _make_uncertainty_budget(sigma_pv_model_pct=-1.0)

    # ExceedanceAnalysisResult válido de 30 años
    exc = _make_exceedance_analysis(lifetime_years=30)
    assert len(exc.annual_series) == 30
    assert exc.annual_series[0].p50_mwh == pytest.approx(exc.year1.p50_mwh)
    assert exc.annual_series[0].p90_mwh == pytest.approx(exc.year1.p90_mwh)

    # Longitud != lifetime_years -> rechazo
    with pytest.raises(ValidationError, match="30 años"):
        ExceedanceAnalysisResult(
            lifetime_years=30,
            annual_degradation_pct=0.45,
            year_final_retention_pct=87.74,
            uncertainty_budget=_make_uncertainty_budget(),
            year1=exc.year1,
            lifetime_total_p50_mwh=exc.lifetime_total_p50_mwh,
            lifetime_total_p75_mwh=exc.lifetime_total_p75_mwh,
            lifetime_total_p90_mwh=exc.lifetime_total_p90_mwh,
            lifetime_total_p99_mwh=exc.lifetime_total_p99_mwh,
            annual_series=exc.annual_series[:29],
        )

    # Descuadre de Año 1 respecto a year1 -> rechazo
    bad_series = list(exc.annual_series)
    bad_series[0] = bad_series[0].model_copy(update={"p90_mwh": bad_series[0].p90_mwh - 1.0})
    with pytest.raises(ValidationError, match="Año 1"):
        ExceedanceAnalysisResult(
            lifetime_years=30,
            annual_degradation_pct=0.45,
            year_final_retention_pct=87.74,
            uncertainty_budget=_make_uncertainty_budget(),
            year1=exc.year1,
            lifetime_total_p50_mwh=exc.lifetime_total_p50_mwh,
            lifetime_total_p75_mwh=exc.lifetime_total_p75_mwh,
            lifetime_total_p90_mwh=exc.lifetime_total_p90_mwh,
            lifetime_total_p99_mwh=exc.lifetime_total_p99_mwh,
            annual_series=bad_series,
        )


@pytest.mark.rf("RF-031")
@pytest.mark.rf("RF-034")
@pytest.mark.rf("RF-035")
def test_rf031_rf034_rf035_b1_rejection_and_phase3_summary_contracts() -> None:
    """Valida rechazo estricto de B1 en ScenarioSimulationSummary, Phase3AnalyticsIntermediate y Phase3Summary."""
    b2_fixed = _make_scenario_summary("B2_FIXED")
    b2_tracker = _make_scenario_summary("B2_TRACKER")
    assert b2_fixed.layout_id == "B2_FIXED"
    assert b2_tracker.layout_id == "B2_TRACKER"

    # Rechazo de B1 en ScenarioSimulationSummary
    for bad_lid in ("B1_FIXED", "B1_TRACKER"):
        with pytest.raises(ValidationError):
            _make_scenario_summary(bad_lid)
    with pytest.raises(ValidationError):
        _make_scenario_summary("B2_FIXED", envelope_scenario="B1")

    # Rechazo de B1 en PvgisCrossValidationItem, FixedVsTrackerComparison y Gate3Assessment
    with pytest.raises(ValidationError):
        _make_cross_val_item("B1_FIXED")
    with pytest.raises(ValidationError):
        _make_comparison(recommended_technical_layout_id="B1_TRACKER")
    with pytest.raises(ValidationError):
        _make_gate3(recommended_technical_option="B1_FIXED")

    # Gate3Assessment exige exactamente 5 criterios
    with pytest.raises(ValidationError):
        _make_gate3(criteria=_make_gate3().criteria[:4])

    # Phase3AnalyticsIntermediate exige ambos B2_FIXED y B2_TRACKER
    analytics = Phase3AnalyticsIntermediate(
        meteo_inputs=_make_meteo_summary(),
        scenarios=[b2_fixed, b2_tracker],
        comparison=_make_comparison(),
    )
    assert {s.layout_id for s in analytics.scenarios} == {"B2_FIXED", "B2_TRACKER"}

    with pytest.raises(ValidationError, match="B2_FIXED y B2_TRACKER"):
        Phase3AnalyticsIntermediate(
            meteo_inputs=_make_meteo_summary(),
            scenarios=[b2_fixed, b2_fixed],
            comparison=_make_comparison(),
        )

    # Phase3Summary completo y válido
    figures = [
        "reports/figures/03_produccion_mensual_b2.png",
        "reports/figures/03_perfil_diario_solsticios_clipping.png",
        "reports/figures/03_waterfall_perdidas_b2.png",
        "reports/figures/03_curva_excedencia_p50_p90.png",
    ]
    summary_payload: dict[str, Any] = {
        "cadastral_reference_20": "12114A002001050000QP",
        "pvlib_version": "0.16.1",
        "evaluated_layout_ids": ["B2_FIXED", "B2_TRACKER"],
        "discarded_layout_ids": ["B1_FIXED", "B1_TRACKER"],
        "discarded_scenarios_note": "Escenario B1 descartado por decisión expresa del usuario.",
        "meteo_inputs": _make_meteo_summary(),
        "engineering_assumptions": _make_assumptions(15),
        "scenarios": [b2_fixed, b2_tracker],
        "comparison": _make_comparison(),
        "pvgis_cross_validation": [_make_cross_val_item("B2_FIXED"), _make_cross_val_item("B2_TRACKER")],
        "gate3": _make_gate3(),
        "inputs_manifest_path": "data/processed/phase3_inputs_manifest.json",
        "figure_paths": figures,
        "didactic_report_md_path": "reports/03_informe_fase3.md",
    }
    summary = Phase3Summary(**summary_payload)
    assert summary.phase == "SPEC-03-simulacion-pvlib"
    assert set(summary.evaluated_layout_ids) == {"B2_FIXED", "B2_TRACKER"}
    assert set(summary.discarded_layout_ids) == {"B1_FIXED", "B1_TRACKER"}

    # Rechazo de B1 en evaluated_layout_ids
    with pytest.raises(ValidationError, match="B2_FIXED y B2_TRACKER"):
        Phase3Summary(**{**summary_payload, "evaluated_layout_ids": ["B1_FIXED", "B2_TRACKER"]})

    # Rechazo si discarded_layout_ids != {"B1_FIXED", "B1_TRACKER"}
    with pytest.raises(ValidationError, match="discarded_layout_ids"):
        Phase3Summary(**{**summary_payload, "discarded_layout_ids": ["B1_FIXED", "B2_FIXED"]})

    # Rechazo si scenarios no contiene ambos B2_FIXED y B2_TRACKER
    with pytest.raises(ValidationError, match="scenarios"):
        Phase3Summary(**{**summary_payload, "scenarios": [b2_fixed, b2_fixed]})

    # Rechazo si engineering_assumptions < 15 o figure_paths != 4
    with pytest.raises(ValidationError):
        Phase3Summary(**{**summary_payload, "engineering_assumptions": _make_assumptions(14)})
    with pytest.raises(ValidationError):
        Phase3Summary(**{**summary_payload, "figure_paths": figures[:3]})
