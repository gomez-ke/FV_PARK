"""Análisis de sensibilidad univariante Tornado (±20 %) y simulación de Monte Carlo determinista (RF-043).

Implementa dos herramientas complementarias de análisis de riesgo financiero sobre la configuración
técnica recomendada de Fase 3 (``B2_TRACKER``) tanto en el caso comercial base de venta a red
(``PPA_10Y_MERCHANT_20Y``) como en el escenario alternativo de sensibilidad (``AUTOCONSUMO_LOCAL``):

1. **Diagrama Tornado (±20 %):** Perturba aisladamente 6 palancas económicas clave (``plant_capex``,
   ``evacuation_capex``, ``electricity_price``, ``annual_energy``, ``opex`` y ``wacc``) y las ordena
   descendentemente por su impacto sobre el ``VAN`` (``swing_eur``).
2. **Simulación de Monte Carlo vectorizada y determinista (`N = 5.000`, `seed = 42`):** Muestrea de
   forma reproducible la producción energética (usando ``sigma_lifetime_avg_pct`` real de Fase 3), el
   precio eléctrico, el ``CAPEX`` total (Año 0 + reemplazo de inversores Año 15) y el ``OPEX`` anual,
   replicando con exactitud la fiscalidad española (``IVPEE``, amortización a 20 años + reposición,
   ``BINs`` art. 26 LIS e ``IS 25 %``) y resolviendo ``VAN``, ``LCOE`` total post-impuestos y ``TIR``
   (bisección vectorizada sobre ``[-0,95, 5,0]``).
"""

from __future__ import annotations

import csv
from functools import cmp_to_key
from pathlib import Path
from typing import Any, Optional

import numpy as np

from fv_dani.finance.capex_opex_tax import (
    compute_annual_depreciation_schedule,
    compute_annual_revenue_and_ivpee,
    compute_capex_breakdown,
    compute_opex_year1_breakdown,
)
from fv_dani.finance.cashflow_model import simulate_scenario_cashflows
from fv_dani.finance.inputs_loader import Phase4LoadedInputs, load_phase4_inputs
from fv_dani.schemas import (
    CommercialScenarioId,
    DistributionStats,
    ExceedanceLevel,
    MonteCarloResult,
    Phase4RiskIntermediate,
    TornadoAnalysisResult,
    TornadoSensitivityItem,
)


_APPROVED_LAYOUT_IDS: frozenset[str] = frozenset({"B2_FIXED", "B2_TRACKER"})

RISK_ANALYSIS_JSON_REL_PATH = "data/processed/phase4_risk_analysis.json"
MONTECARLO_SAMPLES_CSV_REL_PATH = "data/processed/phase4_montecarlo_samples.csv"

MONTECARLO_SAMPLES_CSV_COLUMNS: tuple[str, ...] = (
    "iteration",
    "ppa_npv_eur",
    "ppa_irr_pct",
    "ppa_lcoe_eur_per_mwh",
    "autoconsumo_npv_eur",
    "autoconsumo_irr_pct",
    "autoconsumo_lcoe_eur_per_mwh",
)

_TORNADO_LEVERS: tuple[tuple[str, str], ...] = (
    ("plant_capex", "CAPEX planta EPC e ingeniería"),
    ("evacuation_capex", "CAPEX evacuación MT / acometida"),
    ("electricity_price", "Precio electricidad (PPA / Merchant / Tarifa)"),
    ("annual_energy", "Producción energética anual (30 años)"),
    ("opex", "OPEX operativo anual"),
    ("wacc", "Tasa de descuento WACC"),
)

_IRR_BISECT_LOW = -0.95
_IRR_BISECT_HIGH = 5.0
_IRR_BISECT_ITERS = 60


def _validate_layout_id(layout_id: str) -> None:
    if layout_id.startswith("B1") or layout_id not in _APPROVED_LAYOUT_IDS:
        raise ValueError(
            f"layout_id inválido o descartado en Fase 4: '{layout_id}'. "
            f"Únicamente se permiten {sorted(_APPROVED_LAYOUT_IDS)}."
        )


