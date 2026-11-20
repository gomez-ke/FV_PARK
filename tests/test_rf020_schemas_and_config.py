"""Tests unitarios TDD (sin red) para T2.1: Contratos Pydantic Fase 2, YAML retrocompatible e inicialización de engineering."""

from __future__ import annotations

import ast
from pathlib import Path
from typing import Any, List, Optional

import pytest
import yaml
from pydantic import ValidationError

import fv_dani.engineering as engineering_pkg
from fv_dani.schemas import (
    EvacuationCorridorOption,
    Gate2Assessment,
    Gate2CriterionEvaluation,
    GateVerdict,
    GridAndEvacuationResult,
    GridAssetSummary,
    GridCapacityStatus,
    LayoutComparisonResult,
    LayoutScenarioResult,
    Phase2Summary,
    PreliminaryEnergyEstimate,
    PvgisHorizonPoint,
    PvgisMonthlyEntry,
    PvgisPvcalcSummary,
    PvgisSolarResourceResult,
    PvgisVariableStats,
    RawLayerArtifact,
    ScenarioEnvelopeMetrics,
    SetbacksAnalysisResult,
    SolsticeShadingAnalysis,
    audit_harness,
)


REPO_ROOT = Path(__file__).resolve().parent.parent


def _make_raw_artifact(layer_key: str = "pvgis_pvcalc_fixed_design") -> RawLayerArtifact:
    return RawLayerArtifact(
        layer_key=layer_key,
        layer_name=layer_key,
        source_agency="PVGIS_JRC",
        service_type="REST_JSON",
        endpoint_url="https://re.jrc.ec.europa.eu/api/v5_3/PVcalc",
        raw_file_path=f"data/raw/phase2/pvgis/{layer_key}.json",
        sha256="b" * 64,
        downloaded_at_utc="2026-11-20T09:00:00+00:00",
        http_status=200,
        feature_count=12,
    )


def _make_envelope(scenario_id: str = "B1", *, is_empty: bool = False) -> ScenarioEnvelopeMetrics:
    net_m2 = 0.0 if is_empty else 3200.0
    return ScenarioEnvelopeMetrics(
        scenario_id=scenario_id,
        scenario_name=f"Escenario {scenario_id}",
        crs="EPSG:25830",
        parcel_gross_area_m2=6854.64,
        boundary_setback_m=5.0,
        road_setback_m=10.0,
        boundary_excluded_area_m2=2800.0,
        road_excluded_area_m2=854.64 if not is_empty else 4054.64,
        mfe_forest_excluded_area_m2=500.0 if scenario_id == "B2" else 0.0,
        net_area_m2=net_m2,
        net_area_ha=net_m2 / 10000.0,
        net_area_pct_of_parcel=(net_m2 / 6854.64) * 100.0,
        polygon_count=0 if is_empty else 1,
        is_empty=is_empty,
        geojson_path=f"data/processed/phase2_net_{scenario_id.lower()}_epsg25830.geojson",
    )


def _make_solstice_shading() -> SolsticeShadingAnalysis:
    return SolsticeShadingAnalysis(
        latitude_deg=39.945692,
        solar_window_start_h=9.0,
        solar_window_end_h=15.0,
        min_solar_altitude_deg=14.1,
        noon_solar_altitude_deg=26.61,
        table_chord_m=4.576,
        tilt_deg=28.0,
        min_pitch_m=9.5,
        max_gcr_no_shading=4.576 / 9.5,
    )


