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
