"""Tests TDD (100 % offline) para T3.4 / RF-033: Análisis probabilístico P50/P75/P90/P99 y RSS a 30 años."""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import pytest
from scipy.stats import norm
import yaml

from fv_dani.schemas import Phase3AnalyticsIntermediate, PvgisSolarResourceResult
from fv_dani.simulation.loss_analysis import run_phase3_analytics
from fv_dani.simulation.uncertainty import compute_exceedance_analysis


REPO_ROOT = Path(__file__).resolve().parent.parent


def _load_uncertainty_cfg() -> dict[str, float]:
    params = yaml.safe_load((REPO_ROOT / "config" / "project_params.yaml").read_text(encoding="utf-8"))
    return {k: float(v) for k, v in params["simulation_phase3"]["uncertainty_pct"].items()}


# ---------------------------------------------------------------------------
# 1. Combinación RSS, scipy.stats.norm.ppf, Año 1 vs. serie y 1/sqrt(N)
# ---------------------------------------------------------------------------


@pytest.mark.rf("RF-033")
def test_compute_exceedance_analysis_rss_norm_ppf_and_lifetime_sqrt_n_reduction() -> None:
    """Verifica fórmulas RSS exactas, cuantiles norm.ppf, orden estricto P99<P90<P75<P50 y reducción 1/sqrt(N)."""
    unc_cfg = _load_uncertainty_cfg()
    annual_p50_mwh = 345.6789
    power_kwp = 203.0
    sigma_inter = 3.543391523754559
    sigma_dni = 5.319781133695336
    lifetime_years = 30
    deg_pct = 0.45

    res = compute_exceedance_analysis(
        annual_p50_mwh=annual_p50_mwh,
        power_kwp=power_kwp,
        sigma_interannual_pct=sigma_inter,
        interannual_source_variable="GII_design",
        interannual_proxy_note="Serie oficial MRcalc GII_design (28° Sur, 2005-2023).",
        sigma_dni_reference_pct=sigma_dni,
        uncertainty_cfg=unc_cfg,
        lifetime_years=lifetime_years,
        annual_degradation_pct=deg_pct,
    )

    s_sat = unc_cfg["sigma_satellite_data_pct"]
    s_trans = unc_cfg["sigma_transposition_pct"]
    s_pv = unc_cfg["sigma_pv_model_pct"]
    s_soil = unc_cfg["sigma_soiling_availability_pct"]
    s_deg = unc_cfg["sigma_degradation_pct"]

    expected_sigma_y1 = math.sqrt(sigma_inter**2 + s_sat**2 + s_trans**2 + s_pv**2 + s_soil**2)
    expected_sigma_life = math.sqrt(
        (sigma_inter**2) / lifetime_years + s_sat**2 + s_trans**2 + s_pv**2 + s_soil**2 + s_deg**2
    )

    budget = res.uncertainty_budget
    assert budget.interannual_source_variable == "GII_design"
    assert budget.sigma_interannual_pct == pytest.approx(sigma_inter, rel=1e-12)
    assert budget.sigma_dni_reference_pct == pytest.approx(sigma_dni, rel=1e-12)
    assert budget.sigma_total_year1_pct == pytest.approx(expected_sigma_y1, rel=1e-12)
    assert budget.sigma_lifetime_avg_pct == pytest.approx(expected_sigma_life, rel=1e-12)
    assert budget.sigma_lifetime_avg_pct < budget.sigma_total_year1_pct

    # Cuantiles exactos scipy.stats.norm.ppf en Año 1
    z75 = float(norm.ppf(1.0 - 0.75))
    z90 = float(norm.ppf(1.0 - 0.90))
    z99 = float(norm.ppf(1.0 - 0.99))

    y1 = res.year1
    assert y1.sigma_applied_pct == pytest.approx(expected_sigma_y1, rel=1e-12)
    assert y1.p50_mwh == pytest.approx(annual_p50_mwh, rel=1e-12)
    assert y1.p75_mwh == pytest.approx(annual_p50_mwh * (1.0 + z75 * expected_sigma_y1 / 100.0), rel=1e-12)
    assert y1.p90_mwh == pytest.approx(annual_p50_mwh * (1.0 + z90 * expected_sigma_y1 / 100.0), rel=1e-12)
    assert y1.p99_mwh == pytest.approx(annual_p50_mwh * (1.0 + z99 * expected_sigma_y1 / 100.0), rel=1e-12)
    assert 0.0 <= y1.p99_mwh < y1.p90_mwh < y1.p75_mwh < y1.p50_mwh
    assert y1.p90_to_p50_ratio == pytest.approx(y1.p90_mwh / y1.p50_mwh, rel=1e-12)
    assert y1.p50_specific_yield_kwh_kwp == pytest.approx((y1.p50_mwh * 1000.0) / power_kwp, rel=1e-12)
    assert y1.p90_specific_yield_kwh_kwp == pytest.approx((y1.p90_mwh * 1000.0) / power_kwp, rel=1e-12)

    # Coincidencia exacta Año 1 vs. annual_series[0] y evolución de sigma_y en los 30 años
    assert len(res.annual_series) == 30
    first = res.annual_series[0]
    assert first.year == 1
    assert first.degradation_factor == pytest.approx(1.0, abs=1e-12)
    assert first.sigma_year_pct == pytest.approx(y1.sigma_applied_pct, rel=1e-12)
    assert first.p50_mwh == pytest.approx(y1.p50_mwh, rel=1e-12)
    assert first.p75_mwh == pytest.approx(y1.p75_mwh, rel=1e-12)
    assert first.p90_mwh == pytest.approx(y1.p90_mwh, rel=1e-12)
    assert first.p99_mwh == pytest.approx(y1.p99_mwh, rel=1e-12)

    for entry in res.annual_series:
        expected_sy = math.sqrt(expected_sigma_y1**2 + (s_deg * (entry.year - 1) / (lifetime_years - 1)) ** 2)
        assert entry.sigma_year_pct == pytest.approx(expected_sy, rel=1e-12)
        assert 0.0 <= entry.p99_mwh < entry.p90_mwh < entry.p75_mwh < entry.p50_mwh

    # Acumulado bancable 30 años calculado sobre lifetime_total_p50_mwh con sigma_lifetime_avg_pct (NO suma de P90s)
    expected_life_p50 = sum(e.p50_mwh for e in res.annual_series)
    assert res.lifetime_total_p50_mwh == pytest.approx(expected_life_p50, rel=1e-12)
    assert res.lifetime_total_p75_mwh == pytest.approx(
        expected_life_p50 * (1.0 + z75 * expected_sigma_life / 100.0), rel=1e-12
    )
    assert res.lifetime_total_p90_mwh == pytest.approx(
        expected_life_p50 * (1.0 + z90 * expected_sigma_life / 100.0), rel=1e-12
    )
    assert res.lifetime_total_p99_mwh == pytest.approx(
        expected_life_p50 * (1.0 + z99 * expected_sigma_life / 100.0), rel=1e-12
    )
    assert 0.0 <= res.lifetime_total_p99_mwh < res.lifetime_total_p90_mwh < res.lifetime_total_p75_mwh < res.lifetime_total_p50_mwh

    naive_sum_p90 = sum(e.p90_mwh for e in res.annual_series)
    assert res.lifetime_total_p90_mwh > naive_sum_p90


