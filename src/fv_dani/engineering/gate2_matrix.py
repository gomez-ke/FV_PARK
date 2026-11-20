"""Matriz de decisión Gate 2, balance energético preliminar, manifiesto SHA-256 y phase2_summary.json (RF-024)."""

from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence, Set, Tuple

import yaml

from fv_dani.engineering.setbacks import _atomic_write_text
from fv_dani.regulatory.ogc_clients import compute_sha256
from fv_dani.schemas import (
    Gate2Assessment,
    Gate2CriterionEvaluation,
    GateVerdict,
    GridAndEvacuationResult,
    GridCapacityStatus,
    LayoutComparisonResult,
    LayoutScenarioResult,
    Phase0Summary,
    Phase1Summary,
    Phase2Summary,
    PreliminaryEnergyEstimate,
    PvgisSolarResourceResult,
    RawLayerArtifact,
    SetbacksAnalysisResult,
)


DEFAULT_GATE2_THRESHOLDS: Dict[str, float] = {
    "optimal_power_kwp": 500.0,
    "optimal_specific_yield_kwh_kwp": 1500.0,
    "min_acceptable_specific_yield_kwh_kwp": 1300.0,
    "optimal_mt_distance_m": 1000.0,
    "max_acceptable_mt_distance_m": 5000.0,
    "max_acceptable_substation_distance_m": 15000.0,
    "max_evacuation_corridor_m": 15000.0,
}

_PHASE1_CORRIDOR_BUFFER_LIMIT_M = 2000.0


def _load_gate2_thresholds(repo_root: Path) -> Dict[str, float]:
    """Carga los umbrales de Gate 2 desde config/project_params.yaml con respaldo por defecto."""
    thresholds = dict(DEFAULT_GATE2_THRESHOLDS)
    params_path = repo_root / "config" / "project_params.yaml"
    if not params_path.is_file():
        return thresholds

    params = yaml.safe_load(params_path.read_text(encoding="utf-8")) or {}
    eng_cfg = params.get("engineering_phase2") or {}
    raw_gate2 = eng_cfg.get("gate2_thresholds") or {}
    if isinstance(raw_gate2, Mapping):
        for key, value in raw_gate2.items():
            if key in thresholds and value is not None:
                thresholds[key] = float(value)
    if "optimal_power_kwp" in eng_cfg and "optimal_power_kwp" not in raw_gate2:
        thresholds["optimal_power_kwp"] = float(eng_cfg["optimal_power_kwp"])
    return thresholds


def _is_tracker_scenario(scenario: LayoutScenarioResult) -> bool:
    """Determina si un escenario corresponde a seguidor solar a 1 eje."""
    return "TRACKER" in scenario.structure_type.upper() or "TRACKER" in scenario.layout_id.upper()


def _find_recommended_layout(layout_comparison: LayoutComparisonResult) -> LayoutScenarioResult:
    """Devuelve el escenario de layout correspondiente a recommended_layout_id."""
    for scenario in layout_comparison.scenarios:
        if scenario.layout_id == layout_comparison.recommended_layout_id:
            return scenario
    raise ValueError(
        f"recommended_layout_id '{layout_comparison.recommended_layout_id}' "
        "no existe en layout_comparison.scenarios."
    )


def compute_preliminary_energy_estimates(
    layout_comparison: LayoutComparisonResult,
    solar_resource: PvgisSolarResourceResult,
) -> List[PreliminaryEnergyEstimate]:
    """Calcula la estimación energética preliminar (layout x PVGIS) para las 4 alternativas."""
    estimates: List[PreliminaryEnergyEstimate] = []
    for scenario in layout_comparison.scenarios:
        if _is_tracker_scenario(scenario):
            specific_yield = float(solar_resource.tracker_1axis.e_y_kwh_kwp)
            sigma_pct = float(solar_resource.mrcalc_gii_opt.std_pct)
        else:
            specific_yield = float(solar_resource.fixed_design.e_y_kwh_kwp)
            sigma_pct = float(solar_resource.mrcalc_gii_design.std_pct)

        power_kwp = float(scenario.power_kwp)
        power_kwac = float(scenario.power_kwac)
        if power_kwp > 0.0:
            annual_energy_mwh_yr = (power_kwp * specific_yield) / 1000.0
            capacity_factor_pct = ((annual_energy_mwh_yr * 1000.0) / (power_kwp * 8760.0)) * 100.0
        else:
            annual_energy_mwh_yr = 0.0
            capacity_factor_pct = 0.0

        estimates.append(
            PreliminaryEnergyEstimate(
                layout_id=scenario.layout_id,
                power_kwp=power_kwp,
                power_kwac=power_kwac,
                specific_yield_kwh_kwp_yr=specific_yield,
                annual_energy_mwh_yr=annual_energy_mwh_yr,
                capacity_factor_pct=capacity_factor_pct,
                interannual_sigma_pct=sigma_pct,
            )
        )
    return estimates


