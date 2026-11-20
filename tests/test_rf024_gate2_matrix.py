"""Tests TDD (unitarios deterministas e integración no destructiva) para T2.6: Gate 2 y phase2_summary.json (RF-024)."""

from __future__ import annotations

import json
from pathlib import Path
import shutil
from typing import Any, Dict, List, Optional
from unittest.mock import patch

import pytest

from fv_dani.engineering.gate2_matrix import (
    compute_preliminary_energy_estimates,
    evaluate_gate2_matrix,
    run_gate2_evaluation,
)
from fv_dani.regulatory.ogc_clients import compute_sha256
from fv_dani.schemas import (
    EvacuationCorridorOption,
    Gate2Assessment,
    GateVerdict,
    GridAndEvacuationResult,
    GridAssetSummary,
    GridCapacityStatus,
    LayoutComparisonResult,
    LayoutScenarioResult,
    Phase0Summary,
    Phase1Summary,
    Phase2Summary,
    PvgisHorizonPoint,
    PvgisMonthlyEntry,
    PvgisPvcalcSummary,
    PvgisSolarResourceResult,
    PvgisVariableStats,
    RawLayerArtifact,
    SetbacksAnalysisResult,
    SolsticeShadingAnalysis,
)


REPO_ROOT = Path(__file__).resolve().parents[1]


def _make_raw_artifact(
    layer_key: str,
    raw_file_path: str,
    sha256: str,
    *,
    source_agency: str = "PVGIS_JRC",
    service_type: str = "REST_JSON",
) -> RawLayerArtifact:
    return RawLayerArtifact(
        layer_key=layer_key,
        layer_name=layer_key,
        source_agency=source_agency,
        service_type=service_type,
        endpoint_url="https://example.test/api",
        raw_file_path=raw_file_path,
        sha256=sha256,
        downloaded_at_utc="2026-11-20T09:00:00+00:00",
        http_status=200,
        feature_count=12,
    )


def _make_solstice_shading() -> SolsticeShadingAnalysis:
    return SolsticeShadingAnalysis(
        latitude_deg=39.945692,
        solar_window_start_h=9.0,
        solar_window_end_h=15.0,
        min_solar_altitude_deg=14.0,
        noon_solar_altitude_deg=26.61,
        table_chord_m=4.576,
        tilt_deg=28.0,
        min_pitch_m=10.45,
        max_gcr_no_shading=4.576 / 10.45,
    )


def _make_layout_scenario(
    layout_id: str,
    *,
    power_kwp: float,
    tracker: bool = False,
    dc_ac_ratio: float = 1.20,
) -> LayoutScenarioResult:
    envelope = "B1" if layout_id.startswith("B1") else "B2"
    modules_per_table = 14
    modules_per_string = 14
    if power_kwp > 0.0:
        n_tables = max(1, round((power_kwp * 1000.0) / (580.0 * modules_per_table)))
        n_strings = n_tables
        n_modules = n_strings * modules_per_string
        module_power_wp = (power_kwp * 1000.0) / n_modules
        power_kwac = round(power_kwp / dc_ac_ratio, 4)
        actual_dc_ac = round(power_kwp / power_kwac, 4)
    else:
        n_tables = 0
        n_strings = 0
        n_modules = 0
        module_power_wp = 580.0
        power_kwp = 0.0
        power_kwac = 0.0
        actual_dc_ac = 0.0

    power_mwp = round(power_kwp / 1000.0, 6)
    power_mwac = round(power_kwac / 1000.0, 6)
    usable_m2 = 10000.0
    usable_ha = usable_m2 / 10000.0

    return LayoutScenarioResult(
        layout_id=layout_id,
        envelope_scenario=envelope,
        structure_type="TRACKER_1AX_NS_1V" if tracker else "FIXED_SOUTH_2V",
        crs="EPSG:25830",
        module_model_reference="Utility 580 Wp",
        module_power_wp=module_power_wp,
        modules_per_table=modules_per_table,
        modules_per_string=modules_per_string,
        tilt_deg=0.0 if tracker else 28.0,
        azimuth_deg=180.0,
        tracker_max_tilt_deg=55.0 if tracker else None,
        pitch_m=6.0 if tracker else 10.45,
        gcr=0.38 if tracker else 4.576 / 10.45,
        backtracking_critical_angle_deg=67.67 if tracker else None,
        ct_pad_placed=n_tables > 0,
        ct_pad_area_m2=24.0 if n_tables > 0 else 0.0,
        n_tables=n_tables,
        n_strings=n_strings,
        n_modules=n_modules,
        power_kwp=power_kwp,
        power_mwp=power_mwp,
        power_kwac=power_kwac,
        power_mwac=power_mwac,
        dc_ac_ratio=actual_dc_ac,
        table_footprint_area_m2=float(n_tables * 32.0),
        usable_envelope_area_m2=usable_m2,
        usable_envelope_area_ha=usable_ha,
        power_density_mwp_per_ha=round(power_mwp / usable_ha, 4) if power_mwp > 0.0 else 0.0,
        all_tables_within_envelope=True,
        geojson_path=f"data/processed/phase2_layout_{layout_id.lower()}_epsg25830.geojson",
    )


