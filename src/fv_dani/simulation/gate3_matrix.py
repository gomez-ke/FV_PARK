"""Validación cruzada pvlib vs. PVGIS, matriz Gate 3, registro de supuestos,
manifiesto SHA-256 y contrato consolidado phase3_summary.json (RF-034).

Operación 100 % offline y estrictamente no destructiva sobre los artefactos
locales de Fases 2 y 3 (sin llamadas de red ni modificación de archivos previos).
"""

from __future__ import annotations

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import tempfile
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

import pvlib
import yaml

from fv_dani.regulatory.ogc_clients import compute_sha256
from fv_dani.schemas import (
    EngineeringAssumptionRecord,
    Gate3Assessment,
    Gate3CriterionEvaluation,
    GateVerdict,
    Phase2Summary,
    Phase3AnalyticsIntermediate,
    Phase3FileDigest,
    Phase3Summary,
    PvgisCrossValidationItem,
    PvgisPvcalcSummary,
    PvgisSolarResourceResult,
    ScenarioSimulationSummary,
)


MANIFEST_REL_PATH: str = "data/processed/phase3_inputs_manifest.json"
SUMMARY_REL_PATH: str = "data/processed/phase3_summary.json"
ANALYTICS_REL_PATH: str = "data/processed/phase3_analytics_b2.json"
PHASE2_SUMMARY_REL_PATH: str = "data/processed/phase2_summary.json"
PHASE2_PVGIS_REL_PATH: str = "data/processed/phase2_pvgis_resource.json"
CONFIG_REL_PATH: str = "config/project_params.yaml"

CANONICAL_FIGURE_PATHS: Tuple[str, ...] = (
    "reports/figures/03_produccion_mensual_b2.png",
    "reports/figures/03_perfil_diario_solsticios_clipping.png",
    "reports/figures/03_waterfall_perdidas_b2.png",
    "reports/figures/03_curva_excedencia_p50_p90.png",
)
DIDACTIC_REPORT_REL_PATH: str = "reports/03_informe_fase3.md"

DEFAULT_GATE3_THRESHOLDS: Dict[str, float] = {
    "optimal_specific_yield_kwh_kwp": 1500.0,
    "min_acceptable_specific_yield_kwh_kwp": 1300.0,
    "min_optimal_pr_pct": 78.0,
    "max_optimal_pr_pct": 90.0,
    "min_acceptable_pr_pct": 72.0,
    "max_physical_pr_pct": 92.0,
    "max_poa_pvgis_delta_go_pct": 5.0,
    "max_poa_pvgis_delta_cond_pct": 10.0,
    "max_yield_pvgis_delta_go_pct": 10.0,
    "max_yield_pvgis_delta_cond_pct": 15.0,
    "max_clipping_go_pct": 3.0,
    "max_clipping_cond_pct": 6.0,
    "max_sigma_total_go_pct": 7.0,
    "max_sigma_total_cond_pct": 10.0,
}

_MANIFEST_ARTIFACT_SPECS: Tuple[Tuple[str, str, str], ...] = (
    ("pvgis_tmy_8760h", "INPUT_PHASE2_RAW", "data/raw/phase2/pvgis/pvgis_tmy_8760h.json"),
    ("pvgis_printhorizon", "INPUT_PHASE2_RAW", "data/raw/phase2/pvgis/pvgis_printhorizon.json"),
    ("phase2_layout_comparison", "INPUT_PHASE2_PROCESSED", "data/processed/phase2_layout_comparison.json"),
    ("phase2_pvgis_resource", "INPUT_PHASE2_PROCESSED", "data/processed/phase2_pvgis_resource.json"),
    ("phase2_summary", "INPUT_PHASE2_PROCESSED", "data/processed/phase2_summary.json"),
    ("project_params_yaml", "INPUT_CONFIG", "config/project_params.yaml"),
    ("phase3_hourly_b2_fixed", "OUTPUT_HOURLY_CSV", "data/processed/phase3_hourly_b2_fixed.csv"),
    ("phase3_hourly_b2_tracker", "OUTPUT_HOURLY_CSV", "data/processed/phase3_hourly_b2_tracker.csv"),
)