def _make_layout_scenario(
    layout_id: str = "B1_FIXED",
    *,
    n_tables: int = 8,
    n_strings: int = 8,
    modules_per_string: int = 14,
    module_power_wp: float = 580.0,
    dc_ac_ratio: float = 1.20,
    tracker: bool = False,
    overrides: Optional[dict[str, Any]] = None,
) -> LayoutScenarioResult:
    n_modules = n_strings * modules_per_string
    power_kwp = round((n_modules * module_power_wp) / 1000.0, 4)
    power_mwp = round(power_kwp / 1000.0, 6)
    power_kwac = round(power_kwp / dc_ac_ratio, 4) if n_modules > 0 else 0.0
    power_mwac = round(power_kwac / 1000.0, 6)
    actual_dc_ac = round(power_kwp / power_kwac, 4) if power_kwac > 0.0 else 0.0
    envelope = "B1" if layout_id.startswith("B1") else "B2"
    usable_m2 = 3000.0
    usable_ha = usable_m2 / 10000.0

    payload: dict[str, Any] = {
        "layout_id": layout_id,
        "envelope_scenario": envelope,
        "structure_type": "TRACKER_1AX_NS_1V" if tracker else "FIXED_SOUTH_2V",
        "crs": "EPSG:25830",
        "module_model_reference": "Utility 580 Wp (144 half-cell, 2.278 x 1.134 m)",
        "module_power_wp": module_power_wp,
        "modules_per_table": 14,
        "modules_per_string": modules_per_string,
        "tilt_deg": 0.0 if tracker else 28.0,
        "azimuth_deg": 180.0,
        "tracker_max_tilt_deg": 55.0 if tracker else None,
        "pitch_m": 6.0 if tracker else 9.5,
        "gcr": 0.38 if tracker else 4.576 / 9.5,
        "backtracking_critical_angle_deg": 67.67 if tracker else None,
        "ct_pad_placed": n_tables > 0,
        "ct_pad_area_m2": 24.0 if n_tables > 0 else 0.0,
        "n_tables": n_tables,
        "n_strings": n_strings,
        "n_modules": n_modules,
        "power_kwp": power_kwp,
        "power_mwp": power_mwp,
        "power_kwac": power_kwac,
        "power_mwac": power_mwac,
        "dc_ac_ratio": actual_dc_ac,
        "table_footprint_area_m2": float(n_tables * 30.0),
        "usable_envelope_area_m2": usable_m2,
        "usable_envelope_area_ha": usable_ha,
        "power_density_mwp_per_ha": power_mwp / usable_ha if usable_ha > 0 else 0.0,
        "all_tables_within_envelope": True,
        "geojson_path": f"data/processed/phase2_layout_{layout_id.lower()}_epsg25830.geojson",
    }
    if overrides:
        payload.update(overrides)
    return LayoutScenarioResult(**payload)


def _make_pvcalc_summary(
    config_id: str = "fixed_design",
    *,
    mounting_type: str = "fixed",
    slope_deg: float = 28.0,
    azimuth_deg: Optional[float] = 0.0,
    loss_spectral_pct: Optional[float] = 1.1,
    n_months: int = 12,
) -> PvgisPvcalcSummary:
    monthly = [
        PvgisMonthlyEntry(month=m, e_m_kwh_kwp=130.0, h_i_m_kwh_m2=160.0, sd_m_kwh_kwp=8.0)
        for m in range(1, n_months + 1)
    ]
    return PvgisPvcalcSummary(
        config_id=config_id,
        mounting_type=mounting_type,
        radiation_db="PVGIS-SARAH3",
        slope_deg=slope_deg,
        azimuth_deg=azimuth_deg,
        e_y_kwh_kwp=1620.0,
        h_i_y_kwh_m2=1980.0,
        sd_y_kwh_kwp=45.0,
        loss_aoi_pct=-2.5,
        loss_spectral_pct=loss_spectral_pct,
        loss_temp_irrad_pct=-5.4,
        loss_total_pct=-18.5,
        monthly=monthly,
    )


def _make_var_stats(variable_name: str) -> PvgisVariableStats:
    return PvgisVariableStats(
        variable_name=variable_name,
        years_count=19,
        start_year=2005,
        end_year=2023,
        mean_kwh_m2_yr=1800.0,
        std_kwh_m2_yr=65.0,
        std_pct=3.61,
        min_kwh_m2_yr=1690.0,
        max_kwh_m2_yr=1920.0,
    )


