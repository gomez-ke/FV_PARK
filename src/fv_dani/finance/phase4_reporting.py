"""Generación headless de las 4 figuras matplotlib e informe didáctico obligatorio de Fase 4 (RF-045).

Operación 100 % offline, no destructiva (no altera phase4_summary.json ni ningún artefacto de
Fases 0–3) y 100 % trazable al contrato consolidado Phase4Summary y a los CSV auditables de Fase 4.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Tuple

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
import matplotlib.ticker as mticker
import numpy as np
import pandas as pd

from fv_dani.regulatory.phase1_reporting import (
    _atomic_write_text,
    _fmt_es,
    _resolve_path,
    _verdict_badge,
)
from fv_dani.schemas import (
    CommercialScenarioId,
    ExceedanceLevel,
    GateVerdict,
    MarketAssumptionRecord,
    MonteCarloResult,
    Phase0Summary,
    Phase2Summary,
    Phase3Summary,
    Phase4Summary,
    ScenarioFinancialResult,
    TornadoAnalysisResult,
)


FIGURE_CAPEX_LCOE_REL: str = "reports/figures/04_desglose_capex_lcoe_b2.png"
FIGURE_CASHFLOWS_30Y_REL: str = "reports/figures/04_flujos_caja_acumulados_30a.png"
FIGURE_TORNADO_REL: str = "reports/figures/04_sensibilidad_tornado_van.png"
FIGURE_MONTECARLO_REL: str = "reports/figures/04_montecarlo_van_distribucion.png"

CANONICAL_FIGURE_REL_PATHS: Tuple[str, ...] = (
    FIGURE_CAPEX_LCOE_REL,
    FIGURE_CASHFLOWS_30Y_REL,
    FIGURE_TORNADO_REL,
    FIGURE_MONTECARLO_REL,
)
DIDACTIC_REPORT_REL_PATH: str = "reports/04_informe_fase4.md"
PHASE4_SUMMARY_REL_PATH: str = "data/processed/phase4_summary.json"
PHASE0_SUMMARY_REL_PATH: str = "data/processed/phase0_summary.json"
PHASE2_SUMMARY_REL_PATH: str = "data/processed/phase2_summary.json"
PHASE3_SUMMARY_REL_PATH: str = "data/processed/phase3_summary.json"

# Paleta sobria, profesional y accesible (colorblind-friendly)
_COLOR_MODULES_INV: str = "#1d4ed8"   # Azul acero
_COLOR_STRUCTURE: str = "#0f766e"     # Verde petróleo
_COLOR_BOS_CT: str = "#64748b"        # Gris pizarra
_COLOR_ENG_ICIO: str = "#f59e0b"      # Ámbar
_COLOR_EVAC: str = "#dc2626"          # Rojo coral (resalta evacuación MT 3 km)

_COLOR_FIXED: str = "#1d4ed8"         # Azul acero
_COLOR_TRACKER: str = "#0f766e"       # Verde petróleo
_COLOR_PPA: str = "#2563eb"           # Azul PPA
_COLOR_MERCHANT: str = "#7c3aed"      # Violeta Merchant
_COLOR_AUTO: str = "#059669"          # Verde esmeralda Autoconsumo
_COLOR_NEG: str = "#ef4444"           # Rojo distribución VAN < 0
_COLOR_POS: str = "#10b981"           # Verde distribución VAN >= 0
_COLOR_LOW_IN: str = "#2563eb"        # Azul entrada -20 % Tornado
_COLOR_HIGH_IN: str = "#ea580c"       # Naranja entrada +20 % Tornado
_COLOR_NEUTRAL: str = "#475569"       # Gris oscuro

_SCENARIO_LABELS_ES: Dict[CommercialScenarioId, str] = {
    CommercialScenarioId.PPA_10Y_MERCHANT_20Y: "PPA 10a + Merchant 20a",
    CommercialScenarioId.MERCHANT_100: "Merchant 100 %",
    CommercialScenarioId.AUTOCONSUMO_LOCAL: "Autoconsumo Local",
}

_TORNADO_SHORT_LABELS: Dict[str, str] = {
    "electricity_price": "Precio electricidad",
    "annual_energy": "Producción anual (30 a)",
    "plant_capex": "CAPEX planta EPC",
    "evacuation_capex": "CAPEX evacuación MT / acom.",
    "opex": "OPEX operativo anual",
    "wacc": "Tasa descuento WACC",
}


# ---------------------------------------------------------------------------
# Utilidades de formato seguro (cero 'None' literal) y carga auxiliar
# ---------------------------------------------------------------------------


def _fmt_signed_es(value: float, decimals: int = 2, suffix: str = "") -> str:
    sign = "+" if value > 0 else ""
    return f"{sign}{_fmt_es(value, decimals)}{suffix}"


def _fmt_eur(value: float, decimals: int = 2) -> str:
    return f"{_fmt_es(value, decimals)} €"


def _fmt_signed_eur(value: float, decimals: int = 2) -> str:
    return _fmt_signed_es(value, decimals, " €")


def _fmt_irr(value: Optional[float]) -> str:
    if value is None:
        return "N/A (sin TIR real)"
    return f"{_fmt_es(value, 2)} %"


def _fmt_payback(value: Optional[float]) -> str:
    if value is None:
        return "N/A (no recuperable)"
    return f"{_fmt_es(value, 2)} años"


def _fmt_lcoe(value: Optional[float]) -> str:
    if value is None:
        return "N/A"
    return f"{_fmt_es(value, 2)} €/MWh"


def _fmt_pi(value: Optional[float]) -> str:
    if value is None:
        return "N/A"
    return f"{_fmt_es(value, 2)}×"


def _fmt_assumption_value(value: float) -> str:
    abs_val = abs(float(value))
    if abs_val == 0.0:
        return _fmt_es(0.0, 2)
    if abs_val < 0.01:
        return _fmt_es(value, 4)
    if abs_val < 1.0:
        raw = f"{value:.4f}".rstrip("0")
        if raw.endswith("."):
            raw += "00"
        elif len(raw.split(".")[1]) == 1:
            raw += "0"
        return raw.replace(".", ",")
    if float(value).is_integer():
        return _fmt_es(value, 1)
    return _fmt_es(value, 3).rstrip("0").rstrip(",")


def _verdict_label(verdict: GateVerdict) -> str:
    return f"{_verdict_badge(verdict)} **{verdict.value}**"


def _escape_md_cell(text: str) -> str:
    return str(text).replace("|", "\\|").replace("\n", " ")


def _atomic_save_figure(fig: plt.Figure, target_path: Path, *, dpi: int = 160) -> Path:
    target_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = target_path.with_suffix(".png.tmp")
    fig.savefig(tmp_path, format="png", dpi=dpi, bbox_inches="tight")
    tmp_path.replace(target_path)
    return target_path


def _index_scenarios(
    summary: Phase4Summary,
) -> Dict[Tuple[str, CommercialScenarioId, ExceedanceLevel], ScenarioFinancialResult]:
    return {
        (sc.layout_id, sc.commercial_scenario, sc.exceedance_level): sc
        for sc in summary.scenarios
    }


def _assumptions_by_key(summary: Phase4Summary) -> Dict[str, MarketAssumptionRecord]:
    return {rec.parameter_key: rec for rec in summary.market_assumptions}


def _extract_price_references(
    summary: Phase4Summary,
    cashflow_dfs: Optional[Mapping[str, pd.DataFrame]] = None,
) -> Dict[str, float]:
    """Extrae dinámicamente los precios de referencia Año 1 desde market_assumptions o CSVs."""
    amap = _assumptions_by_key(summary)

    def _from_csv_year1(cs: CommercialScenarioId) -> Optional[float]:
        if not cashflow_dfs:
            return None
        for sc in summary.scenarios:
            if sc.commercial_scenario == cs and sc.exceedance_level == ExceedanceLevel.P50:
                df = cashflow_dfs.get(sc.scenario_key)
                if df is not None and len(df) > 1 and "effective_price_eur_per_mwh" in df.columns:
                    return float(df.loc[df["year"] == 1, "effective_price_eur_per_mwh"].iloc[0])
        return None

    ppa_rec = amap.get("financial_phase4.prices.ppa_price_eur_per_mwh")
    merch_rec = amap.get("financial_phase4.prices.merchant_price_eur_per_mwh")
    tariff_rec = amap.get("financial_phase4.prices.self_consumption_tariff_eur_per_mwh")
    surplus_rec = amap.get("financial_phase4.prices.self_consumption_surplus_eur_per_mwh")
    ratio_rec = amap.get("financial_phase4.prices.self_consumption_ratio")

    ppa_price = float(ppa_rec.value) if ppa_rec is not None else (_from_csv_year1(CommercialScenarioId.PPA_10Y_MERCHANT_20Y) or 0.0)
    merch_price = float(merch_rec.value) if merch_rec is not None else (_from_csv_year1(CommercialScenarioId.MERCHANT_100) or 0.0)
    if tariff_rec is not None and surplus_rec is not None and ratio_rec is not None:
        r = float(ratio_rec.value)
        auto_eff = r * float(tariff_rec.value) + (1.0 - r) * float(surplus_rec.value)
        sc_tariff = float(tariff_rec.value)
        sc_surplus = float(surplus_rec.value)
        sc_ratio = r
    else:
        auto_eff = _from_csv_year1(CommercialScenarioId.AUTOCONSUMO_LOCAL) or 0.0
        sc_tariff = auto_eff
        sc_surplus = 0.0
        sc_ratio = 1.0

    return {
        "ppa_price": ppa_price,
        "merchant_price": merch_price,
        "self_consumption_effective_price": auto_eff,
        "self_consumption_tariff": sc_tariff,
        "self_consumption_surplus": sc_surplus,
        "self_consumption_ratio": sc_ratio,
    }


def _load_cashflow_dfs(summary: Phase4Summary, repo_root: Path) -> Dict[str, pd.DataFrame]:
    dfs: Dict[str, pd.DataFrame] = {}
    for sc in summary.scenarios:
        csv_path = _resolve_path(repo_root, sc.cashflow_csv_path)
        if not csv_path.is_file():
            raise FileNotFoundError(
                f"Falta CSV de flujos de caja requerido para figuras de Fase 4 ({sc.scenario_key}): {csv_path}"
            )
        dfs[sc.scenario_key] = pd.read_csv(csv_path)
    return dfs


def _load_montecarlo_df(summary: Phase4Summary, repo_root: Path) -> pd.DataFrame:
    csv_path = _resolve_path(repo_root, summary.montecarlo_ppa.samples_csv_path)
    if not csv_path.is_file():
        raise FileNotFoundError(
            f"Falta CSV de muestras Monte Carlo requerido para figuras de Fase 4: {csv_path}"
        )
    return pd.read_csv(csv_path)


def _try_load_optional_json_matching_rc(
    repo_root: Path,
    rel_path: str,
    model_cls: Any,
    expected_rc: str,
) -> Any:
    path = repo_root / rel_path
    if not path.is_file():
        return None
    try:
        obj = model_cls.model_validate(json.loads(path.read_text(encoding="utf-8")))
        rc = obj.parcel.cadastral_reference_20 if hasattr(obj, "parcel") else obj.cadastral_reference_20
        return obj if rc == expected_rc else None
    except Exception:
        return None


def _try_load_optional_manifest(repo_root: Path, manifest_rel: str) -> Optional[Dict[str, Any]]:
    path = _resolve_path(repo_root, manifest_rel)
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


# ---------------------------------------------------------------------------
# 1. Generación headless de las 4 figuras analíticas PNG (RF-045)
# ---------------------------------------------------------------------------


def _plot_capex_and_lcoe(
    summary: Phase4Summary,
    price_refs: Mapping[str, float],
    target_path: Path,
) -> Path:
    """Figura 1: Desglose de CAPEX Año 0 (k€ y €/kWp) y comparativa de LCOE pre/post-impuestos (€/MWh)."""
    sc_idx = _index_scenarios(summary)
    vi = summary.verified_inputs
    mt_km_str = _fmt_es(vi.evacuation_mt_length_m / 1000.0, 2)

    capex_cases = [
        ("B2_FIXED\nVenta a Red", sc_idx[("B2_FIXED", CommercialScenarioId.PPA_10Y_MERCHANT_20Y, ExceedanceLevel.P50)]),
        ("B2_TRACKER\nVenta a Red", sc_idx[("B2_TRACKER", CommercialScenarioId.PPA_10Y_MERCHANT_20Y, ExceedanceLevel.P50)]),
        ("B2_FIXED\nAutoconsumo", sc_idx[("B2_FIXED", CommercialScenarioId.AUTOCONSUMO_LOCAL, ExceedanceLevel.P50)]),
        ("B2_TRACKER\nAutoconsumo", sc_idx[("B2_TRACKER", CommercialScenarioId.AUTOCONSUMO_LOCAL, ExceedanceLevel.P50)]),
    ]

    fig, (ax_cap, ax_lcoe) = plt.subplots(
        nrows=1,
        ncols=2,
        figsize=(15.5, 6.4),
        layout="constrained",
    )
    try:
        # Panel (a): Barras apiladas CAPEX Año 0 (k€)
        x_cap = np.arange(len(capex_cases))
        w_cap = 0.54
        mod_inv = np.array([(s.capex.modules_eur + s.capex.inverters_eur) / 1000.0 for _, s in capex_cases])
        struct = np.array([s.capex.structure_eur / 1000.0 for _, s in capex_cases])
        bos_ct = np.array([(s.capex.bos_civil_fencing_eur + s.capex.ct_transformer_eur) / 1000.0 for _, s in capex_cases])
        eng_icio = np.array([(s.capex.engineering_dev_eur + s.capex.contingency_eur + s.capex.icio_tax_eur) / 1000.0 for _, s in capex_cases])
        evac = np.array([s.capex.evacuation_total_eur / 1000.0 for _, s in capex_cases])
        totals = np.array([s.capex.total_capex_year0_eur / 1000.0 for _, s in capex_cases])

        b1 = mod_inv
        b2 = b1 + struct
        b3 = b2 + bos_ct
        b4 = b3 + eng_icio

        ax_cap.bar(x_cap, mod_inv, width=w_cap, color=_COLOR_MODULES_INV, alpha=0.92, label="Módulos + Inversores")
        ax_cap.bar(x_cap, struct, width=w_cap, bottom=b1, color=_COLOR_STRUCTURE, alpha=0.92, label="Estructura (Fija / Seguidor)")
        ax_cap.bar(x_cap, bos_ct, width=w_cap, bottom=b2, color=_COLOR_BOS_CT, alpha=0.90, label="BOS, Obra Civil y CT BT/MT")
        ax_cap.bar(x_cap, eng_icio, width=w_cap, bottom=b3, color=_COLOR_ENG_ICIO, alpha=0.90, label="Ingeniería, Contingencia e ICIO")
        ax_cap.bar(
            x_cap,
            evac,
            width=w_cap,
            bottom=b4,
            color=_COLOR_EVAC,
            alpha=0.92,
            label=f"Evacuación MT ({mt_km_str} km) + CSM / Acometida",
        )

        max_cap = max(float(np.max(totals)), 1.0)
        ax_cap.set_ylim(0.0, max_cap * 1.24)
        for i, (_, sc) in enumerate(capex_cases):
            ax_cap.text(
                x_cap[i],
                totals[i] + max_cap * 0.02,
                f"{_fmt_es(totals[i], 1)} k€\n({_fmt_es(sc.capex.total_capex_eur_per_kwp, 0)} €/kWp)",
                ha="center",
                va="bottom",
                fontsize=8.3,
                fontweight="bold",
                color="#0f172a",
            )
            if sc.capex.evacuation_share_of_capex_pct >= 12.0:
                ax_cap.text(
                    x_cap[i],
                    b4[i] + evac[i] / 2.0,
                    f"{_fmt_es(evac[i], 1)} k€\n({_fmt_es(sc.capex.evacuation_share_of_capex_pct, 1)} %)",
                    ha="center",
                    va="center",
                    fontsize=8.1,
                    fontweight="bold",
                    color="#ffffff",
                )

        ax_cap.set_xticks(x_cap)
        ax_cap.set_xticklabels([lbl for lbl, _ in capex_cases], fontsize=9.0, fontweight="bold")
        ax_cap.set_ylabel("CAPEX inicial Año 0 (k€)", fontsize=10.2, fontweight="bold")
        ax_cap.set_title(
            f"(a) Desglose CAPEX Año 0 — Peso de Evacuación MT ({mt_km_str} km)",
            fontsize=10.8,
            fontweight="bold",
        )
        ax_cap.yaxis.set_major_formatter(mticker.FuncFormatter(lambda x, _p: _fmt_es(x, 0)))
        ax_cap.grid(axis="y", linestyle="--", alpha=0.35)
        ax_cap.legend(loc="upper right", frameon=True, fontsize=8.0)

        # Panel (b): Comparativa de LCOE pre-impuestos vs. total post-impuestos (P50)
        lcoe_scenarios = [
            CommercialScenarioId.PPA_10Y_MERCHANT_20Y,
            CommercialScenarioId.MERCHANT_100,
            CommercialScenarioId.AUTOCONSUMO_LOCAL,
        ]
        x_lcoe = np.arange(len(lcoe_scenarios))
        w_l = 0.19
        offsets = (-1.5 * w_l, -0.5 * w_l, 0.5 * w_l, 1.5 * w_l)

        series_specs = [
            ("B2_FIXED", True, _COLOR_FIXED, 0.42, "B2_FIXED LCOE pre-imp."),
            ("B2_FIXED", False, _COLOR_FIXED, 0.92, "B2_FIXED LCOE total (post-imp.)"),
            ("B2_TRACKER", True, _COLOR_TRACKER, 0.42, "B2_TRACKER LCOE pre-imp."),
            ("B2_TRACKER", False, _COLOR_TRACKER, 0.92, "B2_TRACKER LCOE total (post-imp.)"),
        ]

        max_lcoe_val = max(
            price_refs["ppa_price"],
            price_refs["merchant_price"],
            price_refs["self_consumption_effective_price"],
            10.0,
        )
        for (lid, is_pre, col, alpha, lbl), dx in zip(series_specs, offsets):
            vals: List[float] = []
            raw_opt: List[Optional[float]] = []
            for cs in lcoe_scenarios:
                sc = sc_idx[(lid, cs, ExceedanceLevel.P50)]
                v = sc.lcoe_pre_tax_eur_per_mwh if is_pre else sc.lcoe_eur_per_mwh
                raw_opt.append(v)
                vals.append(float(v) if v is not None else 0.0)
            if vals:
                max_lcoe_val = max(max_lcoe_val, max(vals))
            bars = ax_lcoe.bar(
                x_lcoe + dx,
                vals,
                width=w_l,
                color=col,
                alpha=alpha,
                edgecolor="#1e293b",
                linewidth=0.5,
                label=lbl,
            )
            for bar, v_opt in zip(bars, raw_opt):
                h = bar.get_height()
                txt = _fmt_es(v_opt, 1) if v_opt is not None else "N/A"
                ax_lcoe.text(
                    bar.get_x() + bar.get_width() / 2.0,
                    h + max_lcoe_val * 0.015,
                    txt,
                    ha="center",
                    va="bottom",
                    fontsize=7.3,
                    rotation=90 if len(txt) > 5 else 0,
                    fontweight="bold" if not is_pre else "normal",
                    color="#0f172a",
                )

        # Líneas horizontales de precios de referencia Año 1 (dinámicos)
        ref_lines = [
            (price_refs["self_consumption_effective_price"], _COLOR_AUTO, "-.", f"Autoconsumo ef. Año 1 ({_fmt_es(price_refs['self_consumption_effective_price'], 1)} €/MWh)"),
            (price_refs["ppa_price"], _COLOR_PPA, "--", f"PPA Año 1–{vi.ppa_duration_years} ({_fmt_es(price_refs['ppa_price'], 1)} €/MWh)"),
            (price_refs["merchant_price"], _COLOR_MERCHANT, ":", f"Merchant Año 1 ({_fmt_es(price_refs['merchant_price'], 1)} €/MWh)"),
        ]
        for ref_v, ref_c, ref_ls, ref_lbl in ref_lines:
            if ref_v > 0.0:
                ax_lcoe.axhline(ref_v, color=ref_c, linestyle=ref_ls, linewidth=1.7, label=ref_lbl)

        ax_lcoe.set_ylim(0.0, max_lcoe_val * 1.28)
        ax_lcoe.set_xticks(x_lcoe)
        ax_lcoe.set_xticklabels([_SCENARIO_LABELS_ES[cs] for cs in lcoe_scenarios], fontsize=9.0, fontweight="bold")
        ax_lcoe.set_ylabel("Coste nivelado de la energía — LCOE (€/MWh)", fontsize=10.2, fontweight="bold")
        ax_lcoe.set_title(
            f"(b) LCOE Pre y Post-Impuestos (P50, WACC {_fmt_es(vi.wacc_nominal_pct, 2)} %) vs. Precios",
            fontsize=10.8,
            fontweight="bold",
        )
        ax_lcoe.grid(axis="y", linestyle="--", alpha=0.35)
        ax_lcoe.legend(loc="upper right", frameon=True, fontsize=7.6, ncol=1)

        fig.suptitle(
            f"Estructura de Inversión (CAPEX) y Competitividad LCOE en B2 — {summary.cadastral_reference_20}",
            fontsize=12.4,
            fontweight="bold",
        )
        return _atomic_save_figure(fig, target_path, dpi=160)
    finally:
        plt.close(fig)


def _plot_cashflows_30y(
    summary: Phase4Summary,
    cashflow_dfs: Mapping[str, pd.DataFrame],
    target_path: Path,
) -> Path:
    """Figura 2: Flujos de caja acumulados descontados (Años 0..30) y FCFF anual B2_TRACKER."""
    sc_idx = _index_scenarios(summary)
    vi = summary.verified_inputs
    lifetime = vi.lifetime_years

    trk_ppa_p50 = sc_idx[("B2_TRACKER", CommercialScenarioId.PPA_10Y_MERCHANT_20Y, ExceedanceLevel.P50)]
    trk_auto_p50 = sc_idx[("B2_TRACKER", CommercialScenarioId.AUTOCONSUMO_LOCAL, ExceedanceLevel.P50)]
    inv_rep_yr = trk_ppa_p50.capex.inverter_replacement_year

    fig, (ax_cum, ax_ann) = plt.subplots(
        nrows=1,
        ncols=2,
        figsize=(15.5, 6.2),
        layout="constrained",
    )
    try:
        # Panel (a): Curvas acumuladas descontadas P50 (sólida) y banda P90 (discontinua)
        curve_specs = [
            ("B2_TRACKER", CommercialScenarioId.AUTOCONSUMO_LOCAL, _COLOR_AUTO, 2.4, "B2_TRACKER Autoconsumo"),
            ("B2_FIXED", CommercialScenarioId.AUTOCONSUMO_LOCAL, "#14b8a6", 1.7, "B2_FIXED Autoconsumo"),
            ("B2_TRACKER", CommercialScenarioId.PPA_10Y_MERCHANT_20Y, _COLOR_PPA, 2.2, "B2_TRACKER PPA+Merchant"),
            ("B2_FIXED", CommercialScenarioId.PPA_10Y_MERCHANT_20Y, "#60a5fa", 1.6, "B2_FIXED PPA+Merchant"),
            ("B2_TRACKER", CommercialScenarioId.MERCHANT_100, _COLOR_MERCHANT, 1.8, "B2_TRACKER Merchant 100 %"),
            ("B2_FIXED", CommercialScenarioId.MERCHANT_100, "#a78bfa", 1.4, "B2_FIXED Merchant 100 %"),
        ]

        for lid, cs, color, lw, lbl in curve_specs:
            sc_p50 = sc_idx[(lid, cs, ExceedanceLevel.P50)]
            sc_p90 = sc_idx[(lid, cs, ExceedanceLevel.P90)]
            df50 = cashflow_dfs[sc_p50.scenario_key]
            df90 = cashflow_dfs[sc_p90.scenario_key]
            yrs = df50["year"].to_numpy(dtype=float)
            c50 = df50["cumulative_discounted_fcf_eur"].to_numpy(dtype=float) / 1000.0
            c90 = df90["cumulative_discounted_fcf_eur"].to_numpy(dtype=float) / 1000.0

            pb_txt = (
                f"PB desc. {_fmt_es(sc_p50.payback_discounted_years, 1)} a"
                if sc_p50.payback_discounted_years is not None
                else "PB desc. N/A"
            )
            ax_cum.plot(yrs, c50, color=color, linewidth=lw, label=f"{lbl} P50 ({pb_txt})")
            ax_cum.plot(yrs, c90, color=color, linewidth=max(lw * 0.65, 1.0), linestyle="--", alpha=0.72)
            ax_cum.fill_between(yrs, c90, c50, color=color, alpha=0.08)

        ax_cum.axhline(0.0, color="#0f172a", linestyle="--", linewidth=1.3, label="Umbral recuperación (VAN = 0 k€)")
        ax_cum.axvline(
            inv_rep_yr,
            color=_COLOR_EVAC,
            linestyle=":",
            linewidth=1.4,
            label=f"Reposición inversores (Año {inv_rep_yr})",
        )

        # Cajetín didáctico con resumen Payback y TIR (sin imprimir 'None')
        info_lines = [
            f"B2_TRACKER P50 (trazo sólido · P90 discontinuo):",
            f"• Autoconsumo: VAN {_fmt_signed_es(trk_auto_p50.npv_eur / 1000.0, 1)} k€ | TIR {_fmt_irr(trk_auto_p50.irr_pct)} | PB {_fmt_payback(trk_auto_p50.payback_discounted_years)}",
            f"• PPA+Merchant: VAN {_fmt_signed_es(trk_ppa_p50.npv_eur / 1000.0, 1)} k€ | TIR {_fmt_irr(trk_ppa_p50.irr_pct)} | PB {_fmt_payback(trk_ppa_p50.payback_discounted_years)}",
        ]
        ax_cum.text(
            0.98,
            0.44,
            "\n".join(info_lines),
            transform=ax_cum.transAxes,
            fontsize=7.6,
            va="center",
            ha="right",
            bbox={"boxstyle": "round,pad=0.35", "facecolor": "#ffffff", "edgecolor": "#cbd5e1", "alpha": 0.94},
        )

        ax_cum.set_xlim(0, lifetime)
        ax_cum.set_xticks([0, 5, 10, 15, 20, 25, lifetime])
        ax_cum.set_xlabel("Año del proyecto (0 = inversión inicial)", fontsize=10.0, fontweight="bold")
        ax_cum.set_ylabel("Flujo de caja acumulado descontado (k€)", fontsize=10.0, fontweight="bold")
        ax_cum.set_title(
            f"(a) Curvas Acumuladas Descontadas (WACC {_fmt_es(vi.wacc_nominal_pct, 2)} % · P50 y P90)",
            fontsize=10.6,
            fontweight="bold",
        )
        ax_cum.yaxis.set_major_formatter(mticker.FuncFormatter(lambda x, _p: _fmt_es(x, 0)))
        ax_cum.grid(True, linestyle="--", alpha=0.35)
        ax_cum.legend(loc="upper left", frameon=True, fontsize=7.5)

        # Panel (b): Flujo de caja anual operativo FCFF (Años 1..30) para B2_TRACKER (PPA vs Autoconsumo)
        df_ppa = cashflow_dfs[trk_ppa_p50.scenario_key]
        df_auto = cashflow_dfs[trk_auto_p50.scenario_key]
        op_ppa = df_ppa.loc[df_ppa["year"] >= 1]
        op_auto = df_auto.loc[df_auto["year"] >= 1]
        yrs_op = op_ppa["year"].to_numpy(dtype=float)
        fcf_ppa_k = op_ppa["fcf_eur"].to_numpy(dtype=float) / 1000.0
        fcf_auto_k = op_auto["fcf_eur"].to_numpy(dtype=float) / 1000.0

        bw = 0.40
        ax_ann.bar(
            yrs_op - bw / 2.0,
            fcf_ppa_k,
            width=bw,
            color=_COLOR_PPA,
            alpha=0.88,
            label=f"B2_TRACKER PPA+Merchant (P50)",
        )
        ax_ann.bar(
            yrs_op + bw / 2.0,
            fcf_auto_k,
            width=bw,
            color=_COLOR_AUTO,
            alpha=0.88,
            label=f"B2_TRACKER Autoconsumo Local (P50)",
        )
        ax_ann.axhline(0.0, color="#0f172a", linewidth=1.1)
        ax_ann.axvline(
            inv_rep_yr,
            color=_COLOR_EVAC,
            linestyle=":",
            linewidth=1.5,
            label=(
                f"Reposición inversores Año {inv_rep_yr} "
                f"(-{_fmt_es(trk_ppa_p50.capex.inverter_replacement_nominal_eur / 1000.0, 1)} k€ nom.)"
            ),
        )
        ax_ann.set_xlim(0.2, lifetime + 0.8)
        ax_ann.set_xticks([1, 5, 10, 15, 20, 25, lifetime])
        ax_ann.set_xlabel("Año operativo (1 a 30)", fontsize=10.0, fontweight="bold")
        ax_ann.set_ylabel("Flujo de caja libre anual FCFF (k€/año)", fontsize=10.0, fontweight="bold")
        ax_ann.set_title(
            "(b) Flujo de Caja Anual FCFF (B2_TRACKER P50) — PPA vs. Autoconsumo",
            fontsize=10.6,
            fontweight="bold",
        )
        ax_ann.yaxis.set_major_formatter(mticker.FuncFormatter(lambda x, _p: _fmt_es(x, 0)))
        ax_ann.grid(axis="y", linestyle="--", alpha=0.35)
        ax_ann.legend(loc="upper left", frameon=True, fontsize=8.0)

        fig.suptitle(
            f"Evolución de Flujos de Caja a {lifetime} Años y Recuperación de Inversión — {summary.cadastral_reference_20}",
            fontsize=12.4,
            fontweight="bold",
        )
        return _atomic_save_figure(fig, target_path, dpi=160)
    finally:
        plt.close(fig)


def _plot_tornado_panel(ax: plt.Axes, tornado: TornadoAnalysisResult, title: str) -> None:
    items = tornado.items
    base_k = tornado.base_npv_eur / 1000.0
    delta_txt = _fmt_es(tornado.delta_pct, 0)

    labels = [_TORNADO_SHORT_LABELS.get(it.variable_key, it.variable_label) for it in items]
    y_pos = np.arange(len(items))

    low_k = np.array([it.npv_low_input_eur / 1000.0 for it in items])
    high_k = np.array([it.npv_high_input_eur / 1000.0 for it in items])
    swings_k = np.array([it.swing_eur / 1000.0 for it in items])

    bar_h = 0.58
    ax.barh(
        y_pos,
        low_k - base_k,
        left=base_k,
        height=bar_h,
        color=_COLOR_LOW_IN,
        alpha=0.88,
        edgecolor="#1e293b",
        linewidth=0.5,
        label=f"Entrada -{delta_txt} %",
    )
    ax.barh(
        y_pos,
        high_k - base_k,
        left=base_k,
        height=bar_h,
        color=_COLOR_HIGH_IN,
        alpha=0.88,
        edgecolor="#1e293b",
        linewidth=0.5,
        label=f"Entrada +{delta_txt} %",
    )
    ax.axvline(base_k, color="#0f172a", linewidth=1.6, label=f"VAN base ({_fmt_signed_es(base_k, 1)} k€)")

    all_x = np.concatenate([low_k, high_k, np.array([base_k])])
    x_min = float(np.min(all_x))
    x_max = float(np.max(all_x))
    span = max(x_max - x_min, 10.0)

    if x_min - span * 0.12 <= 0.0 <= x_max + span * 0.12:
        ax.axvline(0.0, color=_COLOR_EVAC, linestyle="--", linewidth=1.2, alpha=0.85, label="VAN = 0 k€")

    ax.set_xlim(x_min - span * 0.12, x_max + span * 0.34)
    for i, sw_k in enumerate(swings_k):
        right_edge = max(low_k[i], high_k[i], base_k)
        ax.text(
            right_edge + span * 0.025,
            y_pos[i],
            f"Δ = {_fmt_es(sw_k, 1)} k€",
            va="center",
            ha="left",
            fontsize=8.2,
            fontweight="bold",
            color="#0f172a",
        )

    ax.set_yticks(y_pos)
    ax.set_yticklabels(labels, fontsize=9.0, fontweight="bold")
    ax.invert_yaxis()
    ax.set_xlabel("VAN del proyecto (k€)", fontsize=10.0, fontweight="bold")
    ax.set_title(title, fontsize=10.6, fontweight="bold")
    ax.xaxis.set_major_formatter(mticker.FuncFormatter(lambda x, _p: _fmt_es(x, 0)))
    ax.grid(axis="x", linestyle="--", alpha=0.35)
    ax.legend(loc="lower right", frameon=True, fontsize=7.8)


def _plot_tornado_sensitivity(summary: Phase4Summary, target_path: Path) -> Path:
    """Figura 3: Diagrama Tornado univariante (±20 %) sobre VAN para PPA vs. Autoconsumo (B2_TRACKER)."""
    fig, (ax_left, ax_right) = plt.subplots(
        nrows=1,
        ncols=2,
        figsize=(15.8, 6.0),
        layout="constrained",
    )
    try:
        delta_txt = _fmt_es(summary.tornado_ppa.delta_pct, 0)
        _plot_tornado_panel(
            ax_left,
            summary.tornado_ppa,
            f"(a) Venta a Red: PPA 10a + Merchant 20a ({summary.tornado_ppa.layout_id})",
        )
        _plot_tornado_panel(
            ax_right,
            summary.tornado_autoconsumo,
            f"(b) Sensibilidad: Autoconsumo Local ({summary.tornado_autoconsumo.layout_id})",
        )
        fig.suptitle(
            f"Análisis de Sensibilidad Univariante (Tornado ±{delta_txt} % sobre VAN) — {summary.cadastral_reference_20}",
            fontsize=12.4,
            fontweight="bold",
        )
        return _atomic_save_figure(fig, target_path, dpi=160)
    finally:
        plt.close(fig)


def _plot_montecarlo_panel(
    ax: plt.Axes,
    samples_eur: np.ndarray,
    mc: MonteCarloResult,
    title: str,
) -> None:
    arr_k = np.asarray(samples_eur, dtype=float) / 1000.0
    arr_k = arr_k[np.isfinite(arr_k)]
    min_k = float(np.min(arr_k))
    max_k = float(np.max(arr_k))

    if max_k - min_k < 1e-6:
        # Distribución degenerada (std == 0): bins explícitos alrededor del punto constante
        half_w = max(abs(min_k) * 0.05, 5.0)
        bins = np.linspace(min_k - half_w, min_k + half_w, 15)
    else:
        bins = np.linspace(min_k, max_k, 45)

    counts, edges, patches = ax.hist(
        arr_k,
        bins=bins,
        edgecolor="#1e293b",
        linewidth=0.35,
        alpha=0.82,
    )
    for patch, left_e, right_e in zip(patches, edges[:-1], edges[1:]):
        center = 0.5 * (left_e + right_e)
        patch.set_facecolor(_COLOR_POS if center >= 0.0 else _COLOR_NEG)

    p10_k = mc.npv_stats.p10 / 1000.0
    p50_k = mc.npv_stats.p50 / 1000.0
    p90_k = mc.npv_stats.p90 / 1000.0
    mean_k = mc.npv_stats.mean / 1000.0

    ax.axvline(0.0, color="#0f172a", linestyle="--", linewidth=1.8, label="Umbral VAN = 0 k€")
    ax.axvline(p10_k, color="#b91c1c", linestyle=":", linewidth=1.5, label=f"P10: {_fmt_signed_es(p10_k, 1)} k€")
    ax.axvline(p50_k, color="#1d4ed8", linestyle="-", linewidth=2.0, label=f"P50: {_fmt_signed_es(p50_k, 1)} k€")
    ax.axvline(p90_k, color="#047857", linestyle=":", linewidth=1.5, label=f"P90: {_fmt_signed_es(p90_k, 1)} k€")

    # Garantiza visibilidad didáctica del umbral 0 k€ sin distorsionar en exceso la escala
    x_lo = min(min_k, 0.0)
    x_hi = max(max_k, 0.0)
    pad = max((x_hi - x_lo) * 0.08, 10.0)
    ax.set_xlim(x_lo - pad, x_hi + pad)
    max_cnt = max(float(np.max(counts)), 1.0)
    ax.set_ylim(0.0, max_cnt * 1.24)

    if mc.irr_stats is not None:
        irr_line = f"TIR P50: {_fmt_es(mc.irr_stats.p50, 2)} % ({_fmt_es(mc.valid_irr_count, 0)}/{_fmt_es(mc.n_iterations, 0)} vál.)"
    else:
        irr_line = f"TIR: N/A (0/{_fmt_es(mc.n_iterations, 0)} válidas)"

    box_text = "\n".join(
        [
            f"N = {_fmt_es(mc.n_iterations, 0)} (seed={mc.seed}) · σ_E = {_fmt_es(mc.energy_sigma_used_pct, 2)} %",
            f"Media VAN: {_fmt_signed_es(mean_k, 1)} k€ (σ = {_fmt_es(mc.npv_stats.std / 1000.0, 1)} k€)",
            f"P(VAN > 0): {_fmt_es(mc.prob_npv_positive_pct, 2)} % | P(TIR > WACC): {_fmt_es(mc.prob_irr_gt_wacc_pct, 2)} %",
            irr_line,
        ]
    )
    box_x = 0.03 if p50_k >= 0.0 else 0.97
    box_ha = "left" if p50_k >= 0.0 else "right"
    ax.text(
        box_x,
        0.97,
        box_text,
        transform=ax.transAxes,
        va="top",
        ha=box_ha,
        fontsize=7.9,
        bbox={"boxstyle": "round,pad=0.35", "facecolor": "#ffffff", "edgecolor": "#94a3b8", "alpha": 0.95},
    )

    ax.set_xlabel("Valor Actual Neto — VAN (k€)", fontsize=10.0, fontweight="bold")
    ax.set_ylabel("Frecuencia (n.º de simulaciones)", fontsize=10.0, fontweight="bold")
    ax.set_title(title, fontsize=10.6, fontweight="bold")
    ax.xaxis.set_major_formatter(mticker.FuncFormatter(lambda x, _p: _fmt_es(x, 0)))
    ax.grid(axis="y", linestyle="--", alpha=0.35)
    ax.legend(loc="upper left" if box_ha == "right" else "upper right", frameon=True, fontsize=7.8)


def _plot_montecarlo_distributions(
    summary: Phase4Summary,
    mc_df: pd.DataFrame,
    target_path: Path,
) -> Path:
    """Figura 4: Histogramas de distribución del VAN en Monte Carlo (PPA vs. Autoconsumo)."""
    fig, (ax_left, ax_right) = plt.subplots(
        nrows=1,
        ncols=2,
        figsize=(15.5, 6.0),
        layout="constrained",
    )
    try:
        _plot_montecarlo_panel(
            ax_left,
            mc_df["ppa_npv_eur"].to_numpy(dtype=float),
            summary.montecarlo_ppa,
            f"(a) Venta a Red: PPA 10a + Merchant 20a ({summary.montecarlo_ppa.layout_id})",
        )
        _plot_montecarlo_panel(
            ax_right,
            mc_df["autoconsumo_npv_eur"].to_numpy(dtype=float),
            summary.montecarlo_autoconsumo,
            f"(b) Sensibilidad: Autoconsumo Local ({summary.montecarlo_autoconsumo.layout_id})",
        )
        fig.suptitle(
            f"Simulación Probabilística de Monte Carlo del VAN (N = {_fmt_es(summary.montecarlo_ppa.n_iterations, 0)} iteraciones) — "
            f"{summary.cadastral_reference_20}",
            fontsize=12.4,
            fontweight="bold",
        )
        return _atomic_save_figure(fig, target_path, dpi=160)
    finally:
        plt.close(fig)


def generate_phase4_figures(
    phase4_summary: Phase4Summary,
    repo_root: Path,
    *,
    cashflow_dfs: Optional[Mapping[str, pd.DataFrame]] = None,
    mc_samples_df: Optional[pd.DataFrame] = None,
) -> List[Path]:
    """Genera las 4 figuras PNG canónicas de Fase 4 en modo headless (Agg) y cierra todas las figuras."""
    root = Path(repo_root).resolve()
    cf_dfs = cashflow_dfs if cashflow_dfs is not None else _load_cashflow_dfs(phase4_summary, root)
    mc_df = mc_samples_df if mc_samples_df is not None else _load_montecarlo_df(phase4_summary, root)
    price_refs = _extract_price_references(phase4_summary, cf_dfs)

    p_capex_lcoe = _plot_capex_and_lcoe(phase4_summary, price_refs, root / FIGURE_CAPEX_LCOE_REL)
    p_cashflows = _plot_cashflows_30y(phase4_summary, cf_dfs, root / FIGURE_CASHFLOWS_30Y_REL)
    p_tornado = _plot_tornado_sensitivity(phase4_summary, root / FIGURE_TORNADO_REL)
    p_montecarlo = _plot_montecarlo_distributions(phase4_summary, mc_df, root / FIGURE_MONTECARLO_REL)

    return [p_capex_lcoe, p_cashflows, p_tornado, p_montecarlo]


# ---------------------------------------------------------------------------
# 2. Informe Didáctico Obligatorio de Fase 4 (AGENTS.md §1, RF-045)
# ---------------------------------------------------------------------------


def _render_tornado_table(tornado: TornadoAnalysisResult) -> str:
    rows: List[str] = [
        f"| Pos. | Clave (`variable_key`) | Palanca Perturbada (`±{_fmt_es(tornado.delta_pct, 0)} %`) | VAN Entrada Baja (`-{_fmt_es(tornado.delta_pct, 0)} %`) | VAN Entrada Alta (`+{_fmt_es(tornado.delta_pct, 0)} %`) | Amplitud Total (`swing`) |",
        "| :---: | :--- | :--- | ---: | ---: | ---: |",
    ]
    for idx, it in enumerate(tornado.items, start=1):
        rows.append(
            f"| {idx} | `{it.variable_key}` | {it.variable_label} | "
            f"{_fmt_signed_eur(it.npv_low_input_eur, 2)} | "
            f"{_fmt_signed_eur(it.npv_high_input_eur, 2)} | "
            f"**{_fmt_eur(it.swing_eur, 2)}** |"
        )
    return "\n".join(rows)


def _render_gate4_criteria_table(criteria: List[Any]) -> str:
    rows: List[str] = [
        "| # | Criterio Económico-Financiero | Valor Medido | Umbral / Referencia | Veredicto | Justificación |",
        "| :---: | :--- | :--- | :--- | :---: | :--- |",
    ]
    for idx, crit in enumerate(criteria, start=1):
        rows.append(
            f"| {idx} | **{_escape_md_cell(crit.criterion_name)}** | "
            f"{_escape_md_cell(crit.measured_value)} | "
            f"{_escape_md_cell(crit.threshold_reference)} | "
            f"{_verdict_label(crit.verdict)} | "
            f"{_escape_md_cell(crit.justification)} |"
        )
    return "\n".join(rows)


def _render_mc_irr_row(label: str, mc: MonteCarloResult) -> str:
    if mc.irr_stats is None:
        return (
            f"| {label} | N/A (sin TIR real) | N/A | N/A | N/A | N/A | "
            f"0 / {_fmt_es(mc.n_iterations, 0)} válidas ({_fmt_es(mc.invalid_irr_count, 0)} sin raíz única) |"
        )
    st = mc.irr_stats
    return (
        f"| {label} | **{_fmt_es(st.mean, 2)} %** | {_fmt_es(st.std, 2)} % | "
        f"{_fmt_es(st.p10, 2)} % | **{_fmt_es(st.p50, 2)} %** | {_fmt_es(st.p90, 2)} % | "
        f"{_fmt_es(mc.valid_irr_count, 0)} / {_fmt_es(mc.n_iterations, 0)} válidas "
        f"({_fmt_es(mc.invalid_irr_count, 0)} excluidas) |"
    )


def generate_phase4_didactic_report(
    phase4_summary: Phase4Summary,
    repo_root: Path,
    *,
    manifest_payload: Optional[Dict[str, Any]] = None,
) -> Path:
    """Redacta el informe didáctico obligatorio reports/04_informe_fase4.md (100 % dinámico, cero 'None')."""
    root = Path(repo_root).resolve()
    vi = phase4_summary.verified_inputs
    gate4 = phase4_summary.gate4
    sc_idx = _index_scenarios(phase4_summary)
    amap = _assumptions_by_key(phase4_summary)
    price_refs = _extract_price_references(phase4_summary)

    # Escenarios clave P50 y P90
    fix_ppa_50 = sc_idx[("B2_FIXED", CommercialScenarioId.PPA_10Y_MERCHANT_20Y, ExceedanceLevel.P50)]
    trk_ppa_50 = sc_idx[("B2_TRACKER", CommercialScenarioId.PPA_10Y_MERCHANT_20Y, ExceedanceLevel.P50)]
    trk_ppa_90 = sc_idx[("B2_TRACKER", CommercialScenarioId.PPA_10Y_MERCHANT_20Y, ExceedanceLevel.P90)]
    trk_mer_50 = sc_idx[("B2_TRACKER", CommercialScenarioId.MERCHANT_100, ExceedanceLevel.P50)]
    fix_auto_50 = sc_idx[("B2_FIXED", CommercialScenarioId.AUTOCONSUMO_LOCAL, ExceedanceLevel.P50)]
    trk_auto_50 = sc_idx[("B2_TRACKER", CommercialScenarioId.AUTOCONSUMO_LOCAL, ExceedanceLevel.P50)]
    trk_auto_90 = sc_idx[("B2_TRACKER", CommercialScenarioId.AUTOCONSUMO_LOCAL, ExceedanceLevel.P90)]

    # Lectura opcional de resúmenes previos (solo si pertenecen a la misma referencia catastral)
    p0: Optional[Phase0Summary] = _try_load_optional_json_matching_rc(
        root, PHASE0_SUMMARY_REL_PATH, Phase0Summary, phase4_summary.cadastral_reference_20
    )
    p2: Optional[Phase2Summary] = _try_load_optional_json_matching_rc(
        root, PHASE2_SUMMARY_REL_PATH, Phase2Summary, phase4_summary.cadastral_reference_20
    )
    p3: Optional[Phase3Summary] = _try_load_optional_json_matching_rc(
        root, PHASE3_SUMMARY_REL_PATH, Phase3Summary, phase4_summary.cadastral_reference_20
    )
    manifest = (
        manifest_payload
        if manifest_payload is not None
        else _try_load_optional_manifest(root, phase4_summary.inputs_manifest_path)
    )

    rel_figs = [Path(fp).relative_to("reports").as_posix() for fp in phase4_summary.figure_paths]
    fig_capex_lcoe, fig_cashflows, fig_tornado, fig_montecarlo = rel_figs

    mt_km = vi.evacuation_mt_length_m / 1000.0
    inv_rep_yr = trk_ppa_50.capex.inverter_replacement_year
    inflation_pct = float(amap["financial_phase4.opex.inflation_pct"].value) if "financial_phase4.opex.inflation_pct" in amap else 2.0
    dep_years = int(round(float(amap["financial_phase4.tax.depreciation_years"].value))) if "financial_phase4.tax.depreciation_years" in amap else 20
    icio_rate_pct = (
        float(amap["financial_phase4.capex.icio_tax_rate"].value) * 100.0
        if "financial_phase4.capex.icio_tax_rate" in amap
        else (trk_ppa_50.capex.icio_tax_eur / trk_ppa_50.capex.icio_base_pem_eur * 100.0 if trk_ppa_50.capex.icio_base_pem_eur > 0 else 0.0)
    )
    icio_pem_pct = (
        float(amap["financial_phase4.capex.icio_pem_eligible_share"].value) * 100.0
        if "financial_phase4.capex.icio_pem_eligible_share" in amap
        else 75.0
    )
    mt_eur_m = (
        float(amap["financial_phase4.capex.mt_line_eur_per_m"].value)
        if "financial_phase4.capex.mt_line_eur_per_m" in amap
        else (trk_ppa_50.capex.evacuation_mt_line_eur / vi.evacuation_mt_length_m if vi.evacuation_mt_length_m > 0 else 0.0)
    )
    land_lease_ha = (
        float(amap["financial_phase4.opex.land_lease_eur_per_ha_yr"].value)
        if "financial_phase4.opex.land_lease_eur_per_ha_yr" in amap
        else 0.0
    )
    land_lease_min = (
        float(amap["financial_phase4.opex.land_lease_min_eur_yr"].value)
        if "financial_phase4.opex.land_lease_min_eur_yr" in amap
        else trk_ppa_50.opex_year1.land_lease_eur
    )
    sc_ratio_pct = price_refs["self_consumption_ratio"] * 100.0

    # Tabla completa de los 12 escenarios (2 layouts x 3 comerciales x 2 P50/P90)
    scenario_rows: List[str] = []
    for sc in phase4_summary.scenarios:
        scenario_rows.append(
            f"| `{sc.layout_id}` | `{sc.commercial_scenario.value}` | **{sc.exceedance_level.value}** | "
            f"{_fmt_es(sc.total_energy_30yr_mwh, 2)} | {_fmt_eur(sc.capex.total_capex_year0_eur, 2)} | "
            f"{_fmt_eur(sc.opex_year1.total_opex_year1_eur, 2)} | {_fmt_lcoe(sc.lcoe_pre_tax_eur_per_mwh)} | "
            f"**{_fmt_lcoe(sc.lcoe_eur_per_mwh)}** | **{_fmt_signed_eur(sc.npv_eur, 2)}** | "
            f"{_fmt_irr(sc.irr_pct)} | {_fmt_payback(sc.payback_simple_years)} | "
            f"{_fmt_payback(sc.payback_discounted_years)} | {_fmt_pi(sc.profitability_index)} |"
        )

    # Tabla comparativa directa B2_FIXED vs B2_TRACKER
    comp_rows: List[str] = []
    for item in phase4_summary.layout_comparisons:
        delta_lcoe_str = (
            _fmt_signed_es(item.delta_lcoe_eur_per_mwh, 2, " €/MWh")
            if item.delta_lcoe_eur_per_mwh is not None
            else "N/A"
        )
        comp_rows.append(
            f"| `{item.commercial_scenario.value}` | **{item.exceedance_level.value}** | "
            f"{_fmt_signed_eur(item.delta_capex_eur, 2)} | {delta_lcoe_str} | "
            f"{_fmt_signed_eur(item.fixed_npv_eur, 2)} | {_fmt_signed_eur(item.tracker_npv_eur, 2)} | "
            f"**{_fmt_signed_eur(item.delta_npv_eur, 2)}** | `{item.better_npv_layout_id}` |"
        )

    # Tabla completa de los 40 supuestos assumption_market_benchmark
    assumption_rows: List[str] = []
    for idx_a, rec in enumerate(phase4_summary.market_assumptions, start=1):
        assumption_rows.append(
            f"| {idx_a} | `{rec.parameter_key}` | {_escape_md_cell(rec.label)} | "
            f"**{_fmt_assumption_value(rec.value)}** | {_escape_md_cell(rec.unit)} | "
            f"`{rec.classification}` | `{rec.yaml_section}` | {_escape_md_cell(rec.rationale)} |"
        )

    # Recomendaciones estratégicas
    recs_md = "\n".join(f"{i}. {rec}" for i, rec in enumerate(gate4.strategic_recommendations, start=1))

    # Resumen Fases 0..4 para la conclusión integral (100 % dinámico, sin hardcodear Gate 0)
    if p0 is not None:
        p0_overall_md = _verdict_label(p0.gate0.overall_verdict)
        p0_crit_parts = [
            f"{c.criterion_name.split('(')[0].strip()}: {_verdict_badge(c.verdict)} `{c.verdict.value}`"
            for c in p0.gate0.criteria
        ]
        p0_sector_md = " · ".join(p0_crit_parts) if p0_crit_parts else p0_overall_md
        access_dist_txt = (
            f", acceso viario a `{_fmt_es(p0.access_and_adjacency.min_access_distance_m, 2)} m`"
            if p0.access_and_adjacency.min_access_distance_m is not None
            else ""
        )
        p0_detail = (
            f"Parcela catastral `{vi.cadastral_reference_20}` verificada en **{vi.municipality_name}** (`{vi.province_name}`): "
            f"`{_fmt_es(p0.parcel.cadastral_area_m2, 1)} m²` (`{_fmt_es(vi.parcel_area_ha, 4)} ha`, umbral mínimo `0,80 ha`), "
            f"pendiente media `{_fmt_es(p0.topography.slope_mean_pct, 2)} %`, orientación `{p0.topography.dominant_aspect_cardinal}`{access_dist_txt}."
        )
    else:
        p0_overall_md = "N/D"
        p0_sector_md = "N/D"
        p0_detail = (
            f"Parcela catastral `{vi.cadastral_reference_20}` en **{vi.municipality_name}** (`{vi.province_name}`, "
            f"`{vi.autonomous_community}`): superficie verificada `{_fmt_es(vi.parcel_area_ha, 4)} ha`."
        )
    p2_detail = (
        f"Envolvente neta `B2` (`{_fmt_es(p2.setbacks.scenario_b2.net_area_m2, 2)} m²`), layouts `{_fmt_es(vi.b2_fixed_power_kwp, 2)} kWp` fija / `{_fmt_es(vi.b2_tracker_power_kwp, 2)} kWp` seguidor, "
        f"recurso solar óptimo y corredor de evacuación MT de `{_fmt_es(vi.evacuation_mt_length_m, 2)} m` (`{vi.evacuation_mt_crossed_layers_count}` capas cruzadas)."
        if p2 is not None
        else f"Layouts `B2` (`{_fmt_es(vi.b2_fixed_power_kwp, 2)}` / `{_fmt_es(vi.b2_tracker_power_kwp, 2)} kWp`) y corredor de evacuación MT de `{_fmt_es(vi.evacuation_mt_length_m, 2)} m` hasta `{vi.evacuation_mt_target}`."
    )
    p3_detail = (
        f"Simulación horaria `8.760 h` con `pvlib {p3.pvlib_version}` (`B1` descartado): `B2_TRACKER` alcanza `{_fmt_es(vi.b2_tracker_year1_p50_mwh, 2)} MWh/año` `P50` "
        f"(`{_fmt_es(vi.b2_tracker_year1_p90_mwh, 2)} MWh/año` `P90`, `30` años: `{_fmt_es(vi.b2_tracker_lifetime_p50_mwh, 2)} MWh`, `σ_30a = {_fmt_es(vi.b2_tracker_sigma_lifetime_pct, 2)} %`)."
        if p3 is not None
        else f"Simulación horaria `8.760 h` (`B1` descartado): `B2_TRACKER` produce `{_fmt_es(vi.b2_tracker_year1_p50_mwh, 2)} MWh/año` `P50` (`{_fmt_es(vi.b2_tracker_lifetime_p50_mwh, 2)} MWh` en `{vi.lifetime_years}` años)."
    )

    # Manifiesto SHA-256
    manifest_rows: List[str] = []
    if manifest and isinstance(manifest.get("artifacts"), list):
        for art in manifest["artifacts"]:
            manifest_rows.append(
                f"| `{art.get('artifact_key', '')}` | `{art.get('role', '')}` | "
                f"`{art.get('file_path', '')}` | {_fmt_es(float(art.get('size_bytes', 0)), 0)} B | "
                f"`{str(art.get('sha256', ''))[:16]}...` |"
            )
    manifest_table_md = (
        "\n".join(
            [
                "| Clave | Rol | Ruta del Archivo | Tamaño | Huella `SHA-256` (prefijo) |",
                "| :--- | :--- | :--- | ---: | :--- |",
                *manifest_rows,
            ]
        )
        if manifest_rows
        else f"Manifiesto criptográfico disponible en [`{phase4_summary.inputs_manifest_path}`](../{phase4_summary.inputs_manifest_path})."
    )

    mc_ppa = phase4_summary.montecarlo_ppa
    mc_auto = phase4_summary.montecarlo_autoconsumo
    n_assumptions = len(phase4_summary.market_assumptions)
    n_manifest = len(manifest_rows) if manifest_rows else 17

    # Cálculo ahorro fiscal IVPEE entre PPA y Autoconsumo en B2_TRACKER P50 y métricas dinámicas
    ivpee_saving_30y = trk_ppa_50.total_ivpee_30yr_eur - trk_auto_50.total_ivpee_30yr_eur
    evac_5mw_eur_kwp = trk_ppa_50.capex.evacuation_total_eur / 5000.0
    tracker_energy_gain_pct = (
        (vi.b2_tracker_lifetime_p50_mwh - vi.b2_fixed_lifetime_p50_mwh)
        / vi.b2_fixed_lifetime_p50_mwh
        * 100.0
        if vi.b2_fixed_lifetime_p50_mwh > 0.0
        else 0.0
    )

    def _mult_to_pct_str(key: str, default_mult: float) -> str:
        val = float(amap[key].value) if key in amap else default_mult
        pct = (val - 1.0) * 100.0
        if abs(pct) < 1e-9:
            return "0 %"
        return _fmt_signed_es(pct, 0, " %")

    capex_tri_str = (
        f"{_mult_to_pct_str('financial_phase4.monte_carlo.capex_min_mult', 0.90)} / "
        f"{_mult_to_pct_str('financial_phase4.monte_carlo.capex_mode_mult', 1.00)} / "
        f"{_mult_to_pct_str('financial_phase4.monte_carlo.capex_max_mult', 1.20)}"
    )
    opex_tri_str = (
        f"{_mult_to_pct_str('financial_phase4.monte_carlo.opex_min_mult', 0.90)} / "
        f"{_mult_to_pct_str('financial_phase4.monte_carlo.opex_mode_mult', 1.00)} / "
        f"{_mult_to_pct_str('financial_phase4.monte_carlo.opex_max_mult', 1.15)}"
    )
    pr_lesson_str = (
        f" (`PR` IEC 61724 de `{_fmt_es(p3.scenarios[0].performance_ratio_pct, 2)} %`–`{_fmt_es(p3.scenarios[1].performance_ratio_pct, 2)} %`)"
        if p3 is not None and len(p3.scenarios) >= 2
        else ""
    )

    sections: List[str] = [
        f"# Informe Didáctico — Fase 4: Modelo Económico-Financiero en España a `{vi.lifetime_years}` Años, Sensibilidad Tornado, Monte Carlo, Gate 4 y Conclusión Integral (`FV_DANI`)",
        "",
        "**Proyecto:** Estudio de Viabilidad Solar Fotovoltaica (`FV_DANI`)  ",
        f"**Referencia Catastral analizada:** `{phase4_summary.cadastral_reference_20}`  ",
        f"**Ubicación verificada:** **{vi.municipality_name}**, **{vi.province_name}**, **{vi.autonomous_community}** — Superficie catastral **`{_fmt_es(vi.parcel_area_ha, 4)} ha`** · Corredor MT **`{_fmt_es(vi.evacuation_mt_length_m, 2)} m`** (`{_fmt_es(mt_km, 2)} km`) hasta `{vi.evacuation_mt_target}`  ",
        f"**Especificación SDD:** `{phase4_summary.phase}` (`RF-040` a `RF-045`) · Ejecución **100 % offline** sobre artefactos verificados de Fases 0–3  ",
        f"**Layouts evaluados:** `{'`, `'.join(phase4_summary.evaluated_layout_ids)}` | **Layouts descartados:** `{'`, `'.join(phase4_summary.discarded_layout_ids)}`  ",
        f"**Fuentes verificadas:** [`phase4_summary.json`](../{PHASE4_SUMMARY_REL_PATH}) | "
        f"[`phase4_inputs_manifest.json`](../{phase4_summary.inputs_manifest_path}) | "
        f"[`phase4_montecarlo_samples.csv`](../{mc_ppa.samples_csv_path})",
        "",
        "---",
        "",
        "## 1. Continuidad del Estudio `FV_DANI`, Descarte de `B1` y Doble Veredicto frente a Fases 0–3",
        "",
        "Esta **Fase 4** cierra el estudio integral de viabilidad técnica, territorial, energética y económica del proyecto `FV_DANI`. Para mantener un rigor impecable bajo la metodología de decisiones por puertas (*Stage-Gate*), establecemos dos reglas previas inalterables:",
        "",
        f"1. **Descarte definitivo de `B1` (`{'`, `'.join(phase4_summary.discarded_layout_ids)}`):** {phase4_summary.discarded_scenarios_note}",
        "2. **Doble veredicto obligatorio (Regulatorio Heredado vs. Rentabilidad Financiera de Fase 4):**",
        f"   * **Bloqueo territorial/ambiental heredado (`Gate 1`):** {_verdict_label(gate4.inherited_phase1_verdict)} (superficie libre legal: **{_fmt_es(gate4.inherited_phase1_net_free_area_m2, 2)} m²**). Las Fases 2 y 3 ya preservaron este bloqueo en su veredicto global (`Gate 2`: técnico {_verdict_label(gate4.inherited_phase2_technical_verdict)} / global {_verdict_label(gate4.inherited_phase2_overall_verdict)}; `Gate 3`: técnico {_verdict_label(gate4.inherited_phase3_technical_verdict)} / global {_verdict_label(gate4.inherited_phase3_overall_verdict)}).",
        f"   * **Dictamen Económico-Financiero Propio de Fase 4 (Caso Base Venta a Red `PPA_10Y_MERCHANT_20Y`, `P50`, `{gate4.reference_layout_id}`):** {_verdict_label(gate4.financial_phase4_verdict)}.",
        f"   * **Sensibilidad Comercial Informativa (`AUTOCONSUMO_LOCAL`, `P50`, `{gate4.reference_layout_id}`, eliminando la línea MT de `{_fmt_es(mt_km, 2)} km`):** {_verdict_label(gate4.self_consumption_sensitivity_verdict)}.",
        f"   * **Veredicto Global Consolidado (`Gate 4`):** {_verdict_label(gate4.overall_verdict)} (prioridad determinista `NO_GO > CONDICIONADO > GO`).",
        "",
        "---",
        "",
        f"## 2. Estructura de `CAPEX`, Peso Determinante de los `{_fmt_es(mt_km, 2)} km` de Línea MT, Reposición de Inversores (Año `{inv_rep_yr}`) y `OPEX` Indexado",
        "",
        "### ¿Qué son `CAPEX` y `OPEX` y por qué la escala y la distancia a red deciden un proyecto solar?",
        "* **`CAPEX` (*Capital Expenditure*):** es el desembolso de inversión inicial en el **Año 0** para comprar equipos, construir la planta, tender la línea eléctrica de conexión, pagar ingeniería y abonar el impuesto municipal de obras (`ICIO`). También incluye inversiones mayores posteriores, como la **reposición de inversores en el Año 15** (cuya vida útil típica es de `15` años frente a los `30` años de los módulos fotovoltaicos).",
        "* **`OPEX` (*Operational Expenditure*):** son los gastos anuales recurrentes necesarios para operar, vigilar, asegurar y mantener la planta en marcha durante los `30` años (mantenimiento `O&M`, seguro, gestión/representación en el mercado eléctrico, alquiler del terreno e impuesto municipal `IBI/BICE`), que crecen cada año con la inflación (`"
        f"{_fmt_es(inflation_pct, 2)} %/año`).",
        "",
        f"### El efecto crítico de los `{_fmt_es(vi.evacuation_mt_length_m, 2)} m` (`{_fmt_es(mt_km, 2)} km`) de línea de Media Tensión en una planta de `~{_fmt_es(vi.b2_tracker_power_kwp, 0)} kWp`",
        f"En el sector fotovoltaico existen **costes fijos de conexión** (tender una línea de Media Tensión a `{_fmt_es(mt_eur_m, 2)} €/m` y construir un Centro de Seccionamiento y Medida **`CSM`** exigido por la distribuidora) que apenas cambian si la planta mide `200 kWp` o `5.000 kWp`. En un parque grande de `5 MWp`, una evacuación de `{_fmt_eur(trk_ppa_50.capex.evacuation_total_eur, 2)}` solo añade `~{_fmt_es(evac_5mw_eur_kwp, 1)} €/kWp`. Sin embargo, al dividir ese mismo coste entre los **`{_fmt_es(vi.b2_tracker_power_kwp, 2)} kWp`** que caben en la envolvente `B2`, la evacuación dispara la inversión inicial hasta **`{_fmt_es(trk_ppa_50.capex.total_capex_eur_per_kwp, 2)} €/kWp`** (y **`{_fmt_es(fix_ppa_50.capex.total_capex_eur_per_kwp, 2)} €/kWp`** en fija), acaparando el **`{_fmt_es(trk_ppa_50.capex.evacuation_share_of_capex_pct, 2)} %`** (`B2_TRACKER`) y **`{_fmt_es(fix_ppa_50.capex.evacuation_share_of_capex_pct, 2)} %`** (`B2_FIXED`) de todo el `CAPEX` del Año 0.",
        "",
        f"Al eliminar la línea MT de `{_fmt_es(mt_km, 2)} km` y el `CSM` en el escenario alternativo de **`AUTOCONSUMO_LOCAL`** (sustituyéndolos por una acometida local corta de `{_fmt_eur(trk_auto_50.capex.self_consumption_connection_eur, 2)}`), el `CAPEX` total cae prácticamente a la mitad: de **`{_fmt_eur(trk_ppa_50.capex.total_capex_year0_eur, 2)}`** a **`{_fmt_eur(trk_auto_50.capex.total_capex_year0_eur, 2)}`** (`{_fmt_es(trk_auto_50.capex.total_capex_eur_per_kwp, 2)} €/kWp`) en `B2_TRACKER`.",
        "",
        f"![Desglose CAPEX Año 0 y comparativa LCOE en envolvente B2]({fig_capex_lcoe})",
        "",
        "### A. Presupuesto Detallado de `CAPEX` Año 0 y Reposición de Inversores (Año `15`)",
        "",
        "| Partida de Inversión (`CAPEX`) | `B2_FIXED` Venta a Red | `B2_TRACKER` Venta a Red | `B2_FIXED` Autoconsumo | `B2_TRACKER` Autoconsumo |",
        "| :--- | ---: | ---: | ---: | ---: |",
        f"| Módulos fotovoltaicos | {_fmt_eur(fix_ppa_50.capex.modules_eur, 2)} | {_fmt_eur(trk_ppa_50.capex.modules_eur, 2)} | {_fmt_eur(fix_auto_50.capex.modules_eur, 2)} | {_fmt_eur(trk_auto_50.capex.modules_eur, 2)} |",
        f"| Inversores DC/AC | {_fmt_eur(fix_ppa_50.capex.inverters_eur, 2)} | {_fmt_eur(trk_ppa_50.capex.inverters_eur, 2)} | {_fmt_eur(fix_auto_50.capex.inverters_eur, 2)} | {_fmt_eur(trk_auto_50.capex.inverters_eur, 2)} |",
        f"| Estructura (Fija vs. Seguidor 1 eje) | {_fmt_eur(fix_ppa_50.capex.structure_eur, 2)} | {_fmt_eur(trk_ppa_50.capex.structure_eur, 2)} | {_fmt_eur(fix_auto_50.capex.structure_eur, 2)} | {_fmt_eur(trk_auto_50.capex.structure_eur, 2)} |",
        f"| BOS eléctrico, obra civil y vallado | {_fmt_eur(fix_ppa_50.capex.bos_civil_fencing_eur, 2)} | {_fmt_eur(trk_ppa_50.capex.bos_civil_fencing_eur, 2)} | {_fmt_eur(fix_auto_50.capex.bos_civil_fencing_eur, 2)} | {_fmt_eur(trk_auto_50.capex.bos_civil_fencing_eur, 2)} |",
        f"| Centro de Transformación BT/MT (`CT`) | {_fmt_eur(fix_ppa_50.capex.ct_transformer_eur, 2)} | {_fmt_eur(trk_ppa_50.capex.ct_transformer_eur, 2)} | {_fmt_eur(fix_auto_50.capex.ct_transformer_eur, 2)} | {_fmt_eur(trk_auto_50.capex.ct_transformer_eur, 2)} |",
        f"| **Subtotal EPC Directo Planta** | **{_fmt_eur(fix_ppa_50.capex.direct_epc_plant_eur, 2)}** | **{_fmt_eur(trk_ppa_50.capex.direct_epc_plant_eur, 2)}** | **{_fmt_eur(fix_auto_50.capex.direct_epc_plant_eur, 2)}** | **{_fmt_eur(trk_auto_50.capex.direct_epc_plant_eur, 2)}** |",
        f"| Ingeniería, dirección de obra y desarrollo | {_fmt_eur(fix_ppa_50.capex.engineering_dev_eur, 2)} | {_fmt_eur(trk_ppa_50.capex.engineering_dev_eur, 2)} | {_fmt_eur(fix_auto_50.capex.engineering_dev_eur, 2)} | {_fmt_eur(trk_auto_50.capex.engineering_dev_eur, 2)} |",
        f"| Línea de evacuación Media Tensión (`{_fmt_es(vi.evacuation_mt_length_m, 2)} m`) | {_fmt_eur(fix_ppa_50.capex.evacuation_mt_line_eur, 2)} | {_fmt_eur(trk_ppa_50.capex.evacuation_mt_line_eur, 2)} | {_fmt_eur(fix_auto_50.capex.evacuation_mt_line_eur, 2)} | {_fmt_eur(trk_auto_50.capex.evacuation_mt_line_eur, 2)} |",
        f"| Centro de Seccionamiento y Medida (`CSM`) | {_fmt_eur(fix_ppa_50.capex.evacuation_csm_eur, 2)} | {_fmt_eur(trk_ppa_50.capex.evacuation_csm_eur, 2)} | {_fmt_eur(fix_auto_50.capex.evacuation_csm_eur, 2)} | {_fmt_eur(trk_auto_50.capex.evacuation_csm_eur, 2)} |",
        f"| Acometida corta local (Autoconsumo) | {_fmt_eur(fix_ppa_50.capex.self_consumption_connection_eur, 2)} | {_fmt_eur(trk_ppa_50.capex.self_consumption_connection_eur, 2)} | {_fmt_eur(fix_auto_50.capex.self_consumption_connection_eur, 2)} | {_fmt_eur(trk_auto_50.capex.self_consumption_connection_eur, 2)} |",
        f"| Contingencia de construcción | {_fmt_eur(fix_ppa_50.capex.contingency_eur, 2)} | {_fmt_eur(trk_ppa_50.capex.contingency_eur, 2)} | {_fmt_eur(fix_auto_50.capex.contingency_eur, 2)} | {_fmt_eur(trk_auto_50.capex.contingency_eur, 2)} |",
        f"| Impuesto municipal `ICIO` (`{_fmt_es(icio_rate_pct, 2)} %` sobre `{_fmt_es(icio_pem_pct, 0)} %` PEM) | {_fmt_eur(fix_ppa_50.capex.icio_tax_eur, 2)} | {_fmt_eur(trk_ppa_50.capex.icio_tax_eur, 2)} | {_fmt_eur(fix_auto_50.capex.icio_tax_eur, 2)} | {_fmt_eur(trk_auto_50.capex.icio_tax_eur, 2)} |",
        f"| **TOTAL `CAPEX` Año 0 (€)** | **{_fmt_eur(fix_ppa_50.capex.total_capex_year0_eur, 2)}** | **{_fmt_eur(trk_ppa_50.capex.total_capex_year0_eur, 2)}** | **{_fmt_eur(fix_auto_50.capex.total_capex_year0_eur, 2)}** | **{_fmt_eur(trk_auto_50.capex.total_capex_year0_eur, 2)}** |",
        f"| **Coste unitario (`€/kWp`)** | **{_fmt_es(fix_ppa_50.capex.total_capex_eur_per_kwp, 2)} €/kWp** | **{_fmt_es(trk_ppa_50.capex.total_capex_eur_per_kwp, 2)} €/kWp** | **{_fmt_es(fix_auto_50.capex.total_capex_eur_per_kwp, 2)} €/kWp** | **{_fmt_es(trk_auto_50.capex.total_capex_eur_per_kwp, 2)} €/kWp** |",
        f"| **Peso de evacuación / acometida (`%` del CAPEX)** | **{_fmt_es(fix_ppa_50.capex.evacuation_share_of_capex_pct, 2)} %** | **{_fmt_es(trk_ppa_50.capex.evacuation_share_of_capex_pct, 2)} %** | {_fmt_es(fix_auto_50.capex.evacuation_share_of_capex_pct, 2)} % | {_fmt_es(trk_auto_50.capex.evacuation_share_of_capex_pct, 2)} % |",
        f"| Reposición inversores Año `{inv_rep_yr}` (real / nominal indexado) | {_fmt_eur(fix_ppa_50.capex.inverter_replacement_real_eur, 2)} / {_fmt_eur(fix_ppa_50.capex.inverter_replacement_nominal_eur, 2)} | {_fmt_eur(trk_ppa_50.capex.inverter_replacement_real_eur, 2)} / {_fmt_eur(trk_ppa_50.capex.inverter_replacement_nominal_eur, 2)} | {_fmt_eur(fix_auto_50.capex.inverter_replacement_real_eur, 2)} / {_fmt_eur(fix_auto_50.capex.inverter_replacement_nominal_eur, 2)} | {_fmt_eur(trk_auto_50.capex.inverter_replacement_real_eur, 2)} / {_fmt_eur(trk_auto_50.capex.inverter_replacement_nominal_eur, 2)} |",
        "",
        f"### B. Desglose del `OPEX` Anual (Año 1 Base Real e Indexación `{_fmt_es(inflation_pct, 2)} %/año` a `{vi.lifetime_years}` Años)",
        "",
        "| Partida Operativa (`OPEX` Año 1) | `B2_FIXED` Venta a Red | `B2_TRACKER` Venta a Red | `B2_FIXED` Autoconsumo | `B2_TRACKER` Autoconsumo |",
        "| :--- | ---: | ---: | ---: | ---: |",
        f"| Operación y Mantenimiento (`O&M`) | {_fmt_eur(fix_ppa_50.opex_year1.om_eur, 2)} | {_fmt_eur(trk_ppa_50.opex_year1.om_eur, 2)} | {_fmt_eur(fix_auto_50.opex_year1.om_eur, 2)} | {_fmt_eur(trk_auto_50.opex_year1.om_eur, 2)} |",
        f"| Seguro todo riesgo y RC | {_fmt_eur(fix_ppa_50.opex_year1.insurance_eur, 2)} | {_fmt_eur(trk_ppa_50.opex_year1.insurance_eur, 2)} | {_fmt_eur(fix_auto_50.opex_year1.insurance_eur, 2)} | {_fmt_eur(trk_auto_50.opex_year1.insurance_eur, 2)} |",
        f"| Gestión y representación en mercado | {_fmt_eur(fix_ppa_50.opex_year1.asset_mgmt_eur, 2)} | {_fmt_eur(trk_ppa_50.opex_year1.asset_mgmt_eur, 2)} | {_fmt_eur(fix_auto_50.opex_year1.asset_mgmt_eur, 2)} | {_fmt_eur(trk_auto_50.opex_year1.asset_mgmt_eur, 2)} |",
        f"| Arrendamiento de suelo (`{_fmt_es(vi.parcel_area_ha, 4)} ha`, mín. `{_fmt_eur(land_lease_min, 0)}/año`) | {_fmt_eur(fix_ppa_50.opex_year1.land_lease_eur, 2)} | {_fmt_eur(trk_ppa_50.opex_year1.land_lease_eur, 2)} | {_fmt_eur(fix_auto_50.opex_year1.land_lease_eur, 2)} | {_fmt_eur(trk_auto_50.opex_year1.land_lease_eur, 2)} |",
        f"| Tributo local `IBI / BICE` | {_fmt_eur(fix_ppa_50.opex_year1.ibi_bice_eur, 2)} | {_fmt_eur(trk_ppa_50.opex_year1.ibi_bice_eur, 2)} | {_fmt_eur(fix_auto_50.opex_year1.ibi_bice_eur, 2)} | {_fmt_eur(trk_auto_50.opex_year1.ibi_bice_eur, 2)} |",
        f"| **TOTAL `OPEX` Año 1 (€/año)** | **{_fmt_eur(fix_ppa_50.opex_year1.total_opex_year1_eur, 2)}** | **{_fmt_eur(trk_ppa_50.opex_year1.total_opex_year1_eur, 2)}** | **{_fmt_eur(fix_auto_50.opex_year1.total_opex_year1_eur, 2)}** | **{_fmt_eur(trk_auto_50.opex_year1.total_opex_year1_eur, 2)}** |",
        f"| **Coste unitario Año 1 (`€/kWp/año`)** | {_fmt_es(fix_ppa_50.opex_year1.total_opex_year1_eur_per_kwp, 2)} | {_fmt_es(trk_ppa_50.opex_year1.total_opex_year1_eur_per_kwp, 2)} | {_fmt_es(fix_auto_50.opex_year1.total_opex_year1_eur_per_kwp, 2)} | {_fmt_es(trk_auto_50.opex_year1.total_opex_year1_eur_per_kwp, 2)} |",
        f"| **Acumulado `{vi.lifetime_years}` años indexado (€)** | {_fmt_eur(fix_ppa_50.total_opex_30yr_eur, 2)} | {_fmt_eur(trk_ppa_50.total_opex_30yr_eur, 2)} | {_fmt_eur(fix_auto_50.total_opex_30yr_eur, 2)} | {_fmt_eur(trk_auto_50.total_opex_30yr_eur, 2)} |",
        "",
        (
            f"> **Nota sobre el arrendamiento del terreno (promotor oficial = familiar propietario):** Al coincidir el promotor oficial con el familiar propietario de la parcela (`{_fmt_es(vi.parcel_area_ha, 4)} ha`), no existe contrato de alquiler ni salida de caja por arrendamiento (`0,00 €/año`). Se mantienen íntegros el resto de costes operativos (`O&M`, seguro, gestión e `IBI/BICE`), así como el coste de oportunidad implícito del suelo."
            if trk_ppa_50.opex_year1.land_lease_eur == 0.0
            else f"> **Nota sobre el arrendamiento del terreno:** Con `{_fmt_es(vi.parcel_area_ha, 4)} ha` y una referencia de `{_fmt_es(land_lease_ha, 0)} €/ha/año`, el producto directo arroja `{_fmt_eur(vi.parcel_area_ha * land_lease_ha, 2)}/año`; el modelo aplica `max(superficie × €/ha, mínimo contractual)` resultando `{_fmt_eur(trk_ppa_50.opex_year1.land_lease_eur, 2)}/año` en Año 1."
        ),
        "",
        "---",
        "",
        "## 3. Guía Didáctica de la Fiscalidad Solar en España",
        "",
        "En un proyecto renovable en España no basta con restar `OPEX` a los ingresos: la carga fiscal (local y estatal) altera significativamente la caja disponible. Nuestro modelo refleja seis piezas fiscales clave (excluyendo el IVA, que es fiscalmente neutro/recuperable para sociedades mercantiles):",
        "",
        f"1. **`ICIO` (Impuesto sobre Construcciones, Instalaciones y Obras):** impuesto municipal de pago único en el Año 0 que grava la obra civil e instalación (`{_fmt_es(icio_rate_pct, 2)} %` sobre el `{_fmt_es(icio_pem_pct, 0)} %` del PEM elegible). Conforme al Plan General de Contabilidad (NRV 2ª), al ser un tributo indirecto no recuperable inherente a la construcción, se **capitaliza** dentro del inmovilizado amortizable (en `B2_TRACKER` venta a red asciende a **`{_fmt_eur(trk_ppa_50.capex.icio_tax_eur, 2)}`**).",
        f"2. **`IBI / BICE` (Impuesto sobre Bienes Inmuebles / Características Especiales):** impuesto local anual recurrente incluido en el `OPEX` (`{_fmt_eur(trk_ppa_50.opex_year1.ibi_bice_eur, 2)}/año` en Año 1 para `B2_TRACKER`), que crece con la inflación.",
        f"3. **`IVPEE` (`{_fmt_es(vi.ivpee_tax_rate_pct, 0)} %`, Ley 15/2012) frente a la Exención `0 %` en Autoconsumo:** el Impuesto sobre el Valor de la Producción de la Energía Eléctrica grava directamente el **`{_fmt_es(vi.ivpee_tax_rate_pct, 0)} %` de los ingresos brutos** por electricidad vendida e incorporada a la red (`PPA` y *Merchant*, sin importar si el proyecto gana o pierde dinero). Por el contrario, la energía consumida directamente in situ en **`AUTOCONSUMO_LOCAL` (`{_fmt_es(sc_ratio_pct, 0)} %` de la producción) tributa al `0 %`** (`IVPEE = 0 €`), aplicándose el `{_fmt_es(vi.ivpee_tax_rate_pct, 0)} %` únicamente sobre el pequeño bloque de excedentes vertidos. En `B2_TRACKER` (`P50`), esta diferencia supone **`{_fmt_eur(trk_ppa_50.total_ivpee_30yr_eur, 2)}`** de `IVPEE` acumulado en `PPA` frente a solo **`{_fmt_eur(trk_auto_50.total_ivpee_30yr_eur, 2)}`** en `AUTOCONSUMO_LOCAL` (ahorro fiscal de **`{_fmt_eur(ivpee_saving_30y, 2)}`**).",
        f"4. **Amortización fiscal lineal (`{dep_years}` años):** Hacienda permite deducir cada año durante `{dep_years}` años un `{_fmt_es(100.0 / dep_years, 2)} %` del `CAPEX` inicial (y amortizar linealmente la reposición de inversores del Año `{inv_rep_yr}` durante los `{vi.lifetime_years - inv_rep_yr + 1}` años restantes hasta el Año `{vi.lifetime_years}`). La amortización **no es una salida de caja**, pero actúa como escudo fiscal al reducir el beneficio imponible (`EBIT`).",
        "5. **Compensación de Bases Imponibles Negativas (`BINs`, art. 26 Ley 27/2014 LIS):** si en un ejercicio el beneficio antes de impuestos (`EBIT`) es negativo, el Impuesto de Sociedades es exactamente **`0,00 €`** y esa pérdida se acumula en una *hucha fiscal* (`BINs`). En años posteriores con `EBIT > 0`, las `BINs` reducen la base imponible (con el límite legal del `70 %` y mínimo compensable de `1.000.000 €`, que en una planta de esta escala permite compensar hasta el `100 %` del beneficio hasta agotar el saldo).",
        f"6. **Impuesto de Sociedades (`IS = {_fmt_es(vi.corporate_tax_rate_pct, 0)} %`, Ley 27/2014):** grava el beneficio fiscal positivo restante tras aplicar `BINs`. En `B2_TRACKER` (`P50`), el `IS` acumulado a `{vi.lifetime_years}` años es **`{_fmt_eur(trk_ppa_50.total_corporate_tax_30yr_eur, 2)}`** en `PPA` (porque el proyecto acumula pérdidas contables por la fuerte amortización de la línea MT) y **`{_fmt_eur(trk_auto_50.total_corporate_tax_30yr_eur, 2)}`** en `AUTOCONSUMO_LOCAL` (porque genera beneficios sólidos tras recuperar la inversión).",
        "",
        "---",
        "",
        f"## 4. Indicadores Financieros (`WACC`, `LCOE`, `VAN`, `TIR`, *Payback*, `PI`), Tabla de los `12` Escenarios (`P50`/`P90`) y Comparativa `B2_FIXED` vs. `B2_TRACKER`",
        "",
        "### Definiciones Intuitivas para Interpretar los Resultados",
        f"* **`WACC` (`{_fmt_es(vi.wacc_nominal_pct, 2)} %` nominal *unlevered*):** coste medio ponderado del capital o rentabilidad mínima anual que exige un inversor por inmovilizar su dinero durante `{vi.lifetime_years}` años en este proyecto en lugar de en otra alternativa de riesgo similar. Sirve para traer los euros futuros a *euros de hoy* (valor temporal del dinero).",
        "* **`LCOE` (*Levelized Cost of Energy*, `€/MWh`):** es el «coste medio de fabricación» de cada megavatio-hora a lo largo de toda la vida útil, descontado al `WACC`. Distinguimos dos métricas complementarias:",
        "  * **`LCOE` pre-impuestos:** incluye únicamente `CAPEX`, reposición de inversores y `OPEX` (eficiencia técnico-operativa pura).",
        "  * **`LCOE` total post-impuestos:** suma además `IVPEE` e `IS` descontados. Cumple la propiedad exacta de equilibrio económico: **si el precio medio de venta iguala al `LCOE` post-impuestos, el `VAN` es exactamente `0 €`**.",
        "* **`VAN` (`NPV`, Valor Actual Neto, `€`):** suma de todos los flujos de caja libres (`FCFF`) durante `30` años traídos a hoy al `WACC`, menos el `CAPEX` inicial. Si **`VAN > 0`**, el proyecto crea riqueza por encima del `WACC`; si **`VAN < 0`**, destruye capital.",
        "* **`TIR` (`IRR`, Tasa Interna de Retorno, `%`):** tipo de interés anual compuesto real que ofrece la inversión. Un proyecto solo resulta atractivo si **`TIR > WACC`**. Cuando los flujos son insuficientes o cambian de signo sin raíz real única, se muestra limpiamente como **`N/A (sin TIR real)`**.",
        "* ***Payback* simple y descontado (`años`):** tiempo necesario para recuperar el `CAPEX` inicial. El *Payback* simple suma euros sin descontar; el **descontado** (más riguroso) incluye el coste de oportunidad del dinero (`WACC`). Si en `30` años no se recupera la inversión, se indica **`N/A (no recuperable)`**.",
        "* **Índice de Rentabilidad (`PI`):** igual a `1 + VAN / CAPEX_0`. Indica cuántos euros en valor actual devuelve el proyecto por cada euro invertido (`PI > 1,0×` rentable; `PI < 1,0×` deficitario).",
        "",
        "### A. Cuadro Completo de los `12` Escenarios Evaluados (`B2_FIXED` y `B2_TRACKER` × `3` Modalidades × `P50`/`P90`)",
        "",
        "| Layout | Escenario Comercial | Nivel | Energía `30 a` (`MWh`) | `CAPEX` Año 0 | `OPEX` Año 1 | `LCOE` Pre-Imp. | `LCOE` Total | `VAN` (`NPV`) | `TIR` (`IRR`) | *Payback* Simple | *Payback* Desc. | `PI` |",
        "| :--- | :--- | :---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
        *scenario_rows,
        "",
        "### B. Comparativa Directa `B2_FIXED` vs. `B2_TRACKER`: ¿Compensa el Seguidor?",
        "",
        "| Escenario Comercial | Nivel | `Δ CAPEX` (`TRK - FIX`) | `Δ LCOE` Post-Imp. | `VAN` `B2_FIXED` | `VAN` `B2_TRACKER` | `Δ VAN` (`TRK - FIX`) | Mejor `VAN` |",
        "| :--- | :---: | ---: | ---: | ---: | ---: | ---: | :---: |",
        *comp_rows,
        "",
        f"> **Lectura económica clave:** Aunque `B2_TRACKER` genera más energía (`{_fmt_signed_es(tracker_energy_gain_pct, 2, ' %')}` en el emplazamiento) y logra un **`LCOE` más bajo** en los seis pares, la conclusión sobre qué tecnología maximiza el `VAN` depende del modelo comercial: en **venta a red (`PPA` y *Merchant*)**, el precio capturado (`{_fmt_es(price_refs['ppa_price'], 2)}` / `{_fmt_es(price_refs['merchant_price'], 2)} €/MWh`) está tan por debajo del coste que invertir `{_fmt_eur(trk_ppa_50.capex.total_capex_year0_eur - fix_ppa_50.capex.total_capex_year0_eur, 2)}` extra en seguidores empeora el `VAN` (ambas opciones pierden mucho dinero y `B2_FIXED` pierde algo menos). En cambio, en **`AUTOCONSUMO_LOCAL`** (`{_fmt_es(price_refs['self_consumption_effective_price'], 2)} €/MWh` efectivos en Año 1), la producción extra del seguidor amortiza con holgura su mayor `CAPEX` y `O&M`, situando a **`B2_TRACKER`** por delante en `VAN` (`{_fmt_signed_eur(trk_auto_50.npv_eur - fix_auto_50.npv_eur, 2)}` en `P50`) y `TIR` (`{_fmt_irr(trk_auto_50.irr_pct)}` vs. `{_fmt_irr(fix_auto_50.irr_pct)}`).",
        "",
        f"### C. Evolución de Flujos de Caja Acumulados y Anuales a `{vi.lifetime_years}` Años",
        "",
        f"![Flujos de caja acumulados descontados y FCFF anual a 30 años]({fig_cashflows})",
        "",
        "---",
        "",
        f"## 5. Política *Zero-Hallucination*: Datos Verificados, Normativa Fiscal Estatal vs. `{n_assumptions}` Supuestos de Mercado (`assumption_market_benchmark`)",
        "",
        "En cumplimiento estricto de `AGENTS.md` §2, distinguimos tres categorías de parámetros para que ningún lector confunda mediciones físicas oficiales con referencias de mercado no vinculantes:",
        "",
        "### 5.A. Datos Verificados del Emplazamiento (Leídos Dinámicamente de Fases 0–3)",
        "",
        "| Bloque de Datos Verificados | Valor Medido / Simulado | Fuente Trazable |",
        "| :--- | :--- | :--- |",
        f"| **Parcela Catastral y Ubicación** | RC `{vi.cadastral_reference_20}` · **{vi.municipality_name}** (`{vi.province_name}`, `{vi.autonomous_community}`) · Superficie **`{_fmt_es(vi.parcel_area_ha, 4)} ha`** | `data/processed/phase0_summary.json` |",
        f"| **Corredor de Evacuación MT** | Longitud **`{_fmt_es(vi.evacuation_mt_length_m, 2)} m`** (`{_fmt_es(mt_km, 2)} km`) hasta `{vi.evacuation_mt_target}` (`{vi.evacuation_mt_crossed_layers_count}` capas territoriales/ambientales cruzadas) | `data/processed/phase2_summary.json` |",
        f"| **`B2_FIXED` (Energía `30` años e Incertidumbre)** | `{_fmt_es(vi.b2_fixed_power_kwp, 2)} kWp` / `{_fmt_es(vi.b2_fixed_power_kwac, 2)} kWac` · Año 1 `P50 = {_fmt_es(vi.b2_fixed_year1_p50_mwh, 2)} MWh`, `P90 = {_fmt_es(vi.b2_fixed_year1_p90_mwh, 2)} MWh` · `30` años `P50 = {_fmt_es(vi.b2_fixed_lifetime_p50_mwh, 2)} MWh`, `P90 = {_fmt_es(vi.b2_fixed_lifetime_p90_mwh, 2)} MWh` · `σ_30a = {_fmt_es(vi.b2_fixed_sigma_lifetime_pct, 2)} %` | `data/processed/phase3_summary.json` |",
        f"| **`B2_TRACKER` (Energía `30` años e Incertidumbre)** | `{_fmt_es(vi.b2_tracker_power_kwp, 2)} kWp` / `{_fmt_es(vi.b2_tracker_power_kwac, 2)} kWac` · Año 1 `P50 = {_fmt_es(vi.b2_tracker_year1_p50_mwh, 2)} MWh`, `P90 = {_fmt_es(vi.b2_tracker_year1_p90_mwh, 2)} MWh` · `30` años `P50 = {_fmt_es(vi.b2_tracker_lifetime_p50_mwh, 2)} MWh`, `P90 = {_fmt_es(vi.b2_tracker_lifetime_p90_mwh, 2)} MWh` · `σ_30a = {_fmt_es(vi.b2_tracker_sigma_lifetime_pct, 2)} %` | `data/processed/phase3_summary.json` |",
        "",
        "### 5.B. Normativa Fiscal Estatal Vigente y Parámetros de Control Numérico",
        "",
        "| Parámetro Legal / Control | Valor Aplicado | Fundamento Normativo o Metodológico |",
        "| :--- | ---: | :--- |",
        f"| Tipo estatal `IVPEE` sobre electricidad incorporada a red | **{_fmt_es(vi.ivpee_tax_rate_pct, 2)} %** (`0,00 %` autoconsumida) | Ley 15/2012, de medidas fiscales para la sostenibilidad energética (`financial_defaults.ivpee_tax_rate`). |",
        f"| Tipo general Impuesto de Sociedades (`IS`) | **{_fmt_es(vi.corporate_tax_rate_pct, 2)} %** | Ley 27/2014 del Impuesto sobre Sociedades (`financial_defaults.corporate_tax_rate`). |",
        "| Límite compensación `BINs` | **70,0 %** (mín. **1.000.000 €**) | Art. 26 Ley 27/2014 LIS (`financial_phase4.tax.bin_offset_limit_pct` / `bin_min_offset_eur`). |",
        f"| Horizonte económico y plazo contrato `PPA` | **{vi.lifetime_years} años** / **{vi.ppa_duration_years} años** | Parámetros estructurales de evaluación (`financial_defaults`). |",
        f"| Control sensibilidad Tornado y Monte Carlo | **±{_fmt_es(phase4_summary.tornado_ppa.delta_pct, 0)} %** · **`N = {_fmt_es(mc_ppa.n_iterations, 0)}`** · `seed = {mc_ppa.seed}` | Parámetros de convergencia y reproducibilidad determinista (`financial_phase4`). |",
        "",
        f"### 5.C. Tabla Completa de los `{n_assumptions}` Supuestos de Referencia de Mercado (`assumption_market_benchmark`)",
        "",
        "Todos los precios EPC, costes de evacuación, gastos operativos, tipos municipales estimados (`ICIO`/`IBI` sin ordenanza local descargada), tarifas eléctricas y rangos de volatilidad son **referencias de mercado no vinculantes** y quedan etiquetados explícitamente como **`assumption_market_benchmark`**:",
        "",
        "| # | Clave YAML (`parameter_key`) | Parámetro Económico-Financiero | Valor | Unidad | Clasificación | Sección YAML | Justificación |",
        "| :---: | :--- | :--- | ---: | :--- | :---: | :--- | :--- |",
        *assumption_rows,
        "",
        "---",
        "",
        f"## 6. Análisis de Riesgo: Sensibilidad Univariante Tornado (`±{_fmt_es(phase4_summary.tornado_ppa.delta_pct, 0)} %`) y Simulación de Monte Carlo (`N = {_fmt_es(mc_ppa.n_iterations, 0)}`)",
        "",
        f"### 6.A. Sensibilidad Univariante (Diagrama Tornado `±{_fmt_es(phase4_summary.tornado_ppa.delta_pct, 0)} %` sobre el `VAN`)",
        "",
        "El diagrama Tornado perturba **una sola variable cada vez** (`-20 %` y `+20 %`) manteniendo constantes las demás, ordenando arriba las palancas que más mueven el `VAN`:",
        "",
        f"![Análisis de sensibilidad Tornado sobre el VAN]({fig_tornado})",
        "",
        f"#### Caso Base Venta a Red (`PPA_10Y_MERCHANT_20Y`, `{phase4_summary.tornado_ppa.layout_id}`, `VAN` base = `{_fmt_signed_eur(phase4_summary.tornado_ppa.base_npv_eur, 2)}`)",
        "",
        _render_tornado_table(phase4_summary.tornado_ppa),
        "",
        f"#### Escenario de Sensibilidad (`AUTOCONSUMO_LOCAL`, `{phase4_summary.tornado_autoconsumo.layout_id}`, `VAN` base = `{_fmt_signed_eur(phase4_summary.tornado_autoconsumo.base_npv_eur, 2)}`)",
        "",
        _render_tornado_table(phase4_summary.tornado_autoconsumo),
        "",
        "> **Nota didáctica sobre el empate bilineal exacto (`electricity_price` y `annual_energy`):** En ambos diagramas Tornado, las palancas `electricity_price` y `annual_energy` presentan exactamente la misma amplitud (`swing_eur`: "
        f"`{_fmt_eur(phase4_summary.tornado_ppa.items[0].swing_eur, 2)}` en PPA y `{_fmt_eur(phase4_summary.tornado_autoconsumo.items[0].swing_eur, 2)}` en Autoconsumo). Esto responde a una identidad algebraica exacta: los ingresos brutos anuales son el **producto bilineal** `Ingreso(y) = Energía(y) × Precio(y)`. Multiplicar aisladamente cualquiera de los dos factores por `0,80` (`-20 %`) o `1,20` (`+20 %`) produce exactamente la misma secuencia de ingresos, `IVPEE`, `EBITDA`, `BINs`, `IS` y `FCFF`. El orden en tabla preserva de forma determinista `electricity_price` antes de `annual_energy`.",
        "",
        f"* **Contraste estructural clave:** En venta a red (`PPA`), **`evacuation_capex`** es una de las mayores fuentes de impacto (`swing = {_fmt_eur(next(i.swing_eur for i in phase4_summary.tornado_ppa.items if i.variable_key == 'evacuation_capex'), 2)}`), casi al mismo nivel que el `CAPEX` completo de la planta. Al pasar a `AUTOCONSUMO_LOCAL`, `evacuation_capex` se desploma al último lugar (`{_fmt_eur(next(i.swing_eur for i in phase4_summary.tornado_autoconsumo.items if i.variable_key == 'evacuation_capex'), 2)}`) y el riesgo pasa a gobernarse por la tarifa evitada/producción y el `WACC`.",
        "",
        f"### 6.B. Simulación Probabilística de Monte Carlo (`N = {_fmt_es(mc_ppa.n_iterations, 0)}` iteraciones deterministas, `seed = {mc_ppa.seed}`)",
        "",
        f"Mientras Tornado mueve una variable cada vez, **Monte Carlo** simula simultáneamente **`{_fmt_es(mc_ppa.n_iterations, 0)}` futuros posibles** combinando: (1) incertidumbre energética real heredada de Fase 3 (`Normal`, `σ_30a = {_fmt_es(mc_ppa.energy_sigma_used_pct, 2)} %`), (2) volatilidad del precio eléctrico (`Normal`, `σ = {_fmt_es(mc_ppa.price_sigma_pct, 1)} %`), (3) desviación asimétrica de `CAPEX` (`Triangular` `{capex_tri_str}`, reflejando sobrecostes típicos de obra y línea MT) y (4) desviación de `OPEX` (`Triangular` `{opex_tri_str}`).",
        "",
        f"![Distribución probabilística Monte Carlo del VAN]({fig_montecarlo})",
        "",
        "| Métrica Monte Carlo (`B2_TRACKER`) | Media | Desv. Típica (`σ`) | `P10` (Pesimista) | `P50` (Mediana) | `P90` (Optimista) | Observaciones / Cobertura |",
        "| :--- | ---: | ---: | ---: | ---: | ---: | :--- |",
        f"| **VAN — `PPA_10Y_MERCHANT_20Y`** | **{_fmt_signed_eur(mc_ppa.npv_stats.mean, 2)}** | {_fmt_eur(mc_ppa.npv_stats.std, 2)} | {_fmt_signed_eur(mc_ppa.npv_stats.p10, 2)} | **{_fmt_signed_eur(mc_ppa.npv_stats.p50, 2)}** | {_fmt_signed_eur(mc_ppa.npv_stats.p90, 2)} | **`P(VAN > 0) = {_fmt_es(mc_ppa.prob_npv_positive_pct, 2)} %`** · `P(TIR > WACC) = {_fmt_es(mc_ppa.prob_irr_gt_wacc_pct, 2)} %` |",
        f"| **LCOE post-imp. — `PPA_10Y_MERCHANT_20Y`** | {_fmt_lcoe(mc_ppa.lcoe_stats.mean)} | {_fmt_lcoe(mc_ppa.lcoe_stats.std)} | {_fmt_lcoe(mc_ppa.lcoe_stats.p10)} | **{_fmt_lcoe(mc_ppa.lcoe_stats.p50)}** | {_fmt_lcoe(mc_ppa.lcoe_stats.p90)} | Rango `[{_fmt_es(mc_ppa.lcoe_stats.min_val, 2)}, {_fmt_es(mc_ppa.lcoe_stats.max_val, 2)}] €/MWh` |",
        _render_mc_irr_row("**TIR — `PPA_10Y_MERCHANT_20Y`**", mc_ppa),
        f"| **VAN — `AUTOCONSUMO_LOCAL`** | **{_fmt_signed_eur(mc_auto.npv_stats.mean, 2)}** | {_fmt_eur(mc_auto.npv_stats.std, 2)} | {_fmt_signed_eur(mc_auto.npv_stats.p10, 2)} | **{_fmt_signed_eur(mc_auto.npv_stats.p50, 2)}** | {_fmt_signed_eur(mc_auto.npv_stats.p90, 2)} | **`P(VAN > 0) = {_fmt_es(mc_auto.prob_npv_positive_pct, 2)} %`** · `P(TIR > WACC) = {_fmt_es(mc_auto.prob_irr_gt_wacc_pct, 2)} %` |",
        f"| **LCOE post-imp. — `AUTOCONSUMO_LOCAL`** | {_fmt_lcoe(mc_auto.lcoe_stats.mean)} | {_fmt_lcoe(mc_auto.lcoe_stats.std)} | {_fmt_lcoe(mc_auto.lcoe_stats.p10)} | **{_fmt_lcoe(mc_auto.lcoe_stats.p50)}** | {_fmt_lcoe(mc_auto.lcoe_stats.p90)} | Rango `[{_fmt_es(mc_auto.lcoe_stats.min_val, 2)}, {_fmt_es(mc_auto.lcoe_stats.max_val, 2)}] €/MWh` |",
        _render_mc_irr_row("**TIR — `AUTOCONSUMO_LOCAL`**", mc_auto),
        "",
        "---",
        "",
        "## 7. Matriz de Decisión Gate 4 (`Doble Veredicto` + Comparativa Sensibilidad Autoconsumo)",
        "",
        "### A. Resumen del Doble Veredicto Gate 4",
        "",
        "| Dimensión del Dictamen Gate 4 | Veredicto | Lectura Práctica |",
        "| :--- | :---: | :--- |",
        f"| **Dictamen Heredado Fase 1 (`Gate 1` Regulatorio)** | {_verdict_label(gate4.inherited_phase1_verdict)} | Bloqueo ambiental/forestal vinculante (**{_fmt_es(gate4.inherited_phase1_net_free_area_m2, 2)} m²** libres legales). |",
        f"| **Dictamen Heredado Fase 2 (`Gate 2` Técnico / Global)** | {_verdict_label(gate4.inherited_phase2_technical_verdict)} / {_verdict_label(gate4.inherited_phase2_overall_verdict)} | Recurso solar óptimo; escala reducida y evacuación MT larga condicionada. |",
        f"| **Dictamen Heredado Fase 3 (`Gate 3` Técnico / Global)** | {_verdict_label(gate4.inherited_phase3_technical_verdict)} / {_verdict_label(gate4.inherited_phase3_overall_verdict)} | Producción `pvlib` horaria validada (`B2_TRACKER` recomendado técnicamente). |",
        f"| **Dictamen Económico-Financiero Fase 4 (Venta a Red `PPA` `P50`)** | {_verdict_label(gate4.financial_phase4_verdict)} | Evalúa los `5` criterios financieros sobre `{gate4.reference_layout_id}` en `{gate4.reference_commercial_scenario.value}` (`VAN P50 = {_fmt_signed_eur(trk_ppa_50.npv_eur, 2)}`, `P(VAN > 0) = {_fmt_es(mc_ppa.prob_npv_positive_pct, 2)} %`). |",
        f"| **Sensibilidad Informativa `AUTOCONSUMO_LOCAL` (`P50`, sin línea MT)** | {_verdict_label(gate4.self_consumption_sensitivity_verdict)} | Demuestra el salto radical al eliminar la línea MT de `{_fmt_es(mt_km, 2)} km` (`VAN P50 = {_fmt_signed_eur(trk_auto_50.npv_eur, 2)}`, `P(VAN > 0) = {_fmt_es(mc_auto.prob_npv_positive_pct, 2)} %`). |",
        f"| **Veredicto Global Consolidado (`Gate 4`)** | {_verdict_label(gate4.overall_verdict)} | Regla determinista `NO_GO > CONDICIONADO > GO` sobre bloqueo heredado + economía base. |",
        "",
        f"### B. Evaluación Detallada de los `5` Criterios Gate 4 — Caso Base Venta a Red (`{gate4.reference_layout_id}` · `{gate4.reference_commercial_scenario.value}`)",
        "",
        _render_gate4_criteria_table(gate4.criteria),
        "",
        f"### C. Evaluación Comparativa de los Mismos `5` Criterios — Sensibilidad `AUTOCONSUMO_LOCAL` (`{gate4.reference_layout_id}`, sin línea MT)",
        "",
        _render_gate4_criteria_table(gate4.self_consumption_criteria),
        "",
        f"> **Síntesis oficial Gate 4:** {gate4.summary_explanation}",
        "",
        "---",
        "",
        "## 8. Conclusión Integral Final del Estudio de Viabilidad `FV_DANI` (Fases 0 a 4) y Vías Reales de Re-Enfoque",
        "",
        "Con la finalización de la Fase 4 disponemos de una fotografía completa, cuantitativa y 100 % trazable desde el dato catastral hasta el flujo de caja probabilístico a 30 años:",
        "",
        "| Fase | Objeto del Análisis | Hallazgos Clave Verificados | Dictamen Técnico/Sectorial | Veredicto Global |",
        "| :---: | :--- | :--- | :---: | :---: |",
        f"| **Fase 0** | Bootstrap, Catastro INSPIRE/OVC y MDT05 IGN | {p0_detail} | {p0_sector_md} | {p0_overall_md} |",
        f"| **Fase 1** | Cribado Ambiental y Territorial (MITECO, ICV/GVA, Red Natura, SNCZI, Montes) | Solape del `100 %` con catalogación forestal (`IVM.Montes`), rodal arbolado `MFE25`/`MFE50` y sensibilidad MITECO máxima (`GRAY_INDEX = 0`). Superficie libre legal: **`{_fmt_es(gate4.inherited_phase1_net_free_area_m2, 2)} m²`**. | {_verdict_label(gate4.inherited_phase1_verdict)} | {_verdict_label(gate4.inherited_phase1_verdict)} |",
        f"| **Fase 2** | Ingeniería Preliminar, Retranqueos `B2`, Recurso PVGIS y Evacuación MT | {p2_detail} | {_verdict_label(gate4.inherited_phase2_technical_verdict)} | {_verdict_label(gate4.inherited_phase2_overall_verdict)} |",
        f"| **Fase 3** | Simulación Horaria `8.760 h` (`pvlib`), Árbol de Pérdidas y `P50/P90` | {p3_detail} | {_verdict_label(gate4.inherited_phase3_technical_verdict)} | {_verdict_label(gate4.inherited_phase3_overall_verdict)} |",
        f"| **Fase 4** | Modelo Financiero `30` Años, Fiscalidad Española, Tornado y Monte Carlo | Venta a red (`PPA` `P50`): `VAN = {_fmt_signed_eur(trk_ppa_50.npv_eur, 2)}`, `LCOE = {_fmt_lcoe(trk_ppa_50.lcoe_eur_per_mwh)}`, `P(VAN > 0) = {_fmt_es(mc_ppa.prob_npv_positive_pct, 2)} %`. Sensibilidad `AUTOCONSUMO_LOCAL` (`P50`): `VAN = {_fmt_signed_eur(trk_auto_50.npv_eur, 2)}`, `TIR = {_fmt_irr(trk_auto_50.irr_pct)}`, `P(VAN > 0) = {_fmt_es(mc_auto.prob_npv_positive_pct, 2)} %` ({_verdict_label(gate4.self_consumption_sensitivity_verdict)}). | {_verdict_label(gate4.financial_phase4_verdict)} | {_verdict_label(gate4.overall_verdict)} |",
        "",
        "### Lecciones de Ingeniería y Desarrollo Solar Aprendidas",
        f"1. **Un buen recurso solar no basta por sí solo:** El emplazamiento ofrece una radiación excelente y una planta fotovoltaica técnicamente sana{pr_lesson_str}, pero el **doble filtro regulatorio (suelo forestal) y económico (distancia a la red)** determina la viabilidad real del proyecto.",
        f"2. **La evacuación eléctrica manda en proyectos pequeños:** En una instalación de `~{_fmt_es(vi.b2_tracker_power_kwp, 0)} kWp`, tender `{_fmt_es(mt_km, 2)} km` de línea MT + `CSM` (`{_fmt_eur(trk_ppa_50.capex.evacuation_total_eur, 2)}`) destruye la economía de venta a red (`VAN P90 = {_fmt_signed_eur(trk_ppa_90.npv_eur, 2)}` en `PPA` y `VAN P50 = {_fmt_signed_eur(trk_mer_50.npv_eur, 2)}` en *Merchant*). El mismo equipo solar, ubicado junto a un consumo local en autoconsumo, se transforma en un activo muy rentable (`VAN P90 = {_fmt_signed_eur(trk_auto_90.npv_eur, 2)}`).",
        "3. **El valor del enfoque *Stage-Gate* y *Zero-Hallucination*:** Detectar un **`NO_GO`** sólido en fase de gabinete —apoyado en datos oficiales verificados, simulación física `pvlib` y análisis probabilístico— ahorra decenas de miles de euros en proyectos visados, fianzas de acceso y trámites condenados al fracaso.",
        "",
        "### Vías Reales de Re-Enfoque y Próximos Pasos Recomendados",
        "",
        recs_md,
        "",
        "---",
        "",
        f"## 9. Control de Calidad SDD, Artefactos Generados y Manifiesto Criptográfico `SHA-256` (`{n_manifest}` artefactos)",
        "",
        f"* **Contrato consolidado Fase 4:** [`{PHASE4_SUMMARY_REL_PATH}`](../{PHASE4_SUMMARY_REL_PATH})",
        f"* **Manifiesto criptográfico `SHA-256`:** [`{phase4_summary.inputs_manifest_path}`](../{phase4_summary.inputs_manifest_path})",
        f"* **Muestras Monte Carlo (`N = {_fmt_es(mc_ppa.n_iterations, 0)}`):** [`{mc_ppa.samples_csv_path}`](../{mc_ppa.samples_csv_path})",
        "* **Figuras analíticas de alta resolución (`matplotlib` backend `Agg`):**",
        f"  1. [`{fig_capex_lcoe}`]({fig_capex_lcoe}) — Desglose `CAPEX` Año 0 (impacto línea MT) y comparativa `LCOE` pre/post-impuestos.",
        f"  2. [`{fig_cashflows}`]({fig_cashflows}) — Flujos de caja acumulados descontados (`P50`/`P90`) y `FCFF` anual a `{vi.lifetime_years}` años.",
        f"  3. [`{fig_tornado}`]({fig_tornado}) — Análisis de sensibilidad Tornado (`±{_fmt_es(phase4_summary.tornado_ppa.delta_pct, 0)} %`) sobre `VAN` (`PPA` vs. Autoconsumo).",
        f"  4. [`{fig_montecarlo}`]({fig_montecarlo}) — Distribución probabilística Monte Carlo del `VAN` (`PPA` vs. Autoconsumo).",
        "",
        "### Manifiesto de Integridad Criptográfica (`SHA-256`)",
        "",
        manifest_table_md,
        "",
    ]

    report_text = "\n".join(sections)
    target_path = root / phase4_summary.didactic_report_md_path
    _atomic_write_text(target_path, report_text)
    return target_path


def run_phase4_reporting(repo_root: Path) -> Dict[str, Any]:
    """Orquesta de forma 100 % offline y no destructiva las 4 figuras PNG y el informe de Fase 4."""
    root = Path(repo_root).resolve()
    summary_path = root / PHASE4_SUMMARY_REL_PATH
    if not summary_path.is_file():
        raise FileNotFoundError(
            f"Falta data/processed/phase4_summary.json requerido para generar reportes de Fase 4: {summary_path}"
        )

    phase4_summary = Phase4Summary.model_validate_json(summary_path.read_text(encoding="utf-8"))
    figure_paths = generate_phase4_figures(phase4_summary, root)
    report_path = generate_phase4_didactic_report(phase4_summary, root)

    return {
        "figure_paths": figure_paths,
        "report_path": report_path,
    }


if __name__ == "__main__":
    default_root = Path(__file__).resolve().parents[3]
    out = run_phase4_reporting(default_root)
    print(f"Generadas {len(out['figure_paths'])} figuras y el informe {out['report_path']}")