# Exactamente los 27 supuestos parametrizados de ingeniería de simulation_phase3
# (se excluye wind_ref_height_m = 10.0 m por ser la altura oficial de WS10m en PVGIS/ERA5).
_ASSUMPTION_SPECS: Tuple[Tuple[str, Optional[str], str, str, str, str], ...] = (
    # (parameter_key, nested_dict_key, leaf_key, label, unit, rationale)
    (
        "albedo",
        None,
        "albedo",
        "Albedo del terreno circundante",
        "adimensional",
        "Valor estándar de suelo agrícola/rústico mediterráneo sin campaña de albedómetro in situ.",
    ),
    (
        "iam_physical_n",
        None,
        "iam_physical_n",
        "Índice de refracción del vidrio frontal (IAM físico)",
        "adimensional",
        "Vidrio solar templado de bajo contenido en hierro típico en módulos utility-scale sin datasheet firmado.",
    ),
    (
        "iam_physical_k",
        None,
        "iam_physical_k",
        "Coeficiente de extinción del vidrio (IAM físico K)",
        "1/m",
        "Coeficiente de absorción óptica estándar del vidrio solar en el modelo de Fresnel de pvlib.",
    ),
    (
        "iam_physical_l",
        None,
        "iam_physical_l",
        "Espesor del vidrio frontal (IAM físico L)",
        "m",
        "Espesor representativo de 2 mm característico de módulos vidrio-vidrio o vidrio-backsheet modernos.",
    ),
    (
        "iam_physical_n_ar",
        None,
        "iam_physical_n_ar",
        "Índice de refracción del recubrimiento antirreflejo (n_ar)",
        "adimensional",
        "Capa antirreflejo estándar (AR coating) en módulos monocristalinos modernos de alta eficiencia.",
    ),
    (
        "iam_diffuse_factor",
        None,
        "iam_diffuse_factor",
        "Factor de transmitancia óptica para irradiancia difusa",
        "adimensional",
        "Atenuación media por ángulo de incidencia sobre el hemisferio difuso en ausencia de ensayo IAM específico.",
    ),
    (
        "pvsyst_u_c",
        None,
        "pvsyst_u_c",
        "Coeficiente térmico constante U_c (modelo PVsyst)",
        "W/(m²·K)",
        "Transferencia térmica convectiva/radiativa en estructura abierta en suelo con viento moderado (base PVsyst).",
    ),
    (
        "pvsyst_u_v",
        None,
        "pvsyst_u_v",
        "Coeficiente térmico dependiente del viento U_v (modelo PVsyst)",
        "W/(m²·K·(m/s))",
        "Sensibilidad convectiva al enfriamiento por viento a altura de módulo en montaje abierto sobre suelo.",
    ),
    (
        "alpha_absorption",
        None,
        "alpha_absorption",
        "Absortividad óptica efectiva del módulo (α)",
        "adimensional",
        "Fracción estándar de irradiancia incidente absorbida por el encapsulado y célula en el balance térmico.",
    ),
    (
        "module_efficiency_stc",
        None,
        "module_efficiency_stc",
        "Eficiencia nominal del módulo en condiciones STC",
        "adimensional",
        "Coherente geométricamente con módulo de referencia 580 Wp (2,278 × 1,134 m = 22,45 %) sin datasheet comercial.",
    ),
    (
        "gamma_pdc_per_c",
        None,
        "gamma_pdc_per_c",
        "Coeficiente térmico de potencia máxima (γ_pdc)",
        "1/°C",
        "Valor típico de tecnología monocristalina N-type TOPCon (-0,30 %/°C) pendiente de hoja de fabricante definitiva.",
    ),
    (
        "wind_module_height_m",
        None,
        "wind_module_height_m",
        "Altura efectiva del plano de módulos para ajuste de viento",
        "m",
        "Altura media representativa sobre el terreno para mesas 2V fijas / seguidores 1V en planta en suelo.",
    ),
    (
        "wind_shear_exponent",
        None,
        "wind_shear_exponent",
        "Exponente de cizalladura vertical del viento (ley potencial)",
        "adimensional",
        "Exponente clásico 1/7 (0,143) para terreno abierto agrícola al trasladar WS10m oficial a 2 m de altura.",
    ),
    (
        "losses_pct.soiling_pct",
        "losses_pct",
        "soiling_pct",
        "Pérdidas por suciedad superficial (soiling)",
        "%",
        "Estimación conservadora anual en entorno rural interior sin campaña de estación de suciedad in situ.",
    ),
    (
        "losses_pct.lid_pct",
        "losses_pct",
        "lid_pct",
        "Degradación inicial inducida por la luz (LID)",
        "%",
        "Pérdida inicial típica de puesta en marcha en módulos cristalinos hasta disponer de garantía de fabricante.",
    ),
    (
        "losses_pct.mismatch_pct",
        "losses_pct",
        "mismatch_pct",
        "Pérdidas por desajuste eléctrico entre módulos/strings (mismatch)",
        "%",
        "Dispersión eléctrica estándar entre módulos en serie y paralelo a nivel de diseño preliminar.",
    ),
    (
        "losses_pct.dc_wiring_pct",
        "losses_pct",
        "dc_wiring_pct",
        "Pérdidas óhmicas en cableado DC",
        "%",
        "Caída de tensión de diseño estándar en circuitos DC de strings y cajas hasta entrada de inversor.",
    ),
    (
        "losses_pct.inverter_efficiency_pct",
        "losses_pct",
        "inverter_efficiency_pct",
        "Eficiencia ponderada de conversión del inversor DC/AC",
        "%",
        "Eficiencia europea representativa de inversores string/centrales modernos sin modelo comercial asignado.",
    ),
    (
        "losses_pct.ac_wiring_pct",
        "losses_pct",
        "ac_wiring_pct",
        "Pérdidas óhmicas en cableado AC de planta",
        "%",
        "Pérdidas de diseño en circuito BT entre inversores y centro de transformación.",
    ),
    (
        "losses_pct.transformer_loss_pct",
        "losses_pct",
        "transformer_loss_pct",
        "Pérdidas en centro de transformación BT/MT",
        "%",
        "Pérdidas combinadas en vacío y carga del transformador elevador BT/MT para planta de pequeña escala.",
    ),
    (
        "losses_pct.availability_loss_pct",
        "losses_pct",
        "availability_loss_pct",
        "Indisponibilidad técnica y paradas de mantenimiento",
        "%",
        "Supuesto de disponibilidad técnica del 99,0 % (1,0 % de pérdidas) conforme a contratos O&M estándar.",
    ),
    (
        "annual_degradation_pct",
        None,
        "annual_degradation_pct",
        "Tasa de degradación anual compuesta de módulos",
        "%/año",
        "Degradación lineal/compuesta estándar de módulos N-type modernos (retención 87,74 % al Año 30).",
    ),
    (
        "uncertainty_pct.sigma_satellite_data_pct",
        "uncertainty_pct",
        "sigma_satellite_data_pct",
        "Incertidumbre del recurso solar satelital (PVGIS-SARAH3)",
        "%",
        "Desviación típica asumida para sesgo satelital en ausencia de piranómetro calibrado en emplazamiento.",
    ),
    (
        "uncertainty_pct.sigma_transposition_pct",
        "uncertainty_pct",
        "sigma_transposition_pct",
        "Incertidumbre del modelo de transposición al plano inclinado (Perez)",
        "%",
        "Incertidumbre típica de conversión de GHI/DNI/DHI a POA en estudios bancables de recurso solar.",
    ),
    (
        "uncertainty_pct.sigma_pv_model_pct",
        "uncertainty_pct",
        "sigma_pv_model_pct",
        "Incertidumbre del modelo físico FV (óptica, térmica y eléctrica)",
        "%",
        "Error combinado de parametrización IAM, temperatura celular y eficiencia de conversión sin datasheets.",
    ),
    (
        "uncertainty_pct.sigma_soiling_availability_pct",
        "uncertainty_pct",
        "sigma_soiling_availability_pct",
        "Incertidumbre en suciedad superficial y disponibilidad operativa",
        "%",
        "Variabilidad operativa anual de soiling y mantenimiento en planta sin histórico de operación local.",
    ),
    (
        "uncertainty_pct.sigma_degradation_pct",
        "uncertainty_pct",
        "sigma_degradation_pct",
        "Incertidumbre en la tasa de degradación a largo plazo",
        "%",
        "Dispersión acumulada a 30 años sobre la degradación real de los módulos respecto a la tasa asumida.",
    ),
)


def _atomic_write_text(target_path: Path, text: str) -> None:
    """Escribe un archivo de texto UTF-8 de forma atómica (tmp + fsync + replace)."""
    target_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path: Optional[Path] = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=target_path.parent,
            prefix=f".{target_path.name}.",
            suffix=".tmp",
            delete=False,
        ) as fh:
            tmp_path = Path(fh.name)
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_path, target_path)
    except Exception:
        if tmp_path is not None and tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise


def _resolve_thresholds(thresholds: Optional[Mapping[str, Any]]) -> Dict[str, float]:
    """Combina umbrales proporcionados con DEFAULT_GATE3_THRESHOLDS."""
    resolved = dict(DEFAULT_GATE3_THRESHOLDS)
    if thresholds is not None:
        for key, value in thresholds.items():
            if key in resolved and value is not None:
                resolved[key] = float(value)
    return resolved


def _index_b2_scenarios(
    scenarios: Sequence[ScenarioSimulationSummary],
) -> Dict[str, ScenarioSimulationSummary]:
    """Indexa exactamente B2_FIXED y B2_TRACKER rechazando B1 o conjuntos incompletos."""
    by_id: Dict[str, ScenarioSimulationSummary] = {}
    for scenario in scenarios:
        if scenario.layout_id.startswith("B1"):
            raise ValueError(
                f"Escenario '{scenario.layout_id}' descartado por decisión vigente del usuario; prohibido en Fase 3."
            )
        by_id[scenario.layout_id] = scenario

    if set(by_id.keys()) != {"B2_FIXED", "B2_TRACKER"}:
        raise ValueError(
            "Se requieren exactamente los escenarios 'B2_FIXED' y 'B2_TRACKER'; "
            f"recibido {sorted(by_id.keys())}."
        )
    return by_id


def build_engineering_assumptions_registry(
    sim_cfg: Mapping[str, Any],
) -> List[EngineeringAssumptionRecord]:
    """Extrae los 27 supuestos parametrizados de ingeniería de `simulation_phase3`.

    Todos los registros se etiquetan inequívocamente como ``assumption_not_datasheet``
    y excluyen ``wind_ref_height_m`` (10,0 m, altura oficial de ``WS10m`` en PVGIS/ERA5).
    """
    records: List[EngineeringAssumptionRecord] = []

    for param_key, nested_key, leaf_key, label, unit, rationale in _ASSUMPTION_SPECS:
        if nested_key is None:
            if leaf_key not in sim_cfg or sim_cfg[leaf_key] is None:
                raise ValueError(
                    f"Falta el supuesto obligatorio '{param_key}' en el bloque 'simulation_phase3'."
                )
            raw_val = sim_cfg[leaf_key]
            yaml_section = "simulation_phase3"
        else:
            nested_block = sim_cfg.get(nested_key)
            if not isinstance(nested_block, Mapping) or leaf_key not in nested_block or nested_block[leaf_key] is None:
                raise ValueError(
                    f"Falta el supuesto obligatorio '{param_key}' en 'simulation_phase3.{nested_key}'."
                )
            raw_val = nested_block[leaf_key]
            yaml_section = f"simulation_phase3.{nested_key}"

        records.append(
            EngineeringAssumptionRecord(
                parameter_key=param_key,
                label=label,
                value=float(raw_val),
                unit=unit,
                classification="assumption_not_datasheet",
                yaml_section=yaml_section,
                rationale=rationale,
            )
        )

    return records


def _build_discrepancy_explanation(
    scenario: ScenarioSimulationSummary,
    ref: PvgisPvcalcSummary,
    poa_delta_pct: float,
    yield_delta_pct: float,
    pvlib_loss_total_pct: float,
) -> str:
    """Construye una explicación física didáctica de las diferencias pvlib vs. PVGIS."""
    common_tail = (
        f"Las discrepancias ({poa_delta_pct:+.2f} % en H(i)_y y {yield_delta_pct:+.2f} % en E_y) "
        "responden a diferencias físicas entre modelos: (1) el TMY de pvlib concatena 12 meses representativos "
        "frente al promedio multianual de 19 años (2005–2023) de PVGIS; (2) transposición anisotrópica Perez en pvlib "
        "frente a la transposición interna de PVGIS; (3) árbol detallado de 12 pérdidas con módulo N-type "
        f"(γ_pdc = -0,30 %/°C, pérdida total {pvlib_loss_total_pct:.2f} %) frente al modelo genérico crystSi de PVGIS "
        f"con 14 % de pérdidas globales de sistema ({ref.loss_total_pct:.2f} %); y "
        f"(4) recorte horario explícito por clipping AC (DC/AC = {scenario.dc_ac_ratio:.2f}, "
        f"{scenario.clipping_loss_pct_of_ac_preclip:.2f} %)."
    )
    if scenario.layout_id == "B2_TRACKER":
        max_tilt = float(scenario.tracker_max_tilt_deg or 55.0)
        return (
            f"En {scenario.layout_id}, el seguidor modelado en pvlib incorpora el límite mecánico real de giro "
            f"±{max_tilt:.0f}° y el algoritmo de backtracking (GCR = {scenario.gcr:.2f}) para evitar autosombreado "
            "al amanecer y atardecer, reduciendo la irradiación POA captada frente al seguidor horizontal ideal "
            "sin tope mecánico ni sombras mutuas de PVGIS (tracker_1axis). "
            + common_tail
        )
    return (
        f"En {scenario.layout_id} (estructura fija {scenario.tilt_deg:.0f}° Sur frente a PVGIS fixed_design), "
        "la geometría del plano coincide exactamente y la menor pérdida térmica/de sistema del árbol detallado "
        "eleva el rendimiento específico frente al 14 % genérico de PVGIS. "
        + common_tail
    )