# ---------------------------------------------------------------------------
# 2. Casos límite: sigma == 0, sigma < 0, sigma extrema (>= 149 %) y ceros
# ---------------------------------------------------------------------------


@pytest.mark.rf("RF-033")
def test_compute_exceedance_analysis_zero_sigma_exact_equality() -> None:
    """Cuando todas las incertidumbres son 0.0 %, P99 == P90 == P75 == P50 en Año 1, serie y acumulado."""
    zero_cfg = {
        "sigma_satellite_data_pct": 0.0,
        "sigma_transposition_pct": 0.0,
        "sigma_pv_model_pct": 0.0,
        "sigma_soiling_availability_pct": 0.0,
        "sigma_degradation_pct": 0.0,
    }
    res = compute_exceedance_analysis(
        annual_p50_mwh=320.0,
        power_kwp=200.0,
        sigma_interannual_pct=0.0,
        interannual_source_variable="GII_design",
        interannual_proxy_note="Test determinista sin incertidumbre.",
        sigma_dni_reference_pct=0.0,
        uncertainty_cfg=zero_cfg,
        lifetime_years=30,
        annual_degradation_pct=0.45,
    )

    assert res.uncertainty_budget.sigma_total_year1_pct == 0.0
    assert res.uncertainty_budget.sigma_lifetime_avg_pct == 0.0
    assert res.year1.p99_mwh == res.year1.p90_mwh == res.year1.p75_mwh == res.year1.p50_mwh == pytest.approx(320.0)
    assert res.year1.p90_to_p50_ratio == pytest.approx(1.0, abs=1e-12)
    assert (
        res.lifetime_total_p99_mwh
        == res.lifetime_total_p90_mwh
        == res.lifetime_total_p75_mwh
        == res.lifetime_total_p50_mwh
    )