def _make_layout_comparison(
    *,
    b1_fixed_kwp: float = 600.0,
    b1_tracker_kwp: float = 550.0,
    b2_fixed_kwp: float = 520.0,
    b2_tracker_kwp: float = 505.0,
    recommended_layout_id: str = "B2_FIXED",
) -> LayoutComparisonResult:
    return LayoutComparisonResult(
        solstice_design_shading=_make_solstice_shading(),
        scenarios=[
            _make_layout_scenario("B1_FIXED", power_kwp=b1_fixed_kwp, tracker=False),
            _make_layout_scenario("B1_TRACKER", power_kwp=b1_tracker_kwp, tracker=True),
            _make_layout_scenario("B2_FIXED", power_kwp=b2_fixed_kwp, tracker=False),
            _make_layout_scenario("B2_TRACKER", power_kwp=b2_tracker_kwp, tracker=True),
        ],
        recommended_layout_id=recommended_layout_id,
        recommendation_note=f"Layout recomendado {recommended_layout_id}.",
    )


def _make_pvcalc(
    config_id: str,
    *,
    e_y_kwh_kwp: float,
    mounting_type: str = "fixed",
) -> PvgisPvcalcSummary:
    return PvgisPvcalcSummary(
        config_id=config_id,
        mounting_type=mounting_type,
        radiation_db="PVGIS-SARAH3",
        slope_deg=0.0 if mounting_type == "inclined_axis" else 28.0,
        azimuth_deg=None if mounting_type == "inclined_axis" else 0.0,
        e_y_kwh_kwp=e_y_kwh_kwp,
        h_i_y_kwh_m2=2000.0,
        sd_y_kwh_kwp=55.0,
        loss_aoi_pct=-2.5,
        loss_spectral_pct=0.6,
        loss_temp_irrad_pct=-7.1,
        loss_total_pct=-21.5,
        monthly=[
            PvgisMonthlyEntry(month=m, e_m_kwh_kwp=e_y_kwh_kwp / 12.0, h_i_m_kwh_m2=165.0, sd_m_kwh_kwp=8.0)
            for m in range(1, 13)
        ],
    )


def _make_var_stats(variable_name: str, std_pct: float) -> PvgisVariableStats:
    return PvgisVariableStats(
        variable_name=variable_name,
        years_count=19,
        start_year=2005,
        end_year=2023,
        mean_kwh_m2_yr=1900.0,
        std_kwh_m2_yr=1900.0 * (std_pct / 100.0),
        std_pct=std_pct,
        min_kwh_m2_yr=1750.0,
        max_kwh_m2_yr=2050.0,
    )


def _make_solar_resource(
    *,
    fixed_ey: float = 1582.93,
    tracker_ey: float = 1919.42,
    gii_design_std_pct: float = 3.54,
    gii_opt_std_pct: float = 3.68,
    artifacts: Optional[List[RawLayerArtifact]] = None,
) -> PvgisSolarResourceResult:
    default_artifacts = [
        _make_raw_artifact(f"pvgis_{i}", f"data/raw/phase2/pvgis/pvgis_{i}.json", f"{i:064x}")
        for i in range(1, 7)
    ]
    return PvgisSolarResourceResult(
        latitude_deg=39.945692,
        longitude_deg=-0.68103,
        elevation_pvgis_m=915.0,
        radiation_db="PVGIS-SARAH3",
        fixed_optimal=_make_pvcalc("fixed_optimal", e_y_kwh_kwp=fixed_ey + 20.0),
        fixed_design=_make_pvcalc("fixed_design", e_y_kwh_kwp=fixed_ey),
        tracker_1axis=_make_pvcalc("tracker_1axis", e_y_kwh_kwp=tracker_ey, mounting_type="inclined_axis"),
        mrcalc_ghi=_make_var_stats("GHI", 2.99),
        mrcalc_gii_opt=_make_var_stats("GII_opt", gii_opt_std_pct),
        mrcalc_gii_design=_make_var_stats("GII_design", gii_design_std_pct),
        mrcalc_dni=_make_var_stats("DNI", 5.32),
        horizon_points_count=49,
        horizon_max_deg=5.0,
        horizon_mean_deg=2.3,
        horizon_profile=[PvgisHorizonPoint(azimuth_deg=0.0, horizon_height_deg=1.0)],
        tmy_hours_count=8760,
        tmy_file_path="data/raw/phase2/pvgis/pvgis_tmy_8760h.json",
        raw_artifacts=artifacts if artifacts is not None else default_artifacts,
    )