def _evaluate_criterion_capacity(
    layout_comparison: LayoutComparisonResult,
    recommended_layout: LayoutScenarioResult,
    thresholds: Mapping[str, float],
) -> Tuple[Gate2CriterionEvaluation, Optional[str]]:
    """Criterio 1: Capacidad de Implantación tras Retranqueos (B1/B2)."""
    best_scenario = max(layout_comparison.scenarios, key=lambda s: s.power_kwp)
    max_power_kwp = float(best_scenario.power_kwp)
    optimal_kwp = float(thresholds["optimal_power_kwp"])

    if max_power_kwp <= 0.0:
        verdict = GateVerdict.NO_GO
        justification = (
            "Ninguna envolvente neta tras retranqueos permite encajar mesas completas (0.00 kWp)."
        )
        condition = "Criterio 1 (Implantación): 0.00 kWp encajados tras retranqueos; inviable sin agrupación parcelaria."
    elif max_power_kwp < optimal_kwp:
        verdict = GateVerdict.CONDICIONADO
        justification = (
            f"La potencia máxima encajada tras retranqueos es {max_power_kwp:.2f} kWp ({best_scenario.layout_id}) "
            f"y la opción recomendada ({recommended_layout.layout_id}) alcanza {recommended_layout.power_kwp:.2f} kWp "
            f"({recommended_layout.power_mwac:.4f} MWac), inferior al umbral óptimo utility-scale de {optimal_kwp:.0f} kWp "
            "(escala reducida / autoconsumo / agrupación con parcelas colindantes)."
        )
        condition = (
            f"Criterio 1 (Escala {recommended_layout.power_kwp:.2f} kWp < {optimal_kwp:.0f} kWp): "
            "evaluar agrupación con parcelas vecinas o encaje en autoconsumo / pequeña generación."
        )
    else:
        verdict = GateVerdict.GO
        justification = (
            f"Capacidad máxima encajada de {max_power_kwp:.2f} kWp ({best_scenario.layout_id}; "
            f"opción recomendada {recommended_layout.layout_id}: {recommended_layout.power_kwp:.2f} kWp), "
            f"superando el umbral óptimo de {optimal_kwp:.0f} kWp."
        )
        condition = None

    criterion = Gate2CriterionEvaluation(
        criterion_name="Capacidad de Implantación tras Retranqueos (B1/B2)",
        verdict=verdict,
        measured_value=(
            f"Máx.: {max_power_kwp:.2f} kWp ({best_scenario.layout_id}) | "
            f"Recomendado ({recommended_layout.layout_id}): {recommended_layout.power_kwp:.2f} kWp "
            f"({recommended_layout.power_mwac:.4f} MWac)"
        ),
        threshold_reference=(
            f"GO >= {optimal_kwp:.0f} kWp | CONDICIONADO (0, {optimal_kwp:.0f}) kWp | NO_GO <= 0 kWp"
        ),
        justification=justification,
    )
    return criterion, condition