def _make_pvgis_resource(*, tmy_hours_count: int = 8760, n_artifacts: int = 6) -> PvgisSolarResourceResult:
    return PvgisSolarResourceResult(
        latitude_deg=39.945692,
        longitude_deg=-0.68103,
        elevation_pvgis_m=917.0,
        radiation_db="PVGIS-SARAH3",
        fixed_optimal=_make_pvcalc_summary("fixed_optimal", slope_deg=36.0, azimuth_deg=0.0),
        fixed_design=_make_pvcalc_summary("fixed_design", slope_deg=28.0, azimuth_deg=0.0),
        tracker_1axis=_make_pvcalc_summary(
            "tracker_1axis",
            mounting_type="inclined_axis",
            slope_deg=0.0,
            azimuth_deg=None,
            loss_spectral_pct=None,
        ),
        mrcalc_ghi=_make_var_stats("GHI"),
        mrcalc_gii_opt=_make_var_stats("GII_opt"),
        mrcalc_gii_design=_make_var_stats("GII_design"),
        mrcalc_dni=_make_var_stats("DNI"),
        horizon_points_count=48,
        horizon_max_deg=12.5,
        horizon_mean_deg=4.2,
        horizon_profile=[PvgisHorizonPoint(azimuth_deg=0.0, horizon_height_deg=4.5)],
        tmy_hours_count=tmy_hours_count,
        tmy_file_path="data/raw/phase2/pvgis/pvgis_tmy_8760h.json",
        raw_artifacts=[_make_raw_artifact(f"pvgis_{i}") for i in range(n_artifacts)],
    )


def _make_grid_result(
    *,
    capacity_status: GridCapacityStatus = GridCapacityStatus.CONSULTA_PORTAL_REQUERIDA,
    available_capacity_mw: Optional[float] = None,
    crs: str = "EPSG:25830",
) -> GridAndEvacuationResult:
    mt_asset = GridAssetSummary(
        source="OSM",
        asset_category="line_mt",
        stage_or_tag="minor_line",
        name="Línea MT 20 kV",
        voltage_kv=20.0,
        distance_m=850.0,
    )
    sub_asset = GridAssetSummary(
        source="OSM",
        asset_category="substation",
        stage_or_tag="substation",
        name="ST Viver",
        voltage_kv=66.0,
        distance_m=4200.0,
    )
    return GridAndEvacuationResult(
        crs=crs,
        osm_search_radius_m=15000.0,
        gva_search_radius_m=20000.0,
        osm_substations_count=2,
        osm_at_lines_count=3,
        osm_mt_lines_cables_count=4,
        gva_fv_counts_by_stage={"Explotacion": 2},
        nearest_osm_substation=sub_asset,
        nearest_osm_mt_line=mt_asset,
        capacity_status=capacity_status,
        available_capacity_mw=available_capacity_mw,
        capacity_note="Requiere consulta en portal i-DE / REE bajo RD 1183/2020.",
        evacuation_mt_option=EvacuationCorridorOption(
            option_id="MT_DISTRIBUTION",
            target_description="Línea MT 20 kV más próxima",
            target_voltage_kv=20.0,
            line_length_m=850.0,
            corridor_buffer_m=5.0,
            corridor_area_m2=8500.0,
            exceeds_phase1_2km_buffer=False,
            crossed_phase1_layers=["ms:IVM.Montes"],
            crosses_forest_ivm_or_mfe=True,
            required_crossing_permits=["Autorización forestal"],
        ),
        evacuation_at_option=EvacuationCorridorOption(
            option_id="AT_SUBSTATION",
            target_description="ST Viver 66 kV",
            target_voltage_kv=66.0,
            line_length_m=4200.0,
            corridor_buffer_m=5.0,
            corridor_area_m2=42000.0,
            exceeds_phase1_2km_buffer=True,
        ),
        grid_infra_geojson_path="data/processed/phase2_grid_infra_epsg25830.geojson",
        gva_fv_geojson_path="data/processed/phase2_gva_fv_epsg25830.geojson",
        evacuation_corridor_geojson_path="data/processed/phase2_evacuation_corridor_epsg25830.geojson",
        raw_artifacts=[_make_raw_artifact("osm_tile_r0_c0")],
    )


# ---------------------------------------------------------------------------
# Subpaquete fv_dani.engineering & Configuración YAML Retrocompatible
# ---------------------------------------------------------------------------


@pytest.mark.rf("RF-020")
@pytest.mark.rf("RF-021")
@pytest.mark.rf("RF-022")
@pytest.mark.rf("RF-023")
@pytest.mark.rf("RF-024")
@pytest.mark.rf("RF-025")
def test_engineering_init_isolated_with_empty_all() -> None:
    """El __init__.py de engineering solo debe exponer docstring y __all__ = [] sin imports."""
    assert isinstance(engineering_pkg.__doc__, str) and len(engineering_pkg.__doc__.strip()) > 0
    assert engineering_pkg.__all__ == []

    init_path = Path(engineering_pkg.__file__ or "")
    source = init_path.read_text(encoding="utf-8")
    tree = ast.parse(source)
    for node in ast.walk(tree):
        assert not isinstance(node, (ast.Import, ast.ImportFrom))
    for forbidden in (
        "setbacks",
        "layout",
        "pvgis_client",
        "grid_evacuation",
        "gate2_matrix",
        "phase2_reporting",
    ):
        assert forbidden not in source