def compute_pvgis_cross_validation(
    scenarios: Sequence[ScenarioSimulationSummary],
    solar_resource: PvgisSolarResourceResult,
    thresholds: Optional[Mapping[str, Any]] = None,
) -> List[PvgisCrossValidationItem]:
    """Compara H(i)_y y E_y simulados por pvlib frente a las referencias oficiales PVGIS v5.3.

    Usa convención de signo negativo estilo PVGIS en ``pvgis_loss_total_pct`` y
    ``pvlib_loss_total_pct = -scenario.loss_tree.total_loss_from_nominal_pct``.
    """
    cfg = _resolve_thresholds(thresholds)
    by_id = _index_b2_scenarios(scenarios)

    pairs: Tuple[Tuple[str, PvgisPvcalcSummary], ...] = (
        ("B2_FIXED", solar_resource.fixed_design),
        ("B2_TRACKER", solar_resource.tracker_1axis),
    )

    items: List[PvgisCrossValidationItem] = []
    for layout_id, ref in pairs:
        scenario = by_id[layout_id]
        poa_pvlib = float(scenario.annual_poa_kwh_m2)
        poa_pvgis = float(ref.h_i_y_kwh_m2)
        poa_delta = poa_pvlib - poa_pvgis
        poa_delta_pct = (poa_delta / poa_pvgis) * 100.0

        yield_pvlib = float(scenario.specific_yield_kwh_kwp_yr)
        yield_pvgis = float(ref.e_y_kwh_kwp)
        yield_delta = yield_pvlib - yield_pvgis
        yield_delta_pct = (yield_delta / yield_pvgis) * 100.0

        pvgis_loss_total_pct = float(ref.loss_total_pct)
        pvlib_loss_total_pct = -float(scenario.loss_tree.total_loss_from_nominal_pct)

        within_poa_go = abs(poa_delta_pct) <= cfg["max_poa_pvgis_delta_go_pct"]
        within_yield_go = abs(yield_delta_pct) <= cfg["max_yield_pvgis_delta_go_pct"]

        explanation = _build_discrepancy_explanation(
            scenario=scenario,
            ref=ref,
            poa_delta_pct=poa_delta_pct,
            yield_delta_pct=yield_delta_pct,
            pvlib_loss_total_pct=pvlib_loss_total_pct,
        )

        items.append(
            PvgisCrossValidationItem(
                layout_id=layout_id,
                pvgis_config_id=ref.config_id,
                poa_pvlib_kwh_m2=poa_pvlib,
                poa_pvgis_kwh_m2=poa_pvgis,
                poa_delta_kwh_m2=poa_delta,
                poa_delta_pct=poa_delta_pct,
                yield_pvlib_kwh_kwp=yield_pvlib,
                yield_pvgis_kwh_kwp=yield_pvgis,
                yield_delta_kwh_kwp=yield_delta,
                yield_delta_pct=yield_delta_pct,
                pvgis_loss_total_pct=pvgis_loss_total_pct,
                pvlib_loss_total_pct=pvlib_loss_total_pct,
                within_poa_go_tolerance=within_poa_go,
                within_yield_go_tolerance=within_yield_go,
                discrepancy_explanation=explanation,
            )
        )

    return items


def _select_recommended_scenario(
    fixed_sc: ScenarioSimulationSummary,
    tracker_sc: ScenarioSimulationSummary,
) -> ScenarioSimulationSummary:
    """Regla determinista RF-034: mayor energía anual P90 Año 1 (empate -> B2_FIXED)."""
    if tracker_sc.exceedance.year1.p90_mwh > fixed_sc.exceedance.year1.p90_mwh:
        return tracker_sc
    return fixed_sc


def _evaluate_criterion_specific_yield(
    recommended: ScenarioSimulationSummary,
    cfg: Mapping[str, float],
) -> Tuple[Gate3CriterionEvaluation, Optional[str]]:
    """Criterio 1: Rendimiento Específico pvlib (P50, Año 1 — Opción Técnica Recomendada)."""
    e_y = float(recommended.specific_yield_kwh_kwp_yr)
    opt_ey = cfg["optimal_specific_yield_kwh_kwp"]
    min_ey = cfg["min_acceptable_specific_yield_kwh_kwp"]

    if e_y >= opt_ey:
        verdict = GateVerdict.GO
        justification = (
            f"La opción técnica recomendada ({recommended.layout_id}) alcanza {e_y:.2f} kWh/kWp/año "
            f"(P50 Año 1), superando ampliamente el umbral óptimo de {opt_ey:.0f} kWh/kWp/año."
        )
        condition = None
    elif e_y >= min_ey:
        verdict = GateVerdict.CONDICIONADO
        justification = (
            f"La opción recomendada ({recommended.layout_id}) obtiene {e_y:.2f} kWh/kWp/año, "
            f"en rango condicionado [{min_ey:.0f}, {opt_ey:.0f}) kWh/kWp/año."
        )
        condition = (
            f"Criterio 1 (Rendimiento específico {e_y:.2f} kWh/kWp/año): evaluar sensibilidad de ingresos y LCOE en Fase 4."
        )
    else:
        verdict = GateVerdict.NO_GO
        justification = (
            f"Rendimiento específico insuficiente en {recommended.layout_id}: {e_y:.2f} kWh/kWp/año "
            f"(< {min_ey:.0f} kWh/kWp/año)."
        )
        condition = (
            f"Criterio 1 (Rendimiento específico {e_y:.2f} < {min_ey:.0f} kWh/kWp/año): producción inviable."
        )

    return (
        Gate3CriterionEvaluation(
            criterion_name="Rendimiento Específico pvlib (P50, Año 1 — Opción Recomendada)",
            verdict=verdict,
            measured_value=(
                f"{e_y:.2f} kWh/kWp/año ({recommended.layout_id}) | "
                f"P50: {recommended.annual_energy_net_mwh:.2f} MWh/año | "
                f"P90: {recommended.exceedance.year1.p90_mwh:.2f} MWh/año"
            ),
            threshold_reference=(
                f"GO >= {opt_ey:.0f} kWh/kWp/año | CONDICIONADO [{min_ey:.0f}, {opt_ey:.0f}) | NO_GO < {min_ey:.0f}"
            ),
            justification=justification,
        ),
        condition,
    )