def _evaluate_criterion_solar_resource(
    recommended_layout: LayoutScenarioResult,
    solar_resource: PvgisSolarResourceResult,
    thresholds: Mapping[str, float],
) -> Tuple[Gate2CriterionEvaluation, Optional[str]]:
    """Criterio 2: Recurso Solar Oficial (PVGIS v5.3)."""
    if recommended_layout.power_kwp <= 0.0:
        selected_pvcalc = solar_resource.fixed_design
        tech_label = "referencia fija de diseño (sin layout viable)"
    elif _is_tracker_scenario(recommended_layout):
        selected_pvcalc = solar_resource.tracker_1axis
        tech_label = "seguidor 1 eje (tracker_1axis)"
    else:
        selected_pvcalc = solar_resource.fixed_design
        tech_label = "estructura fija de diseño (fixed_design)"

    e_y = float(selected_pvcalc.e_y_kwh_kwp)
    opt_ey = float(thresholds["optimal_specific_yield_kwh_kwp"])
    min_ey = float(thresholds["min_acceptable_specific_yield_kwh_kwp"])

    if e_y >= opt_ey:
        verdict = GateVerdict.GO
        justification = (
            f"Recurso solar oficial PVGIS ({solar_resource.radiation_db}) óptimo para {tech_label}: "
            f"{e_y:.2f} kWh/kWp/año (>= {opt_ey:.0f} kWh/kWp/año), con irradiación en plano "
            f"{selected_pvcalc.h_i_y_kwh_m2:.2f} kWh/m²/año."
        )
        condition = None
    elif e_y >= min_ey:
        verdict = GateVerdict.CONDICIONADO
        justification = (
            f"Recurso solar moderado para {tech_label}: {e_y:.2f} kWh/kWp/año "
            f"(en rango condicionado {min_ey:.0f}–{opt_ey:.0f} kWh/kWp/año)."
        )
        condition = (
            f"Criterio 2 (Recurso solar {e_y:.2f} kWh/kWp/año): validar sensibilidad de ingresos y LCOE en Fase 3."
        )
    else:
        verdict = GateVerdict.NO_GO
        justification = (
            f"Recurso solar insuficiente para {tech_label}: {e_y:.2f} kWh/kWp/año "
            f"(< {min_ey:.0f} kWh/kWp/año)."
        )
        condition = f"Criterio 2 (Recurso solar {e_y:.2f} < {min_ey:.0f} kWh/kWp/año): recurso no competitivo."

    criterion = Gate2CriterionEvaluation(
        criterion_name="Recurso Solar Oficial (PVGIS v5.3)",
        verdict=verdict,
        measured_value=(
            f"{e_y:.2f} kWh/kWp/año ({selected_pvcalc.config_id}) | "
            f"H(i)_y: {selected_pvcalc.h_i_y_kwh_m2:.2f} kWh/m²/año"
        ),
        threshold_reference=(
            f"GO >= {opt_ey:.0f} kWh/kWp/año | CONDICIONADO {min_ey:.0f}–{opt_ey:.0f} | NO_GO < {min_ey:.0f}"
        ),
        justification=justification,
    )
    return criterion, condition


def _collect_grid_distances(grid: GridAndEvacuationResult) -> Tuple[Optional[float], Optional[float], Optional[float]]:
    """Extrae distancias mínimas a línea MT, subestación y línea AT en metros."""
    mt_candidates: List[float] = []
    if grid.nearest_osm_mt_line is not None:
        mt_candidates.append(float(grid.nearest_osm_mt_line.distance_m))
    if grid.nearest_gva_line is not None and grid.nearest_gva_line.asset_category in ("line_mt", "switching_center"):
        mt_candidates.append(float(grid.nearest_gva_line.distance_m))

    sub_candidates: List[float] = []
    if grid.nearest_osm_substation is not None:
        sub_candidates.append(float(grid.nearest_osm_substation.distance_m))
    if grid.nearest_gva_substation is not None:
        sub_candidates.append(float(grid.nearest_gva_substation.distance_m))

    at_candidates: List[float] = []
    if grid.nearest_osm_at_line is not None:
        at_candidates.append(float(grid.nearest_osm_at_line.distance_m))
    if grid.nearest_gva_line is not None and grid.nearest_gva_line.asset_category == "line_at":
        at_candidates.append(float(grid.nearest_gva_line.distance_m))

    return (
        min(mt_candidates) if mt_candidates else None,
        min(sub_candidates) if sub_candidates else None,
        min(at_candidates) if at_candidates else None,
    )


