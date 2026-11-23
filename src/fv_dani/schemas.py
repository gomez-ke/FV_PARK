"""Contratos de datos Pydantic v2 (Fases 0 y 1) y auditoría de gobernanza del Harness SDD."""

from enum import Enum
from pathlib import Path
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field, model_validator
import yaml


class GateVerdict(str, Enum):
    GO = "GO"
    CONDICIONADO = "CONDICIONADO"
    NO_GO = "NO_GO"


class HarnessAuditResult(BaseModel):
    """Resultado de la auditoría del Harness SDD (RF-000)."""

    agents_md_exists: bool
    memory_md_exists: bool
    memory_md_line_count: int = Field(..., le=50)
    cadastral_reference: str
    crs_metric: str = Field(..., pattern=r"^EPSG:25830$")
    crs_web: str = Field(..., pattern=r"^EPSG:4326$")
    required_dirs_exist: bool


class SubparcelCrop(BaseModel):
    """Subparcela rústica / cultivo oficial según OVC Catastro (RF-001)."""

    subparcel_code: str
    crop_code: str
    crop_description: str
    productive_intensity: int = Field(..., ge=0)
    area_m2: float = Field(..., gt=0.0)
    area_ha: float = Field(..., gt=0.0)


class CadastralParcelData(BaseModel):
    """Caracterización alfanumérica y geométrica de la parcela (RF-001)."""

    cadastral_reference_20: str = Field(..., min_length=20, max_length=20)
    cadastral_reference_14: str = Field(..., min_length=14, max_length=14)
    autonomous_community: str
    province_name: str
    province_code: str
    municipality_name: str
    municipality_catastro_code: str
    municipality_ine_code: str
    polygon_number: str
    parcel_number: str
    paraje_name: str
    land_class: str  # Ej. "Rústico"
    main_use: str    # Ej. "Agrario"
    cadastral_area_m2: float = Field(..., gt=0.0)
    cadastral_area_ha: float = Field(..., gt=0.0)
    geometric_area_m2: float = Field(..., gt=0.0)
    geometric_area_ha: float = Field(..., gt=0.0)
    area_discrepancy_pct: float
    perimeter_m: float = Field(..., gt=0.0)
    centroid_epsg25830_x: float
    centroid_epsg25830_y: float
    centroid_epsg4326_lon: float
    centroid_epsg4326_lat: float
    bbox_epsg25830: List[float] = Field(..., min_length=4, max_length=4)
    subparcels: List[SubparcelCrop] = Field(default_factory=list)
    raw_ovc_json_path: str
    raw_wfs_gml_path: str
    processed_geojson_path: str


class TopographyMetrics(BaseModel):
    """Estadísticas topográficas calculadas en EPSG:25830 sobre MDT IGN (RF-002)."""

    crs: str = Field(default="EPSG:25830", pattern=r"^EPSG:25830$")
    mdt_source: str
    mdt_resolution_m: float = Field(..., gt=0.0)
    pixel_count_inside_parcel: int = Field(..., gt=0)
    elevation_min_m: float
    elevation_max_m: float
    elevation_mean_m: float
    elevation_range_m: float = Field(..., ge=0.0)
    slope_mean_pct: float = Field(..., ge=0.0)
    slope_median_pct: float = Field(..., ge=0.0)
    slope_p90_pct: float = Field(..., ge=0.0)
    slope_max_pct: float = Field(..., ge=0.0)
    slope_mean_deg: float = Field(..., ge=0.0, le=90.0)
    area_pct_slope_lt_12: float = Field(..., ge=0.0, le=100.0)
    area_pct_slope_12_to_15: float = Field(..., ge=0.0, le=100.0)
    area_pct_slope_15_to_20: float = Field(..., ge=0.0, le=100.0)
    area_pct_slope_gt_20: float = Field(..., ge=0.0, le=100.0)
    usable_area_slope_le_20_ha: float = Field(..., ge=0.0)
    dominant_aspect_deg: float = Field(..., ge=0.0, le=360.0)
    dominant_aspect_cardinal: str
    raw_mdt_tif_path: str


class AccessAndAdjacencyMetrics(BaseModel):
    """Métricas de colindancia catastral y accesos viarios en EPSG:25830 (RF-003)."""

    crs: str = Field(default="EPSG:25830", pattern=r"^EPSG:25830$")
    search_buffer_neighbors_m: float = Field(..., gt=0.0)
    search_buffer_roads_m: float = Field(..., gt=0.0)
    adjacent_parcels_touching_count: int = Field(..., ge=0)
    nearby_parcels_100m_count: int = Field(..., ge=0)
    adjacent_parcel_references: List[str]
    roads_found_count: int = Field(..., ge=0)
    min_access_distance_m: float = Field(..., ge=0.0)
    direct_road_access: bool
    nearest_road_type: str
    nearest_road_name: Optional[str] = None
    nearest_point_on_parcel_epsg25830: List[float] = Field(..., min_length=2, max_length=2)
    nearest_point_on_road_epsg25830: List[float] = Field(..., min_length=2, max_length=2)
    neighbors_geojson_path: str
    roads_geojson_path: str


class Gate0CriterionEvaluation(BaseModel):
    """Evaluación individual de un criterio del Gate 0 (RF-004)."""

    criterion_name: str
    verdict: GateVerdict
    measured_value: str
    threshold_reference: str
    justification: str


class Gate0Assessment(BaseModel):
    """Resultado consolidado de la matriz Gate 0 (RF-004)."""

    overall_verdict: GateVerdict
    criteria: List[Gate0CriterionEvaluation]
    recommended_structure_preliminary: str
    summary_explanation: str


class Phase0Summary(BaseModel):
    """Contrato raíz exportado a data/processed/phase0_summary.json (RF-004)."""

    phase: str = "SPEC-00-bootstrap-catastro"
    harness_audit: HarnessAuditResult
    parcel: CadastralParcelData
    topography: TopographyMetrics
    access_and_adjacency: AccessAndAdjacencyMetrics
    gate0: Gate0Assessment
    interactive_map_html_path: str


def audit_harness(repo_root: Path) -> HarnessAuditResult:
    """Audita la estructura, gobernanza y archivos de configuración del repositorio (RF-000)."""
    agents_md = repo_root / "AGENTS.md"
    memory_md = repo_root / "MEMORY.md"
    params_path = repo_root / "config" / "project_params.yaml"
    catalog_path = repo_root / "config" / "wfs_wms_catalog.yaml"

    if not agents_md.is_file():
        raise ValueError(f"No existe AGENTS.md en {repo_root}")
    if not memory_md.is_file():
        raise ValueError(f"No existe MEMORY.md en {repo_root}")
    if not params_path.is_file():
        raise ValueError(f"No existe config/project_params.yaml en {repo_root}")
    if not catalog_path.is_file():
        raise ValueError(f"No existe config/wfs_wms_catalog.yaml en {repo_root}")

    memory_lines = memory_md.read_text(encoding="utf-8").splitlines()
    memory_line_count = len(memory_lines)
    if memory_line_count > 50:
        raise ValueError(
            f"MEMORY.md supera el límite estricto de 50 líneas: tiene {memory_line_count} líneas."
        )

    params_data = yaml.safe_load(params_path.read_text(encoding="utf-8")) or {}
    catalog_data = yaml.safe_load(catalog_path.read_text(encoding="utf-8")) or {}

    project_cfg = params_data.get("project")
    thresholds_cfg = params_data.get("technical_thresholds")
    if not isinstance(project_cfg, dict) or not isinstance(thresholds_cfg, dict):
        raise ValueError("Faltan bloques obligatorios ('project', 'technical_thresholds') en project_params.yaml")

    for req_key in ("cadastral_reference", "crs_metric", "crs_web"):
        if req_key not in project_cfg:
            raise ValueError(f"Falta la clave obligatoria project.{req_key} en project_params.yaml")

    services_cfg = catalog_data.get("services")
    if not isinstance(services_cfg, dict) or "catastro" not in services_cfg or "ign_cnig" not in services_cfg:
        raise ValueError("Faltan servicios obligatorios ('catastro', 'ign_cnig') en wfs_wms_catalog.yaml")

    required_dirs = [
        repo_root / "data" / "raw",
        repo_root / "data" / "processed",
        repo_root / "reports" / "maps",
        repo_root / "specs",
    ]
    for d in required_dirs:
        d.mkdir(parents=True, exist_ok=True)

    all_dirs_exist = all(d.is_dir() for d in required_dirs)

    return HarnessAuditResult(
        agents_md_exists=agents_md.is_file(),
        memory_md_exists=memory_md.is_file(),
        memory_md_line_count=memory_line_count,
        cadastral_reference=str(project_cfg["cadastral_reference"]),
        crs_metric=str(project_cfg["crs_metric"]),
        crs_web=str(project_cfg["crs_web"]),
        required_dirs_exist=all_dirs_exist,
    )


# ---------------------------------------------------------------------------
# Contratos de datos Pydantic v2 — Fase 1 (SPEC-01-urban-ambiental)
# ---------------------------------------------------------------------------


class EiaCategory(str, Enum):
    ORDINARIA_ANEXO_I = "EIA_ORDINARIA_ANEXO_I"
    SIMPLIFICADA_ANEXO_II = "EIA_SIMPLIFICADA_ANEXO_II"
    EXENTA_UMBRAL_ESTATAL = "EXENTA_UMBRAL_ESTATAL"


class RestrictionSeverity(str, Enum):
    HARD_EXCLUSION = "HARD_EXCLUSION"
    CONDITIONAL = "CONDITIONAL"
    NONE = "NONE"


class RawLayerArtifact(BaseModel):
    """Registro de trazabilidad Zero-Hallucination de cada descarga bruta en data/raw/phase1/."""

    layer_key: str
    layer_name: str
    source_agency: str  # "MITECO", "IEPNB", "GVA_ICV"
    service_type: str   # "WFS_GEOJSON", "WFS_GML", "ARCGIS_REST", "WMS_GETFEATUREINFO"
    endpoint_url: str
    raw_file_path: str
    sha256: str = Field(..., min_length=64, max_length=64)
    downloaded_at_utc: str
    http_status: int = Field(..., ge=200, lt=400)
    feature_count: int = Field(..., ge=0)