def _compute_distribution_stats(values: np.ndarray) -> DistributionStats:
    """Calcula estadísticos descriptivos y cuantiles P10/P50/P90 sobre un vector finito."""
    arr = np.asarray(values, dtype=np.float64)
    if arr.size == 0 or not np.all(np.isfinite(arr)):
        raise ValueError("No se pueden calcular estadísticos sobre un vector vacío o con valores no finitos.")
    min_val = float(np.min(arr))
    max_val = float(np.max(arr))
    if min_val == max_val:
        return DistributionStats(
            mean=min_val,
            std=0.0,
            p10=min_val,
            p50=min_val,
            p90=min_val,
            min_val=min_val,
            max_val=max_val,
        )
    p10, p50, p90 = np.percentile(arr, [10.0, 50.0, 90.0])
    return DistributionStats(
        mean=float(np.mean(arr)),
        std=float(np.std(arr, ddof=0)),
        p10=float(p10),
        p50=float(p50),
        p90=float(p90),
        min_val=min_val,
        max_val=max_val,
    )


def _vectorized_npv(cf_matrix: np.ndarray, rates: np.ndarray, t_exp: np.ndarray) -> np.ndarray:
    """Evalúa el VAN vectorizado para cada fila ``i`` con tasa ``rates[i]`` y exponentes ``t_exp``."""
    bases = 1.0 + rates[:, None]
    df = np.power(bases, -t_exp[None, :])
    return np.sum(cf_matrix * df, axis=1)


def _solve_vectorized_irr_pct(fcf_matrix: np.ndarray) -> np.ndarray:
    """Resuelve la TIR anual (%) mediante bisección vectorizada sobre ``[-0.95, 5.0]`` (60 iteraciones).

    Descarta explícitamente las trayectorias sin coexistencia de signos, con suma operativa ``<= 0``
    o sin cambio de signo terminal coherente en ``[-0.95, 5.0]`` (devolviendo ``np.nan`` para
    contabilizarlas en ``invalid_irr_count``).
    """
    n_iter, n_cols = fcf_matrix.shape
    irr_vec = np.full(n_iter, np.nan, dtype=np.float64)
    if n_iter == 0 or n_cols < 2:
        return irr_vec

    t_exp = np.arange(0, n_cols, dtype=np.float64)
    has_pos = np.any(fcf_matrix > 0.0, axis=1)
    has_neg = np.any(fcf_matrix < 0.0, axis=1)
    op_sum_pos = np.sum(fcf_matrix[:, 1:], axis=1) > 0.0

    npv_low = _vectorized_npv(fcf_matrix, np.full(n_iter, _IRR_BISECT_LOW, dtype=np.float64), t_exp)
    npv_high = _vectorized_npv(fcf_matrix, np.full(n_iter, _IRR_BISECT_HIGH, dtype=np.float64), t_exp)

    finite_bounds = np.isfinite(npv_low) & np.isfinite(npv_high)
    # Comprobación de cambio de signo sin riesgo de overflow al multiplicar magnitudes grandes
    sign_change = ((npv_low <= 0.0) & (npv_high >= 0.0)) | ((npv_low >= 0.0) & (npv_high <= 0.0))
    valid_mask = has_pos & has_neg & op_sum_pos & finite_bounds & sign_change

    if not np.any(valid_mask):
        return irr_vec

    cf_sub = fcf_matrix[valid_mask]
    m = cf_sub.shape[0]
    lo = np.full(m, _IRR_BISECT_LOW, dtype=np.float64)
    hi = np.full(m, _IRR_BISECT_HIGH, dtype=np.float64)
    f_lo = npv_low[valid_mask].copy()

    for _ in range(_IRR_BISECT_ITERS):
        mid = 0.5 * (lo + hi)
        f_mid = _vectorized_npv(cf_sub, mid, t_exp)
        same_sign = ((f_lo > 0.0) & (f_mid > 0.0)) | ((f_lo < 0.0) & (f_mid < 0.0))
        lo = np.where(same_sign, mid, lo)
        f_lo = np.where(same_sign, f_mid, f_lo)
        hi = np.where(same_sign, hi, mid)

    irr_vec[valid_mask] = 0.5 * (lo + hi) * 100.0
    return irr_vec