@pytest.mark.rf("RF-033")
@pytest.mark.parametrize(
    ("bad_field", "is_cfg"),
    [
        ("sigma_interannual_pct", False),
        ("sigma_dni_reference_pct", False),
        ("sigma_satellite_data_pct", True),
        ("sigma_transposition_pct", True),
        ("sigma_pv_model_pct", True),
        ("sigma_soiling_availability_pct", True),
        ("sigma_degradation_pct", True),
    ],
)
def test_compute_exceedance_analysis_rejects_negative_sigma(bad_field: str, is_cfg: bool) -> None:
    """Cualquier sigma < 0 debe rechazarse explícitamente con ValueError."""
    unc_cfg = _load_uncertainty_cfg()
    kwargs: dict[str, Any] = {
        "annual_p50_mwh": 340.0,
        "power_kwp": 203.0,
        "sigma_interannual_pct": 3.54,
        "interannual_source_variable": "GII_design",
        "interannual_proxy_note": "Test negativo.",
        "sigma_dni_reference_pct": 5.32,
        "uncertainty_cfg": unc_cfg,
        "lifetime_years": 30,
        "annual_degradation_pct": 0.45,
    }
    if is_cfg:
        unc_cfg[bad_field] = -0.1
    else:
        kwargs[bad_field] = -0.1

    with pytest.raises(ValueError):
        compute_exceedance_analysis(**kwargs)


@pytest.mark.rf("RF-033")
def test_compute_exceedance_analysis_extreme_sigma_clamps_to_zero_mwh() -> None:
    """Ante sigma extrema (60 % y >= 149 %), la cota física inferior garantiza 0.0 MWh sin valores negativos."""
    # Caso sigma = 60 % -> satura P99 en 0.0 manteniendo P90 > 0 y P75 > 0
    cfg_60 = {
        "sigma_satellite_data_pct": 60.0,
        "sigma_transposition_pct": 0.0,
        "sigma_pv_model_pct": 0.0,
        "sigma_soiling_availability_pct": 0.0,
        "sigma_degradation_pct": 0.0,
    }
    res_60 = compute_exceedance_analysis(
        annual_p50_mwh=100.0,
        power_kwp=100.0,
        sigma_interannual_pct=0.0,
        interannual_source_variable="GII_design",
        interannual_proxy_note="Test cola extrema 60 %.",
        sigma_dni_reference_pct=0.0,
        uncertainty_cfg=cfg_60,
        lifetime_years=10,
        annual_degradation_pct=0.0,
    )
    assert res_60.year1.p99_mwh == 0.0
    assert 0.0 == res_60.year1.p99_mwh < res_60.year1.p90_mwh < res_60.year1.p75_mwh < res_60.year1.p50_mwh
    assert res_60.lifetime_total_p99_mwh == 0.0

    # Caso sigma >= 149 % -> satura P75, P90 y P99 en 0.0 MWh cumpliendo validadores Pydantic
    cfg_150 = {
        "sigma_satellite_data_pct": 150.0,
        "sigma_transposition_pct": 0.0,
        "sigma_pv_model_pct": 0.0,
        "sigma_soiling_availability_pct": 0.0,
        "sigma_degradation_pct": 0.0,
    }
    res_150 = compute_exceedance_analysis(
        annual_p50_mwh=100.0,
        power_kwp=100.0,
        sigma_interannual_pct=0.0,
        interannual_source_variable="GII_design",
        interannual_proxy_note="Test cola extrema 150 %.",
        sigma_dni_reference_pct=0.0,
        uncertainty_cfg=cfg_150,
        lifetime_years=10,
        annual_degradation_pct=0.0,
    )
    assert res_150.year1.p75_mwh == 0.0
    assert res_150.year1.p90_mwh == 0.0
    assert res_150.year1.p99_mwh == 0.0
    assert res_150.year1.p90_to_p50_ratio == 0.0
    assert res_150.lifetime_total_p75_mwh == 0.0
    assert res_150.lifetime_total_p90_mwh == 0.0
    assert res_150.lifetime_total_p99_mwh == 0.0