class WmsSensitivitySample(BaseModel):
    """Muestra puntual WMS GetFeatureInfo sobre la parcela en EPSG:25830 (RF-010)."""

    sample_label: str
    x_epsg25830: float
    y_epsg25830: float
    status: str = Field(default="OK", pattern=r"^(OK|NODATA)$")
    gray_index: Optional[int] = Field(default=None, ge=0, le=4)
    class_label: str
    sensitivity_index_value: Optional[float] = None


class MitecoSensitivityResult(BaseModel):
    """Evaluación consolidada de Sensibilidad Ambiental Fotovoltaica MITECO (RF-010)."""

    worst_gray_index: Optional[int] = Field(default=None, ge=0, le=4)
    worst_class_label: str
    sensitivity_index_max: Optional[float] = None
    samples: List[WmsSensitivitySample] = Field(..., min_length=1)
    exclusion_indicators_intersecting: List[str] = Field(default_factory=list)
    weighted_indicators_intersecting: List[str] = Field(default_factory=list)
    verdict: GateVerdict
    note: str


class LayerScreeningResult(BaseModel):
    """Resultado métrico del cruce espacial de una capa oficial en EPSG:25830 (RF-010/011/012)."""

    layer_key: str
    layer_name: str
    source_agency: str
    category: str
    crs: str = Field(default="EPSG:25830", pattern=r"^EPSG:25830$")
    search_buffer_m: float = Field(..., gt=0.0)
    features_in_buffer_count: int = Field(..., ge=0)
    intersects: bool
    affected_area_m2: float = Field(..., ge=0.0)
    affected_area_ha: float = Field(..., ge=0.0)
    affected_pct: float = Field(..., ge=0.0, le=100.0)
    min_distance_m: Optional[float] = Field(default=None, ge=0.0)
    restriction_severity: RestrictionSeverity
    verdict: GateVerdict
    intersecting_attributes: List[Dict[str, Any]] = Field(default_factory=list)
    nearby_attributes: List[Dict[str, Any]] = Field(default_factory=list)
    raw_artifact_paths: List[str] = Field(default_factory=list)


class DroveRoadEvaluation(BaseModel):
    """Análisis detallado de una vía pecuaria y su banda de protección legal en EPSG:25830 (RF-011)."""

    name: str
    source_layer: str
    category: str  # "Cañada", "Cordel", "Vereda", "Colada", "Otros"
    legal_width_m: float = Field(..., ge=0.0)
    half_buffer_applied_m: float = Field(..., ge=0.0)
    geometry_type_official: str
    distance_to_official_geom_m: float = Field(..., ge=0.0)
    distance_to_legal_band_m: float = Field(..., ge=0.0)
    official_geom_intersects_parcel: bool
    legal_band_intersects_parcel: bool
    band_affected_area_m2: float = Field(..., ge=0.0)
    band_affected_area_ha: float = Field(..., ge=0.0)
    is_canada_de_benabal: bool = False
    legal_status_note: str


class StateScreeningResult(BaseModel):
    """Consolidado de cruces estatales MITECO/IEPNB y Vías Pecuarias CV (RF-010, RF-011)."""

    crs: str = Field(default="EPSG:25830", pattern=r"^EPSG:25830$")
    search_buffer_m: float = Field(default=2000.0, gt=0.0)
    miteco_sensitivity: MitecoSensitivityResult
    sensitivity_indicator_layers: List[LayerScreeningResult]  # ea_indicador_excl_ftv, ea_indicador_pond_ftv
    biodiversity_and_forest_layers: List[LayerScreeningResult]  # RN2000, ENP, IBAs, propiedad_montes, mfe25_uso
    hydrology_layers: List[LayerScreeningResult]  # DPH_Deslindado, DPH_Estimado, ZFP, q10, q100, q500, rios_mdt100
    drove_road_layers: List[LayerScreeningResult]  # rgvp_2024, icv_vias_pecuarias_9
    drove_roads_detected: List[DroveRoadEvaluation] = Field(default_factory=list)
    canada_de_benabal_verified: bool
    benabal_band_overlap_m2: float = Field(default=0.0, ge=0.0)
    canada_de_benabal_summary: str
    raw_artifacts: List[RawLayerArtifact]
    state_layers_geojson_path: str
    drove_roads_bands_geojson_path: str


class SubparcelForestryCheck(BaseModel):
    """Verificación autonómica GVA de la subparcela catastral 'b' (PINAR MADERABLE) (RF-012)."""

    subparcel_code: str = "b"
    cadastral_crop_code: str = "MM"
    cadastral_crop_description: str = "PINAR MADERABLE"
    cadastral_area_m2: float = Field(..., gt=0.0)
    cadastral_area_ha: float = Field(..., gt=0.0)
    tfepatfor_affected_area_m2: float = Field(..., ge=0.0)
    ivm_montes_affected_area_m2: float = Field(..., ge=0.0)
    ivr_montes_affected_area_m2: float = Field(..., ge=0.0)
    montes_conselleria_affected_area_m2: float = Field(..., ge=0.0)
    masas_forestales_affected_area_m2: float = Field(..., ge=0.0)
    mfe50_forest_affected_area_m2: float = Field(..., ge=0.0)
    union_gva_forest_inside_parcel_m2: float = Field(..., ge=0.0)
    union_gva_forest_inside_parcel_ha: float = Field(..., ge=0.0)
    official_forestry_classification: str
    forestry_species_or_type: Optional[str] = None
    scale_discrepancy_warning: bool
    legal_implication_summary: str


class GvaScreeningResult(BaseModel):
    """Consolidado de cruces autonómicos ICV/GVA Comunitat Valenciana (RF-012, 100% desacoplado de T1.2)."""

    crs: str = Field(default="EPSG:25830", pattern=r"^EPSG:25830$")
    search_buffer_m: float = Field(default=2000.0, gt=0.0)
    municipality_planning_classification: str
    municipality_planning_zonification: str
    planning_layers: List[LayerScreeningResult]  # Clasificacion, Zonificacion, IVM.Planeamiento, IVM.Agricolas, IVM.Urbano
    forest_and_green_infra_layers: List[LayerScreeningResult]  # IVR.TFEPATFOR, IVM.Montes, IVR.Montes, REST 25, 49, 41
    biodiversity_flood_and_wetlands_layers: List[LayerScreeningResult]  # IVM.RN2000, IVM.ENP, IVM.Humedales, IVR.Inundacion, PATRICOVA 4..10, Cauces 3
    heritage_and_landscape_layers: List[LayerScreeningResult]  # IVM.CulturalPol, BIC.Entornos, IVM.PaisajePol, IVM.ConectoresPol, IVR.CorredoresTerritoriales
    subparcel_b_forestry_check: SubparcelForestryCheck
    raw_artifacts: List[RawLayerArtifact]
    gva_layers_geojson_path: str


class EiaAssessment(BaseModel):
    """Encuadre de Evaluación de Impacto Ambiental (Ley 21/2013 + RD 445/2023) (RF-013)."""

    applicable_law: str = "Ley 21/2013 modificada por RD 445/2023"
    gross_parcel_area_ha: float = Field(..., gt=0.0)
    net_free_area_ha: float = Field(..., ge=0.0)
    eia_category: EiaCategory
    rn2000_or_enp_direct_overlap: bool
    annex_iii_sensitivity_triggered: bool
    justification: str


class ValencianRegulatoryAssessment(BaseModel):
    """Evaluación normativa combinada (estatal montes + CV) en Gate 1 (RF-013)."""

    applicable_framework: str = (
        "Decreto-ley 14/2020 modificado por Ley 6/2024, PATFOR (D 58/2013), "
        "Ley 3/1993 Forestal CV, Ley 3/2014 Vías Pecuarias y PATRICOVA"
    )
    state_montes_publicos_affected_area_m2: float = Field(default=0.0, ge=0.0)
    state_mfe25_forest_affected_area_m2: float = Field(default=0.0, ge=0.0)
    combined_forest_union_area_m2: float = Field(default=0.0, ge=0.0)
    snu_municipal_10pct_rule_note: str
    urban_compatibility_verdict: GateVerdict
    forestry_patfor_verdict: GateVerdict
    sector_authorizations_required: List[str] = Field(default_factory=list)
    justification: str


class Gate1CriterionEvaluation(BaseModel):
    """Evaluación individual de un criterio en la matriz del Gate 1 (RF-013)."""

    criterion_name: str
    verdict: GateVerdict
    measured_value: str
    threshold_or_legal_reference: str
    justification: str


class Gate1Assessment(BaseModel):
    """Matriz final Gate 1 y balance de superficie libre tras exclusiones (RF-013)."""

    overall_verdict: GateVerdict
    criteria: List[Gate1CriterionEvaluation] = Field(..., min_length=8, max_length=8)
    parcel_geometric_area_m2: float = Field(..., gt=0.0)
    parcel_geometric_area_ha: float = Field(..., gt=0.0)
    hard_exclusion_area_m2: float = Field(..., ge=0.0)
    hard_exclusion_area_ha: float = Field(..., ge=0.0)
    hard_exclusion_pct: float = Field(..., ge=0.0, le=100.0)
    net_free_area_after_phase1_m2: float = Field(..., ge=0.0)
    net_free_area_after_phase1_ha: float = Field(..., ge=0.0)
    net_free_pct: float = Field(..., ge=0.0, le=100.0)
    cautionary_subparcel_b_area_m2: float = Field(default=0.0, ge=0.0)
    conditions_for_phase2: List[str] = Field(default_factory=list)
    summary_explanation: str

    @model_validator(mode="after")
    def _validate_area_balance(self) -> "Gate1Assessment":
        balance_diff = abs(
            (self.hard_exclusion_area_m2 + self.net_free_area_after_phase1_m2)
            - self.parcel_geometric_area_m2
        )
        if balance_diff > 0.5:
            raise ValueError(
                f"Descuadre geométrico en Gate1Assessment: exclusión ({self.hard_exclusion_area_m2}) + "
                f"libre ({self.net_free_area_after_phase1_m2}) != parcela ({self.parcel_geometric_area_m2})"
            )
        return self


