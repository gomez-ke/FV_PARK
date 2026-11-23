"""Tests TDD (100 % offline) para T4.2: Carga, validación de entradas financieras y supuestos de mercado (RF-040)."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest
import yaml

from fv_dani.finance.inputs_loader import (
    Phase4LoadedInputs,
    build_market_assumptions_registry,
    extract_bankable_energy_series,
    load_phase4_inputs,
    validate_financial_config,
)
from fv_dani.schemas import (
    ExceedanceLevel,
    MarketAssumptionRecord,
    Phase0Summary,
    Phase2Summary,
    Phase3Summary,
    Phase4VerifiedInputsSummary,
)


REPO_ROOT = Path(__file__).resolve().parent.parent


def _load_real_financial_yaml() -> tuple[dict[str, Any], dict[str, Any]]:
    params = yaml.safe_load((REPO_ROOT / "config" / "project_params.yaml").read_text(encoding="utf-8"))
    return copy.deepcopy(params["financial_defaults"]), copy.deepcopy(params["financial_phase4"])


def _make_mock_phase3_scenario(
    layout_id: str = "B2_TRACKER",
    p50_values: list[float] | None = None,
    p90_ratio: float = 0.945,
    lifetime_total_p50_override: float | None = None,
    lifetime_total_p90_override: float | None = None,
) -> Any:
    """Construye un objeto duck-typed de escenario Fase 3 para pruebas unitarias de casos límite."""
    if p50_values is None:
        p50_values = [400.0 * (0.9955**i) for i in range(30)]
    annual_series = [SimpleNamespace(year=i + 1, p50_mwh=val) for i, val in enumerate(p50_values)]
    total_p50 = (
        float(sum(p50_values)) if lifetime_total_p50_override is None else lifetime_total_p50_override
    )
    total_p90 = (
        total_p50 * p90_ratio if lifetime_total_p90_override is None else lifetime_total_p90_override
    )
    exceedance = SimpleNamespace(
        lifetime_years=len(p50_values),
        lifetime_total_p50_mwh=total_p50,
        lifetime_total_p90_mwh=total_p90,
        annual_series=annual_series,
    )
    return SimpleNamespace(layout_id=layout_id, exceedance=exceedance)


# ---------------------------------------------------------------------------
# Tests unitarios: extract_bankable_energy_series (RF-040)
# ---------------------------------------------------------------------------


@pytest.mark.rf("RF-040")
@pytest.mark.parametrize("bad_layout_id", ["B1_FIXED", "B1_TRACKER", "B1_ANY", "UNKNOWN_LAYOUT"])
def test_extract_bankable_energy_series_rejects_b1_and_invalid_layouts(bad_layout_id: str) -> None:
    """Rechaza explícitamente escenarios descartados B1 o layouts no aprobados."""
    scenario = _make_mock_phase3_scenario(layout_id=bad_layout_id)
    with pytest.raises(ValueError, match="B1|aprobado|layout_id"):
        extract_bankable_energy_series(scenario, lifetime_years=30)


@pytest.mark.rf("RF-040")
@pytest.mark.parametrize("series_len", [0, 1, 29, 31])
def test_extract_bankable_energy_series_rejects_wrong_length(series_len: int) -> None:
    """Rechaza series anuales con longitud distinta de lifetime_years (30)."""
    scenario = _make_mock_phase3_scenario(p50_values=[350.0] * series_len)
    with pytest.raises(ValueError, match="longitud|30"):
        extract_bankable_energy_series(scenario, lifetime_years=30)


@pytest.mark.rf("RF-040")
@pytest.mark.parametrize("bad_lifetime", [0, -10, True])
def test_extract_bankable_energy_series_rejects_invalid_lifetime(bad_lifetime: Any) -> None:
    """Rechaza lifetime_years no positivo o booleano."""
    scenario = _make_mock_phase3_scenario()
    with pytest.raises(ValueError):
        extract_bankable_energy_series(scenario, lifetime_years=bad_lifetime)


@pytest.mark.rf("RF-040")
@pytest.mark.parametrize("bad_val", [float("nan"), float("inf"), float("-inf"), -0.01, -50.0])
def test_extract_bankable_energy_series_rejects_nan_inf_or_negative(bad_val: float) -> None:
    """Rechaza valores NaN, infinitos o energías negativas en la serie anual P50."""
    vals = [350.0] * 30
    vals[14] = bad_val
    scenario = _make_mock_phase3_scenario(
        p50_values=vals,
        lifetime_total_p50_override=10500.0,
        lifetime_total_p90_override=9900.0,
    )
    with pytest.raises(ValueError):
        extract_bankable_energy_series(scenario, lifetime_years=30)


@pytest.mark.rf("RF-040")
def test_extract_bankable_energy_series_rejects_corrupt_lifetime_totals() -> None:
    """Rechaza descuadre entre suma anual P50 y lifetime_total_p50_mwh, o P90 > P50 o NaN."""
    # Descuadre de suma P50
    sc_mismatch = _make_mock_phase3_scenario(lifetime_total_p50_override=5000.0)
    with pytest.raises(ValueError):
        extract_bankable_energy_series(sc_mismatch, lifetime_years=30)

    # P90 > P50 físicamente imposible
    sc_p90_gt_p50 = _make_mock_phase3_scenario(p90_ratio=1.05)
    with pytest.raises(ValueError):
        extract_bankable_energy_series(sc_p90_gt_p50, lifetime_years=30)

    # lifetime_total_p90_mwh negativo o NaN
    sc_p90_neg = _make_mock_phase3_scenario(lifetime_total_p90_override=-10.0)
    with pytest.raises(ValueError):
        extract_bankable_energy_series(sc_p90_neg, lifetime_years=30)

    sc_p90_nan = _make_mock_phase3_scenario(lifetime_total_p90_override=float("nan"))
    with pytest.raises(ValueError):
        extract_bankable_energy_series(sc_p90_nan, lifetime_years=30)


@pytest.mark.rf("RF-040")
def test_extract_bankable_energy_series_exact_sums_and_zero_energy_edge_case() -> None:
    """Comprueba suma exacta P50 y P90 escalada bancaria, y caso límite de energía nula."""
    scenario = _make_mock_phase3_scenario(layout_id="B2_FIXED", p90_ratio=0.9453744)
    p50_series, p90_series = extract_bankable_energy_series(scenario, lifetime_years=30)

    assert isinstance(p50_series, np.ndarray)
    assert isinstance(p90_series, np.ndarray)
    assert p50_series.dtype == np.float64
    assert p90_series.dtype == np.float64
    assert p50_series.shape == (30,)
    assert p90_series.shape == (30,)
    assert float(np.sum(p50_series)) == pytest.approx(scenario.exceedance.lifetime_total_p50_mwh, rel=1e-12)
    assert float(np.sum(p90_series)) == pytest.approx(scenario.exceedance.lifetime_total_p90_mwh, rel=1e-12)
    assert np.allclose(p90_series / p50_series, 0.9453744, rtol=1e-12)

    # Caso límite: energía nula en todos los años -> no ZeroDivisionError
    zero_scenario = _make_mock_phase3_scenario(
        layout_id="B2_TRACKER",
        p50_values=[0.0] * 30,
        lifetime_total_p50_override=0.0,
        lifetime_total_p90_override=0.0,
    )
    z_p50, z_p90 = extract_bankable_energy_series(zero_scenario, lifetime_years=30)
    assert np.all(z_p50 == 0.0)
    assert np.all(z_p90 == 0.0)


# ---------------------------------------------------------------------------
# Tests unitarios: validate_financial_config (RF-040)
# ---------------------------------------------------------------------------


@pytest.mark.rf("RF-040")
def test_validate_financial_config_accepts_real_yaml_and_zero_dispersion() -> None:
    """La configuración real del YAML y el caso límite de dispersión nula pasan validación."""
    fin_defaults, fin_phase4 = _load_real_financial_yaml()
    validate_financial_config(fin_defaults, fin_phase4)

    # Caso límite: WACC == 0, inflación == 0, dispersión Monte Carlo nula (min == mode == max)
    fin_defaults["wacc_nominal"] = 0.0
    fin_phase4["opex"]["inflation_pct"] = 0.0
    fin_phase4["monte_carlo"]["price_sigma_pct"] = 0.0
    fin_phase4["monte_carlo"]["capex_min_mult"] = 1.0
    fin_phase4["monte_carlo"]["capex_mode_mult"] = 1.0
    fin_phase4["monte_carlo"]["capex_max_mult"] = 1.0
    fin_phase4["monte_carlo"]["opex_min_mult"] = 1.0
    fin_phase4["monte_carlo"]["opex_mode_mult"] = 1.0
    fin_phase4["monte_carlo"]["opex_max_mult"] = 1.0
    validate_financial_config(fin_defaults, fin_phase4)


@pytest.mark.rf("RF-040")
@pytest.mark.parametrize(
    "bad_layouts",
    [
        ["B1_FIXED", "B2_TRACKER"],
        ["B2_FIXED", "B1_TRACKER"],
        ["B1"],
        ["B2_FIXED"],
        [],
    ],
)
def test_validate_financial_config_rejects_b1_or_incomplete_layouts(bad_layouts: list[str]) -> None:
    """Rechaza B1 o listas incompletas en allowed_layout_ids."""
    fin_defaults, fin_phase4 = _load_real_financial_yaml()
    fin_phase4["allowed_layout_ids"] = bad_layouts
    with pytest.raises(ValueError):
        validate_financial_config(fin_defaults, fin_phase4)


@pytest.mark.rf("RF-040")
def test_validate_financial_config_rejects_invalid_rates_years_and_ratios() -> None:
    """Rechaza WACC negativo, impuestos fuera de [0, 1], self_consumption_ratio inválido y año reposición."""
    # wacc_nominal < 0
    fd, f4 = _load_real_financial_yaml()
    fd["wacc_nominal"] = -0.01
    with pytest.raises(ValueError, match="wacc_nominal"):
        validate_financial_config(fd, f4)

    # ivpee_tax_rate fuera de [0, 1]
    for bad in (-0.01, 1.01, float("nan")):
        fd, f4 = _load_real_financial_yaml()
        fd["ivpee_tax_rate"] = bad
        with pytest.raises(ValueError):
            validate_financial_config(fd, f4)

    # corporate_tax_rate fuera de [0, 1]
    for bad in (-0.05, 1.25):
        fd, f4 = _load_real_financial_yaml()
        fd["corporate_tax_rate"] = bad
        with pytest.raises(ValueError):
            validate_financial_config(fd, f4)

    # icio_tax_rate e icio_pem_eligible_share fuera de [0, 1]
    for key in ("icio_tax_rate", "icio_pem_eligible_share"):
        for bad in (-0.01, 1.05):
            fd, f4 = _load_real_financial_yaml()
            f4["capex"][key] = bad
            with pytest.raises(ValueError):
                validate_financial_config(fd, f4)

    # self_consumption_ratio fuera de [0, 1]
    for bad in (-0.1, 1.05):
        fd, f4 = _load_real_financial_yaml()
        f4["prices"]["self_consumption_ratio"] = bad
        with pytest.raises(ValueError, match="self_consumption_ratio"):
            validate_financial_config(fd, f4)

    # inverter_replacement_year fuera de [1, lifetime_years]
    for bad_yr in (0, 31, 45):
        fd, f4 = _load_real_financial_yaml()
        f4["capex"]["inverter_replacement_year"] = bad_yr
        with pytest.raises(ValueError, match="inverter_replacement_year"):
            validate_financial_config(fd, f4)

    # depreciation_years < 1 y lifetime_years < 1
    fd, f4 = _load_real_financial_yaml()
    f4["tax"]["depreciation_years"] = 0
    with pytest.raises(ValueError):
        validate_financial_config(fd, f4)

    fd, f4 = _load_real_financial_yaml()
    fd["lifetime_years"] = 0
    with pytest.raises(ValueError):
        validate_financial_config(fd, f4)


@pytest.mark.rf("RF-040")
@pytest.mark.parametrize(
    ("section", "key"),
    [
        ("capex", "modules_eur_per_kwp"),
        ("capex", "mt_line_eur_per_m"),
        ("capex", "csm_metering_center_eur"),
        ("capex", "self_consumption_connection_eur"),
        ("capex", "inverter_replacement_eur_per_kwp"),
        ("opex", "om_fixed_eur_per_kwp_yr"),
        ("opex", "om_tracker_eur_per_kwp_yr"),
        ("opex", "land_lease_min_eur_yr"),
        ("opex", "ibi_bice_eur_per_kwp_yr"),
        ("prices", "ppa_price_eur_per_mwh"),
        ("prices", "merchant_price_eur_per_mwh"),
        ("prices", "self_consumption_tariff_eur_per_mwh"),
        ("prices", "self_consumption_surplus_eur_per_mwh"),
    ],
)
def test_validate_financial_config_rejects_negative_costs(section: str, key: str) -> None:
    """Rechaza cualquier coste unitario o precio negativo."""
    fd, f4 = _load_real_financial_yaml()
    f4[section][key] = -1.0
    with pytest.raises(ValueError):
        validate_financial_config(fd, f4)


@pytest.mark.rf("RF-040")
@pytest.mark.parametrize(
    ("prefix", "vals"),
    [
        ("capex", (1.10, 1.00, 1.20)),  # min > mode
        ("capex", (0.90, 1.25, 1.20)),  # mode > max
        ("capex", (0.00, 1.00, 1.20)),  # min <= 0
        ("opex", (1.05, 1.00, 1.15)),   # min > mode
        ("opex", (0.90, 1.20, 1.15)),   # mode > max
        ("opex", (-0.10, 1.00, 1.15)),  # min <= 0
    ],
)
def test_validate_financial_config_rejects_invalid_triangular_bounds(
    prefix: str, vals: tuple[float, float, float]
) -> None:
    """Rechaza cotas triangulares invertidas o no positivas en Monte Carlo."""
    fd, f4 = _load_real_financial_yaml()
    f4["monte_carlo"][f"{prefix}_min_mult"] = vals[0]
    f4["monte_carlo"][f"{prefix}_mode_mult"] = vals[1]
    f4["monte_carlo"][f"{prefix}_max_mult"] = vals[2]
    with pytest.raises(ValueError):
        validate_financial_config(fd, f4)


# ---------------------------------------------------------------------------
# Tests unitarios: build_market_assumptions_registry (RF-040)
# ---------------------------------------------------------------------------


@pytest.mark.rf("RF-040")
def test_build_market_assumptions_registry_exact_40_records() -> None:
    """Extrae exactamente 40 supuestos assumption_market_benchmark excluyendo normativa estatal y flags."""
    fin_defaults, fin_phase4 = _load_real_financial_yaml()
    records = build_market_assumptions_registry(fin_defaults, fin_phase4)

    assert len(records) == 40
    assert all(isinstance(r, MarketAssumptionRecord) for r in records)
    assert all(r.classification == "assumption_market_benchmark" for r in records)
    assert all(len(r.label.strip()) > 0 for r in records)
    assert all(len(r.unit.strip()) > 0 for r in records)
    assert all(len(r.rationale.strip()) > 0 for r in records)

    # Claves únicas
    keys = [r.parameter_key for r in records]
    assert len(set(keys)) == 40

    # Conteo exacto por bloque: 1 + 15 + 9 + 1 + 7 + 7 = 40
    section_counts: dict[str, int] = {}
    for r in records:
        section_counts[r.yaml_section] = section_counts.get(r.yaml_section, 0) + 1

    assert section_counts == {
        "financial_defaults": 1,
        "financial_phase4.capex": 15,
        "financial_phase4.opex": 9,
        "financial_phase4.tax": 1,
        "financial_phase4.prices": 7,
        "financial_phase4.monte_carlo": 7,
    }

    # Verificación explícita de claves incluidas críticas
    by_key = {r.parameter_key: r for r in records}
    assert by_key["financial_defaults.wacc_nominal"].value == pytest.approx(0.075)
    assert by_key["financial_phase4.capex.mt_line_eur_per_m"].value == pytest.approx(55.0)
    assert by_key["financial_phase4.capex.icio_tax_rate"].value == pytest.approx(0.04)
    assert by_key["financial_phase4.opex.land_lease_min_eur_yr"].value == pytest.approx(0.0)
    assert by_key["financial_phase4.tax.depreciation_years"].value == pytest.approx(20.0)
    assert by_key["financial_phase4.prices.ppa_price_eur_per_mwh"].value == pytest.approx(48.0)
    assert by_key["financial_phase4.prices.self_consumption_ratio"].value == pytest.approx(0.85)
    assert by_key["financial_phase4.monte_carlo.price_sigma_pct"].value == pytest.approx(15.0)
    assert by_key["financial_phase4.monte_carlo.opex_max_mult"].value == pytest.approx(1.15)

    # Exclusión obligatoria de normativa fiscal estatal vigente, interruptor booleano y control numérico
    excluded_substrings = (
        "ivpee_tax_rate",
        "corporate_tax_rate",
        "bin_offset_limit_pct",
        "bin_min_offset_eur",
        "apply_ivpee_on_surplus",
        "n_iterations",
        "seed",
    )
    for forbidden in excluded_substrings:
        assert all(forbidden not in k for k in keys), f"Parámetro no-mercado filtrado indebidamente: {forbidden}"


# ---------------------------------------------------------------------------
# Tests de integración 100 % offline sobre datos reales de Torás (RF-040)
# ---------------------------------------------------------------------------


@pytest.mark.rf("RF-040")
def test_load_phase4_inputs_real_toras_data_offline() -> None:
    """Valida carga offline completa sobre phase0/phase2/phase3_summary.json y YAML reales de Torás."""
    loaded = load_phase4_inputs(REPO_ROOT)

    assert isinstance(loaded, Phase4LoadedInputs)
    assert isinstance(loaded.phase0_summary, Phase0Summary)
    assert isinstance(loaded.phase2_summary, Phase2Summary)
    assert isinstance(loaded.phase3_summary, Phase3Summary)
    assert isinstance(loaded.verified_inputs, Phase4VerifiedInputsSummary)

    vi = loaded.verified_inputs
    assert vi.cadastral_reference_20 == "12114A002001050000QP"
    assert vi.municipality_name == "TORAS"
    assert vi.province_name == "CASTELLÓN"
    assert vi.autonomous_community == "Comunitat Valenciana"
    assert vi.parcel_area_ha == pytest.approx(0.6855, abs=1e-6)
    assert vi.evacuation_mt_length_m == pytest.approx(3004.087, abs=1e-4)
    assert vi.evacuation_mt_target == "Línea MT OSM way/362296924"
    assert vi.evacuation_mt_crossed_layers_count == 14

    # Parámetros base de financial_defaults intactos
    assert vi.lifetime_years == 30
    assert vi.wacc_nominal_pct == pytest.approx(7.5, abs=1e-9)
    assert vi.ppa_duration_years == 10
    assert vi.ivpee_tax_rate_pct == pytest.approx(7.0, abs=1e-9)
    assert vi.corporate_tax_rate_pct == pytest.approx(25.0, abs=1e-9)

    # B2_FIXED
    assert vi.b2_fixed_power_kwp == pytest.approx(203.0, abs=1e-6)
    assert vi.b2_fixed_power_kwac == pytest.approx(169.1667, abs=1e-3)
    assert vi.b2_fixed_year1_p50_mwh == pytest.approx(352.49, abs=0.01)
    assert vi.b2_fixed_year1_p90_mwh == pytest.approx(327.72, abs=0.01)
    assert vi.b2_fixed_lifetime_p50_mwh == pytest.approx(9912.72, abs=0.01)
    assert vi.b2_fixed_lifetime_p90_mwh == pytest.approx(9371.23, abs=0.01)
    assert vi.b2_fixed_sigma_lifetime_pct == pytest.approx(4.26, abs=0.01)

    # B2_TRACKER
    assert vi.b2_tracker_power_kwp == pytest.approx(211.12, abs=1e-6)
    assert vi.b2_tracker_power_kwac == pytest.approx(175.9333, abs=1e-3)
    assert vi.b2_tracker_year1_p50_mwh == pytest.approx(412.03, abs=0.01)
    assert vi.b2_tracker_year1_p90_mwh == pytest.approx(382.60, abs=0.01)
    assert vi.b2_tracker_lifetime_p50_mwh == pytest.approx(11587.26, abs=0.01)
    assert vi.b2_tracker_lifetime_p90_mwh == pytest.approx(10953.72, abs=0.01)
    assert vi.b2_tracker_sigma_lifetime_pct == pytest.approx(4.27, abs=0.01)

    # Solo escenarios B2 presentes (ningún B1)
    assert set(loaded.scenarios_phase3_by_layout.keys()) == {"B2_FIXED", "B2_TRACKER"}
    assert set(loaded.energy_series_by_layout.keys()) == {"B2_FIXED", "B2_TRACKER"}

    for lid, expected_p50, expected_p90 in (
        ("B2_FIXED", vi.b2_fixed_lifetime_p50_mwh, vi.b2_fixed_lifetime_p90_mwh),
        ("B2_TRACKER", vi.b2_tracker_lifetime_p50_mwh, vi.b2_tracker_lifetime_p90_mwh),
    ):
        series_map = loaded.energy_series_by_layout[lid]
        p50 = series_map[ExceedanceLevel.P50]
        p90 = series_map[ExceedanceLevel.P90]
        assert p50.shape == (30,)
        assert p90.shape == (30,)
        assert np.all(np.isfinite(p50)) and np.all(p50 > 0.0)
        assert np.all(np.isfinite(p90)) and np.all(p90 > 0.0)
        assert float(np.sum(p50)) == pytest.approx(expected_p50, rel=1e-12)
        assert float(np.sum(p90)) == pytest.approx(expected_p90, rel=1e-12)
        assert np.all(p90 < p50)

    # Registro completo de 40 supuestos de mercado
    assert len(loaded.market_assumptions) == 40
    assert all(r.classification == "assumption_market_benchmark" for r in loaded.market_assumptions)


@pytest.mark.rf("RF-040")
def test_load_phase4_inputs_rejects_missing_artifact_and_cadastral_mismatch(tmp_path: Path) -> None:
    """Falla explícitamente si falta algún artefacto de Fases 0–3 o si hay descuadre de referencia catastral."""
    with pytest.raises(FileNotFoundError):
        load_phase4_inputs(tmp_path)

    # Copiamos los artefactos reales a tmp_path y alteramos la referencia catastral en phase3_summary.json
    (tmp_path / "config").mkdir(parents=True)
    (tmp_path / "data" / "processed").mkdir(parents=True)
    for rel in (
        "config/project_params.yaml",
        "data/processed/phase0_summary.json",
        "data/processed/phase2_summary.json",
        "data/processed/phase3_summary.json",
    ):
        (tmp_path / rel).write_text((REPO_ROOT / rel).read_text(encoding="utf-8"), encoding="utf-8")

    p3_path = tmp_path / "data/processed/phase3_summary.json"
    p3_data = json.loads(p3_path.read_text(encoding="utf-8"))
    p3_data["cadastral_reference_20"] = "99999A999009990000ZZ"
    p3_path.write_text(json.dumps(p3_data), encoding="utf-8")

    with pytest.raises(ValueError, match="referencia catastral|cadastral"):
        load_phase4_inputs(tmp_path)