def run_tornado_sensitivity(
    loaded_inputs: Phase4LoadedInputs,
    layout_id: str,
    commercial_scenario: CommercialScenarioId,
    delta_pct: float = 20.0,
) -> TornadoAnalysisResult:
    """Ejecuta el análisis de sensibilidad univariante Tornado (±delta_pct) sobre 6 palancas (RF-043).

    Ordena descendentemente las 6 palancas por ``swing_eur``, preservando de forma determinista el
    orden de declaración ante el empate bilineal exacto entre ``electricity_price`` y ``annual_energy``.
    """
    _validate_layout_id(layout_id)
    delta = float(delta_pct)
    if not np.isfinite(delta) or delta <= 0.0 or delta >= 100.0:
        raise ValueError(f"delta_pct debe estar en el intervalo abierto (0, 100); recibido {delta_pct!r}.")

    p3_sc = loaded_inputs.scenarios_phase3_by_layout[layout_id]
    energy_p50 = loaded_inputs.energy_series_by_layout[layout_id][ExceedanceLevel.P50]
    base_wacc = float(loaded_inputs.fin_defaults["wacc_nominal"])

    def _eval_npv(**overrides: Any) -> float:
        res, _ = simulate_scenario_cashflows(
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
            **overrides,
        )
        return res.npv_eur

    base_npv = _eval_npv()
    low_factor = 1.0 - (delta / 100.0)
    high_factor = 1.0 + (delta / 100.0)

    lever_overrides: dict[str, tuple[dict[str, Any], dict[str, Any]]] = {
        "plant_capex": (
            {"plant_capex_mult": low_factor},
            {"plant_capex_mult": high_factor},
        ),
        "evacuation_capex": (
            {"evacuation_capex_mult": low_factor},
            {"evacuation_capex_mult": high_factor},
        ),
        "electricity_price": (
            {"price_mult": low_factor},
            {"price_mult": high_factor},
        ),
        "annual_energy": (
            {"energy_mult": low_factor},
            {"energy_mult": high_factor},
        ),
        "opex": (
            {"opex_mult": low_factor},
            {"opex_mult": high_factor},
        ),
        "wacc": (
            {"wacc_nominal_override": base_wacc * low_factor},
            {"wacc_nominal_override": base_wacc * high_factor},
        ),
    }

    indexed_items: list[tuple[int, TornadoSensitivityItem]] = []
    for idx, (var_key, var_label) in enumerate(_TORNADO_LEVERS):
        low_kw, high_kw = lever_overrides[var_key]
        npv_low = _eval_npv(**low_kw)
        npv_high = _eval_npv(**high_kw)
        item = TornadoSensitivityItem(
            variable_key=var_key,
            variable_label=var_label,
            delta_pct=delta,
            base_npv_eur=base_npv,
            npv_low_input_eur=npv_low,
            npv_high_input_eur=npv_high,
            min_npv_eur=min(npv_low, npv_high),
            max_npv_eur=max(npv_low, npv_high),
            swing_eur=abs(npv_high - npv_low),
        )
        indexed_items.append((idx, item))

    # Orden descendente por swing_eur con desempate determinista por orden de declaración (tolerancia 1e-6 €)
    def _compare_items(
        left: tuple[int, TornadoSensitivityItem],
        right: tuple[int, TornadoSensitivityItem],
    ) -> int:
        l_idx, l_item = left
        r_idx, r_item = right
        if abs(l_item.swing_eur - r_item.swing_eur) <= 1e-6:
            return -1 if l_idx < r_idx else (1 if l_idx > r_idx else 0)
        return -1 if l_item.swing_eur > r_item.swing_eur else 1

    sorted_items = [item for _, item in sorted(indexed_items, key=cmp_to_key(_compare_items))]

    return TornadoAnalysisResult(
        layout_id=layout_id,
        commercial_scenario=commercial_scenario,
        exceedance_level=ExceedanceLevel.P50,
        delta_pct=delta,
        base_npv_eur=base_npv,
        items=sorted_items,
    )


