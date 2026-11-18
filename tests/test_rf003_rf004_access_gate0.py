"""Tests TDD para RF-003 (Colindancia y Accesos Viarios) y RF-004 (Gate 0, Resumen y Mapa Interactivo)."""

from pathlib import Path
import geopandas as gpd
import pytest
from shapely.geometry import LineString, box
import yaml

from fv_dani.gis.access_and_gate0 import (
    compute_access_and_adjacency_metrics,
    evaluate_gate0,
    fetch_nearby_roads,
    fetch_neighbor_parcels_wfs,
    render_phase0_map,
    run_phase0_pipeline,
)
from fv_dani.schemas import (
    AccessAndAdjacencyMetrics,
    CadastralParcelData,
    Gate0Assessment,
    GateVerdict,
    Phase0Summary,
    SubparcelCrop,
    TopographyMetrics,
)


REPO_ROOT = Path(__file__).resolve().parent.parent
RC20 = "12114A002001050000QP"
RC14 = "12114A00200105"


def _make_sample_parcel_data(area_ha: float = 2.5) -> CadastralParcelData:
    area_m2 = area_ha * 10000.0
    return CadastralParcelData(
        cadastral_reference_20=RC20,
        cadastral_reference_14=RC14,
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
        cadastral_area_ha=area_ha,
        geometric_area_m2=area_m2,
        geometric_area_ha=area_ha,
        area_discrepancy_pct=0.0,
        perimeter_m=600.0,
        centroid_epsg25830_x=698150.0,
        centroid_epsg25830_y=4424200.0,
        centroid_epsg4326_lon=-0.68,
        centroid_epsg4326_lat=39.94,
        bbox_epsg25830=[698100.0, 4424150.0, 698200.0, 4424250.0],
        subparcels=[
            SubparcelCrop(
                subparcel_code="a",
                crop_code="F-",
                crop_description="FRUTALES SECANO",
                productive_intensity=2,
                area_m2=area_m2,
                area_ha=area_ha,
            )
        ],
        raw_ovc_json_path=f"data/raw/catastro/ovc_dnprc_{RC20}.json",
        raw_wfs_gml_path=f"data/raw/catastro/wfs_parcel_{RC14}.gml",
        processed_geojson_path=f"data/processed/parcel_{RC20}_epsg25830.geojson",
    )


def _make_sample_topography(
    usable_ha: float = 2.4,
    slope_mean_pct: float = 6.5,
    lt_12: float = 85.0,
    s12_15: float = 10.0,
    s15_20: float = 5.0,
    gt_20: float = 0.0,
) -> TopographyMetrics:
    return TopographyMetrics(
        crs="EPSG:25830",
        mdt_source="IGN WCS INSPIRE (Elevacion25830_5)",
        mdt_resolution_m=5.0,
        pixel_count_inside_parcel=250,
        elevation_min_m=850.0,
        elevation_max_m=865.0,
        elevation_mean_m=857.5,
        elevation_range_m=15.0,
        slope_mean_pct=slope_mean_pct,
        slope_median_pct=slope_mean_pct,
        slope_p90_pct=slope_mean_pct + 3.0,
        slope_max_pct=slope_mean_pct + 6.0,
        slope_mean_deg=3.7,
        area_pct_slope_lt_12=lt_12,
        area_pct_slope_12_to_15=s12_15,
        area_pct_slope_15_to_20=s15_20,
        area_pct_slope_gt_20=gt_20,
        usable_area_slope_le_20_ha=usable_ha,
        dominant_aspect_deg=180.0,
        dominant_aspect_cardinal="S",
        raw_mdt_tif_path=f"data/raw/ign/mdt_{RC14}_epsg25830.tif",
    )


def _make_sample_access(dist_m: float = 15.0) -> AccessAndAdjacencyMetrics:
    return AccessAndAdjacencyMetrics(
        crs="EPSG:25830",
        search_buffer_neighbors_m=100.0,
        search_buffer_roads_m=1000.0,
        adjacent_parcels_touching_count=4,
        nearby_parcels_100m_count=12,
        adjacent_parcel_references=["12114A00200104", "12114A00200106"],
        roads_found_count=5,
        min_access_distance_m=dist_m,
        direct_road_access=(dist_m <= 1.0),
        nearest_road_type="track",
        nearest_road_name="Camino Rural",
        nearest_point_on_parcel_epsg25830=[698100.0, 4424200.0],
        nearest_point_on_road_epsg25830=[698100.0 - dist_m, 4424200.0],
        neighbors_geojson_path=f"data/processed/neighbors_{RC14}_epsg25830.geojson",
        roads_geojson_path=f"data/processed/roads_{RC14}_epsg25830.geojson",
    )