@pytest.mark.rf("RF-020")
@pytest.mark.rf("RF-021")
@pytest.mark.rf("RF-022")
@pytest.mark.rf("RF-023")
@pytest.mark.rf("RF-024")
def test_backward_compatible_yaml_and_audit_harness() -> None:
    """Verifica audit_harness(REPO_ROOT), claves heredadas Fase 0/1 y nuevos bloques Fase 2."""
    audit = audit_harness(REPO_ROOT)
    assert audit.agents_md_exists is True
    assert audit.memory_md_exists is True
    assert 1 <= audit.memory_md_line_count <= 50
    assert audit.cadastral_reference == "12114A002001050000QP"
    assert audit.crs_metric == "EPSG:25830"
    assert audit.crs_web == "EPSG:4326"

    params = yaml.safe_load((REPO_ROOT / "config" / "project_params.yaml").read_text(encoding="utf-8"))
    # Conserva 100% bloques y claves Fase 0 / Fase 1
    assert params["project"]["name"] == "FV_DANI"
    assert params["project"]["cadastral_reference"] == "12114A002001050000QP"
    assert params["technical_thresholds"]["default_setback_boundaries_m"] == pytest.approx(5.0)
    assert params["technical_thresholds"]["default_setback_roads_m"] == pytest.approx(10.0)
    assert params["financial_defaults"]["corporate_tax_rate"] == pytest.approx(0.25)

    # Incorpora engineering_phase2 con todos los parámetros de diseño y gate2_thresholds
    eng = params["engineering_phase2"]
    assert eng["module_power_wp"] == pytest.approx(580.0)
    assert eng["module_length_m"] == pytest.approx(2.278)
    assert eng["module_width_m"] == pytest.approx(1.134)
    assert eng["modules_per_string"] == 14
    assert eng["fixed_structure_type"] == "FIXED_SOUTH_2V"
    assert eng["fixed_tilt_design_deg"] == pytest.approx(28.0)
    assert eng["fixed_azimuth_deg"] == pytest.approx(180.0)
    assert eng["solstice_window_start_h"] == pytest.approx(9.0)
    assert eng["solstice_window_end_h"] == pytest.approx(15.0)
    assert eng["tracker_structure_type"] == "TRACKER_1AX_NS_1V"
    assert eng["tracker_gcr"] == pytest.approx(0.38)
    assert eng["tracker_max_tilt_deg"] == pytest.approx(55.0)
    assert eng["dc_ac_ratio_target"] == pytest.approx(1.20)
    assert eng["ct_pad_width_m"] == pytest.approx(6.0)
    assert eng["ct_pad_height_m"] == pytest.approx(4.0)
    assert eng["pvgis_raddatabase"] == "PVGIS-SARAH3"
    assert eng["pvgis_start_year"] == 2005
    assert eng["pvgis_end_year"] == 2023
    assert eng["osm_search_radius_m"] == pytest.approx(15000.0)
    assert eng["osm_max_tile_deg"] == pytest.approx(0.08)
    assert eng["osm_min_tile_deg"] == pytest.approx(0.01)
    assert eng["gva_fv_search_radius_m"] == pytest.approx(20000.0)
    assert eng["corridor_buffer_m"] == pytest.approx(5.0)
    assert eng["max_evacuation_corridor_m"] == pytest.approx(15000.0)
    assert eng["optimal_power_kwp"] == pytest.approx(500.0)

    thresholds = eng["gate2_thresholds"]
    assert thresholds["optimal_power_kwp"] == pytest.approx(500.0)
    assert thresholds["optimal_specific_yield_kwh_kwp"] == pytest.approx(1500.0)
    assert thresholds["min_acceptable_specific_yield_kwh_kwp"] == pytest.approx(1300.0)
    assert thresholds["optimal_mt_distance_m"] == pytest.approx(1000.0)
    assert thresholds["max_acceptable_mt_distance_m"] == pytest.approx(5000.0)
    assert thresholds["max_acceptable_substation_distance_m"] == pytest.approx(15000.0)
    assert thresholds["max_evacuation_corridor_m"] == pytest.approx(15000.0)

    catalog = yaml.safe_load((REPO_ROOT / "config" / "wfs_wms_catalog.yaml").read_text(encoding="utf-8"))
    services = catalog["services"]
    for existing_group in ("catastro", "ign_cnig", "osm", "miteco", "iepnb_miteco", "gva_icv"):
        assert existing_group in services
    assert services["gva_icv"]["wfs_infraestructura_verde"] == "https://terramapas.icv.gva.es/0701_InfraestructuraVerde"
    assert services["gva_icv"]["wfs_fotovoltaicas"] == "https://terramapas.icv.gva.es/2601_Fotovoltaicas"

    pvgis_cfg = services["pvgis"]
    assert pvgis_cfg["base_url"] == "https://re.jrc.ec.europa.eu/api/v5_3/"
    assert pvgis_cfg["pvcalc"] == "https://re.jrc.ec.europa.eu/api/v5_3/PVcalc"
    assert pvgis_cfg["mrcalc"] == "https://re.jrc.ec.europa.eu/api/v5_3/MRcalc"
    assert pvgis_cfg["printhorizon"] == "https://re.jrc.ec.europa.eu/api/v5_3/printhorizon"
    assert pvgis_cfg["tmy"] == "https://re.jrc.ec.europa.eu/api/v5_3/tmy"


