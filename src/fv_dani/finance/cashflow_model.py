"""Motor de flujos de caja libres (FCFF a 30 años), KPIs financieros y exportación de los 12 CSVs (RF-042).

Simula la cuenta de resultados, fiscalidad española y flujos de caja libres del proyecto
(Unlevered Free Cash Flow, años 0..30) para ``B2_FIXED`` y ``B2_TRACKER`` en los 3 escenarios
comerciales (``PPA_10Y_MERCHANT_20Y``, ``MERCHANT_100`` y ``AUTOCONSUMO_LOCAL``) tanto bajo
producción esperada ``P50`` como bajo producción bancable ``P90`` (12 combinaciones completas).
"""

from __future__ import annotations

import csv
from pathlib import Path
from typing import Any, Optional, Sequence

import numpy as np
import numpy_financial as npf
from scipy.optimize import brentq

from fv_dani.finance.capex_opex_tax import (
    compute_annual_depreciation_schedule,
    compute_annual_opex_components,
    compute_annual_revenue_and_ivpee,
    compute_capex_breakdown,
    compute_corporate_tax_with_bins,
    compute_opex_year1_breakdown,
)
from fv_dani.finance.inputs_loader import load_phase4_inputs
from fv_dani.schemas import (
    AnnualCashflowRow,
    CapexBreakdown,
    CommercialScenarioId,
    ExceedanceLevel,
    Phase4CashflowsIntermediate,
    ScenarioFinancialResult,
)


CASHFLOW_CSV_COLUMNS: tuple[str, ...] = (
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
)

SCENARIO_SLUGS: dict[CommercialScenarioId, str] = {
    CommercialScenarioId.PPA_10Y_MERCHANT_20Y: "ppa",
    CommercialScenarioId.MERCHANT_100: "merchant",
    CommercialScenarioId.AUTOCONSUMO_LOCAL: "autoconsumo",
}

CASHFLOWS_SUMMARY_REL_PATH = "data/processed/phase4_cashflows_summary.json"


def build_cashflow_csv_relpath(
    layout_id: str,
    commercial_scenario: CommercialScenarioId,
    exceedance_level: ExceedanceLevel,
) -> str:
    """Devuelve la ruta relativa canónica del CSV de flujos de caja para una terna (layout, escenario, P50/P90)."""
    layout_slug = layout_id.lower()
    scenario_slug = SCENARIO_SLUGS[commercial_scenario]
    exceedance_slug = exceedance_level.value.lower()
    return f"data/processed/phase4_cashflows_{layout_slug}_{scenario_slug}_{exceedance_slug}.csv"


def compute_safe_irr_pct(cashflows: Sequence[float]) -> Optional[float]:
    """Calcula la TIR anual en porcentaje (%) de forma numéricamente segura (RF-042).

    Devuelve ``None`` de forma controlada (nunca complejos, ``NaN`` ni excepciones) cuando:
    - Hay menos de 2 flujos o algún valor no es finito.
    - No coexisten flujos positivos y negativos, o la suma operativa ``sum(cashflows[1:]) <= 0``.
    - No existe cambio de signo terminal coherente en ``[-0.95, 10.0]`` (descartando trayectorias
      con flujos terminales negativos y raíces múltiples sin TIR única, alineado con Monte Carlo).
    """
    if len(cashflows) < 2:
        return None
    cf = np.asarray(cashflows, dtype=np.float64)
    if not np.all(np.isfinite(cf)):
        return None
    if not (bool(np.any(cf > 0.0)) and bool(np.any(cf < 0.0))):
        return None
    if float(np.sum(cf[1:])) <= 0.0:
        return None

    r_low, r_high = -0.95, 10.0
    npv_low = float(npf.npv(r_low, cf))
    npv_high = float(npf.npv(r_high, cf))
    if not (np.isfinite(npv_low) and np.isfinite(npv_high)):
        return None
    if npv_low * npv_high > 0.0:
        return None

    # Intento principal con numpy_financial.irr validando pertenencia al rango y residuo NPV
    try:
        r_raw = npf.irr(cf)
        if np.isreal(r_raw):
            r = float(np.real(r_raw))
            if np.isfinite(r) and (r_low <= r <= r_high):
                residual = float(npf.npv(r, cf))
                if np.isfinite(residual) and abs(residual) < 1e-2:
                    return r * 100.0
    except Exception:
        pass

    # Respaldo determinista con brentq sobre el intervalo con cambio de signo garantizado
    try:
        r_brent = float(
            brentq(
                lambda x: float(npf.npv(x, cf)),
                r_low,
                r_high,
                xtol=1e-12,
                rtol=1e-12,
                maxiter=200,
            )
        )
        if np.isfinite(r_brent):
            residual = float(npf.npv(r_brent, cf))
            if np.isfinite(residual) and abs(residual) < 1e-2:
                return r_brent * 100.0
    except Exception:
        return None

    return None