@pytest.mark.rf("RF-003")
def test_rf003_compute_access_and_adjacency_synthetic(tmp_path: Path) -> None:
    """Verifica el cálculo puro en EPSG:25830 de colindancia (<=1m), buffer 100m y distancia viaria."""
    parcel_poly = box(700000.0, 4400000.0, 700100.0, 4400100.0)
    parcel_gdf = gpd.GeoDataFrame(
        [{"cadastral_reference_14": RC14, "geometry": parcel_poly}],
        crs="EPSG:25830",
    )

    # Vecina 1: toca el borde Este (distancia 0 m <= 1.0 m)
    n1 = box(700100.0, 4400000.0, 700180.0, 4400100.0)
    # Vecina 2: a 50 m al Norte (dentro del buffer de 100 m, pero no colindante directa)
    n2 = box(700000.0, 4400150.0, 700100.0, 4400220.0)
    # Vecina 3: a 150 m al Oeste (fuera del buffer de 100 m)
    n3 = box(699750.0, 4400000.0, 699850.0, 4400100.0)

    neighbors_gdf = gpd.GeoDataFrame(
        [
            {"cadastral_reference_14": "12114A00200106", "geometry": n1},
            {"cadastral_reference_14": "12114A00200107", "geometry": n2},
            {"cadastral_reference_14": "12114A00200999", "geometry": n3},
        ],
        crs="EPSG:25830",
    )

    # Camino a 25 m al Sur del linde Sur (y = 4399975)
    road_far = LineString([(699900.0, 4399800.0), (700200.0, 4399800.0)])
    road_near = LineString([(699950.0, 4399975.0), (700150.0, 4399975.0)])
    roads_gdf = gpd.GeoDataFrame(
        [
            {"road_type": "secondary", "road_name": "CV-200", "geometry": road_far},
            {"road_type": "track", "road_name": "Camino del Llano", "geometry": road_near},
        ],
        crs="EPSG:25830",
    )

    metrics = compute_access_and_adjacency_metrics(
        parcel_gdf_25830=parcel_gdf,
        neighbors_gdf_25830=neighbors_gdf,
        roads_gdf_25830=roads_gdf,
        processed_dir=tmp_path,
    )

    assert isinstance(metrics, AccessAndAdjacencyMetrics)
    assert metrics.crs == "EPSG:25830"
    assert metrics.adjacent_parcels_touching_count == 1
    assert metrics.nearby_parcels_100m_count == 2
    assert metrics.adjacent_parcel_references == ["12114A00200106"]
    assert metrics.roads_found_count == 2
    assert metrics.min_access_distance_m == pytest.approx(25.0, abs=1e-3)
    assert metrics.direct_road_access is False
    assert metrics.nearest_road_type == "track"
    assert metrics.nearest_road_name == "Camino del Llano"

    # Caso límite: camino que toca o cruza el linde de la parcela -> distancia 0.0 m y direct_road_access = True
    road_touching = LineString([(700000.0, 4400000.0), (700100.0, 4400000.0)])
    roads_touching_gdf = gpd.GeoDataFrame(
        [{"road_type": "path", "road_name": "Senda Colindante", "geometry": road_touching}],
        crs="EPSG:25830",
    )
    metrics_direct = compute_access_and_adjacency_metrics(
        parcel_gdf_25830=parcel_gdf,
        neighbors_gdf_25830=neighbors_gdf,
        roads_gdf_25830=roads_touching_gdf,
        processed_dir=tmp_path,
    )
    assert metrics_direct.min_access_distance_m == 0.0
    assert metrics_direct.direct_road_access is True


@pytest.mark.rf("RF-003")
def test_rf003_real_neighbors_and_roads_epsg25830() -> None:
    """Verifica la descarga real de parcelas vecinas (WFS INSPIRE) y red viaria cercana en EPSG:25830."""
    parcel_geojson = REPO_ROOT / "data" / "processed" / f"parcel_{RC20}_epsg25830.geojson"
    assert parcel_geojson.is_file()
    parcel_gdf = gpd.read_file(parcel_geojson)
    assert parcel_gdf.crs.to_epsg() == 25830

    raw_catastro_dir = REPO_ROOT / "data" / "raw" / "catastro"
    processed_dir = REPO_ROOT / "data" / "processed"

    neighbors_gdf = fetch_neighbor_parcels_wfs(
        parcel_gdf_25830=parcel_gdf,
        raw_dir=raw_catastro_dir,
        buffer_m=100.0,
    )
    raw_neighbors_gml = raw_catastro_dir / f"wfs_neighbors_{RC14}.gml"
    assert raw_neighbors_gml.is_file()
    assert raw_neighbors_gml.stat().st_size > 200
    assert neighbors_gdf.crs is not None
    assert neighbors_gdf.crs.to_epsg() == 25830
    assert len(neighbors_gdf) >= 1
    assert RC14 not in set(neighbors_gdf["cadastral_reference_14"].astype(str))

    roads_gdf = fetch_nearby_roads(
        parcel_gdf_25830=parcel_gdf,
        raw_dir=REPO_ROOT / "data" / "raw",
        buffer_m=1000.0,
    )
    assert roads_gdf.crs is not None
    assert roads_gdf.crs.to_epsg() == 25830
    assert len(roads_gdf) >= 1

    access_metrics = compute_access_and_adjacency_metrics(
        parcel_gdf_25830=parcel_gdf,
        neighbors_gdf_25830=neighbors_gdf,
        roads_gdf_25830=roads_gdf,
        processed_dir=processed_dir,
    )
    assert isinstance(access_metrics, AccessAndAdjacencyMetrics)
    assert access_metrics.adjacent_parcels_touching_count >= 1
    assert access_metrics.nearby_parcels_100m_count >= access_metrics.adjacent_parcels_touching_count
    assert access_metrics.roads_found_count >= 1
    assert access_metrics.min_access_distance_m >= 0.0
    assert (REPO_ROOT / access_metrics.neighbors_geojson_path).is_file()
    assert (REPO_ROOT / access_metrics.roads_geojson_path).is_file()