def _evaluate_criterion_grid_proximity(
    grid: GridAndEvacuationResult,
    thresholds: Mapping[str, float],
) -> Tuple[Gate2CriterionEvaluation, Optional[str]]:
    """Criterio 3: Proximidad a Red Eléctrica (MT/AT)."""
    nearest_mt_m, nearest_sub_m, nearest_at_m = _collect_grid_distances(grid)
    opt_mt_m = float(thresholds["optimal_mt_distance_m"])
    max_mt_m = float(thresholds["max_acceptable_mt_distance_m"])
    max_sub_m = float(thresholds["max_acceptable_substation_distance_m"])

    mt_txt = f"{nearest_mt_m:.2f} m" if nearest_mt_m is not None else "N/D"
    sub_txt = f"{nearest_sub_m:.2f} m" if nearest_sub_m is not None else "N/D"
    at_txt = f"{nearest_at_m:.2f} m" if nearest_at_m is not None else "N/D"

    mt_optimal = nearest_mt_m is not None and nearest_mt_m <= opt_mt_m
    sub_optimal = nearest_sub_m is not None and nearest_sub_m <= opt_mt_m
    mt_acceptable = nearest_mt_m is not None and nearest_mt_m <= max_mt_m
    sub_acceptable = nearest_sub_m is not None and nearest_sub_m <= max_sub_m
    at_only_acceptable = nearest_at_m is not None and nearest_at_m <= max_mt_m

    if mt_optimal or sub_optimal:
        verdict = GateVerdict.GO
        justification = (
            f"Conexión eléctrica inmediata dentro de {opt_mt_m:.0f} m "
            f"(MT: {mt_txt}, Subestación: {sub_txt})."
        )
        condition = None
    elif mt_acceptable or sub_acceptable or at_only_acceptable:
        verdict = GateVerdict.CONDICIONADO
        if not mt_acceptable and not sub_acceptable and at_only_acceptable:
            justification = (
                f"Únicamente existe línea de Alta Tensión próxima a {at_txt} (<= {max_mt_m:.0f} m) sin línea MT "
                f"ni subestación viable cercana: requiere subestación/transformación específica."
            )
            condition = (
                f"Criterio 3 (Solo línea AT a {at_txt}): evaluar viabilidad técnica y CAPEX de nueva subestación."
            )
        else:
            justification = (
                f"Infraestructura eléctrica a distancia intermedia (MT: {mt_txt} <= {max_mt_m:.0f} m; "
                f"Subestación: {sub_txt} <= {max_sub_m:.0f} m), con sobrecoste de línea de evacuación."
            )
            condition = (
                f"Criterio 3 (Proximidad red MT {mt_txt} / Subestación {sub_txt}): "
                "confirmar punto de entronque MT y presupuesto de línea de evacuación en Fase 3."
            )
    else:
        verdict = GateVerdict.NO_GO
        justification = (
            f"Sin infraestructura eléctrica viable en el radio máximo "
            f"(MT: {mt_txt} > {max_mt_m:.0f} m; Subestación: {sub_txt} > {max_sub_m:.0f} m; AT: {at_txt})."
        )
        condition = "Criterio 3 (Sin red viable en 15 km): evacuación económicamente inviable."

    criterion = Gate2CriterionEvaluation(
        criterion_name="Proximidad a Red Eléctrica (MT/AT)",
        verdict=verdict,
        measured_value=f"MT: {mt_txt} | Subestación: {sub_txt} | AT: {at_txt}",
        threshold_reference=(
            f"GO <= {opt_mt_m:.0f} m (MT/Subest.) | CONDICIONADO MT <= {max_mt_m:.0f} m, "
            f"Subest. <= {max_sub_m:.0f} m o AT sola <= {max_mt_m:.0f} m | NO_GO > {max_sub_m:.0f} m"
        ),
        justification=justification,
    )
    return criterion, condition