class Phase1Summary(BaseModel):
    """Contrato raíz exportado a data/processed/phase1_summary.json (RF-013, RF-014)."""

    phase: str = "SPEC-01-urban-ambiental"
    cadastral_reference_20: str = Field(..., min_length=20, max_length=20)
    crs_metric: str = Field(default="EPSG:25830", pattern=r"^EPSG:25830$")
    parcel_geojson_path: str
    state_screening: StateScreeningResult
    gva_screening: GvaScreeningResult
    eia_assessment: EiaAssessment
    valencian_regulatory: ValencianRegulatoryAssessment
    gate1: Gate1Assessment
    raw_manifest_path: str
    exclusion_zones_geojson_path: str
    net_buildable_geojson_path: str
    interactive_map_html_path: str
    didactic_report_md_path: str


# ---------------------------------------------------------------------------
# Contratos de datos Pydantic v2 — Fase 2 (SPEC-02-red-recurso-layout)
# ---------------------------------------------------------------------------


class ScenarioEnvelopeMetrics(BaseModel):
    """Métricas de superficie edificable neta tras retranqueos en EPSG:25830 (RF-020)."""

    scenario_id: str  # "B1" o "B2"
    scenario_name: str
    crs: str = Field(default="EPSG:25830", pattern=r"^EPSG:25830$")
    parcel_gross_area_m2: float = Field(..., gt=0.0)
    boundary_setback_m: float = Field(..., ge=0.0)
    road_setback_m: float = Field(..., ge=0.0)
    boundary_excluded_area_m2: float = Field(..., ge=0.0)
    road_excluded_area_m2: float = Field(..., ge=0.0)
    mfe_forest_excluded_area_m2: float = Field(default=0.0, ge=0.0)
    net_area_m2: float = Field(..., ge=0.0)
    net_area_ha: float = Field(..., ge=0.0)
    net_area_pct_of_parcel: float = Field(..., ge=0.0, le=100.0)
    polygon_count: int = Field(..., ge=0)
    is_empty: bool
    geojson_path: str


class SetbacksAnalysisResult(BaseModel):
    """Resultado consolidado de retranqueos y envolventes B1/B2 en EPSG:25830 (RF-020)."""

    crs: str = Field(default="EPSG:25830", pattern=r"^EPSG:25830$")
    phase1_gate1_verdict: GateVerdict
    phase1_net_free_area_m2: float = Field(..., ge=0.0)
    didactic_override_note: str
    cadastral_building_area_m2: float = Field(default=0.0, ge=0.0)
    cadastral_building_note: str
    mfe25_overlap_area_m2: float = Field(default=0.0, ge=0.0)
    mfe50_overlap_area_m2: float = Field(default=0.0, ge=0.0)
    mfe_union_area_m2: float = Field(default=0.0, ge=0.0)
    scenario_b1: ScenarioEnvelopeMetrics
    scenario_b2: ScenarioEnvelopeMetrics
    setbacks_geojson_path: str


class SolsticeShadingAnalysis(BaseModel):
    """Cálculo solar de pitch mínimo sin autosombreado el 21 de diciembre (RF-021)."""

    latitude_deg: float = Field(..., ge=-66.5, le=66.5)
    date_label: str = "21 de diciembre (solsticio de invierno)"
    solar_window_start_h: float = Field(..., ge=0.0, lt=24.0)
    solar_window_end_h: float = Field(..., gt=0.0, le=24.0)
    min_solar_altitude_deg: float = Field(..., gt=0.0)
    noon_solar_altitude_deg: float = Field(..., gt=0.0)
    table_chord_m: float = Field(..., gt=0.0)
    tilt_deg: float = Field(..., gt=0.0, lt=90.0)
    min_pitch_m: float = Field(..., gt=0.0)
    max_gcr_no_shading: float = Field(..., gt=0.0, le=1.0)


class LayoutScenarioResult(BaseModel):
    """Dimensionamiento geométrico y eléctrico de un layout sobre B1 o B2 (RF-021)."""

    layout_id: str  # "B1_FIXED", "B1_TRACKER", "B2_FIXED", "B2_TRACKER"
    envelope_scenario: str  # "B1" o "B2"
    structure_type: str  # "FIXED_SOUTH_2V" o "TRACKER_1AX_NS_1V"
    crs: str = Field(default="EPSG:25830", pattern=r"^EPSG:25830$")
    module_model_reference: str
    module_power_wp: float = Field(..., gt=0.0)
    modules_per_table: int = Field(..., gt=0)
    modules_per_string: int = Field(..., gt=0)
    tilt_deg: float = Field(..., ge=0.0, le=90.0)  # Fija: 28.0° | Seguidor: inclinación de eje (0.0°)
    azimuth_deg: float = Field(..., ge=0.0, le=360.0)  # Brújula: 180.0° = Sur / Eje N-S
    tracker_max_tilt_deg: Optional[float] = Field(default=None, ge=0.0, le=90.0)  # 55.0° para seguidor
    pitch_m: float = Field(..., gt=0.0)
    gcr: float = Field(..., gt=0.0, le=1.0)  # GCR geométrico nominal = chord_m / pitch_m
    backtracking_critical_angle_deg: Optional[float] = Field(default=None, ge=0.0, le=90.0)
    ct_pad_placed: bool
    ct_pad_area_m2: float = Field(..., ge=0.0)
    n_tables: int = Field(..., ge=0)
    n_strings: int = Field(..., ge=0)
    n_modules: int = Field(..., ge=0)
    power_kwp: float = Field(..., ge=0.0)
    power_mwp: float = Field(..., ge=0.0)
    power_kwac: float = Field(..., ge=0.0)
    power_mwac: float = Field(..., ge=0.0)
    dc_ac_ratio: float = Field(..., ge=0.0)  # 0.0 si power_kwac == 0.0
    table_footprint_area_m2: float = Field(..., ge=0.0)  # Área horizontal proyectada en planta
    usable_envelope_area_m2: float = Field(..., ge=0.0)  # Área neta tras descontar ct_pad_area_m2
    usable_envelope_area_ha: float = Field(..., ge=0.0)
    power_density_mwp_per_ha: float = Field(..., ge=0.0)
    all_tables_within_envelope: bool
    geojson_path: str

    @model_validator(mode="after")
    def _check_string_and_power_consistency(self) -> "LayoutScenarioResult":
        if self.n_modules != self.n_strings * self.modules_per_string:
            raise ValueError(
                f"Inconsistencia de strings en {self.layout_id}: "
                f"n_modules ({self.n_modules}) != n_strings ({self.n_strings}) * {self.modules_per_string}"
            )
        expected_kwp = (self.n_modules * self.module_power_wp) / 1000.0
        if abs(self.power_kwp - expected_kwp) > 0.05:
            raise ValueError(
                f"Inconsistencia power_kwp en {self.layout_id}: {self.power_kwp} != {expected_kwp}"
            )
        if abs(self.power_mwp - (self.power_kwp / 1000.0)) > 1e-4:
            raise ValueError(
                f"Inconsistencia power_mwp en {self.layout_id}: {self.power_mwp} != {self.power_kwp / 1000.0}"
            )
        if abs(self.power_mwac - (self.power_kwac / 1000.0)) > 1e-4:
            raise ValueError(
                f"Inconsistencia power_mwac en {self.layout_id}: {self.power_mwac} != {self.power_kwac / 1000.0}"
            )
        if self.power_kwac == 0.0:
            if self.dc_ac_ratio != 0.0:
                raise ValueError(f"dc_ac_ratio debe ser 0.0 cuando power_kwac == 0.0 en {self.layout_id}")
        else:
            expected_ratio = self.power_kwp / self.power_kwac
            if abs(self.dc_ac_ratio - expected_ratio) > 0.02:
                raise ValueError(
                    f"Inconsistencia dc_ac_ratio en {self.layout_id}: {self.dc_ac_ratio} != {expected_ratio}"
                )
        return self


class LayoutComparisonResult(BaseModel):
    """Comparativa consolidada de layouts B1/B2 Fija vs. Seguidor 1 Eje (RF-021)."""

    crs: str = Field(default="EPSG:25830", pattern=r"^EPSG:25830$")
    solstice_design_shading: SolsticeShadingAnalysis
    solstice_optimal_shading_ref: Optional[SolsticeShadingAnalysis] = None
    scenarios: List[LayoutScenarioResult] = Field(..., min_length=4, max_length=4)
    recommended_layout_id: str
    recommendation_note: str


class PvgisMonthlyEntry(BaseModel):
    """Registro mensual de PVcalc (12 meses) (RF-022)."""

    month: int = Field(..., ge=1, le=12)
    e_m_kwh_kwp: float = Field(..., ge=0.0)
    h_i_m_kwh_m2: float = Field(..., ge=0.0)
    sd_m_kwh_kwp: Optional[float] = Field(default=None, ge=0.0)


class PvgisPvcalcSummary(BaseModel):
    """Resultados anuales, pérdidas y serie mensual de PVGIS PVcalc (RF-022)."""

    config_id: str  # "fixed_optimal", "fixed_design", "tracker_1axis"
    mounting_type: str  # "fixed" o "inclined_axis"
    radiation_db: str
    slope_deg: float = Field(..., ge=0.0, le=90.0)
    azimuth_deg: Optional[float] = Field(default=None, ge=-180.0, le=360.0)  # Convención PVGIS (0°=Sur); None si "-" en inclined_axis
    e_y_kwh_kwp: float = Field(..., gt=0.0)
    h_i_y_kwh_m2: float = Field(..., gt=0.0)
    sd_y_kwh_kwp: Optional[float] = Field(default=None, ge=0.0)
    loss_aoi_pct: float
    loss_spectral_pct: Optional[float] = None  # l_spec en outputs.totals[key] (puede venir como str o "N/A")
    loss_temp_irrad_pct: float
    loss_total_pct: float
    monthly: List[PvgisMonthlyEntry] = Field(..., min_length=12, max_length=12)


class PvgisVariableStats(BaseModel):
    """Estadísticas interanuales (MRcalc 2005–2023) para P50/P90 en Fase 3 (RF-022)."""

    variable_name: str  # "GHI", "GII_opt", "GII_design", "DNI"
    years_count: int = Field(..., ge=1)
    start_year: int
    end_year: int
    mean_kwh_m2_yr: float = Field(..., ge=0.0)
    std_kwh_m2_yr: float = Field(..., ge=0.0)
    std_pct: float = Field(..., ge=0.0)
    min_kwh_m2_yr: float = Field(..., ge=0.0)
    max_kwh_m2_yr: float = Field(..., ge=0.0)


