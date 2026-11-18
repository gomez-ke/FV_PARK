"""Tests TDD (unitarios deterministas e integración no destructiva) para T1.4: Gate 1 y Exclusiones (RF-013)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List
from unittest.mock import patch

import geopandas as gpd
import pytest
from shapely.geometry import LineString, Polygon

from fv_dani.regulatory.gate1_matrix import (
    compute_exclusion_union_and_net_area,
    evaluate_eia_thresholds,
    evaluate_gate1_matrix,
    run_gate1_evaluation,
)
from fv_dani.regulatory.ogc_clients import compute_sha256
from fv_dani.schemas import (
    CadastralParcelData,
    DroveRoadEvaluation,
    EiaCategory,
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


def _make_parcel_data(
    *,
    area_m2: float = 10000.0,
    with_subparcel_b: bool = False,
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
        municipality_name="TORAS",
        municipality_catastro_code="114",
        municipality_ine_code="12114",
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
        centroid_epsg4326_lon=-0.68103,
        centroid_epsg4326_lat=39.945692,
        bbox_epsg25830=[698000.0, 4424200.0, 698100.0, 4424300.0],
        subparcels=subparcels,
        raw_ovc_json_path="data/raw/catastro/ovc.json",
        raw_wfs_gml_path="data/raw/catastro/wfs.gml",
        processed_geojson_path="data/processed/parcel_12114A002001050000QP_epsg25830.geojson",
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
        feature_count=0,
    )


def _make_layer(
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
        nearby_attributes=[],
        raw_artifact_paths=[],
    )


def _build_synthetic_screenings(
    *,
    parcel_area_m2: float = 10000.0,
    worst_gray_index: int | None = 4,
    ea_excl_m2: float = 0.0,
    rn2000_m2: float = 0.0,
    rn2000_dist_m: float | None = 1200.0,
    ibas_m2: float = 0.0,
    dph_m2: float = 0.0,
    dph_dist_m: float | None = None,
    q100_m2: float = 0.0,
    cauces_dist_m: float | None = 600.0,
    drove_band_m2: float = 0.0,
    drove_band_dist_m: float = 40.0,
    with_drove_in_2km: bool = True,
    planning_available: bool = True,
    snu_p_m2: float = 0.0,
    ivm_urbano_m2: float = 0.0,
    propiedad_montes_m2: float = 0.0,
    mfe25_m2: float = 0.0,
    gva_forest_m2: float = 0.0,
    scale_discrepancy_warning: bool = False,
    bic_m2: float = 0.0,
    paisaje_m2: float = 0.0,
) -> tuple[StateScreeningResult, GvaScreeningResult]:
    has_excl = ea_excl_m2 > 0.0
    if worst_gray_index is None:
        sens_verdict = GateVerdict.CONDICIONADO
        sens_label = "NODATA"
    elif worst_gray_index == 0 and has_excl:
        sens_verdict = GateVerdict.NO_GO
        sens_label = "Máxima (no recomendado)"
    elif worst_gray_index in (0, 1, 2) or has_excl:
        sens_verdict = GateVerdict.CONDICIONADO
        sens_label = {0: "Máxima (no recomendado)", 1: "Muy alta", 2: "Alta"}.get(worst_gray_index, "Baja")
    else:
        sens_verdict = GateVerdict.GO
        sens_label = {3: "Moderada", 4: "Baja"}[worst_gray_index]

    sample = WmsSensitivitySample(
        sample_label="centroide",
        x_epsg25830=698050.0,
        y_epsg25830=4424250.0,
        status="NODATA" if worst_gray_index is None else "OK",
        gray_index=worst_gray_index,
        class_label=sens_label,
        sensitivity_index_value=None if worst_gray_index is None else 9000.0,
    )
    miteco_sens = MitecoSensitivityResult(
        worst_gray_index=worst_gray_index,
        worst_class_label=sens_label,
        sensitivity_index_max=sample.sensitivity_index_value,
        samples=[sample],
        exclusion_indicators_intersecting=["ind_15_cam_sant"] if has_excl else [],
        weighted_indicators_intersecting=[],
        verdict=sens_verdict,
        note="Muestra sintética",
    )

    drove_evals: List[DroveRoadEvaluation] = []
    if with_drove_in_2km or drove_band_m2 > 0.0:
        drove_evals.append(
            DroveRoadEvaluation(
                name="Cañada de Benabal",
                source_layer="ICV MapServer/9",
                category="Cañada",
                legal_width_m=75.0,
                half_buffer_applied_m=37.5,
                geometry_type_official="LineString",
                distance_to_official_geom_m=round(drove_band_dist_m + 37.5, 2),
                distance_to_legal_band_m=0.0 if drove_band_m2 > 0.0 else drove_band_dist_m,
                official_geom_intersects_parcel=False,
                legal_band_intersects_parcel=drove_band_m2 > 0.0,
                band_affected_area_m2=drove_band_m2,
                band_affected_area_ha=round(drove_band_m2 / 10000.0, 6),
                is_canada_de_benabal=True,
                legal_status_note="Sintética",
            )
        )

    state_res = StateScreeningResult(
        crs="EPSG:25830",
        search_buffer_m=2000.0,
        miteco_sensitivity=miteco_sens,
        sensitivity_indicator_layers=[
            _make_layer(
                "ea_excl_ftv",
                "evaluacionambiental:ea_indicador_excl_ftv",
                "MITECO",
                "Sensibilidad Ambiental",
                intersects=has_excl,
                affected_area_m2=ea_excl_m2,
                parcel_area_m2=parcel_area_m2,
                severity=RestrictionSeverity.CONDITIONAL if has_excl else RestrictionSeverity.NONE,
                verdict=GateVerdict.CONDICIONADO if has_excl else GateVerdict.GO,
                intersecting_attributes=[{"ind_15_cam_sant": 1}] if has_excl else [],
            ),
            _make_layer(
                "ea_pond_ftv",
                "evaluacionambiental:ea_indicador_pond_ftv",
                "MITECO",
                "Sensibilidad Ambiental",
                parcel_area_m2=parcel_area_m2,
            ),
        ],
        biodiversity_and_forest_layers=[
            _make_layer(
                "red_natura_2000",
                "RN2000:rn2000_2024",
                "IEPNB",
                "Biodiversidad",
                intersects=rn2000_m2 > 0.0,
                affected_area_m2=rn2000_m2,
                parcel_area_m2=parcel_area_m2,
                min_distance_m=rn2000_dist_m,
                severity=(
                    RestrictionSeverity.HARD_EXCLUSION
                    if rn2000_m2 > 0.0
                    else (
                        RestrictionSeverity.CONDITIONAL
                        if (rn2000_dist_m is not None and rn2000_dist_m <= 500.0)
                        else RestrictionSeverity.NONE
                    )
                ),
                verdict=(
                    GateVerdict.NO_GO
                    if (rn2000_m2 / parcel_area_m2 * 100.0) >= 80.0
                    else (
                        GateVerdict.CONDICIONADO
                        if (rn2000_m2 > 0.0 or (rn2000_dist_m is not None and rn2000_dist_m <= 500.0))
                        else GateVerdict.GO
                    )
                ),
            ),
            _make_layer("enp", "ENP:enp_2024", "IEPNB", "Biodiversidad", parcel_area_m2=parcel_area_m2),
            _make_layer(
                "ibas",
                "espacios_protegidos:ibas",
                "IEPNB",
                "Biodiversidad",
                intersects=ibas_m2 > 0.0,
                affected_area_m2=ibas_m2,
                parcel_area_m2=parcel_area_m2,
                severity=RestrictionSeverity.CONDITIONAL if ibas_m2 > 0.0 else RestrictionSeverity.NONE,
                verdict=GateVerdict.CONDICIONADO if ibas_m2 > 0.0 else GateVerdict.GO,
            ),
            _make_layer(
                "propiedad_montes",
                "propiedad_montes:propiedad_montes_2025",
                "IEPNB",
                "Forestal",
                intersects=propiedad_montes_m2 > 0.0,
                affected_area_m2=propiedad_montes_m2,
                parcel_area_m2=parcel_area_m2,
                severity=RestrictionSeverity.HARD_EXCLUSION if propiedad_montes_m2 > 0.0 else RestrictionSeverity.NONE,
                verdict=(
                    GateVerdict.NO_GO
                    if (propiedad_montes_m2 / parcel_area_m2 * 100.0) >= 80.0
                    else (GateVerdict.CONDICIONADO if propiedad_montes_m2 > 0.0 else GateVerdict.GO)
                ),
            ),
            _make_layer(
                "mfe25_uso",
                "mfe25:mfe25_uso",
                "IEPNB",
                "Forestal",
                intersects=mfe25_m2 > 0.0,
                affected_area_m2=mfe25_m2,
                parcel_area_m2=parcel_area_m2,
                severity=RestrictionSeverity.HARD_EXCLUSION if mfe25_m2 > 0.0 else RestrictionSeverity.NONE,
                verdict=(
                    GateVerdict.NO_GO
                    if (mfe25_m2 / parcel_area_m2 * 100.0) >= 80.0
                    else (GateVerdict.CONDICIONADO if mfe25_m2 > 0.0 else GateVerdict.GO)
                ),
            ),
        ],
        hydrology_layers=[
            _make_layer(
                "dph_deslindado",
                "agua:DPH_Deslindado",
                "MITECO",
                "Hidrología",
                intersects=dph_m2 > 0.0,
                affected_area_m2=dph_m2,
                parcel_area_m2=parcel_area_m2,
                min_distance_m=dph_dist_m,
                severity=RestrictionSeverity.HARD_EXCLUSION if dph_m2 > 0.0 else RestrictionSeverity.NONE,
                verdict=GateVerdict.NO_GO if (dph_m2 / parcel_area_m2 * 100.0) >= 80.0 else (GateVerdict.CONDICIONADO if dph_m2 > 0.0 else GateVerdict.GO),
            ),
            _make_layer("dph_estimado", "agua:DPH_Estimado", "MITECO", "Hidrología", parcel_area_m2=parcel_area_m2),
            _make_layer("snczi_zfp", "agua:ZI_Laminas_ZFP", "MITECO", "Hidrología", parcel_area_m2=parcel_area_m2),
            _make_layer("snczi_q10", "agua:Zi_laminas_q10", "MITECO", "Hidrología", parcel_area_m2=parcel_area_m2),
            _make_layer(
                "snczi_q100",
                "agua:Zi_laminas_q100",
                "MITECO",
                "Hidrología",
                intersects=q100_m2 > 0.0,
                affected_area_m2=q100_m2,
                parcel_area_m2=parcel_area_m2,
                severity=RestrictionSeverity.CONDITIONAL if q100_m2 > 0.0 else RestrictionSeverity.NONE,
                verdict=GateVerdict.CONDICIONADO if q100_m2 > 0.0 else GateVerdict.GO,
            ),
            _make_layer("snczi_q500", "agua:Zi_laminas_q500", "MITECO", "Hidrología", parcel_area_m2=parcel_area_m2),
            _make_layer("rios_mdt100", "agua:rios_mdt100", "MITECO", "Hidrología", parcel_area_m2=parcel_area_m2),
        ],
        drove_road_layers=[
            _make_layer("vias_pecuarias", "vias_pecuarias:rgvp_2024", "IEPNB", "Vías Pecuarias", parcel_area_m2=parcel_area_m2),
            _make_layer("icv_vias_pecuarias_9", "tm_medio_ambiente/forestal/MapServer/9", "GVA_ICV", "Vías Pecuarias", parcel_area_m2=parcel_area_m2),
        ],
        drove_roads_detected=drove_evals,
        canada_de_benabal_verified=bool(drove_evals),
        benabal_band_overlap_m2=drove_band_m2,
        canada_de_benabal_summary="Sintética",
        raw_artifacts=[_dummy_artifact("state_dummy", "data/raw/phase1/miteco/ea_excl_ftv.json")],
        state_layers_geojson_path="data/processed/phase1_state_layers_epsg25830.geojson",
        drove_roads_bands_geojson_path="data/processed/phase1_drove_roads_bands_epsg25830.geojson",
    )

    if not planning_available:
        clasif_str = "NO_DISPONIBLE_EN_WFS_GVA (0 polígonos)"
        zonif_str = "NO_DISPONIBLE_EN_WFS_GVA (0 polígonos)"
        plan_attrs = []
        plan_area = 0.0
        plan_sev = RestrictionSeverity.CONDITIONAL
        plan_verdict = GateVerdict.CONDICIONADO
    elif snu_p_m2 > 0.0:
        clasif_str = f"Torás: SNU-P ({snu_p_m2:.2f} m²)"
        zonif_str = f"Torás: ZRP-NA-MU ({snu_p_m2:.2f} m²)"
        plan_attrs = [{"noms_mun": "Torás", "clas_suelo": "SNU-P", "zon_suelo": "ZRP-NA-MU", "descripcio": "Zona rural protegida", "overlap_area_m2": snu_p_m2}]
        if snu_p_m2 < parcel_area_m2:
            plan_attrs.append({"noms_mun": "Torás", "clas_suelo": "SNU-C", "zon_suelo": "ZRC-AG", "descripcio": "Zona rural común", "overlap_area_m2": parcel_area_m2 - snu_p_m2})
        plan_area = parcel_area_m2
        plan_sev = RestrictionSeverity.HARD_EXCLUSION
        plan_verdict = GateVerdict.NO_GO if (snu_p_m2 / parcel_area_m2 * 100.0) >= 80.0 else GateVerdict.CONDICIONADO
    else:
        clasif_str = f"Torás: SNU-C (Plan general — {parcel_area_m2:.2f} m² / 100.00 %)"
        zonif_str = f"Torás: ZRC-AG (Zona rural común agrícola) [{parcel_area_m2:.2f} m² / 100.00 %]"
        plan_attrs = [{"noms_mun": "Torás", "clas_suelo": "SNU-C", "zon_suelo": "ZRC-AG", "descripcio": "Zona rural común agrícola", "overlap_area_m2": parcel_area_m2}]
        plan_area = parcel_area_m2
        plan_sev = RestrictionSeverity.NONE
        plan_verdict = GateVerdict.GO

    gva_res = GvaScreeningResult(
        crs="EPSG:25830",
        search_buffer_m=2000.0,
        municipality_planning_classification=clasif_str,
        municipality_planning_zonification=zonif_str,
        planning_layers=[
            _make_layer(
                "gva_plan_clasificacion",
                "ms:Planeamiento.Clasificacion",
                "GVA_ICV",
                "Planeamiento",
                intersects=planning_available,
                affected_area_m2=plan_area,
                parcel_area_m2=parcel_area_m2,
                severity=plan_sev,
                verdict=plan_verdict,
                intersecting_attributes=plan_attrs,
            ),
            _make_layer(
                "gva_plan_zonificacion",
                "ms:Planeamiento.Zonificacion",
                "GVA_ICV",
                "Planeamiento",
                intersects=planning_available,
                affected_area_m2=plan_area,
                parcel_area_m2=parcel_area_m2,
                severity=plan_sev,
                verdict=plan_verdict,
                intersecting_attributes=plan_attrs,
            ),
            _make_layer("gva_ivm_planeamiento", "ms:IVM.Planeamiento", "GVA_ICV", "Planeamiento", parcel_area_m2=parcel_area_m2),
            _make_layer("gva_ivm_agricolas", "ms:IVM.Agricolas", "GVA_ICV", "Planeamiento", parcel_area_m2=parcel_area_m2),
            _make_layer(
                "gva_ivm_urbano",
                "ms:IVM.Urbano",
                "GVA_ICV",
                "Planeamiento",
                intersects=ivm_urbano_m2 > 0.0,
                affected_area_m2=ivm_urbano_m2,
                parcel_area_m2=parcel_area_m2,
                severity=RestrictionSeverity.HARD_EXCLUSION if ivm_urbano_m2 > 0.0 else RestrictionSeverity.NONE,
                verdict=GateVerdict.NO_GO if (ivm_urbano_m2 / parcel_area_m2 * 100.0) >= 80.0 else (GateVerdict.CONDICIONADO if ivm_urbano_m2 > 0.0 else GateVerdict.GO),
            ),
        ],
        forest_and_green_infra_layers=[
            _make_layer("gva_ivr_tfepatfor", "ms:IVR.TFEPATFOR", "GVA_ICV", "Forestal y PATFOR", parcel_area_m2=parcel_area_m2),
            _make_layer(
                "gva_ivm_montes",
                "ms:IVM.Montes",
                "GVA_ICV",
                "Forestal y PATFOR",
                intersects=gva_forest_m2 > 0.0,
                affected_area_m2=gva_forest_m2,
                parcel_area_m2=parcel_area_m2,
                severity=RestrictionSeverity.HARD_EXCLUSION if gva_forest_m2 > 0.0 else RestrictionSeverity.NONE,
                verdict=GateVerdict.NO_GO if (gva_forest_m2 / parcel_area_m2 * 100.0) >= 80.0 else (GateVerdict.CONDICIONADO if gva_forest_m2 > 0.0 else GateVerdict.GO),
            ),
            _make_layer("gva_ivr_montes", "ms:IVR.Montes", "GVA_ICV", "Forestal y PATFOR", parcel_area_m2=parcel_area_m2),
            _make_layer("gva_forestal_montes_conselleria_25", "forestal/MapServer/25", "GVA_ICV", "Forestal y PATFOR", parcel_area_m2=parcel_area_m2),
            _make_layer("gva_forestal_masas_49", "forestal/MapServer/49", "GVA_ICV", "Forestal y PATFOR", parcel_area_m2=parcel_area_m2),
            _make_layer("gva_forestal_mfe50_41", "forestal/MapServer/41", "GVA_ICV", "Forestal y PATFOR", parcel_area_m2=parcel_area_m2),
        ],
        biodiversity_flood_and_wetlands_layers=[
            _make_layer(
                "gva_ivm_rn2000",
                "ms:IVM.RN2000",
                "GVA_ICV",
                "Biodiversidad GVA",
                intersects=rn2000_m2 > 0.0,
                affected_area_m2=rn2000_m2,
                parcel_area_m2=parcel_area_m2,
                min_distance_m=rn2000_dist_m,
                severity=RestrictionSeverity.HARD_EXCLUSION if rn2000_m2 > 0.0 else RestrictionSeverity.NONE,
                verdict=GateVerdict.GO,
            ),
            _make_layer("gva_ivm_enp", "ms:IVM.ENP", "GVA_ICV", "Biodiversidad GVA", parcel_area_m2=parcel_area_m2),
            _make_layer("gva_ivm_humedales", "ms:IVM.Humedales", "GVA_ICV", "Biodiversidad GVA", parcel_area_m2=parcel_area_m2),
            _make_layer("gva_ivr_inundacion", "ms:IVR.Inundacion", "GVA_ICV", "Inundabilidad", parcel_area_m2=parcel_area_m2),
            _make_layer("gva_ot_patricova_1_4", "ordenacion_territorial/MapServer/4", "GVA_ICV", "Inundabilidad", parcel_area_m2=parcel_area_m2),
            _make_layer("gva_ot_patricova_2_5", "ordenacion_territorial/MapServer/5", "GVA_ICV", "Inundabilidad", parcel_area_m2=parcel_area_m2),
            _make_layer("gva_ot_patricova_3_6", "ordenacion_territorial/MapServer/6", "GVA_ICV", "Inundabilidad", parcel_area_m2=parcel_area_m2),
            _make_layer("gva_ot_patricova_4_7", "ordenacion_territorial/MapServer/7", "GVA_ICV", "Inundabilidad", parcel_area_m2=parcel_area_m2),
            _make_layer("gva_ot_patricova_5_8", "ordenacion_territorial/MapServer/8", "GVA_ICV", "Inundabilidad", parcel_area_m2=parcel_area_m2),
            _make_layer("gva_ot_patricova_6_9", "ordenacion_territorial/MapServer/9", "GVA_ICV", "Inundabilidad", parcel_area_m2=parcel_area_m2),
            _make_layer("gva_ot_patricova_geomorf_10", "ordenacion_territorial/MapServer/10", "GVA_ICV", "Inundabilidad", parcel_area_m2=parcel_area_m2),
            _make_layer(
                "gva_ot_cauces_3",
                "ordenacion_territorial/MapServer/3",
                "GVA_ICV",
                "Inundabilidad",
                parcel_area_m2=parcel_area_m2,
                min_distance_m=cauces_dist_m,
            ),
        ],
        heritage_and_landscape_layers=[
            _make_layer("gva_ivm_cultural", "ms:IVM.CulturalPol", "GVA_ICV", "Patrimonio", parcel_area_m2=parcel_area_m2),
            _make_layer(
                "gva_ivr_bic_entornos",
                "ms:IVR.Cultura.BIC.Entornos",
                "GVA_ICV",
                "Patrimonio",
                intersects=bic_m2 > 0.0,
                affected_area_m2=bic_m2,
                parcel_area_m2=parcel_area_m2,
                severity=RestrictionSeverity.HARD_EXCLUSION if bic_m2 > 0.0 else RestrictionSeverity.NONE,
                verdict=GateVerdict.NO_GO if (bic_m2 / parcel_area_m2 * 100.0) >= 80.0 else (GateVerdict.CONDICIONADO if bic_m2 > 0.0 else GateVerdict.GO),
            ),
            _make_layer(
                "gva_ivm_paisaje",
                "ms:IVM.PaisajePol",
                "GVA_ICV",
                "Paisaje",
                intersects=paisaje_m2 > 0.0,
                affected_area_m2=paisaje_m2,
                parcel_area_m2=parcel_area_m2,
                severity=RestrictionSeverity.CONDITIONAL if paisaje_m2 > 0.0 else RestrictionSeverity.NONE,
                verdict=GateVerdict.CONDICIONADO if paisaje_m2 > 0.0 else GateVerdict.GO,
            ),
            _make_layer("gva_ivm_conectores", "ms:IVM.ConectoresPol", "GVA_ICV", "Conectividad", parcel_area_m2=parcel_area_m2),
            _make_layer("gva_ivr_corredores", "ms:IVR.CorredoresTerritoriales", "GVA_ICV", "Conectividad", parcel_area_m2=parcel_area_m2),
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
            official_forestry_classification="Sintética",
            forestry_species_or_type=None,
            scale_discrepancy_warning=scale_discrepancy_warning,
            legal_implication_summary="Sintética",
        ),
        raw_artifacts=[_dummy_artifact("gva_dummy", "data/raw/phase1/gva/wfs_gva_plan_clasificacion.gml")],
        gva_layers_geojson_path="data/processed/phase1_gva_layers_epsg25830.geojson",
    )
    return state_res, gva_res


# ---------------------------------------------------------------------------
# Tests unitarios deterministas (sin red)
# ---------------------------------------------------------------------------


@pytest.mark.rf("RF-013")
def test_evaluate_eia_thresholds_all_legal_brackets() -> None:
    """Valida los umbrales de la Ley 21/2013 + RD 445/2023 (Anexo I, Anexo II, Exenta y Anexo III)."""
    anexo_i = evaluate_eia_thresholds(
        gross_parcel_area_ha=120.0,
        net_free_area_ha=110.0,
        rn2000_or_enp_direct_overlap=False,
        worst_gray_index=4,
    )
    assert anexo_i.eia_category == EiaCategory.ORDINARIA_ANEXO_I
    assert anexo_i.annex_iii_sensitivity_triggered is False

    anexo_ii_area = evaluate_eia_thresholds(
        gross_parcel_area_ha=12.5,
        net_free_area_ha=10.0,
        rn2000_or_enp_direct_overlap=False,
        worst_gray_index=3,
    )
    assert anexo_ii_area.eia_category == EiaCategory.SIMPLIFICADA_ANEXO_II
    assert anexo_ii_area.annex_iii_sensitivity_triggered is False

    anexo_ii_rn2000 = evaluate_eia_thresholds(
        gross_parcel_area_ha=2.0,
        net_free_area_ha=1.5,
        rn2000_or_enp_direct_overlap=True,
        worst_gray_index=4,
    )
    assert anexo_ii_rn2000.eia_category == EiaCategory.SIMPLIFICADA_ANEXO_II
    assert anexo_ii_rn2000.rn2000_or_enp_direct_overlap is True

    exenta_con_anexo_iii = evaluate_eia_thresholds(
        gross_parcel_area_ha=0.6855,
        net_free_area_ha=0.0,
        rn2000_or_enp_direct_overlap=False,
        worst_gray_index=0,
    )
    assert exenta_con_anexo_iii.eia_category == EiaCategory.EXENTA_UMBRAL_ESTATAL
    assert exenta_con_anexo_iii.annex_iii_sensitivity_triggered is True
    assert "Anexo III" in exenta_con_anexo_iii.justification

    exenta_sin_anexo_iii = evaluate_eia_thresholds(
        gross_parcel_area_ha=4.9,
        net_free_area_ha=4.9,
        rn2000_or_enp_direct_overlap=False,
        worst_gray_index=4,
    )
    assert exenta_sin_anexo_iii.eia_category == EiaCategory.EXENTA_UMBRAL_ESTATAL
    assert exenta_sin_anexo_iii.annex_iii_sensitivity_triggered is False


@pytest.mark.rf("RF-013")
def test_compute_exclusion_union_and_net_area_no_double_counting_and_ignores_lines() -> None:
    """Dos polígonos solapados parcialmente + línea + capa condicional en parcela de 10.000 m² sin doble conteo."""
    parcel = Polygon([(698000.0, 4424200.0), (698100.0, 4424200.0), (698100.0, 4424300.0), (698000.0, 4424300.0)])
    # Polígono 1: 60x50 = 3.000 m²; Polígono 2: 50x50 = 2.500 m² (solape 30x50 = 1.500 m² -> unión = 4.000 m²)
    poly1 = Polygon([(698000.0, 4424200.0), (698060.0, 4424200.0), (698060.0, 4424250.0), (698000.0, 4424250.0)])
    poly2 = Polygon([(698030.0, 4424200.0), (698080.0, 4424200.0), (698080.0, 4424250.0), (698030.0, 4424250.0)])
    line1 = LineString([(698000.0, 4424280.0), (698100.0, 4424280.0)])
    cond_poly = Polygon([(698000.0, 4424260.0), (698050.0, 4424260.0), (698050.0, 4424300.0), (698000.0, 4424300.0)])
    touch_poly = Polygon([(698100.0, 4424200.0), (698120.0, 4424200.0), (698120.0, 4424300.0), (698100.0, 4424300.0)])

    candidates = gpd.GeoDataFrame(
        [
            {
                "layer_key": "mfe25_uso",
                "layer_title": "MFE25",
                "source_provider": "IEPNB",
                "category": "Forestal",
                "restriction_severity": RestrictionSeverity.HARD_EXCLUSION.value,
                "geometry": poly1,
            },
            {
                "layer_key": "gva_forestal_mfe50_41",
                "layer_title": "MFE50",
                "source_provider": "GVA_ICV",
                "category": "Forestal y PATFOR",
                "restriction_severity": RestrictionSeverity.HARD_EXCLUSION.value,
                "geometry": poly2,
            },
            {
                "layer_key": "gva_ot_cauces_3",
                "layer_title": "Cauce lineal",
                "source_provider": "GVA_ICV",
                "category": "Hidrología",
                "restriction_severity": RestrictionSeverity.HARD_EXCLUSION.value,
                "geometry": line1,
            },
            {
                "layer_key": "ea_excl_ftv",
                "layer_title": "Sensibilidad",
                "source_provider": "MITECO",
                "category": "Sensibilidad Ambiental",
                "restriction_severity": RestrictionSeverity.CONDITIONAL.value,
                "geometry": cond_poly,
            },
            {
                "layer_key": "red_natura_2000",
                "layer_title": "RN2000 tangente",
                "source_provider": "IEPNB",
                "category": "Biodiversidad",
                "restriction_severity": RestrictionSeverity.HARD_EXCLUSION.value,
                "geometry": touch_poly,
            },
        ],
        geometry="geometry",
        crs="EPSG:25830",
    )

    excl_gdf, net_gdf, hard_m2, net_m2 = compute_exclusion_union_and_net_area(parcel, candidates)

    assert hard_m2 == pytest.approx(4000.0, abs=1e-4)
    assert net_m2 == pytest.approx(6000.0, abs=1e-4)
    assert hard_m2 + net_m2 == pytest.approx(10000.0, abs=1e-4)

    assert list(excl_gdf.columns) == ["layer_key", "layer_title", "source_provider", "category", "area_m2", "area_ha", "geometry"]
    assert len(excl_gdf) == 2
    assert set(excl_gdf["layer_key"]) == {"mfe25_uso", "gva_forestal_mfe50_41"}
    assert all(g.geom_type in ("Polygon", "MultiPolygon") and g.area > 0.0 for g in excl_gdf.geometry)
    assert all(a > 0.0 for a in excl_gdf["area_m2"])

    assert list(net_gdf.columns) == ["zone_id", "area_m2", "area_ha", "pct_of_parcel", "geometry"]
    assert str(net_gdf.crs) == "EPSG:25830"
    assert float(net_gdf["area_m2"].sum()) == pytest.approx(6000.0, abs=1e-4)
    assert float(net_gdf["pct_of_parcel"].sum()) == pytest.approx(60.0, abs=1e-2)


@pytest.mark.rf("RF-013")
def test_compute_exclusion_union_empty_and_full_coverage_edge_cases() -> None:
    """Cubre ausencia total de exclusiones (0 entidades) y exclusión del 100 % (0 m² netos)."""
    parcel = Polygon([(698000.0, 4424200.0), (698100.0, 4424200.0), (698100.0, 4424300.0), (698000.0, 4424300.0)])
    empty_candidates = gpd.GeoDataFrame(
        columns=["layer_key", "layer_title", "source_provider", "category", "restriction_severity", "geometry"],
        geometry="geometry",
        crs="EPSG:25830",
    )

    excl_0, net_100, hard_0, net_0 = compute_exclusion_union_and_net_area(parcel, empty_candidates)
    assert len(excl_0) == 0
    assert hard_0 == 0.0
    assert net_0 == pytest.approx(10000.0)
    assert len(net_100) == 1
    assert float(net_100.iloc[0]["pct_of_parcel"]) == pytest.approx(100.0)

    full_candidates = gpd.GeoDataFrame(
        [
            {
                "layer_key": "gva_ivm_montes",
                "layer_title": "IVM.Montes",
                "source_provider": "GVA_ICV",
                "category": "Forestal y PATFOR",
                "restriction_severity": RestrictionSeverity.HARD_EXCLUSION.value,
                "geometry": parcel.buffer(10.0),
            }
        ],
        geometry="geometry",
        crs="EPSG:25830",
    )
    excl_100, net_empty, hard_100, net_free_0 = compute_exclusion_union_and_net_area(parcel, full_candidates)
    assert len(excl_100) == 1
    assert hard_100 == pytest.approx(10000.0)
    assert net_free_0 == 0.0
    assert len(net_empty) == 0


@pytest.mark.rf("RF-013")
def test_evaluate_gate1_matrix_go_scenario() -> None:
    """Escenario limpio (SNU Común compatible, <= 5 ha, sin restricciones) produce GO en los 8 criterios."""
    parcel_data = _make_parcel_data(area_m2=10000.0, with_subparcel_b=False)
    state_res, gva_res = _build_synthetic_screenings(
        parcel_area_m2=10000.0,
        worst_gray_index=4,
        with_drove_in_2km=False,
        planning_available=True,
        snu_p_m2=0.0,
    )

    eia, val, gate1 = evaluate_gate1_matrix(
        parcel_data=parcel_data,
        parcel_geometric_area_m2=10000.0,
        hard_exclusion_area_m2=0.0,
        net_free_area_m2=10000.0,
        state_screening=state_res,
        gva_screening=gva_res,
    )

    assert eia.eia_category == EiaCategory.EXENTA_UMBRAL_ESTATAL
    assert val.urban_compatibility_verdict == GateVerdict.GO
    assert val.forestry_patfor_verdict == GateVerdict.GO
    assert len(gate1.criteria) == 8
    assert all(c.verdict == GateVerdict.GO for c in gate1.criteria)
    assert gate1.overall_verdict == GateVerdict.GO


@pytest.mark.rf("RF-013")
def test_evaluate_gate1_matrix_condicionado_with_scale_warning_and_state_mfe25() -> None:
    """Escenario CONDICIONADO: planeamiento no disponible, RN2000 <= 500 m, MITECO 2 y cruce MFE25 + discrepancia GVA."""
    parcel_data = _make_parcel_data(area_m2=10000.0, with_subparcel_b=True)
    state_res, gva_res = _build_synthetic_screenings(
        parcel_area_m2=10000.0,
        worst_gray_index=2,
        rn2000_dist_m=150.0,
        planning_available=False,
        mfe25_m2=1400.0,
        gva_forest_m2=0.0,
        scale_discrepancy_warning=True,
    )

    _, val, gate1 = evaluate_gate1_matrix(
        parcel_data=parcel_data,
        parcel_geometric_area_m2=10000.0,
        hard_exclusion_area_m2=1400.0,
        net_free_area_m2=8600.0,
        state_screening=state_res,
        gva_screening=gva_res,
    )

    assert gate1.overall_verdict == GateVerdict.CONDICIONADO
    assert val.state_mfe25_forest_affected_area_m2 == pytest.approx(1400.0)
    assert val.combined_forest_union_area_m2 == pytest.approx(1400.0)
    assert val.urban_compatibility_verdict == GateVerdict.CONDICIONADO
    assert val.forestry_patfor_verdict == GateVerdict.CONDICIONADO
    assert gate1.cautionary_subparcel_b_area_m2 == pytest.approx(1402.0)


@pytest.mark.rf("RF-013")
def test_evaluate_gate1_matrix_no_go_by_state_montes_miteco_and_zero_net_area() -> None:
    """Escenarios NO_GO: (a) Montes Públicos estatales >= 80 %, (b) MITECO 0 + ea_excl_ftv, (c) 0 m² libres."""
    parcel_data = _make_parcel_data(area_m2=10000.0, with_subparcel_b=False)

    # (a) Montes Públicos estatales cubren 85 % aunque GVA forestal sea 0 %
    st_montes, gv_montes = _build_synthetic_screenings(
        parcel_area_m2=10000.0,
        propiedad_montes_m2=8500.0,
        gva_forest_m2=0.0,
    )
    _, val_a, g1_a = evaluate_gate1_matrix(
        parcel_data=parcel_data,
        parcel_geometric_area_m2=10000.0,
        hard_exclusion_area_m2=8500.0,
        net_free_area_m2=1500.0,
        state_screening=st_montes,
        gva_screening=gv_montes,
    )
    assert val_a.state_montes_publicos_affected_area_m2 == pytest.approx(8500.0)
    assert val_a.forestry_patfor_verdict == GateVerdict.NO_GO
    assert g1_a.overall_verdict == GateVerdict.NO_GO

    # (b) Sensibilidad MITECO GRAY_INDEX=0 + indicador de exclusión FTV
    st_mit, gv_mit = _build_synthetic_screenings(
        parcel_area_m2=10000.0,
        worst_gray_index=0,
        ea_excl_m2=2000.0,
    )
    _, _, g1_b = evaluate_gate1_matrix(
        parcel_data=parcel_data,
        parcel_geometric_area_m2=10000.0,
        hard_exclusion_area_m2=0.0,
        net_free_area_m2=10000.0,
        state_screening=st_mit,
        gva_screening=gv_mit,
    )
    assert g1_b.criteria[1].verdict == GateVerdict.NO_GO
    assert g1_b.overall_verdict == GateVerdict.NO_GO

    # (c) 0 m² libres netos fuerzan NO_GO global
    st_zero, gv_zero = _build_synthetic_screenings(parcel_area_m2=10000.0, gva_forest_m2=10000.0)
    _, _, g1_c = evaluate_gate1_matrix(
        parcel_data=parcel_data,
        parcel_geometric_area_m2=10000.0,
        hard_exclusion_area_m2=10000.0,
        net_free_area_m2=0.0,
        state_screening=st_zero,
        gva_screening=gv_zero,
    )
    assert g1_c.criteria[7].verdict == GateVerdict.NO_GO
    assert g1_c.overall_verdict == GateVerdict.NO_GO


@pytest.mark.rf("RF-013")
def test_run_gate1_evaluation_partial_net_buildable_export_in_tmp_repo(tmp_path: Path) -> None:
    """Verifica exportación completa de GeoJSONs (con zona neta no vacía) y manifest en repo aislado."""
    (tmp_path / "data" / "processed").mkdir(parents=True)
    (tmp_path / "data" / "raw" / "phase1" / "miteco").mkdir(parents=True)
    (tmp_path / "data" / "raw" / "phase1" / "gva").mkdir(parents=True)

    parcel_poly = Polygon([(698000.0, 4424200.0), (698100.0, 4424200.0), (698100.0, 4424300.0), (698000.0, 4424300.0)])
    parcel_gdf = gpd.GeoDataFrame(
        [{"cadastral_reference_20": "12114A002001050000QP", "geometry": parcel_poly}],
        geometry="geometry",
        crs="EPSG:25830",
    )
    parcel_geojson_rel = "data/processed/parcel_12114A002001050000QP_epsg25830.geojson"
    parcel_gdf.to_file(tmp_path / parcel_geojson_rel, driver="GeoJSON")

    real_phase0 = Phase0Summary.model_validate_json(
        (REPO_ROOT / "data" / "processed" / "phase0_summary.json").read_text(encoding="utf-8")
    )
    tmp_phase0 = real_phase0.model_copy(
        update={"parcel": _make_parcel_data(area_m2=10000.0, with_subparcel_b=False)}
    )
    (tmp_path / "data" / "processed" / "phase0_summary.json").write_text(
        tmp_phase0.model_dump_json(indent=2), encoding="utf-8"
    )

    state_res, gva_res = _build_synthetic_screenings(parcel_area_m2=10000.0, mfe25_m2=2500.0)
    raw_state_file = tmp_path / "data" / "raw" / "phase1" / "miteco" / "ea_excl_ftv.json"
    raw_gva_file = tmp_path / "data" / "raw" / "phase1" / "gva" / "wfs_gva_plan_clasificacion.gml"
    raw_state_file.write_text('{"features": []}', encoding="utf-8")
    raw_gva_file.write_text("<FeatureCollection/>", encoding="utf-8")
    state_res.raw_artifacts[0].sha256 = compute_sha256(raw_state_file)
    gva_res.raw_artifacts[0].sha256 = compute_sha256(raw_gva_file)

    (tmp_path / "data" / "processed" / "phase1_state_screening.json").write_text(
        state_res.model_dump_json(indent=2), encoding="utf-8"
    )
    (tmp_path / "data" / "processed" / "phase1_gva_screening.json").write_text(
        gva_res.model_dump_json(indent=2), encoding="utf-8"
    )

    excl_half = Polygon([(698000.0, 4424200.0), (698050.0, 4424200.0), (698050.0, 4424250.0), (698000.0, 4424250.0)])
    state_layers_gdf = gpd.GeoDataFrame(
        [
            {
                "layer_key": "mfe25_uso",
                "layer_title": "MFE25",
                "source_provider": "IEPNB",
                "category": "Forestal",
                "feature_name": "Pinar",
                "restriction_severity": "HARD_EXCLUSION",
                "geometry": excl_half,
            }
        ],
        geometry="geometry",
        crs="EPSG:25830",
    )
    state_layers_gdf.to_file(tmp_path / state_res.state_layers_geojson_path, driver="GeoJSON")
    (tmp_path / state_res.drove_roads_bands_geojson_path).write_text(
        json.dumps(
            {
                "type": "FeatureCollection",
                "crs": {"type": "name", "properties": {"name": "urn:ogc:def:crs:EPSG::25830"}},
                "features": [],
            }
        ),
        encoding="utf-8",
    )
    (tmp_path / gva_res.gva_layers_geojson_path).write_text(
        json.dumps(
            {
                "type": "FeatureCollection",
                "crs": {"type": "name", "properties": {"name": "urn:ogc:def:crs:EPSG::25830"}},
                "features": [],
            }
        ),
        encoding="utf-8",
    )

    summary = run_gate1_evaluation(tmp_path, force_refresh=False)
    assert summary.gate1.hard_exclusion_area_m2 == pytest.approx(2500.0)
    assert summary.gate1.net_free_area_after_phase1_m2 == pytest.approx(7500.0)
    assert summary.gate1.overall_verdict == GateVerdict.CONDICIONADO

    net_gdf = gpd.read_file(tmp_path / summary.net_buildable_geojson_path)
    assert str(net_gdf.crs) == "EPSG:25830"
    assert {"zone_id", "area_m2", "area_ha", "pct_of_parcel", "geometry"}.issubset(set(net_gdf.columns))
    assert float(net_gdf["area_m2"].sum()) == pytest.approx(7500.0)


# ---------------------------------------------------------------------------
# Test de integración real no destructivo sobre data/processed/
# ---------------------------------------------------------------------------


@pytest.mark.rf("RF-013")
def test_run_gate1_evaluation_real_parcel_non_destructive_integration() -> None:
    """Ejecuta T1.4 leyendo sin sobrescribir los artefactos reales de T1.2/T1.3 y valida Phase1Summary."""
    upstream_files = [
        REPO_ROOT / "data" / "processed" / "phase0_summary.json",
        REPO_ROOT / "data" / "processed" / "phase1_state_screening.json",
        REPO_ROOT / "data" / "processed" / "phase1_state_layers_epsg25830.geojson",
        REPO_ROOT / "data" / "processed" / "phase1_drove_roads_bands_epsg25830.geojson",
        REPO_ROOT / "data" / "processed" / "phase1_gva_screening.json",
        REPO_ROOT / "data" / "processed" / "phase1_gva_layers_epsg25830.geojson",
    ]
    hashes_before = {p: compute_sha256(p) for p in upstream_files}

    summary = run_gate1_evaluation(REPO_ROOT, force_refresh=False)

    # 1. Garantía estricta de lectura no destructiva sobre T1.2 y T1.3
    for p, digest in hashes_before.items():
        assert compute_sha256(p) == digest, f"Archivo de fase previa modificado indebidamente: {p}"

    # 2. Validación de contrato Phase1Summary en disco
    summary_path = REPO_ROOT / "data" / "processed" / "phase1_summary.json"
    assert summary_path.is_file()
    loaded = Phase1Summary.model_validate_json(summary_path.read_text(encoding="utf-8"))

    assert loaded.cadastral_reference_20 == "12114A002001050000QP"
    assert loaded.crs_metric == "EPSG:25830"
    assert loaded.parcel_geojson_path == "data/processed/parcel_12114A002001050000QP_epsg25830.geojson"
    assert loaded.raw_manifest_path == "data/raw/phase1/manifest_phase1.json"
    assert loaded.exclusion_zones_geojson_path == "data/processed/phase1_exclusion_zones_epsg25830.geojson"
    assert loaded.net_buildable_geojson_path == "data/processed/phase1_net_buildable_epsg25830.geojson"
    assert loaded.interactive_map_html_path == "reports/maps/01_afecciones_ambientales.html"
    assert loaded.didactic_report_md_path == "reports/01_informe_fase1.md"

    # 3. Balance superficial sin doble conteo
    assert len(loaded.gate1.criteria) == 8
    assert abs(
        (loaded.gate1.hard_exclusion_area_m2 + loaded.gate1.net_free_area_after_phase1_m2)
        - loaded.gate1.parcel_geometric_area_m2
    ) <= 0.5
    assert loaded.eia_assessment.eia_category == EiaCategory.EXENTA_UMBRAL_ESTATAL
    assert loaded.eia_assessment.annex_iii_sensitivity_triggered is True
    assert loaded.valencian_regulatory.combined_forest_union_area_m2 == pytest.approx(6854.64, abs=0.5)
    assert loaded.gate1.overall_verdict == GateVerdict.NO_GO

    # 4. Manifiesto unificado SHA-256
    manifest_path = REPO_ROOT / loaded.raw_manifest_path
    assert manifest_path.is_file()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert manifest["total_artifacts"] == len(manifest["artifacts"]) == 54
    for art in manifest["artifacts"]:
        raw_p = REPO_ROOT / art["raw_file_path"]
        assert raw_p.is_file()
        assert compute_sha256(raw_p) == art["sha256"]

    # 5. GeoJSONs en EPSG:25830
    excl_path = REPO_ROOT / loaded.exclusion_zones_geojson_path
    assert excl_path.is_file()
    excl_gdf = gpd.read_file(excl_path)
    assert str(excl_gdf.crs) == "EPSG:25830"
    assert {"layer_key", "layer_title", "source_provider", "category", "area_m2", "area_ha", "geometry"}.issubset(
        set(excl_gdf.columns)
    )
    assert len(excl_gdf) > 0
    assert all(g.geom_type in ("Polygon", "MultiPolygon") and g.area > 0.0 for g in excl_gdf.geometry)
    assert all(float(a) > 0.0 for a in excl_gdf["area_m2"])

    net_path = REPO_ROOT / loaded.net_buildable_geojson_path
    assert net_path.is_file()
    net_gdf = gpd.read_file(net_path)
    assert str(net_gdf.crs) == "EPSG:25830"
    assert len(net_gdf) == 0