def _evaluate_criterion_evacuation_corridor(
    grid: GridAndEvacuationResult,
    thresholds: Mapping[str, float],
) -> Tuple[Gate2CriterionEvaluation, Optional[str]]:
    """Criterio 4: Impacto Ambiental y Territorial del Corredor de Evacuación."""
    primary_corridor = grid.evacuation_mt_option or grid.evacuation_at_option
    max_corridor_m = float(thresholds["max_evacuation_corridor_m"])

    if primary_corridor is None:
        verdict = GateVerdict.NO_GO
        measured_value = "Sin corredor trazable"
        justification = "No se ha podido trazar ningún corredor de evacuación MT ni AT en el radio de estudio."
        condition = "Criterio 4 (Sin corredor de evacuación): identificar nudo o línea eléctrica alternativa."
    elif primary_corridor.line_length_m > max_corridor_m:
        verdict = GateVerdict.NO_GO
        measured_value = (
            f"{primary_corridor.option_id}: {primary_corridor.line_length_m:.2f} m "
            f"(> {max_corridor_m:.0f} m)"
        )
        justification = (
            f"El corredor principal ({primary_corridor.option_id}) mide {primary_corridor.line_length_m:.2f} m, "
            f"superando la longitud máxima aceptable de {max_corridor_m:.0f} m."
        )
        condition = (
            f"Criterio 4 (Corredor {primary_corridor.line_length_m:.0f} m > {max_corridor_m:.0f} m): "
            "longitud de evacuación excesiva."
        )
    else:
        has_crossings = bool(
            primary_corridor.crossed_phase1_layers
            or primary_corridor.crosses_canada_de_benabal_band
            or primary_corridor.crosses_rn2000
            or primary_corridor.crosses_forest_ivm_or_mfe
            or primary_corridor.required_crossing_permits
        )
        exceeds_2km = bool(
            primary_corridor.exceeds_phase1_2km_buffer
            or primary_corridor.line_length_m > _PHASE1_CORRIDOR_BUFFER_LIMIT_M
        )
        n_crossed = len(primary_corridor.crossed_phase1_layers)
        measured_value = (
            f"{primary_corridor.option_id}: {primary_corridor.line_length_m:.2f} m | "
            f"Cruzamientos: {n_crossed} | >2 km Fase 1: {'Sí' if exceeds_2km else 'No'}"
        )
        if not has_crossings and not exceeds_2km:
            verdict = GateVerdict.GO
            justification = (
                f"Corredor {primary_corridor.option_id} de {primary_corridor.line_length_m:.2f} m "
                f"(<= {_PHASE1_CORRIDOR_BUFFER_LIMIT_M:.0f} m) sin cruzamientos territoriales ni ambientales detectados."
            )
            condition = None
        else:
            verdict = GateVerdict.CONDICIONADO
            reasons: List[str] = []
            if has_crossings:
                reasons.append(f"intersecta {n_crossed} capa(s) territoriales/ambientales de Fase 1")
            if exceeds_2km:
                reasons.append(
                    f"supera el radio cartográfico de {_PHASE1_CORRIDOR_BUFFER_LIMIT_M:.0f} m de Fase 1 "
                    "(requiere ampliar inventario fuera de 2 km)"
                )
            justification = (
                f"Corredor principal {primary_corridor.option_id} ({primary_corridor.line_length_m:.2f} m): "
                + " y ".join(reasons)
                + "."
            )
            condition = (
                f"Criterio 4 (Corredor {primary_corridor.option_id} {primary_corridor.line_length_m:.0f} m): "
                "tramitar autorizaciones sectoriales de cruzamiento y ampliar inventario más allá de 2.000 m."
            )

    criterion = Gate2CriterionEvaluation(
        criterion_name="Impacto Ambiental/Territorial del Corredor de Evacuación",
        verdict=verdict,
        measured_value=measured_value,
        threshold_reference=(
            f"GO: 0 cruzamientos en <= {_PHASE1_CORRIDOR_BUFFER_LIMIT_M:.0f} m | "
            f"CONDICIONADO: cruzamientos o > 2.000 m | NO_GO: sin corredor o > {max_corridor_m:.0f} m"
        ),
        justification=justification,
    )
    return criterion, condition