def compute_payback_years(
    cashflows: Sequence[float],
    wacc_nominal: Optional[float] = None,
) -> Optional[float]:
    """Calcula el Payback simple (``wacc_nominal=None``) o descontado en años con interpolación fraccional (RF-042).

    - Si ``cum[0] >= 0.0`` y todo el acumulado permanece ``>= 0.0``, devuelve ``0.0``.
    - Si el acumulado final ``cum[-1] < 0.0`` (no se recupera o cae bajo 0 tras el Año 15), devuelve ``None``.
    - Selecciona el último índice ``t >= 1`` con ``cum[t - 1] < 0.0 <= cum[t]`` para manejar
      limpiamente cualquier caída temporal por reposición de inversores en el Año 15.
    """
    if len(cashflows) == 0:
        return None
    if wacc_nominal is not None:
        wacc = float(wacc_nominal)
        if not np.isfinite(wacc) or wacc < 0.0:
            raise ValueError(f"wacc_nominal debe ser finito >= 0; recibido {wacc_nominal!r}.")
        steps = [float(cf_t) / ((1.0 + wacc) ** t) for t, cf_t in enumerate(cashflows)]
    else:
        steps = [float(cf_t) for cf_t in cashflows]

    if not all(np.isfinite(s) for s in steps):
        return None

    cum: list[float] = []
    running = 0.0
    for s in steps:
        running += s
        cum.append(running)

    if cum[0] >= 0.0 and all(c >= 0.0 for c in cum):
        return 0.0
    if cum[-1] < 0.0:
        return None

    last_crossing_idx: Optional[int] = None
    for t in range(1, len(cum)):
        if cum[t - 1] < 0.0 <= cum[t]:
            last_crossing_idx = t

    if last_crossing_idx is None:
        return None

    step_t = steps[last_crossing_idx]
    if step_t <= 0.0:
        return None
    return float((last_crossing_idx - 1) + (-cum[last_crossing_idx - 1]) / step_t)


def compute_lcoe_metrics(
    capex: CapexBreakdown,
    annual_rows: Sequence[AnnualCashflowRow],
    wacc_nominal: float,
) -> tuple[float, Optional[float], Optional[float]]:
    """Calcula energía descontada, LCOE pre-impuestos y LCOE total post-impuestos (€/MWh) (RF-042).

    Returns
    -------
    tuple[float, Optional[float], Optional[float]]
        ``(discounted_energy_mwh, lcoe_pre_tax_eur_per_mwh, lcoe_post_tax_eur_per_mwh)``
    """
    wacc = float(wacc_nominal)
    if not np.isfinite(wacc) or wacc < 0.0:
        raise ValueError(f"wacc_nominal debe ser finito >= 0; recibido {wacc_nominal!r}.")

    op_rows = [row for row in annual_rows if row.year >= 1]
    e_disc = 0.0
    pv_op_pre_tax = 0.0
    pv_taxes = 0.0
    for row in op_rows:
        df_y = 1.0 / ((1.0 + wacc) ** row.year)
        e_disc += row.energy_mwh * df_y
        pv_op_pre_tax += (row.total_opex_eur + row.capex_year_eur) * df_y
        pv_taxes += (row.ivpee_tax_eur + row.corporate_tax_eur) * df_y

    if e_disc <= 0.0:
        return 0.0, None, None

    pv_pre_tax_costs = capex.total_capex_year0_eur + pv_op_pre_tax
    pv_post_tax_costs = pv_pre_tax_costs + pv_taxes
    lcoe_pre_tax = pv_pre_tax_costs / e_disc
    lcoe_post_tax = pv_post_tax_costs / e_disc
    return e_disc, lcoe_pre_tax, lcoe_post_tax