@pytest.mark.rf("RF-033")
def test_compute_exceedance_analysis_zero_p50_and_zero_power_guards() -> None:
    """Verifica guardas limpias ante p50_mwh == 0.0, power_kwp == 0.0 y lifetime_years == 1."""
    unc_cfg = _load_uncertainty_cfg()

    res_zero_p50 = compute_exceedance_analysis(
        annual_p50_mwh=0.0,
        power_kwp=203.0,
        sigma_interannual_pct=3.54,
        interannual_source_variable="GII_design",
        interannual_proxy_note="Test energía nula.",
        sigma_dni_reference_pct=5.32,
        uncertainty_cfg=unc_cfg,
        lifetime_years=30,
        annual_degradation_pct=0.45,
    )
    assert res_zero_p50.year1.p50_mwh == 0.0
    assert res_zero_p50.year1.p75_mwh == 0.0
    assert res_zero_p50.year1.p90_mwh == 0.0
    assert res_zero_p50.year1.p99_mwh == 0.0
    assert res_zero_p50.year1.p90_to_p50_ratio == 0.0
    assert res_zero_p50.year1.p50_specific_yield_kwh_kwp == 0.0
    assert res_zero_p50.lifetime_total_p50_mwh == 0.0
    assert res_zero_p50.lifetime_total_p90_mwh == 0.0

    res_zero_kwp = compute_exceedance_analysis(
        annual_p50_mwh=120.0,
        power_kwp=0.0,
        sigma_interannual_pct=3.54,
        interannual_source_variable="GII_design",
        interannual_proxy_note="Test potencia nula.",
        sigma_dni_reference_pct=5.32,
        uncertainty_cfg=unc_cfg,
        lifetime_years=1,
        annual_degradation_pct=0.45,
    )
    assert res_zero_kwp.year1.p50_specific_yield_kwh_kwp == 0.0
    assert res_zero_kwp.year1.p75_specific_yield_kwh_kwp == 0.0
    assert res_zero_kwp.year1.p90_specific_yield_kwh_kwp == 0.0
    assert res_zero_kwp.year1.p99_specific_yield_kwh_kwp == 0.0
    assert 0.0 < res_zero_kwp.year1.p90_mwh < res_zero_kwp.year1.p50_mwh
    assert res_zero_kwp.year_final_retention_pct == pytest.approx(100.0, abs=1e-12)


# ---------------------------------------------------------------------------
# 3. Integración offline real con MRcalc de phase2_pvgis_resource.json
# ---------------------------------------------------------------------------


@pytest.mark.rf("RF-033")
def test_run_phase3_analytics_real_toras_mrcalc_exceedance_integration() -> None:
    """Valida el presupuesto de incertidumbre real con MRcalc (GII_design y proxy GII_opt) en Torás."""
    pvgis_path = REPO_ROOT / "data" / "processed" / "phase2_pvgis_resource.json"
    solar_resource = PvgisSolarResourceResult.model_validate(json.loads(pvgis_path.read_text(encoding="utf-8")))

    analytics = run_phase3_analytics(REPO_ROOT)
    out_path = REPO_ROOT / "data" / "processed" / "phase3_analytics_b2.json"
    reloaded = Phase3AnalyticsIntermediate.model_validate(json.loads(out_path.read_text(encoding="utf-8")))
    assert reloaded.model_dump() == analytics.model_dump()

    by_id = {sc.layout_id: sc for sc in reloaded.scenarios}

    # B2_FIXED usa mrcalc_gii_design.std_pct (3.54 %)
    fixed_budget = by_id["B2_FIXED"].exceedance.uncertainty_budget
    assert fixed_budget.interannual_source_variable == "GII_design"
    assert fixed_budget.sigma_interannual_pct == pytest.approx(solar_resource.mrcalc_gii_design.std_pct, rel=1e-9)
    assert fixed_budget.sigma_interannual_pct == pytest.approx(3.54, abs=0.02)
    assert fixed_budget.sigma_dni_reference_pct == pytest.approx(solar_resource.mrcalc_dni.std_pct, rel=1e-9)

    # B2_TRACKER usa mrcalc_gii_opt.std_pct (3.68 %) como proxy explícitamente documentado + DNI referencia
    tracker_budget = by_id["B2_TRACKER"].exceedance.uncertainty_budget
    assert tracker_budget.interannual_source_variable == "GII_opt"
    assert tracker_budget.sigma_interannual_pct == pytest.approx(solar_resource.mrcalc_gii_opt.std_pct, rel=1e-9)
    assert tracker_budget.sigma_interannual_pct == pytest.approx(3.68, abs=0.02)
    assert tracker_budget.sigma_dni_reference_pct == pytest.approx(solar_resource.mrcalc_dni.std_pct, rel=1e-9)
    assert "proxy" in tracker_budget.interannual_proxy_note.lower()

    for sc in reloaded.scenarios:
        exc = sc.exceedance
        assert exc.uncertainty_budget.sigma_lifetime_avg_pct < exc.uncertainty_budget.sigma_total_year1_pct
        assert 0.0 <= exc.year1.p99_mwh < exc.year1.p90_mwh < exc.year1.p75_mwh < exc.year1.p50_mwh
        assert 0.0 <= exc.lifetime_total_p99_mwh < exc.lifetime_total_p90_mwh < exc.lifetime_total_p75_mwh < exc.lifetime_total_p50_mwh
        assert exc.annual_series[0].p50_mwh == pytest.approx(exc.year1.p50_mwh, rel=1e-12)
        assert exc.annual_series[0].p90_mwh == pytest.approx(exc.year1.p90_mwh, rel=1e-12)
        assert exc.year1.p50_mwh == pytest.approx(sc.annual_energy_net_mwh, rel=1e-12)
