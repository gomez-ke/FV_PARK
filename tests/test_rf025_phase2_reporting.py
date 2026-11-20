"""Tests TDD para T2.7: Mapa Interactivo Multicapa e Informe Didáctico Obligatorio de Fase 2 (RF-025)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Optional

import geopandas as gpd
import pytest
from shapely.geometry import LineString, Polygon

from fv_dani.engineering.gate2_matrix import (
    compute_preliminary_energy_estimates,
    evaluate_gate2_matrix,
)
from fv_dani.engineering.phase2_reporting import (
    generate_phase2_didactic_report,
    render_phase2_map,
)
from fv_dani.regulatory.gate1_matrix import evaluate_gate1_matrix
from fv_dani.regulatory.ogc_clients import compute_sha256
from fv_dani.schemas import (
    CadastralParcelData,
    DroveRoadEvaluation,
    EvacuationCorridorOption,
    GateVerdict,
    GridAndEvacuationResult,
    GridAssetSummary,
    GridCapacityStatus,
    GvaScreeningResult,
    LayerScreeningResult,
    LayoutComparisonResult,
    LayoutScenarioResult,
    MitecoSensitivityResult,
    Phase0Summary,
    Phase1Summary,
    Phase2Summary,
    PvgisHorizonPoint,
    PvgisMonthlyEntry,
    PvgisPvcalcSummary,
    PvgisSolarResourceResult,
    PvgisVariableStats,
    RawLayerArtifact,
    RestrictionSeverity,
    ScenarioEnvelopeMetrics,
    SetbacksAnalysisResult,
    SolsticeShadingAnalysis,
    StateScreeningResult,
    SubparcelForestryCheck,
    WmsSensitivitySample,
)


REPO_ROOT = Path(__file__).resolve().parents[1]


def _make_dummy_artifact(
    layer_key: str,
    raw_file_path: str,
    *,
    source_agency: str = "PVGIS_JRC",
    service_type: str = "REST_JSON",
    sha_char: str = "b",
) -> RawLayerArtifact:
    return RawLayerArtifact(
        layer_key=layer_key,
        layer_name=layer_key,
        source_agency=source_agency,
        service_type=service_type,
        endpoint_url="https://example.test/api",
        raw_file_path=raw_file_path,
        sha256=sha_char * 64,
        downloaded_at_utc="2026-11-20T09:00:00+00:00",
        http_status=200,
        feature_count=12,
    )


def _make_layer_result(
    layer_key: str,
    layer_name: str,
    source_agency: str,
    category: str,
    *,
    intersects: bool = False,
    affected_area_m2: float = 0.0,
    parcel_area_m2: float = 10000.0,
    min_distance_m: Optional[float] = None,
    severity: RestrictionSeverity = RestrictionSeverity.NONE,
    verdict: GateVerdict = GateVerdict.GO,
) -> LayerScreeningResult:
    pct = round(min(100.0, (affected_area_m2 / parcel_area_m2) * 100.0), 4) if parcel_area_m2 > 0 else 0.0
    return LayerScreeningResult(
        layer_key=layer_key,
        layer_name=layer_name,
        source_agency=source_agency,
        category=category,
        crs="EPSG:25830",
        search_buffer_m=2000.0,
        features_in_buffer_count=1 if (intersects or min_distance_m is not None) else 0,
        intersects=intersects,
        affected_area_m2=affected_area_m2,
        affected_area_ha=round(affected_area_m2 / 10000.0, 6),
        affected_pct=pct,
        min_distance_m=0.0 if intersects else min_distance_m,
        restriction_severity=severity,
        verdict=verdict,
        intersecting_attributes=[],
        nearby_attributes=[],
        raw_artifact_paths=[],
    )


def _make_pvcalc(
    config_id: str,
    mounting_type: str,
    slope_deg: float,
    azimuth_deg: Optional[float],
    e_y: float,
    h_i_y: float,
) -> PvgisPvcalcSummary:
    monthly = [
        PvgisMonthlyEntry(
            month=m,
            e_m_kwh_kwp=round(e_y / 12.0, 2),
            h_i_m_kwh_m2=round(h_i_y / 12.0, 2),
            sd_m_kwh_kwp=10.0,
        )
        for m in range(1, 13)
    ]
    return PvgisPvcalcSummary(
        config_id=config_id,
        mounting_type=mounting_type,
        radiation_db="PVGIS-SARAH3",
        slope_deg=slope_deg,
        azimuth_deg=azimuth_deg,
        e_y_kwh_kwp=e_y,
        h_i_y_kwh_m2=h_i_y,
        sd_y_kwh_kwp=55.0,
        loss_aoi_pct=-2.5,
        loss_spectral_pct=0.6,
        loss_temp_irrad_pct=-7.1,
        loss_total_pct=-21.5,
        monthly=monthly,
    )


def _make_layout_scenario(
    layout_id: str,
    *,
    envelope: str,
    tracker: bool,
    n_tables: int,
    usable_area_m2: float,
    geojson_rel: str,
) -> LayoutScenarioResult:
    modules_per_table = 14
    modules_per_string = 14
    module_power_wp = 580.0
    n_strings = n_tables
    n_modules = n_strings * modules_per_string
    power_kwp = round((n_modules * module_power_wp) / 1000.0, 4)
    power_mwp = round(power_kwp / 1000.0, 6)
    if n_tables > 0:
        dc_ac_ratio = 1.20
        power_kwac = round(power_kwp / dc_ac_ratio, 4)
        power_mwac = round(power_kwac / 1000.0, 6)
        ct_pad_placed = True
        ct_pad_area_m2 = 24.0
        footprint_m2 = round(n_tables * (36.75 if tracker else 32.55), 2)
        density = round(power_mwp / (usable_area_m2 / 10000.0), 4) if usable_area_m2 > 0 else 0.0
    else:
        dc_ac_ratio = 0.0
        power_kwac = 0.0
        power_mwac = 0.0
        ct_pad_placed = False
        ct_pad_area_m2 = 0.0
        footprint_m2 = 0.0
        density = 0.0

    return LayoutScenarioResult(
        layout_id=layout_id,
        envelope_scenario=envelope,
        structure_type="TRACKER_1AX_NS_1V" if tracker else "FIXED_SOUTH_2V",
        crs="EPSG:25830",
        module_model_reference="Utility 580 Wp (144 half-cell, 2.278 x 1.134 m)",
        module_power_wp=module_power_wp,
        modules_per_table=modules_per_table,
        modules_per_string=modules_per_string,
        tilt_deg=0.0 if tracker else 28.0,
        azimuth_deg=180.0,
        tracker_max_tilt_deg=55.0 if tracker else None,
        pitch_m=5.9947 if tracker else 10.45,
        gcr=0.38 if tracker else 0.4379,
        backtracking_critical_angle_deg=67.67 if tracker else None,
        ct_pad_placed=ct_pad_placed,
        ct_pad_area_m2=ct_pad_area_m2,
        n_tables=n_tables,
        n_strings=n_strings,
        n_modules=n_modules,
        power_kwp=power_kwp,
        power_mwp=power_mwp,
        power_kwac=power_kwac,
        power_mwac=power_mwac,
        dc_ac_ratio=dc_ac_ratio,
        table_footprint_area_m2=footprint_m2,
        usable_envelope_area_m2=usable_area_m2,
        usable_envelope_area_ha=round(usable_area_m2 / 10000.0, 6),
        power_density_mwp_per_ha=density,
        all_tables_within_envelope=True,
        geojson_path=geojson_rel,
    )


def _write_geojson_25830(path: Path, records: List[Dict[str, Any]], columns: List[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not records:
        empty = {
            "type": "FeatureCollection",
            "name": path.stem,
            "crs": {"type": "name", "properties": {"name": "urn:ogc:def:crs:EPSG::25830"}},
            "features": [],
        }
        path.write_text(json.dumps(empty, ensure_ascii=False, indent=2), encoding="utf-8")
        return
    gdf = gpd.GeoDataFrame(records, columns=columns, geometry="geometry", crs="EPSG:25830")
    gdf.to_file(path, driver="GeoJSON")


def _build_synthetic_phase2_repo(
    tmp_path: Path,
    *,
    include_phase1_reference_geojsons: bool = True,
    empty_b2_layouts: bool = False,
    empty_gva_fv: bool = False,
) -> tuple[Phase0Summary, Phase1Summary, Phase2Summary]:
    """Crea un repositorio aislado en tmp_path con geometrías EPSG:25830 y contratos completos."""
    (tmp_path / "data" / "processed").mkdir(parents=True, exist_ok=True)
    (tmp_path / "data" / "raw" / "phase2" / "pvgis").mkdir(parents=True, exist_ok=True)

    # Parcela sintética 100 x 100 m = 10.000,00 m² en EPSG:25830 (entorno Torás)
    parcel_poly = Polygon(
        [(698000.0, 4424200.0), (698100.0, 4424200.0), (698100.0, 4424300.0), (698000.0, 4424300.0)]
    )
    parcel_rel = "data/processed/parcel_12114A002001050000QP_epsg25830.geojson"
    _write_geojson_25830(
        tmp_path / parcel_rel,
        [{"cadastral_reference_20": "12114A002001050000QP", "geometry": parcel_poly}],
        ["cadastral_reference_20", "geometry"],
    )

    # Setbacks y B1/B2
    b1_poly = Polygon(
        [(698010.0, 4424205.0), (698095.0, 4424205.0), (698095.0, 4424295.0), (698010.0, 4424295.0)]
    )
    b2_poly = Polygon(
        [(698010.0, 4424205.0), (698080.0, 4424205.0), (698080.0, 4424295.0), (698010.0, 4424295.0)]
    )
    setbacks_rel = "data/processed/phase2_setbacks_epsg25830.geojson"
    net_b1_rel = "data/processed/phase2_net_b1_epsg25830.geojson"
    net_b2_rel = "data/processed/phase2_net_b2_epsg25830.geojson"

    _write_geojson_25830(
        tmp_path / setbacks_rel,
        [
            {
                "zone_type": "BOUNDARY_SETBACK",
                "description": "Retranqueo perimetral sintético (5.0 m)",
                "area_m2": 1900.0,
                "area_ha": 0.19,
                "geometry": parcel_poly.difference(parcel_poly.buffer(-5.0)),
            },
            {
                "zone_type": "ROAD_SETBACK",
                "description": "Retranqueo viario sintético (10.0 m)",
                "area_m2": 450.0,
                "area_ha": 0.045,
                "geometry": Polygon(
                    [(698005.0, 4424205.0), (698010.0, 4424205.0), (698010.0, 4424295.0), (698005.0, 4424295.0)]
                ),
            },
            {
                "zone_type": "MFE_FOREST_EXCLUSION",
                "description": "Mancha MFE sintética descontada en B2",
                "area_m2": 1350.0,
                "area_ha": 0.135,
                "geometry": b1_poly.difference(b2_poly),
            },
        ],
        ["zone_type", "description", "area_m2", "area_ha", "geometry"],
    )
    _write_geojson_25830(
        tmp_path / net_b1_rel,
        [{"scenario_id": "B1", "part_id": "B1_PART_01", "area_m2": 7650.0, "area_ha": 0.765, "pct_of_parcel": 76.5, "geometry": b1_poly}],
        ["scenario_id", "part_id", "area_m2", "area_ha", "pct_of_parcel", "geometry"],
    )
    if empty_b2_layouts:
        _write_geojson_25830(tmp_path / net_b2_rel, [], ["scenario_id", "part_id", "area_m2", "area_ha", "pct_of_parcel", "geometry"])
    else:
        _write_geojson_25830(
            tmp_path / net_b2_rel,
            [{"scenario_id": "B2", "part_id": "B2_PART_01", "area_m2": 6300.0, "area_ha": 0.63, "pct_of_parcel": 63.0, "geometry": b2_poly}],
            ["scenario_id", "part_id", "area_m2", "area_ha", "pct_of_parcel", "geometry"],
        )

    # Capas de referencia Fase 1 (opcionales)
    state_rel = "data/processed/phase1_state_layers_epsg25830.geojson"
    drove_rel = "data/processed/phase1_drove_roads_bands_epsg25830.geojson"
    gva_p1_rel = "data/processed/phase1_gva_layers_epsg25830.geojson"
    if include_phase1_reference_geojsons:
        _write_geojson_25830(
            tmp_path / state_rel,
            [
                {
                    "layer_key": "mfe25_uso",
                    "layer_title": "Mapa Forestal MFE25",
                    "source_provider": "IEPNB",
                    "category": "Forestal",
                    "feature_name": "Pinar sintético",
                    "restriction_severity": "HARD_EXCLUSION",
                    "geometry": b1_poly.difference(b2_poly),
                },
                {
                    "layer_key": "red_natura_2000",
                    "layer_title": "Red Natura 2000",
                    "source_provider": "IEPNB",
                    "category": "Biodiversidad",
                    "feature_name": "Alt Palància",
                    "restriction_severity": "CONDITIONAL",
                    "geometry": Polygon(
                        [(698108.07, 4424200.0), (698208.07, 4424200.0), (698208.07, 4424300.0), (698108.07, 4424300.0)]
                    ),
                },
            ],
            ["layer_key", "layer_title", "source_provider", "category", "feature_name", "restriction_severity", "geometry"],
        )
        _write_geojson_25830(
            tmp_path / drove_rel,
            [
                {
                    "name": "Cañada de Benabal",
                    "source_layer": "ICV MapServer/9",
                    "category": "Cañada",
                    "legal_width_m": 75.0,
                    "half_buffer_applied_m": 37.5,
                    "is_canada_de_benabal": True,
                    "geometry": LineString([(698170.33, 4424150.0), (698170.33, 4424350.0)]).buffer(37.5),
                }
            ],
            ["name", "source_layer", "category", "legal_width_m", "half_buffer_applied_m", "is_canada_de_benabal", "geometry"],
        )
        _write_geojson_25830(
            tmp_path / gva_p1_rel,
            [
                {
                    "layer_key": "gva_forestal_mfe50_41",
                    "layer_title": "forestal/MapServer/41 (MFE50 Forestal)",
                    "source_provider": "GVA_ICV",
                    "category": "Forestal y PATFOR",
                    "feature_name": "Pinus halepensis",
                    "restriction_severity": "HARD_EXCLUSION",
                    "geometry": b1_poly.difference(b2_poly),
                }
            ],
            ["layer_key", "layer_title", "source_provider", "category", "feature_name", "restriction_severity", "geometry"],
        )

    # Layouts (4 GeoJSONs)
    layout_cols = [
        "layout_id",
        "feature_role",
        "table_id",
        "row_index",
        "string_id",
        "n_modules",
        "power_kwp",
        "tilt_deg",
        "azimuth_deg",
        "geometry",
    ]
    ct_poly = Polygon([(698012.0, 4424207.0), (698018.0, 4424207.0), (698018.0, 4424211.0), (698012.0, 4424211.0)])
    t1_poly = Polygon([(698020.0, 4424215.0), (698028.0, 4424215.0), (698028.0, 4424219.0), (698020.0, 4424219.0)])
    t2_poly = Polygon([(698030.0, 4424215.0), (698038.0, 4424215.0), (698038.0, 4424219.0), (698030.0, 4424219.0)])

    b1_fix_rel = "data/processed/phase2_layout_b1_fixed_epsg25830.geojson"
    b1_trk_rel = "data/processed/phase2_layout_b1_tracker_epsg25830.geojson"
    b2_fix_rel = "data/processed/phase2_layout_b2_fixed_epsg25830.geojson"
    b2_trk_rel = "data/processed/phase2_layout_b2_tracker_epsg25830.geojson"

    def _layout_records(lid: str, tilt: float, n_tab: int) -> List[Dict[str, Any]]:
        if n_tab == 0:
            return []
        return [
            {
                "layout_id": lid,
                "feature_role": "CT_INVERTER_PAD",
                "table_id": f"{lid}_CT_01",
                "row_index": 0,
                "string_id": "CT_PAD",
                "n_modules": 0,
                "power_kwp": 0.0,
                "tilt_deg": 0.0,
                "azimuth_deg": 0.0,
                "geometry": ct_poly,
            },
            {
                "layout_id": lid,
                "feature_role": "SOLAR_TABLE",
                "table_id": f"{lid}_T001",
                "row_index": 1,
                "string_id": f"{lid}_S001",
                "n_modules": 14,
                "power_kwp": 8.12,
                "tilt_deg": tilt,
                "azimuth_deg": 180.0,
                "geometry": t1_poly,
            },
            {
                "layout_id": lid,
                "feature_role": "SOLAR_TABLE",
                "table_id": f"{lid}_T002",
                "row_index": 1,
                "string_id": f"{lid}_S002",
                "n_modules": 14,
                "power_kwp": 8.12,
                "tilt_deg": tilt,
                "azimuth_deg": 180.0,
                "geometry": t2_poly,
            },
        ]

    _write_geojson_25830(tmp_path / b1_fix_rel, _layout_records("B1_FIXED", 28.0, 20), layout_cols)
    _write_geojson_25830(tmp_path / b1_trk_rel, _layout_records("B1_TRACKER", 0.0, 22), layout_cols)
    _write_geojson_25830(tmp_path / b2_fix_rel, _layout_records("B2_FIXED", 28.0, 0 if empty_b2_layouts else 16), layout_cols)
    _write_geojson_25830(tmp_path / b2_trk_rel, _layout_records("B2_TRACKER", 0.0, 0 if empty_b2_layouts else 18), layout_cols)

    # Red eléctrica OSM, GVA 2601 y Corredor
    grid_rel = "data/processed/phase2_grid_infra_epsg25830.geojson"
    gva_fv_rel = "data/processed/phase2_gva_fv_epsg25830.geojson"
    corridor_rel = "data/processed/phase2_evacuation_corridor_epsg25830.geojson"

    _write_geojson_25830(
        tmp_path / grid_rel,
        [
            {
                "osm_id": "way/1001",
                "asset_category": "line_mt",
                "power_tag": "minor_line",
                "name": "Línea MT Sintética",
                "voltage_kv": 20.0,
                "distance_m": 1450.0,
                "geometry": LineString([(699550.0, 4424200.0), (699550.0, 4424350.0)]),
            },
            {
                "osm_id": "way/1002",
                "asset_category": "substation",
                "power_tag": "substation",
                "name": "SE Sintética 220 kV",
                "voltage_kv": 220.0,
                "distance_m": 3200.0,
                "geometry": Polygon([(701300.0, 4424200.0), (701340.0, 4424200.0), (701340.0, 4424240.0), (701300.0, 4424240.0)]),
            },
        ],
        ["osm_id", "asset_category", "power_tag", "name", "voltage_kv", "distance_m", "geometry"],
    )
    _write_geojson_25830(
        tmp_path / gva_fv_rel,
        [] if empty_gva_fv else [
            {
                "layer_name": "Explotacion.Vallado.GVA",
                "stage": "Explotacion",
                "asset_category": "pv_plant",
                "feature_name": "PFV Ejemplo Sintética",
                "power_mw": 2.5,
                "voltage_kv": 20.0,
                "distance_m": 2800.0,
                "geometry": Polygon([(700900.0, 4424200.0), (700950.0, 4424200.0), (700950.0, 4424250.0), (700900.0, 4424250.0)]),
            }
        ],
        ["layer_name", "stage", "asset_category", "feature_name", "power_mw", "voltage_kv", "distance_m", "geometry"],
    )
    mt_line = LineString([(698100.0, 4424250.0), (699550.0, 4424250.0)])
    _write_geojson_25830(
        tmp_path / corridor_rel,
        [
            {
                "option_id": "MT_DISTRIBUTION",
                "feature_role": "LINE",
                "target_description": "Línea MT OSM way/1001",
                "length_m": 1450.0,
                "corridor_area_m2": 14578.5,
                "crossed_layers": "Cañada de Benabal",
                "geometry": mt_line,
            },
            {
                "option_id": "MT_DISTRIBUTION",
                "feature_role": "CORRIDOR_BUFFER",
                "target_description": "Línea MT OSM way/1001",
                "length_m": 1450.0,
                "corridor_area_m2": 14578.5,
                "crossed_layers": "Cañada de Benabal",
                "geometry": mt_line.buffer(5.0),
            },
        ],
        ["option_id", "feature_role", "target_description", "length_m", "corridor_area_m2", "crossed_layers", "geometry"],
    )

    # Construir Phase0Summary y Phase1Summary sintéticos
    real_phase0 = Phase0Summary.model_validate_json(
        (REPO_ROOT / "data" / "processed" / "phase0_summary.json").read_text(encoding="utf-8")
    )
    parcel_data = CadastralParcelData(
        cadastral_reference_20="12114A002001050000QP",
        cadastral_reference_14="12114A00200105",
        autonomous_community="Comunitat Valenciana",
        province_name="CASTELLÓN",
        province_code="12",
        municipality_name="TORAS",
        municipality_catastro_code="114",
        municipality_ine_code="12114",
        polygon_number="002",
        parcel_number="00105",
        paraje_name="LLANO",
        land_class="Rústico",
        main_use="Agrario",
        cadastral_area_m2=10000.0,
        cadastral_area_ha=1.0,
        geometric_area_m2=10000.0,
        geometric_area_ha=1.0,
        area_discrepancy_pct=0.0,
        perimeter_m=400.0,
        centroid_epsg25830_x=698050.0,
        centroid_epsg25830_y=4424250.0,
        centroid_epsg4326_lon=-0.6817,
        centroid_epsg4326_lat=39.9452,
        bbox_epsg25830=[698000.0, 4424200.0, 698100.0, 4424300.0],
        subparcels=[
            {
                "subparcel_code": "a",
                "crop_code": "F-",
                "crop_description": "FRUTALES SECANO",
                "productive_intensity": 0,
                "area_m2": 8650.0,
                "area_ha": 0.865,
            },
            {
                "subparcel_code": "b",
                "crop_code": "MM",
                "crop_description": "PINAR MADERABLE",
                "productive_intensity": 0,
                "area_m2": 1350.0,
                "area_ha": 0.135,
            },
        ],
        raw_ovc_json_path="data/raw/catastro/ovc.json",
        raw_wfs_gml_path="data/raw/catastro/wfs.gml",
        processed_geojson_path=parcel_rel,
    )
    access_tmp = real_phase0.access_and_adjacency.model_copy(
        update={"nearest_road_name": "Camino Sintético Test"}
    )
    phase0_tmp = real_phase0.model_copy(
        update={"parcel": parcel_data, "access_and_adjacency": access_tmp}
    )

    state_res = StateScreeningResult(
        crs="EPSG:25830",
        search_buffer_m=2000.0,
        miteco_sensitivity=MitecoSensitivityResult(
            worst_gray_index=0,
            worst_class_label="Máxima (no recomendado)",
            sensitivity_index_max=9000.0,
            samples=[
                WmsSensitivitySample(
                    sample_label="centroide",
                    x_epsg25830=698050.0,
                    y_epsg25830=4424250.0,
                    status="OK",
                    gray_index=0,
                    class_label="Máxima (no recomendado)",
                    sensitivity_index_value=0.0,
                )
            ],
            exclusion_indicators_intersecting=["ind_15_cam_sant"],
            weighted_indicators_intersecting=["ind_4_zpa"],
            verdict=GateVerdict.NO_GO,
            note="Sensibilidad máxima sintética.",
        ),
        sensitivity_indicator_layers=[
            _make_layer_result("ea_excl_ftv", "ea_indicador_excl_ftv", "MITECO", "Sensibilidad Ambiental", intersects=True, affected_area_m2=1000.0, severity=RestrictionSeverity.CONDITIONAL, verdict=GateVerdict.CONDICIONADO)
        ],
        biodiversity_and_forest_layers=[
            _make_layer_result("red_natura_2000", "RN2000:rn2000_2024", "IEPNB", "Biodiversidad", min_distance_m=8.07, severity=RestrictionSeverity.CONDITIONAL, verdict=GateVerdict.CONDICIONADO),
            _make_layer_result("mfe25_uso", "mfe25:mfe25_uso", "IEPNB", "Forestal", intersects=True, affected_area_m2=1350.0, severity=RestrictionSeverity.HARD_EXCLUSION, verdict=GateVerdict.CONDICIONADO),
        ],
        hydrology_layers=[_make_layer_result("dph_deslindado", "agua:DPH_Deslindado", "MITECO", "Hidrología")],
        drove_road_layers=[_make_layer_result("icv_vias_pecuarias_9", "ICV MapServer/9", "GVA_ICV", "Vías Pecuarias", min_distance_m=70.33)],
        drove_roads_detected=[
            DroveRoadEvaluation(
                name="Cañada de Benabal",
                source_layer="ICV MapServer/9",
                category="Cañada",
                legal_width_m=75.0,
                half_buffer_applied_m=37.5,
                geometry_type_official="LineString",
                distance_to_official_geom_m=70.33,
                distance_to_legal_band_m=32.83,
                official_geom_intersects_parcel=False,
                legal_band_intersects_parcel=False,
                band_affected_area_m2=0.0,
                band_affected_area_ha=0.0,
                is_canada_de_benabal=True,
                legal_status_note="Sin solape.",
            )
        ],
        canada_de_benabal_verified=True,
        benabal_band_overlap_m2=0.0,
        canada_de_benabal_summary="Verificada sintética.",
        raw_artifacts=[_make_dummy_artifact("ea_excl_ftv", "data/raw/phase1/dummy.json", source_agency="MITECO", sha_char="c")],
        state_layers_geojson_path=state_rel,
        drove_roads_bands_geojson_path=drove_rel,
    )
    gva_res = GvaScreeningResult(
        crs="EPSG:25830",
        search_buffer_m=2000.0,
        municipality_planning_classification="Torás: SNU-P",
        municipality_planning_zonification="ZRP-NA-MU",
        planning_layers=[_make_layer_result("gva_plan_clasificacion", "ms:Planeamiento.Clasificacion", "GVA_ICV", "Planeamiento", intersects=True, affected_area_m2=5000.0, severity=RestrictionSeverity.HARD_EXCLUSION, verdict=GateVerdict.CONDICIONADO)],
        forest_and_green_infra_layers=[_make_layer_result("gva_ivm_montes", "ms:IVM.Montes", "GVA_ICV", "Forestal", intersects=True, affected_area_m2=10000.0, severity=RestrictionSeverity.HARD_EXCLUSION, verdict=GateVerdict.NO_GO)],
        biodiversity_flood_and_wetlands_layers=[],
        heritage_and_landscape_layers=[],
        subparcel_b_forestry_check=SubparcelForestryCheck(
            cadastral_area_m2=1350.0,
            cadastral_area_ha=0.135,
            tfepatfor_affected_area_m2=0.0,
            ivm_montes_affected_area_m2=10000.0,
            ivr_montes_affected_area_m2=0.0,
            montes_conselleria_affected_area_m2=0.0,
            masas_forestales_affected_area_m2=0.0,
            mfe50_forest_affected_area_m2=1350.0,
            union_gva_forest_inside_parcel_m2=10000.0,
            union_gva_forest_inside_parcel_ha=1.0,
            official_forestry_classification="IVM.Montes",
            forestry_species_or_type="Pinar sintético",
            scale_discrepancy_warning=False,
            legal_implication_summary="Inviable.",
        ),
        raw_artifacts=[_make_dummy_artifact("gva_ivm_montes", "data/raw/phase1/gva.gml", source_agency="GVA_ICV", sha_char="d")],
        gva_layers_geojson_path=gva_p1_rel,
    )
    eia_res, val_res, gate1_res = evaluate_gate1_matrix(
        parcel_data=parcel_data,
        parcel_geometric_area_m2=10000.0,
        hard_exclusion_area_m2=10000.0,
        net_free_area_m2=0.0,
        state_screening=state_res,
        gva_screening=gva_res,
        combined_forest_union_area_m2=10000.0,
        combined_incompatible_planning_area_m2=5000.0,
    )
    phase1_tmp = Phase1Summary(
        cadastral_reference_20="12114A002001050000QP",
        crs_metric="EPSG:25830",
        parcel_geojson_path=parcel_rel,
        state_screening=state_res,
        gva_screening=gva_res,
        eia_assessment=eia_res,
        valencian_regulatory=val_res,
        gate1=gate1_res,
        raw_manifest_path="data/raw/phase1/manifest_phase1.json",
        exclusion_zones_geojson_path="data/processed/phase1_exclusion_zones_epsg25830.geojson",
        net_buildable_geojson_path="data/processed/phase1_net_buildable_epsg25830.geojson",
        interactive_map_html_path="reports/maps/01_afecciones_ambientales.html",
        didactic_report_md_path="reports/01_informe_fase1.md",
    )

    # Setbacks Fase 2
    setbacks_res = SetbacksAnalysisResult(
        crs="EPSG:25830",
        phase1_gate1_verdict=GateVerdict.NO_GO,
        phase1_net_free_area_m2=0.0,
        didactic_override_note="Estudio técnico-didáctico sintético pese a Gate 1 NO_GO.",
        cadastral_building_area_m2=20.0,
        cadastral_building_note="Construcción de 20.0 m² declarada en OVC sin huella vectorial en WFS INSPIRE.",
        mfe25_overlap_area_m2=1350.0,
        mfe50_overlap_area_m2=1350.0,
        mfe_union_area_m2=1350.0,
        scenario_b1=ScenarioEnvelopeMetrics(
            scenario_id="B1",
            scenario_name="Escenario B1 Sintético",
            parcel_gross_area_m2=10000.0,
            boundary_setback_m=5.0,
            road_setback_m=10.0,
            boundary_excluded_area_m2=1900.0,
            road_excluded_area_m2=450.0,
            mfe_forest_excluded_area_m2=0.0,
            net_area_m2=7650.0,
            net_area_ha=0.765,
            net_area_pct_of_parcel=76.5,
            polygon_count=1,
            is_empty=False,
            geojson_path=net_b1_rel,
        ),
        scenario_b2=ScenarioEnvelopeMetrics(
            scenario_id="B2",
            scenario_name="Escenario B2 Sintético",
            parcel_gross_area_m2=10000.0,
            boundary_setback_m=5.0,
            road_setback_m=10.0,
            boundary_excluded_area_m2=1900.0,
            road_excluded_area_m2=450.0,
            mfe_forest_excluded_area_m2=1350.0 if not empty_b2_layouts else 7650.0,
            net_area_m2=0.0 if empty_b2_layouts else 6300.0,
            net_area_ha=0.0 if empty_b2_layouts else 0.63,
            net_area_pct_of_parcel=0.0 if empty_b2_layouts else 63.0,
            polygon_count=0 if empty_b2_layouts else 1,
            is_empty=empty_b2_layouts,
            geojson_path=net_b2_rel,
        ),
        setbacks_geojson_path=setbacks_rel,
    )

    # Layouts
    b1_fix = _make_layout_scenario("B1_FIXED", envelope="B1", tracker=False, n_tables=20, usable_area_m2=7626.0, geojson_rel=b1_fix_rel)
    b1_trk = _make_layout_scenario("B1_TRACKER", envelope="B1", tracker=True, n_tables=22, usable_area_m2=7626.0, geojson_rel=b1_trk_rel)
    b2_fix = _make_layout_scenario(
        "B2_FIXED",
        envelope="B2",
        tracker=False,
        n_tables=0 if empty_b2_layouts else 16,
        usable_area_m2=0.0 if empty_b2_layouts else 6276.0,
        geojson_rel=b2_fix_rel,
    )
    b2_trk = _make_layout_scenario(
        "B2_TRACKER",
        envelope="B2",
        tracker=True,
        n_tables=0 if empty_b2_layouts else 18,
        usable_area_m2=0.0 if empty_b2_layouts else 6276.0,
        geojson_rel=b2_trk_rel,
    )
    rec_id = "B1_TRACKER" if empty_b2_layouts else "B2_TRACKER"
    layout_comp = LayoutComparisonResult(
        solstice_design_shading=SolsticeShadingAnalysis(
            latitude_deg=39.9452,
            solar_window_start_h=9.0,
            solar_window_end_h=15.0,
            min_solar_altitude_deg=14.0,
            noon_solar_altitude_deg=26.61,
            table_chord_m=4.576,
            tilt_deg=28.0,
            min_pitch_m=10.45,
            max_gcr_no_shading=0.4379,
        ),
        scenarios=[b1_fix, b1_trk, b2_fix, b2_trk],
        recommended_layout_id=rec_id,
        recommendation_note=f"Opción recomendada sintética: {rec_id}.",
    )

    # PVGIS sintético
    solar_res = PvgisSolarResourceResult(
        latitude_deg=39.9452,
        longitude_deg=-0.6817,
        elevation_pvgis_m=910.0,
        radiation_db="PVGIS-SARAH3",
        fixed_optimal=_make_pvcalc("fixed_optimal", "fixed", 37.0, -2.0, 1610.0, 2055.0),
        fixed_design=_make_pvcalc("fixed_design", "fixed", 28.0, 0.0, 1590.0, 2030.0),
        tracker_1axis=_make_pvcalc("tracker_1axis", "inclined_axis", 0.0, None, 1930.0, 2440.0),
        mrcalc_ghi=PvgisVariableStats(variable_name="GHI", years_count=19, start_year=2005, end_year=2023, mean_kwh_m2_yr=1730.0, std_kwh_m2_yr=50.0, std_pct=2.89, min_kwh_m2_yr=1640.0, max_kwh_m2_yr=1820.0),
        mrcalc_gii_opt=PvgisVariableStats(variable_name="GII_opt", years_count=19, start_year=2005, end_year=2023, mean_kwh_m2_yr=2055.0, std_kwh_m2_yr=74.0, std_pct=3.60, min_kwh_m2_yr=1945.0, max_kwh_m2_yr=2180.0),
        mrcalc_gii_design=PvgisVariableStats(variable_name="GII_design", years_count=19, start_year=2005, end_year=2023, mean_kwh_m2_yr=2030.0, std_kwh_m2_yr=70.0, std_pct=3.45, min_kwh_m2_yr=1925.0, max_kwh_m2_yr=2155.0),
        mrcalc_dni=PvgisVariableStats(variable_name="DNI", years_count=19, start_year=2005, end_year=2023, mean_kwh_m2_yr=2040.0, std_kwh_m2_yr=105.0, std_pct=5.15, min_kwh_m2_yr=1860.0, max_kwh_m2_yr=2230.0),
        horizon_points_count=49,
        horizon_max_deg=4.5,
        horizon_mean_deg=2.1,
        horizon_profile=[PvgisHorizonPoint(azimuth_deg=0.0, horizon_height_deg=2.1)],
        tmy_hours_count=8760,
        tmy_file_path="data/raw/phase2/pvgis/pvgis_tmy_8760h.json",
        raw_artifacts=[
            _make_dummy_artifact(f"pvgis_{i}", f"data/raw/phase2/pvgis/f{i}.json", sha_char=str(i))
            for i in range(1, 7)
        ],
    )

    # Red y evacuación sintética
    grid_res = GridAndEvacuationResult(
        crs="EPSG:25830",
        osm_search_radius_m=15000.0,
        gva_search_radius_m=20000.0,
        osm_substations_count=1,
        osm_at_lines_count=0,
        osm_mt_lines_cables_count=1,
        gva_fv_counts_by_stage={"Explotacion": 0 if empty_gva_fv else 1, "Tramitacion": 0},
        nearest_osm_substation=GridAssetSummary(source="OSM", asset_category="substation", stage_or_tag="power=substation", name="SE Sintética 220 kV", voltage_kv=220.0, distance_m=3200.0),
        nearest_osm_mt_line=GridAssetSummary(source="OSM", asset_category="line_mt", stage_or_tag="power=minor_line", name="Línea MT Sintética", voltage_kv=20.0, distance_m=1450.0),
        nearest_gva_expedientes=[] if empty_gva_fv else [
            GridAssetSummary(source="GVA_2601", asset_category="pv_plant", stage_or_tag="Explotacion", name="PFV Ejemplo Sintética", power_mw=2.5, distance_m=2800.0)
        ],
        capacity_status=GridCapacityStatus.CONSULTA_PORTAL_REQUERIDA,
        available_capacity_mw=None,
        capacity_note="Requiere consulta formal i-DE / REE bajo RD 1183/2020 y Circular 1/2021 CNMC.",
        evacuation_mt_option=EvacuationCorridorOption(
            option_id="MT_DISTRIBUTION",
            target_description="Línea MT OSM way/1001",
            target_voltage_kv=20.0,
            line_length_m=1450.0,
            corridor_buffer_m=5.0,
            corridor_area_m2=14578.5,
            exceeds_phase1_2km_buffer=False,
            crossed_phase1_layers=["Cañada de Benabal"],
            crosses_canada_de_benabal_band=True,
            crosses_rn2000=False,
            crosses_forest_ivm_or_mfe=False,
            required_crossing_permits=["Autorización de cruzamiento Cañada de Benabal"],
        ),
        evacuation_at_option=None,
        grid_infra_geojson_path=grid_rel,
        gva_fv_geojson_path=gva_fv_rel,
        evacuation_corridor_geojson_path=corridor_rel,
        raw_artifacts=[_make_dummy_artifact("osm_tile_0", "data/raw/phase2/osm/t0.json", source_agency="OSM", sha_char="e")],
    )

    estimates = compute_preliminary_energy_estimates(layout_comp, solar_res)
    gate2 = evaluate_gate2_matrix(
        layout_comp,
        solar_res,
        grid_res,
        inherited_phase1_verdict=phase1_tmp.gate1.overall_verdict,
        inherited_phase1_net_free_area_m2=phase1_tmp.gate1.net_free_area_after_phase1_m2,
        preliminary_energy_estimates=estimates,
        setbacks=setbacks_res,
    )
    manifest_rel = "data/raw/phase2/manifest_phase2.json"
    (tmp_path / manifest_rel).write_text(
        json.dumps({"total_artifacts": 7, "pvgis_artifacts_count": 6, "grid_artifacts_count": 1}, indent=2),
        encoding="utf-8",
    )

    phase2_tmp = Phase2Summary(
        cadastral_reference_20="12114A002001050000QP",
        crs_metric="EPSG:25830",
        parcel_geojson_path=parcel_rel,
        setbacks=setbacks_res,
        layout_comparison=layout_comp,
        solar_resource=solar_res,
        grid_and_evacuation=grid_res,
        preliminary_energy_estimates=estimates,
        gate2=gate2,
        raw_manifest_path=manifest_rel,
        interactive_map_html_path="reports/maps/02_red_recurso_layout.html",
        didactic_report_md_path="reports/02_informe_fase2.md",
    )
    return phase0_tmp, phase1_tmp, phase2_tmp


@pytest.mark.rf("RF-025")
def test_rf025_render_phase2_map_tmp_path_and_epsg4326(tmp_path: Path) -> None:
    """Verifica render_phase2_map en tmp_path con todas las capas y reproyección exclusiva a EPSG:4326."""
    _, _, phase2_tmp = _build_synthetic_phase2_repo(tmp_path, include_phase1_reference_geojsons=True)

    out_html = render_phase2_map(phase2_tmp, tmp_path)

    assert out_html == (tmp_path / "reports" / "maps" / "02_red_recurso_layout.html").resolve()
    assert out_html.is_file()
    html_text = out_html.read_text(encoding="utf-8")
    assert len(html_text) > 5000

    # Capas base y control de capas
    assert "pnoa" in html_text.lower() or "oi.orthoimagecoverage" in html_text.lower()
    assert "openstreetmap" in html_text.lower()
    assert "L.control.layers" in html_text

    # Capas temáticas de Fase 2 y referencias de Fase 1
    for expected_token in (
        "12114A002001050000QP",
        "B1",
        "B2",
        "MFE",
        "B2_TRACKER",
        "B1_FIXED",
        "Centro de Transformación",
        "OSM",
        "2601_Fotovoltaicas",
        "Evacuación",
        "Cañada de Benabal",
        "RN2000",
        "CONDICIONADO",
        "NO_GO",
        "7.650,00",
        "6.300,00",
        "1.450,00",
        "-0.68",
        "39.94",
    ):
        json_escaped = json.dumps(expected_token)[1:-1]
        assert expected_token in html_text or json_escaped in html_text, (
            f"Falta elemento esperado en HTML de Fase 2: {expected_token}"
        )


@pytest.mark.rf("RF-025")
def test_rf025_render_phase2_map_requires_parcel_geojson(tmp_path: Path) -> None:
    """Exige explícitamente parcel_geojson_path en EPSG:25830 para centrar y renderizar el mapa."""
    _, _, phase2_tmp = _build_synthetic_phase2_repo(tmp_path)
    (tmp_path / phase2_tmp.parcel_geojson_path).unlink()

    with pytest.raises(FileNotFoundError):
        render_phase2_map(phase2_tmp, tmp_path)


@pytest.mark.rf("RF-025")
def test_rf025_render_phase2_map_handles_empty_layouts_and_missing_phase1_refs(tmp_path: Path) -> None:
    """Tolera B2 con 0 mesas, capas GVA vacías y ausencia de GeoJSON opcionales de Fase 1 en tmp_path."""
    _, _, phase2_tmp = _build_synthetic_phase2_repo(
        tmp_path,
        include_phase1_reference_geojsons=False,
        empty_b2_layouts=True,
        empty_gva_fv=True,
    )

    out_html = render_phase2_map(phase2_tmp, tmp_path)
    assert out_html.is_file()
    html_text = out_html.read_text(encoding="utf-8")
    assert "0 elementos / vacío" in html_text or "0 elementos / vac\\u00edo" in html_text
    assert "B1_TRACKER" in html_text
    assert "NO_GO" in html_text


@pytest.mark.rf("RF-025")
def test_rf025_phase2_reporting_never_runs_metric_ops_after_4326_reprojection(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Garantiza que no se calculan áreas, longitudes ni buffers tras reproyectar a EPSG:4326."""
    _, _, phase2_tmp = _build_synthetic_phase2_repo(tmp_path, include_phase1_reference_geojsons=True)

    orig_to_crs = gpd.GeoDataFrame.to_crs
    orig_geom_area = gpd.GeoSeries.area.fget
    orig_geom_length = gpd.GeoSeries.length.fget
    orig_buffer = gpd.GeoSeries.buffer

    def _guarded_area(self: gpd.GeoSeries):
        if self.crs is not None and str(self.crs).upper() == "EPSG:4326":
            raise AssertionError("Prohibido calcular .area en EPSG:4326")
        return orig_geom_area(self)

    def _guarded_length(self: gpd.GeoSeries):
        if self.crs is not None and str(self.crs).upper() == "EPSG:4326":
            raise AssertionError("Prohibido calcular .length en EPSG:4326")
        return orig_geom_length(self)

    def _guarded_buffer(self: gpd.GeoSeries, *args: Any, **kwargs: Any):
        if self.crs is not None and str(self.crs).upper() == "EPSG:4326":
            raise AssertionError("Prohibido calcular .buffer en EPSG:4326")
        return orig_buffer(self, *args, **kwargs)

    monkeypatch.setattr(gpd.GeoSeries, "area", property(_guarded_area))
    monkeypatch.setattr(gpd.GeoSeries, "length", property(_guarded_length))
    monkeypatch.setattr(gpd.GeoSeries, "buffer", _guarded_buffer)
    monkeypatch.setattr(gpd.GeoDataFrame, "to_crs", orig_to_crs)

    out_html = render_phase2_map(phase2_tmp, tmp_path)
    assert out_html.is_file()