def _evaluate_criterion_pr(
    fixed_sc: ScenarioSimulationSummary,
    tracker_sc: ScenarioSimulationSummary,
    cfg: Mapping[str, float],
) -> Tuple[Gate3CriterionEvaluation, Optional[str]]:
    """Criterio 2: Performance Ratio (PR IEC 61724 — Coherencia Física en B2_FIXED y B2_TRACKER)."""
    pr_fixed = float(fixed_sc.performance_ratio_pct)
    pr_tracker = float(tracker_sc.performance_ratio_pct)
    pr_min = min(pr_fixed, pr_tracker)
    pr_max = max(pr_fixed, pr_tracker)

    min_opt = cfg["min_optimal_pr_pct"]
    max_opt = cfg["max_optimal_pr_pct"]
    min_acc = cfg["min_acceptable_pr_pct"]
    max_phys = cfg["max_physical_pr_pct"]

    if pr_min < min_acc or pr_max > max_phys:
        verdict = GateVerdict.NO_GO
        if pr_max > max_phys:
            justification = (
                f"Anomalía física detectada: PR máximo ({pr_max:.2f} %) supera el límite físico "
                f"de {max_phys:.1f} % (posible subestimación de pérdidas o error de normalización)."
            )
            condition = (
                f"Criterio 2 (PR máximo {pr_max:.2f} % > {max_phys:.1f} %): auditar cadena de pérdidas y normalización IEC 61724."
            )
        else:
            justification = (
                f"Pérdidas excesivas: PR mínimo ({pr_min:.2f} %) inferior al mínimo aceptable de {min_acc:.1f} %."
            )
            condition = (
                f"Criterio 2 (PR mínimo {pr_min:.2f} % < {min_acc:.1f} %): revisar causas de pérdidas excesivas."
            )
    elif pr_min >= min_opt and pr_max <= max_opt:
        verdict = GateVerdict.GO
        justification = (
            f"Ambos escenarios exhiben un PR IEC 61724 físicamente coherente y óptimo "
            f"(B2_FIXED: {pr_fixed:.2f} %, B2_TRACKER: {pr_tracker:.2f} %), dentro de [{min_opt:.1f} %, {max_opt:.1f} %]."
        )
        condition = None
    else:
        verdict = GateVerdict.CONDICIONADO
        justification = (
            f"PR fuera de la banda óptima [{min_opt:.1f} %, {max_opt:.1f} %] pero dentro de los límites físicos "
            f"aceptables [{min_acc:.1f} %, {max_phys:.1f} %] (mín: {pr_min:.2f} %, máx: {pr_max:.2f} %)."
        )
        condition = (
            f"Criterio 2 (PR rango {pr_min:.2f} %–{pr_max:.2f} %): verificar supuestos de pérdidas con datasheets reales."
        )

    return (
        Gate3CriterionEvaluation(
            criterion_name="Performance Ratio (PR IEC 61724 — Coherencia Física B2)",
            verdict=verdict,
            measured_value=f"B2_FIXED: {pr_fixed:.2f} % | B2_TRACKER: {pr_tracker:.2f} %",
            threshold_reference=(
                f"GO [{min_opt:.1f} %, {max_opt:.1f} %] | "
                f"CONDICIONADO [{min_acc:.1f} %, {min_opt:.1f} %) o ({max_opt:.1f} %, {max_phys:.1f} %] | "
                f"NO_GO < {min_acc:.1f} % o > {max_phys:.1f} %"
            ),
            justification=justification,
        ),
        condition,
    )


def _evaluate_criterion_pvgis_cross_validation(
    cross_validation: Sequence[PvgisCrossValidationItem],
    cfg: Mapping[str, float],
) -> Tuple[Gate3CriterionEvaluation, Optional[str]]:
    """Criterio 3: Validación Cruzada pvlib vs. PVGIS (H(i)_y y E_y)."""
    if len(cross_validation) != 2:
        raise ValueError(
            f"Se requieren exactamente 2 elementos de validación cruzada PVGIS; recibido {len(cross_validation)}."
        )

    worst_poa_item = max(cross_validation, key=lambda item: abs(item.poa_delta_pct))
    worst_yield_item = max(cross_validation, key=lambda item: abs(item.yield_delta_pct))
    max_abs_poa = abs(float(worst_poa_item.poa_delta_pct))
    max_abs_yield = abs(float(worst_yield_item.yield_delta_pct))

    poa_go = cfg["max_poa_pvgis_delta_go_pct"]
    poa_cond = cfg["max_poa_pvgis_delta_cond_pct"]
    ey_go = cfg["max_yield_pvgis_delta_go_pct"]
    ey_cond = cfg["max_yield_pvgis_delta_cond_pct"]

    if max_abs_poa > poa_cond or max_abs_yield > ey_cond:
        verdict = GateVerdict.NO_GO
        justification = (
            f"Desviación excesiva frente a PVGIS: max(|ΔPOA|) = {max_abs_poa:.2f} % ({worst_poa_item.layout_id}) "
            f"y max(|ΔE_y|) = {max_abs_yield:.2f} % ({worst_yield_item.layout_id}), superando los límites máximos "
            f"tolerados ({poa_cond:.1f} % en POA / {ey_cond:.1f} % en E_y)."
        )
        condition = (
            f"Criterio 3 (Validación PVGIS fuera de tolerancia: |ΔPOA|={max_abs_poa:.2f} %, |ΔE_y|={max_abs_yield:.2f} %): "
            "revisar calibración del modelo horario antes de pasar a Fase 4."
        )
    elif max_abs_poa <= poa_go and max_abs_yield <= ey_go:
        verdict = GateVerdict.GO
        justification = (
            f"Coherencia total entre pvlib y PVGIS: max(|ΔPOA|) = {max_abs_poa:.2f} % (<= {poa_go:.1f} %) "
            f"y max(|ΔE_y|) = {max_abs_yield:.2f} % (<= {ey_go:.1f} %)."
        )
        condition = None
    else:
        verdict = GateVerdict.CONDICIONADO
        tracker_poa_note = (
            ", debido al tope mecánico ±55° y backtracking frente al seguidor ideal de PVGIS"
            if worst_poa_item.layout_id == "B2_TRACKER" and max_abs_poa > poa_go
            else ""
        )
        justification = (
            f"Desviación moderada y físicamente explicada frente a PVGIS: max(|ΔPOA|) = {max_abs_poa:.2f} % "
            f"({worst_poa_item.layout_id}{tracker_poa_note}) y max(|ΔE_y|) = {max_abs_yield:.2f} % "
            f"({worst_yield_item.layout_id}); ambas dentro de la banda condicionada "
            f"(<= {poa_cond:.1f} % POA / <= {ey_cond:.1f} % E_y)."
        )
        condition = (
            f"Criterio 3 (Validación cruzada PVGIS: |ΔPOA|={max_abs_poa:.2f} % en {worst_poa_item.layout_id}, "
            f"|ΔE_y|={max_abs_yield:.2f} % en {worst_yield_item.layout_id}): documentar hipótesis de pérdidas y "
            "backtracking frente a PVGIS en el modelo financiero de Fase 4."
        )

    cv_by_id = {c.layout_id: c for c in cross_validation}
    fixed_cv = cv_by_id.get("B2_FIXED", cross_validation[0])
    tracker_cv = cv_by_id.get("B2_TRACKER", cross_validation[1])

    return (
        Gate3CriterionEvaluation(
            criterion_name="Validación Cruzada pvlib vs. PVGIS (H(i)_y y E_y)",
            verdict=verdict,
            measured_value=(
                f"B2_FIXED: ΔPOA {fixed_cv.poa_delta_pct:+.2f} %, ΔE_y {fixed_cv.yield_delta_pct:+.2f} % | "
                f"B2_TRACKER: ΔPOA {tracker_cv.poa_delta_pct:+.2f} %, ΔE_y {tracker_cv.yield_delta_pct:+.2f} %"
            ),
            threshold_reference=(
                f"GO: |ΔPOA| <= {poa_go:.1f} % y |ΔE_y| <= {ey_go:.1f} % | "
                f"CONDICIONADO: <= {poa_cond:.1f} % y <= {ey_cond:.1f} % | "
                f"NO_GO: > {poa_cond:.1f} % o > {ey_cond:.1f} %"
            ),
            justification=justification,
        ),
        condition,
    )