class PvgisHorizonPoint(BaseModel):
    """Punto de perfil de horizonte DEM 360° (printhorizon) (RF-022)."""

    azimuth_deg: float = Field(..., ge=-180.0, le=360.0)
    horizon_height_deg: float = Field(..., ge=0.0, le=90.0)


class PvgisSolarResourceResult(BaseModel):
    """Consolidado de recurso solar PVGIS v5.3 y TMY 8760 h (RF-022)."""

    latitude_deg: float
    longitude_deg: float
    elevation_pvgis_m: Optional[float] = None
    radiation_db: str
    fixed_optimal: PvgisPvcalcSummary
    fixed_design: PvgisPvcalcSummary
    tracker_1axis: PvgisPvcalcSummary
    mrcalc_ghi: PvgisVariableStats
    mrcalc_gii_opt: PvgisVariableStats
    mrcalc_gii_design: PvgisVariableStats
    mrcalc_dni: PvgisVariableStats
    horizon_points_count: int = Field(..., gt=0)
    horizon_max_deg: float = Field(..., ge=0.0, le=90.0)
    horizon_mean_deg: float = Field(..., ge=0.0, le=90.0)
    horizon_profile: List[PvgisHorizonPoint] = Field(..., min_length=1)
    tmy_hours_count: int = Field(..., ge=8760, le=8760)
    tmy_file_path: str = "data/raw/phase2/pvgis/pvgis_tmy_8760h.json"
    raw_artifacts: List[RawLayerArtifact] = Field(..., min_length=6)


class GridAssetSummary(BaseModel):
    """Elemento eléctrico o expediente PV cercano medido en EPSG:25830 (RF-023)."""

    source: str  # "OSM" o "GVA_2601"
    asset_category: str  # "substation", "line_at", "line_mt", "pv_plant", "switching_center"
    stage_or_tag: str
    name: Optional[str] = None
    voltage_kv: Optional[float] = Field(default=None, ge=0.0)
    power_mw: Optional[float] = Field(default=None, ge=0.0)
    distance_m: float = Field(..., ge=0.0)


class EvacuationCorridorOption(BaseModel):
    """Corredor preliminar de evacuación y cruzamientos territoriales en EPSG:25830 (RF-023)."""

    option_id: str  # "MT_DISTRIBUTION" o "AT_SUBSTATION"
    target_description: str
    target_voltage_kv: Optional[float] = None
    line_length_m: float = Field(..., ge=0.0)
    corridor_buffer_m: float = Field(..., gt=0.0)
    corridor_area_m2: float = Field(..., ge=0.0)
    exceeds_phase1_2km_buffer: bool = False  # True si line_length_m > 2000.0 m (fuera del radio cubierto en Fase 1)
    crossed_phase1_layers: List[str] = Field(default_factory=list)
    crosses_canada_de_benabal_band: bool = False
    crosses_rn2000: bool = False
    crosses_forest_ivm_or_mfe: bool = False
    required_crossing_permits: List[str] = Field(default_factory=list)


class GridCapacityStatus(str, Enum):
    CONSULTA_PORTAL_REQUERIDA = "CONSULTA_PORTAL_REQUERIDA"
    VERIFICADA_ARCHIVO_LOCAL = "VERIFICADA_ARCHIVO_LOCAL"


class GridAndEvacuationResult(BaseModel):
    """Inventario de red eléctrica, expedientes GVA, capacidad Zero-Hallucination y evacuación (RF-023)."""

    crs: str = Field(default="EPSG:25830", pattern=r"^EPSG:25830$")
    osm_search_radius_m: float = Field(..., gt=0.0)
    gva_search_radius_m: float = Field(..., gt=0.0)
    osm_substations_count: int = Field(..., ge=0)
    osm_at_lines_count: int = Field(..., ge=0)
    osm_mt_lines_cables_count: int = Field(..., ge=0)
    gva_fv_counts_by_stage: Dict[str, int] = Field(default_factory=dict)
    nearest_osm_substation: Optional[GridAssetSummary] = None
    nearest_osm_at_line: Optional[GridAssetSummary] = None
    nearest_osm_mt_line: Optional[GridAssetSummary] = None
    nearest_gva_substation: Optional[GridAssetSummary] = None
    nearest_gva_line: Optional[GridAssetSummary] = None
    nearest_gva_expedientes: List[GridAssetSummary] = Field(default_factory=list)
    distribution_operator: str = "i-DE Redes Eléctricas Inteligentes (Iberdrola Distribución)"
    transmission_operator: str = "Red Eléctrica de España (REE)"
    capacity_status: GridCapacityStatus = GridCapacityStatus.CONSULTA_PORTAL_REQUERIDA
    available_capacity_mw: Optional[float] = Field(default=None, ge=0.0)
    capacity_note: str
    evacuation_mt_option: Optional[EvacuationCorridorOption] = None
    evacuation_at_option: Optional[EvacuationCorridorOption] = None
    grid_infra_geojson_path: str
    gva_fv_geojson_path: str
    evacuation_corridor_geojson_path: str
    raw_artifacts: List[RawLayerArtifact] = Field(default_factory=list)

    @model_validator(mode="after")
    def _enforce_zero_hallucination_capacity(self) -> "GridAndEvacuationResult":
        if (
            self.capacity_status == GridCapacityStatus.CONSULTA_PORTAL_REQUERIDA
            and self.available_capacity_mw is not None
        ):
            raise ValueError(
                "Política Zero-Hallucination violada: available_capacity_mw debe ser None "
                "cuando capacity_status == CONSULTA_PORTAL_REQUERIDA."
            )
        if (
            self.capacity_status == GridCapacityStatus.VERIFICADA_ARCHIVO_LOCAL
            and self.available_capacity_mw is None
        ):
            raise ValueError(
                "Inconsistencia en capacidad local: available_capacity_mw es obligatorio "
                "cuando capacity_status == VERIFICADA_ARCHIVO_LOCAL."
            )
        return self


class PreliminaryEnergyEstimate(BaseModel):
    """Estimación energética preliminar (layout x PVGIS) previa a pvlib Fase 3 (RF-024)."""

    layout_id: str
    power_kwp: float = Field(..., ge=0.0)
    power_kwac: float = Field(..., ge=0.0)
    specific_yield_kwh_kwp_yr: float = Field(..., ge=0.0)
    annual_energy_mwh_yr: float = Field(..., ge=0.0)
    capacity_factor_pct: float = Field(..., ge=0.0, le=100.0)
    interannual_sigma_pct: float = Field(..., ge=0.0)


class Gate2CriterionEvaluation(BaseModel):
    """Evaluación individual de criterio técnico en la matriz del Gate 2 (RF-024)."""

    criterion_name: str
    verdict: GateVerdict
    measured_value: str
    threshold_reference: str
    justification: str


class Gate2Assessment(BaseModel):
    """Matriz Gate 2 distinguiendo bloqueo regulatorio Fase 1 vs. viabilidad técnica Fase 2 (RF-024)."""

    inherited_phase1_verdict: GateVerdict
    inherited_phase1_net_free_area_m2: float = Field(..., ge=0.0)
    technical_phase2_verdict: GateVerdict
    overall_verdict: GateVerdict
    criteria: List[Gate2CriterionEvaluation] = Field(..., min_length=5, max_length=5)
    recommended_technical_option: str
    conditions_for_phase3: List[str] = Field(default_factory=list)
    summary_explanation: str


class Phase2Summary(BaseModel):
    """Contrato raíz exportado a data/processed/phase2_summary.json (RF-024, RF-025)."""

    phase: str = "SPEC-02-red-recurso-layout"
    cadastral_reference_20: str = Field(..., min_length=20, max_length=20)
    crs_metric: str = Field(default="EPSG:25830", pattern=r"^EPSG:25830$")
    parcel_geojson_path: str
    setbacks: SetbacksAnalysisResult
    layout_comparison: LayoutComparisonResult
    solar_resource: PvgisSolarResourceResult
    grid_and_evacuation: GridAndEvacuationResult
    preliminary_energy_estimates: List[PreliminaryEnergyEstimate] = Field(..., min_length=4, max_length=4)
    gate2: Gate2Assessment
    raw_manifest_path: str
    interactive_map_html_path: str
    didactic_report_md_path: str


# ---------------------------------------------------------------------------
# Contratos de datos Pydantic v2 — Fase 3 (SPEC-03-simulacion-pvlib)
# ---------------------------------------------------------------------------


class Phase3FileDigest(BaseModel):
    """Registro de integridad SHA-256 de un archivo de entrada o salida de Fase 3 (RF-034)."""

    artifact_key: str
    role: str  # "INPUT_PHASE2_RAW", "INPUT_PHASE2_PROCESSED", "INPUT_CONFIG", "OUTPUT_HOURLY_CSV"
    file_path: str
    sha256: str = Field(..., min_length=64, max_length=64)
    size_bytes: int = Field(..., ge=0)
    verified_at_utc: str


class EngineeringAssumptionRecord(BaseModel):
    """Registro explícito de supuesto parametrizado de ingeniería (Política assumption_not_datasheet)."""

    parameter_key: str
    label: str
    value: float
    unit: str
    classification: str = Field(
        default="assumption_not_datasheet",
        pattern=r"^assumption_not_datasheet$",
    )
    yaml_section: str = "simulation_phase3"
    rationale: str