@pytest.mark.rf("RF-025")
def test_rf025_generate_phase2_didactic_report_tmp_path_synthetic_and_empty_handling(
    tmp_path: Path,
) -> None:
    """Verifica el informe didáctico de Fase 2 en escenario sintético, conceptos y manejo de vacíos."""
    phase0_tmp, phase1_tmp, phase2_tmp = _build_synthetic_phase2_repo(
        tmp_path,
        include_phase1_reference_geojsons=False,
        empty_b2_layouts=True,
        empty_gva_fv=True,
    )

    out_md = generate_phase2_didactic_report(phase0_tmp, phase1_tmp, phase2_tmp, tmp_path)
    assert out_md == (tmp_path / "reports" / "02_informe_fase2.md").resolve()
    assert out_md.is_file()
    md = out_md.read_text(encoding="utf-8")

    # Conceptos técnicos clave obligatorios
    required_concepts = [
        "12114A002001050000QP",
        "EPSG:25830",
        "retranqueo",
        "pitch",
        "GCR",
        "21 de diciembre",
        "backtracking",
        "DC/AC",
        "GHI",
        "DNI",
        "GII",
        "MRcalc",
        "TMY",
        "8.760",
        "i-DE",
        "REE",
        "RD 1183/2020",
        "2601_Fotovoltaicas",
        "CONSULTA_PORTAL_REQUERIDA",
        "0 elementos / vacío",
        "NO_GO",
        "CONDICIONADO",
    ]
    for token in required_concepts:
        assert token.lower() in md.lower(), f"Falta concepto didáctico en informe sintético: {token}"

    # Valores sintéticos presentes y sin fuga de cifras o nombres reales de Torás
    assert "Camino Sintético Test" in md
    assert "Carretera de la Estación" not in md
    assert "7.650,00" in md
    assert "1.450,00" in md
    assert "4.159,77" not in md
    assert "3.004,09" not in md