def _evaluate_criterion_clipping(
    fixed_sc: ScenarioSimulationSummary,
    tracker_sc: ScenarioSimulationSummary,
    cfg: Mapping[str, float],
) -> Tuple[Gate3CriterionEvaluation, Optional[str]]:
    """Criterio 4: Pérdida por Clipping AC (DC/AC = 1,20)."""
    clip_fixed = float(fixed_sc.clipping_loss_pct_of_ac_preclip)
    clip_tracker = float(tracker_sc.clipping_loss_pct_of_ac_preclip)
    max_clip = max(clip_fixed, clip_tracker)
    worst_id = fixed_sc.layout_id if clip_fixed >= clip_tracker else tracker_sc.layout_id

    go_lim = cfg["max_clipping_go_pct"]
    cond_lim = cfg["max_clipping_cond_pct"]

    if max_clip <= go_lim:
        verdict = GateVerdict.GO
        justification = (
            f"Recorte por saturación del inversor muy contenido con DC/AC = {fixed_sc.dc_ac_ratio:.2f}: "
            f"máximo de {max_clip:.2f} % ({worst_id}), muy por debajo del umbral óptimo de {go_lim:.1f} %."
        )
        condition = None
    elif max_clip <= cond_lim:
        verdict = GateVerdict.CONDICIONADO
        justification = (
            f"Pérdida por clipping AC moderada ({max_clip:.2f} % en {worst_id}), en rango condicionado "
            f"({go_lim:.1f} %, {cond_lim:.1f} %]."
        )
        condition = (
            f"Criterio 4 (Clipping AC {max_clip:.2f} % en {worst_id}): optimizar ratio DC/AC en ingeniería de detalle."
        )
    else:
        verdict = GateVerdict.NO_GO
        justification = (
            f"Pérdida por clipping AC excesiva ({max_clip:.2f} % en {worst_id} > {cond_lim:.1f} %), "
            "indicativa de infradimensionamiento severo del inversor."
        )
        condition = (
            f"Criterio 4 (Clipping AC {max_clip:.2f} % > {cond_lim:.1f} %): redimensionar potencia nominal del inversor."
        )

    return (
        Gate3CriterionEvaluation(
            criterion_name="Pérdida por Clipping AC (DC/AC = 1,20)",
            verdict=verdict,
            measured_value=(
                f"B2_FIXED: {clip_fixed:.2f} % ({fixed_sc.clipping_hours_count} h) | "
                f"B2_TRACKER: {clip_tracker:.2f} % ({tracker_sc.clipping_hours_count} h)"
            ),
            threshold_reference=(
                f"GO <= {go_lim:.1f} % | CONDICIONADO ({go_lim:.1f} %, {cond_lim:.1f} %] | NO_GO > {cond_lim:.1f} %"
            ),
            justification=justification,
        ),
        condition,
    )


def _evaluate_criterion_uncertainty(
    fixed_sc: ScenarioSimulationSummary,
    tracker_sc: ScenarioSimulationSummary,
    cfg: Mapping[str, float],
) -> Tuple[Gate3CriterionEvaluation, Optional[str]]:
    """Criterio 5: Incerteza Probabilística Año 1 (σ_total y Ratio P90/P50)."""
    sig_fixed = float(fixed_sc.exceedance.uncertainty_budget.sigma_total_year1_pct)
    sig_tracker = float(tracker_sc.exceedance.uncertainty_budget.sigma_total_year1_pct)
    ratio_fixed = float(fixed_sc.exceedance.year1.p90_to_p50_ratio)
    ratio_tracker = float(tracker_sc.exceedance.year1.p90_to_p50_ratio)
    max_sig = max(sig_fixed, sig_tracker)
    worst_id = tracker_sc.layout_id if sig_tracker >= sig_fixed else fixed_sc.layout_id

    go_lim = cfg["max_sigma_total_go_pct"]
    cond_lim = cfg["max_sigma_total_cond_pct"]

    if max_sig <= go_lim:
        verdict = GateVerdict.GO
        justification = (
            f"Incerteza combinada RSS Año 1 controlada en ambos escenarios (máx. {max_sig:.2f} % en {worst_id} "
            f"<= {go_lim:.1f} %), con ratios bancables P90/P50 de {ratio_fixed:.4f} (fija) y {ratio_tracker:.4f} (seguidor)."
        )
        condition = None
    elif max_sig <= cond_lim:
        verdict = GateVerdict.CONDICIONADO
        justification = (
            f"Incerteza combinada RSS Año 1 moderada ({max_sig:.2f} % en {worst_id}), en rango condicionado "
            f"({go_lim:.1f} %, {cond_lim:.1f} %]."
        )
        condition = (
            f"Criterio 5 (Incerteza Año 1 {max_sig:.2f} % en {worst_id}): evaluar campaña solarimétrica para acotar riesgo P90."
        )
    else:
        verdict = GateVerdict.NO_GO
        justification = (
            f"Incerteza probabilística Año 1 excesiva ({max_sig:.2f} % en {worst_id} > {cond_lim:.1f} %), "
            "no aceptable para evaluación bancable sin mediciones in situ."
        )
        condition = (
            f"Criterio 5 (Incerteza Año 1 {max_sig:.2f} % > {cond_lim:.1f} %): imprescindible campaña de medición local."
        )

    return (
        Gate3CriterionEvaluation(
            criterion_name="Incerteza Probabilística Año 1 (σ_total y Ratio P90/P50)",
            verdict=verdict,
            measured_value=(
                f"B2_FIXED: σ={sig_fixed:.2f} % (P90/P50={ratio_fixed:.4f}) | "
                f"B2_TRACKER: σ={sig_tracker:.2f} % (P90/P50={ratio_tracker:.4f})"
            ),
            threshold_reference=(
                f"GO <= {go_lim:.1f} % | CONDICIONADO ({go_lim:.1f} %, {cond_lim:.1f} %] | NO_GO > {cond_lim:.1f} %"
            ),
            justification=justification,
        ),
        condition,
    )