def _make_grid_result(
    *,
    mt_dist_m: Optional[float] = 800.0,
    sub_dist_m: Optional[float] = 3500.0,
    at_dist_m: Optional[float] = None,
    mt_corridor_len_m: Optional[float] = 800.0,
    at_corridor_len_m: Optional[float] = 3500.0,
    crossed_layers: Optional[List[str]] = None,
    exceeds_2km: bool = False,
    crosses_benabal: bool = False,
    crosses_rn2000: bool = False,
    crosses_forest: bool = False,
    capacity_status: GridCapacityStatus = GridCapacityStatus.VERIFICADA_ARCHIVO_LOCAL,
    available_capacity_mw: Optional[float] = 1.0,
    artifacts: Optional[List[RawLayerArtifact]] = None,
) -> GridAndEvacuationResult:
    mt_asset = (
        GridAssetSummary(
            source="OSM",
            asset_category="line_mt",
            stage_or_tag="power=minor_line",
            name="Línea MT 20 kV",
            voltage_kv=20.0,
            distance_m=mt_dist_m,
        )
        if mt_dist_m is not None
        else None
    )
    sub_asset = (
        GridAssetSummary(
            source="OSM",
            asset_category="substation",
            stage_or_tag="power=substation",
            name="ST Referencia",
            voltage_kv=66.0,
            distance_m=sub_dist_m,
        )
        if sub_dist_m is not None
        else None
    )
    at_asset = (
        GridAssetSummary(
            source="OSM",
            asset_category="line_at",
            stage_or_tag="power=line",
            name="Línea AT 220 kV",
            voltage_kv=220.0,
            distance_m=at_dist_m,
        )
        if at_dist_m is not None
        else None
    )
    mt_opt = (
        EvacuationCorridorOption(
            option_id="MT_DISTRIBUTION",
            target_description="Línea MT 20 kV",
            target_voltage_kv=20.0,
            line_length_m=mt_corridor_len_m,
            corridor_buffer_m=5.0,
            corridor_area_m2=mt_corridor_len_m * 10.0,
            exceeds_phase1_2km_buffer=exceeds_2km,
            crossed_phase1_layers=crossed_layers or [],
            crosses_canada_de_benabal_band=crosses_benabal,
            crosses_rn2000=crosses_rn2000,
            crosses_forest_ivm_or_mfe=crosses_forest,
            required_crossing_permits=["Permiso"] if crossed_layers else [],
        )
        if mt_corridor_len_m is not None
        else None
    )
    at_opt = (
        EvacuationCorridorOption(
            option_id="AT_SUBSTATION",
            target_description="Subestación AT",
            target_voltage_kv=66.0,
            line_length_m=at_corridor_len_m,
            corridor_buffer_m=5.0,
            corridor_area_m2=at_corridor_len_m * 10.0,
            exceeds_phase1_2km_buffer=at_corridor_len_m > 2000.0,
            crossed_phase1_layers=crossed_layers or [],
            crosses_canada_de_benabal_band=crosses_benabal,
            crosses_rn2000=crosses_rn2000,
            crosses_forest_ivm_or_mfe=crosses_forest,
            required_crossing_permits=["Permiso"] if crossed_layers else [],
        )
        if at_corridor_len_m is not None
        else None
    )
    return GridAndEvacuationResult(
        crs="EPSG:25830",
        osm_search_radius_m=15000.0,
        gva_search_radius_m=20000.0,
        osm_substations_count=1 if sub_asset else 0,
        osm_at_lines_count=1 if at_asset else 0,
        osm_mt_lines_cables_count=1 if mt_asset else 0,
        gva_fv_counts_by_stage={},
        nearest_osm_substation=sub_asset,
        nearest_osm_at_line=at_asset,
        nearest_osm_mt_line=mt_asset,
        capacity_status=capacity_status,
        available_capacity_mw=available_capacity_mw,
        capacity_note="Capacidad sintética para test.",
        evacuation_mt_option=mt_opt,
        evacuation_at_option=at_opt,
        grid_infra_geojson_path="data/processed/phase2_grid_infra_epsg25830.geojson",
        gva_fv_geojson_path="data/processed/phase2_gva_fv_epsg25830.geojson",
        evacuation_corridor_geojson_path="data/processed/phase2_evacuation_corridor_epsg25830.geojson",
        raw_artifacts=artifacts or [],
    )