@pytest.mark.rf("RF-025")
def test_rf025_real_parcel_map_and_didactic_report_integration() -> None:
    """Integración real: genera mapa HTML e informe didáctico Fase 2 trazables al 100 % sin alterar entradas."""
    processed = REPO_ROOT / "data" / "processed"
    phase0_path = processed / "phase0_summary.json"
    phase1_path = processed / "phase1_summary.json"
    phase2_path = processed / "phase2_summary.json"
    assert phase0_path.is_file()
    assert phase1_path.is_file()
    assert phase2_path.is_file()

    protected_inputs = [
        phase0_path,
        phase1_path,
        phase2_path,
        processed / "phase2_setbacks_summary.json",
        processed / "phase2_layout_comparison.json",
        processed / "phase2_pvgis_resource.json",
        processed / "phase2_grid_evacuation.json",
        REPO_ROOT / "data" / "raw" / "phase2" / "manifest_phase2.json",
        processed / "phase2_setbacks_epsg25830.geojson",
        processed / "phase2_net_b1_epsg25830.geojson",
        processed / "phase2_net_b2_epsg25830.geojson",
        processed / "phase2_layout_b1_fixed_epsg25830.geojson",
        processed / "phase2_layout_b1_tracker_epsg25830.geojson",
        processed / "phase2_layout_b2_fixed_epsg25830.geojson",
        processed / "phase2_layout_b2_tracker_epsg25830.geojson",
        processed / "phase2_grid_infra_epsg25830.geojson",
        processed / "phase2_gva_fv_epsg25830.geojson",
        processed / "phase2_evacuation_corridor_epsg25830.geojson",
    ]
    hashes_before = {p: compute_sha256(p) for p in protected_inputs}

    phase0_summary = Phase0Summary.model_validate_json(phase0_path.read_text(encoding="utf-8"))
    phase1_summary = Phase1Summary.model_validate_json(phase1_path.read_text(encoding="utf-8"))
    phase2_summary = Phase2Summary.model_validate_json(phase2_path.read_text(encoding="utf-8"))

    # 1. Mapa interactivo real
    map_path = render_phase2_map(phase2_summary, REPO_ROOT)
    assert map_path == (REPO_ROOT / phase2_summary.interactive_map_html_path).resolve()
    assert map_path.is_file()

    html_text = map_path.read_text(encoding="utf-8")
    assert len(html_text) > 25000
    assert "OI.OrthoimageCoverage" in html_text or "pnoa-ma" in html_text.lower()
    assert "openstreetmap" in html_text.lower()
    assert "L.control.layers" in html_text
    for expected in (
        "12114A002001050000QP",
        "NO_GO",
        "CONDICIONADO",
        "B2_TRACKER",
        "4.159,77",
        "3.496,78",
        "211,12",
        "3.004,09",
        "4.708,86",
        "CONSULTA_PORTAL_REQUERIDA",
        "Alt Palància",
        "Cañada de Benabal",
        "Subestación El Campo",
        "39.94",
        "-0.68",
    ):
        alt_escaped = json.dumps(expected)[1:-1]
        assert expected in html_text or alt_escaped in html_text, f"Falta en mapa HTML real: {expected}"

    # 2. Informe didáctico real
    report_path = generate_phase2_didactic_report(phase0_summary, phase1_summary, phase2_summary, REPO_ROOT)
    assert report_path == (REPO_ROOT / phase2_summary.didactic_report_md_path).resolve()
    assert report_path.is_file()

    md = report_path.read_text(encoding="utf-8")
    assert len(md) > 6000

    required_concepts = [
        "Retranqueo",
        "B1",
        "B2",
        "MFE25",
        "MFE50",
        "21 de diciembre",
        "pitch",
        "GCR",
        "backtracking",
        "DC/AC",
        "Centro de Transformación",
        "GHI",
        "DNI",
        "GII",
        "MRcalc",
        "TMY",
        "8.760",
        "i-DE",
        "REE",
        "RD 1183/2020",
        "Circular 1/2021",
        "2601_Fotovoltaicas",
        "CONSULTA_PORTAL_REQUERIDA",
        "Gate 1",
        "Gate 2",
    ]
    for concept in required_concepts:
        assert concept in md, f"Falta concepto obligatorio en informe real: {concept}"

    required_numbers = [
        "12114A002001050000QP",
        "6.854,64",
        "4.159,77",
        "60,69",
        "3.496,78",
        "51,01",
        "2.569,38",
        "125,49",
        "662,99",
        "1.458,55",
        "20,0",
        "10,45",
        "0,4380",
        "67,67",
        "251,72",
        "203,00",
        "211,12",
        "0,1759",
        "1.603,26",
        "1.582,93",
        "1.919,42",
        "1.723,67",
        "2,99",
        "5,32",
        "405,23",
        "3.004,09",
        "4.708,86",
        "4.758,76",
        "72",
    ]
    for num_str in required_numbers:
        assert num_str in md, f"Falta cifra trazable a phase2_summary.json: {num_str}"

    for crit in phase2_summary.gate2.criteria:
        assert crit.criterion_name in md
        assert crit.verdict.value in md

    # 3. Cero modificación de artefactos previos
    for p, expected_hash in hashes_before.items():
        assert compute_sha256(p) == expected_hash, f"Se modificó un archivo previo protegido: {p}"
