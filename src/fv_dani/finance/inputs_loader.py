"""Carga y validación 100 % offline de entradas financieras de Fase 4 y registro de supuestos de mercado (RF-040).

Consume exclusivamente artefactos locales verificados de Fases 0, 2 y 3 y la configuración YAML del proyecto:
- ``data/processed/phase0_summary.json`` (ubicación y superficie catastral oficial)
- ``data/processed/phase2_summary.json`` (longitud y metadatos del corredor de evacuación MT)
- ``data/processed/phase3_summary.json`` (potencias, series anuales P50/P90 a 30 años, ``σ_lifetime_avg_pct`` y veredictos heredados)
- ``config/project_params.yaml`` (``financial_defaults`` intacto + bloque ``financial_phase4``)

Aplica estrictamente la decisión vigente del usuario (únicamente ``B2_FIXED`` y ``B2_TRACKER``; rechazo explícito de ``B1``)
y la política *Zero-Hallucination* registrando exactamente los 40 supuestos de mercado bajo ``assumption_market_benchmark``.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
from typing import Any

import numpy as np
import yaml

from fv_dani.schemas import (
    ExceedanceLevel,
    MarketAssumptionRecord,
    Phase0Summary,
    Phase2Summary,
    Phase3Summary,
    Phase4VerifiedInputsSummary,
    ScenarioSimulationSummary,
)


_APPROVED_B2_LAYOUT_IDS: frozenset[str] = frozenset({"B2_FIXED", "B2_TRACKER"})

PROJECT_PARAMS_REL_PATH = "config/project_params.yaml"
PHASE0_SUMMARY_REL_PATH = "data/processed/phase0_summary.json"
PHASE2_SUMMARY_REL_PATH = "data/processed/phase2_summary.json"
PHASE3_SUMMARY_REL_PATH = "data/processed/phase3_summary.json"


@dataclass(frozen=True)
class Phase4LoadedInputs:
    """Contenedor inmutable de entradas validadas de Fase 4 (RF-040)."""

    phase0_summary: Phase0Summary
    phase2_summary: Phase2Summary
    phase3_summary: Phase3Summary
    fin_defaults: dict[str, Any]
    fin_phase4: dict[str, Any]
    verified_inputs: Phase4VerifiedInputsSummary
    energy_series_by_layout: dict[str, dict[ExceedanceLevel, np.ndarray]]
    scenarios_phase3_by_layout: dict[str, ScenarioSimulationSummary]
    market_assumptions: list[MarketAssumptionRecord]


def _to_finite_float(value: Any, field_name: str) -> float:
    """Convierte un valor escalar a float finito o lanza ValueError explícito."""
    if value is None or isinstance(value, bool):
        raise ValueError(f"Valor inválido para '{field_name}': {value!r} (se esperaba número finito).")
    try:
        numeric = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"No se puede convertir '{field_name}' ({value!r}) a float.") from exc
    if not np.isfinite(numeric):
        raise ValueError(f"Valor no finito (NaN/inf) detectado en '{field_name}': {value!r}.")
    return numeric


def _to_strict_int(value: Any, field_name: str) -> int:
    """Valida que un valor sea un entero estricto (no booleano) o lanza ValueError."""
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"Valor inválido para '{field_name}': {value!r} (se esperaba entero estricto).")
    return int(value)


def _require_dict(container: dict[str, Any], key: str, prefix: str) -> dict[str, Any]:
    """Obtiene un subdiccionario obligatorio o lanza ValueError explícito."""
    val = container.get(key)
    if not isinstance(val, dict):
        raise ValueError(f"Falta el bloque diccionario obligatorio '{prefix}.{key}'.")
    return val


def extract_bankable_energy_series(
    scenario: ScenarioSimulationSummary,
    lifetime_years: int,
) -> tuple[np.ndarray, np.ndarray]:
    """Extrae y valida las series anuales P50 y P90 bancables a vida útil desde un escenario de Fase 3.

    La serie ``P90`` bancable se escala multiplicando ``p50_series`` por el factor de excedencia a vida útil
    ``k_p90_30yr = lifetime_total_p90_mwh / lifetime_total_p50_mwh`` (o ``0.0`` si ``lifetime_total_p50_mwh == 0``),
    garantizando que la suma de la serie ``P90`` iguale exactamente ``lifetime_total_p90_mwh`` de Fase 3.

    Parameters
    ----------
    scenario:
        Resumen de simulación energética de Fase 3 para ``B2_FIXED`` o ``B2_TRACKER``.
    lifetime_years:
        Horizonte de vida útil del proyecto en años (``30``).

    Returns
    -------
    tuple[np.ndarray, np.ndarray]
        Tupla ``(p50_series_mwh, p90_series_mwh)`` de vectores ``np.float64`` de longitud ``lifetime_years``.
    """
    n_years = _to_strict_int(lifetime_years, "lifetime_years")
    if n_years < 1:
        raise ValueError(f"lifetime_years debe ser >= 1; recibido {n_years}.")

    layout_id = str(getattr(scenario, "layout_id", ""))
    if layout_id.startswith("B1"):
        raise ValueError(
            f"Escenario descartado '{layout_id}' prohibido en Fase 4 (decisión vigente del usuario: B1 descartado)."
        )
    if layout_id not in _APPROVED_B2_LAYOUT_IDS:
        raise ValueError(
            f"layout_id no aprobado para Fase 4: '{layout_id}'. "
            f"Únicamente se permiten {sorted(_APPROVED_B2_LAYOUT_IDS)}."
        )

    exceedance = getattr(scenario, "exceedance", None)
    if exceedance is None or getattr(exceedance, "annual_series", None) is None:
        raise ValueError(f"El escenario '{layout_id}' carece de datos de excedencia/annual_series.")

    annual_series = list(exceedance.annual_series)
    if len(annual_series) != n_years:
        raise ValueError(
            f"Longitud inválida de annual_series en '{layout_id}': "
            f"esperada {n_years} años, recibida {len(annual_series)}."
        )

    p50_values: list[float] = []
    for idx, row in enumerate(annual_series):
        val = _to_finite_float(getattr(row, "p50_mwh", None), f"{layout_id}.annual_series[{idx}].p50_mwh")
        if val < 0.0:
            raise ValueError(
                f"Energía anual negativa prohibida en '{layout_id}' año {idx + 1}: {val} MWh."
            )
        p50_values.append(val)

    p50_series = np.asarray(p50_values, dtype=np.float64)
    if not np.all(np.isfinite(p50_series)) or np.any(p50_series < 0.0):
        raise ValueError(f"Serie P50 inválida (NaN/inf/negativa) en '{layout_id}'.")

    total_p50_meta = _to_finite_float(
        getattr(exceedance, "lifetime_total_p50_mwh", None),
        f"{layout_id}.exceedance.lifetime_total_p50_mwh",
    )
    total_p90_meta = _to_finite_float(
        getattr(exceedance, "lifetime_total_p90_mwh", None),
        f"{layout_id}.exceedance.lifetime_total_p90_mwh",
    )
    if total_p50_meta < 0.0:
        raise ValueError(f"lifetime_total_p50_mwh negativo en '{layout_id}': {total_p50_meta}.")
    if total_p90_meta < 0.0:
        raise ValueError(f"lifetime_total_p90_mwh negativo en '{layout_id}': {total_p90_meta}.")

    sum_p50_series = float(np.sum(p50_series))
    if abs(sum_p50_series - total_p50_meta) > 1e-2:
        raise ValueError(
            f"Descuadre en '{layout_id}': suma de annual_series P50 ({sum_p50_series:.6f} MWh) "
            f"!= lifetime_total_p50_mwh ({total_p50_meta:.6f} MWh)."
        )
    if total_p90_meta > total_p50_meta + 1e-6:
        raise ValueError(
            f"Inconsistencia probabilística en '{layout_id}': "
            f"lifetime_total_p90_mwh ({total_p90_meta:.6f}) > lifetime_total_p50_mwh ({total_p50_meta:.6f})."
        )

    if sum_p50_series > 0.0:
        k_p90_lifetime = total_p90_meta / sum_p50_series
        p90_series = np.asarray(p50_series * k_p90_lifetime, dtype=np.float64)
    else:
        p90_series = np.zeros(n_years, dtype=np.float64)

    if not np.all(np.isfinite(p90_series)) or np.any(p90_series < 0.0):
        raise ValueError(f"Serie P90 bancable inválida en '{layout_id}'.")

    return p50_series, p90_series


def validate_financial_config(
    fin_defaults: dict[str, Any],
    fin_phase4: dict[str, Any],
) -> None:
    """Valida físicamente y normativamente los bloques ``financial_defaults`` y ``financial_phase4``.

    Lanza ``ValueError`` explícito ante cualquier escenario ``B1``, tasa fuera de rango,
    coste unitario negativo, año de reposición fuera de horizonte o cotas triangulares invertidas.
    """
    if not isinstance(fin_defaults, dict):
        raise ValueError("El bloque 'financial_defaults' debe ser un diccionario válido.")
    if not isinstance(fin_phase4, dict):
        raise ValueError("El bloque 'financial_phase4' debe ser un diccionario válido.")

    # 1. Validación de escenarios permitidos (rechazo estricto de B1)
    allowed_layouts = fin_phase4.get("allowed_layout_ids")
    if not isinstance(allowed_layouts, list) or len(allowed_layouts) == 0:
        raise ValueError("financial_phase4.allowed_layout_ids debe ser una lista no vacía.")
    for lid in allowed_layouts:
        if not isinstance(lid, str) or lid.startswith("B1"):
            raise ValueError(
                f"Escenario descartado B1 o identificador inválido en allowed_layout_ids: {lid!r}."
            )
    if set(allowed_layouts) != _APPROVED_B2_LAYOUT_IDS or len(allowed_layouts) != len(_APPROVED_B2_LAYOUT_IDS):
        raise ValueError(
            f"financial_phase4.allowed_layout_ids debe contener exactamente {sorted(_APPROVED_B2_LAYOUT_IDS)}; "
            f"recibido {allowed_layouts}."
        )

    # 2. Validación de financial_defaults
    lifetime_years = _to_strict_int(fin_defaults.get("lifetime_years"), "financial_defaults.lifetime_years")
    if lifetime_years < 1:
        raise ValueError(f"financial_defaults.lifetime_years debe ser >= 1; recibido {lifetime_years}.")

    wacc_nominal = _to_finite_float(fin_defaults.get("wacc_nominal"), "financial_defaults.wacc_nominal")
    if wacc_nominal < 0.0:
        raise ValueError(f"financial_defaults.wacc_nominal no puede ser negativo: {wacc_nominal}.")

    ppa_duration_years = _to_strict_int(
        fin_defaults.get("ppa_duration_years"), "financial_defaults.ppa_duration_years"
    )
    if ppa_duration_years < 0 or ppa_duration_years > lifetime_years:
        raise ValueError(
            f"financial_defaults.ppa_duration_years ({ppa_duration_years}) debe estar en [0, {lifetime_years}]."
        )

    for tax_key in ("ivpee_tax_rate", "corporate_tax_rate"):
        rate = _to_finite_float(fin_defaults.get(tax_key), f"financial_defaults.{tax_key}")
        if not (0.0 <= rate <= 1.0):
            raise ValueError(f"financial_defaults.{tax_key} debe estar en [0, 1]; recibido {rate}.")

    # 3. Validación de financial_phase4.capex
    capex_cfg = _require_dict(fin_phase4, "capex", "financial_phase4")
    capex_non_negative_keys = (
        "modules_eur_per_kwp",
        "inverters_eur_per_kwp",
        "structure_fixed_eur_per_kwp",
        "structure_tracker_eur_per_kwp",
        "bos_civil_fencing_eur_per_kwp",
        "ct_transformer_fixed_eur",
        "engineering_dev_pct_of_epc",
        "contingency_pct_of_capex",
        "mt_line_eur_per_m",
        "csm_metering_center_eur",
        "self_consumption_connection_eur",
        "inverter_replacement_eur_per_kwp",
    )
    for key in capex_non_negative_keys:
        val = _to_finite_float(capex_cfg.get(key), f"financial_phase4.capex.{key}")
        if val < 0.0:
            raise ValueError(f"Coste/porcentaje negativo prohibido en financial_phase4.capex.{key}: {val}.")

    for ratio_key in ("icio_tax_rate", "icio_pem_eligible_share"):
        val = _to_finite_float(capex_cfg.get(ratio_key), f"financial_phase4.capex.{ratio_key}")
        if not (0.0 <= val <= 1.0):
            raise ValueError(f"financial_phase4.capex.{ratio_key} debe estar en [0, 1]; recibido {val}.")

    inv_rep_year = _to_strict_int(
        capex_cfg.get("inverter_replacement_year"),
        "financial_phase4.capex.inverter_replacement_year",
    )
    if not (1 <= inv_rep_year <= lifetime_years):
        raise ValueError(
            f"financial_phase4.capex.inverter_replacement_year ({inv_rep_year}) "
            f"debe estar en [1, {lifetime_years}]."
        )

    # 4. Validación de financial_phase4.opex
    opex_cfg = _require_dict(fin_phase4, "opex", "financial_phase4")
    opex_non_negative_keys = (
        "inflation_pct",
        "om_fixed_eur_per_kwp_yr",
        "om_tracker_eur_per_kwp_yr",
        "insurance_eur_per_kwp_yr",
        "asset_mgmt_market_rep_eur_yr",
        "self_consumption_mgmt_eur_yr",
        "land_lease_eur_per_ha_yr",
        "land_lease_min_eur_yr",
        "ibi_bice_eur_per_kwp_yr",
    )
    for key in opex_non_negative_keys:
        val = _to_finite_float(opex_cfg.get(key), f"financial_phase4.opex.{key}")
        if val < 0.0:
            raise ValueError(f"Parámetro OPEX negativo prohibido en financial_phase4.opex.{key}: {val}.")

    # 5. Validación de financial_phase4.tax
    tax_cfg = _require_dict(fin_phase4, "tax", "financial_phase4")
    depreciation_years = _to_strict_int(
        tax_cfg.get("depreciation_years"), "financial_phase4.tax.depreciation_years"
    )
    if depreciation_years < 1:
        raise ValueError(f"financial_phase4.tax.depreciation_years debe ser >= 1; recibido {depreciation_years}.")

    bin_limit_pct = _to_finite_float(
        tax_cfg.get("bin_offset_limit_pct"), "financial_phase4.tax.bin_offset_limit_pct"
    )
    if not (0.0 <= bin_limit_pct <= 100.0):
        raise ValueError(
            f"financial_phase4.tax.bin_offset_limit_pct debe estar en [0, 100]; recibido {bin_limit_pct}."
        )

    bin_min_offset = _to_finite_float(
        tax_cfg.get("bin_min_offset_eur"), "financial_phase4.tax.bin_min_offset_eur"
    )
    if bin_min_offset < 0.0:
        raise ValueError(
            f"financial_phase4.tax.bin_min_offset_eur no puede ser negativo: {bin_min_offset}."
        )

    if not isinstance(tax_cfg.get("apply_ivpee_on_surplus"), bool):
        raise ValueError("financial_phase4.tax.apply_ivpee_on_surplus debe ser un booleano explícito.")

    # 6. Validación de financial_phase4.prices
    prices_cfg = _require_dict(fin_phase4, "prices", "financial_phase4")
    for price_key in (
        "ppa_price_eur_per_mwh",
        "merchant_price_eur_per_mwh",
        "self_consumption_tariff_eur_per_mwh",
        "self_consumption_surplus_eur_per_mwh",
    ):
        val = _to_finite_float(prices_cfg.get(price_key), f"financial_phase4.prices.{price_key}")
        if val < 0.0:
            raise ValueError(f"Precio negativo prohibido en financial_phase4.prices.{price_key}: {val}.")

    for esc_key in ("ppa_escalation_pct", "merchant_escalation_pct"):
        esc_val = _to_finite_float(prices_cfg.get(esc_key), f"financial_phase4.prices.{esc_key}")
        if esc_val <= -100.0:
            raise ValueError(f"financial_phase4.prices.{esc_key} debe ser > -100.0 %; recibido {esc_val}.")

    sc_ratio = _to_finite_float(
        prices_cfg.get("self_consumption_ratio"), "financial_phase4.prices.self_consumption_ratio"
    )
    if not (0.0 <= sc_ratio <= 1.0):
        raise ValueError(
            f"financial_phase4.prices.self_consumption_ratio debe estar en [0, 1]; recibido {sc_ratio}."
        )

    # 7. Validación de sensibilidad y Monte Carlo
    delta_pct = _to_finite_float(
        fin_phase4.get("sensitivity_delta_pct"), "financial_phase4.sensitivity_delta_pct"
    )
    if delta_pct <= 0.0:
        raise ValueError(f"financial_phase4.sensitivity_delta_pct debe ser > 0; recibido {delta_pct}.")

    mc_cfg = _require_dict(fin_phase4, "monte_carlo", "financial_phase4")
    n_iterations = _to_strict_int(mc_cfg.get("n_iterations"), "financial_phase4.monte_carlo.n_iterations")
    if n_iterations < 100:
        raise ValueError(f"financial_phase4.monte_carlo.n_iterations debe ser >= 100; recibido {n_iterations}.")
    _to_strict_int(mc_cfg.get("seed"), "financial_phase4.monte_carlo.seed")

    price_sigma_pct = _to_finite_float(
        mc_cfg.get("price_sigma_pct"), "financial_phase4.monte_carlo.price_sigma_pct"
    )
    if price_sigma_pct < 0.0:
        raise ValueError(
            f"financial_phase4.monte_carlo.price_sigma_pct no puede ser negativo: {price_sigma_pct}."
        )

    for prefix in ("capex", "opex"):
        low = _to_finite_float(mc_cfg.get(f"{prefix}_min_mult"), f"financial_phase4.monte_carlo.{prefix}_min_mult")
        mode = _to_finite_float(
            mc_cfg.get(f"{prefix}_mode_mult"), f"financial_phase4.monte_carlo.{prefix}_mode_mult"
        )
        high = _to_finite_float(
            mc_cfg.get(f"{prefix}_max_mult"), f"financial_phase4.monte_carlo.{prefix}_max_mult"
        )
        if low <= 0.0 or mode <= 0.0 or high <= 0.0:
            raise ValueError(
                f"Las cotas triangulares de '{prefix}' en Monte Carlo deben ser > 0: "
                f"({low}, {mode}, {high})."
            )
        if not (low <= mode <= high):
            raise ValueError(
                f"Cotas triangulares invertidas para '{prefix}' en Monte Carlo: "
                f"min={low}, mode={mode}, max={high} (se requiere min <= mode <= max)."
            )

    # 8. Validación del bloque gate4_thresholds
    _require_dict(fin_phase4, "gate4_thresholds", "financial_phase4")


# Especificación estructurada de los exactamente 40 parámetros de referencia de mercado
# (1 financial_defaults + 15 capex + 9 opex + 1 tax + 7 prices + 7 monte_carlo)
# Tupla: (yaml_section, source_block, key, label, unit, rationale)
_MARKET_ASSUMPTION_SPECS: tuple[tuple[str, str, str, str, str, str], ...] = (
    # 1. Coste de capital (1 parámetro en financial_defaults)
    (
        "financial_defaults",
        "defaults",
        "wacc_nominal",
        "Tasa de descuento nominal del proyecto (WACC unlevered)",
        "proporción anual",
        "Coste medio ponderado de capital de referencia para activos solares pequeños en España sin estructura de deuda firmada.",
    ),
    # 2. CAPEX Año 0 y reposición (15 parámetros en financial_phase4.capex)
    (
        "financial_phase4.capex",
        "capex",
        "modules_eur_per_kwp",
        "Suministro de módulos fotovoltaicos (580 Wp)",
        "€/kWp",
        "Referencia de mercado europeo para suministro de módulos monocristalinos en compras de pequeña escala (~200 kWp), sin oferta vinculante.",
    ),
    (
        "financial_phase4.capex",
        "capex",
        "inverters_eur_per_kwp",
        "Inversores string DC/AC y protecciones asociadas",
        "€/kWp",
        "Coste unitario orientativo de inversores string comerciales con monitorización en España, pendiente de presupuesto de fabricante.",
    ),
    (
        "financial_phase4.capex",
        "capex",
        "structure_fixed_eur_per_kwp",
        "Estructura metálica fija hincada (2V Sur 28°)",
        "€/kWp",
        "Referencia EPC de mercado para suministro e hincado de estructura fija en suelo rústico en proyecto de ~200 kWp.",
    ),
    (
        "financial_phase4.capex",
        "capex",
        "structure_tracker_eur_per_kwp",
        "Seguidor solar horizontal a 1 eje con backtracking (1V)",
        "€/kWp",
        "Referencia EPC de mercado para seguidores monofila con motorización y control en pequeña escala, sin oferta vinculante.",
    ),
    (
        "financial_phase4.capex",
        "capex",
        "bos_civil_fencing_eur_per_kwp",
        "BOS eléctrico, obra civil, zanjas, vallado perimetral y montaje",
        "€/kWp",
        "Referencia de mercado en España para obra civil ligera, cableado DC/BT, vallado y mano de obra de montaje en parcela de 0,69 ha.",
    ),
    (
        "financial_phase4.capex",
        "capex",
        "ct_transformer_fixed_eur",
        "Centro de Transformación elevador BT/MT (prefabricado + celda)",
        "€",
        "Coste fijo de referencia de un CT compacto de ~250 kVA con aparamenta de media tensión para evacuación, sin presupuesto firmado.",
    ),
    (
        "financial_phase4.capex",
        "capex",
        "engineering_dev_pct_of_epc",
        "Ingeniería de detalle, dirección de obra y tramitación",
        "% sobre EPC directo",
        "Porcentaje de referencia de mercado para proyecto visado, tramitación administrativa y seguridad y salud en plantas < 1 MW.",
    ),
    (
        "financial_phase4.capex",
        "capex",
        "contingency_pct_of_capex",
        "Reserva de contingencia de construcción",
        "% sobre CAPEX base",
        "Margen estándar de contingencia técnica y de ejecución en estudios de viabilidad previos a licitación EPC.",
    ),
    (
        "financial_phase4.capex",
        "capex",
        "mt_line_eur_per_m",
        "Coste unitario de línea de evacuación Media Tensión (20–30 kV)",
        "€/m",
        "Referencia media de mercado en España para línea aérea/mixta de MT por terreno rural con cruzamientos, sin proyecto de detalle ni ofertas.",
    ),
    (
        "financial_phase4.capex",
        "capex",
        "csm_metering_center_eur",
        "Centro de Seccionamiento, Medida y Protección (CSM) en punto de conexión",
        "€",
        "Coste de referencia de mercado para edificio prefabricado, celdas MT y equipo de medida fiscal exigido por distribuidora (i-DE).",
    ),
    (
        "financial_phase4.capex",
        "capex",
        "self_consumption_connection_eur",
        "Acometida eléctrica corta para escenario de autoconsumo local",
        "€",
        "Estimación orientativa de interconexión en baja/media tensión cercana al punto de consumo en la hipótesis alternativa sin línea MT de 3 km.",
    ),
    (
        "financial_phase4.capex",
        "capex",
        "icio_tax_rate",
        "Tipo impositivo estimado del ICIO municipal",
        "proporción (0-1)",
        "Tipo máximo legal del 4 % (TRLRHL) adoptado de forma conservadora al no disponer de ordenanza fiscal descargada del Ayuntamiento de Torás.",
    ),
    (
        "financial_phase4.capex",
        "capex",
        "icio_pem_eligible_share",
        "Fracción del CAPEX elegible como base imponible PEM del ICIO",
        "proporción (0-1)",
        "Estimación de mercado sobre el Presupuesto de Ejecución Material sujeto a ICIO (excluyendo equipos no integrados según jurisprudencia TS).",
    ),
    (
        "financial_phase4.capex",
        "capex",
        "inverter_replacement_year",
        "Año operativo de reposición integral de inversores",
        "año",
        "Vida útil estándar de mercado de inversores string fotovoltaicos (15 años) previa a sustitución en horizonte de 30 años.",
    ),
    (
        "financial_phase4.capex",
        "capex",
        "inverter_replacement_eur_per_kwp",
        "Coste unitario de reposición de inversores (base real Año 1)",
        "€/kWp",
        "Referencia de mercado para sustitución de inversores y mano de obra al Año 15 en términos reales, indexada luego por inflación.",
    ),
    # 3. OPEX operativo anual (9 parámetros en financial_phase4.opex)
    (
        "financial_phase4.opex",
        "opex",
        "inflation_pct",
        "Inflación general anual (IPC) aplicada a OPEX y reposición",
        "%/año",
        "Objetivo de inflación a largo plazo del Banco Central Europeo (2,0 %/año) adoptado como referencia macroeconómica.",
    ),
    (
        "financial_phase4.opex",
        "opex",
        "om_fixed_eur_per_kwp_yr",
        "Operación y Mantenimiento (O&M) para estructura fija",
        "€/kWp/año",
        "Referencia de mercado para contratos O&M preventivo/correctivo en plantas pequeñas (< 1 MW) sin economías de escala utility.",
    ),
    (
        "financial_phase4.opex",
        "opex",
        "om_tracker_eur_per_kwp_yr",
        "Operación y Mantenimiento (O&M) para seguidor a 1 eje",
        "€/kWp/año",
        "Referencia de mercado incorporando mantenimiento electromecánico de motores, actuadores y sensores de seguimiento solar.",
    ),
    (
        "financial_phase4.opex",
        "opex",
        "insurance_eur_per_kwp_yr",
        "Seguro todo riesgo de daños materiales y responsabilidad civil",
        "€/kWp/año",
        "Prima anual orientativa de mercado asegurador español para instalaciones fotovoltaicas en suelo de pequeña potencia.",
    ),
    (
        "financial_phase4.opex",
        "opex",
        "asset_mgmt_market_rep_eur_yr",
        "Gestión de activos, telemedida y representación en mercado eléctrico",
        "€/año",
        "Cuota fija anual de referencia para representante OMIE/REE, contabilidad y supervisión técnica en venta a red.",
    ),
    (
        "financial_phase4.opex",
        "opex",
        "self_consumption_mgmt_eur_yr",
        "Gestión técnica y monitorización en escenario de autoconsumo local",
        "€/año",
        "Coste anual reducido de gestión administrativa y telemedida cuando no se opera como productor independiente en mercado mayorista.",
    ),
    (
        "financial_phase4.opex",
        "opex",
        "land_lease_eur_per_ha_yr",
        "Canon anual de arrendamiento de suelo rústico por hectárea",
        "€/ha/año",
        "Promotor oficial = familiar propietario del terreno: sin alquiler de suelo (0,00 €/ha/año de salida de caja; el coste de oportunidad se documenta aparte).",
    ),
    (
        "financial_phase4.opex",
        "opex",
        "land_lease_min_eur_yr",
        "Renta mínima anual de arrendamiento del terreno",
        "€/año",
        "Promotor oficial = familiar propietario del terreno: sin renta mínima contractual de arrendamiento (0,00 €/año).",
    ),
    (
        "financial_phase4.opex",
        "opex",
        "ibi_bice_eur_per_kwp_yr",
        "Impuesto sobre Bienes Inmuebles / BICE estimado",
        "€/kWp/año",
        "Estimación de mercado en España para tributación local IBI/BICE de parques solares al no existir valoración catastral ni ordenanza de Torás.",
    ),
    # 4. Fiscalidad parametrizada de mercado (1 parámetro en financial_phase4.tax)
    (
        "financial_phase4.tax",
        "tax",
        "depreciation_years",
        "Plazo de amortización fiscal lineal de la planta fotovoltaica",
        "años",
        "Plazo lineal habitual (20 años, 5 % anual) dentro de las tablas oficiales de amortización fiscal española (art. 12 Ley 27/2014 LIS).",
    ),
    # 5. Precios de energía y autoconsumo (7 parámetros en financial_phase4.prices)
    (
        "financial_phase4.prices",
        "prices",
        "ppa_price_eur_per_mwh",
        "Precio base PPA solar a 10 años (venta a red)",
        "€/MWh",
        "Referencia orientativa de mercado PPA fotovoltaico en España (Pexapark/OMIP) ajustada por perfil solar y canibalización, sin oferta vinculante.",
    ),
    (
        "financial_phase4.prices",
        "prices",
        "ppa_escalation_pct",
        "Escalado nominal anual del precio durante el periodo PPA",
        "%/año",
        "Supuesto estándar de mercado de PPA a precio fijo sin indexación durante los 10 primeros años.",
    ),
    (
        "financial_phase4.prices",
        "prices",
        "merchant_price_eur_per_mwh",
        "Precio capturado solar en mercado mayorista (Merchant, Año 1)",
        "€/MWh",
        "Referencia conservadora de precio capturado fotovoltaico en OMIE (descontando efecto apuntamiento solar) sin curva bancaria contratada.",
    ),
    (
        "financial_phase4.prices",
        "prices",
        "merchant_escalation_pct",
        "Escalado nominal anual del precio capturado Merchant",
        "%/año",
        "Evolución nominal moderada a largo plazo (inferior al IPC por penetración renovable) empleada en modelado financiero preliminar.",
    ),
    (
        "financial_phase4.prices",
        "prices",
        "self_consumption_tariff_eur_per_mwh",
        "Tarifa eléctrica evitada en autoconsumo local (energía + peajes)",
        "€/MWh",
        "Referencia de coste total evitado (término de energía, peajes y cargos) para un consumidor PYME/industrial en España sin factura real vinculada.",
    ),
    (
        "financial_phase4.prices",
        "prices",
        "self_consumption_surplus_eur_per_mwh",
        "Precio de compensación de excedentes en autoconsumo",
        "€/MWh",
        "Referencia orientativa de retribución de excedentes vertidos a red en modalidad de autoconsumo con compensación en España.",
    ),
    (
        "financial_phase4.prices",
        "prices",
        "self_consumption_ratio",
        "Fracción de energía autoconsumida directamente in situ",
        "proporción (0-1)",
        "Ratio de aprovechamiento horario (85 %) representativo de un perfil de demanda industrial diurno acoplado a la curva solar.",
    ),
    # 6. Dispersión probabilística Monte Carlo (7 parámetros en financial_phase4.monte_carlo)
    (
        "financial_phase4.monte_carlo",
        "monte_carlo",
        "price_sigma_pct",
        "Volatilidad relativa del precio eléctrico en Monte Carlo (1σ)",
        "%",
        "Desviación típica de largo plazo sobre el nivel medio de precios eléctricos en España en ausencia de cobertura total a 30 años.",
    ),
    (
        "financial_phase4.monte_carlo",
        "monte_carlo",
        "capex_min_mult",
        "Multiplicador mínimo de CAPEX (distribución triangular Monte Carlo)",
        "multiplicador",
        "Escenario optimista (-10 % en CAPEX) por competencia EPC o bajada de precios de equipos respecto al presupuesto base.",
    ),
    (
        "financial_phase4.monte_carlo",
        "monte_carlo",
        "capex_mode_mult",
        "Multiplicador modal de CAPEX (distribución triangular Monte Carlo)",
        "multiplicador",
        "Valor más probable (1,00×) coincidente con el presupuesto determinista de referencia de Fase 4.",
    ),
    (
        "financial_phase4.monte_carlo",
        "monte_carlo",
        "capex_max_mult",
        "Multiplicador máximo de CAPEX (distribución triangular Monte Carlo)",
        "multiplicador",
        "Escenario pesimista (+20 % en CAPEX) reflejando asimetría al alza típica de sobrecostes de obra civil y línea de evacuación MT.",
    ),
    (
        "financial_phase4.monte_carlo",
        "monte_carlo",
        "opex_min_mult",
        "Multiplicador mínimo de OPEX (distribución triangular Monte Carlo)",
        "multiplicador",
        "Escenario optimista (-10 % en OPEX) por optimización de mantenimiento y renegociación de servicios operativos.",
    ),
    (
        "financial_phase4.monte_carlo",
        "monte_carlo",
        "opex_mode_mult",
        "Multiplicador modal de OPEX (distribución triangular Monte Carlo)",
        "multiplicador",
        "Valor más probable (1,00×) coincidente con el presupuesto operativo determinista de Año 1.",
    ),
    (
        "financial_phase4.monte_carlo",
        "monte_carlo",
        "opex_max_mult",
        "Multiplicador máximo de OPEX (distribución triangular Monte Carlo)",
        "multiplicador",
        "Escenario pesimista (+15 % en OPEX) capturando desviaciones al alza en seguros, correctivos o tributos locales.",
    ),
)


def build_market_assumptions_registry(
    fin_defaults: dict[str, Any],
    fin_phase4: dict[str, Any],
) -> list[MarketAssumptionRecord]:
    """Construye el registro trazable de los exactamente 40 supuestos ``assumption_market_benchmark``.

    Excluye explícitamente los parámetros de normativa fiscal estatal vigente (``ivpee_tax_rate``,
    ``corporate_tax_rate``, ``bin_offset_limit_pct``, ``bin_min_offset_eur``), el interruptor fiscal booleano
    (``apply_ivpee_on_surplus``) y los parámetros de control numérico (``n_iterations``, ``seed``).
    """
    validate_financial_config(fin_defaults, fin_phase4)

    source_blocks: dict[str, dict[str, Any]] = {
        "defaults": fin_defaults,
        "capex": fin_phase4["capex"],
        "opex": fin_phase4["opex"],
        "tax": fin_phase4["tax"],
        "prices": fin_phase4["prices"],
        "monte_carlo": fin_phase4["monte_carlo"],
    }

    records: list[MarketAssumptionRecord] = []
    for yaml_section, block_name, key, label, unit, rationale in _MARKET_ASSUMPTION_SPECS:
        raw_val = source_blocks[block_name].get(key)
        numeric_val = _to_finite_float(raw_val, f"{yaml_section}.{key}")
        records.append(
            MarketAssumptionRecord(
                parameter_key=f"{yaml_section}.{key}",
                label=label,
                value=numeric_val,
                unit=unit,
                classification="assumption_market_benchmark",
                yaml_section=yaml_section,
                rationale=rationale,
            )
        )
    return records


def load_phase4_inputs(repo_root: Path) -> Phase4LoadedInputs:
    """Carga y valida de forma 100 % offline todas las entradas verificadas para Fase 4 (RF-040)."""
    root = Path(repo_root)
    params_path = root / PROJECT_PARAMS_REL_PATH
    phase0_path = root / PHASE0_SUMMARY_REL_PATH
    phase2_path = root / PHASE2_SUMMARY_REL_PATH
    phase3_path = root / PHASE3_SUMMARY_REL_PATH

    for path in (params_path, phase0_path, phase2_path, phase3_path):
        if not path.is_file():
            raise FileNotFoundError(f"Artefacto obligatorio de entrada no encontrado: {path}")

    params_data = yaml.safe_load(params_path.read_text(encoding="utf-8")) or {}
    if not isinstance(params_data, dict):
        raise ValueError(f"Archivo de configuración inválido: {params_path}")

    fin_defaults = params_data.get("financial_defaults")
    fin_phase4 = params_data.get("financial_phase4")
    validate_financial_config(fin_defaults, fin_phase4)

    phase0_summary = Phase0Summary.model_validate(json.loads(phase0_path.read_text(encoding="utf-8")))
    phase2_summary = Phase2Summary.model_validate(json.loads(phase2_path.read_text(encoding="utf-8")))
    phase3_summary = Phase3Summary.model_validate(json.loads(phase3_path.read_text(encoding="utf-8")))

    # Integridad referencial de la parcela entre Fases 0, 2 y 3
    ref_p0 = phase0_summary.parcel.cadastral_reference_20
    ref_p2 = phase2_summary.cadastral_reference_20
    ref_p3 = phase3_summary.cadastral_reference_20
    if not (ref_p0 == ref_p2 == ref_p3):
        raise ValueError(
            f"Descuadre de referencia catastral entre artefactos: "
            f"Fase 0='{ref_p0}', Fase 2='{ref_p2}', Fase 3='{ref_p3}'."
        )

    mt_option = phase2_summary.grid_and_evacuation.evacuation_mt_option
    if mt_option is None:
        raise ValueError(
            "phase2_summary.json no contiene 'grid_and_evacuation.evacuation_mt_option' verificado."
        )

    # Validación explícita de escenarios aprobados B2 (prohibido B1)
    if any(lid.startswith("B1") for lid in phase3_summary.evaluated_layout_ids):
        raise ValueError(
            f"Escenario B1 descartado detectado en phase3_summary.evaluated_layout_ids: "
            f"{phase3_summary.evaluated_layout_ids}."
        )

    scenarios_phase3_by_layout: dict[str, ScenarioSimulationSummary] = {}
    for sc in phase3_summary.scenarios:
        if sc.layout_id.startswith("B1") or sc.layout_id not in _APPROVED_B2_LAYOUT_IDS:
            raise ValueError(f"Escenario no aprobado en phase3_summary.scenarios: '{sc.layout_id}'.")
        scenarios_phase3_by_layout[sc.layout_id] = sc

    if set(scenarios_phase3_by_layout.keys()) != _APPROVED_B2_LAYOUT_IDS:
        raise ValueError(
            f"Se esperaban exactamente los escenarios {sorted(_APPROVED_B2_LAYOUT_IDS)} en Fase 3; "
            f"encontrados {sorted(scenarios_phase3_by_layout.keys())}."
        )

    lifetime_years = int(fin_defaults["lifetime_years"])
    energy_series_by_layout: dict[str, dict[ExceedanceLevel, np.ndarray]] = {}
    for layout_id in ("B2_FIXED", "B2_TRACKER"):
        p50_arr, p90_arr = extract_bankable_energy_series(
            scenarios_phase3_by_layout[layout_id],
            lifetime_years=lifetime_years,
        )
        energy_series_by_layout[layout_id] = {
            ExceedanceLevel.P50: p50_arr,
            ExceedanceLevel.P90: p90_arr,
        }

    fixed_sc = scenarios_phase3_by_layout["B2_FIXED"]
    tracker_sc = scenarios_phase3_by_layout["B2_TRACKER"]

    verified_inputs = Phase4VerifiedInputsSummary(
        cadastral_reference_20=ref_p0,
        municipality_name=phase0_summary.parcel.municipality_name,
        province_name=phase0_summary.parcel.province_name,
        autonomous_community=phase0_summary.parcel.autonomous_community,
        parcel_area_ha=phase0_summary.parcel.cadastral_area_ha,
        evacuation_mt_length_m=mt_option.line_length_m,
        evacuation_mt_target=mt_option.target_description,
        evacuation_mt_crossed_layers_count=len(mt_option.crossed_phase1_layers),
        lifetime_years=lifetime_years,
        wacc_nominal_pct=float(fin_defaults["wacc_nominal"]) * 100.0,
        ppa_duration_years=int(fin_defaults["ppa_duration_years"]),
        ivpee_tax_rate_pct=float(fin_defaults["ivpee_tax_rate"]) * 100.0,
        corporate_tax_rate_pct=float(fin_defaults["corporate_tax_rate"]) * 100.0,
        b2_fixed_power_kwp=fixed_sc.power_kwp,
        b2_fixed_power_kwac=fixed_sc.power_kwac,
        b2_fixed_year1_p50_mwh=fixed_sc.exceedance.year1.p50_mwh,
        b2_fixed_year1_p90_mwh=fixed_sc.exceedance.year1.p90_mwh,
        b2_fixed_lifetime_p50_mwh=fixed_sc.exceedance.lifetime_total_p50_mwh,
        b2_fixed_lifetime_p90_mwh=fixed_sc.exceedance.lifetime_total_p90_mwh,
        b2_fixed_sigma_lifetime_pct=fixed_sc.exceedance.uncertainty_budget.sigma_lifetime_avg_pct,
        b2_tracker_power_kwp=tracker_sc.power_kwp,
        b2_tracker_power_kwac=tracker_sc.power_kwac,
        b2_tracker_year1_p50_mwh=tracker_sc.exceedance.year1.p50_mwh,
        b2_tracker_year1_p90_mwh=tracker_sc.exceedance.year1.p90_mwh,
        b2_tracker_lifetime_p50_mwh=tracker_sc.exceedance.lifetime_total_p50_mwh,
        b2_tracker_lifetime_p90_mwh=tracker_sc.exceedance.lifetime_total_p90_mwh,
        b2_tracker_sigma_lifetime_pct=tracker_sc.exceedance.uncertainty_budget.sigma_lifetime_avg_pct,
    )

    market_assumptions = build_market_assumptions_registry(fin_defaults, fin_phase4)

    return Phase4LoadedInputs(
        phase0_summary=phase0_summary,
        phase2_summary=phase2_summary,
        phase3_summary=phase3_summary,
        fin_defaults=fin_defaults,
        fin_phase4=fin_phase4,
        verified_inputs=verified_inputs,
        energy_series_by_layout=energy_series_by_layout,
        scenarios_phase3_by_layout=scenarios_phase3_by_layout,
        market_assumptions=market_assumptions,
    )