# ---------------------------------------------------------------------------
# 1. Tests unitarios deterministas (100 % sin red)
# ---------------------------------------------------------------------------


@pytest.mark.rf("RF-024")
def test_compute_preliminary_energy_estimates_fixed_vs_tracker_and_zero_kwp() -> None:
    """Verifica fórmulas exactas para FIXED, TRACKER y manejo seguro de layout 0 kWp."""
    layout_cmp = _make_layout_comparison(
        b1_fixed_kwp=251.72,
        b1_tracker_kwp=251.72,
        b2_fixed_kwp=203.0,
        b2_tracker_kwp=0.0,
        recommended_layout_id="B2_FIXED",
    )
    solar = _make_solar_resource(
        fixed_ey=1582.93,
        tracker_ey=1919.42,
        gii_design_std_pct=3.54,
        gii_opt_std_pct=3.68,
    )

    estimates = compute_preliminary_energy_estimates(layout_cmp, solar)
    assert len(estimates) == 4
    by_id = {e.layout_id: e for e in estimates}

    # FIXED usa fixed_design.e_y_kwh_kwp y mrcalc_gii_design.std_pct
    b1_fix = by_id["B1_FIXED"]
    assert b1_fix.specific_yield_kwh_kwp_yr == pytest.approx(1582.93)
    assert b1_fix.interannual_sigma_pct == pytest.approx(3.54)
    assert b1_fix.annual_energy_mwh_yr == pytest.approx((251.72 * 1582.93) / 1000.0)
    assert b1_fix.capacity_factor_pct == pytest.approx(((b1_fix.annual_energy_mwh_yr * 1000.0) / (251.72 * 8760.0)) * 100.0)

    # TRACKER usa tracker_1axis.e_y_kwh_kwp y mrcalc_gii_opt.std_pct
    b1_trk = by_id["B1_TRACKER"]
    assert b1_trk.specific_yield_kwh_kwp_yr == pytest.approx(1919.42)
    assert b1_trk.interannual_sigma_pct == pytest.approx(3.68)
    assert b1_trk.annual_energy_mwh_yr == pytest.approx((251.72 * 1919.42) / 1000.0)
    assert b1_trk.capacity_factor_pct == pytest.approx(((b1_trk.annual_energy_mwh_yr * 1000.0) / (251.72 * 8760.0)) * 100.0)

    # 0 kWp no provoca ZeroDivisionError y devuelve 0.0 MWh/año y 0.0 % capacity factor
    b2_trk = by_id["B2_TRACKER"]
    assert b2_trk.power_kwp == 0.0
    assert b2_trk.annual_energy_mwh_yr == 0.0
    assert b2_trk.capacity_factor_pct == 0.0
    assert b2_trk.specific_yield_kwh_kwp_yr == pytest.approx(1919.42)
    assert b2_trk.interannual_sigma_pct == pytest.approx(3.68)


@pytest.mark.rf("RF-024")
def test_evaluate_gate2_matrix_all_go_and_phase1_inheritance_separation() -> None:
    """Verifica escenario GO completo y separación estricta entre dictamen Fase 1 y Fase 2."""
    layout_cmp = _make_layout_comparison(
        b1_fixed_kwp=600.0,
        b1_tracker_kwp=560.0,
        b2_fixed_kwp=520.0,
        b2_tracker_kwp=510.0,
        recommended_layout_id="B2_FIXED",
    )
    solar = _make_solar_resource(fixed_ey=1582.93, tracker_ey=1919.42)
    grid = _make_grid_result(
        mt_dist_m=800.0,
        sub_dist_m=3500.0,
        mt_corridor_len_m=800.0,
        crossed_layers=[],
        exceeds_2km=False,
        capacity_status=GridCapacityStatus.VERIFICADA_ARCHIVO_LOCAL,
        available_capacity_mw=1.0,
    )

    # 1. Fase 1 GO + 5 criterios técnicos GO -> overall GO
    g2_go = evaluate_gate2_matrix(
        layout_cmp,
        solar,
        grid,
        inherited_phase1_verdict=GateVerdict.GO,
        inherited_phase1_net_free_area_m2=6500.0,
    )
    assert isinstance(g2_go, Gate2Assessment)
    assert len(g2_go.criteria) == 5
    assert all(c.verdict == GateVerdict.GO for c in g2_go.criteria)
    assert g2_go.inherited_phase1_verdict == GateVerdict.GO
    assert g2_go.technical_phase2_verdict == GateVerdict.GO
    assert g2_go.overall_verdict == GateVerdict.GO
    assert g2_go.recommended_technical_option == "B2_FIXED"

    # 2. Fase 1 NO_GO + 5 criterios técnicos GO -> technical GO pero overall NO_GO
    g2_inherited_nogo = evaluate_gate2_matrix(
        layout_cmp,
        solar,
        grid,
        inherited_phase1_verdict=GateVerdict.NO_GO,
        inherited_phase1_net_free_area_m2=0.0,
    )
    assert g2_inherited_nogo.inherited_phase1_verdict == GateVerdict.NO_GO
    assert g2_inherited_nogo.inherited_phase1_net_free_area_m2 == 0.0
    assert g2_inherited_nogo.technical_phase2_verdict == GateVerdict.GO
    assert g2_inherited_nogo.overall_verdict == GateVerdict.NO_GO