def _evaluate_criterion_access_capacity(
    recommended_layout: LayoutScenarioResult,
    grid: GridAndEvacuationResult,
) -> Tuple[Gate2CriterionEvaluation, Optional[str]]:
    """Criterio 5: Capacidad de Acceso en Red (i-DE / REE, Política Zero-Hallucination)."""
    required_mwac = float(recommended_layout.power_mwac)

    if grid.capacity_status == GridCapacityStatus.CONSULTA_PORTAL_REQUERIDA:
        verdict = GateVerdict.CONDICIONADO
        measured_value = (
            f"Estado: {grid.capacity_status.value} | Capacidad disp.: None | "
            f"Requerida ({recommended_layout.layout_id}): {required_mwac:.4f} MWac"
        )
        justification = (
            f"Bajo política Zero-Hallucination no se asumen MW disponibles sin documento oficial local. "
            f"Se requiere consulta formal de capacidad ({required_mwac:.4f} MWac) en portal de "
            f"{grid.distribution_operator} o {grid.transmission_operator} (RD 1183/2020 y Circular 1/2021 CNMC)."
        )
        condition = (
            f"Criterio 5 (Capacidad i-DE/REE): consultar disponibilidad real para {required_mwac:.4f} MWac "
            "en portal oficial de distribuidora/REE (RD 1183/2020)."
        )
    elif grid.available_capacity_mw is not None and grid.available_capacity_mw >= required_mwac:
        verdict = GateVerdict.GO
        measured_value = (
            f"Estado: {grid.capacity_status.value} | Disponible: {grid.available_capacity_mw:.4f} MW >= "
            f"Requerida: {required_mwac:.4f} MWac"
        )
        justification = (
            f"Capacidad verificada en archivo oficial local ({grid.available_capacity_mw:.4f} MW) "
            f"suficiente para la potencia AC recomendada ({required_mwac:.4f} MWac)."
        )
        condition = None
    else:
        avail_txt = f"{grid.available_capacity_mw:.4f} MW" if grid.available_capacity_mw is not None else "None"
        verdict = GateVerdict.NO_GO
        measured_value = (
            f"Estado: {grid.capacity_status.value} | Disponible: {avail_txt} < "
            f"Requerida: {required_mwac:.4f} MWac"
        )
        justification = (
            f"Capacidad verificada insuficiente ({avail_txt}) frente a los {required_mwac:.4f} MWac requeridos."
        )
        condition = (
            f"Criterio 5 (Capacidad insuficiente: {avail_txt} < {required_mwac:.4f} MWac): "
            "buscar nudo alternativo o reducir potencia."
        )

    criterion = Gate2CriterionEvaluation(
        criterion_name="Capacidad de Acceso a Red (i-DE / REE)",
        verdict=verdict,
        measured_value=measured_value,
        threshold_reference=(
            "GO: VERIFICADA_ARCHIVO_LOCAL >= MWac | CONDICIONADO: CONSULTA_PORTAL_REQUERIDA | NO_GO: < MWac"
        ),
        justification=justification,
    )
    return criterion, condition