# ---------------------------------------------------------------------------
# Contratos Pydantic v2 Fase 2 y Validadores (RF-020 a RF-025)
# ---------------------------------------------------------------------------


@pytest.mark.rf("RF-020")
def test_rf020_setbacks_contracts_and_crs_validation() -> None:
    """Valida ScenarioEnvelopeMetrics y SetbacksAnalysisResult incluyendo vacío y rechazo de CRS."""
    b1 = _make_envelope("B1")
    b2_empty = _make_envelope("B2", is_empty=True)
    assert b1.crs == "EPSG:25830"
    assert b2_empty.is_empty is True
    assert b2_empty.net_area_m2 == 0.0

    # CRS distinto de EPSG:25830 debe rechazarse
    with pytest.raises(ValidationError):
        ScenarioEnvelopeMetrics(
            scenario_id="B1",
            scenario_name="Inválido",
            crs="EPSG:4326",
            parcel_gross_area_m2=6854.64,
            boundary_setback_m=5.0,
            road_setback_m=10.0,
            boundary_excluded_area_m2=100.0,
            road_excluded_area_m2=50.0,
            net_area_m2=6704.64,
            net_area_ha=0.670464,
            net_area_pct_of_parcel=97.81,
            polygon_count=1,
            is_empty=False,
            geojson_path="data/processed/b1.geojson",
        )

    setbacks = SetbacksAnalysisResult(
        phase1_gate1_verdict=GateVerdict.NO_GO,
        phase1_net_free_area_m2=0.0,
        didactic_override_note="Estudio técnico-didáctico sobre escenario hipotético pese a NO_GO de Gate 1.",
        cadastral_building_area_m2=20.0,
        cadastral_building_note="Construcción agraria 20 m2 en OVC sin polígono independiente en WFS CP.",
        mfe25_overlap_area_m2=1391.79,
        mfe50_overlap_area_m2=1394.32,
        mfe_union_area_m2=1400.0,
        scenario_b1=b1,
        scenario_b2=_make_envelope("B2"),
        setbacks_geojson_path="data/processed/phase2_setbacks_epsg25830.geojson",
    )
    assert setbacks.phase1_gate1_verdict == GateVerdict.NO_GO
    assert setbacks.cadastral_building_area_m2 == pytest.approx(20.0)