@pytest.mark.rf("RF-024")
def test_evaluate_gate2_matrix_condicionado_variants_including_at_line_only() -> None:
    """Verifica casos CONDICIONADO de los 5 criterios, incluida línea AT sola <= 5000 m."""
    # Caso A: escala < 500 kWp, E_y en [1300, 1500), MT en (1000, 5000], corredor con cruzamiento, portal requerido
    layout_cmp = _make_layout_comparison(
        b1_fixed_kwp=250.0,
        b1_tracker_kwp=240.0,
        b2_fixed_kwp=200.0,
        b2_tracker_kwp=210.0,
        recommended_layout_id="B2_TRACKER",
    )
    solar = _make_solar_resource(fixed_ey=1350.0, tracker_ey=1450.0)
    grid = _make_grid_result(
        mt_dist_m=3000.0,
        sub_dist_m=4700.0,
        mt_corridor_len_m=3000.0,
        crossed_layers=["Cañada de Benabal"],
        exceeds_2km=True,
        crosses_benabal=True,
        capacity_status=GridCapacityStatus.CONSULTA_PORTAL_REQUERIDA,
        available_capacity_mw=None,
    )

    g2_cond = evaluate_gate2_matrix(
        layout_cmp,
        solar,
        grid,
        inherited_phase1_verdict=GateVerdict.NO_GO,
        inherited_phase1_net_free_area_m2=0.0,
    )
    assert all(c.verdict == GateVerdict.CONDICIONADO for c in g2_cond.criteria)
    assert g2_cond.technical_phase2_verdict == GateVerdict.CONDICIONADO
    assert g2_cond.overall_verdict == GateVerdict.NO_GO

    # Caso B: línea AT sola <= 5000 m (incluso <= 1000 m) sin línea MT ni subestación -> Criterio 3 CONDICIONADO
    grid_at_only = _make_grid_result(
        mt_dist_m=None,
        sub_dist_m=None,
        at_dist_m=800.0,
        mt_corridor_len_m=None,
        at_corridor_len_m=1800.0,
        crossed_layers=[],
        exceeds_2km=False,
        capacity_status=GridCapacityStatus.VERIFICADA_ARCHIVO_LOCAL,
        available_capacity_mw=2.0,
    )
    g2_at = evaluate_gate2_matrix(
        _make_layout_comparison(),
        _make_solar_resource(),
        grid_at_only,
        inherited_phase1_verdict=GateVerdict.GO,
        inherited_phase1_net_free_area_m2=6000.0,
    )
    assert g2_at.criteria[2].verdict == GateVerdict.CONDICIONADO
    assert "subestaci" in g2_at.criteria[2].justification.lower()
    assert g2_at.technical_phase2_verdict == GateVerdict.CONDICIONADO
    assert g2_at.overall_verdict == GateVerdict.CONDICIONADO


