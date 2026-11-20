"""Análisis probabilístico de excedencia (P50 / P75 / P90 / P99) con combinación RSS (RF-033).

Combina en cuadratura (Root Sum of Squares, RSS) la variabilidad climática interanual
verificada de PVGIS MRcalc (2005–2023) con las incertidumbres de modelo/sistema parametrizadas
en `config/project_params.yaml` (`assumption_not_datasheet`), evaluando cuantiles normales
mediante `scipy.stats.norm.ppf` para el Año 1, cada uno de los `N` años de vida útil y el
acumulado bancable a `N` años con reducción `1 / sqrt(N)` del componente interanual aleatorio.
"""

from __future__ import annotations

import math
from typing import Any

from scipy.stats import norm

from fv_dani.schemas import (
    AnnualDegradationExceedanceEntry,
    ExceedanceAnalysisResult,
    ExceedanceMetrics,
    PvgisSolarResourceResult,
    UncertaintyBudget,
)


_REQUIRED_UNCERTAINTY_KEYS: tuple[str, ...] = (
    "sigma_satellite_data_pct",
    "sigma_transposition_pct",
    "sigma_pv_model_pct",
    "sigma_soiling_availability_pct",
    "sigma_degradation_pct",
)

_Z_75: float = float(norm.ppf(1.0 - 0.75))
_Z_90: float = float(norm.ppf(1.0 - 0.90))
_Z_99: float = float(norm.ppf(1.0 - 0.99))


def _to_non_negative_float(value: Any, field_name: str) -> float:
    """Valida que un parámetro numérico sea un float finito >= 0.0."""
    if value is None or isinstance(value, bool):
        raise ValueError(f"Valor inválido para '{field_name}': {value!r} (se esperaba número >= 0.0).")
    try:
        numeric = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"No se puede convertir '{field_name}' ({value!r}) a float.") from exc
    if not math.isfinite(numeric):
        raise ValueError(f"Valor no finito (NaN/inf) prohibido en '{field_name}': {value!r}.")
    if numeric < 0.0:
        raise ValueError(f"Valor negativo prohibido en '{field_name}': {numeric} (debe ser >= 0.0).")
    return numeric


def _exceedance_energy_mwh(p50_mwh: float, z_score: float, sigma_pct: float) -> float:
    """Aplica la fórmula cuantil normal acotada inferiormente en 0.0 MWh."""
    if p50_mwh == 0.0 or sigma_pct == 0.0:
        return float(p50_mwh)
    return float(max(0.0, p50_mwh * (1.0 + z_score * (sigma_pct / 100.0))))


def resolve_interannual_uncertainty(
    layout_id: str,
    solar_resource: PvgisSolarResourceResult,
) -> tuple[str, float, float, str]:
    """Resuelve la desviación interanual oficial MRcalc (2005–2023) para B2_FIXED o B2_TRACKER.

    Returns
    -------
    tuple[str, float, float, str]
        ``(interannual_source_variable, sigma_interannual_pct, sigma_dni_reference_pct, interannual_proxy_note)``
    """
    sigma_dni_ref = _to_non_negative_float(solar_resource.mrcalc_dni.std_pct, "mrcalc_dni.std_pct")

    if layout_id == "B2_FIXED":
        stat = solar_resource.mrcalc_gii_design
        sigma_inter = _to_non_negative_float(stat.std_pct, "mrcalc_gii_design.std_pct")
        note = (
            f"Serie interanual oficial PVGIS MRcalc ({stat.start_year}-{stat.end_year}, {stat.years_count} años) "
            f"en el plano fijo de diseño 28° Sur ({stat.variable_name}: σ = {sigma_inter:.2f} %). "
            f"Sin proxy; se registra DNI ({sigma_dni_ref:.2f} %) como referencia informativa."
        )
        return stat.variable_name, sigma_inter, sigma_dni_ref, note

    if layout_id == "B2_TRACKER":
        stat = solar_resource.mrcalc_gii_opt
        sigma_inter = _to_non_negative_float(stat.std_pct, "mrcalc_gii_opt.std_pct")
        note = (
            f"Proxy documentado: PVGIS MRcalc ({stat.start_year}-{stat.end_year}, {stat.years_count} años) no publica "
            f"serie multianual para seguidor 1 eje, por lo que se adopta la desviación interanual del plano óptimo "
            f"inclinado ({stat.variable_name}: σ = {sigma_inter:.2f} %), registrando DNI ({sigma_dni_ref:.2f} %) "
            "como cota superior informativa (la componente difusa amortigua la variabilidad frente a DNI pura)."
        )
        return stat.variable_name, sigma_inter, sigma_dni_ref, note

    raise ValueError(
        f"Layout '{layout_id}' no permitido para análisis probabilístico de Fase 3 "
        "(únicamente se permiten 'B2_FIXED' y 'B2_TRACKER')."
    )