class MeteoInputSummary(BaseModel):
    """Resumen validado de las entradas meteorológicas TMY y horizonte DEM (RF-030)."""

    tmy_file_path: str
    horizon_file_path: str
    radiation_db: str
    meteo_db: str
    latitude_deg: float = Field(..., ge=-90.0, le=90.0)
    longitude_deg: float = Field(..., ge=-180.0, le=180.0)
    elevation_m: float
    reference_year_utc: int
    irradiance_time_offset_h: float
    solar_time_offset_applied_h: float
    solar_time_offset_justification: str
    tmy_hours_count: int = Field(..., ge=8760, le=8760)
    annual_ghi_kwh_m2: float = Field(..., ge=0.0)
    annual_dni_kwh_m2: float = Field(..., ge=0.0)
    annual_dhi_kwh_m2: float = Field(..., ge=0.0)
    temp_air_mean_c: float
    temp_air_min_c: float
    temp_air_max_c: float
    wind_speed_10m_mean_m_s: float = Field(..., ge=0.0)
    wind_speed_2m_mean_m_s: float = Field(..., ge=0.0)
    horizon_points_count: int = Field(..., ge=2)
    horizon_max_deg: float = Field(..., ge=0.0, le=90.0)
    horizon_mean_deg: float = Field(..., ge=0.0, le=90.0)


class LossWaterfallStep(BaseModel):
    """Etapa secuencial del árbol completo de pérdidas (RF-032)."""

    stage_id: str
    stage_label: str
    energy_in_kwh: float = Field(..., ge=0.0)
    loss_kwh: float  # Puede ser negativo en la etapa térmica si hay ganancia neta en clima frío
    loss_pct_of_prev: float
    loss_pct_of_nominal: float
    energy_out_kwh: float = Field(..., ge=0.0)

    @model_validator(mode="after")
    def _check_step_conservation(self) -> "LossWaterfallStep":
        expected_loss = self.energy_in_kwh - self.energy_out_kwh
        if abs(self.loss_kwh - expected_loss) > 1e-2:
            raise ValueError(
                f"Descuadre en etapa {self.stage_id}: "
                f"energy_in ({self.energy_in_kwh}) - energy_out ({self.energy_out_kwh}) != loss ({self.loss_kwh})"
            )
        return self


class LossTreeResult(BaseModel):
    """Árbol completo de pérdidas (12 etapas telescópicas) y PR IEC 61724-1 (RF-032)."""

    poa_unshaded_energy_kwh: float = Field(..., ge=0.0)
    poa_nominal_energy_kwh: float = Field(..., ge=0.0)  # Base IEC 61724 (tras máscara horizonte DEM)
    annual_energy_net_kwh: float = Field(..., ge=0.0)
    total_loss_from_nominal_kwh: float
    total_loss_from_nominal_pct: float
    performance_ratio_pct: float = Field(..., ge=0.0)
    steps: List[LossWaterfallStep] = Field(..., min_length=12, max_length=12)

    @model_validator(mode="after")
    def _check_telescopic_conservation(self) -> "LossTreeResult":
        if abs(self.steps[0].energy_in_kwh - self.poa_unshaded_energy_kwh) > 1e-2:
            raise ValueError("La etapa 0 del waterfall debe iniciar en poa_unshaded_energy_kwh.")
        if abs(self.steps[0].energy_out_kwh - self.poa_nominal_energy_kwh) > 1e-2:
            raise ValueError("La salida de la etapa horizon_dem debe coincidir con poa_nominal_energy_kwh.")
        for idx in range(len(self.steps) - 1):
            curr_out = self.steps[idx].energy_out_kwh
            next_in = self.steps[idx + 1].energy_in_kwh
            if abs(curr_out - next_in) > 1e-2:
                raise ValueError(
                    f"Ruptura telescópica entre {self.steps[idx].stage_id} ({curr_out}) "
                    f"y {self.steps[idx + 1].stage_id} ({next_in})."
                )
        if abs(self.steps[-1].energy_out_kwh - self.annual_energy_net_kwh) > 1e-2:
            raise ValueError("La salida final del waterfall debe coincidir con annual_energy_net_kwh.")
        sum_losses = sum(s.loss_kwh for s in self.steps)
        expected_total = self.poa_unshaded_energy_kwh - self.annual_energy_net_kwh
        if abs(sum_losses - expected_total) > 0.05:
            raise ValueError(
                f"Suma de pérdidas ({sum_losses}) != diferencia inicio-fin ({expected_total})."
            )
        return self


class MonthlySimulationEntry(BaseModel):
    """Agregación mensual (12 meses) de la simulación horaria pvlib (RF-032)."""

    month: int = Field(..., ge=1, le=12)
    poa_kwh_m2: float = Field(..., ge=0.0)
    energy_net_kwh: float = Field(..., ge=0.0)
    energy_net_mwh: float = Field(..., ge=0.0)
    specific_yield_kwh_kwp: float = Field(..., ge=0.0)
    performance_ratio_pct: float = Field(..., ge=0.0)
    clipping_loss_kwh: float = Field(..., ge=0.0)
    mean_temp_cell_c: float


class UncertaintyBudget(BaseModel):
    """Desglose del presupuesto de incertidumbre combinado en cuadratura RSS (RF-033)."""

    interannual_source_variable: str  # "GII_design" (fija) o "GII_opt" (proxy documentado seguidor)
    interannual_proxy_note: str
    sigma_interannual_pct: float = Field(..., ge=0.0)
    sigma_dni_reference_pct: float = Field(..., ge=0.0)
    sigma_satellite_data_pct: float = Field(..., ge=0.0)
    sigma_transposition_pct: float = Field(..., ge=0.0)
    sigma_pv_model_pct: float = Field(..., ge=0.0)
    sigma_soiling_availability_pct: float = Field(..., ge=0.0)
    sigma_degradation_pct: float = Field(..., ge=0.0)
    sigma_total_year1_pct: float = Field(..., ge=0.0)
    sigma_lifetime_avg_pct: float = Field(..., ge=0.0)


class ExceedanceMetrics(BaseModel):
    """Niveles probabilísticos de excedencia P50 / P75 / P90 / P99 (RF-033)."""

    sigma_applied_pct: float = Field(..., ge=0.0)
    p50_mwh: float = Field(..., ge=0.0)
    p75_mwh: float = Field(..., ge=0.0)
    p90_mwh: float = Field(..., ge=0.0)
    p99_mwh: float = Field(..., ge=0.0)
    p50_specific_yield_kwh_kwp: float = Field(..., ge=0.0)
    p75_specific_yield_kwh_kwp: float = Field(..., ge=0.0)
    p90_specific_yield_kwh_kwp: float = Field(..., ge=0.0)
    p99_specific_yield_kwh_kwp: float = Field(..., ge=0.0)
    p90_to_p50_ratio: float = Field(..., ge=0.0, le=1.0)

    @model_validator(mode="after")
    def _check_exceedance_ordering(self) -> "ExceedanceMetrics":
        if self.sigma_applied_pct == 0.0:
            for val_name, val in (
                ("p75_mwh", self.p75_mwh),
                ("p90_mwh", self.p90_mwh),
                ("p99_mwh", self.p99_mwh),
            ):
                if abs(val - self.p50_mwh) > 1e-6:
                    raise ValueError(
                        f"Con sigma_applied_pct == 0.0, {val_name} ({val}) debe igualar p50_mwh ({self.p50_mwh})."
                    )
        elif self.p50_mwh > 0.0:
            if not (self.p75_mwh < self.p50_mwh):
                raise ValueError(
                    f"Orden probabilístico violado con sigma > 0: "
                    f"P75={self.p75_mwh} debe ser < P50={self.p50_mwh}."
                )
            if self.p75_mwh > 0.0:
                if not (self.p90_mwh < self.p75_mwh):
                    raise ValueError(
                        f"Orden probabilístico violado con sigma > 0: "
                        f"P90={self.p90_mwh} debe ser < P75={self.p75_mwh}."
                    )
            elif self.p90_mwh != 0.0:
                raise ValueError(
                    f"Con P75 saturado en 0.0, P90 ({self.p90_mwh}) debe ser 0.0."
                )
            if self.p90_mwh > 0.0:
                if not (self.p99_mwh < self.p90_mwh):
                    raise ValueError(
                        f"Orden probabilístico violado: P99={self.p99_mwh} debe ser < P90={self.p90_mwh}."
                    )
            elif self.p99_mwh != 0.0:
                raise ValueError(
                    f"Con P90 saturado en 0.0, P99 ({self.p99_mwh}) debe ser 0.0."
                )
        return self


class AnnualDegradationExceedanceEntry(BaseModel):
    """Producción degradada y niveles P50/P75/P90/P99 para un año de vida útil (RF-032, RF-033)."""

    year: int = Field(..., ge=1)
    degradation_factor: float = Field(..., gt=0.0, le=1.0)
    sigma_year_pct: float = Field(..., ge=0.0)
    p50_mwh: float = Field(..., ge=0.0)
    p75_mwh: float = Field(..., ge=0.0)
    p90_mwh: float = Field(..., ge=0.0)
    p99_mwh: float = Field(..., ge=0.0)


class ExceedanceAnalysisResult(BaseModel):
    """Consolidado probabilístico Año 1, serie 30 años y acumulado bancable 30 años (RF-033)."""

    lifetime_years: int = Field(..., ge=1)
    annual_degradation_pct: float = Field(..., ge=0.0, le=5.0)
    year_final_retention_pct: float = Field(..., gt=0.0, le=100.0)
    uncertainty_budget: UncertaintyBudget
    year1: ExceedanceMetrics
    lifetime_total_p50_mwh: float = Field(..., ge=0.0)
    lifetime_total_p75_mwh: float = Field(..., ge=0.0)
    lifetime_total_p90_mwh: float = Field(..., ge=0.0)
    lifetime_total_p99_mwh: float = Field(..., ge=0.0)
    annual_series: List[AnnualDegradationExceedanceEntry] = Field(..., min_length=1)

    @model_validator(mode="after")
    def _check_series_length_and_year1_match(self) -> "ExceedanceAnalysisResult":
        if len(self.annual_series) != self.lifetime_years:
            raise ValueError(
                f"annual_series debe tener {self.lifetime_years} años, tiene {len(self.annual_series)}."
            )
        y1 = self.annual_series[0]
        if abs(y1.p50_mwh - self.year1.p50_mwh) > 1e-4 or abs(y1.p90_mwh - self.year1.p90_mwh) > 1e-4:
            raise ValueError("El Año 1 de annual_series debe coincidir exactamente con year1.")
        return self


