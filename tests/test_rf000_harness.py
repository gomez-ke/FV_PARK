"""Tests TDD para RF-000: Auditoría del Harness SDD y Contratos Pydantic de Fase 0."""

from pathlib import Path
import shutil
import pytest
from pydantic import ValidationError

from fv_dani.schemas import (
    AccessAndAdjacencyMetrics,
    CadastralParcelData,
    Gate0Assessment,
    Gate0CriterionEvaluation,
    GateVerdict,
    HarnessAuditResult,
    Phase0Summary,
    SubparcelCrop,
    TopographyMetrics,
    audit_harness,
)


REPO_ROOT = Path(__file__).resolve().parent.parent


@pytest.mark.rf("RF-000")
def test_rf000_audit_harness_on_real_repo() -> None:
    """Verifica que el repositorio real cumple la gobernanza SDD de RF-000."""
    result = audit_harness(REPO_ROOT)
    assert isinstance(result, HarnessAuditResult)
    assert result.agents_md_exists is True
    assert result.memory_md_exists is True
    assert 1 <= result.memory_md_line_count <= 50
    assert result.cadastral_reference == "12114A002001050000QP"
    assert result.crs_metric == "EPSG:25830"
    assert result.crs_web == "EPSG:4326"
    assert result.required_dirs_exist is True


@pytest.mark.rf("RF-000")
def test_rf000_memory_md_exceeds_50_lines_fails(tmp_path: Path) -> None:
    """Caso límite: si MEMORY.md supera las 50 líneas, audit_harness debe fallar explícitamente."""
    (tmp_path / "AGENTS.md").write_text("# AGENTS\n", encoding="utf-8")
    (tmp_path / "MEMORY.md").write_text("\n".join(f"Línea {i}" for i in range(51)) + "\n", encoding="utf-8")
    config_dir = tmp_path / "config"
    config_dir.mkdir(parents=True)
    shutil.copy(REPO_ROOT / "config" / "project_params.yaml", config_dir / "project_params.yaml")
    shutil.copy(REPO_ROOT / "config" / "wfs_wms_catalog.yaml", config_dir / "wfs_wms_catalog.yaml")

    with pytest.raises((ValidationError, ValueError)):
        audit_harness(tmp_path)


@pytest.mark.rf("RF-000")
def test_rf000_missing_config_keys_fails(tmp_path: Path) -> None:
    """Caso límite: si falta una clave obligatoria en config/project_params.yaml, lanza error."""
    (tmp_path / "AGENTS.md").write_text("# AGENTS\n", encoding="utf-8")
    (tmp_path / "MEMORY.md").write_text("# MEMORY\nLínea 2\n", encoding="utf-8")
    config_dir = tmp_path / "config"
    config_dir.mkdir(parents=True)
    (config_dir / "project_params.yaml").write_text("project:\n  name: FV_DANI\n", encoding="utf-8")
    shutil.copy(REPO_ROOT / "config" / "wfs_wms_catalog.yaml", config_dir / "wfs_wms_catalog.yaml")

    with pytest.raises((ValidationError, ValueError, KeyError)):
        audit_harness(tmp_path)