def evaluate_gate2_matrix(
    layout_comparison: LayoutComparisonResult,
    solar_resource: PvgisSolarResourceResult,
    grid_and_evacuation: GridAndEvacuationResult,
    *,
    inherited_phase1_verdict: GateVerdict,
    inherited_phase1_net_free_area_m2: float,
    preliminary_energy_estimates: Optional[Sequence[PreliminaryEnergyEstimate]] = None,
    setbacks: Optional[SetbacksAnalysisResult] = None,
    thresholds: Optional[Mapping[str, Any]] = None,
) -> Gate2Assessment:
    """Evalúa de forma determinista la Matriz Gate 2 separando Fase 1 y criterios técnicos Fase 2."""
    cfg = dict(DEFAULT_GATE2_THRESHOLDS)
    if thresholds is not None:
        for key, value in thresholds.items():
            if value is not None:
                cfg[key] = float(value)

    estimates = (
        list(preliminary_energy_estimates)
        if preliminary_energy_estimates is not None
        else compute_preliminary_energy_estimates(layout_comparison, solar_resource)
    )
    recommended_layout = _find_recommended_layout(layout_comparison)
    rec_estimate = next(
        (e for e in estimates if e.layout_id == recommended_layout.layout_id),
        None,
    )

    c1, cond1 = _evaluate_criterion_capacity(layout_comparison, recommended_layout, cfg)
    c2, cond2 = _evaluate_criterion_solar_resource(recommended_layout, solar_resource, cfg)
    c3, cond3 = _evaluate_criterion_grid_proximity(grid_and_evacuation, cfg)
    c4, cond4 = _evaluate_criterion_evacuation_corridor(grid_and_evacuation, cfg)
    c5, cond5 = _evaluate_criterion_access_capacity(recommended_layout, grid_and_evacuation)

    criteria = [c1, c2, c3, c4, c5]

    if any(c.verdict == GateVerdict.NO_GO for c in criteria):
        technical_phase2_verdict = GateVerdict.NO_GO
    elif any(c.verdict == GateVerdict.CONDICIONADO for c in criteria):
        technical_phase2_verdict = GateVerdict.CONDICIONADO
    else:
        technical_phase2_verdict = GateVerdict.GO

    if inherited_phase1_verdict == GateVerdict.NO_GO or technical_phase2_verdict == GateVerdict.NO_GO:
        overall_verdict = GateVerdict.NO_GO
    else:
        overall_verdict = technical_phase2_verdict

    conditions: List[str] = []
    if inherited_phase1_verdict != GateVerdict.GO:
        conditions.append(
            f"Bloqueo heredado de Fase 1 (Gate 1 = {inherited_phase1_verdict.value}, "
            f"{inherited_phase1_net_free_area_m2:.2f} m² libres): cualquier implantación real exige "
            "levantar incompatibilidad forestal/MITECO o cambio de emplazamiento."
        )
    for cond in (cond1, cond2, cond3, cond4, cond5):
        if cond is not None:
            conditions.append(cond)
    if setbacks is not None and setbacks.cadastral_building_area_m2 > 0.0:
        conditions.append(
            f"Replanteo topográfico de la construcción agraria declarada en Catastro ({setbacks.cadastral_building_area_m2:.1f} m²) "
            "sin huella vectorial en WFS INSPIRE."
        )
    conditions.append(
        "Fase 3: ejecutar simulación horaria (8.760 h) con pvlib usando TMY oficial y análisis P50/P75/P90 + financiero."
    )
    dedup_conditions = list(dict.fromkeys(conditions))

    rec_energy_txt = f"{rec_estimate.annual_energy_mwh_yr:.2f} MWh/año" if rec_estimate is not None else "0.00 MWh/año"
    no_go_names = [c.criterion_name for c in criteria if c.verdict == GateVerdict.NO_GO]
    cond_names = [c.criterion_name for c in criteria if c.verdict == GateVerdict.CONDICIONADO]
    summary_explanation = (
        f"Veredicto Global Gate 2: {overall_verdict.value} | "
        f"Heredado Fase 1 (Gate 1): {inherited_phase1_verdict.value} ({inherited_phase1_net_free_area_m2:.2f} m² libres) | "
        f"Dictamen Técnico Fase 2: {technical_phase2_verdict.value}. "
        f"Opción técnica recomendada: {recommended_layout.layout_id} "
        f"({recommended_layout.power_kwp:.2f} kWp / {recommended_layout.power_mwac:.4f} MWac, "
        f"estimación preliminar {rec_energy_txt}). "
        f"Criterios técnicos NO_GO ({len(no_go_names)}): {', '.join(no_go_names) if no_go_names else 'Ninguno'}. "
        f"Criterios técnicos CONDICIONADO ({len(cond_names)}): {', '.join(cond_names) if cond_names else 'Ninguno'}."
    )

    return Gate2Assessment(
        inherited_phase1_verdict=inherited_phase1_verdict,
        inherited_phase1_net_free_area_m2=round(float(inherited_phase1_net_free_area_m2), 2),
        technical_phase2_verdict=technical_phase2_verdict,
        overall_verdict=overall_verdict,
        criteria=criteria,
        recommended_technical_option=recommended_layout.layout_id,
        conditions_for_phase3=dedup_conditions,
        summary_explanation=summary_explanation,
    )


def _consolidate_phase2_manifest(
    *,
    repo_root: Path,
    cadastral_reference_20: str,
    pvgis_artifacts: Sequence[RawLayerArtifact],
    grid_artifacts: Sequence[RawLayerArtifact],
    manifest_out_path: Path,
) -> Dict[str, Any]:
    """Consolida manifest_phase2.json verificando SHA-256 en disco y eliminando rutas o hashes duplicados."""
    seen_paths: Set[str] = set()
    seen_hashes: Set[str] = set()
    consolidated: List[Dict[str, Any]] = []
    pvgis_count = 0
    grid_count = 0

    tagged_stream: List[Tuple[str, RawLayerArtifact]] = [
        *[("pvgis", art) for art in pvgis_artifacts],
        *[("grid", art) for art in grid_artifacts],
    ]

    for origin, art in tagged_stream:
        if art.raw_file_path in seen_paths or art.sha256 in seen_hashes:
            continue
        raw_abs = repo_root / art.raw_file_path
        if raw_abs.is_file():
            actual_sha = compute_sha256(raw_abs)
            if actual_sha != art.sha256:
                raise ValueError(
                    f"Inconsistencia SHA-256 en artefacto bruto '{art.raw_file_path}': "
                    f"esperado {art.sha256}, en disco {actual_sha}."
                )
        seen_paths.add(art.raw_file_path)
        seen_hashes.add(art.sha256)
        consolidated.append(art.model_dump())
        if origin == "pvgis":
            pvgis_count += 1
        else:
            grid_count += 1

    manifest_payload = {
        "phase": "SPEC-02-red-recurso-layout",
        "cadastral_reference_20": cadastral_reference_20,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "total_artifacts": len(consolidated),
        "pvgis_artifacts_count": pvgis_count,
        "grid_artifacts_count": grid_count,
        "artifacts": consolidated,
    }
    _atomic_write_text(manifest_out_path, json.dumps(manifest_payload, ensure_ascii=False, indent=2))
    return manifest_payload