@pytest.mark.rf("RF-024")
def test_evaluate_gate2_matrix_nogo_edge_cases() -> None:
    """Verifica todos los disparadores NO_GO: 0 kWp, E_y < 1300, sin red, corredor > 15 km y capacidad insuficiente."""
    # 1. Todos los layouts con 0 kWp -> Criterio 1 NO_GO, Criterio 2 recurre a fixed_design sin crash
    layout_zero = _make_layout_comparison(
        b1_fixed_kwp=0.0,
        b1_tracker_kwp=0.0,
        b2_fixed_kwp=0.0,
        b2_tracker_kwp=0.0,
        recommended_layout_id="B1_FIXED",
    )
    g2_zero = evaluate_gate2_matrix(
        layout_zero,
        _make_solar_resource(fixed_ey=1550.0, tracker_ey=1800.0),
        _make_grid_result(),
        inherited_phase1_verdict=GateVerdict.GO,
        inherited_phase1_net_free_area_m2=5000.0,
    )
    assert g2_zero.criteria[0].verdict == GateVerdict.NO_GO
    assert g2_zero.criteria[1].verdict == GateVerdict.GO
    assert g2_zero.technical_phase2_verdict == GateVerdict.NO_GO
    assert g2_zero.overall_verdict == GateVerdict.NO_GO

    # 2. Recurso solar < 1300 kWh/kWp -> Criterio 2 NO_GO
    g2_low_rad = evaluate_gate2_matrix(
        _make_layout_comparison(),
        _make_solar_resource(fixed_ey=1250.0, tracker_ey=1400.0),
        _make_grid_result(),
        inherited_phase1_verdict=GateVerdict.GO,
        inherited_phase1_net_free_area_m2=5000.0,
    )
    assert g2_low_rad.criteria[1].verdict == GateVerdict.NO_GO
    assert g2_low_rad.technical_phase2_verdict == GateVerdict.NO_GO

    # 3. Sin infraestructura viable en 15 km (o AT > 5000 m sola) y corredor > 15000 m -> Criterios 3 y 4 NO_GO
    grid_far = _make_grid_result(
        mt_dist_m=None,
        sub_dist_m=None,
        at_dist_m=8000.0,
        mt_corridor_len_m=15500.0,
        at_corridor_len_m=None,
        exceeds_2km=True,
        capacity_status=GridCapacityStatus.VERIFICADA_ARCHIVO_LOCAL,
        available_capacity_mw=2.0,
    )
    g2_far = evaluate_gate2_matrix(
        _make_layout_comparison(),
        _make_solar_resource(),
        grid_far,
        inherited_phase1_verdict=GateVerdict.GO,
        inherited_phase1_net_free_area_m2=5000.0,
    )
    assert g2_far.criteria[2].verdict == GateVerdict.NO_GO
    assert g2_far.criteria[3].verdict == GateVerdict.NO_GO
    assert g2_far.technical_phase2_verdict == GateVerdict.NO_GO

    # 4. Capacidad local verificada insuficiente (< required_mwac) -> Criterio 5 NO_GO
    grid_low_cap = _make_grid_result(
        capacity_status=GridCapacityStatus.VERIFICADA_ARCHIVO_LOCAL,
        available_capacity_mw=0.10,
    )
    g2_low_cap = evaluate_gate2_matrix(
        _make_layout_comparison(b2_fixed_kwp=520.0, recommended_layout_id="B2_FIXED"),
        _make_solar_resource(),
        grid_low_cap,
        inherited_phase1_verdict=GateVerdict.GO,
        inherited_phase1_net_free_area_m2=5000.0,
    )
    assert g2_low_cap.criteria[4].verdict == GateVerdict.NO_GO
    assert g2_low_cap.technical_phase2_verdict == GateVerdict.NO_GO
    assert g2_low_cap.overall_verdict == GateVerdict.NO_GO