class ScenarioSimulationSummary(BaseModel):
    """Resultado completo de simulación horaria, pérdidas y excedencia para B2_FIXED o B2_TRACKER."""

    layout_id: str = Field(..., pattern=r"^B2_(FIXED|TRACKER)$")
    envelope_scenario: str = Field(default="B2", pattern=r"^B2$")
    structure_type: str  # "FIXED_SOUTH_2V" o "TRACKER_1AX_NS_1V"
    n_tables: int = Field(..., gt=0)
    n_modules: int = Field(..., gt=0)
    power_kwp: float = Field(..., gt=0.0)
    power_kwac: float = Field(..., gt=0.0)
    dc_ac_ratio: float = Field(..., gt=0.0)
    tilt_deg: float = Field(..., ge=0.0, le=90.0)
    azimuth_deg: float = Field(..., ge=0.0, le=360.0)
    gcr: float = Field(..., gt=0.0, le=1.0)
    tracker_max_tilt_deg: Optional[float] = Field(default=None, ge=0.0, le=90.0)
    backtracking_enabled: bool
    hourly_csv_path: str
    hours_simulated: int = Field(..., ge=8760, le=8760)
    horizon_shaded_hours_with_raw_dni: int = Field(..., ge=0)
    annual_poa_unshaded_kwh_m2: float = Field(..., ge=0.0)
    annual_poa_kwh_m2: float = Field(..., ge=0.0)
    annual_energy_net_kwh: float = Field(..., ge=0.0)
    annual_energy_net_mwh: float = Field(..., ge=0.0)
    specific_yield_kwh_kwp_yr: float = Field(..., ge=0.0)
    performance_ratio_pct: float = Field(..., ge=0.0)
    equivalent_hours_dc_h: float = Field(..., ge=0.0)
    equivalent_hours_ac_h: float = Field(..., ge=0.0)
    capacity_factor_dc_pct: float = Field(..., ge=0.0, le=100.0)
    capacity_factor_ac_pct: float = Field(..., ge=0.0, le=100.0)
    clipping_hours_count: int = Field(..., ge=0)
    clipping_loss_kwh: float = Field(..., ge=0.0)
    clipping_loss_pct_of_ac_preclip: float = Field(..., ge=0.0, le=100.0)
    peak_day_clipping_date_utc: Optional[str] = None
    mean_daytime_temp_cell_c: float
    max_temp_cell_c: float
    monthly: List[MonthlySimulationEntry] = Field(..., min_length=12, max_length=12)
    loss_tree: LossTreeResult
    exceedance: ExceedanceAnalysisResult


class FixedVsTrackerComparison(BaseModel):
    """Comparativa cuantitativa directa B2_TRACKER vs. B2_FIXED (RF-032)."""

    fixed_layout_id: str = "B2_FIXED"
    tracker_layout_id: str = "B2_TRACKER"
    delta_power_kwp: float
    delta_power_pct: float
    delta_poa_kwh_m2: float
    poa_gain_pct: float
    delta_specific_yield_kwh_kwp: float
    specific_yield_gain_pct: float
    delta_annual_energy_p50_mwh: float
    annual_energy_p50_gain_pct: float
    delta_annual_energy_p90_mwh: float
    annual_energy_p90_gain_pct: float
    delta_pr_pct_points: float
    delta_lifetime_30yr_p50_mwh: float
    delta_lifetime_30yr_p90_mwh: float
    recommended_technical_layout_id: str = Field(..., pattern=r"^B2_(FIXED|TRACKER)$")
    recommendation_note: str


class Phase3AnalyticsIntermediate(BaseModel):
    """JSON intermedio producido por T3.4 y consumido de forma no destructiva por T3.5."""

    meteo_inputs: MeteoInputSummary
    scenarios: List[ScenarioSimulationSummary] = Field(..., min_length=2, max_length=2)
    comparison: FixedVsTrackerComparison

    @model_validator(mode="after")
    def _enforce_both_b2_scenarios(self) -> "Phase3AnalyticsIntermediate":
        scenario_ids = {s.layout_id for s in self.scenarios}
        if scenario_ids != {"B2_FIXED", "B2_TRACKER"}:
            raise ValueError(
                f"Phase3AnalyticsIntermediate debe contener exactamente B2_FIXED y B2_TRACKER; "
                f"recibido {[s.layout_id for s in self.scenarios]}."
            )
        return self


class PvgisCrossValidationItem(BaseModel):
    """Validación cruzada cuantitativa pvlib vs. PVGIS v5.3 (RF-034).

    Convención de signo para pérdidas totales: tanto ``pvgis_loss_total_pct`` como
    ``pvlib_loss_total_pct`` usan signo negativo al estilo PVGIS (p. ej. ``-21.90`` y ``-15.50``),
    calculándose ``pvlib_loss_total_pct = -scenario.loss_tree.total_loss_from_nominal_pct``.
    """

    layout_id: str = Field(..., pattern=r"^B2_(FIXED|TRACKER)$")
    pvgis_config_id: str  # "fixed_design" o "tracker_1axis"
    poa_pvlib_kwh_m2: float = Field(..., ge=0.0)
    poa_pvgis_kwh_m2: float = Field(..., gt=0.0)
    poa_delta_kwh_m2: float
    poa_delta_pct: float
    yield_pvlib_kwh_kwp: float = Field(..., ge=0.0)
    yield_pvgis_kwh_kwp: float = Field(..., gt=0.0)
    yield_delta_kwh_kwp: float
    yield_delta_pct: float
    pvgis_loss_total_pct: float  # Signo negativo estilo PVGIS (ref.loss_total_pct)
    pvlib_loss_total_pct: float  # Signo negativo estilo PVGIS (-loss_tree.total_loss_from_nominal_pct)
    within_poa_go_tolerance: bool
    within_yield_go_tolerance: bool
    discrepancy_explanation: str


class Gate3CriterionEvaluation(BaseModel):
    """Evaluación individual de criterio técnico en la matriz del Gate 3 (RF-034)."""

    criterion_name: str
    verdict: GateVerdict
    measured_value: str
    threshold_reference: str
    justification: str


class Gate3Assessment(BaseModel):
    """Matriz Gate 3 distinguiendo bloqueo regulatorio heredado Fase 1/2 vs. simulación Fase 3 (RF-034)."""

    inherited_phase1_verdict: GateVerdict
    inherited_phase1_net_free_area_m2: float = Field(..., ge=0.0)
    inherited_phase2_technical_verdict: GateVerdict
    inherited_phase2_overall_verdict: GateVerdict
    technical_phase3_verdict: GateVerdict
    overall_verdict: GateVerdict
    criteria: List[Gate3CriterionEvaluation] = Field(..., min_length=5, max_length=5)
    recommended_technical_option: str = Field(..., pattern=r"^B2_(FIXED|TRACKER)$")
    conditions_for_phase4: List[str] = Field(default_factory=list)
    summary_explanation: str


class Phase3Summary(BaseModel):
    """Contrato raíz exportado a data/processed/phase3_summary.json (RF-034, RF-035)."""

    phase: str = "SPEC-03-simulacion-pvlib"
    cadastral_reference_20: str = Field(..., min_length=20, max_length=20)
    pvlib_version: str
    evaluated_layout_ids: List[str] = Field(..., min_length=2, max_length=2)
    discarded_layout_ids: List[str] = Field(..., min_length=2, max_length=2)
    discarded_scenarios_note: str
    meteo_inputs: MeteoInputSummary
    engineering_assumptions: List[EngineeringAssumptionRecord] = Field(..., min_length=15)
    scenarios: List[ScenarioSimulationSummary] = Field(..., min_length=2, max_length=2)
    comparison: FixedVsTrackerComparison
    pvgis_cross_validation: List[PvgisCrossValidationItem] = Field(..., min_length=2, max_length=2)
    gate3: Gate3Assessment
    inputs_manifest_path: str
    figure_paths: List[str] = Field(..., min_length=4, max_length=4)
    didactic_report_md_path: str

    @model_validator(mode="after")
    def _enforce_only_b2_scenarios(self) -> "Phase3Summary":
        if set(self.evaluated_layout_ids) != {"B2_FIXED", "B2_TRACKER"}:
            raise ValueError(
                f"Fase 3 solo puede evaluar B2_FIXED y B2_TRACKER; recibido {self.evaluated_layout_ids}."
            )
        if set(self.discarded_layout_ids) != {"B1_FIXED", "B1_TRACKER"}:
            raise ValueError(
                f"discarded_layout_ids debe registrar exactamente B1_FIXED y B1_TRACKER; "
                f"recibido {self.discarded_layout_ids}."
            )
        if any(lid.startswith("B1") for lid in self.evaluated_layout_ids):
            raise ValueError("Escenario B1 descartado por el usuario; prohibido en evaluated_layout_ids.")
        scenario_ids = [s.layout_id for s in self.scenarios]
        if set(scenario_ids) != {"B2_FIXED", "B2_TRACKER"}:
            raise ValueError(f"scenarios debe contener exactamente B2_FIXED y B2_TRACKER; recibido {scenario_ids}.")
        return self


# ---------------------------------------------------------------------------
# Contratos de datos Pydantic v2 — Fase 4 (SPEC-04-modelo-financiero)
# ---------------------------------------------------------------------------


class CommercialScenarioId(str, Enum):
    """Modalidad comercial evaluada en el modelo financiero de Fase 4 (RF-042)."""

    PPA_10Y_MERCHANT_20Y = "PPA_10Y_MERCHANT_20Y"
    MERCHANT_100 = "MERCHANT_100"
    AUTOCONSUMO_LOCAL = "AUTOCONSUMO_LOCAL"


class ExceedanceLevel(str, Enum):
    """Nivel probabilístico de producción consumido desde Fase 3 (RF-042)."""

    P50 = "P50"
    P90 = "P90"


class Phase4FileDigest(BaseModel):
    """Registro de integridad SHA-256 de un archivo de entrada o salida de Fase 4 (RF-044)."""

    artifact_key: str
    role: str  # "INPUT_PHASE0_PROCESSED", "INPUT_PHASE2_PROCESSED", "INPUT_PHASE3_PROCESSED", "INPUT_CONFIG", "OUTPUT_CASHFLOW_CSV", "OUTPUT_MONTECARLO_CSV"
    file_path: str
    sha256: str = Field(..., min_length=64, max_length=64)
    size_bytes: int = Field(..., ge=0)
    verified_at_utc: str


