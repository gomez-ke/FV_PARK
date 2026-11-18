"""Contratos de datos Pydantic v2 y auditoría de gobernanza del Harness SDD (Fase 0)."""

from enum import Enum
from pathlib import Path
from typing import List, Optional

from pydantic import BaseModel, Field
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