def evaluate_vectorized_monte_carlo(
    loaded_inputs: Phase4LoadedInputs,
    layout_id: str,
    commercial_scenario: CommercialScenarioId,
    energy_mult: np.ndarray,
    price_mult: np.ndarray,
    capex_mult: np.ndarray,
    opex_mult: np.ndarray,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Evalúa vectorialmente ``(npv_vec, lcoe_post_tax_vec, irr_pct_vec)`` dados 4 vectores multiplicadores.

    Replica con exactitud matemática el modelo ``simulate_scenario_cashflows`` (``RF-041``/``RF-042``):
    - ``capex_mult`` se aplica uniformemente a ``plant_capex_mult = evacuation_capex_mult = capex_mult``,
      escalando CAPEX Año 0 (planta, evacuación/acometida, ingeniería, contingencia e ICIO) y la
      reposición de inversores en el Año 15 (junto con sus respectivas amortizaciones fiscales).
    - ``lcoe_post_tax_vec`` corresponde a ``lcoe_eur_per_mwh`` (CAPEX + reposición + OPEX + IVPEE + IS
      descontados divididos por la energía descontada).
    """
    _validate_layout_id(layout_id)

    e_mult = np.asarray(energy_mult, dtype=np.float64)
    p_mult = np.asarray(price_mult, dtype=np.float64)
    c_mult = np.asarray(capex_mult, dtype=np.float64)
    o_mult = np.asarray(opex_mult, dtype=np.float64)

    n_iter = e_mult.shape[0]
    for name, arr in (
        ("energy_mult", e_mult),
        ("price_mult", p_mult),
        ("capex_mult", c_mult),
        ("opex_mult", o_mult),
    ):
        if arr.ndim != 1 or arr.shape[0] != n_iter:
            raise ValueError(f"'{name}' debe ser un vector 1D de longitud {n_iter}; shape={arr.shape}.")
        if not np.all(np.isfinite(arr)):
            raise ValueError(f"'{name}' contiene valores no finitos (NaN/inf).")
    if np.any(c_mult <= 0.0):
        raise ValueError("capex_mult debe ser estrictamente positivo (> 0).")
    if np.any(e_mult < 0.0) or np.any(p_mult < 0.0) or np.any(o_mult < 0.0):
        raise ValueError("energy_mult, price_mult y opex_mult deben ser >= 0.")

    p3_sc = loaded_inputs.scenarios_phase3_by_layout[layout_id]
    base_energy = np.asarray(
        loaded_inputs.energy_series_by_layout[layout_id][ExceedanceLevel.P50],
        dtype=np.float64,
    )

    fin_defaults = loaded_inputs.fin_defaults
    fin_phase4 = loaded_inputs.fin_phase4
    lifetime_years = int(fin_defaults["lifetime_years"])
    wacc_nominal = float(fin_defaults["wacc_nominal"])
    ppa_duration_years = int(fin_defaults["ppa_duration_years"])
    ivpee_tax_rate = float(fin_defaults["ivpee_tax_rate"])
    corporate_tax_rate = float(fin_defaults["corporate_tax_rate"])

    capex_cfg = fin_phase4["capex"]
    opex_cfg = fin_phase4["opex"]
    tax_cfg = fin_phase4["tax"]
    prices_cfg = fin_phase4["prices"]

    inflation_pct = float(opex_cfg["inflation_pct"])
    depreciation_years = int(tax_cfg["depreciation_years"])
    bin_offset_limit_pct = float(tax_cfg["bin_offset_limit_pct"])
    bin_min_offset_eur = float(tax_cfg["bin_min_offset_eur"])
    apply_ivpee_on_surplus = bool(tax_cfg["apply_ivpee_on_surplus"])

    # Componentes base con multiplicadores = 1.0
    base_capex = compute_capex_breakdown(
        layout_id=layout_id,
        structure_type=p3_sc.structure_type,
        power_kwp=p3_sc.power_kwp,
        evacuation_mt_length_m=loaded_inputs.verified_inputs.evacuation_mt_length_m,
        commercial_scenario=commercial_scenario,
        capex_cfg=capex_cfg,
        inflation_pct=inflation_pct,
        plant_capex_mult=1.0,
        evacuation_capex_mult=1.0,
    )
    base_opex_y1 = compute_opex_year1_breakdown(
        structure_type=p3_sc.structure_type,
        power_kwp=p3_sc.power_kwp,
        parcel_area_ha=loaded_inputs.verified_inputs.parcel_area_ha,
        commercial_scenario=commercial_scenario,
        opex_cfg=opex_cfg,
        opex_mult=1.0,
    )
    base_dep = compute_annual_depreciation_schedule(
        total_capex_year0_eur=base_capex.total_capex_year0_eur,
        inverter_replacement_nominal_eur=base_capex.inverter_replacement_nominal_eur,
        inverter_replacement_year=base_capex.inverter_replacement_year,
        depreciation_years=depreciation_years,
        lifetime_years=lifetime_years,
    )

    years_op = np.arange(1, lifetime_years + 1, dtype=np.int64)
    infl_factors = (1.0 + inflation_pct / 100.0) ** (years_op - 1)
    base_opex_vec = base_opex_y1.total_opex_year1_eur * infl_factors

    base_gross_rev = np.empty(lifetime_years, dtype=np.float64)
    base_ivpee = np.empty(lifetime_years, dtype=np.float64)
    for y in range(1, lifetime_years + 1):
        gross_rev_y, _, _, _, ivpee_y = compute_annual_revenue_and_ivpee(
            year=y,
            energy_mwh=float(base_energy[y - 1]),
            commercial_scenario=commercial_scenario,
            ppa_duration_years=ppa_duration_years,
            prices_cfg=prices_cfg,
            inflation_pct=inflation_pct,
            ivpee_tax_rate=ivpee_tax_rate,
            apply_ivpee_on_surplus=apply_ivpee_on_surplus,
            price_mult=1.0,
        )
        base_gross_rev[y - 1] = gross_rev_y
        base_ivpee[y - 1] = ivpee_y

    # Construcción vectorizada de matrices (n_iter, lifetime_years)
    rev_mult = e_mult * p_mult
    gross_rev_matrix = rev_mult[:, None] * base_gross_rev[None, :]
    ivpee_matrix = rev_mult[:, None] * base_ivpee[None, :]
    opex_matrix = o_mult[:, None] * base_opex_vec[None, :]
    dep_matrix = c_mult[:, None] * base_dep[None, :]

    ebitda_matrix = gross_rev_matrix - ivpee_matrix - opex_matrix
    ebit_matrix = ebitda_matrix - dep_matrix

    # Fiscalidad española vectorizada: arrastre y compensación de BINs (art. 26 LIS) + IS
    bin_pool = np.zeros(n_iter, dtype=np.float64)
    corp_tax_matrix = np.zeros((n_iter, lifetime_years), dtype=np.float64)
    limit_ratio = bin_offset_limit_pct / 100.0

    for t in range(lifetime_years):
        ebit_t = ebit_matrix[:, t]
        neg_mask = ebit_t < 0.0
        ebit_pos = np.where(neg_mask, 0.0, ebit_t)
        max_offset = np.maximum(bin_min_offset_eur, limit_ratio * ebit_pos)
        bin_applied = np.where(
            neg_mask,
            0.0,
            np.minimum(np.minimum(bin_pool, ebit_pos), max_offset),
        )
        bin_pool = np.where(
            neg_mask,
            bin_pool + np.abs(ebit_t),
            np.maximum(0.0, bin_pool - bin_applied),
        )
        taxable = np.maximum(0.0, ebit_pos - bin_applied)
        corp_tax_matrix[:, t] = taxable * corporate_tax_rate

    # CAPEX Año 0 y reposición de inversores Año 15 escalados uniformemente por capex_mult
    capex0_vec = base_capex.total_capex_year0_eur * c_mult
    capex_op_matrix = np.zeros((n_iter, lifetime_years), dtype=np.float64)
    capex_op_matrix[:, base_capex.inverter_replacement_year - 1] = (
        base_capex.inverter_replacement_nominal_eur * c_mult
    )

    fcf_matrix = np.empty((n_iter, lifetime_years + 1), dtype=np.float64)
    fcf_matrix[:, 0] = -capex0_vec
    fcf_matrix[:, 1:] = ebitda_matrix - corp_tax_matrix - capex_op_matrix

    # Descuento al WACC nominal -> VAN y LCOE total post-impuestos
    years_all = np.arange(0, lifetime_years + 1, dtype=np.float64)
    df_all = 1.0 / ((1.0 + wacc_nominal) ** years_all)
    df_op = df_all[1:]

    npv_vec = fcf_matrix @ df_all

    base_e_disc = float(base_energy @ df_op)
    e_disc_vec = base_e_disc * e_mult
    pv_costs_post_tax_vec = (
        capex0_vec
        + (opex_matrix + capex_op_matrix + ivpee_matrix + corp_tax_matrix) @ df_op
    )
    safe_e_disc = np.where(e_disc_vec > 0.0, e_disc_vec, 1.0)
    lcoe_vec = np.where(e_disc_vec > 0.0, pv_costs_post_tax_vec / safe_e_disc, np.nan)

    irr_vec = _solve_vectorized_irr_pct(fcf_matrix)
    return npv_vec, lcoe_vec, irr_vec


def _sample_triangular_or_const(
    rng: np.random.Generator,
    low: float,
    mode: float,
    high: float,
    n_iterations: int,
    name: str,
) -> np.ndarray:
    if not (np.isfinite(low) and np.isfinite(mode) and np.isfinite(high)):
        raise ValueError(f"Cotas triangulares no finitas para '{name}': ({low}, {mode}, {high}).")
    if low <= 0.0 or mode <= 0.0 or high <= 0.0 or not (low <= mode <= high):
        raise ValueError(
            f"Cotas triangulares inválidas para '{name}': min={low}, mode={mode}, max={high} "
            f"(se requiere 0 < min <= mode <= max)."
        )
    if low == mode == high:
        return np.full(n_iterations, mode, dtype=np.float64)
    return rng.triangular(low, mode, high, size=n_iterations)


def run_monte_carlo_simulation(
    loaded_inputs: Phase4LoadedInputs,
    layout_id: str,
    commercial_scenario: CommercialScenarioId,
    n_iterations: int = 5000,
    seed: int = 42,
    mc_cfg: Optional[dict[str, Any]] = None,
    samples_csv_path: str = MONTECARLO_SAMPLES_CSV_REL_PATH,
) -> tuple[MonteCarloResult, dict[str, np.ndarray]]:
    """Ejecuta la simulación de Monte Carlo vectorizada y determinista (RF-043).

    Muestrea 4 factores independientes (``energy_mult``, ``price_mult``, ``capex_mult`` y ``opex_mult``)
    con ``np.random.default_rng(seed)``, utilizando por defecto ``sigma_lifetime_avg_pct`` real de
    ``phase3_summary.json`` para la incertidumbre energética.
    """
    _validate_layout_id(layout_id)
    if isinstance(n_iterations, bool) or not isinstance(n_iterations, int) or n_iterations < 100:
        raise ValueError(f"n_iterations debe ser un entero >= 100; recibido {n_iterations!r}.")
    if isinstance(seed, bool) or not isinstance(seed, int):
        raise ValueError(f"seed debe ser un entero estricto; recibido {seed!r}.")

    cfg = mc_cfg if mc_cfg is not None else loaded_inputs.fin_phase4["monte_carlo"]
    p3_sc = loaded_inputs.scenarios_phase3_by_layout[layout_id]

    if "energy_sigma_pct" in cfg and cfg["energy_sigma_pct"] is not None:
        energy_sigma_used_pct = float(cfg["energy_sigma_pct"])
    else:
        energy_sigma_used_pct = float(p3_sc.exceedance.uncertainty_budget.sigma_lifetime_avg_pct)

    price_sigma_pct = float(cfg["price_sigma_pct"])
    if not np.isfinite(energy_sigma_used_pct) or energy_sigma_used_pct < 0.0:
        raise ValueError(f"energy_sigma_used_pct debe ser finito >= 0; recibido {energy_sigma_used_pct!r}.")
    if not np.isfinite(price_sigma_pct) or price_sigma_pct < 0.0:
        raise ValueError(f"price_sigma_pct debe ser finito >= 0; recibido {price_sigma_pct!r}.")

    rng = np.random.default_rng(seed)

    if energy_sigma_used_pct == 0.0:
        energy_mult = np.ones(n_iterations, dtype=np.float64)
    else:
        energy_mult = np.clip(
            rng.normal(1.0, energy_sigma_used_pct / 100.0, size=n_iterations),
            0.50,
            1.50,
        )

    if price_sigma_pct == 0.0:
        price_mult = np.ones(n_iterations, dtype=np.float64)
    else:
        price_mult = np.clip(
            rng.normal(1.0, price_sigma_pct / 100.0, size=n_iterations),
            0.25,
            2.50,
        )

    capex_mult = _sample_triangular_or_const(
        rng=rng,
        low=float(cfg["capex_min_mult"]),
        mode=float(cfg["capex_mode_mult"]),
        high=float(cfg["capex_max_mult"]),
        n_iterations=n_iterations,
        name="capex",
    )
    opex_mult = _sample_triangular_or_const(
        rng=rng,
        low=float(cfg["opex_min_mult"]),
        mode=float(cfg["opex_mode_mult"]),
        high=float(cfg["opex_max_mult"]),
        n_iterations=n_iterations,
        name="opex",
    )

    npv_vec, lcoe_vec, irr_vec = evaluate_vectorized_monte_carlo(
        loaded_inputs=loaded_inputs,
        layout_id=layout_id,
        commercial_scenario=commercial_scenario,
        energy_mult=energy_mult,
        price_mult=price_mult,
        capex_mult=capex_mult,
        opex_mult=opex_mult,
    )

    npv_stats = _compute_distribution_stats(npv_vec)
    lcoe_stats = _compute_distribution_stats(lcoe_vec)

    finite_irr_mask = np.isfinite(irr_vec)
    valid_irr_count = int(np.sum(finite_irr_mask))
    invalid_irr_count = int(n_iterations - valid_irr_count)
    irr_stats = (
        _compute_distribution_stats(irr_vec[finite_irr_mask])
        if valid_irr_count > 0
        else None
    )

    wacc_nominal_pct = float(loaded_inputs.fin_defaults["wacc_nominal"]) * 100.0
    prob_npv_positive_pct = 100.0 * float(np.mean(npv_vec > 0.0))
    prob_irr_gt_wacc_pct = 100.0 * float(
        np.mean(finite_irr_mask & (irr_vec > wacc_nominal_pct))
    )

    result = MonteCarloResult(
        layout_id=layout_id,
        commercial_scenario=commercial_scenario,
        n_iterations=n_iterations,
        seed=seed,
        energy_sigma_used_pct=energy_sigma_used_pct,
        price_sigma_pct=price_sigma_pct,
        npv_stats=npv_stats,
        lcoe_stats=lcoe_stats,
        irr_stats=irr_stats,
        valid_irr_count=valid_irr_count,
        invalid_irr_count=invalid_irr_count,
        prob_npv_positive_pct=prob_npv_positive_pct,
        prob_irr_gt_wacc_pct=prob_irr_gt_wacc_pct,
        samples_csv_path=samples_csv_path,
    )

    samples = {
        "npv_eur": npv_vec,
        "lcoe_eur_per_mwh": lcoe_vec,
        "irr_pct": irr_vec,
        "energy_mult": energy_mult,
        "price_mult": price_mult,
        "capex_mult": capex_mult,
        "opex_mult": opex_mult,
    }
    return result, samples


def write_montecarlo_samples_csv(
    samples_ppa: dict[str, np.ndarray],
    samples_autoconsumo: dict[str, np.ndarray],
    output_path: Path,
) -> Path:
    """Exporta las muestras Monte Carlo a CSV UTF-8 con las 7 columnas exactas de plan.md §3.1."""
    ppa_npv = samples_ppa["npv_eur"]
    ppa_irr = samples_ppa["irr_pct"]
    ppa_lcoe = samples_ppa["lcoe_eur_per_mwh"]
    auto_npv = samples_autoconsumo["npv_eur"]
    auto_irr = samples_autoconsumo["irr_pct"]
    auto_lcoe = samples_autoconsumo["lcoe_eur_per_mwh"]

    n_rows = len(ppa_npv)
    if not (
        len(ppa_irr) == len(ppa_lcoe) == len(auto_npv) == len(auto_irr) == len(auto_lcoe) == n_rows
    ):
        raise ValueError("Descuadre de longitud entre las muestras Monte Carlo de PPA y Autoconsumo.")

    for name, arr in (
        ("ppa_npv_eur", ppa_npv),
        ("ppa_lcoe_eur_per_mwh", ppa_lcoe),
        ("autoconsumo_npv_eur", auto_npv),
        ("autoconsumo_lcoe_eur_per_mwh", auto_lcoe),
    ):
        if not np.all(np.isfinite(arr)):
            raise ValueError(f"Valores no finitos detectados al exportar '{name}' a CSV.")

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(MONTECARLO_SAMPLES_CSV_COLUMNS)
        for i in range(n_rows):
            ppa_irr_val = float(ppa_irr[i])
            auto_irr_val = float(auto_irr[i])
            writer.writerow(
                [
                    i + 1,
                    float(ppa_npv[i]),
                    ppa_irr_val if np.isfinite(ppa_irr_val) else "",
                    float(ppa_lcoe[i]),
                    float(auto_npv[i]),
                    auto_irr_val if np.isfinite(auto_irr_val) else "",
                    float(auto_lcoe[i]),
                ]
            )
    return output_path


def run_phase4_risk_analysis(repo_root: Path) -> Phase4RiskIntermediate:
    """Ejecuta Tornado (±20 %) y Monte Carlo (N=5.000, seed=42) sobre B2_TRACKER y exporta JSON + CSV (RF-043)."""
    root = Path(repo_root)
    loaded = load_phase4_inputs(root)

    reference_layout_id = "B2_TRACKER"
    delta_pct = float(loaded.fin_phase4["sensitivity_delta_pct"])
    mc_cfg = loaded.fin_phase4["monte_carlo"]
    n_iterations = int(mc_cfg["n_iterations"])
    seed = int(mc_cfg["seed"])

    tornado_ppa = run_tornado_sensitivity(
        loaded_inputs=loaded,
        layout_id=reference_layout_id,
        commercial_scenario=CommercialScenarioId.PPA_10Y_MERCHANT_20Y,
        delta_pct=delta_pct,
    )
    tornado_autoconsumo = run_tornado_sensitivity(
        loaded_inputs=loaded,
        layout_id=reference_layout_id,
        commercial_scenario=CommercialScenarioId.AUTOCONSUMO_LOCAL,
        delta_pct=delta_pct,
    )

    montecarlo_ppa, samples_ppa = run_monte_carlo_simulation(
        loaded_inputs=loaded,
        layout_id=reference_layout_id,
        commercial_scenario=CommercialScenarioId.PPA_10Y_MERCHANT_20Y,
        n_iterations=n_iterations,
        seed=seed,
        mc_cfg=mc_cfg,
        samples_csv_path=MONTECARLO_SAMPLES_CSV_REL_PATH,
    )
    montecarlo_autoconsumo, samples_autoconsumo = run_monte_carlo_simulation(
        loaded_inputs=loaded,
        layout_id=reference_layout_id,
        commercial_scenario=CommercialScenarioId.AUTOCONSUMO_LOCAL,
        n_iterations=n_iterations,
        seed=seed,
        mc_cfg=mc_cfg,
        samples_csv_path=MONTECARLO_SAMPLES_CSV_REL_PATH,
    )

    write_montecarlo_samples_csv(
        samples_ppa=samples_ppa,
        samples_autoconsumo=samples_autoconsumo,
        output_path=root / MONTECARLO_SAMPLES_CSV_REL_PATH,
    )

    intermediate = Phase4RiskIntermediate(
        tornado_ppa=tornado_ppa,
        tornado_autoconsumo=tornado_autoconsumo,
        montecarlo_ppa=montecarlo_ppa,
        montecarlo_autoconsumo=montecarlo_autoconsumo,
        samples_csv_path=MONTECARLO_SAMPLES_CSV_REL_PATH,
    )

    json_path = root / RISK_ANALYSIS_JSON_REL_PATH
    json_path.parent.mkdir(parents=True, exist_ok=True)
    json_path.write_text(intermediate.model_dump_json(indent=2), encoding="utf-8")
    return intermediate