class MarketAssumptionRecord(BaseModel):
    """Registro explícito de supuesto de mercado (Política assumption_market_benchmark, RF-040)."""

    parameter_key: str
    label: str
    value: float
    unit: str
    classification: str = Field(
        default="assumption_market_benchmark",
        pattern=r"^assumption_market_benchmark$",
    )
    yaml_section: str = "financial_phase4"
    rationale: str


class Phase4VerifiedInputsSummary(BaseModel):
    """Resumen de datos físicos, territoriales y energéticos verificados leídos de Fases 0–3 (RF-040)."""

    cadastral_reference_20: str = Field(..., min_length=20, max_length=20)
    municipality_name: str
    province_name: str
    autonomous_community: str
    parcel_area_ha: float = Field(..., gt=0.0)
    evacuation_mt_length_m: float = Field(..., ge=0.0)
    evacuation_mt_target: str
    evacuation_mt_crossed_layers_count: int = Field(..., ge=0)
    lifetime_years: int = Field(..., ge=1)
    wacc_nominal_pct: float = Field(..., ge=0.0)
    ppa_duration_years: int = Field(..., ge=0)
    ivpee_tax_rate_pct: float = Field(..., ge=0.0, le=100.0)
    corporate_tax_rate_pct: float = Field(..., ge=0.0, le=100.0)
    b2_fixed_power_kwp: float = Field(..., gt=0.0)
    b2_fixed_power_kwac: float = Field(..., gt=0.0)
    b2_fixed_year1_p50_mwh: float = Field(..., ge=0.0)
    b2_fixed_year1_p90_mwh: float = Field(..., ge=0.0)
    b2_fixed_lifetime_p50_mwh: float = Field(..., ge=0.0)
    b2_fixed_lifetime_p90_mwh: float = Field(..., ge=0.0)
    b2_fixed_sigma_lifetime_pct: float = Field(..., ge=0.0)
    b2_tracker_power_kwp: float = Field(..., gt=0.0)
    b2_tracker_power_kwac: float = Field(..., gt=0.0)
    b2_tracker_year1_p50_mwh: float = Field(..., ge=0.0)
    b2_tracker_year1_p90_mwh: float = Field(..., ge=0.0)
    b2_tracker_lifetime_p50_mwh: float = Field(..., ge=0.0)
    b2_tracker_lifetime_p90_mwh: float = Field(..., ge=0.0)
    b2_tracker_sigma_lifetime_pct: float = Field(..., ge=0.0)


class CapexBreakdown(BaseModel):
    """Desglose completo de CAPEX Año 0 (€ y €/kWp) y reemplazo de inversores Año 15 (RF-041)."""

    layout_id: str = Field(..., pattern=r"^B2_(FIXED|TRACKER)$")
    commercial_scenario: CommercialScenarioId
    power_kwp: float = Field(..., gt=0.0)
    modules_eur: float = Field(..., ge=0.0)
    inverters_eur: float = Field(..., ge=0.0)
    structure_eur: float = Field(..., ge=0.0)
    bos_civil_fencing_eur: float = Field(..., ge=0.0)
    ct_transformer_eur: float = Field(..., ge=0.0)
    direct_epc_plant_eur: float = Field(..., ge=0.0)
    engineering_dev_eur: float = Field(..., ge=0.0)
    evacuation_mt_line_eur: float = Field(..., ge=0.0)
    evacuation_csm_eur: float = Field(..., ge=0.0)
    self_consumption_connection_eur: float = Field(..., ge=0.0)
    evacuation_total_eur: float = Field(..., ge=0.0)
    contingency_eur: float = Field(..., ge=0.0)
    icio_base_pem_eur: float = Field(..., ge=0.0)
    icio_tax_eur: float = Field(..., ge=0.0)
    total_capex_year0_eur: float = Field(..., gt=0.0)
    total_capex_eur_per_kwp: float = Field(..., gt=0.0)
    evacuation_share_of_capex_pct: float = Field(..., ge=0.0, le=100.0)
    inverter_replacement_year: int = Field(..., ge=1)
    inverter_replacement_real_eur: float = Field(..., ge=0.0)
    inverter_replacement_nominal_eur: float = Field(..., ge=0.0)

    @model_validator(mode="after")
    def _check_capex_sums(self) -> "CapexBreakdown":
        direct_sum = (
            self.modules_eur
            + self.inverters_eur
            + self.structure_eur
            + self.bos_civil_fencing_eur
            + self.ct_transformer_eur
        )
        if abs(direct_sum - self.direct_epc_plant_eur) > 1e-2:
            raise ValueError(
                f"Descuadre direct_epc_plant_eur: suma={direct_sum:.4f} vs {self.direct_epc_plant_eur:.4f}"
            )
        evac_sum = (
            self.evacuation_mt_line_eur
            + self.evacuation_csm_eur
            + self.self_consumption_connection_eur
        )
        if abs(evac_sum - self.evacuation_total_eur) > 1e-2:
            raise ValueError(
                f"Descuadre evacuation_total_eur: suma={evac_sum:.4f} vs {self.evacuation_total_eur:.4f}"
            )
        total_sum = (
            self.direct_epc_plant_eur
            + self.engineering_dev_eur
            + self.evacuation_total_eur
            + self.contingency_eur
            + self.icio_tax_eur
        )
        if abs(total_sum - self.total_capex_year0_eur) > 1e-2:
            raise ValueError(
                f"Descuadre total_capex_year0_eur: suma={total_sum:.4f} vs {self.total_capex_year0_eur:.4f}"
            )
        expected_unit = self.total_capex_year0_eur / self.power_kwp
        if abs(expected_unit - self.total_capex_eur_per_kwp) > 1e-2:
            raise ValueError(
                f"Descuadre total_capex_eur_per_kwp: esperado={expected_unit:.4f} vs {self.total_capex_eur_per_kwp:.4f}"
            )
        return self


class OpexYear1Breakdown(BaseModel):
    """Desglose del OPEX operativo en Año 1 base real (RF-041)."""

    om_eur: float = Field(..., ge=0.0)
    insurance_eur: float = Field(..., ge=0.0)
    asset_mgmt_eur: float = Field(..., ge=0.0)
    land_lease_eur: float = Field(..., ge=0.0)
    ibi_bice_eur: float = Field(..., ge=0.0)
    total_opex_year1_eur: float = Field(..., ge=0.0)
    total_opex_year1_eur_per_kwp: float = Field(..., ge=0.0)

    @model_validator(mode="after")
    def _check_opex_sum(self) -> "OpexYear1Breakdown":
        opex_sum = (
            self.om_eur
            + self.insurance_eur
            + self.asset_mgmt_eur
            + self.land_lease_eur
            + self.ibi_bice_eur
        )
        if abs(opex_sum - self.total_opex_year1_eur) > 1e-2:
            raise ValueError(
                f"Descuadre total_opex_year1_eur: suma={opex_sum:.4f} vs {self.total_opex_year1_eur:.4f}"
            )
        return self


class AnnualCashflowRow(BaseModel):
    """Fila anual (años 0..30) de cuenta de resultados, fiscalidad y FCFF (RF-041, RF-042)."""

    year: int = Field(..., ge=0)
    energy_mwh: float = Field(..., ge=0.0)
    effective_price_eur_per_mwh: float = Field(..., ge=0.0)
    gross_revenue_eur: float = Field(..., ge=0.0)
    revenue_self_consumed_eur: float = Field(..., ge=0.0)
    revenue_surplus_eur: float = Field(..., ge=0.0)
    ivpee_tax_eur: float = Field(..., ge=0.0)
    opex_om_eur: float = Field(..., ge=0.0)
    opex_insurance_eur: float = Field(..., ge=0.0)
    opex_asset_mgmt_eur: float = Field(..., ge=0.0)
    opex_land_lease_eur: float = Field(..., ge=0.0)
    opex_ibi_bice_eur: float = Field(..., ge=0.0)
    total_opex_eur: float = Field(..., ge=0.0)
    ebitda_eur: float
    depreciation_eur: float = Field(..., ge=0.0)
    ebit_eur: float
    bin_pool_start_eur: float = Field(..., ge=0.0)
    bin_applied_eur: float = Field(..., ge=0.0)
    bin_pool_end_eur: float = Field(..., ge=0.0)
    taxable_income_eur: float = Field(..., ge=0.0)
    corporate_tax_eur: float = Field(..., ge=0.0)
    capex_year_eur: float = Field(..., ge=0.0)
    fcf_eur: float
    cumulative_fcf_eur: float
    discount_factor: float = Field(..., gt=0.0, le=1.0)
    discounted_fcf_eur: float
    cumulative_discounted_fcf_eur: float


class ScenarioFinancialResult(BaseModel):
    """Resultado financiero consolidado a 30 años para una terna (layout, escenario, P50/P90) (RF-042)."""

    scenario_key: str
    layout_id: str = Field(..., pattern=r"^B2_(FIXED|TRACKER)$")
    commercial_scenario: CommercialScenarioId
    exceedance_level: ExceedanceLevel
    power_kwp: float = Field(..., gt=0.0)
    power_kwac: float = Field(..., gt=0.0)
    wacc_nominal_pct: float = Field(..., ge=0.0)
    total_energy_30yr_mwh: float = Field(..., ge=0.0)
    discounted_energy_30yr_mwh: float = Field(..., ge=0.0)
    capex: CapexBreakdown
    opex_year1: OpexYear1Breakdown
    total_revenue_30yr_eur: float = Field(..., ge=0.0)
    total_ivpee_30yr_eur: float = Field(..., ge=0.0)
    total_opex_30yr_eur: float = Field(..., ge=0.0)
    total_corporate_tax_30yr_eur: float = Field(..., ge=0.0)
    total_fcf_30yr_eur: float
    lcoe_pre_tax_eur_per_mwh: Optional[float] = Field(default=None, ge=0.0)
    lcoe_eur_per_mwh: Optional[float] = Field(default=None, ge=0.0)
    npv_eur: float
    irr_pct: Optional[float] = None
    payback_simple_years: Optional[float] = Field(default=None, ge=0.0)
    payback_discounted_years: Optional[float] = Field(default=None, ge=0.0)
    profitability_index: Optional[float] = None
    cashflow_csv_path: str

    @model_validator(mode="after")
    def _check_payback_ordering(self) -> "ScenarioFinancialResult":
        if (
            self.payback_simple_years is not None
            and self.payback_discounted_years is not None
            and self.payback_discounted_years < self.payback_simple_years - 1e-6
        ):
            raise ValueError(
                f"Payback descontado ({self.payback_discounted_years}) no puede ser menor que "
                f"Payback simple ({self.payback_simple_years}) con WACC >= 0."
            )
        return self