def simulate_scenario_cashflows(
    layout_id: str,
    structure_type: str,
    power_kwp: float,
    power_kwac: float,
    parcel_area_ha: float,
    evacuation_mt_length_m: float,
    energy_series_mwh: Sequence[float] | np.ndarray,
    commercial_scenario: CommercialScenarioId,
    exceedance_level: ExceedanceLevel,
    fin_defaults: dict[str, Any],
    fin_phase4: dict[str, Any],
    cashflow_csv_path: Optional[str] = None,
    plant_capex_mult: float = 1.0,
    evacuation_capex_mult: float = 1.0,
    opex_mult: float = 1.0,
    price_mult: float = 1.0,
    energy_mult: float = 1.0,
    wacc_nominal_override: Optional[float] = None,
) -> tuple[ScenarioFinancialResult, list[AnnualCashflowRow]]:
    """Simula los 31 años (0..30) de cuenta de resultados, fiscalidad y FCFF para una terna (RF-041, RF-042)."""
    lifetime_years = int(fin_defaults["lifetime_years"])
    wacc_nominal = (
        float(fin_defaults["wacc_nominal"])
        if wacc_nominal_override is None
        else float(wacc_nominal_override)
    )
    if not np.isfinite(wacc_nominal) or wacc_nominal < 0.0:
        raise ValueError(f"wacc_nominal debe ser finito >= 0; recibido {wacc_nominal!r}.")

    energy_arr = np.asarray(energy_series_mwh, dtype=np.float64)
    if energy_arr.ndim != 1 or len(energy_arr) != lifetime_years:
        raise ValueError(
            f"energy_series_mwh debe tener longitud exacta {lifetime_years}; recibida {len(energy_arr)}."
        )
    if not np.all(np.isfinite(energy_arr)) or np.any(energy_arr < 0.0):
        raise ValueError("energy_series_mwh contiene valores negativos o no finitos.")
    e_mult = float(energy_mult)
    if not np.isfinite(e_mult) or e_mult < 0.0:
        raise ValueError(f"energy_mult debe ser finito >= 0; recibido {energy_mult!r}.")

    capex_cfg = fin_phase4["capex"]
    opex_cfg = fin_phase4["opex"]
    tax_cfg = fin_phase4["tax"]
    prices_cfg = fin_phase4["prices"]

    inflation_pct = float(opex_cfg["inflation_pct"])
    ppa_duration_years = int(fin_defaults["ppa_duration_years"])
    ivpee_tax_rate = float(fin_defaults["ivpee_tax_rate"])
    corporate_tax_rate = float(fin_defaults["corporate_tax_rate"])
    depreciation_years = int(tax_cfg["depreciation_years"])
    bin_offset_limit_pct = float(tax_cfg["bin_offset_limit_pct"])
    bin_min_offset_eur = float(tax_cfg["bin_min_offset_eur"])
    apply_ivpee_on_surplus = bool(tax_cfg["apply_ivpee_on_surplus"])

    capex = compute_capex_breakdown(
        layout_id=layout_id,
        structure_type=structure_type,
        power_kwp=power_kwp,
        evacuation_mt_length_m=evacuation_mt_length_m,
        commercial_scenario=commercial_scenario,
        capex_cfg=capex_cfg,
        inflation_pct=inflation_pct,
        plant_capex_mult=plant_capex_mult,
        evacuation_capex_mult=evacuation_capex_mult,
    )
    opex_year1 = compute_opex_year1_breakdown(
        structure_type=structure_type,
        power_kwp=power_kwp,
        parcel_area_ha=parcel_area_ha,
        commercial_scenario=commercial_scenario,
        opex_cfg=opex_cfg,
        opex_mult=opex_mult,
    )
    depreciation_schedule = compute_annual_depreciation_schedule(
        total_capex_year0_eur=capex.total_capex_year0_eur,
        inverter_replacement_nominal_eur=capex.inverter_replacement_nominal_eur,
        inverter_replacement_year=capex.inverter_replacement_year,
        depreciation_years=depreciation_years,
        lifetime_years=lifetime_years,
    )

    rows: list[AnnualCashflowRow] = []

    # Año 0: desembolso inicial CAPEX
    fcf_0 = -capex.total_capex_year0_eur
    cumulative_fcf = fcf_0
    cumulative_discounted_fcf = fcf_0
    rows.append(
        AnnualCashflowRow(
            year=0,
            energy_mwh=0.0,
            effective_price_eur_per_mwh=0.0,
            gross_revenue_eur=0.0,
            revenue_self_consumed_eur=0.0,
            revenue_surplus_eur=0.0,
            ivpee_tax_eur=0.0,
            opex_om_eur=0.0,
            opex_insurance_eur=0.0,
            opex_asset_mgmt_eur=0.0,
            opex_land_lease_eur=0.0,
            opex_ibi_bice_eur=0.0,
            total_opex_eur=0.0,
            ebitda_eur=0.0,
            depreciation_eur=0.0,
            ebit_eur=0.0,
            bin_pool_start_eur=0.0,
            bin_applied_eur=0.0,
            bin_pool_end_eur=0.0,
            taxable_income_eur=0.0,
            corporate_tax_eur=0.0,
            capex_year_eur=capex.total_capex_year0_eur,
            fcf_eur=fcf_0,
            cumulative_fcf_eur=cumulative_fcf,
            discount_factor=1.0,
            discounted_fcf_eur=fcf_0,
            cumulative_discounted_fcf_eur=cumulative_discounted_fcf,
        )
    )

    # Años operativos 1..lifetime_years
    bin_pool = 0.0
    for year in range(1, lifetime_years + 1):
        energy_y = float(energy_arr[year - 1]) * e_mult
        gross_rev, rev_self, rev_surplus, eff_price, ivpee_y = compute_annual_revenue_and_ivpee(
            year=year,
            energy_mwh=energy_y,
            commercial_scenario=commercial_scenario,
            ppa_duration_years=ppa_duration_years,
            prices_cfg=prices_cfg,
            inflation_pct=inflation_pct,
            ivpee_tax_rate=ivpee_tax_rate,
            apply_ivpee_on_surplus=apply_ivpee_on_surplus,
            price_mult=price_mult,
        )
        opex_om, opex_ins, opex_mgmt, opex_lease, opex_ibi, total_opex = compute_annual_opex_components(
            opex_year1=opex_year1,
            year=year,
            inflation_pct=inflation_pct,
        )
        ebitda = gross_rev - ivpee_y - total_opex
        dep_y = float(depreciation_schedule[year - 1])
        ebit = ebitda - dep_y

        bin_start = bin_pool
        bin_applied, bin_end, taxable_income, corp_tax = compute_corporate_tax_with_bins(
            ebit_eur=ebit,
            bin_pool_start_eur=bin_start,
            corporate_tax_rate=corporate_tax_rate,
            bin_offset_limit_pct=bin_offset_limit_pct,
            bin_min_offset_eur=bin_min_offset_eur,
        )
        bin_pool = bin_end

        capex_y = (
            capex.inverter_replacement_nominal_eur if year == capex.inverter_replacement_year else 0.0
        )
        fcf_y = ebitda - corp_tax - capex_y
        cumulative_fcf += fcf_y

        df_y = 1.0 / ((1.0 + wacc_nominal) ** year)
        disc_fcf_y = fcf_y * df_y
        cumulative_discounted_fcf += disc_fcf_y

        rows.append(
            AnnualCashflowRow(
                year=year,
                energy_mwh=energy_y,
                effective_price_eur_per_mwh=eff_price,
                gross_revenue_eur=gross_rev,
                revenue_self_consumed_eur=rev_self,
                revenue_surplus_eur=rev_surplus,
                ivpee_tax_eur=ivpee_y,
                opex_om_eur=opex_om,
                opex_insurance_eur=opex_ins,
                opex_asset_mgmt_eur=opex_mgmt,
                opex_land_lease_eur=opex_lease,
                opex_ibi_bice_eur=opex_ibi,
                total_opex_eur=total_opex,
                ebitda_eur=ebitda,
                depreciation_eur=dep_y,
                ebit_eur=ebit,
                bin_pool_start_eur=bin_start,
                bin_applied_eur=bin_applied,
                bin_pool_end_eur=bin_end,
                taxable_income_eur=taxable_income,
                corporate_tax_eur=corp_tax,
                capex_year_eur=capex_y,
                fcf_eur=fcf_y,
                cumulative_fcf_eur=cumulative_fcf,
                discount_factor=df_y,
                discounted_fcf_eur=disc_fcf_y,
                cumulative_discounted_fcf_eur=cumulative_discounted_fcf,
            )
        )

    fcf_series = [row.fcf_eur for row in rows]
    npv_eur = float(npf.npv(wacc_nominal, fcf_series))
    irr_pct = compute_safe_irr_pct(fcf_series)
    payback_simple = compute_payback_years(fcf_series, wacc_nominal=None)
    payback_discounted = compute_payback_years(fcf_series, wacc_nominal=wacc_nominal)
    disc_energy_mwh, lcoe_pre_tax, lcoe_post_tax = compute_lcoe_metrics(capex, rows, wacc_nominal)
    profitability_index = 1.0 + (npv_eur / capex.total_capex_year0_eur)

    rel_csv_path = (
        cashflow_csv_path
        if cashflow_csv_path is not None
        else build_cashflow_csv_relpath(layout_id, commercial_scenario, exceedance_level)
    )
    scenario_key = f"{layout_id}_{commercial_scenario.value}_{exceedance_level.value}"

    result = ScenarioFinancialResult(
        scenario_key=scenario_key,
        layout_id=layout_id,
        commercial_scenario=commercial_scenario,
        exceedance_level=exceedance_level,
        power_kwp=float(power_kwp),
        power_kwac=float(power_kwac),
        wacc_nominal_pct=wacc_nominal * 100.0,
        total_energy_30yr_mwh=float(sum(row.energy_mwh for row in rows[1:])),
        discounted_energy_30yr_mwh=float(disc_energy_mwh),
        capex=capex,
        opex_year1=opex_year1,
        total_revenue_30yr_eur=float(sum(row.gross_revenue_eur for row in rows[1:])),
        total_ivpee_30yr_eur=float(sum(row.ivpee_tax_eur for row in rows[1:])),
        total_opex_30yr_eur=float(sum(row.total_opex_eur for row in rows[1:])),
        total_corporate_tax_30yr_eur=float(sum(row.corporate_tax_eur for row in rows[1:])),
        total_fcf_30yr_eur=float(sum(row.fcf_eur for row in rows)),
        lcoe_pre_tax_eur_per_mwh=lcoe_pre_tax,
        lcoe_eur_per_mwh=lcoe_post_tax,
        npv_eur=npv_eur,
        irr_pct=irr_pct,
        payback_simple_years=payback_simple,
        payback_discounted_years=payback_discounted,
        profitability_index=profitability_index,
        cashflow_csv_path=rel_csv_path,
    )
    return result, rows