@pytest.mark.rf("RF-000")
def test_rf000_pydantic_contracts_validation() -> None:
    """Verifica que todos los contratos Pydantic de Fase 0 validan tipos, rangos y unidades."""
    audit = HarnessAuditResult(
        agents_md_exists=True,
        memory_md_exists=True,
        memory_md_line_count=25,
        cadastral_reference="12114A002001050000QP",
        crs_metric="EPSG:25830",
        crs_web="EPSG:4326",
        required_dirs_exist=True,
    )

    with pytest.raises(ValidationError):
        HarnessAuditResult(
            agents_md_exists=True,
            memory_md_exists=True,
            memory_md_line_count=55,
            cadastral_reference="12114A002001050000QP",
            crs_metric="EPSG:25830",
            crs_web="EPSG:4326",
            required_dirs_exist=True,
        )

    subparcel = SubparcelCrop(
        subparcel_code="a",
        crop_code="C-",
        crop_description="Labor o Labradío secano",
        productive_intensity=2,
        area_m2=15000.0,
        area_ha=1.5,
    )

    parcel = CadastralParcelData(
        cadastral_reference_20="12114A002001050000QP",
        cadastral_reference_14="12114A00200105",
        autonomous_community="Comunitat Valenciana",
        province_name="Castellón",
        province_code="12",
        municipality_name="Municipio Test",
        municipality_catastro_code="114",
        municipality_ine_code="12114",
        polygon_number="002",
        parcel_number="00105",
        paraje_name="Paraje Test",
        land_class="Rústico",
        main_use="Agrario",
        cadastral_area_m2=15000.0,
        cadastral_area_ha=1.5,
        geometric_area_m2=15020.0,
        geometric_area_ha=1.502,
        area_discrepancy_pct=0.13,
        perimeter_m=520.0,
        centroid_epsg25830_x=750000.0,
        centroid_epsg25830_y=4450000.0,
        centroid_epsg4326_lon=-0.1,
        centroid_epsg4326_lat=40.1,
        bbox_epsg25830=[749900.0, 4449900.0, 750100.0, 4450100.0],
        subparcels=[subparcel],
        raw_ovc_json_path="data/raw/catastro/ovc_dnprc_12114A002001050000QP.json",
        raw_wfs_gml_path="data/raw/catastro/wfs_parcel_12114A00200105.gml",
        processed_geojson_path="data/processed/parcel_12114A002001050000QP_epsg25830.geojson",
    )

    topography = TopographyMetrics(
        crs="EPSG:25830",
        mdt_source="IGN WCS Elevacion25830_5",
        mdt_resolution_m=5.0,
        pixel_count_inside_parcel=600,
        elevation_min_m=310.0,
        elevation_max_m=325.0,
        elevation_mean_m=317.5,
        elevation_range_m=15.0,
        slope_mean_pct=6.5,
        slope_median_pct=6.0,
        slope_p90_pct=11.0,
        slope_max_pct=16.0,
        slope_mean_deg=3.72,
        area_pct_slope_lt_12=92.0,
        area_pct_slope_12_to_15=6.0,
        area_pct_slope_15_to_20=2.0,
        area_pct_slope_gt_20=0.0,
        usable_area_slope_le_20_ha=1.502,
        dominant_aspect_deg=175.0,
        dominant_aspect_cardinal="S",
        raw_mdt_tif_path="data/raw/ign/mdt_12114A00200105_epsg25830.tif",
    )

    access = AccessAndAdjacencyMetrics(
        crs="EPSG:25830",
        search_buffer_neighbors_m=100.0,
        search_buffer_roads_m=1000.0,
        adjacent_parcels_touching_count=4,
        nearby_parcels_100m_count=10,
        adjacent_parcel_references=["12114A00200104"],
        roads_found_count=3,
        min_access_distance_m=0.0,
        direct_road_access=True,
        nearest_road_type="track",
        nearest_road_name="Camino Rural",
        nearest_point_on_parcel_epsg25830=[750000.0, 4449900.0],
        nearest_point_on_road_epsg25830=[750000.0, 4449900.0],
        neighbors_geojson_path="data/processed/neighbors_12114A00200105_epsg25830.geojson",
        roads_geojson_path="data/processed/roads_12114A00200105_epsg25830.geojson",
    )

    gate0 = Gate0Assessment(
        overall_verdict=GateVerdict.GO,
        criteria=[
            Gate0CriterionEvaluation(
                criterion_name="Superficie útil",
                verdict=GateVerdict.GO,
                measured_value="1.50 ha",
                threshold_reference=">= 1.50 ha",
                justification="Cumple superficie óptima.",
            )
        ],
        recommended_structure_preliminary="Seguidor 1 eje N-S o Estructura Fija",
        summary_explanation="Parcela apta en Gate 0.",
    )

    summary = Phase0Summary(
        harness_audit=audit,
        parcel=parcel,
        topography=topography,
        access_and_adjacency=access,
        gate0=gate0,
        interactive_map_html_path="reports/maps/00_catastro_topografia.html",
    )
    assert summary.phase == "SPEC-00-bootstrap-catastro"
    assert summary.gate0.overall_verdict == GateVerdict.GO