def run_gate2_evaluation(repo_root: Path, force_refresh: bool = False) -> Phase2Summary:
    """Lee de forma no destructiva los JSON previos de Fase 0, 1 y 2, consolida Gate 2 y exporta phase2_summary.json."""
    _ = force_refresh  # Lectura estrictamente no destructiva sin re-descargas ni alteración de JSON previos.

    processed_dir = repo_root / "data" / "processed"
    phase0_path = processed_dir / "phase0_summary.json"
    phase1_path = processed_dir / "phase1_summary.json"
    setbacks_path = processed_dir / "phase2_setbacks_summary.json"
    layout_path = processed_dir / "phase2_layout_comparison.json"
    pvgis_path = processed_dir / "phase2_pvgis_resource.json"
    grid_path = processed_dir / "phase2_grid_evacuation.json"

    for req_path in (phase0_path, phase1_path, setbacks_path, layout_path, pvgis_path, grid_path):
        if not req_path.is_file():
            raise FileNotFoundError(f"Falta artefacto previo requerido para Gate 2: {req_path}")

    phase0 = Phase0Summary.model_validate_json(phase0_path.read_text(encoding="utf-8"))
    phase1 = Phase1Summary.model_validate_json(phase1_path.read_text(encoding="utf-8"))
    setbacks = SetbacksAnalysisResult.model_validate_json(setbacks_path.read_text(encoding="utf-8"))
    layout_comparison = LayoutComparisonResult.model_validate_json(layout_path.read_text(encoding="utf-8"))
    solar_resource = PvgisSolarResourceResult.model_validate_json(pvgis_path.read_text(encoding="utf-8"))
    grid_and_evacuation = GridAndEvacuationResult.model_validate_json(grid_path.read_text(encoding="utf-8"))

    if phase0.parcel.cadastral_reference_20 != phase1.cadastral_reference_20:
        raise ValueError(
            "Inconsistencia de referencia catastral entre phase0_summary.json "
            f"({phase0.parcel.cadastral_reference_20}) y phase1_summary.json ({phase1.cadastral_reference_20})."
        )

    thresholds = _load_gate2_thresholds(repo_root)
    energy_estimates = compute_preliminary_energy_estimates(layout_comparison, solar_resource)
    gate2_assessment = evaluate_gate2_matrix(
        layout_comparison,
        solar_resource,
        grid_and_evacuation,
        inherited_phase1_verdict=phase1.gate1.overall_verdict,
        inherited_phase1_net_free_area_m2=phase1.gate1.net_free_area_after_phase1_m2,
        preliminary_energy_estimates=energy_estimates,
        setbacks=setbacks,
        thresholds=thresholds,
    )

    manifest_rel = "data/raw/phase2/manifest_phase2.json"
    _consolidate_phase2_manifest(
        repo_root=repo_root,
        cadastral_reference_20=phase0.parcel.cadastral_reference_20,
        pvgis_artifacts=solar_resource.raw_artifacts,
        grid_artifacts=grid_and_evacuation.raw_artifacts,
        manifest_out_path=repo_root / manifest_rel,
    )

    phase2_summary = Phase2Summary(
        cadastral_reference_20=phase0.parcel.cadastral_reference_20,
        crs_metric="EPSG:25830",
        parcel_geojson_path=phase0.parcel.processed_geojson_path,
        setbacks=setbacks,
        layout_comparison=layout_comparison,
        solar_resource=solar_resource,
        grid_and_evacuation=grid_and_evacuation,
        preliminary_energy_estimates=energy_estimates,
        gate2=gate2_assessment,
        raw_manifest_path=manifest_rel,
        interactive_map_html_path="reports/maps/02_red_recurso_layout.html",
        didactic_report_md_path="reports/02_informe_fase2.md",
    )

    summary_out_path = processed_dir / "phase2_summary.json"
    _atomic_write_text(summary_out_path, phase2_summary.model_dump_json(indent=2))
    return phase2_summary