def write_cashflow_csv(rows: Sequence[AnnualCashflowRow], output_path: Path) -> Path:
    """Exporta las filas anuales (0..30) a CSV UTF-8 con las 27 columnas exactas y cero NaN/inf."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(CASHFLOW_CSV_COLUMNS)
        for row in rows:
            dumped = row.model_dump()
            values = []
            for col in CASHFLOW_CSV_COLUMNS:
                val = dumped[col]
                if col != "year" and not np.isfinite(float(val)):
                    raise ValueError(f"Valor no finito detectado al exportar CSV en columna '{col}': {val!r}.")
                values.append(val)
            writer.writerow(values)
    return output_path


def run_phase4_cashflows(repo_root: Path) -> Phase4CashflowsIntermediate:
    """Ejecuta las 12 evaluaciones financieras B2 (2×3×2), exporta los 12 CSV y el JSON intermedio (RF-042)."""
    root = Path(repo_root)
    loaded = load_phase4_inputs(root)

    scenarios_results: list[ScenarioFinancialResult] = []
    for layout_id in ("B2_FIXED", "B2_TRACKER"):
        p3_sc = loaded.scenarios_phase3_by_layout[layout_id]
        for commercial_scenario in (
            CommercialScenarioId.PPA_10Y_MERCHANT_20Y,
            CommercialScenarioId.MERCHANT_100,
            CommercialScenarioId.AUTOCONSUMO_LOCAL,
        ):
            for exceedance_level in (ExceedanceLevel.P50, ExceedanceLevel.P90):
                rel_csv = build_cashflow_csv_relpath(layout_id, commercial_scenario, exceedance_level)
                result, rows = simulate_scenario_cashflows(
                    layout_id=layout_id,
                    structure_type=p3_sc.structure_type,
                    power_kwp=p3_sc.power_kwp,
                    power_kwac=p3_sc.power_kwac,
                    parcel_area_ha=loaded.verified_inputs.parcel_area_ha,
                    evacuation_mt_length_m=loaded.verified_inputs.evacuation_mt_length_m,
                    energy_series_mwh=loaded.energy_series_by_layout[layout_id][exceedance_level],
                    commercial_scenario=commercial_scenario,
                    exceedance_level=exceedance_level,
                    fin_defaults=loaded.fin_defaults,
                    fin_phase4=loaded.fin_phase4,
                    cashflow_csv_path=rel_csv,
                )
                write_cashflow_csv(rows, root / rel_csv)
                scenarios_results.append(result)

    intermediate = Phase4CashflowsIntermediate(
        verified_inputs=loaded.verified_inputs,
        scenarios=scenarios_results,
    )
    summary_path = root / CASHFLOWS_SUMMARY_REL_PATH
    summary_path.parent.mkdir(parents=True, exist_ok=True)
    summary_path.write_text(intermediate.model_dump_json(indent=2), encoding="utf-8")
    return intermediate