@pytest.mark.rf("RF-004")
def test_rf004_evaluate_gate0_all_verdicts() -> None:
    """Verifica la lógica pura de la matriz Gate 0 para escenarios GO, CONDICIONADO y NO_GO."""
    params = yaml.safe_load((REPO_ROOT / "config" / "project_params.yaml").read_text(encoding="utf-8"))
    thresholds = params["technical_thresholds"]

    # 1. Escenario GO: superficie útil >= 1.5 ha, pendiente media <= 12% y >=70% bajo 15%, acceso <= 100 m
    gate_go = evaluate_gate0(
        parcel=_make_sample_parcel_data(area_ha=2.5),
        topography=_make_sample_topography(usable_ha=2.4, slope_mean_pct=6.5, lt_12=85.0, s12_15=10.0),
        access=_make_sample_access(dist_m=20.0),
        thresholds=thresholds,
    )
    assert isinstance(gate_go, Gate0Assessment)
    assert gate_go.overall_verdict == GateVerdict.GO
    assert all(c.verdict == GateVerdict.GO for c in gate_go.criteria)

    # 2. Escenario CONDICIONADO: superficie entre 0.8 y 1.5 ha, topografía moderada, acceso entre 100 y 1000 m
    gate_cond = evaluate_gate0(
        parcel=_make_sample_parcel_data(area_ha=1.2),
        topography=_make_sample_topography(usable_ha=1.1, slope_mean_pct=13.5, lt_12=50.0, s12_15=30.0),
        access=_make_sample_access(dist_m=250.0),
        thresholds=thresholds,
    )
    assert gate_cond.overall_verdict == GateVerdict.CONDICIONADO
    assert any(c.verdict == GateVerdict.CONDICIONADO for c in gate_cond.criteria)
    assert all(c.verdict != GateVerdict.NO_GO for c in gate_cond.criteria)

    # 3. Escenario NO_GO por superficie útil < 0.8 ha
    gate_nogo_area = evaluate_gate0(
        parcel=_make_sample_parcel_data(area_ha=0.68),
        topography=_make_sample_topography(usable_ha=0.67, slope_mean_pct=9.0, lt_12=85.0, s12_15=10.0),
        access=_make_sample_access(dist_m=10.0),
        thresholds=thresholds,
    )
    assert gate_nogo_area.overall_verdict == GateVerdict.NO_GO
    assert any(c.verdict == GateVerdict.NO_GO for c in gate_nogo_area.criteria)

    # 4. Escenario NO_GO por acceso > 1000 m
    gate_nogo_access = evaluate_gate0(
        parcel=_make_sample_parcel_data(area_ha=3.0),
        topography=_make_sample_topography(usable_ha=2.9, slope_mean_pct=5.0),
        access=_make_sample_access(dist_m=1250.0),
        thresholds=thresholds,
    )
    assert gate_nogo_access.overall_verdict == GateVerdict.NO_GO


@pytest.mark.rf("RF-004")
def test_rf004_phase0_summary_and_interactive_map() -> None:
    """Verifica la ejecución completa del pipeline de Fase 0, phase0_summary.json y el mapa Folium."""
    summary = run_phase0_pipeline(REPO_ROOT)
    assert isinstance(summary, Phase0Summary)

    summary_json_path = REPO_ROOT / "data" / "processed" / "phase0_summary.json"
    assert summary_json_path.is_file()

    # Validar contra el contrato Pydantic Phase0Summary leyendo desde disco
    validated_summary = Phase0Summary.model_validate_json(
        summary_json_path.read_text(encoding="utf-8")
    )
    assert validated_summary.parcel.cadastral_reference_20 == RC20
    assert validated_summary.topography.crs == "EPSG:25830"
    assert validated_summary.access_and_adjacency.crs == "EPSG:25830"
    assert len(validated_summary.gate0.criteria) == 3

    map_html_path = REPO_ROOT / validated_summary.interactive_map_html_path
    assert map_html_path.is_file()
    html_content = map_html_path.read_text(encoding="utf-8")
    assert len(html_content) > 2000
    assert RC20 in html_content
    assert "pnoa" in html_content.lower() or "ign.es" in html_content.lower()
    assert validated_summary.gate0.overall_verdict.value in html_content