@pytest.mark.rf("RF-021")
def test_rf021_layout_contracts_and_validators() -> None:
    """Valida SolsticeShadingAnalysis, LayoutScenarioResult (consistencia y vacío) y LayoutComparisonResult."""
    solstice = _make_solstice_shading()
    assert solstice.min_solar_altitude_deg > 0.0

    # Elevación solar <= 0 o latitud polar deben fallar
    with pytest.raises(ValidationError):
        SolsticeShadingAnalysis(
            latitude_deg=70.0,
            solar_window_start_h=9.0,
            solar_window_end_h=15.0,
            min_solar_altitude_deg=1.0,
            noon_solar_altitude_deg=2.0,
            table_chord_m=4.5,
            tilt_deg=28.0,
            min_pitch_m=10.0,
            max_gcr_no_shading=0.45,
        )

    b1_fixed = _make_layout_scenario("B1_FIXED", tracker=False)
    b1_tracker = _make_layout_scenario("B1_TRACKER", tracker=True)
    b2_fixed = _make_layout_scenario("B2_FIXED", n_tables=4, n_strings=4, tracker=False)
    b2_empty = _make_layout_scenario("B2_TRACKER", n_tables=0, n_strings=0, tracker=True)
    assert b2_empty.dc_ac_ratio == 0.0
    assert b2_empty.power_kwp == 0.0
    assert b1_tracker.tracker_max_tilt_deg == pytest.approx(55.0)

    # Inconsistencia n_modules != n_strings * modules_per_string
    with pytest.raises(ValidationError):
        _make_layout_scenario("B1_FIXED", overrides={"n_modules": 100})

    # Inconsistencia power_kwp
    with pytest.raises(ValidationError):
        _make_layout_scenario("B1_FIXED", overrides={"power_kwp": 999.0})

    # Inconsistencia power_mwp
    with pytest.raises(ValidationError):
        _make_layout_scenario("B1_FIXED", overrides={"power_mwp": 0.9})

    # Inconsistencia power_mwac
    with pytest.raises(ValidationError):
        _make_layout_scenario("B1_FIXED", overrides={"power_mwac": 0.9})

    # Inconsistencia dc_ac_ratio cuando power_kwac == 0.0
    with pytest.raises(ValidationError):
        _make_layout_scenario("B2_TRACKER", n_tables=0, n_strings=0, overrides={"dc_ac_ratio": 1.2})

    # Inconsistencia dc_ac_ratio cuando power_kwac > 0.0
    with pytest.raises(ValidationError):
        _make_layout_scenario("B1_FIXED", overrides={"dc_ac_ratio": 1.85})

    # tracker_max_tilt_deg fuera de [0, 90]
    with pytest.raises(ValidationError):
        _make_layout_scenario("B1_TRACKER", tracker=True, overrides={"tracker_max_tilt_deg": 95.0})

    comparison = LayoutComparisonResult(
        solstice_design_shading=solstice,
        solstice_optimal_shading_ref=solstice,
        scenarios=[b1_fixed, b1_tracker, b2_fixed, b2_empty],
        recommended_layout_id="B2_FIXED",
        recommendation_note="B2_FIXED maximiza potencia respetando MFE.",
    )
    assert len(comparison.scenarios) == 4

    # Debe exigir exactamente 4 escenarios
    with pytest.raises(ValidationError):
        LayoutComparisonResult(
            solstice_design_shading=solstice,
            scenarios=[b1_fixed, b1_tracker, b2_fixed],
            recommended_layout_id="B2_FIXED",
            recommendation_note="Incompleto.",
        )


@pytest.mark.rf("RF-022")
def test_rf022_pvgis_contracts_and_validators() -> None:
    """Valida 12 meses en PVcalc, TMY exacto de 8760 horas y mínimo 6 artefactos brutos."""
    pvgis = _make_pvgis_resource()
    assert pvgis.tmy_hours_count == 8760
    assert pvgis.tracker_1axis.azimuth_deg is None
    assert pvgis.tracker_1axis.loss_spectral_pct is None
    assert len(pvgis.fixed_design.monthly) == 12

    # Mes fuera de 1..12 -> falla
    with pytest.raises(ValidationError):
        PvgisMonthlyEntry(month=13, e_m_kwh_kwp=100.0, h_i_m_kwh_m2=120.0)

    # Meses != 12 en PvgisPvcalcSummary -> falla
    with pytest.raises(ValidationError):
        _make_pvcalc_summary("fixed_design", n_months=11)

    with pytest.raises(ValidationError):
        _make_pvcalc_summary("fixed_design", n_months=13)

    # TMY != 8760 -> falla
    for bad_hours in (8759, 8761):
        with pytest.raises(ValidationError):
            _make_pvgis_resource(tmy_hours_count=bad_hours)

    # Menos de 6 artefactos brutos -> falla
    with pytest.raises(ValidationError):
        _make_pvgis_resource(n_artifacts=5)