class Phase4CashflowsIntermediate(BaseModel):
    """JSON intermedio producido por T4.3 con las 12 evaluaciones financieras (RF-041, RF-042)."""

    verified_inputs: Phase4VerifiedInputsSummary
    scenarios: List[ScenarioFinancialResult] = Field(..., min_length=12, max_length=12)

    @model_validator(mode="after")
    def _enforce_exact_12_b2_scenarios(self) -> "Phase4CashflowsIntermediate":
        expected = {
            (lid, cs, ex)
            for lid in ("B2_FIXED", "B2_TRACKER")
            for cs in CommercialScenarioId
            for ex in ExceedanceLevel
        }
        actual = {(s.layout_id, s.commercial_scenario, s.exceedance_level) for s in self.scenarios}
        if actual != expected:
            raise ValueError(
                f"Se esperaban exactamente las 12 combinaciones B2 (2×3×2); recibidas {len(actual)}."
            )
        return self


class TornadoSensitivityItem(BaseModel):
    """Resultado univariante (±delta_pct) de una palanca del análisis Tornado (RF-043)."""

    variable_key: str
    variable_label: str
    delta_pct: float = Field(..., gt=0.0)
    base_npv_eur: float
    npv_low_input_eur: float
    npv_high_input_eur: float
    min_npv_eur: float
    max_npv_eur: float
    swing_eur: float = Field(..., ge=0.0)


class TornadoAnalysisResult(BaseModel):
    """Análisis de sensibilidad Tornado sobre 6 palancas ordenado por swing descendente (RF-043)."""

    layout_id: str = Field(..., pattern=r"^B2_(FIXED|TRACKER)$")
    commercial_scenario: CommercialScenarioId
    exceedance_level: ExceedanceLevel = ExceedanceLevel.P50
    delta_pct: float = Field(..., gt=0.0)
    base_npv_eur: float
    items: List[TornadoSensitivityItem] = Field(..., min_length=6, max_length=6)

    @model_validator(mode="after")
    def _check_sorted_descending(self) -> "TornadoAnalysisResult":
        swings = [item.swing_eur for item in self.items]
        if any(swings[i] < swings[i + 1] - 1e-6 for i in range(len(swings) - 1)):
            raise ValueError(f"Los ítems del Tornado deben ordenarse descendentemente por swing_eur: {swings}")
        return self


class DistributionStats(BaseModel):
    """Estadísticos de distribución de una variable de salida de Monte Carlo (RF-043)."""

    mean: float
    std: float = Field(..., ge=0.0)
    p10: float
    p50: float
    p90: float
    min_val: float
    max_val: float

    @model_validator(mode="after")
    def _check_quantile_order(self) -> "DistributionStats":
        if not (self.min_val <= self.p10 + 1e-9 <= self.p50 + 2e-9 <= self.p90 + 3e-9 <= self.max_val + 4e-9):
            raise ValueError(
                f"Orden de cuantiles violado: min={self.min_val}, P10={self.p10}, "
                f"P50={self.p50}, P90={self.p90}, max={self.max_val}."
            )
        return self


class MonteCarloResult(BaseModel):
    """Resultado estadístico de la simulación de Monte Carlo determinista (RF-043)."""

    layout_id: str = Field(..., pattern=r"^B2_(FIXED|TRACKER)$")
    commercial_scenario: CommercialScenarioId
    n_iterations: int = Field(..., ge=100)
    seed: int
    energy_sigma_used_pct: float = Field(..., ge=0.0)
    price_sigma_pct: float = Field(..., ge=0.0)
    npv_stats: DistributionStats
    lcoe_stats: DistributionStats
    irr_stats: Optional[DistributionStats] = None
    valid_irr_count: int = Field(..., ge=0)
    invalid_irr_count: int = Field(..., ge=0)
    prob_npv_positive_pct: float = Field(..., ge=0.0, le=100.0)
    prob_irr_gt_wacc_pct: float = Field(..., ge=0.0, le=100.0)
    samples_csv_path: str

    @model_validator(mode="after")
    def _check_irr_counts(self) -> "MonteCarloResult":
        if self.valid_irr_count + self.invalid_irr_count != self.n_iterations:
            raise ValueError(
                f"valid_irr_count ({self.valid_irr_count}) + invalid_irr_count ({self.invalid_irr_count}) "
                f"debe igualar n_iterations ({self.n_iterations})."
            )
        if self.valid_irr_count == 0 and self.irr_stats is not None:
            raise ValueError("Si valid_irr_count == 0, irr_stats debe ser None.")
        if self.valid_irr_count > 0 and self.irr_stats is None:
            raise ValueError("Si valid_irr_count > 0, irr_stats no puede ser None.")
        return self


class Phase4RiskIntermediate(BaseModel):
    """JSON intermedio producido por T4.4 con Tornado y Monte Carlo (RF-043)."""

    tornado_ppa: TornadoAnalysisResult
    tornado_autoconsumo: TornadoAnalysisResult
    montecarlo_ppa: MonteCarloResult
    montecarlo_autoconsumo: MonteCarloResult
    samples_csv_path: str


class LayoutEconomicComparisonItem(BaseModel):
    """Comparativa económica directa B2_FIXED vs. B2_TRACKER por escenario comercial (RF-044)."""

    commercial_scenario: CommercialScenarioId
    exceedance_level: ExceedanceLevel
    fixed_capex_eur: float = Field(..., gt=0.0)
    tracker_capex_eur: float = Field(..., gt=0.0)
    delta_capex_eur: float
    fixed_lcoe_eur_per_mwh: Optional[float] = None
    tracker_lcoe_eur_per_mwh: Optional[float] = None
    delta_lcoe_eur_per_mwh: Optional[float] = None
    fixed_npv_eur: float
    tracker_npv_eur: float
    delta_npv_eur: float
    fixed_irr_pct: Optional[float] = None
    tracker_irr_pct: Optional[float] = None
    better_npv_layout_id: str = Field(..., pattern=r"^B2_(FIXED|TRACKER)$")


class Gate4CriterionEvaluation(BaseModel):
    """Evaluación individual de criterio económico-financiero en Gate 4 (RF-044)."""

    criterion_name: str
    verdict: GateVerdict
    measured_value: str
    threshold_reference: str
    justification: str


class Gate4Assessment(BaseModel):
    """Matriz Gate 4 con doble veredicto obligatorio frente al bloqueo heredado de Fase 1 (RF-044)."""

    inherited_phase1_verdict: GateVerdict
    inherited_phase1_net_free_area_m2: float = Field(..., ge=0.0)
    inherited_phase2_technical_verdict: GateVerdict
    inherited_phase2_overall_verdict: GateVerdict
    inherited_phase3_technical_verdict: GateVerdict
    inherited_phase3_overall_verdict: GateVerdict
    financial_phase4_verdict: GateVerdict
    self_consumption_sensitivity_verdict: GateVerdict
    overall_verdict: GateVerdict
    reference_layout_id: str = Field(..., pattern=r"^B2_(FIXED|TRACKER)$")
    reference_commercial_scenario: CommercialScenarioId = CommercialScenarioId.PPA_10Y_MERCHANT_20Y
    criteria: List[Gate4CriterionEvaluation] = Field(..., min_length=5, max_length=5)
    self_consumption_criteria: List[Gate4CriterionEvaluation] = Field(..., min_length=5, max_length=5)
    strategic_recommendations: List[str] = Field(default_factory=list)
    summary_explanation: str


class Phase4Summary(BaseModel):
    """Contrato raíz exportado a data/processed/phase4_summary.json (RF-044, RF-045)."""

    phase: str = "SPEC-04-modelo-financiero"
    cadastral_reference_20: str = Field(..., min_length=20, max_length=20)
    evaluated_layout_ids: List[str] = Field(..., min_length=2, max_length=2)
    discarded_layout_ids: List[str] = Field(..., min_length=2, max_length=2)
    discarded_scenarios_note: str
    verified_inputs: Phase4VerifiedInputsSummary
    market_assumptions: List[MarketAssumptionRecord] = Field(..., min_length=30)
    scenarios: List[ScenarioFinancialResult] = Field(..., min_length=12, max_length=12)
    layout_comparisons: List[LayoutEconomicComparisonItem] = Field(..., min_length=6, max_length=6)
    tornado_ppa: TornadoAnalysisResult
    tornado_autoconsumo: TornadoAnalysisResult
    montecarlo_ppa: MonteCarloResult
    montecarlo_autoconsumo: MonteCarloResult
    gate4: Gate4Assessment
    inputs_manifest_path: str
    figure_paths: List[str] = Field(..., min_length=4, max_length=4)
    didactic_report_md_path: str

    @model_validator(mode="after")
    def _enforce_only_b2_scenarios_phase4(self) -> "Phase4Summary":
        if set(self.evaluated_layout_ids) != {"B2_FIXED", "B2_TRACKER"}:
            raise ValueError(
                f"Fase 4 solo puede evaluar B2_FIXED y B2_TRACKER; recibido {self.evaluated_layout_ids}."
            )
        if set(self.discarded_layout_ids) != {"B1_FIXED", "B1_TRACKER"}:
            raise ValueError(
                f"discarded_layout_ids debe registrar exactamente B1_FIXED y B1_TRACKER; "
                f"recibido {self.discarded_layout_ids}."
            )
        if any(lid.startswith("B1") for lid in self.evaluated_layout_ids):
            raise ValueError("Escenario B1 descartado por el usuario; prohibido en evaluated_layout_ids.")
        if any(s.layout_id.startswith("B1") for s in self.scenarios):
            raise ValueError("Escenario B1 descartado por el usuario; prohibido en scenarios.")
        return self