@pytest.mark.rf("RF-024")
def test_run_gate2_evaluation_tmp_repo_non_destructive_and_manifest_dedup(tmp_path: Path) -> None:
    """Verifica ejecución offline no destructiva en tmp_path y consolidación sin hashes ni rutas duplicadas."""
    processed_dir = tmp_path / "data" / "processed"
    raw_pvgis_dir = tmp_path / "data" / "raw" / "phase2" / "pvgis"
    raw_osm_dir = tmp_path / "data" / "raw" / "phase2" / "osm"
    processed_dir.mkdir(parents=True)
    raw_pvgis_dir.mkdir(parents=True)
    raw_osm_dir.mkdir(parents=True)

    # Copia phase0_summary.json, phase1_summary.json y phase2_setbacks_summary.json reales como base sintética
    for name in ("phase0_summary.json", "phase1_summary.json", "phase2_setbacks_summary.json"):
        shutil.copy2(REPO_ROOT / "data" / "processed" / name, processed_dir / name)

    # Crea ficheros brutos distintos y añade duplicados intencionados de ruta y de hash
    pvgis_artifacts: List[RawLayerArtifact] = []
    for idx in range(1, 7):
        rel = f"data/raw/phase2/pvgis/pvgis_{idx}.json"
        abs_p = tmp_path / rel
        abs_p.write_text(json.dumps({"pvgis_idx": idx}), encoding="utf-8")
        pvgis_artifacts.append(_make_raw_artifact(f"pvgis_{idx}", rel, compute_sha256(abs_p)))

    osm_tile_rel = "data/raw/phase2/osm/osm_tile_r0_c0.json"
    osm_tile_abs = tmp_path / osm_tile_rel
    osm_tile_abs.write_text('{"elements": [{"id": 1}]}', encoding="utf-8")
    osm_sha = compute_sha256(osm_tile_abs)

    # Copia con distinto path pero mismo contenido (mismo SHA-256) para probar deduplicación por hash
    osm_dup_hash_rel = "data/raw/phase2/osm/osm_tile_dup_hash.json"
    (tmp_path / osm_dup_hash_rel).write_text('{"elements": [{"id": 1}]}', encoding="utf-8")

    grid_artifacts = [
        _make_raw_artifact("osm_tile_r0_c0", osm_tile_rel, osm_sha, source_agency="OSM", service_type="OSM_MAP_JSON"),
        _make_raw_artifact("osm_tile_r0_c0_dup_path", osm_tile_rel, osm_sha, source_agency="OSM", service_type="OSM_MAP_JSON"),
        _make_raw_artifact("osm_tile_dup_hash", osm_dup_hash_rel, osm_sha, source_agency="OSM", service_type="OSM_MAP_JSON"),
    ]

    layout_cmp = _make_layout_comparison(
        b1_fixed_kwp=251.72,
        b1_tracker_kwp=251.72,
        b2_fixed_kwp=203.0,
        b2_tracker_kwp=211.12,
        recommended_layout_id="B2_TRACKER",
    )
    solar_res = _make_solar_resource(artifacts=pvgis_artifacts)
    grid_res = _make_grid_result(
        mt_dist_m=3004.0,
        sub_dist_m=4708.0,
        mt_corridor_len_m=3004.0,
        crossed_layers=["ms:IVM.Montes"],
        exceeds_2km=True,
        crosses_forest=True,
        capacity_status=GridCapacityStatus.CONSULTA_PORTAL_REQUERIDA,
        available_capacity_mw=None,
        artifacts=grid_artifacts,
    )

    (processed_dir / "phase2_layout_comparison.json").write_text(layout_cmp.model_dump_json(indent=2), encoding="utf-8")
    (processed_dir / "phase2_pvgis_resource.json").write_text(solar_res.model_dump_json(indent=2), encoding="utf-8")
    (processed_dir / "phase2_grid_evacuation.json").write_text(grid_res.model_dump_json(indent=2), encoding="utf-8")

    upstream_files = [
        processed_dir / "phase0_summary.json",
        processed_dir / "phase1_summary.json",
        processed_dir / "phase2_setbacks_summary.json",
        processed_dir / "phase2_layout_comparison.json",
        processed_dir / "phase2_pvgis_resource.json",
        processed_dir / "phase2_grid_evacuation.json",
    ]
    hashes_before = {p: compute_sha256(p) for p in upstream_files}

    with patch("requests.get", side_effect=AssertionError("Prohibido llamar a red en Gate 2")), patch(
        "requests.post", side_effect=AssertionError("Prohibido llamar a red en Gate 2")
    ):
        summary = run_gate2_evaluation(tmp_path, force_refresh=False)

    # 1. Cero modificaciones en artefactos previos
    for p, digest in hashes_before.items():
        assert compute_sha256(p) == digest

    # 2. Manifiesto consolidado sin rutas ni hashes duplicados (6 PVGIS + 1 OSM único = 7)
    manifest_path = tmp_path / "data" / "raw" / "phase2" / "manifest_phase2.json"
    assert manifest_path.is_file()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert manifest["total_artifacts"] == len(manifest["artifacts"]) == 7
    manifest_paths = [a["raw_file_path"] for a in manifest["artifacts"]]
    manifest_hashes = [a["sha256"] for a in manifest["artifacts"]]
    assert len(manifest_paths) == len(set(manifest_paths))
    assert len(manifest_hashes) == len(set(manifest_hashes))

    # 3. Contrato Phase2Summary validado
    summary_path = processed_dir / "phase2_summary.json"
    assert summary_path.is_file()
    loaded = Phase2Summary.model_validate_json(summary_path.read_text(encoding="utf-8"))
    assert loaded.gate2.inherited_phase1_verdict == GateVerdict.NO_GO
    assert loaded.gate2.inherited_phase1_net_free_area_m2 == 0.0
    assert loaded.gate2.technical_phase2_verdict == GateVerdict.CONDICIONADO
    assert loaded.gate2.overall_verdict == GateVerdict.NO_GO
    assert summary.raw_manifest_path == "data/raw/phase2/manifest_phase2.json"

    # 4. Integridad SHA-256: alteración de archivo bruto dispara ValueError
    osm_tile_abs.write_text('{"elements": ["tampered"]}', encoding="utf-8")
    with pytest.raises(ValueError, match="SHA-256"):
        run_gate2_evaluation(tmp_path, force_refresh=False)

    # 5. Archivo previo faltante dispara FileNotFoundError
    (processed_dir / "phase2_pvgis_resource.json").unlink()
    with pytest.raises(FileNotFoundError):
        run_gate2_evaluation(tmp_path, force_refresh=False)