@pytest.mark.rf("RF-023")
def test_rf023_grid_contracts_and_zero_hallucination_validator() -> None:
    """Valida el validador simétrico Zero-Hallucination de capacidad en GridAndEvacuationResult."""
    grid_portal = _make_grid_result(
        capacity_status=GridCapacityStatus.CONSULTA_PORTAL_REQUERIDA,
        available_capacity_mw=None,
    )
    assert grid_portal.available_capacity_mw is None

    grid_local = _make_grid_result(
        capacity_status=GridCapacityStatus.VERIFICADA_ARCHIVO_LOCAL,
        available_capacity_mw=2.5,
    )
    assert grid_local.available_capacity_mw == pytest.approx(2.5)

    # Prohibido informar available_capacity_mw != None bajo CONSULTA_PORTAL_REQUERIDA
    with pytest.raises(ValidationError, match="Zero-Hallucination"):
        _make_grid_result(
            capacity_status=GridCapacityStatus.CONSULTA_PORTAL_REQUERIDA,
            available_capacity_mw=1.2,
        )

    # Prohibido dejar available_capacity_mw is None bajo VERIFICADA_ARCHIVO_LOCAL
    with pytest.raises(ValidationError, match="available_capacity_mw"):
        _make_grid_result(
            capacity_status=GridCapacityStatus.VERIFICADA_ARCHIVO_LOCAL,
            available_capacity_mw=None,
        )

    # CRS fuera de EPSG:25830 debe rechazarse
    with pytest.raises(ValidationError):
        _make_grid_result(crs="EPSG:4326")


