"""Generación headless de las 4 figuras matplotlib e informe didáctico obligatorio de Fase 3 (RF-035).

Operación 100 % offline, no destructiva (no altera phase3_summary.json ni artefactos de Fases 0–2)
y 100 % trazable a los contratos Pydantic validados y series horarias CSV de 8.760 h.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
import matplotlib.ticker as mticker
import numpy as np
import pandas as pd
from scipy.stats import norm

from fv_dani.regulatory.phase1_reporting import (
    _atomic_write_text,
    _fmt_es,
    _resolve_path,
    _verdict_badge,
)
from fv_dani.schemas import (
    GateVerdict,
    Phase0Summary,
    Phase2Summary,
    Phase3Summary,
    PvgisCrossValidationItem,
    ScenarioSimulationSummary,
)


FIGURE_MONTHLY_REL: str = "reports/figures/03_produccion_mensual_b2.png"
FIGURE_SOLSTICES_CLIPPING_REL: str = "reports/figures/03_perfil_diario_solsticios_clipping.png"
FIGURE_WATERFALL_REL: str = "reports/figures/03_waterfall_perdidas_b2.png"
FIGURE_EXCEEDANCE_REL: str = "reports/figures/03_curva_excedencia_p50_p90.png"

CANONICAL_FIGURE_REL_PATHS: Tuple[str, ...] = (
    FIGURE_MONTHLY_REL,
    FIGURE_SOLSTICES_CLIPPING_REL,
    FIGURE_WATERFALL_REL,
    FIGURE_EXCEEDANCE_REL,
)
DIDACTIC_REPORT_REL_PATH: str = "reports/03_informe_fase3.md"
PHASE3_SUMMARY_REL_PATH: str = "data/processed/phase3_summary.json"
PHASE2_SUMMARY_REL_PATH: str = "data/processed/phase2_summary.json"
PHASE0_SUMMARY_REL_PATH: str = "data/processed/phase0_summary.json"

_MONTH_SHORT_ES: Tuple[str, ...] = (
    "Ene",
    "Feb",
    "Mar",
    "Abr",
    "May",
    "Jun",
    "Jul",
    "Ago",
    "Sep",
    "Oct",
    "Nov",
    "Dic",
)
_MONTH_FULL_ES: Tuple[str, ...] = (
    "Enero",
    "Febrero",
    "Marzo",
    "Abril",
    "Mayo",
    "Junio",
    "Julio",
    "Agosto",
    "Septiembre",
    "Octubre",
    "Noviembre",
    "Diciembre",
)

# Paleta profesional sobria y accesible (colorblind-friendly)
_COLOR_FIXED: str = "#1d4ed8"        # Azul acero
_COLOR_TRACKER: str = "#0f766e"      # Verde petróleo
_COLOR_CLIPPING: str = "#dc2626"     # Rojo coral (recorte / pérdida)
_COLOR_GAIN: str = "#16a34a"         # Verde (ganancia térmica o energía neta)
_COLOR_NEUTRAL: str = "#64748b"      # Gris pizarra
_COLOR_POA_START: str = "#2563eb"    # Azul POA inicial
_COLOR_NET_END: str = "#059669"      # Verde esmeralda energía neta final

_STAGE_SHORT_LABELS: Dict[str, str] = {
    "horizon_dem": "Horizonte DEM",
    "iam_optical": "Óptica IAM",
    "soiling": "Suciedad (soiling)",
    "temperature": "Temperatura célula",
    "lid": "Degradación LID",
    "mismatch": "Desajuste (mismatch)",
    "dc_wiring": "Cableado DC",
    "inverter_efficiency": "Eficiencia inversor",
    "inverter_clipping": "Clipping AC inversor",
    "ac_wiring": "Cableado AC",
    "transformer": "Transformador BT/MT",
    "availability": "Indisponibilidad O&M",
}


# ---------------------------------------------------------------------------
# Utilidades internas
# ---------------------------------------------------------------------------


def _fmt_signed_es(value: float, decimals: int = 2, suffix: str = "") -> str:
    sign = "+" if value > 0 else ""
    return f"{sign}{_fmt_es(value, decimals)}{suffix}"


def _verdict_label(verdict: GateVerdict) -> str:
    return f"{_verdict_badge(verdict)} **{verdict.value}**"


def _escape_md_cell(text: str) -> str:
    """Escapa tuberías '|' dentro de celdas Markdown para no alterar el número de columnas."""
    return str(text).replace("|", "\\|").replace("\n", " ")


def _fmt_assumption_value(value: float) -> str:
    abs_val = abs(float(value))
    if abs_val == 0.0:
        return _fmt_es(0.0, 2)
    if abs_val < 0.01:
        return _fmt_es(value, 4)
    if abs_val < 1.0:
        # 4 decimales para parámetros tipo 0.2245 o 0.1430, recortando ceros sobrantes tras 2 decimales
        raw = f"{value:.4f}".rstrip("0")
        if raw.endswith("."):
            raw += "00"
        elif len(raw.split(".")[1]) == 1:
            raw += "0"
        return raw.replace(".", ",")
    if float(value).is_integer():
        return _fmt_es(value, 1)
    return _fmt_es(value, 3).rstrip("0").rstrip(",")


def _get_b2_scenarios(summary: Phase3Summary) -> Tuple[ScenarioSimulationSummary, ScenarioSimulationSummary]:
    sc_map = {s.layout_id: s for s in summary.scenarios}
    if "B2_FIXED" not in sc_map or "B2_TRACKER" not in sc_map:
        raise ValueError("Phase3Summary debe contener ambos escenarios B2_FIXED y B2_TRACKER.")
    return sc_map["B2_FIXED"], sc_map["B2_TRACKER"]


def _atomic_save_figure(fig: plt.Figure, target_path: Path, *, dpi: int = 160) -> Path:
    target_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = target_path.with_suffix(".png.tmp")
    fig.savefig(tmp_path, format="png", dpi=dpi, bbox_inches="tight")
    tmp_path.replace(target_path)
    return target_path


def _extract_day_frame(df: pd.DataFrame, target_date: str) -> pd.DataFrame:
    """Extrae las 24 h de una fecha YYYY-MM-DD (con respaldo seguro si el DataFrame sintético no la contiene)."""
    dates = df["timestamp_utc"].astype(str).str.slice(0, 10)
    day_df = df.loc[dates == target_date].copy()
    if len(day_df) > 0:
        return day_df.sort_values("hour_utc")
    # Respaldo defensivo en tests sintéticos cortos
    fallback_date = str(dates.iloc[0])
    return df.loc[dates == fallback_date].copy().sort_values("hour_utc")


def _select_peak_clipping_date(
    fixed: ScenarioSimulationSummary,
    tracker: ScenarioSimulationSummary,
    fixed_df: pd.DataFrame,
    tracker_df: pd.DataFrame,
) -> Tuple[str, bool]:
    """Selecciona la fecha UTC para el panel (c) de clipping (o día de potencia pico si clipping == 0)."""
    candidates: List[str] = []
    if fixed.clipping_hours_count > 0 and fixed.peak_day_clipping_date_utc:
        candidates.append(fixed.peak_day_clipping_date_utc)
    if tracker.clipping_hours_count > 0 and tracker.peak_day_clipping_date_utc:
        candidates.append(tracker.peak_day_clipping_date_utc)

    if candidates:
        unique_candidates = list(dict.fromkeys(candidates))
        best_date = unique_candidates[0]
        best_total_clip = -1.0
        for cand in unique_candidates:
            c_fix = float(_extract_day_frame(fixed_df, cand)["p_clipping_loss_kw"].sum())
            c_trk = float(_extract_day_frame(tracker_df, cand)["p_clipping_loss_kw"].sum())
            if (c_fix + c_trk) > best_total_clip:
                best_total_clip = c_fix + c_trk
                best_date = cand
        return best_date, True

    # Escenario sin clipping: día con mayor potencia AC no recortada combinada
    f_dates = fixed_df["timestamp_utc"].astype(str).str.slice(0, 10)
    t_dates = tracker_df["timestamp_utc"].astype(str).str.slice(0, 10)
    daily_peak = (
        fixed_df.groupby(f_dates)["p_ac_unclipped_kw"].sum().add(
            tracker_df.groupby(t_dates)["p_ac_unclipped_kw"].sum(), fill_value=0.0
        )
    )
    return str(daily_peak.idxmax()), False


def _try_load_optional_phase0(repo_root: Path) -> Optional[Phase0Summary]:
    p = repo_root / PHASE0_SUMMARY_REL_PATH
    if not p.is_file():
        return None
    try:
        return Phase0Summary.model_validate(json.loads(p.read_text(encoding="utf-8")))
    except Exception:
        return None


def _try_load_optional_phase2(repo_root: Path) -> Optional[Phase2Summary]:
    p = repo_root / PHASE2_SUMMARY_REL_PATH
    if not p.is_file():
        return None
    try:
        return Phase2Summary.model_validate(json.loads(p.read_text(encoding="utf-8")))
    except Exception:
        return None


def _try_load_optional_manifest(repo_root: Path, manifest_rel: str) -> Optional[Dict[str, Any]]:
    p = _resolve_path(repo_root, manifest_rel)
    if not p.is_file():
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return None


# ---------------------------------------------------------------------------
# 1. Generación headless de las 4 figuras analíticas PNG (RF-035)
# ---------------------------------------------------------------------------


def _plot_monthly_production(
    fixed: ScenarioSimulationSummary,
    tracker: ScenarioSimulationSummary,
    summary: Phase3Summary,
    target_path: Path,
) -> Path:
    """Figura 1: Producción mensual (MWh/mes) y rendimiento específico (kWh/kWp/mes) B2_FIXED vs B2_TRACKER."""
    months_idx = np.arange(12)
    bar_w = 0.38

    fix_mwh = np.array([m.energy_net_mwh for m in fixed.monthly], dtype=float)
    trk_mwh = np.array([m.energy_net_mwh for m in tracker.monthly], dtype=float)
    fix_spec = np.array([m.specific_yield_kwh_kwp for m in fixed.monthly], dtype=float)
    trk_spec = np.array([m.specific_yield_kwh_kwp for m in tracker.monthly], dtype=float)

    fig, (ax_top, ax_bot) = plt.subplots(
        nrows=2,
        ncols=1,
        figsize=(12.5, 8.2),
        sharex=True,
        layout="constrained",
    )
    try:
        # Panel superior: Energía neta AC mensual (MWh/mes)
        bars_f = ax_top.bar(
            months_idx - bar_w / 2.0,
            fix_mwh,
            width=bar_w,
            color=_COLOR_FIXED,
            alpha=0.90,
            label=(
                f"B2_FIXED ({_fmt_es(fixed.power_kwp, 2)} kWp) — "
                f"Total anual: {_fmt_es(fixed.annual_energy_net_mwh, 2)} MWh/año"
            ),
        )
        bars_t = ax_top.bar(
            months_idx + bar_w / 2.0,
            trk_mwh,
            width=bar_w,
            color=_COLOR_TRACKER,
            alpha=0.90,
            label=(
                f"B2_TRACKER ({_fmt_es(tracker.power_kwp, 2)} kWp) — "
                f"Total anual: {_fmt_es(tracker.annual_energy_net_mwh, 2)} MWh/año "
                f"({_fmt_signed_es(summary.comparison.annual_energy_p50_gain_pct, 2, ' %')})"
            ),
        )
        max_mwh = max(float(np.max(fix_mwh)), float(np.max(trk_mwh)), 1.0)
        ax_top.set_ylim(0.0, max_mwh * 1.18)
        for bar in bars_f:
            h = bar.get_height()
            ax_top.text(
                bar.get_x() + bar.get_width() / 2.0,
                h + max_mwh * 0.015,
                _fmt_es(h, 1),
                ha="center",
                va="bottom",
                fontsize=7.5,
                color=_COLOR_FIXED,
            )
        for bar in bars_t:
            h = bar.get_height()
            ax_top.text(
                bar.get_x() + bar.get_width() / 2.0,
                h + max_mwh * 0.015,
                _fmt_es(h, 1),
                ha="center",
                va="bottom",
                fontsize=7.5,
                color=_COLOR_TRACKER,
                fontweight="bold",
            )
        ax_top.set_ylabel("Energía neta AC (MWh/mes)", fontsize=10.5, fontweight="bold")
        ax_top.set_title(
            f"Producción Mensual y Rendimiento Específico (Envolvente B2) — {summary.cadastral_reference_20}",
            fontsize=12.5,
            fontweight="bold",
            pad=10,
        )
        ax_top.grid(axis="y", linestyle="--", alpha=0.35)
        ax_top.legend(loc="upper left", frameon=True, fontsize=9.2)

        # Panel inferior: Rendimiento específico mensual (kWh/kWp/mes)
        ax_bot.plot(
            months_idx,
            fix_spec,
            marker="o",
            linewidth=2.2,
            markersize=6,
            color=_COLOR_FIXED,
            label=(
                f"B2_FIXED — Anual: {_fmt_es(fixed.specific_yield_kwh_kwp_yr, 2)} kWh/kWp/año "
                f"(PR: {_fmt_es(fixed.performance_ratio_pct, 2)} %)"
            ),
        )
        ax_bot.plot(
            months_idx,
            trk_spec,
            marker="s",
            linewidth=2.2,
            markersize=6,
            color=_COLOR_TRACKER,
            label=(
                f"B2_TRACKER — Anual: {_fmt_es(tracker.specific_yield_kwh_kwp_yr, 2)} kWh/kWp/año "
                f"(PR: {_fmt_es(tracker.performance_ratio_pct, 2)} %, "
                f"{_fmt_signed_es(summary.comparison.specific_yield_gain_pct, 2, ' %')})"
            ),
        )
        ax_bot.fill_between(
            months_idx,
            fix_spec,
            trk_spec,
            where=(trk_spec >= fix_spec),
            interpolate=True,
            color=_COLOR_TRACKER,
            alpha=0.14,
            label="Ventaja del seguidor (primavera–verano)",
        )
        ax_bot.fill_between(
            months_idx,
            fix_spec,
            trk_spec,
            where=(trk_spec < fix_spec),
            interpolate=True,
            color=_COLOR_FIXED,
            alpha=0.14,
            label="Ventaja fija 28° Sur (invierno)",
        )
        ax_bot.set_xticks(months_idx)
        ax_bot.set_xticklabels(_MONTH_SHORT_ES, fontsize=10)
        ax_bot.set_xlabel("Mes del año meteorológico típico (TMY 8.760 h)", fontsize=10.5, fontweight="bold")
        ax_bot.set_ylabel("Rendimiento específico (kWh/kWp/mes)", fontsize=10.5, fontweight="bold")
        ax_bot.grid(True, linestyle="--", alpha=0.35)
        ax_bot.legend(loc="upper left", frameon=True, fontsize=8.8)

        return _atomic_save_figure(fig, target_path, dpi=160)
    finally:
        plt.close(fig)


def _plot_solstices_and_clipping(
    fixed: ScenarioSimulationSummary,
    tracker: ScenarioSimulationSummary,
    summary: Phase3Summary,
    fixed_df: pd.DataFrame,
    tracker_df: pd.DataFrame,
    target_path: Path,
) -> Path:
    """Figura 2: Perfiles diarios en solsticio de invierno, solsticio de verano y día de máximo clipping AC."""
    ref_year = summary.meteo_inputs.reference_year_utc
    winter_date = f"{ref_year}-12-21"
    summer_date = f"{ref_year}-06-21"
    peak_date, has_clipping = _select_peak_clipping_date(fixed, tracker, fixed_df, tracker_df)

    panel_specs = [
        (winter_date, f"(a) Solsticio de Invierno ({winter_date})", False),
        (summer_date, f"(b) Solsticio de Verano ({summer_date})", False),
        (
            peak_date,
            (
                f"(c) Día Máximo Clipping AC ({peak_date})"
                if has_clipping
                else f"(c) Día Máxima Potencia AC ({peak_date}) — Sin Clipping"
            ),
            True,
        ),
    ]

    fig, axes = plt.subplots(
        nrows=1,
        ncols=3,
        figsize=(16.5, 5.6),
        sharey=True,
        layout="constrained",
    )
    try:
        global_y_max = max(
            fixed.power_kwac,
            tracker.power_kwac,
            float(fixed_df["p_ac_unclipped_kw"].max()) if len(fixed_df) > 0 else 0.0,
            float(tracker_df["p_ac_unclipped_kw"].max()) if len(tracker_df) > 0 else 0.0,
            10.0,
        )

        for ax, (date_str, title_str, is_clip_panel) in zip(axes, panel_specs):
            f_day = _extract_day_frame(fixed_df, date_str)
            t_day = _extract_day_frame(tracker_df, date_str)
            hours_f = f_day["hour_utc"].to_numpy(dtype=float)
            hours_t = t_day["hour_utc"].to_numpy(dtype=float)

            f_unclip = f_day["p_ac_unclipped_kw"].to_numpy(dtype=float)
            f_clip = f_day["p_ac_after_clipping_kw"].to_numpy(dtype=float)
            t_unclip = t_day["p_ac_unclipped_kw"].to_numpy(dtype=float)
            t_clip = t_day["p_ac_after_clipping_kw"].to_numpy(dtype=float)

            # Líneas de potencia nominal AC (techo del inversor)
            ax.axhline(
                fixed.power_kwac,
                color=_COLOR_FIXED,
                linestyle=":",
                linewidth=1.3,
                alpha=0.8,
                label=f"Límite AC B2_FIXED ({_fmt_es(fixed.power_kwac, 1)} kWac)",
            )
            ax.axhline(
                tracker.power_kwac,
                color=_COLOR_TRACKER,
                linestyle=":",
                linewidth=1.3,
                alpha=0.8,
                label=f"Límite AC B2_TRACKER ({_fmt_es(tracker.power_kwac, 1)} kWac)",
            )

            # Curvas sin recorte (discontinuas) y recortadas (sólidas)
            ax.plot(
                hours_f,
                f_unclip,
                color=_COLOR_FIXED,
                linestyle="--",
                linewidth=1.3,
                alpha=0.75,
                label="B2_FIXED pre-clipping (kW)",
            )
            ax.plot(
                hours_f,
                f_clip,
                color=_COLOR_FIXED,
                linewidth=2.3,
                label="B2_FIXED post-clipping (kW)",
            )
            ax.plot(
                hours_t,
                t_unclip,
                color=_COLOR_TRACKER,
                linestyle="--",
                linewidth=1.3,
                alpha=0.75,
                label="B2_TRACKER pre-clipping (kW)",
            )
            ax.plot(
                hours_t,
                t_clip,
                color=_COLOR_TRACKER,
                linewidth=2.3,
                label="B2_TRACKER post-clipping (kW)",
            )

            # Sombreado explícito de recorte por clipping AC
            f_clip_kwh = float(f_day["p_clipping_loss_kw"].sum())
            t_clip_kwh = float(t_day["p_clipping_loss_kw"].sum())
            if f_clip_kwh > 1e-6:
                ax.fill_between(
                    hours_f,
                    f_clip,
                    f_unclip,
                    where=(f_unclip > f_clip + 1e-6),
                    interpolate=True,
                    color=_COLOR_CLIPPING,
                    alpha=0.28,
                    label="Energía recortada (clipping AC)",
                )
            if t_clip_kwh > 1e-6:
                ax.fill_between(
                    hours_t,
                    t_clip,
                    t_unclip,
                    where=(t_unclip > t_clip + 1e-6),
                    interpolate=True,
                    color="#f97316",
                    alpha=0.32,
                    label="Clipping AC seguidor",
                )

            if is_clip_panel and not has_clipping:
                ax.text(
                    0.50,
                    0.90,
                    "Sin recorte por clipping AC\n(0 h · 0,00 kWh/año en ambos escenarios)",
                    transform=ax.transAxes,
                    ha="center",
                    va="top",
                    fontsize=8.8,
                    fontweight="bold",
                    color=_COLOR_NEUTRAL,
                    bbox={"boxstyle": "round,pad=0.35", "facecolor": "#f8fafc", "edgecolor": _COLOR_NEUTRAL},
                )
            else:
                info_lines = [
                    f"Clipping día: Fija {_fmt_es(f_clip_kwh, 1)} kWh | Seg. {_fmt_es(t_clip_kwh, 1)} kWh",
                ]
                if is_clip_panel:
                    info_lines.append(
                        f"Anual: Fija {_fmt_es(fixed.clipping_loss_pct_of_ac_preclip, 2)} % ({fixed.clipping_hours_count} h) | "
                        f"Seg. {_fmt_es(tracker.clipping_loss_pct_of_ac_preclip, 2)} % ({tracker.clipping_hours_count} h)"
                    )
                ax.text(
                    0.50,
                    0.96,
                    "\n".join(info_lines),
                    transform=ax.transAxes,
                    ha="center",
                    va="top",
                    fontsize=7.8,
                    bbox={"boxstyle": "round,pad=0.3", "facecolor": "#ffffff", "edgecolor": "#cbd5e1", "alpha": 0.92},
                )

            ax.set_title(title_str, fontsize=10.5, fontweight="bold")
            ax.set_xlabel("Hora UTC", fontsize=9.8)
            ax.set_xlim(0, 23)
            ax.set_xticks([0, 4, 8, 12, 16, 20, 23])
            ax.set_ylim(0.0, global_y_max * 1.18)
            ax.grid(True, linestyle="--", alpha=0.35)

        axes[0].set_ylabel("Potencia AC inversor (kW)", fontsize=10.5, fontweight="bold")
        handles, labels = axes[2].get_legend_handles_labels()
        # Evitar duplicados preservando orden
        dedup: Dict[str, Any] = {}
        for h_item, l_item in zip(handles, labels):
            if l_item not in dedup:
                dedup[l_item] = h_item
        fig.legend(
            dedup.values(),
            dedup.keys(),
            loc="outside lower center",
            ncol=4,
            frameon=True,
            fontsize=8.6,
        )
        fig.suptitle(
            f"Perfiles Diarios Horarios (Solsticios y Clipping AC con DC/AC = {_fmt_es(fixed.dc_ac_ratio, 2)}) — "
            f"{summary.cadastral_reference_20}",
            fontsize=12.5,
            fontweight="bold",
        )
        return _atomic_save_figure(fig, target_path, dpi=160)
    finally:
        plt.close(fig)


def _plot_loss_waterfall(
    fixed: ScenarioSimulationSummary,
    tracker: ScenarioSimulationSummary,
    summary: Phase3Summary,
    target_path: Path,
) -> Path:
    """Figura 3: Diagrama en cascada (waterfall) de las 12 etapas de pérdidas y PR IEC 61724."""
    fig, axes = plt.subplots(
        nrows=1,
        ncols=2,
        figsize=(16.0, 7.8),
        layout="constrained",
    )
    try:
        for ax, scenario in zip(axes, (fixed, tracker)):
            lt = scenario.loss_tree
            labels: List[str] = ["Energía POA sin horizonte"]
            lefts: List[float] = [0.0]
            widths: List[float] = [lt.poa_unshaded_energy_kwh]
            colors: List[str] = [_COLOR_POA_START]
            annots: List[str] = [f"{_fmt_es(lt.poa_unshaded_energy_kwh, 0)} kWh (100,00 %)"]

            for step in lt.steps:
                short_name = _STAGE_SHORT_LABELS.get(step.stage_id, step.stage_label)
                labels.append(short_name)
                if abs(step.loss_kwh) < 1e-6:
                    lefts.append(step.energy_out_kwh)
                    widths.append(0.0)
                    colors.append(_COLOR_NEUTRAL)
                    annots.append("0 kWh (0,00 %)")
                elif step.loss_kwh > 0.0:
                    lefts.append(step.energy_out_kwh)
                    widths.append(step.loss_kwh)
                    colors.append(_COLOR_CLIPPING)
                    annots.append(
                        f"-{_fmt_es(step.loss_kwh, 0)} kWh (-{_fmt_es(step.loss_pct_of_nominal, 2)} %)"
                    )
                else:
                    # Ganancia neta (p. ej. etapa térmica en clima frío)
                    gain_kwh = abs(step.loss_kwh)
                    lefts.append(step.energy_in_kwh)
                    widths.append(gain_kwh)
                    colors.append(_COLOR_GAIN)
                    annots.append(
                        f"+{_fmt_es(gain_kwh, 0)} kWh (+{_fmt_es(abs(step.loss_pct_of_nominal), 2)} %)"
                    )

            labels.append("Energía AC Neta Inyectada")
            lefts.append(0.0)
            widths.append(lt.annual_energy_net_kwh)
            colors.append(_COLOR_NET_END)
            annots.append(
                f"{_fmt_es(lt.annual_energy_net_kwh, 0)} kWh (PR {_fmt_es(lt.performance_ratio_pct, 2)} %)"
            )

            y_pos = np.arange(len(labels))
            max_energy = max(
                lt.poa_unshaded_energy_kwh,
                max(s.energy_out_kwh for s in lt.steps),
                1.0,
            )

            # Ancho visual mínimo muy fino cuando hay pérdida 0 para no perder la referencia
            for idx_bar in range(len(labels)):
                w_val = widths[idx_bar]
                l_val = lefts[idx_bar]
                if w_val > 0.0:
                    ax.barh(
                        y_pos[idx_bar],
                        w_val,
                        left=l_val,
                        height=0.66,
                        color=colors[idx_bar],
                        alpha=0.88,
                        edgecolor="#1e293b",
                        linewidth=0.45,
                    )
                else:
                    ax.plot([l_val, l_val], [y_pos[idx_bar] - 0.28, y_pos[idx_bar] + 0.28], color=_COLOR_NEUTRAL, lw=1.6)

                text_x = l_val + w_val + max_energy * 0.015
                ax.text(
                    text_x,
                    y_pos[idx_bar],
                    annots[idx_bar],
                    va="center",
                    ha="left",
                    fontsize=8.2,
                    fontweight="bold" if idx_bar in (0, len(labels) - 1) else "normal",
                    color="#0f172a",
                )

            ax.set_yticks(y_pos)
            ax.set_yticklabels(labels, fontsize=9.0)
            ax.invert_yaxis()
            ax.set_xlim(0.0, max_energy * 1.48)
            ax.xaxis.set_major_formatter(mticker.FuncFormatter(lambda x, _pos: _fmt_es(x, 0)))
            ax.set_xlabel("Energía anual (kWh/año)", fontsize=10.0, fontweight="bold")
            ax.set_title(
                f"{scenario.layout_id} ({_fmt_es(scenario.power_kwp, 2)} kWp)\n"
                f"PR IEC 61724 = {_fmt_es(lt.performance_ratio_pct, 2)} % | "
                f"Pérdida total = -{_fmt_es(lt.total_loss_from_nominal_pct, 2)} %",
                fontsize=10.8,
                fontweight="bold",
            )
            ax.grid(axis="x", linestyle="--", alpha=0.35)

        fig.suptitle(
            f"Árbol Completo de Pérdidas (12 Etapas Telescópicas, Waterfall) — {summary.cadastral_reference_20}",
            fontsize=12.5,
            fontweight="bold",
        )
        return _atomic_save_figure(fig, target_path, dpi=160)
    finally:
        plt.close(fig)


def _plot_exceedance_and_degradation(
    fixed: ScenarioSimulationSummary,
    tracker: ScenarioSimulationSummary,
    summary: Phase3Summary,
    target_path: Path,
) -> Path:
    """Figura 4: Curva de probabilidad de excedencia Año 1 (P1..P99) y degradación a 30 años."""
    probs = np.linspace(1.0, 99.0, 197)
    z_grid = norm.ppf(1.0 - probs / 100.0)

    fig, (ax_left, ax_right) = plt.subplots(
        nrows=1,
        ncols=2,
        figsize=(14.5, 5.9),
        layout="constrained",
    )
    try:
        # Panel (a): Curva de excedencia Año 1
        for scenario, color, y_offset in (
            (fixed, _COLOR_FIXED, -14),
            (tracker, _COLOR_TRACKER, 10),
        ):
            y1 = scenario.exceedance.year1
            curve = np.maximum(0.0, y1.p50_mwh * (1.0 + z_grid * (y1.sigma_applied_pct / 100.0)))
            ax_left.plot(
                probs,
                curve,
                color=color,
                linewidth=2.4,
                label=(
                    f"{scenario.layout_id} (σ = {_fmt_es(y1.sigma_applied_pct, 2)} % | "
                    f"P90/P50 = {_fmt_es(y1.p90_to_p50_ratio, 4)})"
                ),
            )
            key_pts = [
                (50.0, y1.p50_mwh, "P50"),
                (75.0, y1.p75_mwh, "P75"),
                (90.0, y1.p90_mwh, "P90"),
                (99.0, y1.p99_mwh, "P99"),
            ]
            for px, py, tag in key_pts:
                ax_left.scatter([px], [py], color=color, s=42, zorder=5)
                if tag == "P50":
                    ax_left.annotate(
                        f"{tag}: {_fmt_es(py, 1)}",
                        xy=(px, py),
                        xytext=(0, y_offset),
                        textcoords="offset points",
                        ha="center",
                        fontsize=8.2,
                        fontweight="bold",
                        color=color,
                    )
                elif tag == "P90":
                    p90_dx = -28 if scenario.layout_id == "B2_FIXED" else 4
                    p90_dy = -16 if scenario.layout_id == "B2_FIXED" else 13
                    ax_left.annotate(
                        f"{tag}: {_fmt_es(py, 1)}",
                        xy=(px, py),
                        xytext=(p90_dx, p90_dy),
                        textcoords="offset points",
                        ha="center",
                        fontsize=8.2,
                        fontweight="bold",
                        color=color,
                    )

        for p_ref, ls in ((50.0, "--"), (75.0, ":"), (90.0, "-."), (99.0, ":")):
            ax_left.axvline(p_ref, color=_COLOR_NEUTRAL, linestyle=ls, linewidth=0.9, alpha=0.55)

        ax_left.set_title("(a) Curva de Excedencia Probabilística — Año 1 (P1..P99)", fontsize=11.0, fontweight="bold")
        ax_left.set_xlabel("Probabilidad de excedencia (%)", fontsize=10.0, fontweight="bold")
        ax_left.set_ylabel("Energía neta anual Año 1 (MWh/año)", fontsize=10.0, fontweight="bold")
        ax_left.set_xlim(1, 99)
        ax_left.set_xticks([10, 25, 50, 75, 90, 99])
        ax_left.grid(True, linestyle="--", alpha=0.35)
        ax_left.legend(loc="lower left", frameon=True, fontsize=8.8)

        # Panel (b): Evolución a 30 años con degradación compuesta y bandas P50 / P75 / P90
        lifetime = tracker.exceedance.lifetime_years
        years = np.array([e.year for e in tracker.exceedance.annual_series], dtype=int)

        for scenario, color in ((fixed, _COLOR_FIXED), (tracker, _COLOR_TRACKER)):
            p50_s = np.array([e.p50_mwh for e in scenario.exceedance.annual_series], dtype=float)
            p75_s = np.array([e.p75_mwh for e in scenario.exceedance.annual_series], dtype=float)
            p90_s = np.array([e.p90_mwh for e in scenario.exceedance.annual_series], dtype=float)

            ax_right.plot(
                years,
                p50_s,
                color=color,
                linewidth=2.3,
                label=(
                    f"{scenario.layout_id} P50 "
                    f"(30 a: {_fmt_es(scenario.exceedance.lifetime_total_p50_mwh, 0)} MWh)"
                ),
            )
            ax_right.plot(
                years,
                p90_s,
                color=color,
                linewidth=1.4,
                linestyle="--",
                label=(
                    f"{scenario.layout_id} P90 "
                    f"(30 a: {_fmt_es(scenario.exceedance.lifetime_total_p90_mwh, 0)} MWh)"
                ),
            )
            ax_right.fill_between(years, p90_s, p75_s, color=color, alpha=0.14)
            ax_right.fill_between(years, p75_s, p50_s, color=color, alpha=0.08)

        ax_right.set_title(
            f"(b) Proyección a {lifetime} Años (Degradación {_fmt_es(tracker.exceedance.annual_degradation_pct, 2)} %/año · "
            f"Retención Año {lifetime}: {_fmt_es(tracker.exceedance.year_final_retention_pct, 2)} %)",
            fontsize=10.5,
            fontweight="bold",
        )
        ax_right.set_xlabel("Año de operación", fontsize=10.0, fontweight="bold")
        ax_right.set_ylabel("Energía anual esperada / bancable (MWh/año)", fontsize=10.0, fontweight="bold")
        ax_right.set_xlim(1, lifetime)
        ax_right.set_xticks([1, 5, 10, 15, 20, 25, lifetime])
        ax_right.grid(True, linestyle="--", alpha=0.35)
        ax_right.legend(loc="lower left", frameon=True, fontsize=8.4)

        fig.suptitle(
            f"Análisis Probabilístico P50 / P75 / P90 / P99 y Degradación a {lifetime} Años — "
            f"{summary.cadastral_reference_20}",
            fontsize=12.5,
            fontweight="bold",
        )
        return _atomic_save_figure(fig, target_path, dpi=160)
    finally:
        plt.close(fig)


def generate_phase3_figures(
    phase3_summary: Phase3Summary,
    fixed_hourly_df: pd.DataFrame,
    tracker_hourly_df: pd.DataFrame,
    repo_root: Path,
) -> List[Path]:
    """Genera las 4 figuras PNG canónicas de Fase 3 en modo headless (Agg) y cierra todas las figuras."""
    root = Path(repo_root).resolve()
    fixed, tracker = _get_b2_scenarios(phase3_summary)

    p_monthly = _plot_monthly_production(fixed, tracker, phase3_summary, root / FIGURE_MONTHLY_REL)
    p_solstices = _plot_solstices_and_clipping(
        fixed, tracker, phase3_summary, fixed_hourly_df, tracker_hourly_df, root / FIGURE_SOLSTICES_CLIPPING_REL
    )
    p_waterfall = _plot_loss_waterfall(fixed, tracker, phase3_summary, root / FIGURE_WATERFALL_REL)
    p_exceedance = _plot_exceedance_and_degradation(fixed, tracker, phase3_summary, root / FIGURE_EXCEEDANCE_REL)

    return [p_monthly, p_solstices, p_waterfall, p_exceedance]


# ---------------------------------------------------------------------------
# 2. Informe Didáctico Obligatorio de Fase 3 (AGENTS.md §1, RF-035)
# ---------------------------------------------------------------------------


def _render_location_header(phase3_summary: Phase3Summary, phase0_summary: Optional[Phase0Summary]) -> str:
    meteo = phase3_summary.meteo_inputs
    if phase0_summary is not None:
        p = phase0_summary.parcel
        return (
            f"**{p.municipality_name}** (INE `{p.municipality_ine_code}`), **{p.province_name}**, "
            f"**{p.autonomous_community}** — Lat `{_fmt_es(meteo.latitude_deg, 6)}°`, "
            f"Lon `{_fmt_es(meteo.longitude_deg, 5)}°`, altitud DEM PVGIS `{_fmt_es(meteo.elevation_m, 1)} m` "
            f"(MDT05 IGN `{_fmt_es(phase0_summary.topography.elevation_mean_m, 2)} m`)"
        )
    return (
        f"Lat `{_fmt_es(meteo.latitude_deg, 6)}°`, Lon `{_fmt_es(meteo.longitude_deg, 5)}°`, "
        f"altitud DEM `{_fmt_es(meteo.elevation_m, 1)} m`"
    )


def _render_waterfall_table(scenario: ScenarioSimulationSummary) -> str:
    lt = scenario.loss_tree
    rows: List[str] = [
        f"#### Árbol de Pérdidas `{scenario.layout_id}` (`{_fmt_es(scenario.power_kwp, 2)} kWp` · `PR = {_fmt_es(lt.performance_ratio_pct, 2)} %`)",
        "",
        "| # | Etapa (`stage_id`) | Descripción Física | Energía Entrada (`kWh`) | Pérdida / Ganancia (`kWh`) | `%` sobre Etapa Previa | `%` sobre POA Nominal | Energía Salida (`kWh`) |",
        "| :---: | :--- | :--- | ---: | ---: | ---: | ---: | ---: |",
    ]
    for idx, step in enumerate(lt.steps, start=1):
        loss_str = (
            f"+{_fmt_es(abs(step.loss_kwh), 2)} (ganancia)"
            if step.loss_kwh < -1e-6
            else f"-{_fmt_es(step.loss_kwh, 2)}"
            if step.loss_kwh > 1e-6
            else "0,00"
        )
        pct_prev = (
            f"+{_fmt_es(abs(step.loss_pct_of_prev), 2)} %"
            if step.loss_pct_of_prev < -1e-6
            else f"-{_fmt_es(step.loss_pct_of_prev, 2)} %"
            if step.loss_pct_of_prev > 1e-6
            else "0,00 %"
        )
        pct_nom = (
            f"+{_fmt_es(abs(step.loss_pct_of_nominal), 2)} %"
            if step.loss_pct_of_nominal < -1e-6
            else f"-{_fmt_es(step.loss_pct_of_nominal, 2)} %"
            if step.loss_pct_of_nominal > 1e-6
            else "0,00 %"
        )
        rows.append(
            f"| {idx} | `{step.stage_id}` | {step.stage_label} | {_fmt_es(step.energy_in_kwh, 2)} | "
            f"{loss_str} | {pct_prev} | {pct_nom} | {_fmt_es(step.energy_out_kwh, 2)} |"
        )
    sum_losses = sum(s.loss_kwh for s in lt.steps)
    rows.append(
        f"| **Σ** | **TOTAL** | **Conservación telescópica (`POA sin horizonte → AC neta`)** | "
        f"**{_fmt_es(lt.poa_unshaded_energy_kwh, 2)}** | **-{_fmt_es(sum_losses, 2)}** | — | "
        f"**-{_fmt_es(lt.total_loss_from_nominal_pct, 2)} %** | **{_fmt_es(lt.annual_energy_net_kwh, 2)}** |"
    )
    return "\n".join(rows)


def generate_phase3_didactic_report(
    phase3_summary: Phase3Summary,
    repo_root: Path,
    *,
    phase2_summary: Optional[Phase2Summary] = None,
    phase0_summary: Optional[Phase0Summary] = None,
    manifest_payload: Optional[Dict[str, Any]] = None,
) -> Path:
    """Redacta el informe didáctico obligatorio reports/03_informe_fase3.md (100 % dinámico)."""
    root = Path(repo_root).resolve()
    fixed, tracker = _get_b2_scenarios(phase3_summary)
    comp = phase3_summary.comparison
    meteo = phase3_summary.meteo_inputs
    gate3 = phase3_summary.gate3
    cv_map: Dict[str, PvgisCrossValidationItem] = {item.layout_id: item for item in phase3_summary.pvgis_cross_validation}
    cv_fixed = cv_map["B2_FIXED"]
    cv_tracker = cv_map["B2_TRACKER"]

    p0 = phase0_summary if phase0_summary is not None else _try_load_optional_phase0(root)
    p2 = phase2_summary if phase2_summary is not None else _try_load_optional_phase2(root)
    manifest = (
        manifest_payload
        if manifest_payload is not None
        else _try_load_optional_manifest(root, phase3_summary.inputs_manifest_path)
    )

    rel_figs = [Path(fp).relative_to("reports").as_posix() for fp in phase3_summary.figure_paths]
    fig_monthly, fig_solstices, fig_waterfall, fig_exceedance = rel_figs

    # Contexto opcional de Fase 2 (sin hardcodear nunca cifras de Torás)
    b2_net_area_str = (
        f"**{_fmt_es(p2.setbacks.scenario_b2.net_area_m2, 2)} m²** "
        f"(`{_fmt_es(p2.setbacks.scenario_b2.net_area_ha, 4)} ha`, "
        f"`{_fmt_es(p2.setbacks.scenario_b2.net_area_pct_of_parcel, 2)} %` de la parcela bruta)"
        if p2 is not None
        else "envolvente neta `B2` validada en Fase 2"
    )
    mt_corridor_str = "pendiente de integrar desde `phase2_summary.json`"
    if p2 is not None and p2.grid_and_evacuation.evacuation_mt_option is not None:
        mt_opt = p2.grid_and_evacuation.evacuation_mt_option
        mt_corridor_str = (
            f"**{_fmt_es(mt_opt.line_length_m, 2)} m** hasta `{mt_opt.target_description}` "
            f"(`{len(mt_opt.crossed_phase1_layers)}` capas intersectadas en radio `2.000 m`)"
        )

    offset_min = meteo.solar_time_offset_applied_h * 60.0
    n_assumptions = len(phase3_summary.engineering_assumptions)
    recommended_sc = tracker if gate3.recommended_technical_option == "B2_TRACKER" else fixed
    lifetime = tracker.exceedance.lifetime_years

    # Tabla mensual 12 meses
    monthly_rows: List[str] = []
    for mf, mt in zip(fixed.monthly, tracker.monthly):
        delta_mwh = mt.energy_net_mwh - mf.energy_net_mwh
        monthly_rows.append(
            f"| {_MONTH_FULL_ES[mf.month - 1]} ({mf.month:02d}) | "
            f"{_fmt_es(mf.poa_kwh_m2, 2)} | **{_fmt_es(mf.energy_net_mwh, 2)}** | "
            f"{_fmt_es(mf.specific_yield_kwh_kwp, 2)} | {_fmt_es(mf.performance_ratio_pct, 2)} % | "
            f"{_fmt_es(mt.poa_kwh_m2, 2)} | **{_fmt_es(mt.energy_net_mwh, 2)}** | "
            f"{_fmt_es(mt.specific_yield_kwh_kwp, 2)} | {_fmt_es(mt.performance_ratio_pct, 2)} % | "
            f"{_fmt_signed_es(delta_mwh, 2)} |"
        )

    # Tabla de los N supuestos assumption_not_datasheet
    assumption_rows: List[str] = []
    for idx_a, rec in enumerate(phase3_summary.engineering_assumptions, start=1):
        assumption_rows.append(
            f"| {idx_a} | `{rec.parameter_key}` | {rec.label} | "
            f"**{_fmt_assumption_value(rec.value)}** | {rec.unit} | `{rec.classification}` | "
            f"`{rec.yaml_section}` | {rec.rationale} |"
        )

    # Tabla de hitos de degradación 30 años
    milestone_years = [y for y in (1, 5, 10, 15, 20, 25, lifetime) if y <= lifetime]
    milestone_years = list(dict.fromkeys(milestone_years))
    fix_by_yr = {e.year: e for e in fixed.exceedance.annual_series}
    trk_by_yr = {e.year: e for e in tracker.exceedance.annual_series}
    degrad_rows: List[str] = []
    for yr in milestone_years:
        ef = fix_by_yr[yr]
        et = trk_by_yr[yr]
        degrad_rows.append(
            f"| Año {yr:02d} | {_fmt_es(et.degradation_factor * 100.0, 2)} % | "
            f"{_fmt_es(ef.p50_mwh, 2)} | {_fmt_es(ef.p90_mwh, 2)} | "
            f"**{_fmt_es(et.p50_mwh, 2)}** | **{_fmt_es(et.p90_mwh, 2)}** | "
            f"{_fmt_signed_es(et.p90_mwh - ef.p90_mwh, 2)} |"
        )

    # Tabla de criterios Gate 3
    gate3_rows: List[str] = []
    for idx_c, crit in enumerate(gate3.criteria, start=1):
        gate3_rows.append(
            f"| {idx_c}. **{_escape_md_cell(crit.criterion_name)}** | {_escape_md_cell(crit.measured_value)} | "
            f"{_escape_md_cell(crit.threshold_reference)} | {_verdict_label(crit.verdict)} | "
            f"{_escape_md_cell(crit.justification)} |"
        )

    # Condiciones hacia Fase 4
    conditions_md = "\n".join(f"{i}. {cond}" for i, cond in enumerate(gate3.conditions_for_phase4, start=1))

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
        else f"Manifiesto criptográfico disponible en [`{phase3_summary.inputs_manifest_path}`](../{phase3_summary.inputs_manifest_path})."
    )

    fixed_peak_clip_str = (
        f"`{fixed.peak_day_clipping_date_utc}`"
        if fixed.peak_day_clipping_date_utc is not None
        else "ninguno (`0` horas de clipping)"
    )
    tracker_peak_clip_str = (
        f"`{tracker.peak_day_clipping_date_utc}`"
        if tracker.peak_day_clipping_date_utc is not None
        else "ninguno (`0` horas de clipping)"
    )

    sections: List[str] = [
        "# Informe Didáctico — Fase 3: Simulación Energética Horaria (`8.760 h` con `pvlib`), Árbol de Pérdidas, Análisis Probabilístico `P50/P90` y Gate 3",
        "",
        "**Proyecto:** Estudio de Viabilidad Solar Fotovoltaica (`FV_DANI`)  ",
        f"**Referencia Catastral analizada:** `{phase3_summary.cadastral_reference_20}`  ",
        f"**Ubicación verificada:** {_render_location_header(phase3_summary, p0)}  ",
        f"**Especificación SDD:** `{phase3_summary.phase}` (`RF-030` a `RF-035`) · Motor físico **`pvlib {phase3_summary.pvlib_version}`** (100 % offline)  ",
        f"**Escenarios simulados:** `{'`, `'.join(phase3_summary.evaluated_layout_ids)}` | **Escenarios descartados:** `{'`, `'.join(phase3_summary.discarded_layout_ids)}`  ",
        f"**Fuentes verificadas:** [`phase3_summary.json`](../{PHASE3_SUMMARY_REL_PATH}) | "
        f"[`phase3_inputs_manifest.json`](../{phase3_summary.inputs_manifest_path}) | "
        f"[`phase3_hourly_b2_fixed.csv`](../{fixed.hourly_csv_path}) | "
        f"[`phase3_hourly_b2_tracker.csv`](../{tracker.hourly_csv_path})",
        "",
        "---",
        "",
        "## 1. Continuidad desde Fases 1 y 2, Descarte Explícito de `B1` y Doble Veredicto",
        "",
        "Antes de analizar un solo kilovatio-hora, es imprescindible situar esta simulación dentro de la disciplina de decisiones por puertas (*Stage-Gate*) del proyecto:",
        "",
        f"1. **Descarte definitivo de `B1` (`{'`, `'.join(phase3_summary.discarded_layout_ids)}`):** {phase3_summary.discarded_scenarios_note} "
        f"Por tanto, en esta Fase 3 trabajamos únicamente sobre la envolvente **`B2`** ({b2_net_area_str}), que respeta íntegramente la mancha forestal arbolada (`MFE25 ∪ MFE50`).",
        f"2. **Doble veredicto obligatorio (Regulatorio Heredado vs. Ingeniería Energética Fase 3):**",
        f"   * **¿Se puede construir legalmente hoy en esta parcela?** → **Dictamen heredado de Fase 1 (`Gate 1`):** {_verdict_label(gate3.inherited_phase1_verdict)} "
        f"(superficie libre legal: **{_fmt_es(gate3.inherited_phase1_net_free_area_m2, 2)} m²**) y **Veredicto global heredado de Fase 2 (`Gate 2`):** {_verdict_label(gate3.inherited_phase2_overall_verdict)} "
        f"(técnico Fase 2: {_verdict_label(gate3.inherited_phase2_technical_verdict)}). Ningún cálculo energético de Fase 3 puede anular un bloqueo ambiental/forestal previo.",
        f"   * **¿Cómo se comporta físicamente la planta simulada hora a hora en `B2`?** → **Dictamen técnico propio de Fase 3 (`Gate 3`):** {_verdict_label(gate3.technical_phase3_verdict)}.",
        f"   * **Veredicto Global Consolidado (`Gate 3`):** {_verdict_label(gate3.overall_verdict)} (regla de prioridad determinista `NO_GO > CONDICIONADO > GO`).",
        "",
        "---",
        "",
        "## 2. Anatomía del Recurso Meteorológico (`TMY 8.760 h`), `irradiance_time_offset` y Horizonte DEM",
        "",
        "### ¿Qué es un Año Meteorológico Típico (`TMY`) y por qué se normaliza a `2019` UTC?",
        f"Un **`TMY` (*Typical Meteorological Year*)** no es un año histórico concreto, sino un año sintético compuesto por **12 meses reales representativos** seleccionados estadísticamente de distintos años del periodo histórico de `{meteo.radiation_db}` + `{meteo.meteo_db}`. En total suma exactamente **`{_fmt_es(meteo.tmy_hours_count, 0)}` horas** (un año completo no bisiesto: `365 × 24 = 8.760 h`).",
        "",
        f"Como cada mes procede de un año distinto en el JSON bruto (`{meteo.tmy_file_path}`), para poder operar con una serie temporal continua en `pandas` y `pvlib` normalizamos todas las marcas `YYYYMMDD:HHMM` a un **año calendario de referencia no bisiesto (`{meteo.reference_year_utc}` UTC)**, con índice estrictamente horario y monótono (`{meteo.reference_year_utc}-01-01T00:00:00+00:00` a `{meteo.reference_year_utc}-12-31T23:00:00+00:00`) y **cero valores nulos (`NaN`)**.",
        "",
        "### ¿Por qué es tan importante `irradiance_time_offset`?",
        f"En el satélite europeo `{meteo.radiation_db}`, la irradiancia registrada en la marca horaria `HH:00 UTC` no se mide exactamente en el minuto `:00` ni en el centro `:30`, sino en el instante de barrido del satélite Meteosat sobre nuestra latitud, documentado oficialmente en el fichero `TMY` como **`irradiance_time_offset = +{_fmt_es(meteo.irradiance_time_offset_h, 4)} h`** (`+{_fmt_es(offset_min, 2)} min`).",
        "",
        f"> **Justificación física aplicada:** {meteo.solar_time_offset_justification} Si desplazáramos arbitrariamente `+30 min`, al amanecer y al atardecer la posición solar calculada estaría desfasada respecto al haz medido por el satélite, introduciendo errores severos en la masa de aire y la transposición `Perez`.",
        "",
        "### Resumen Climático Verificado del Emplazamiento (`TMY 8.760 h`)",
        "",
        "| Magnitud Meteorológica (`TMY` Oficial) | Valor Verificado | Significado Didáctico |",
        "| :--- | ---: | :--- |",
        f"| Irradiación Horizontal Global (`GHI` anual) | **{_fmt_es(meteo.annual_ghi_kwh_m2, 2)} kWh/m²/año** | Energía total sobre suelo plano horizontal. |",
        f"| Irradiación Directa Normal (`DNI` anual) | **{_fmt_es(meteo.annual_dni_kwh_m2, 2)} kWh/m²/año** | Haz directo perpendicular al Sol (clave para seguidores a 1 eje). |",
        f"| Irradiación Difusa Horizontal (`DHI` anual) | **{_fmt_es(meteo.annual_dhi_kwh_m2, 2)} kWh/m²/año** | Radiación dispersada por atmósfera y nubes. |",
        f"| Temperatura ambiente media (mín. / máx.) | **{_fmt_es(meteo.temp_air_mean_c, 2)} °C** (`{_fmt_es(meteo.temp_air_min_c, 2)}` / `{_fmt_es(meteo.temp_air_max_c, 2)} °C`) | Clima continental de montaña media (`{_fmt_es(meteo.elevation_m, 1)} m`): favorece la eficiencia FV. |",
        f"| Velocidad del viento oficial a `10 m` (`WS10m`) | **{_fmt_es(meteo.wind_speed_10m_mean_m_s, 2)} m/s** | Medida meteorológica estándar `ERA5` a 10 metros sobre el suelo. |",
        f"| Velocidad del viento ajustada a `2 m` (altura de módulos) | **{_fmt_es(meteo.wind_speed_2m_mean_m_s, 2)} m/s** | Trasladada con ley potencial (`10 m → 2 m`) para el enfriamiento convectivo real. |",
        "",
        "### Perfil de Horizonte Topográfico DEM y Conversión de Azimut",
        f"El perfil de relieve circundante (`{meteo.horizon_file_path}`) contiene **`{meteo.horizon_points_count}` puntos** alrededor de los `360°`, con una obstrucción máxima de **`{_fmt_es(meteo.horizon_max_deg, 2)}°`** y una media de **`{_fmt_es(meteo.horizon_mean_deg, 2)}°`**. Un punto técnico crítico donde suelen producirse errores graves es la **convención de azimut**:",
        "* **Convención PVGIS (`A`):** `0° = Sur`, `-90° = Este`, `+90° = Oeste`, `±180° = Norte`.",
        "* **Convención brújula (`pvlib`):** `0° = Norte`, `90° = Este`, `180° = Sur`, `270° = Oeste`.",
        "* **Conversión aplicada:** `az_brújula = (A + 180) mod 360`, cerrando el ciclo en `0°/360°` para interpolar continuamente sin saltos en el Norte.",
        "",
        f"Al aplicar la máscara de horizonte DEM sobre el `TMY`, el número de horas con `DNI > 0` bloqueadas residualmente es **`{fixed.horizon_shaded_hours_with_raw_dni}` h** en `B2_FIXED` y **`{tracker.horizon_shaded_hours_with_raw_dni}` h** en `B2_TRACKER`. Esto es completamente esperado y saludable: el `TMY` descargado de PVGIS ya incorpora el horizonte local (`use_horizon = true`), de modo que la etapa `horizon_dem` de nuestro motor garantiza coherencia física sin doble contaje y protege el código ante cualquier `TMY` sin horizonte.",
        "",
        "---",
        "",
        "## 3. Cadena Física de Simulación Horaria (`pvlib` `8.760 h`)",
        "",
        f"En la Fase 2 obtuvimos una primera estimación multiplicando la potencia por un valor anual de PVGIS con pérdidas fijas del `14 %`. En esta Fase 3 modelamos la física completa hora a hora con **`pvlib {phase3_summary.pvlib_version}`** siguiendo una cadena rigurosa de 6 eslabones:",
        "",
        f"1. **Posición solar aparente (`nrel_numpy`):** calcula altura, cenit y azimut solar exactos en `timestamp_utc + {_fmt_es(meteo.solar_time_offset_applied_h, 4)} h` usando la altitud (`{_fmt_es(meteo.elevation_m, 1)} m`), presión y temperatura reales de cada hora.",
        f"2. **Orientación fija vs. seguimiento 1 eje con *backtracking*:**",
        f"   * **`B2_FIXED`:** mesas fijas a **`{_fmt_es(fixed.tilt_deg, 1)}°`** mirando al Sur (**`{_fmt_es(fixed.azimuth_deg, 1)}°`** brújula, `GCR = {_fmt_es(fixed.gcr, 4)}`).",
        f"   * **`B2_TRACKER`:** eje horizontal Norte-Sur (`{_fmt_es(tracker.tilt_deg, 1)}°`, `{_fmt_es(tracker.azimuth_deg, 1)}°`), giro máximo mecánico **`±{_fmt_es(tracker.tracker_max_tilt_deg or 55.0, 1)}°`**, **`GCR = {_fmt_es(tracker.gcr, 2)}`** y algoritmo ***backtracking* activado** (`pvlib.tracking.singleaxis`). Al amanecer y al atardecer, en lugar de dejar que una fila proyecte sombra sobre la siguiente, el *backtracking* aplana progresivamente el ángulo de los seguidores para evitar el autosombreado directo entre filas.",
        "3. **Transposición anisotrópica `Perez` (`POA`):** convierte `GHI`, `DNI` y `DHI` en irradiancia real sobre el plano del módulo (`POA`, *Plane of Array*), considerando el cielo circunsolar, el brillo del horizonte y la reflexión del suelo (albedo).",
        "4. **Óptica del vidrio frontal (`IAM` físico) y suciedad (*soiling*):** cuando la luz incide muy oblicua sobre el cristal, parte rebota. Aplicamos el modelo físico de Fresnel (`pvlib.iam.physical`) con recubrimiento antirreflejo (`n_ar`) para la componente directa y un factor difuso parametrizado, seguido de las pérdidas por polvo/suciedad superficial (*soiling*).",
        f"5. **Ajuste de viento `10 m → 2 m` y temperatura real de célula (`pvsyst_cell`):** el viento a altura de paneles (`2 m`) es menor que a `10 m` por rozamiento con el terreno (`v_2m = v_10m · (2/10)^0,143`, factor `0,7944`). Con `pvlib.temperature.pvsyst_cell` (`U_c`, `U_v`) obtenemos la temperatura de cada hora: el calor reduce la potencia (`γ_pdc = -0,30 %/°C`), mientras que en mañanas frías de invierno a alta cota (`T_cell < 25 °C`) los módulos experimentan incluso **ganancia térmica real**. La temperatura diurna media de célula resulta **{_fmt_es(fixed.mean_daytime_temp_cell_c, 2)} °C** (máx. **{_fmt_es(fixed.max_temp_cell_c, 2)} °C**) en `B2_FIXED` y **{_fmt_es(tracker.mean_daytime_temp_cell_c, 2)} °C** (máx. **{_fmt_es(tracker.max_temp_cell_c, 2)} °C**) en `B2_TRACKER`.",
        f"6. **Cadena eléctrica DC → Inversor AC (`DC/AC = {_fmt_es(fixed.dc_ac_ratio, 2)}`) y *clipping* AC:** tras `LID`, *mismatch*, cableado DC y eficiencia del inversor, si la potencia generada supera la potencia nominal del inversor (`{_fmt_es(fixed.power_kwac, 2)} kWac` en fija / `{_fmt_es(tracker.power_kwac, 2)} kWac` en seguidor), el inversor recorta el excedente (***clipping* AC**). Lejos de ser un fallo, un *clipping* muy moderado demuestra que el ratio **`DC/AC = {_fmt_es(fixed.dc_ac_ratio, 2)}`** aprovecha mejor el inversor durante la mayor parte del año: solo se recorta el **{_fmt_es(fixed.clipping_loss_pct_of_ac_preclip, 2)} %** (**{_fmt_es(fixed.clipping_loss_kwh, 2)} kWh** en **{fixed.clipping_hours_count} h**, día pico {fixed_peak_clip_str}) en `B2_FIXED` y el **{_fmt_es(tracker.clipping_loss_pct_of_ac_preclip, 2)} %** (**{_fmt_es(tracker.clipping_loss_kwh, 2)} kWh** en **{tracker.clipping_hours_count} h**, día pico {tracker_peak_clip_str}) en `B2_TRACKER`. Finalmente se aplican cableado AC, transformador BT/MT y disponibilidad técnica.",
        "",
        "---",
        "",
        f"## 4. Política *Zero-Hallucination*: Datos Oficiales Verificados vs. Supuestos de Ingeniería (`{n_assumptions}` parámetros `assumption_not_datasheet`)",
        "",
        "Para mantener transparencia total y evitar confundir datos medidos oficialmente con hipótesis de ingeniería preliminar, separamos en dos tablas estrictamente diferenciadas qué valores proceden de fuentes oficiales y cuáles son supuestos parametrizados (`assumption_not_datasheet`) pendientes de sustituir por hojas de fabricante (*datasheets*) y campañas de campo:",
        "",
        "### 4.A. Datos Oficiales Verificados (Leídos Dinámicamente de Fuentes Oficiales / Fase 2)",
        "",
        "| Bloque de Datos Oficiales | Magnitudes Verificadas | Fuente / Archivo Trazable |",
        "| :--- | :--- | :--- |",
        f"| **Emplazamiento y Parcela** | RC `{phase3_summary.cadastral_reference_20}`, Lat `{_fmt_es(meteo.latitude_deg, 6)}°`, Lon `{_fmt_es(meteo.longitude_deg, 5)}°`, altitud `{_fmt_es(meteo.elevation_m, 1)} m` | Catastro INSPIRE/OVC · IGN MDT05 · PVGIS DEM |",
        f"| **Layout `B2_FIXED`** | `{fixed.n_tables}` mesas, `{fixed.n_modules}` módulos, **{_fmt_es(fixed.power_kwp, 2)} kWp** / **{_fmt_es(fixed.power_kwac, 2)} kWac** (`DC/AC = {_fmt_es(fixed.dc_ac_ratio, 2)}`), `{_fmt_es(fixed.tilt_deg, 1)}°` Sur, `GCR = {_fmt_es(fixed.gcr, 4)}` | `data/processed/phase2_layout_comparison.json` |",
        f"| **Layout `B2_TRACKER`** | `{tracker.n_tables}` mesas, `{tracker.n_modules}` módulos, **{_fmt_es(tracker.power_kwp, 2)} kWp** / **{_fmt_es(tracker.power_kwac, 2)} kWac** (`DC/AC = {_fmt_es(tracker.dc_ac_ratio, 2)}`), eje `0,0°` N-S, `±{_fmt_es(tracker.tracker_max_tilt_deg or 55.0, 1)}°`, `GCR = {_fmt_es(tracker.gcr, 2)}` | `data/processed/phase2_layout_comparison.json` |",
        f"| **Serie Meteorológica `TMY`** | `{meteo.tmy_hours_count}` horas (`{meteo.radiation_db}` + `{meteo.meteo_db}`), `irradiance_time_offset = +{_fmt_es(meteo.irradiance_time_offset_h, 4)} h`, `WS10m` a `10,0 m` | `{meteo.tmy_file_path}` |",
        f"| **Horizonte Topográfico DEM** | `{meteo.horizon_points_count}` puntos 360°, máx. `{_fmt_es(meteo.horizon_max_deg, 2)}°`, media `{_fmt_es(meteo.horizon_mean_deg, 2)}°` | `{meteo.horizon_file_path}` |",
        f"| **Variabilidad Interanual `MRcalc` (19 años)** | `GII_design`: `σ = {_fmt_es(fixed.exceedance.uncertainty_budget.sigma_interannual_pct, 2)} %` · `GII_opt`: `σ = {_fmt_es(tracker.exceedance.uncertainty_budget.sigma_interannual_pct, 2)} %` · `DNI` ref.: `{_fmt_es(tracker.exceedance.uncertainty_budget.sigma_dni_reference_pct, 2)} %` | `data/processed/phase2_pvgis_resource.json` |",
        f"| **Referencias Cruzadas `PVGIS PVcalc`** | `fixed_design`: `{_fmt_es(cv_fixed.poa_pvgis_kwh_m2, 2)} kWh/m²`, `{_fmt_es(cv_fixed.yield_pvgis_kwh_kwp, 2)} kWh/kWp` · `tracker_1axis`: `{_fmt_es(cv_tracker.poa_pvgis_kwh_m2, 2)} kWh/m²`, `{_fmt_es(cv_tracker.yield_pvgis_kwh_kwp, 2)} kWh/kWp` | `data/processed/phase2_pvgis_resource.json` |",
        "",
        f"### 4.B. Tabla Completa de Supuestos Parametrizados de Ingeniería (`{n_assumptions}` parámetros `assumption_not_datasheet`)",
        "",
        "| # | Clave YAML (`parameter_key`) | Parámetro de Ingeniería | Valor | Unidad | Clasificación | Sección YAML | Justificación Técnica |",
        "| :---: | :--- | :--- | ---: | :--- | :---: | :--- | :--- |",
        *assumption_rows,
        "",
        "---",
        "",
        "## 5. Resultados Horarios, Estacionalidad, Árbol de Pérdidas (`12` Etapas), `PR` IEC 61724 y Comparativa `B2_FIXED` vs. `B2_TRACKER`",
        "",
        "### ¿Qué es el *Performance Ratio* (`PR`) según la norma IEC 61724-1?",
        "El ***Performance Ratio* (`PR`)** mide qué porcentaje de la energía solar que incide sobre los módulos acaba convirtiéndose realmente en electricidad AC neta inyectada a red, descontando todas las pérdidas ópticas, térmicas, eléctricas y de disponibilidad:",
        "",
        "$$\\text{PR} = \\frac{E_{\\text{AC,neta}}}{P_{\\text{DC,nom}} \\cdot H_{\\text{POA}}} \\times 100$$",
        "",
        "Un `PR` moderno en plantas utility-scale suele situarse entre el **`78 %` y el `88 %`**; en climas frescos de media montaña como el analizado (con temperaturas medias moderadas y tecnología N-type eficiente) es normal observar valores en torno al **`84 %–85 %`**.",
        "",
        "### A. Tabla Comparativa Principal (`B2_FIXED` vs. `B2_TRACKER`)",
        "",
        "| Indicador Técnico (Año 1 `P50` y `30` Años) | `B2_FIXED` (Fija 28° Sur) | `B2_TRACKER` (Seguidor 1 Eje) | Diferencia (`TRACKER - FIXED`) |",
        "| :--- | ---: | ---: | ---: |",
        f"| Potencia DC instalada (`kWp`) | {_fmt_es(fixed.power_kwp, 2)} kWp | **{_fmt_es(tracker.power_kwp, 2)} kWp** | {_fmt_signed_es(comp.delta_power_kwp, 2, ' kWp')} ({_fmt_signed_es(comp.delta_power_pct, 2, ' %')}) |",
        f"| Potencia AC nominal inversor (`kWac`) | {_fmt_es(fixed.power_kwac, 2)} kWac | **{_fmt_es(tracker.power_kwac, 2)} kWac** | {_fmt_signed_es(tracker.power_kwac - fixed.power_kwac, 2, ' kWac')} |",
        f"| Irradiación en plano `POA` (`H(i)_y`) | {_fmt_es(fixed.annual_poa_kwh_m2, 2)} kWh/m² | **{_fmt_es(tracker.annual_poa_kwh_m2, 2)} kWh/m²** | {_fmt_signed_es(comp.delta_poa_kwh_m2, 2, ' kWh/m²')} ({_fmt_signed_es(comp.poa_gain_pct, 2, ' %')}) |",
        f"| **Energía AC Neta Anual `P50` (Año 1)** | **{_fmt_es(fixed.annual_energy_net_mwh, 2)} MWh/año** | **{_fmt_es(tracker.annual_energy_net_mwh, 2)} MWh/año** | **{_fmt_signed_es(comp.delta_annual_energy_p50_mwh, 2, ' MWh/año')} ({_fmt_signed_es(comp.annual_energy_p50_gain_pct, 2, ' %')})** |",
        f"| **Energía AC Bancable `P90` (Año 1)** | **{_fmt_es(fixed.exceedance.year1.p90_mwh, 2)} MWh/año** | **{_fmt_es(tracker.exceedance.year1.p90_mwh, 2)} MWh/año** | **{_fmt_signed_es(comp.delta_annual_energy_p90_mwh, 2, ' MWh/año')} ({_fmt_signed_es(comp.annual_energy_p90_gain_pct, 2, ' %')})** |",
        f"| Rendimiento Específico `P50` (`kWh/kWp/año`) | {_fmt_es(fixed.specific_yield_kwh_kwp_yr, 2)} | **{_fmt_es(tracker.specific_yield_kwh_kwp_yr, 2)}** | {_fmt_signed_es(comp.delta_specific_yield_kwh_kwp, 2)} ({_fmt_signed_es(comp.specific_yield_gain_pct, 2, ' %')}) |",
        f"| ***Performance Ratio* (`PR` IEC 61724-1)** | **{_fmt_es(fixed.performance_ratio_pct, 2)} %** | **{_fmt_es(tracker.performance_ratio_pct, 2)} %** | {_fmt_signed_es(comp.delta_pr_pct_points, 2, ' pp')} |",
        f"| Horas equivalentes DC / AC (`h/año`) | {_fmt_es(fixed.equivalent_hours_dc_h, 1)} / {_fmt_es(fixed.equivalent_hours_ac_h, 1)} h | {_fmt_es(tracker.equivalent_hours_dc_h, 1)} / {_fmt_es(tracker.equivalent_hours_ac_h, 1)} h | — |",
        f"| Factor de capacidad DC / AC (`%`) | {_fmt_es(fixed.capacity_factor_dc_pct, 2)} % / {_fmt_es(fixed.capacity_factor_ac_pct, 2)} % | {_fmt_es(tracker.capacity_factor_dc_pct, 2)} % / {_fmt_es(tracker.capacity_factor_ac_pct, 2)} % | — |",
        f"| Pérdida por *clipping* AC (`%` / `kWh` / `h`) | {_fmt_es(fixed.clipping_loss_pct_of_ac_preclip, 2)} % ({_fmt_es(fixed.clipping_loss_kwh, 1)} kWh · {fixed.clipping_hours_count} h) | {_fmt_es(tracker.clipping_loss_pct_of_ac_preclip, 2)} % ({_fmt_es(tracker.clipping_loss_kwh, 1)} kWh · {tracker.clipping_hours_count} h) | {_fmt_signed_es(tracker.clipping_loss_pct_of_ac_preclip - fixed.clipping_loss_pct_of_ac_preclip, 2, ' pp')} |",
        f"| Energía Acumulada `{lifetime}` Años (`P50` / `P90`) | {_fmt_es(fixed.exceedance.lifetime_total_p50_mwh, 2)} / {_fmt_es(fixed.exceedance.lifetime_total_p90_mwh, 2)} MWh | **{_fmt_es(tracker.exceedance.lifetime_total_p50_mwh, 2)} / {_fmt_es(tracker.exceedance.lifetime_total_p90_mwh, 2)} MWh** | {_fmt_signed_es(comp.delta_lifetime_30yr_p50_mwh, 2)} / {_fmt_signed_es(comp.delta_lifetime_30yr_p90_mwh, 2)} MWh |",
        "",
        f"> **Selección técnica determinista (mayor energía bancable `P90` Año 1):** {comp.recommendation_note}",
        "",
        "### B. Estacionalidad Mensual (`12` Meses) y Perfiles Horarios",
        "",
        f"![Producción mensual B2_FIXED vs B2_TRACKER]({fig_monthly})",
        "",
        "| Mes | Fija `POA` (`kWh/m²`) | Fija `E_net` (`MWh`) | Fija `E_esp` (`kWh/kWp`) | Fija `PR` | Seguidor `POA` (`kWh/m²`) | Seguidor `E_net` (`MWh`) | Seguidor `E_esp` (`kWh/kWp`) | Seguidor `PR` | `Δ E_net` (`MWh`) |",
        "| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
        *monthly_rows,
        f"| **TOTAL ANUAL** | **{_fmt_es(fixed.annual_poa_kwh_m2, 2)}** | **{_fmt_es(fixed.annual_energy_net_mwh, 2)}** | **{_fmt_es(fixed.specific_yield_kwh_kwp_yr, 2)}** | **{_fmt_es(fixed.performance_ratio_pct, 2)} %** | **{_fmt_es(tracker.annual_poa_kwh_m2, 2)}** | **{_fmt_es(tracker.annual_energy_net_mwh, 2)}** | **{_fmt_es(tracker.specific_yield_kwh_kwp_yr, 2)}** | **{_fmt_es(tracker.performance_ratio_pct, 2)} %** | **{_fmt_signed_es(comp.delta_annual_energy_p50_mwh, 2)}** |",
        "",
        f"![Perfiles diarios en solsticios y día máximo de clipping AC]({fig_solstices})",
        "",
        "* **Lectura física de los solsticios:** En invierno (`21 de diciembre`), el Sol describe un arco bajo al Sur y la mesa fija a `28°` capta mejor la radiación que el eje horizontal del seguidor; en primavera y verano (`21 de junio`), el seguidor sigue al Sol de Este a Oeste ensanchando notablemente la curva de potencia durante la mañana y la tarde.",
        f"* **Lectura física del *clipping* AC:** Con `DC/AC = {_fmt_es(fixed.dc_ac_ratio, 2)}`, el recorte se concentra en horas centrales despejadas y frescas de primavera (día pico {fixed_peak_clip_str} en fija y {tracker_peak_clip_str} en seguidor), cuando la radiación es alta pero la temperatura ambiente aún no calienta en exceso las células.",
        "",
        "### C. Árbol Completo de Pérdidas (`12` Etapas Telescópicas — *Waterfall*)",
        "",
        f"![Árbol de pérdidas waterfall B2_FIXED y B2_TRACKER]({fig_waterfall})",
        "",
        _render_waterfall_table(fixed),
        "",
        _render_waterfall_table(tracker),
        "",
        "---",
        "",
        f"## 6. Análisis Probabilístico (`P50 / P75 / P90 / P99`) y Proyección de Degradación a `{lifetime}` Años",
        "",
        "### ¿Qué significan `P50`, `P75`, `P90` y `P99` y por qué los bancos financian con `P90`?",
        "La producción real de un parque solar varía cada año porque el clima cambia y porque cualquier modelo físico tiene margen de incertidumbre. Los niveles **`PXX`** indican la energía mínima que la planta **superará con una probabilidad del `XX %`**:",
        "* **`P50` (mediana esperada):** 50 % de probabilidad de superarla (caso base para evaluar rentabilidad esperada del accionista).",
        "* **`P75` (escenario moderadamente conservador):** 75 % de probabilidad de superarla.",
        "* **`P90` (escenario bancable en *project finance*):** 90 % de probabilidad de superarla (solo 1 de cada 10 años quedaría por debajo). **Los bancos dimensionan la deuda sobre `P90`** (exigiendo un ratio de cobertura del servicio de la deuda `DSCR` suficiente incluso en un año malo) porque su prioridad no es capturar beneficios extraordinarios en años soleados, sino asegurarse de cobrar puntualmente las cuotas del préstamo incluso en un año nublado.",
        "* **`P99` (estrés extremo):** escenario de cola muy desfavorable (99 % de probabilidad de superación).",
        "",
        "### A. Presupuesto de Incertidumbre Combinado en Cuadratura (`RSS`)",
        "Las fuentes de incertidumbre independientes se combinan en cuadratura (*Root Sum of Squares*, `RSS`: $\\sigma_{\\text{total}} = \\sqrt{\\sum \\sigma_i^2}$). A largo plazo (`N = 30` años), la variabilidad climática aleatoria año a año se promedia y se reduce por un factor **`1 / sqrt(N)`** (`1 / √30`), mientras que las incertidumbres sistemáticas (satélite, transposición, modelo FV, suciedad/disponibilidad y degradación) permanecen:",
        "",
        "| Componente de Incertidumbre (`σ`, %) | `B2_FIXED` | `B2_TRACKER` | Origen / Clasificación |",
        "| :--- | ---: | ---: | :--- |",
        f"| Variabilidad climática interanual (`MRcalc 2005–2023`) | {_fmt_es(fixed.exceedance.uncertainty_budget.sigma_interannual_pct, 2)} % (`{fixed.exceedance.uncertainty_budget.interannual_source_variable}`) | {_fmt_es(tracker.exceedance.uncertainty_budget.sigma_interannual_pct, 2)} % (`{tracker.exceedance.uncertainty_budget.interannual_source_variable}` proxy) | Oficial PVGIS `MRcalc` (`DNI` ref.: `{_fmt_es(tracker.exceedance.uncertainty_budget.sigma_dni_reference_pct, 2)} %`) |",
        f"| Sesgo de datos satelitales (`PVGIS-SARAH3`) | {_fmt_es(fixed.exceedance.uncertainty_budget.sigma_satellite_data_pct, 2)} % | {_fmt_es(tracker.exceedance.uncertainty_budget.sigma_satellite_data_pct, 2)} % | `assumption_not_datasheet` |",
        f"| Modelo de transposición `Perez` | {_fmt_es(fixed.exceedance.uncertainty_budget.sigma_transposition_pct, 2)} % | {_fmt_es(tracker.exceedance.uncertainty_budget.sigma_transposition_pct, 2)} % | `assumption_not_datasheet` |",
        f"| Modelo físico FV (óptico/térmico/eléctrico) | {_fmt_es(fixed.exceedance.uncertainty_budget.sigma_pv_model_pct, 2)} % | {_fmt_es(tracker.exceedance.uncertainty_budget.sigma_pv_model_pct, 2)} % | `assumption_not_datasheet` |",
        f"| Suciedad superficial y disponibilidad | {_fmt_es(fixed.exceedance.uncertainty_budget.sigma_soiling_availability_pct, 2)} % | {_fmt_es(tracker.exceedance.uncertainty_budget.sigma_soiling_availability_pct, 2)} % | `assumption_not_datasheet` |",
        f"| Incertidumbre de degradación largo plazo | {_fmt_es(fixed.exceedance.uncertainty_budget.sigma_degradation_pct, 2)} % | {_fmt_es(tracker.exceedance.uncertainty_budget.sigma_degradation_pct, 2)} % | `assumption_not_datasheet` |",
        f"| **Incerteza Combinada Año 1 (`σ_total,1yr`)** | **{_fmt_es(fixed.exceedance.uncertainty_budget.sigma_total_year1_pct, 2)} %** | **{_fmt_es(tracker.exceedance.uncertainty_budget.sigma_total_year1_pct, 2)} %** | `RSS` Año 1 |",
        f"| **Incerteza Combinada Promedio `{lifetime}` Años (`σ_lifetime`)** | **{_fmt_es(fixed.exceedance.uncertainty_budget.sigma_lifetime_avg_pct, 2)} %** | **{_fmt_es(tracker.exceedance.uncertainty_budget.sigma_lifetime_avg_pct, 2)} %** | `RSS` con reducción `1/√{lifetime}` |",
        "",
        f"> **Nota sobre el proxy interanual del seguidor:** {tracker.exceedance.uncertainty_budget.interannual_proxy_note}",
        "",
        "### B. Niveles de Excedencia Año 1 y Acumulado Bancable a `30` Años",
        "",
        "| Escenario | `P50` Año 1 (`MWh`) | `P75` Año 1 (`MWh`) | `P90` Año 1 (`MWh`) | `P99` Año 1 (`MWh`) | Ratio `P90/P50` | Acum. `30 a` `P50` (`MWh`) | Acum. `30 a` `P75` (`MWh`) | Acum. `30 a` `P90` (`MWh`) | Acum. `30 a` `P99` (`MWh`) |",
        "| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
        f"| **`B2_FIXED`** | {_fmt_es(fixed.exceedance.year1.p50_mwh, 2)} | {_fmt_es(fixed.exceedance.year1.p75_mwh, 2)} | **{_fmt_es(fixed.exceedance.year1.p90_mwh, 2)}** | {_fmt_es(fixed.exceedance.year1.p99_mwh, 2)} | {_fmt_es(fixed.exceedance.year1.p90_to_p50_ratio, 4)} | {_fmt_es(fixed.exceedance.lifetime_total_p50_mwh, 2)} | {_fmt_es(fixed.exceedance.lifetime_total_p75_mwh, 2)} | **{_fmt_es(fixed.exceedance.lifetime_total_p90_mwh, 2)}** | {_fmt_es(fixed.exceedance.lifetime_total_p99_mwh, 2)} |",
        f"| **`B2_TRACKER`** | {_fmt_es(tracker.exceedance.year1.p50_mwh, 2)} | {_fmt_es(tracker.exceedance.year1.p75_mwh, 2)} | **{_fmt_es(tracker.exceedance.year1.p90_mwh, 2)}** | {_fmt_es(tracker.exceedance.year1.p99_mwh, 2)} | {_fmt_es(tracker.exceedance.year1.p90_to_p50_ratio, 4)} | {_fmt_es(tracker.exceedance.lifetime_total_p50_mwh, 2)} | {_fmt_es(tracker.exceedance.lifetime_total_p75_mwh, 2)} | **{_fmt_es(tracker.exceedance.lifetime_total_p90_mwh, 2)}** | {_fmt_es(tracker.exceedance.lifetime_total_p99_mwh, 2)} |",
        "",
        f"### C. Proyección de Degradación Compuesta (`{_fmt_es(tracker.exceedance.annual_degradation_pct, 2)} %/año`, Retención Año `{lifetime}` = `{_fmt_es(tracker.exceedance.year_final_retention_pct, 2)} %`)",
        "",
        f"![Curva de excedencia P50/P90 y degradación a 30 años]({fig_exceedance})",
        "",
        "| Hito Temporal | Retención Módulo | `B2_FIXED` `P50` (`MWh`) | `B2_FIXED` `P90` (`MWh`) | `B2_TRACKER` `P50` (`MWh`) | `B2_TRACKER` `P90` (`MWh`) | Ventaja `P90` (`MWh`) |",
        "| :--- | ---: | ---: | ---: | ---: | ---: | ---: |",
        *degrad_rows,
        "",
        "---",
        "",
        "## 7. Validación Cruzada Independiente: `pvlib` vs. `PVGIS v5.3`",
        "",
        "Comparar nuestro modelo horario detallado contra la herramienta oficial europea **JRC PVGIS** es una prueba fundamental de calidad en ingeniería: evita errores silenciosos de signos, unidades o geometría y permite entender exactamente de dónde proviene cada punto porcentual de diferencia.",
        "",
        "| Escenario | Config. PVGIS | `POA` `pvlib` (`kWh/m²`) | `POA` `PVGIS` (`kWh/m²`) | `Δ POA` (`%`) | `E_y` `pvlib` (`kWh/kWp`) | `E_y` `PVGIS` (`kWh/kWp`) | `Δ E_y` (`%`) | Pérd. `pvlib` | Pérd. `PVGIS` |",
        "| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
        f"| **`B2_FIXED`** | `{cv_fixed.pvgis_config_id}` | {_fmt_es(cv_fixed.poa_pvlib_kwh_m2, 2)} | {_fmt_es(cv_fixed.poa_pvgis_kwh_m2, 2)} | **{_fmt_signed_es(cv_fixed.poa_delta_pct, 2, ' %')}** | {_fmt_es(cv_fixed.yield_pvlib_kwh_kwp, 2)} | {_fmt_es(cv_fixed.yield_pvgis_kwh_kwp, 2)} | **{_fmt_signed_es(cv_fixed.yield_delta_pct, 2, ' %')}** | {_fmt_es(cv_fixed.pvlib_loss_total_pct, 2)} % | {_fmt_es(cv_fixed.pvgis_loss_total_pct, 2)} % |",
        f"| **`B2_TRACKER`** | `{cv_tracker.pvgis_config_id}` | {_fmt_es(cv_tracker.poa_pvlib_kwh_m2, 2)} | {_fmt_es(cv_tracker.poa_pvgis_kwh_m2, 2)} | **{_fmt_signed_es(cv_tracker.poa_delta_pct, 2, ' %')}** | {_fmt_es(cv_tracker.yield_pvlib_kwh_kwp, 2)} | {_fmt_es(cv_tracker.yield_pvgis_kwh_kwp, 2)} | **{_fmt_signed_es(cv_tracker.yield_delta_pct, 2, ' %')}** | {_fmt_es(cv_tracker.pvlib_loss_total_pct, 2)} % | {_fmt_es(cv_tracker.pvgis_loss_total_pct, 2)} % |",
        "",
        "### Explicación Física de las Diferencias Observadas",
        f"* **En `B2_TRACKER` (`ΔPOA = {_fmt_signed_es(cv_tracker.poa_delta_pct, 2, ' %')}`, `ΔE_y = {_fmt_signed_es(cv_tracker.yield_delta_pct, 2, ' %')}`):** {cv_tracker.discrepancy_explanation}",
        f"* **En `B2_FIXED` (`ΔPOA = {_fmt_signed_es(cv_fixed.poa_delta_pct, 2, ' %')}`, `ΔE_y = {_fmt_signed_es(cv_fixed.yield_delta_pct, 2, ' %')}`):** {cv_fixed.discrepancy_explanation}",
        "",
        "> **Conclusión de validación cruzada:** La diferencia negativa en irradiación `POA` del seguidor (`"
        f"{_fmt_signed_es(cv_tracker.poa_delta_pct, 2, ' %')}`) **no es un fallo del modelo**, sino la firma física esperada de introducir las restricciones reales de una planta en suelo (tope mecánico **`±55°`** y ***backtracking*** con `GCR = 0,38`) frente al seguidor ideal sin límites de giro ni filas adyacentes que calcula PVGIS.",
        "",
        "---",
        "",
        "## 8. Matriz Final Gate 3 (`Doble Veredicto`) e Insumos Preparados para la Fase 4 (Modelo Financiero)",
        "",
        "### A. Resumen del Doble Veredicto Gate 3",
        "",
        "| Dimensión del Dictamen Gate 3 | Veredicto | Lectura Práctica |",
        "| :--- | :---: | :--- |",
        f"| **Dictamen Heredado Fase 1 (`Gate 1` Regulatorio)** | {_verdict_label(gate3.inherited_phase1_verdict)} | Bloqueo ambiental/forestal vigente (**{_fmt_es(gate3.inherited_phase1_net_free_area_m2, 2)} m²** libres legales). |",
        f"| **Dictamen Heredado Fase 2 (`Gate 2` Técnico / Global)** | {_verdict_label(gate3.inherited_phase2_technical_verdict)} / {_verdict_label(gate3.inherited_phase2_overall_verdict)} | Recurso óptimo (`GO`), escala reducida y evacuación MT condicionada. |",
        f"| **Dictamen Técnico Propio de Simulación Fase 3** | {_verdict_label(gate3.technical_phase3_verdict)} | Evalúa exclusivamente los `5` criterios físicos, probabilísticos y de validación cruzada de `pvlib`. |",
        f"| **Veredicto Global Consolidado (`Gate 3`)** | {_verdict_label(gate3.overall_verdict)} | Prioridad determinista `NO_GO > CONDICIONADO > GO` preservando el bloqueo regulatorio de Fase 1. |",
        "",
        "### B. Evaluación Detallada de los `5` Criterios Técnicos del Gate 3",
        "",
        "| Criterio Técnico Gate 3 | Valor Medido (`pvlib`) | Umbral / Referencia | Veredicto | Justificación Técnica |",
        "| :--- | :--- | :--- | :---: | :--- |",
        *gate3_rows,
        "",
        f"> **Síntesis oficial Gate 3:** {gate3.summary_explanation}",
        "",
        "### C. Condiciones y Traspaso de Insumos hacia la Fase 4 (Modelo Económico-Financiero)",
        "",
        conditions_md,
        "",
        "| Insumo Energético-Técnico para Fase 4 | Caso Base Recomendado (`"
        f"{recommended_sc.layout_id}`) | Caso Sensibilidad (`B2_FIXED`) | Fuente Trazable |",
        "| :--- | ---: | ---: | :--- |",
        f"| Potencia DC / AC para dimensionamiento CAPEX y OPEX | **{_fmt_es(recommended_sc.power_kwp, 2)} kWp** / {_fmt_es(recommended_sc.power_kwac, 2)} kWac | {_fmt_es(fixed.power_kwp, 2)} kWp / {_fmt_es(fixed.power_kwac, 2)} kWac | `phase3_summary.json` |",
        f"| Producción Año 1 `P50` (ingresos caso base) | **{_fmt_es(recommended_sc.exceedance.year1.p50_mwh, 2)} MWh/año** | {_fmt_es(fixed.exceedance.year1.p50_mwh, 2)} MWh/año | `phase3_summary.json` |",
        f"| Producción Año 1 `P75` / `P90` (deuda *project finance*) | **{_fmt_es(recommended_sc.exceedance.year1.p75_mwh, 2)}** / **{_fmt_es(recommended_sc.exceedance.year1.p90_mwh, 2)} MWh/año** | {_fmt_es(fixed.exceedance.year1.p75_mwh, 2)} / {_fmt_es(fixed.exceedance.year1.p90_mwh, 2)} MWh/año | `phase3_summary.json` |",
        f"| Energía Acumulada `{lifetime}` Años (`P50` / `P90`) | **{_fmt_es(recommended_sc.exceedance.lifetime_total_p50_mwh, 2)}** / **{_fmt_es(recommended_sc.exceedance.lifetime_total_p90_mwh, 2)} MWh** | {_fmt_es(fixed.exceedance.lifetime_total_p50_mwh, 2)} / {_fmt_es(fixed.exceedance.lifetime_total_p90_mwh, 2)} MWh | Serie anual 1..{lifetime} en `phase3_summary.json` |",
        f"| Serie horaria `8.760 h` para captura de precios OMIE/PPA | `{recommended_sc.hourly_csv_path}` | `{fixed.hourly_csv_path}` | CSVs horarios `RF-031` |",
        f"| Corredor de evacuación Media Tensión heredado (CAPEX línea) | {mt_corridor_str} | {mt_corridor_str} | `phase2_summary.json` |",
        "",
        "---",
        "",
        "## 9. Control de Calidad SDD, Artefactos Generados y Manifiesto `SHA-256`",
        "",
        f"* **Contrato consolidado Fase 3:** [`{PHASE3_SUMMARY_REL_PATH}`](../{PHASE3_SUMMARY_REL_PATH})",
        f"* **Series horarias auditables (`8.760 h`, `34` columnas, `0 NaN`):** [`{fixed.hourly_csv_path}`](../{fixed.hourly_csv_path}) y [`{tracker.hourly_csv_path}`](../{tracker.hourly_csv_path})",
        "* **Figuras analíticas de alta resolución (`matplotlib` backend `Agg`):**",
        f"  1. [`{fig_monthly}`]({fig_monthly}) — Producción mensual y rendimiento específico `B2_FIXED` vs. `B2_TRACKER`.",
        f"  2. [`{fig_solstices}`]({fig_solstices}) — Perfiles diarios de solsticios y día de máximo *clipping* AC.",
        f"  3. [`{fig_waterfall}`]({fig_waterfall}) — Árbol completo de `12` etapas de pérdidas (*waterfall*) y `PR` IEC 61724.",
        f"  4. [`{fig_exceedance}`]({fig_exceedance}) — Curva probabilística `P1..P99` y degradación a `{lifetime}` años.",
        "",
        "### Manifiesto de Integridad Criptográfica (`SHA-256`)",
        "",
        manifest_table_md,
        "",
    ]

    report_path = root / phase3_summary.didactic_report_md_path
    _atomic_write_text(report_path, "\n".join(sections))
    return report_path


# ---------------------------------------------------------------------------
# 3. Orquestador de reporting Fase 3 (lectura no destructiva sobre REPO_ROOT)
# ---------------------------------------------------------------------------


def run_phase3_reporting(repo_root: Path) -> Dict[str, Any]:
    """Ejecuta la generación completa de las 4 figuras PNG y el informe didáctico de Fase 3 sin mutar entradas."""
    root = Path(repo_root).resolve()
    summary_path = root / PHASE3_SUMMARY_REL_PATH
    if not summary_path.is_file():
        raise FileNotFoundError(f"No existe el contrato consolidado de Fase 3: {summary_path}")

    summary = Phase3Summary.model_validate(json.loads(summary_path.read_text(encoding="utf-8")))
    fixed, tracker = _get_b2_scenarios(summary)

    fixed_csv_path = _resolve_path(root, fixed.hourly_csv_path)
    tracker_csv_path = _resolve_path(root, tracker.hourly_csv_path)
    if not fixed_csv_path.is_file():
        raise FileNotFoundError(f"No existe el CSV horario de B2_FIXED: {fixed_csv_path}")
    if not tracker_csv_path.is_file():
        raise FileNotFoundError(f"No existe el CSV horario de B2_TRACKER: {tracker_csv_path}")

    fixed_df = pd.read_csv(fixed_csv_path)
    tracker_df = pd.read_csv(tracker_csv_path)

    figure_paths = generate_phase3_figures(summary, fixed_df, tracker_df, root)
    report_path = generate_phase3_didactic_report(summary, root)

    return {
        "figure_paths": figure_paths,
        "report_path": report_path,
    }