def compute_exceedance_analysis(
    annual_p50_mwh: float,
    power_kwp: float,
    sigma_interannual_pct: float,
    interannual_source_variable: str,
    interannual_proxy_note: str,
    sigma_dni_reference_pct: float,
    uncertainty_cfg: dict[str, Any],
    lifetime_years: int,
    annual_degradation_pct: float,
) -> ExceedanceAnalysisResult:
    """Calcula niveles de excedencia P50/P75/P90/P99 para Año 1, serie anual N años y acumulado bancable.

    Parameters
    ----------
    annual_p50_mwh:
        Energía neta anual P50 del Año 1 (MWh/año, >= 0.0).
    power_kwp:
        Potencia DC pico instalada (kWp, >= 0.0; si es 0.0 los rendimientos específicos devuelven 0.0).
    sigma_interannual_pct:
        Desviación estándar interanual del recurso solar (% >= 0.0, verificada en MRcalc).
    interannual_source_variable:
        Nombre de la variable fuente MRcalc (``"GII_design"`` o ``"GII_opt"``).
    interannual_proxy_note:
        Nota documental explicando fuente oficial o proxy aplicado.
    sigma_dni_reference_pct:
        Desviación estándar interanual de DNI (% >= 0.0, referencia informativa).
    uncertainty_cfg:
        Diccionario ``simulation_phase3.uncertainty_pct`` del YAML de proyecto.
    lifetime_years:
        Vida útil de la planta en años (entero >= 1, por defecto 30).
    annual_degradation_pct:
        Tasa de degradación anual compuesta (% en [0.0, 5.0]).
    """
    if isinstance(lifetime_years, bool) or not isinstance(lifetime_years, int) or lifetime_years < 1:
        raise ValueError(f"lifetime_years debe ser un entero >= 1; recibido {lifetime_years!r}.")

    p50_y1 = _to_non_negative_float(annual_p50_mwh, "annual_p50_mwh")
    kwp = _to_non_negative_float(power_kwp, "power_kwp")
    deg_pct = _to_non_negative_float(annual_degradation_pct, "annual_degradation_pct")
    if deg_pct > 5.0:
        raise ValueError(f"annual_degradation_pct fuera del rango contractual [0.0, 5.0] %: {deg_pct}.")

    if not isinstance(uncertainty_cfg, dict):
        raise ValueError("uncertainty_cfg debe ser un diccionario válido con las incertidumbres de modelo.")
    missing_keys = [key for key in _REQUIRED_UNCERTAINTY_KEYS if key not in uncertainty_cfg]
    if missing_keys:
        raise ValueError(f"Faltan claves obligatorias en uncertainty_cfg: {missing_keys}.")

    s_inter = _to_non_negative_float(sigma_interannual_pct, "sigma_interannual_pct")
    s_dni_ref = _to_non_negative_float(sigma_dni_reference_pct, "sigma_dni_reference_pct")
    s_sat = _to_non_negative_float(uncertainty_cfg["sigma_satellite_data_pct"], "sigma_satellite_data_pct")
    s_trans = _to_non_negative_float(uncertainty_cfg["sigma_transposition_pct"], "sigma_transposition_pct")
    s_pv = _to_non_negative_float(uncertainty_cfg["sigma_pv_model_pct"], "sigma_pv_model_pct")
    s_soil = _to_non_negative_float(
        uncertainty_cfg["sigma_soiling_availability_pct"],
        "sigma_soiling_availability_pct",
    )
    s_deg = _to_non_negative_float(uncertainty_cfg["sigma_degradation_pct"], "sigma_degradation_pct")

    # Combinación en cuadratura RSS (Año 1 y promedio bancable a N años con reducción 1 / sqrt(N))
    model_sq = s_sat**2 + s_trans**2 + s_pv**2 + s_soil**2
    sigma_total_year1_pct = math.sqrt(s_inter**2 + model_sq)
    sigma_lifetime_avg_pct = math.sqrt((s_inter**2) / float(lifetime_years) + model_sq + s_deg**2)

    budget = UncertaintyBudget(
        interannual_source_variable=str(interannual_source_variable),
        interannual_proxy_note=str(interannual_proxy_note),
        sigma_interannual_pct=s_inter,
        sigma_dni_reference_pct=s_dni_ref,
        sigma_satellite_data_pct=s_sat,
        sigma_transposition_pct=s_trans,
        sigma_pv_model_pct=s_pv,
        sigma_soiling_availability_pct=s_soil,
        sigma_degradation_pct=s_deg,
        sigma_total_year1_pct=sigma_total_year1_pct,
        sigma_lifetime_avg_pct=sigma_lifetime_avg_pct,
    )

    # Cuantiles Año 1 con guardas limpias para p50_mwh == 0.0 y power_kwp == 0.0
    p75_y1 = _exceedance_energy_mwh(p50_y1, _Z_75, sigma_total_year1_pct)
    p90_y1 = _exceedance_energy_mwh(p50_y1, _Z_90, sigma_total_year1_pct)
    p99_y1 = _exceedance_energy_mwh(p50_y1, _Z_99, sigma_total_year1_pct)

    def _spec_yield(energy_mwh: float) -> float:
        return 0.0 if kwp <= 0.0 else (energy_mwh * 1000.0) / kwp

    p90_ratio = 0.0 if p50_y1 == 0.0 else min(1.0, max(0.0, p90_y1 / p50_y1))

    year1_metrics = ExceedanceMetrics(
        sigma_applied_pct=sigma_total_year1_pct,
        p50_mwh=p50_y1,
        p75_mwh=p75_y1,
        p90_mwh=p90_y1,
        p99_mwh=p99_y1,
        p50_specific_yield_kwh_kwp=_spec_yield(p50_y1),
        p75_specific_yield_kwh_kwp=_spec_yield(p75_y1),
        p90_specific_yield_kwh_kwp=_spec_yield(p90_y1),
        p99_specific_yield_kwh_kwp=_spec_yield(p99_y1),
        p90_to_p50_ratio=p90_ratio,
    )

    # Serie anual 1..N años con degradación compuesta y crecimiento progresivo de sigma_degradación
    annual_series: list[AnnualDegradationExceedanceEntry] = []
    denom = float(max(1, lifetime_years - 1))
    base_retention = 1.0 - (deg_pct / 100.0)

    for year in range(1, lifetime_years + 1):
        deg_factor = 1.0 if year == 1 else (base_retention ** (year - 1))
        if year == 1:
            sigma_y = sigma_total_year1_pct
        else:
            deg_sigma_term = s_deg * (float(year - 1) / denom)
            sigma_y = math.sqrt(sigma_total_year1_pct**2 + deg_sigma_term**2)

        p50_y = p50_y1 * deg_factor
        p75_y = _exceedance_energy_mwh(p50_y, _Z_75, sigma_y)
        p90_y = _exceedance_energy_mwh(p50_y, _Z_90, sigma_y)
        p99_y = _exceedance_energy_mwh(p50_y, _Z_99, sigma_y)

        annual_series.append(
            AnnualDegradationExceedanceEntry(
                year=year,
                degradation_factor=deg_factor,
                sigma_year_pct=sigma_y,
                p50_mwh=p50_y,
                p75_mwh=p75_y,
                p90_mwh=p90_y,
                p99_mwh=p99_y,
            )
        )

    # Acumulados bancables a N años aplicando sigma_lifetime_avg_pct sobre lifetime_total_p50_mwh
    lifetime_total_p50_mwh = float(sum(entry.p50_mwh for entry in annual_series))
    lifetime_total_p75_mwh = _exceedance_energy_mwh(lifetime_total_p50_mwh, _Z_75, sigma_lifetime_avg_pct)
    lifetime_total_p90_mwh = _exceedance_energy_mwh(lifetime_total_p50_mwh, _Z_90, sigma_lifetime_avg_pct)
    lifetime_total_p99_mwh = _exceedance_energy_mwh(lifetime_total_p50_mwh, _Z_99, sigma_lifetime_avg_pct)

    year_final_retention_pct = annual_series[-1].degradation_factor * 100.0

    return ExceedanceAnalysisResult(
        lifetime_years=lifetime_years,
        annual_degradation_pct=deg_pct,
        year_final_retention_pct=year_final_retention_pct,
        uncertainty_budget=budget,
        year1=year1_metrics,
        lifetime_total_p50_mwh=lifetime_total_p50_mwh,
        lifetime_total_p75_mwh=lifetime_total_p75_mwh,
        lifetime_total_p90_mwh=lifetime_total_p90_mwh,
        lifetime_total_p99_mwh=lifetime_total_p99_mwh,
        annual_series=annual_series,
    )