@pytest.mark.rf("RF-024")
@pytest.mark.rf("RF-025")
def test_rf024_rf025_gate2_and_phase2_summary_contract() -> None:
    """Valida PreliminaryEnergyEstimate, Gate2Assessment (5 criterios) y Phase2Summary completo."""
    estimates: List[PreliminaryEnergyEstimate] = [
        PreliminaryEnergyEstimate(
            layout_id=lid,
            power_kwp=64.96 if lid != "B2_TRACKER" else 0.0,
            power_kwac=54.13 if lid != "B2_TRACKER" else 0.0,
            specific_yield_kwh_kwp_yr=1620.0,
            annual_energy_mwh_yr=105.24 if lid != "B2_TRACKER" else 0.0,
            capacity_factor_pct=18.49 if lid != "B2_TRACKER" else 0.0,
            interannual_sigma_pct=3.61,
        )
        for lid in ("B1_FIXED", "B1_TRACKER", "B2_FIXED", "B2_TRACKER")
    ]

    criteria = [
        Gate2CriterionEvaluation(
            criterion_name=f"Criterio técnico {i}",
            verdict=GateVerdict.CONDICIONADO if i in (1, 4, 5) else GateVerdict.GO,
            measured_value="Valor medido",
            threshold_reference="Umbral YAML",
            justification="Justificación técnica trazable.",
        )
        for i in range(1, 6)
    ]

    gate2 = Gate2Assessment(
        inherited_phase1_verdict=GateVerdict.NO_GO,
        inherited_phase1_net_free_area_m2=0.0,
        technical_phase2_verdict=GateVerdict.CONDICIONADO,
        overall_verdict=GateVerdict.NO_GO,
        criteria=criteria,
        recommended_technical_option="B2_FIXED",
        conditions_for_phase3=["Consultar capacidad en portal i-DE"],
        summary_explanation="Hereda NO_GO de Fase 1; viabilidad técnica CONDICIONADO.",
    )

    # Criterios != 5 en Gate2Assessment debe fallar
    with pytest.raises(ValidationError):
        Gate2Assessment(
            inherited_phase1_verdict=GateVerdict.NO_GO,
            inherited_phase1_net_free_area_m2=0.0,
            technical_phase2_verdict=GateVerdict.CONDICIONADO,
            overall_verdict=GateVerdict.NO_GO,
            criteria=criteria[:4],
            recommended_technical_option="B2_FIXED",
            summary_explanation="Incompleto.",
        )

    setbacks = SetbacksAnalysisResult(
        phase1_gate1_verdict=GateVerdict.NO_GO,
        phase1_net_free_area_m2=0.0,
        didactic_override_note="Continuidad didáctica.",
        cadastral_building_area_m2=20.0,
        cadastral_building_note="Referencia OVC 20 m2.",
        scenario_b1=_make_envelope("B1"),
        scenario_b2=_make_envelope("B2"),
        setbacks_geojson_path="data/processed/phase2_setbacks_epsg25830.geojson",
    )
    layout_cmp = LayoutComparisonResult(
        solstice_design_shading=_make_solstice_shading(),
        scenarios=[
            _make_layout_scenario("B1_FIXED", tracker=False),
            _make_layout_scenario("B1_TRACKER", tracker=True),
            _make_layout_scenario("B2_FIXED", tracker=False),
            _make_layout_scenario("B2_TRACKER", n_tables=0, n_strings=0, tracker=True),
        ],
        recommended_layout_id="B2_FIXED",
        recommendation_note="Recomendado B2_FIXED.",
    )

    summary = Phase2Summary(
        cadastral_reference_20="12114A002001050000QP",
        parcel_geojson_path="data/processed/parcel_12114A002001050000QP_epsg25830.geojson",
        setbacks=setbacks,
        layout_comparison=layout_cmp,
        solar_resource=_make_pvgis_resource(),
        grid_and_evacuation=_make_grid_result(),
        preliminary_energy_estimates=estimates,
        gate2=gate2,
        raw_manifest_path="data/raw/phase2/manifest_phase2.json",
        interactive_map_html_path="reports/maps/02_red_recurso_layout.html",
        didactic_report_md_path="reports/02_informe_fase2.md",
    )
    assert summary.phase == "SPEC-02-red-recurso-layout"
    assert summary.didactic_report_md_path == "reports/02_informe_fase2.md"
    assert summary.interactive_map_html_path == "reports/maps/02_red_recurso_layout.html"

    # Menos de 4 estimaciones energéticas -> falla
    with pytest.raises(ValidationError):
        Phase2Summary(
            cadastral_reference_20="12114A002001050000QP",
            parcel_geojson_path="data/processed/parcel_12114A002001050000QP_epsg25830.geojson",
            setbacks=setbacks,
            layout_comparison=layout_cmp,
            solar_resource=_make_pvgis_resource(),
            grid_and_evacuation=_make_grid_result(),
            preliminary_energy_estimates=estimates[:3],
            gate2=gate2,
            raw_manifest_path="data/raw/phase2/manifest_phase2.json",
            interactive_map_html_path="reports/maps/02_red_recurso_layout.html",
            didactic_report_md_path="reports/02_informe_fase2.md",
        )

    # capacity_factor_pct > 100 -> falla
    with pytest.raises(ValidationError):
        PreliminaryEnergyEstimate(
            layout_id="B1_FIXED",
            power_kwp=64.96,
            power_kwac=54.13,
            specific_yield_kwh_kwp_yr=1620.0,
            annual_energy_mwh_yr=105.24,
            capacity_factor_pct=105.0,
            interannual_sigma_pct=3.61,
        )

    # Referencia catastral != 20 chars o crs_metric != EPSG:25830 -> falla
    with pytest.raises(ValidationError):
        Phase2Summary(
            cadastral_reference_20="12114A00200105",
            parcel_geojson_path="data/processed/parcel_12114A002001050000QP_epsg25830.geojson",
            setbacks=setbacks,
            layout_comparison=layout_cmp,
            solar_resource=_make_pvgis_resource(),
            grid_and_evacuation=_make_grid_result(),
            preliminary_energy_estimates=estimates,
            gate2=gate2,
            raw_manifest_path="data/raw/phase2/manifest_phase2.json",
            interactive_map_html_path="reports/maps/02_red_recurso_layout.html",
            didactic_report_md_path="reports/02_informe_fase2.md",
        )

    with pytest.raises(ValidationError):
        Phase2Summary(
            cadastral_reference_20="12114A002001050000QP",
            crs_metric="EPSG:4326",
            parcel_geojson_path="data/processed/parcel_12114A002001050000QP_epsg25830.geojson",
            setbacks=setbacks,
            layout_comparison=layout_cmp,
            solar_resource=_make_pvgis_resource(),
            grid_and_evacuation=_make_grid_result(),
            preliminary_energy_estimates=estimates,
            gate2=gate2,
            raw_manifest_path="data/raw/phase2/manifest_phase2.json",
            interactive_map_html_path="reports/maps/02_red_recurso_layout.html",
            didactic_report_md_path="reports/02_informe_fase2.md",
        )