def evaluate_gate3_matrix(
    analytics: Phase3AnalyticsIntermediate,
    cross_validation: Sequence[PvgisCrossValidationItem],
    phase2_summary: Phase2Summary,
    thresholds: Optional[Mapping[str, Any]] = None,
) -> Gate3Assessment:
    """Evalúa de forma determinista los 5 criterios técnicos del Gate 3 y el doble veredicto."""
    cfg = _resolve_thresholds(thresholds)
    by_id = _index_b2_scenarios(analytics.scenarios)
    fixed_sc = by_id["B2_FIXED"]
    tracker_sc = by_id["B2_TRACKER"]
    recommended = _select_recommended_scenario(fixed_sc, tracker_sc)

    c1, cond1 = _evaluate_criterion_specific_yield(recommended, cfg)
    c2, cond2 = _evaluate_criterion_pr(fixed_sc, tracker_sc, cfg)
    c3, cond3 = _evaluate_criterion_pvgis_cross_validation(cross_validation, cfg)
    c4, cond4 = _evaluate_criterion_clipping(fixed_sc, tracker_sc, cfg)
    c5, cond5 = _evaluate_criterion_uncertainty(fixed_sc, tracker_sc, cfg)

    criteria = [c1, c2, c3, c4, c5]

    if any(c.verdict == GateVerdict.NO_GO for c in criteria):
        technical_phase3_verdict = GateVerdict.NO_GO
    elif any(c.verdict == GateVerdict.CONDICIONADO for c in criteria):
        technical_phase3_verdict = GateVerdict.CONDICIONADO
    else:
        technical_phase3_verdict = GateVerdict.GO

    inherited_phase1_verdict = phase2_summary.gate2.inherited_phase1_verdict
    inherited_phase1_net_free_area_m2 = float(phase2_summary.gate2.inherited_phase1_net_free_area_m2)
    inherited_phase2_technical_verdict = phase2_summary.gate2.technical_phase2_verdict
    inherited_phase2_overall_verdict = phase2_summary.gate2.overall_verdict

    # Prioridad determinista estricta: NO_GO > CONDICIONADO > GO
    verdict_triplet = (
        inherited_phase1_verdict,
        inherited_phase2_overall_verdict,
        technical_phase3_verdict,
    )
    if GateVerdict.NO_GO in verdict_triplet:
        overall_verdict = GateVerdict.NO_GO
    elif GateVerdict.CONDICIONADO in verdict_triplet:
        overall_verdict = GateVerdict.CONDICIONADO
    else:
        overall_verdict = GateVerdict.GO

    conditions: List[str] = []
    if inherited_phase1_verdict != GateVerdict.GO or inherited_phase2_overall_verdict != GateVerdict.GO:
        conditions.append(
            f"Bloqueo regulatorio heredado vinculante (Gate 1 = {inherited_phase1_verdict.value}, "
            f"{inherited_phase1_net_free_area_m2:.2f} m² libres; Gate 2 global = {inherited_phase2_overall_verdict.value}): "
            "cualquier inversión real exige levantar la incompatibilidad forestal/MITECO o trasladar el emplazamiento."
        )
    for cond in (cond1, cond2, cond3, cond4, cond5):
        if cond is not None:
            conditions.append(cond)
    conditions.append(
        "Supuestos parametrizados de ingeniería (27 parámetros marcados como assumption_not_datasheet): "
        "sustituir por hojas de datos firmadas de módulo/inversor y campaña de soiling/viento antes de decisión final de inversión."
    )
    mt_opt = phase2_summary.grid_and_evacuation.evacuation_mt_option
    mt_km_txt = f" de {mt_opt.line_length_m / 1000.0:.2f} km" if mt_opt is not None else ""
    conditions.append(
        f"Fase 4 (Modelo Financiero): incorporar las series P50/P75/P90 a 30 años de {recommended.layout_id} "
        f"(y comparativa frente a B2_FIXED) junto con el CAPEX/OPEX de planta y la línea de evacuación MT{mt_km_txt}."
    )
    dedup_conditions = list(dict.fromkeys(conditions))

    no_go_names = [c.criterion_name for c in criteria if c.verdict == GateVerdict.NO_GO]
    cond_names = [c.criterion_name for c in criteria if c.verdict == GateVerdict.CONDICIONADO]
    summary_explanation = (
        f"Veredicto Global Gate 3: {overall_verdict.value} | "
        f"Heredado Fase 1 (Gate 1): {inherited_phase1_verdict.value} ({inherited_phase1_net_free_area_m2:.2f} m² libres) | "
        f"Heredado Fase 2 (Gate 2): técnico {inherited_phase2_technical_verdict.value} / global {inherited_phase2_overall_verdict.value} | "
        f"Dictamen Técnico Simulación Fase 3: {technical_phase3_verdict.value}. "
        f"Opción técnica recomendada (mayor P90 Año 1): {recommended.layout_id} "
        f"({recommended.power_kwp:.2f} kWp / {recommended.power_kwac:.2f} kWac, "
        f"P50 = {recommended.annual_energy_net_mwh:.2f} MWh/año, "
        f"P90 = {recommended.exceedance.year1.p90_mwh:.2f} MWh/año, "
        f"PR = {recommended.performance_ratio_pct:.2f} %). "
        f"Criterios técnicos NO_GO ({len(no_go_names)}): {', '.join(no_go_names) if no_go_names else 'Ninguno'}. "
        f"Criterios técnicos CONDICIONADO ({len(cond_names)}): {', '.join(cond_names) if cond_names else 'Ninguno'}."
    )

    return Gate3Assessment(
        inherited_phase1_verdict=inherited_phase1_verdict,
        inherited_phase1_net_free_area_m2=round(inherited_phase1_net_free_area_m2, 2),
        inherited_phase2_technical_verdict=inherited_phase2_technical_verdict,
        inherited_phase2_overall_verdict=inherited_phase2_overall_verdict,
        technical_phase3_verdict=technical_phase3_verdict,
        overall_verdict=overall_verdict,
        criteria=criteria,
        recommended_technical_option=recommended.layout_id,
        conditions_for_phase4=dedup_conditions,
        summary_explanation=summary_explanation,
    )


