"""Tests TDD para T1.5: Mapa Interactivo de Afecciones e Informe Didáctico de Fase 1 (RF-014)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List

import geopandas as gpd
import pytest
from shapely.geometry import LineString, Polygon

from fv_dani.regulatory.gate1_matrix import evaluate_gate1_matrix
from fv_dani.regulatory.ogc_clients import compute_sha256
from fv_dani.regulatory.phase1_reporting import (
    generate_phase1_didactic_report,
    render_phase1_map,
)
from fv_dani.schemas import (
    CadastralParcelData,
    DroveRoadEvaluation,
    GateVerdict,
    GvaScreeningResult,
    LayerScreeningResult,
    MitecoSensitivityResult,
    Phase0Summary,
    Phase1Summary,
    RawLayerArtifact,
    RestrictionSeverity,
    StateScreeningResult,
    SubparcelForestryCheck,
    WmsSensitivitySample,
)


REPO_ROOT = Path(__file__).resolve().parents[1]


def _make_synthetic_parcel_data(
    *,
    area_m2: float = 10000.0,
    parcel_geojson_path: str = "data/processed/custom_parcel_epsg25830.geojson",
    with_subparcel_b: bool = True,
    municipality_name: str = "TORAS",
    municipality_ine_code: str = "12114",
) -> CadastralParcelData:
    subparcels = [
        {
            "subparcel_code": "a",
            "crop_code": "F-",
            "crop_description": "FRUTALES SECANO",
            "productive_intensity": 0,
            "area_m2": area_m2 - (1402.0 if with_subparcel_b else 0.0),
            "area_ha": round((area_m2 - (1402.0 if with_subparcel_b else 0.0)) / 10000.0, 4),
        }
    ]
    if with_subparcel_b:
        subparcels.append(
            {
                "subparcel_code": "b",
                "crop_code": "MM",
                "crop_description": "PINAR MADERABLE",
                "productive_intensity": 0,
                "area_m2": 1402.0,
                "area_ha": 0.1402,
            }
        )
    return CadastralParcelData(
        cadastral_reference_20="12114A002001050000QP",
        cadastral_reference_14="12114A00200105",
        autonomous_community="Comunitat Valenciana",
        province_name="CASTELLÓN",
        province_code="12",
        municipality_name=municipality_name,
        municipality_catastro_code=municipality_ine_code[-3:],
        municipality_ine_code=municipality_ine_code,
        polygon_number="002",
        parcel_number="00105",
        paraje_name="LLANO",
        land_class="Rústico",
        main_use="Agrario",
        cadastral_area_m2=area_m2,
        cadastral_area_ha=round(area_m2 / 10000.0, 6),
        geometric_area_m2=area_m2,
        geometric_area_ha=round(area_m2 / 10000.0, 6),
        area_discrepancy_pct=0.0,
        perimeter_m=400.0,
        centroid_epsg25830_x=698050.0,
        centroid_epsg25830_y=4424250.0,
        centroid_epsg4326_lon=-0.6817,
        centroid_epsg4326_lat=39.9452,
        bbox_epsg25830=[698000.0, 4424200.0, 698100.0, 4424300.0],
        subparcels=subparcels,
        raw_ovc_json_path="data/raw/catastro/ovc.json",
        raw_wfs_gml_path="data/raw/catastro/wfs.gml",
        processed_geojson_path=parcel_geojson_path,
    )


def _dummy_artifact(layer_key: str, raw_file_path: str) -> RawLayerArtifact:
    return RawLayerArtifact(
        layer_key=layer_key,
        layer_name=layer_key,
        source_agency="TEST",
        service_type="WFS_GEOJSON",
        endpoint_url="https://example.test/wfs",
        raw_file_path=raw_file_path,
        sha256="a" * 64,
        downloaded_at_utc="2026-11-18T12:00:00+00:00",
        http_status=200,
        feature_count=1,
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
    min_distance_m: float | None = None,
    severity: RestrictionSeverity = RestrictionSeverity.NONE,
    verdict: GateVerdict = GateVerdict.GO,
    intersecting_attributes: List[Dict[str, Any]] | None = None,
    nearby_attributes: List[Dict[str, Any]] | None = None,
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
        intersecting_attributes=intersecting_attributes or [],
        nearby_attributes=nearby_attributes or [],
        raw_artifact_paths=[],
    )


def _build_tmp_phase1_scenario(
    tmp_path: Path,
    *,
    net_free_m2: float = 7500.0,
    hard_excl_m2: float = 2500.0,
    scale_discrepancy_warning: bool = True,
    municipality_name: str = "TORAS",
    municipality_ine_code: str = "12114",
    rn2000_name: str = "Alt Palància",
    rn2000_code: str = "ES5223005",
    rn2000_m2: float = 0.0,
) -> tuple[Phase0Summary, Phase1Summary]:
    """Crea un repositorio aislado en tmp_path con GeoJSONs en EPSG:25830 y contratos válidos."""
    (tmp_path / "data" / "processed").mkdir(parents=True, exist_ok=True)
    (tmp_path / "data" / "raw" / "phase1").mkdir(parents=True, exist_ok=True)

    parcel_rel = "data/processed/custom_parcel_epsg25830.geojson"
    excl_rel = "data/processed/phase1_exclusion_zones_epsg25830.geojson"
    net_rel = "data/processed/phase1_net_buildable_epsg25830.geojson"
    state_layers_rel = "data/processed/phase1_state_layers_epsg25830.geojson"
    drove_bands_rel = "data/processed/phase1_drove_roads_bands_epsg25830.geojson"
    gva_layers_rel = "data/processed/phase1_gva_layers_epsg25830.geojson"

    parcel_poly = Polygon(
        [(698000.0, 4424200.0), (698100.0, 4424200.0), (698100.0, 4424300.0), (698000.0, 4424300.0)]
    )
    gpd.GeoDataFrame(
        [{"cadastral_reference_20": "12114A002001050000QP", "geometry": parcel_poly}],
        geometry="geometry",
        crs="EPSG:25830",
    ).to_file(tmp_path / parcel_rel, driver="GeoJSON")

    if hard_excl_m2 > 0.0:
        excl_poly = (
            parcel_poly
            if net_free_m2 == 0.0
            else Polygon([(698000.0, 4424200.0), (698050.0, 4424200.0), (698050.0, 4424250.0), (698000.0, 4424250.0)])
        )
        gpd.GeoDataFrame(
            [
                {
                    "layer_key": "mfe25_uso",
                    "layer_title": "Mapa Forestal de España MFE25 (Usos Forestales)",
                    "source_provider": "IEPNB",
                    "category": "Forestal",
                    "area_m2": hard_excl_m2,
                    "area_ha": round(hard_excl_m2 / 10000.0, 6),
                    "geometry": excl_poly,
                }
            ],
            geometry="geometry",
            crs="EPSG:25830",
        ).to_file(tmp_path / excl_rel, driver="GeoJSON")
    else:
        gpd.GeoDataFrame(columns=["geometry"], geometry="geometry", crs="EPSG:25830").to_file(
            tmp_path / excl_rel, driver="GeoJSON"
        )

    if net_free_m2 > 0.0:
        net_poly = parcel_poly.difference(
            Polygon([(698000.0, 4424200.0), (698050.0, 4424200.0), (698050.0, 4424250.0), (698000.0, 4424250.0)])
        )
        gpd.GeoDataFrame(
            [
                {
                    "zone_id": 1,
                    "area_m2": net_free_m2,
                    "area_ha": round(net_free_m2 / 10000.0, 6),
                    "pct_of_parcel": round((net_free_m2 / 10000.0) * 100.0, 2),
                    "geometry": net_poly,
                }
            ],
            geometry="geometry",
            crs="EPSG:25830",
        ).to_file(tmp_path / net_rel, driver="GeoJSON")
    else:
        # Simula el caso real de 0 entidades con esquema mínimo (solo geometry)
        gpd.GeoDataFrame(columns=["geometry"], geometry="geometry", crs="EPSG:25830").to_file(
            tmp_path / net_rel, driver="GeoJSON"
        )

    # Capas del entorno 2.000 m: RN2000 LIC Alt Palància a 8,07 m, MITECO excl, MFE25, vía pecuaria Cañada de Benabal
    rn2000_poly = Polygon(
        [(698108.07, 4424200.0), (698208.07, 4424200.0), (698208.07, 4424300.0), (698108.07, 4424300.0)]
    )
    vp_line = LineString([(698170.33, 4424150.0), (698170.33, 4424350.0)])
    vp_band = vp_line.buffer(37.5)
    miteco_excl_poly = Polygon(
        [(698050.0, 4424250.0), (698100.0, 4424250.0), (698100.0, 4424300.0), (698050.0, 4424300.0)]
    )
    gpd.GeoDataFrame(
        [
            {
                "layer_key": "red_natura_2000",
                "layer_title": "Red Natura 2000 (LIC/ZEC/ZEPA)",
                "source_provider": "IEPNB",
                "category": "Biodiversidad",
                "feature_name": rn2000_name,
                "restriction_severity": "CONDITIONAL",
                "geometry": rn2000_poly,
            },
            {
                "layer_key": "ea_excl_ftv",
                "layer_title": "Indicador Exclusión Fotovoltaica MITECO",
                "source_provider": "MITECO",
                "category": "Sensibilidad Ambiental",
                "feature_name": "ind_15_cam_sant",
                "restriction_severity": "CONDITIONAL",
                "geometry": miteco_excl_poly,
            },
            {
                "layer_key": "icv_vias_pecuarias_9",
                "layer_title": "Vías Pecuarias Comunitat Valenciana (ICV MapServer/9)",
                "source_provider": "GVA_ICV",
                "category": "Vías Pecuarias",
                "feature_name": "Cañada de Benabal",
                "restriction_severity": "NONE",
                "geometry": vp_line,
            },
        ],
        geometry="geometry",
        crs="EPSG:25830",
    ).to_file(tmp_path / state_layers_rel, driver="GeoJSON")

    gpd.GeoDataFrame(
        [
            {
                "name": "Cañada de Benabal",
                "source_layer": "ICV MapServer/9",
                "category": "Cañada",
                "legal_width_m": 75.0,
                "half_buffer_applied_m": 37.5,
                "is_canada_de_benabal": True,
                "geometry": vp_band,
            }
        ],
        geometry="geometry",
        crs="EPSG:25830",
    ).to_file(tmp_path / drove_bands_rel, driver="GeoJSON")

    gpd.GeoDataFrame(
        [
            {
                "layer_key": "gva_plan_clasificacion",
                "layer_title": "ms:Planeamiento.Clasificacion",
                "source_provider": "GVA_ICV",
                "category": "Planeamiento y Usos del Suelo",
                "feature_name": "Torás | SNU-P | ZRP-NA-MU",
                "restriction_severity": "HARD_EXCLUSION",
                "geometry": Polygon(
                    [(698000.0, 4424200.0), (698050.0, 4424200.0), (698050.0, 4424250.0), (698000.0, 4424250.0)]
                ),
            }
        ],
        geometry="geometry",
        crs="EPSG:25830",
    ).to_file(tmp_path / gva_layers_rel, driver="GeoJSON")

    real_phase0 = Phase0Summary.model_validate_json(
        (REPO_ROOT / "data" / "processed" / "phase0_summary.json").read_text(encoding="utf-8")
    )
    parcel_data = _make_synthetic_parcel_data(
        area_m2=10000.0,
        parcel_geojson_path=parcel_rel,
        with_subparcel_b=True,
    )
    phase0_tmp = real_phase0.model_copy(update={"parcel": parcel_data})

    wms_samples = [
        WmsSensitivitySample(
            sample_label="centroide",
            x_epsg25830=698050.0,
            y_epsg25830=4424250.0,
            status="OK",
            gray_index=2,
            class_label="Alta",
            sensitivity_index_value=5000.0,
        )
    ]
    miteco_sens = MitecoSensitivityResult(
        worst_gray_index=2,
        worst_class_label="Alta",
        sensitivity_index_max=5000.0,
        samples=wms_samples,
        exclusion_indicators_intersecting=["ind_15_cam_sant"],
        weighted_indicators_intersecting=["ind_4_zpa"],
        verdict=GateVerdict.CONDICIONADO,
        note="Sensibilidad Alta en cuadrante de prueba.",
    )
    drove_eval = DroveRoadEvaluation(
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
        legal_status_note="Sin solape con la parcela (distancia a banda legal: 32.83 m).",
    )
    state_res = StateScreeningResult(
        crs="EPSG:25830",
        search_buffer_m=2000.0,
        miteco_sensitivity=miteco_sens,
        sensitivity_indicator_layers=[
            _make_layer_result(
                "ea_excl_ftv",
                "evaluacionambiental:ea_indicador_excl_ftv",
                "MITECO",
                "Sensibilidad Ambiental",
                intersects=True,
                affected_area_m2=2500.0,
                severity=RestrictionSeverity.CONDITIONAL,
                verdict=GateVerdict.CONDICIONADO,
                intersecting_attributes=[{"ind_15_cam_sant": 1}],
            ),
            _make_layer_result(
                "ea_pond_ftv",
                "evaluacionambiental:ea_indicador_pond_ftv",
                "MITECO",
                "Sensibilidad Ambiental",
                intersects=True,
                affected_area_m2=10000.0,
                severity=RestrictionSeverity.CONDITIONAL,
                verdict=GateVerdict.CONDICIONADO,
                intersecting_attributes=[{"ind_4_zpa": 1}],
            ),
        ],
        biodiversity_and_forest_layers=[
            _make_layer_result(
                "red_natura_2000",
                "RN2000:rn2000_2024",
                "IEPNB",
                "Biodiversidad",
                min_distance_m=8.07,
                severity=RestrictionSeverity.CONDITIONAL,
                verdict=GateVerdict.CONDICIONADO,
                nearby_attributes=[{"nombre": "Alt Palància", "id_ref": "ES5223005", "desc_figura": "LIC/ZEC", "superficie_ha": 26281.87, "_distance_m": 8.07}],
            ),
            _make_layer_result("enp", "ENP:enp_2024", "IEPNB", "Biodiversidad"),
            _make_layer_result("ibas", "espacios_protegidos:ibas", "IEPNB", "Biodiversidad"),
            _make_layer_result("propiedad_montes", "propiedad_montes:propiedad_montes_2025", "IEPNB", "Forestal", min_distance_m=35.33),
            _make_layer_result(
                "mfe25_uso",
                "mfe25:mfe25_uso",
                "IEPNB",
                "Forestal",
                intersects=hard_excl_m2 > 0,
                affected_area_m2=hard_excl_m2 if net_free_m2 > 0 else 1391.79,
                severity=RestrictionSeverity.HARD_EXCLUSION if hard_excl_m2 > 0 else RestrictionSeverity.NONE,
                verdict=GateVerdict.CONDICIONADO if hard_excl_m2 > 0 else GateVerdict.GO,
                intersecting_attributes=[{"nb_tipestr": "Superficies arboladas quemadas"}] if hard_excl_m2 > 0 else [],
            ),
        ],
        hydrology_layers=[
            _make_layer_result("dph_deslindado", "agua:DPH_Deslindado", "MITECO", "Hidrología"),
            _make_layer_result("dph_estimado", "agua:DPH_Estimado", "MITECO", "Hidrología"),
            _make_layer_result("snczi_zfp", "agua:ZI_Laminas_ZFP", "MITECO", "Hidrología"),
            _make_layer_result("snczi_q10", "agua:Zi_laminas_q10", "MITECO", "Hidrología"),
            _make_layer_result("snczi_q100", "agua:Zi_laminas_q100", "MITECO", "Hidrología"),
            _make_layer_result("snczi_q500", "agua:Zi_laminas_q500", "MITECO", "Hidrología"),
            _make_layer_result("rios_mdt100", "agua:rios_mdt100", "MITECO", "Hidrología"),
        ],
        drove_road_layers=[
            _make_layer_result("vias_pecuarias", "vias_pecuarias:rgvp_2024", "IEPNB", "Vías Pecuarias", min_distance_m=70.33),
            _make_layer_result("icv_vias_pecuarias_9", "tm_medio_ambiente/forestal/MapServer/9", "GVA_ICV", "Vías Pecuarias", min_distance_m=70.33),
        ],
        drove_roads_detected=[drove_eval],
        canada_de_benabal_verified=True,
        benabal_band_overlap_m2=0.0,
        canada_de_benabal_summary="Verificada en ICV MapServer/9 como 'Cañada de Benabal' (distancia a banda legal: 32.83 m).",
        raw_artifacts=[_dummy_artifact("ea_excl_ftv", "data/raw/phase1/dummy.json")],
        state_layers_geojson_path=state_layers_rel,
        drove_roads_bands_geojson_path=drove_bands_rel,
    )

    gva_forest_m2 = 0.0 if scale_discrepancy_warning else hard_excl_m2
    gva_res = GvaScreeningResult(
        crs="EPSG:25830",
        search_buffer_m=2000.0,
        municipality_planning_classification="Torás: SNU-P (Plan general, exp. 20180054)",
        municipality_planning_zonification="Torás: ZRP-NA-MU (Zona rural protegida municipal)",
        planning_layers=[
            _make_layer_result(
                "gva_plan_clasificacion",
                "ms:Planeamiento.Clasificacion",
                "GVA_ICV",
                "Planeamiento y Usos del Suelo",
                intersects=True,
                affected_area_m2=2500.0,
                severity=RestrictionSeverity.HARD_EXCLUSION,
                verdict=GateVerdict.CONDICIONADO,
            ),
            _make_layer_result("gva_ivm_urbano", "ms:IVM.Urbano", "GVA_ICV", "Planeamiento y Usos del Suelo"),
        ],
        forest_and_green_infra_layers=[
            _make_layer_result("gva_ivr_tfepatfor", "ms:IVR.TFEPATFOR", "GVA_ICV", "Forestal y PATFOR"),
            _make_layer_result(
                "gva_ivm_montes",
                "ms:IVM.Montes",
                "GVA_ICV",
                "Forestal y PATFOR",
                intersects=not scale_discrepancy_warning,
                affected_area_m2=gva_forest_m2,
                severity=RestrictionSeverity.HARD_EXCLUSION if not scale_discrepancy_warning else RestrictionSeverity.NONE,
                verdict=GateVerdict.NO_GO if gva_forest_m2 >= 8000 else GateVerdict.GO,
            ),
            _make_layer_result("gva_ivr_montes", "ms:IVR.Montes", "GVA_ICV", "Forestal y PATFOR", min_distance_m=35.33),
            _make_layer_result("gva_forestal_montes_conselleria_25", "forestal/MapServer/25 (Montes Conselleria)", "GVA_ICV", "Forestal y PATFOR", min_distance_m=35.33),
            _make_layer_result("gva_forestal_masas_49", "forestal/MapServer/49 (Masas forestales)", "GVA_ICV", "Forestal y PATFOR"),
            _make_layer_result("gva_forestal_mfe50_41", "forestal/MapServer/41 (MFE50 Forestal)", "GVA_ICV", "Forestal y PATFOR"),
        ],
        biodiversity_flood_and_wetlands_layers=[
            _make_layer_result("gva_ivm_rn2000", "ms:IVM.RN2000", "GVA_ICV", "Biodiversidad y Humedales GVA", min_distance_m=8.07),
            _make_layer_result("gva_ivm_enp", "ms:IVM.ENP", "GVA_ICV", "Biodiversidad y Humedales GVA"),
            _make_layer_result("gva_ivm_humedales", "ms:IVM.Humedales", "GVA_ICV", "Biodiversidad y Humedales GVA"),
            _make_layer_result("gva_ivr_inundacion", "ms:IVR.Inundacion", "GVA_ICV", "Inundabilidad PATRICOVA y Cauces", min_distance_m=1065.06),
            _make_layer_result("gva_ot_patricova_1_4", "ordenacion_territorial/MapServer/4 (PATRICOVA Peligrosidad 1)", "GVA_ICV", "Inundabilidad PATRICOVA y Cauces"),
            _make_layer_result("gva_ot_cauces_3", "ordenacion_territorial/MapServer/3 (Red de Cauces PATRICOVA)", "GVA_ICV", "Inundabilidad PATRICOVA y Cauces", min_distance_m=696.84),
        ],
        heritage_and_landscape_layers=[
            _make_layer_result("gva_ivm_cultural", "ms:IVM.CulturalPol", "GVA_ICV", "Patrimonio, Paisaje y Conectividad"),
            _make_layer_result("gva_ivr_bic_entornos", "ms:IVR.Cultura.BIC.Entornos", "GVA_ICV", "Patrimonio, Paisaje y Conectividad"),
            _make_layer_result("gva_ivm_paisaje", "ms:IVM.PaisajePol", "GVA_ICV", "Patrimonio, Paisaje y Conectividad", min_distance_m=313.29),
            _make_layer_result("gva_ivm_conectores", "ms:IVM.ConectoresPol", "GVA_ICV", "Patrimonio, Paisaje y Conectividad"),
            _make_layer_result("gva_ivr_corredores", "ms:IVR.CorredoresTerritoriales", "GVA_ICV", "Patrimonio, Paisaje y Conectividad"),
        ],
        subparcel_b_forestry_check=SubparcelForestryCheck(
            cadastral_area_m2=1402.0,
            cadastral_area_ha=0.1402,
            tfepatfor_affected_area_m2=0.0,
            ivm_montes_affected_area_m2=gva_forest_m2,
            ivr_montes_affected_area_m2=0.0,
            montes_conselleria_affected_area_m2=0.0,
            masas_forestales_affected_area_m2=0.0,
            mfe50_forest_affected_area_m2=0.0,
            union_gva_forest_inside_parcel_m2=gva_forest_m2,
            union_gva_forest_inside_parcel_ha=round(gva_forest_m2 / 10000.0, 6),
            official_forestry_classification="Sin solape en capas GVA" if scale_discrepancy_warning else "IVM.Montes",
            forestry_species_or_type="Pinares de pino carrasco (Pinus halepensis)",
            scale_discrepancy_warning=scale_discrepancy_warning,
            legal_implication_summary="Evaluación sintética subparcela b.",
        ),
        raw_artifacts=[_dummy_artifact("gva_plan_clasificacion", "data/raw/phase1/gva_dummy.gml")],
        gva_layers_geojson_path=gva_layers_rel,
    )

    eia_res, val_res, gate1_res = evaluate_gate1_matrix(
        parcel_data=parcel_data,
        parcel_geometric_area_m2=10000.0,
        hard_exclusion_area_m2=hard_excl_m2,
        net_free_area_m2=net_free_m2,
        state_screening=state_res,
        gva_screening=gva_res,
        combined_forest_union_area_m2=hard_excl_m2,
        combined_incompatible_planning_area_m2=2500.0,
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
        exclusion_zones_geojson_path=excl_rel,
        net_buildable_geojson_path=net_rel,
        interactive_map_html_path="reports/maps/01_afecciones_ambientales.html",
        didactic_report_md_path="reports/01_informe_fase1.md",
    )
    return phase0_tmp, phase1_tmp


@pytest.mark.rf("RF-014")
def test_rf014_render_phase1_map_tmp_path_partial_net_and_epsg4326(tmp_path: Path) -> None:
    """Verifica render_phase1_map en repo aislado con zona neta parcial > 0 y carga desde parcel_geojson_path."""
    _, phase1_tmp = _build_tmp_phase1_scenario(tmp_path, net_free_m2=7500.0, hard_excl_m2=2500.0)

    out_html = render_phase1_map(phase1_tmp, tmp_path)

    assert out_html == (tmp_path / "reports" / "maps" / "01_afecciones_ambientales.html").resolve()
    assert out_html.is_file()
    html = out_html.read_text(encoding="utf-8")
    assert len(html) > 5000

    # Capas base y control de capas
    assert "pnoa" in html.lower() or "oi.orthoimagecoverage" in html.lower()
    assert "openstreetmap" in html.lower()
    assert "L.control.layers" in html

    # Parcela, exclusiones, superficie neta, entorno 2.000 m y panel Gate 1
    assert "12114A002001050000QP" in html
    assert "CONDICIONADO" in html
    assert "7.500,00" in html or "7500.00" in html
    assert "2.500,00" in html or "2500.00" in html
    assert "Alt Palància" in html or "Alt Pal\\u00e0ncia" in html
    assert "Cañada de Benabal" in html or "Ca\\u00f1ada de Benabal" in html
    assert "ind_15_cam_sant" in html
    assert "Sin elementos detectados en el radio de 2.000 m" in html

    # Coordenadas reproyectadas a EPSG:4326 (WGS84 ~ 39.94, -0.68) dentro del HTML Folium
    assert "-0.68" in html
    assert "39.94" in html


@pytest.mark.rf("RF-014")
def test_rf014_render_phase1_map_requires_parcel_geojson_path(tmp_path: Path) -> None:
    """Verifica que render_phase1_map carga explícitamente phase1_summary.parcel_geojson_path."""
    _, phase1_tmp = _build_tmp_phase1_scenario(tmp_path)
    (tmp_path / phase1_tmp.parcel_geojson_path).unlink()

    with pytest.raises(FileNotFoundError):
        render_phase1_map(phase1_tmp, tmp_path)


@pytest.mark.rf("RF-014")
def test_rf014_render_phase1_map_handles_zero_net_buildable_features(tmp_path: Path) -> None:
    """Verifica manejo sin errores cuando phase1_net_buildable_epsg25830.geojson tiene 0 entidades."""
    _, phase1_tmp = _build_tmp_phase1_scenario(
        tmp_path, net_free_m2=0.0, hard_excl_m2=10000.0, scale_discrepancy_warning=False
    )

    out_html = render_phase1_map(phase1_tmp, tmp_path)
    assert out_html.is_file()
    html = out_html.read_text(encoding="utf-8")
    assert "NO_GO" in html
    assert "0,00 m²" in html or "0.00 m²" in html


@pytest.mark.rf("RF-014")
def test_rf014_generate_didactic_report_tmp_path_synthetic(tmp_path: Path) -> None:
    """Verifica el informe didáctico en escenario sintético con trazabilidad numérica y conceptos."""
    phase0_tmp, phase1_tmp = _build_tmp_phase1_scenario(
        tmp_path, net_free_m2=7500.0, hard_excl_m2=2500.0, scale_discrepancy_warning=True
    )

    out_md = generate_phase1_didactic_report(phase0_tmp, phase1_tmp, tmp_path)
    assert out_md == (tmp_path / "reports" / "01_informe_fase1.md").resolve()
    assert out_md.is_file()

    md = out_md.read_text(encoding="utf-8")
    assert "12114A002001050000QP" in md
    assert "CONDICIONADO" in md
    assert "7.500,00" in md
    assert "2.500,00" in md
    assert "SNU-P" in md
    assert "IVM.Montes" in md
    assert "MFE25" in md
    assert "MFE50" in md
    assert "Red Natura 2000" in md
    assert "SNCZI" in md
    assert "PATRICOVA" in md
    assert "Cañada de Benabal" in md
    assert "RD 445/2023" in md
    assert "DL 14/2020" in md
    assert "Ley 6/2024" in md
    # Sin fugas de literales ajenos al escenario sintético
    assert "69,07" not in md
    assert "Viver (12140)" not in md


@pytest.mark.rf("RF-014")
def test_rf014_real_parcel_map_and_didactic_report_integration() -> None:
    """Integración real: genera mapa HTML e informe didáctico trazables al 100 % a phase1_summary.json sin alterar entradas."""
    phase0_path = REPO_ROOT / "data" / "processed" / "phase0_summary.json"
    phase1_path = REPO_ROOT / "data" / "processed" / "phase1_summary.json"
    assert phase0_path.is_file()
    assert phase1_path.is_file()

    protected_inputs = [
        phase0_path,
        phase1_path,
        REPO_ROOT / "data" / "processed" / "phase1_state_screening.json",
        REPO_ROOT / "data" / "processed" / "phase1_gva_screening.json",
        REPO_ROOT / "data" / "processed" / "phase1_exclusion_zones_epsg25830.geojson",
        REPO_ROOT / "data" / "processed" / "phase1_net_buildable_epsg25830.geojson",
        REPO_ROOT / "data" / "raw" / "phase1" / "manifest_phase1.json",
    ]
    hashes_before = {p: compute_sha256(p) for p in protected_inputs}

    phase0_summary = Phase0Summary.model_validate_json(phase0_path.read_text(encoding="utf-8"))
    phase1_summary = Phase1Summary.model_validate_json(phase1_path.read_text(encoding="utf-8"))

    # 1. Mapa interactivo real
    map_path = render_phase1_map(phase1_summary, REPO_ROOT)
    assert map_path == (REPO_ROOT / phase1_summary.interactive_map_html_path).resolve()
    assert map_path.is_file()

    html = map_path.read_text(encoding="utf-8")
    assert len(html) > 20000
    assert "12114A002001050000QP" in html
    assert "OI.OrthoimageCoverage" in html or "pnoa-ma" in html.lower()
    assert "openstreetmap" in html.lower()
    assert "L.control.layers" in html
    assert phase1_summary.gate1.overall_verdict.value in html
    assert "6.854,64" in html
    assert "0,00" in html
    assert "8,07" in html or "8.07" in html
    assert "32,84" in html or "32.84" in html
    assert "Alt Palància" in html or "Alt Pal\\u00e0ncia" in html
    assert "Cañada de Benabal" in html or "Ca\\u00f1ada de Benabal" in html
    assert "ind_15_cam_sant" in html
    assert "Sin elementos detectados en el radio de 2.000 m" in html
    assert "39.94" in html
    assert "-0.68" in html

    # 2. Informe didáctico real
    report_path = generate_phase1_didactic_report(phase0_summary, phase1_summary, REPO_ROOT)
    assert report_path == (REPO_ROOT / phase1_summary.didactic_report_md_path).resolve()
    assert report_path.is_file()

    md = report_path.read_text(encoding="utf-8")
    assert len(md) > 4000

    # Conceptos obligatorios explicados didácticamente
    required_concepts = [
        "SNU-P",
        "IVM.Montes",
        "MFE25",
        "Superficies arboladas quemadas",
        "MFE50",
        "pino carrasco",
        "Red Natura 2000",
        "Alt Palància",
        "ind_15_cam_sant",
        "ind_4_zpa",
        "SNCZI",
        "PATRICOVA",
        "Vías Pecuarias",
        "Cañada de Benabal",
        "RD 445/2023",
        "EXENTA_UMBRAL_ESTATAL",
        "Anexo III",
        "DL 14/2020",
        "Ley 6/2024",
        "unary_union",
        "Sin elementos detectados en el radio de 2.000 m",
    ]
    for token in required_concepts:
        assert token in md, f"Falta concepto obligatorio en informe didáctico: {token}"

    # Trazabilidad numérica exacta contra phase1_summary.json
    required_numbers = [
        "12114A002001050000QP",
        "6.854,64",
        "0,6855",
        "0,00",
        "100,00",
        "8,07",
        "70,33",
        "32,84",
        "2.446,72",
        "35,69",
        "4.886,73",
        "71,29",
        "1.391,79",
        "1.394,32",
        "1.402",
        "696,84",
        "313,29",
        "411,81",
        "35,33",
        "54",
    ]
    for num_str in required_numbers:
        assert num_str in md, f"Falta valor numérico trazable a phase1_summary.json: {num_str}"

    for crit in phase1_summary.gate1.criteria:
        assert crit.criterion_name in md
        assert crit.verdict.value in md

    # 3. Cero modificación de artefactos previos
    for p, expected_hash in hashes_before.items():
        assert compute_sha256(p) == expected_hash, f"Se modificó un archivo previo protegido: {p}"