# ---------------------------------------------------------------------------
# 2. Integración real no destructiva sobre el repositorio
# ---------------------------------------------------------------------------


@pytest.mark.rf("RF-024")
def test_run_gate2_evaluation_real_parcel_non_destructive_integration() -> None:
    """Genera manifest_phase2.json y phase2_summary.json reales sin alterar Fases 0, 1 ni T2.2-T2.5."""
    processed = REPO_ROOT / "data" / "processed"
    upstream_files = [
        processed / "phase0_summary.json",
        processed / "phase1_summary.json",
        processed / "phase2_setbacks_summary.json",
        processed / "phase2_layout_comparison.json",
        processed / "phase2_pvgis_resource.json",
        processed / "phase2_grid_evacuation.json",
    ]
    hashes_before = {p: compute_sha256(p) for p in upstream_files}

    with patch("requests.get", side_effect=AssertionError("Prohibido llamar a red en Gate 2")), patch(
        "requests.post", side_effect=AssertionError("Prohibido llamar a red en Gate 2")
    ):
        summary = run_gate2_evaluation(REPO_ROOT, force_refresh=False)

    # 1. Lectura 100 % no destructiva
    for p, digest in hashes_before.items():
        assert compute_sha256(p) == digest, f"Archivo previo modificado indebidamente: {p}"

    # 2. Validación estricta de Phase2Summary en disco
    summary_path = processed / "phase2_summary.json"
    assert summary_path.is_file()
    loaded = Phase2Summary.model_validate_json(summary_path.read_text(encoding="utf-8"))

    assert loaded.phase == "SPEC-02-red-recurso-layout"
    assert loaded.cadastral_reference_20 == "12114A002001050000QP"
    assert loaded.crs_metric == "EPSG:25830"
    assert loaded.parcel_geojson_path == "data/processed/parcel_12114A002001050000QP_epsg25830.geojson"
    assert loaded.raw_manifest_path == "data/raw/phase2/manifest_phase2.json"
    assert loaded.interactive_map_html_path == "reports/maps/02_red_recurso_layout.html"
    assert loaded.didactic_report_md_path == "reports/02_informe_fase2.md"

    # 3. Separación estricta de veredictos Gate 2 sobre Torás
    assert loaded.gate2.inherited_phase1_verdict == GateVerdict.NO_GO
    assert loaded.gate2.inherited_phase1_net_free_area_m2 == 0.0
    assert loaded.gate2.technical_phase2_verdict == GateVerdict.CONDICIONADO
    assert loaded.gate2.overall_verdict == GateVerdict.NO_GO
    assert len(loaded.gate2.criteria) == 5
    assert loaded.gate2.recommended_technical_option == "B2_TRACKER"
    assert len(loaded.preliminary_energy_estimates) == 4
    assert summary.gate2.overall_verdict == GateVerdict.NO_GO

    # Criterio 2 (PVGIS) es GO (1919.42 kWh/kWp/año) y Criterio 5 (Capacidad i-DE/REE) es CONDICIONADO
    assert loaded.gate2.criteria[1].verdict == GateVerdict.GO
    assert loaded.gate2.criteria[4].verdict == GateVerdict.CONDICIONADO
    assert loaded.grid_and_evacuation.capacity_status == GridCapacityStatus.CONSULTA_PORTAL_REQUERIDA
    assert loaded.grid_and_evacuation.available_capacity_mw is None

    # 4. Manifiesto SHA-256 consolidado (72 artefactos únicos: 6 PVGIS + 66 Grid)
    manifest_path = REPO_ROOT / loaded.raw_manifest_path
    assert manifest_path.is_file()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert manifest["total_artifacts"] == len(manifest["artifacts"]) == 72
    paths = [art["raw_file_path"] for art in manifest["artifacts"]]
    hashes = [art["sha256"] for art in manifest["artifacts"]]
    assert len(paths) == len(set(paths))
    assert len(hashes) == len(set(hashes))
    for art in manifest["artifacts"]:
        raw_p = REPO_ROOT / art["raw_file_path"]
        assert raw_p.is_file(), f"Falta archivo bruto en disco: {raw_p}"
        assert compute_sha256(raw_p) == art["sha256"]