def build_phase3_inputs_manifest(
    repo_root: Path,
    *,
    cadastral_reference_20: str,
    output_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Calcula y persiste los 8 digests SHA-256 de entradas y CSV horarios de Fase 3."""
    root = Path(repo_root)
    verified_at = datetime.now(timezone.utc).isoformat()
    digests: List[Phase3FileDigest] = []

    for artifact_key, role, rel_path in _MANIFEST_ARTIFACT_SPECS:
        abs_path = root / rel_path
        if not abs_path.is_file():
            raise FileNotFoundError(
                f"Falta archivo requerido para el manifiesto SHA-256 de Fase 3 ({artifact_key}): {abs_path}"
            )
        digests.append(
            Phase3FileDigest(
                artifact_key=artifact_key,
                role=role,
                file_path=rel_path,
                sha256=compute_sha256(abs_path),
                size_bytes=abs_path.stat().st_size,
                verified_at_utc=verified_at,
            )
        )

    manifest_payload: Dict[str, Any] = {
        "phase": "SPEC-03-simulacion-pvlib",
        "cadastral_reference_20": cadastral_reference_20,
        "generated_at_utc": verified_at,
        "total_artifacts": len(digests),
        "artifacts": [d.model_dump() for d in digests],
    }

    target_path = output_path if output_path is not None else (root / MANIFEST_REL_PATH)
    _atomic_write_text(target_path, json.dumps(manifest_payload, ensure_ascii=False, indent=2) + "\n")
    return manifest_payload


def run_gate3_evaluation(repo_root: Path) -> Phase3Summary:
    """Orquesta de forma 100 % offline y no destructiva la validación cruzada, Gate 3,
    el manifiesto SHA-256 (`phase3_inputs_manifest.json`) y `phase3_summary.json`.
    """
    root = Path(repo_root)
    config_path = root / CONFIG_REL_PATH
    phase2_summary_path = root / PHASE2_SUMMARY_REL_PATH
    pvgis_resource_path = root / PHASE2_PVGIS_REL_PATH
    analytics_path = root / ANALYTICS_REL_PATH

    for req_path in (config_path, phase2_summary_path, pvgis_resource_path, analytics_path):
        if not req_path.is_file():
            raise FileNotFoundError(f"Falta artefacto previo requerido para Gate 3: {req_path}")

    raw_params = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}
    sim_cfg = raw_params.get("simulation_phase3")
    if not isinstance(sim_cfg, Mapping):
        raise ValueError("Falta el bloque obligatorio 'simulation_phase3' en config/project_params.yaml.")

    allowed_ids = [str(x) for x in (sim_cfg.get("allowed_layout_ids") or [])]
    discarded_ids = [str(x) for x in (sim_cfg.get("discarded_layout_ids") or [])]
    if set(allowed_ids) != {"B2_FIXED", "B2_TRACKER"}:
        raise ValueError(
            f"allowed_layout_ids debe contener exactamente B2_FIXED y B2_TRACKER; recibido {allowed_ids}."
        )
    if set(discarded_ids) != {"B1_FIXED", "B1_TRACKER"}:
        raise ValueError(
            f"discarded_layout_ids debe registrar exactamente B1_FIXED y B1_TRACKER; recibido {discarded_ids}."
        )

    phase2_summary = Phase2Summary.model_validate_json(phase2_summary_path.read_text(encoding="utf-8"))
    solar_resource = PvgisSolarResourceResult.model_validate_json(pvgis_resource_path.read_text(encoding="utf-8"))
    analytics = Phase3AnalyticsIntermediate.model_validate_json(analytics_path.read_text(encoding="utf-8"))

    thresholds = _resolve_thresholds(sim_cfg.get("gate3_thresholds"))
    assumptions = build_engineering_assumptions_registry(sim_cfg)

    scenarios_by_id = _index_b2_scenarios(analytics.scenarios)
    ordered_scenarios = [scenarios_by_id["B2_FIXED"], scenarios_by_id["B2_TRACKER"]]

    cross_validation = compute_pvgis_cross_validation(ordered_scenarios, solar_resource, thresholds)
    gate3_assessment = evaluate_gate3_matrix(analytics, cross_validation, phase2_summary, thresholds)

    build_phase3_inputs_manifest(
        root,
        cadastral_reference_20=phase2_summary.cadastral_reference_20,
    )

    mfe_area_m2 = float(phase2_summary.setbacks.mfe_union_area_m2)
    discarded_note = (
        "Los escenarios B1_FIXED y B1_TRACKER han sido descartados definitivamente por decisión expresa del usuario. "
        f"La Fase 3 simula únicamente la envolvente B2 (B2_FIXED y B2_TRACKER), respetuosa con la mancha forestal "
        f"MFE25 ∪ MFE50 ({mfe_area_m2:.2f} m²), manteniendo explícito el bloqueo regulatorio heredado de Fases 1 y 2."
    )

    summary = Phase3Summary(
        phase="SPEC-03-simulacion-pvlib",
        cadastral_reference_20=phase2_summary.cadastral_reference_20,
        pvlib_version=str(pvlib.__version__),
        evaluated_layout_ids=["B2_FIXED", "B2_TRACKER"],
        discarded_layout_ids=["B1_FIXED", "B1_TRACKER"],
        discarded_scenarios_note=discarded_note,
        meteo_inputs=analytics.meteo_inputs,
        engineering_assumptions=assumptions,
        scenarios=ordered_scenarios,
        comparison=analytics.comparison,
        pvgis_cross_validation=cross_validation,
        gate3=gate3_assessment,
        inputs_manifest_path=MANIFEST_REL_PATH,
        figure_paths=list(CANONICAL_FIGURE_PATHS),
        didactic_report_md_path=DIDACTIC_REPORT_REL_PATH,
    )

    summary_out_path = root / SUMMARY_REL_PATH
    _atomic_write_text(summary_out_path, summary.model_dump_json(indent=2) + "\n")
    return summary


if __name__ == "__main__":
    _repo = Path(__file__).resolve().parents[3]
    _summary = run_gate3_evaluation(_repo)
    print(
        f"Generado {SUMMARY_REL_PATH} y {MANIFEST_REL_PATH} | "
        f"Técnico Fase 3: {_summary.gate3.technical_phase3_verdict.value} | "
        f"Global Gate 3: {_summary.gate3.overall_verdict.value} | "
        f"Recomendado: {_summary.gate3.recommended_technical_option}"
    )
