"""Tests unitarios TDD (sin red) para T1.1: Contratos Pydantic Fase 1 y Clientes/Parsers OGC, REST y WMS."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Dict, List
from unittest.mock import MagicMock, patch

import geopandas as gpd
import pytest
from pydantic import ValidationError
from shapely.geometry import LineString, MultiLineString, MultiPolygon, Point, Polygon

import fv_dani.regulatory as regulatory_pkg
from fv_dani.regulatory.ogc_clients import (
    compute_sha256,
    fetch_arcgis_rest_layer,
    fetch_wfs_geojson_layer,
    fetch_wfs_gml_layer,
    fetch_wms_getfeatureinfo_json,
    normalize_axis_order,
    parse_esri_json_to_gdf,
    parse_geoserver_geojson_to_gdf,
    parse_mapserver_gml_to_gdf,
    save_raw_payload_with_artifact,
)
from fv_dani.schemas import (
    DroveRoadEvaluation,
    EiaAssessment,
    EiaCategory,
    Gate1Assessment,
    Gate1CriterionEvaluation,
    GateVerdict,
    GvaScreeningResult,
    LayerScreeningResult,
    MitecoSensitivityResult,
    Phase1Summary,
    RawLayerArtifact,
    RestrictionSeverity,
    StateScreeningResult,
    SubparcelForestryCheck,
    ValencianRegulatoryAssessment,
    WmsSensitivitySample,
)


def _make_mock_response(
    *,
    status_code: int = 200,
    content: bytes = b"{}",
    json_data: Any = None,
) -> MagicMock:
    resp = MagicMock()
    resp.status_code = status_code
    if json_data is not None and content == b"{}":
        content = json.dumps(json_data).encode("utf-8")
    resp.content = content
    resp.text = content.decode("utf-8", errors="replace")
    if json_data is not None:
        resp.json.return_value = json_data
    else:
        resp.json.side_effect = lambda: json.loads(content.decode("utf-8"))
    if status_code >= 400:
        from requests import HTTPError

        resp.raise_for_status.side_effect = HTTPError(f"HTTP {status_code}", response=resp)
    else:
        resp.raise_for_status.return_value = None
    return resp


def _sample_artifact(layer_key: str = "rn2000") -> RawLayerArtifact:
    return RawLayerArtifact(
        layer_key=layer_key,
        layer_name="RN2000:rn2000_2024",
        source_agency="IEPNB",
        service_type="WFS_GEOJSON",
        endpoint_url="https://iepnb.gob.es/geoserver/wfs",
        raw_file_path=f"data/raw/phase1/iepnb/{layer_key}.json",
        sha256="a" * 64,
        downloaded_at_utc="2026-11-18T12:00:00+00:00",
        http_status=200,
        feature_count=0,
    )


def _sample_layer_result(layer_key: str = "rn2000") -> LayerScreeningResult:
    return LayerScreeningResult(
        layer_key=layer_key,
        layer_name="RN2000:rn2000_2024",
        source_agency="IEPNB",
        category="Biodiversidad",
        crs="EPSG:25830",
        search_buffer_m=2000.0,
        features_in_buffer_count=0,
        intersects=False,
        affected_area_m2=0.0,
        affected_area_ha=0.0,
        affected_pct=0.0,
        min_distance_m=None,
        restriction_severity=RestrictionSeverity.NONE,
        verdict=GateVerdict.GO,
        raw_artifact_paths=[f"data/raw/phase1/iepnb/{layer_key}.json"],
    )


# ---------------------------------------------------------------------------
# Subpaquete fv_dani.regulatory & Contratos Pydantic Fase 1
# ---------------------------------------------------------------------------


@pytest.mark.rf("RF-010")
def test_regulatory_init_isolated_with_empty_all() -> None:
    """El __init__.py de regulatory solo debe tener docstring y __all__ = []."""
    import ast
    from pathlib import Path

    assert isinstance(regulatory_pkg.__doc__, str) and len(regulatory_pkg.__doc__.strip()) > 0
    assert regulatory_pkg.__all__ == []
    init_path = Path(regulatory_pkg.__file__ or "")
    source = init_path.read_text(encoding="utf-8")
    tree = ast.parse(source)
    for node in ast.walk(tree):
        assert not isinstance(node, (ast.Import, ast.ImportFrom))
    for forbidden in ("state_screening", "gva_screening", "gate1_matrix", "phase1_reporting"):
        assert forbidden not in source


@pytest.mark.rf("RF-010")
def test_phase1_pydantic_contracts_valid_and_edge_cases() -> None:
    """Valida todos los modelos Pydantic de Fase 1, NODATA, SHA-256 de 64 chars y balance Gate1."""
    # SHA-256 inválido (< 64 chars) debe fallar
    with pytest.raises(ValidationError):
        RawLayerArtifact(
            layer_key="rn2000",
            layer_name="RN2000:rn2000_2024",
            source_agency="IEPNB",
            service_type="WFS_GEOJSON",
            endpoint_url="https://iepnb.gob.es/geoserver/wfs",
            raw_file_path="data/raw/phase1/iepnb/rn2000.json",
            sha256="abc123",
            downloaded_at_utc="2026-11-18T12:00:00+00:00",
            http_status=200,
            feature_count=0,
        )

    # WmsSensitivitySample con NODATA válido
    nodata_sample = WmsSensitivitySample(
        sample_label="centroide",
        x_epsg25830=698112.93,
        y_epsg25830=4424304.50,
        status="NODATA",
        gray_index=None,
        class_label="NODATA",
        sensitivity_index_value=None,
    )
    assert nodata_sample.status == "NODATA"

    # WmsSensitivitySample con gray_index fuera de 0..4 debe fallar
    with pytest.raises(ValidationError):
        WmsSensitivitySample(
            sample_label="q1",
            x_epsg25830=698112.93,
            y_epsg25830=4424304.50,
            status="OK",
            gray_index=5,
            class_label="Inválida",
        )

    sensitivity = MitecoSensitivityResult(
        worst_gray_index=None,
        worst_class_label="NODATA",
        sensitivity_index_max=None,
        samples=[nodata_sample],
        verdict=GateVerdict.CONDICIONADO,
        note="Muestras NODATA; dictamen preventivo CONDICIONADO.",
    )

    drove_road = DroveRoadEvaluation(
        name="Cañada de Benabal",
        source_layer="ICV MapServer/9",
        category="Cañada",
        legal_width_m=75.0,
        half_buffer_applied_m=37.5,
        geometry_type_official="LineString",
        distance_to_official_geom_m=69.0,
        distance_to_legal_band_m=31.5,
        official_geom_intersects_parcel=False,
        legal_band_intersects_parcel=False,
        band_affected_area_m2=0.0,
        band_affected_area_ha=0.0,
        is_canada_de_benabal=True,
        legal_status_note="Sin solape sobre la parcela.",
    )

    state_res = StateScreeningResult(
        miteco_sensitivity=sensitivity,
        sensitivity_indicator_layers=[_sample_layer_result("ea_excl_ftv")],
        biodiversity_and_forest_layers=[_sample_layer_result("rn2000")],
        hydrology_layers=[_sample_layer_result("dph_estimado")],
        drove_road_layers=[_sample_layer_result("rgvp_2024")],
        drove_roads_detected=[drove_road],
        canada_de_benabal_verified=True,
        benabal_band_overlap_m2=0.0,
        canada_de_benabal_summary="Verificada fuera de la parcela.",
        raw_artifacts=[_sample_artifact()],
        state_layers_geojson_path="data/processed/phase1_state_layers_epsg25830.geojson",
        drove_roads_bands_geojson_path="data/processed/phase1_drove_roads_bands_epsg25830.geojson",
    )

    subparcel_b = SubparcelForestryCheck(
        cadastral_area_m2=1402.0,
        cadastral_area_ha=0.1402,
        tfepatfor_affected_area_m2=0.0,
        ivm_montes_affected_area_m2=0.0,
        ivr_montes_affected_area_m2=0.0,
        montes_conselleria_affected_area_m2=0.0,
        masas_forestales_affected_area_m2=0.0,
        mfe50_forest_affected_area_m2=0.0,
        union_gva_forest_inside_parcel_m2=0.0,
        union_gva_forest_inside_parcel_ha=0.0,
        official_forestry_classification="Sin afección cartográfica oficial GVA",
        forestry_species_or_type=None,
        scale_discrepancy_warning=True,
        legal_implication_summary="Advertencia cautelar Ley 3/1993 Forestal CV.",
    )

    gva_res = GvaScreeningResult(
        municipality_planning_classification="NO_DISPONIBLE_EN_WFS_GVA",
        municipality_planning_zonification="NO_DISPONIBLE_EN_WFS_GVA",
        planning_layers=[_sample_layer_result("clasificacion")],
        forest_and_green_infra_layers=[_sample_layer_result("tfepatfor")],
        biodiversity_flood_and_wetlands_layers=[_sample_layer_result("patricova_1")],
        heritage_and_landscape_layers=[_sample_layer_result("cultural")],
        subparcel_b_forestry_check=subparcel_b,
        raw_artifacts=[_sample_artifact("gva_tfepatfor")],
        gva_layers_geojson_path="data/processed/phase1_gva_layers_epsg25830.geojson",
    )

    criteria = [
        Gate1CriterionEvaluation(
            criterion_name=f"Criterio {i}",
            verdict=GateVerdict.CONDICIONADO if i == 6 else GateVerdict.GO,
            measured_value="0.0 m2",
            threshold_or_legal_reference="Ley aplicable",
            justification="Justificación de prueba.",
        )
        for i in range(1, 9)
    ]

    # Descuadre > 0.5 m2 en Gate1Assessment debe fallar
    with pytest.raises(ValidationError):
        Gate1Assessment(
            overall_verdict=GateVerdict.CONDICIONADO,
            criteria=criteria,
            parcel_geometric_area_m2=6854.64,
            parcel_geometric_area_ha=0.685464,
            hard_exclusion_area_m2=100.0,
            hard_exclusion_area_ha=0.01,
            hard_exclusion_pct=1.46,
            net_free_area_after_phase1_m2=6000.0,  # descuadre > 0.5 m2
            net_free_area_after_phase1_ha=0.6,
            net_free_pct=87.53,
            summary_explanation="Descuadre intencionado.",
        )

    # Criterios != 8 deben fallar
    with pytest.raises(ValidationError):
        Gate1Assessment(
            overall_verdict=GateVerdict.GO,
            criteria=criteria[:7],
            parcel_geometric_area_m2=6854.64,
            parcel_geometric_area_ha=0.685464,
            hard_exclusion_area_m2=0.0,
            hard_exclusion_area_ha=0.0,
            hard_exclusion_pct=0.0,
            net_free_area_after_phase1_m2=6854.64,
            net_free_area_after_phase1_ha=0.685464,
            net_free_pct=100.0,
            summary_explanation="Faltan criterios.",
        )

    gate1 = Gate1Assessment(
        overall_verdict=GateVerdict.CONDICIONADO,
        criteria=criteria,
        parcel_geometric_area_m2=6854.64,
        parcel_geometric_area_ha=0.685464,
        hard_exclusion_area_m2=0.0,
        hard_exclusion_area_ha=0.0,
        hard_exclusion_pct=0.0,
        net_free_area_after_phase1_m2=6854.64,
        net_free_area_after_phase1_ha=0.685464,
        net_free_pct=100.0,
        cautionary_subparcel_b_area_m2=1402.0,
        conditions_for_phase2=["Confirmar compatibilidad municipal Torás"],
        summary_explanation="Condicionado a compatibilidad y subparcela b.",
    )

    summary = Phase1Summary(
        cadastral_reference_20="12114A002001050000QP",
        parcel_geojson_path="data/processed/parcel_12114A002001050000QP_epsg25830.geojson",
        state_screening=state_res,
        gva_screening=gva_res,
        eia_assessment=EiaAssessment(
            gross_parcel_area_ha=0.685464,
            net_free_area_ha=0.685464,
            eia_category=EiaCategory.EXENTA_UMBRAL_ESTATAL,
            rn2000_or_enp_direct_overlap=False,
            annex_iii_sensitivity_triggered=False,
            justification="Menor de 5 ha sin RN2000/ENP.",
        ),
        valencian_regulatory=ValencianRegulatoryAssessment(
            snu_municipal_10pct_rule_note="Dentro de límite 10% SNU.",
            urban_compatibility_verdict=GateVerdict.CONDICIONADO,
            forestry_patfor_verdict=GateVerdict.CONDICIONADO,
            justification="Marco DL 14/2020 y Ley 6/2024.",
        ),
        gate1=gate1,
        raw_manifest_path="data/raw/phase1/manifest_phase1.json",
        exclusion_zones_geojson_path="data/processed/phase1_exclusion_zones_epsg25830.geojson",
        net_buildable_geojson_path="data/processed/phase1_net_buildable_epsg25830.geojson",
        interactive_map_html_path="reports/maps/01_afecciones_ambientales.html",
        didactic_report_md_path="reports/01_informe_fase1.md",
    )
    assert summary.phase == "SPEC-01-urban-ambiental"
    assert summary.parcel_geojson_path.endswith("epsg25830.geojson")


# ---------------------------------------------------------------------------
# compute_sha256 y save_raw_payload_with_artifact
# ---------------------------------------------------------------------------


@pytest.mark.rf("RF-010")
def test_compute_sha256_and_atomic_artifact_persistence(tmp_path: Path) -> None:
    """Verifica SHA-256, escritura atómica y rechazo de payloads con error antes de cachear."""
    payload_bytes = json.dumps({"type": "FeatureCollection", "features": []}).encode("utf-8")
    out_file = tmp_path / "data" / "raw" / "phase1" / "miteco" / "test_layer.json"

    artifact = save_raw_payload_with_artifact(
        payload_bytes,
        out_file,
        layer_key="test_layer",
        layer_name="agua:DPH_Estimado",
        source_agency="MITECO",
        service_type="WFS_GEOJSON",
        endpoint_url="https://gis.miteco.gob.es/geoserver/wfs",
        http_status=200,
        feature_count=0,
        repo_root=tmp_path,
    )
    expected_sha = hashlib.sha256(payload_bytes).hexdigest()
    assert out_file.is_file()
    assert compute_sha256(out_file) == expected_sha
    assert artifact.sha256 == expected_sha
    assert artifact.raw_file_path == "data/raw/phase1/miteco/test_layer.json"
    # No deben quedar archivos temporales .tmp
    assert not list(out_file.parent.glob("*.tmp"))

    # Un payload con ows:ExceptionReport NO debe escribirse en disco
    bad_file = tmp_path / "data" / "raw" / "phase1" / "bad.json"
    xml_err = b'<?xml version="1.0"?><ows:ExceptionReport><ows:Exception><ows:ExceptionText>Boom</ows:ExceptionText></ows:Exception></ows:ExceptionReport>'
    with pytest.raises(RuntimeError):
        save_raw_payload_with_artifact(
            xml_err,
            bad_file,
            layer_key="bad",
            layer_name="bad",
            source_agency="MITECO",
            service_type="WFS_GEOJSON",
            endpoint_url="https://example.org",
            http_status=200,
            feature_count=0,
        )
    assert not bad_file.exists()


# ---------------------------------------------------------------------------
# normalize_axis_order & parse_geoserver_geojson_to_gdf
# ---------------------------------------------------------------------------


@pytest.mark.rf("RF-010")
def test_normalize_axis_order_and_invalid_geometry_repair() -> None:
    """Corrige (Lat, Lon) en 4326, (Northing, Easting) en 25830 y repara polígonos inválidos."""
    # 4326 invertido (Lat, Lon) -> debe pasar a (Lon, Lat)
    pt_4326_swapped = Point(39.945692, -0.68103)
    norm_4326 = normalize_axis_order(pt_4326_swapped, "urn:ogc:def:crs:EPSG::4326")
    assert norm_4326.x == pytest.approx(-0.68103, abs=1e-6)
    assert norm_4326.y == pytest.approx(39.945692, abs=1e-6)

    # 4326 ya correcto (Lon, Lat) -> no permutar
    pt_4326_ok = Point(-0.68103, 39.945692)
    norm_4326_ok = normalize_axis_order(pt_4326_ok, "EPSG:4326")
    assert norm_4326_ok.x == pytest.approx(-0.68103, abs=1e-6)
    assert norm_4326_ok.y == pytest.approx(39.945692, abs=1e-6)

    # 25830 invertido (Northing, Easting) -> debe pasar a (Easting, Northing)
    pt_25830_swapped = Point(4424304.5, 698112.9)
    norm_25830 = normalize_axis_order(pt_25830_swapped, "EPSG:25830")
    assert norm_25830.x == pytest.approx(698112.9, abs=1e-3)
    assert norm_25830.y == pytest.approx(4424304.5, abs=1e-3)

    # Polígono auto-intersectado (bowtie) en 25830 -> reparado
    bowtie = Polygon([(698100, 4424300), (698120, 4424320), (698120, 4424300), (698100, 4424320), (698100, 4424300)])
    assert not bowtie.is_valid
    repaired = normalize_axis_order(bowtie, "EPSG:25830")
    assert repaired.is_valid
    assert repaired.area > 0.0


@pytest.mark.rf("RF-010")
def test_parse_geoserver_geojson_empty_swapped_and_exception() -> None:
    """GeoJSON vacío -> GDF vacío EPSG:25830; 4326/25830 invertidos -> EPSG:25830; ExceptionReport -> error."""
    empty_bytes = json.dumps({"type": "FeatureCollection", "features": []}).encode("utf-8")
    empty_gdf = parse_geoserver_geojson_to_gdf(empty_bytes)
    assert isinstance(empty_gdf, gpd.GeoDataFrame)
    assert empty_gdf.empty
    assert str(empty_gdf.crs) == "EPSG:25830"

    # GeoJSON EPSG:4326 con coordenadas invertidas (Lat, Lon)
    geojson_4326_swapped = {
        "type": "FeatureCollection",
        "crs": {"type": "name", "properties": {"name": "urn:ogc:def:crs:EPSG::4326"}},
        "features": [
            {
                "type": "Feature",
                "properties": {"site_name": "Sierra Espadán"},
                "geometry": {
                    "type": "Polygon",
                    "coordinates": [
                        [
                            [39.9450, -0.6820],
                            [39.9460, -0.6820],
                            [39.9460, -0.6800],
                            [39.9450, -0.6800],
                            [39.9450, -0.6820],
                        ]
                    ],
                },
            }
        ],
    }
    gdf_4326 = parse_geoserver_geojson_to_gdf(json.dumps(geojson_4326_swapped).encode("utf-8"))
    assert len(gdf_4326) == 1
    assert str(gdf_4326.crs) == "EPSG:25830"
    assert gdf_4326.iloc[0]["site_name"] == "Sierra Espadán"
    centroid = gdf_4326.geometry.iloc[0].centroid
    assert 697000.0 < centroid.x < 699500.0
    assert 4423000.0 < centroid.y < 4425500.0

    # GeoJSON EPSG:25830 con coordenadas invertidas (Northing, Easting)
    geojson_25830_swapped = {
        "type": "FeatureCollection",
        "crs": {"type": "name", "properties": {"name": "urn:ogc:def:crs:EPSG::25830"}},
        "features": [
            {
                "type": "Feature",
                "properties": {"name": "DPH Test"},
                "geometry": {
                    "type": "Polygon",
                    "coordinates": [
                        [
                            [4424300.0, 698100.0],
                            [4424320.0, 698100.0],
                            [4424320.0, 698120.0],
                            [4424300.0, 698120.0],
                            [4424300.0, 698100.0],
                        ]
                    ],
                },
            }
        ],
    }
    gdf_25830 = parse_geoserver_geojson_to_gdf(json.dumps(geojson_25830_swapped).encode("utf-8"))
    assert len(gdf_25830) == 1
    assert gdf_25830.geometry.iloc[0].area == pytest.approx(400.0, rel=1e-6)
    assert gdf_25830.geometry.iloc[0].centroid.x == pytest.approx(698110.0, abs=1e-3)

    # ows:ExceptionReport en lugar de JSON -> RuntimeError
    ows_err = b"""<?xml version="1.0" encoding="UTF-8"?>
<ows:ExceptionReport xmlns:ows="http://www.opengis.net/ows/1.1" version="1.1.0">
  <ows:Exception exceptionCode="InvalidParameterValue">
    <ows:ExceptionText>Layer not found</ows:ExceptionText>
  </ows:Exception>
</ows:ExceptionReport>"""
    with pytest.raises(RuntimeError, match="Layer not found"):
        parse_geoserver_geojson_to_gdf(ows_err)


# ---------------------------------------------------------------------------
# parse_mapserver_gml_to_gdf (WFS 1.1.0 GML ICV)
# ---------------------------------------------------------------------------


@pytest.mark.rf("RF-012")
def test_parse_mapserver_gml_empty_multipolygon_lines_and_exception() -> None:
    """Parsea GML WFS 1.1.0 vacío, MultiSurface/MultiPolygon/LineString con ejes invertidos y ServiceExceptionReport."""
    empty_gml = b"""<?xml version='1.0' encoding="UTF-8" ?>
<wfs:FeatureCollection
   xmlns:ms="http://mapserver.gis.umn.edu/mapserver"
   xmlns:wfs="http://www.opengis.net/wfs"
   xmlns:gml="http://www.opengis.net/gml">
  <gml:boundedBy><gml:null>missing</gml:null></gml:boundedBy>
</wfs:FeatureCollection>"""
    empty_gdf = parse_mapserver_gml_to_gdf(empty_gml)
    assert empty_gdf.empty
    assert str(empty_gdf.crs) == "EPSG:25830"

    # GML con MultiSurface (4326 Lat, Lon invertido) y LineString (25830 Northing, Easting invertido)
    gml_sample = b"""<?xml version='1.0' encoding="UTF-8" ?>
<wfs:FeatureCollection
   xmlns:ms="http://mapserver.gis.umn.edu/mapserver"
   xmlns:wfs="http://www.opengis.net/wfs"
   xmlns:gml="http://www.opengis.net/gml">
  <gml:featureMember>
    <ms:IVR.TFEPATFOR gml:id="IVR.TFEPATFOR.1">
      <ms:msGeometry>
        <gml:MultiSurface srsName="urn:ogc:def:crs:EPSG::4326">
          <gml:surfaceMember>
            <gml:Polygon>
              <gml:exterior>
                <gml:LinearRing>
                  <gml:posList>39.9450 -0.6820 39.9460 -0.6820 39.9460 -0.6800 39.9450 -0.6800 39.9450 -0.6820</gml:posList>
                </gml:LinearRing>
              </gml:exterior>
            </gml:Polygon>
          </gml:surfaceMember>
        </gml:MultiSurface>
      </ms:msGeometry>
      <ms:tipo>TERRENO_FORESTAL_ESTRATEGICO</ms:tipo>
    </ms:IVR.TFEPATFOR>
  </gml:featureMember>
  <gml:featureMember>
    <ms:IVR.CorredoresTerritoriales gml:id="IVR.Corredores.2">
      <ms:msGeometry>
        <gml:LineString srsName="EPSG:25830">
          <gml:posList>4424300.0 698100.0 4424350.0 698150.0</gml:posList>
        </gml:LineString>
      </ms:msGeometry>
      <ms:tipo>CORREDOR_FLUVIAL</ms:tipo>
    </ms:IVR.CorredoresTerritoriales>
  </gml:featureMember>
</wfs:FeatureCollection>"""
    gdf = parse_mapserver_gml_to_gdf(gml_sample)
    assert len(gdf) == 2
    assert str(gdf.crs) == "EPSG:25830"
    assert gdf.iloc[0]["tipo"] == "TERRENO_FORESTAL_ESTRATEGICO"
    assert isinstance(gdf.geometry.iloc[0], (Polygon, MultiPolygon))
    assert 697000.0 < gdf.geometry.iloc[0].centroid.x < 699500.0
    assert 4423000.0 < gdf.geometry.iloc[0].centroid.y < 4425500.0
    assert isinstance(gdf.geometry.iloc[1], LineString)
    assert gdf.geometry.iloc[1].bounds[0] == pytest.approx(698100.0, abs=1e-3)

    # ServiceExceptionReport -> RuntimeError
    svc_err = b"""<?xml version='1.0' encoding="UTF-8" ?>
<ServiceExceptionReport version="1.2.0" xmlns="http://www.opengis.net/ogc">
  <ServiceException code="LayerNotDefined">msWFSGetFeature(): WFS server error.</ServiceException>
</ServiceExceptionReport>"""
    with pytest.raises(RuntimeError, match="WFS server error"):
        parse_mapserver_gml_to_gdf(svc_err)


# ---------------------------------------------------------------------------
# parse_esri_json_to_gdf y fetch_arcgis_rest_layer (paginación + errores)
# ---------------------------------------------------------------------------


@pytest.mark.rf("RF-011")
@pytest.mark.rf("RF-012")
def test_parse_esri_json_rings_holes_islands_paths_and_error() -> None:
    """Reconstruye MultiPolygon con huecos/islas, LineString/MultiLineString y rechaza JSON con 'error'."""
    # Error JSON con HTTP 200 -> RuntimeError
    with pytest.raises(RuntimeError, match="Invalid query"):
        parse_esri_json_to_gdf({"error": {"code": 400, "message": "Invalid query"}})

    # Rings:
    # Polígono 1: exterior 100x100 (10000 m2) menos hueco 40x40 (1600 m2) más isla interior 10x10 (100 m2) = 8500 m2
    # Polígono 2: exterior separado 20x20 (400 m2)
    # Total esperado = 8900 m2
    outer1 = [[698000, 4424000], [698000, 4424100], [698100, 4424100], [698100, 4424000], [698000, 4424000]]
    hole1 = [[698030, 4424030], [698070, 4424030], [698070, 4424070], [698030, 4424070], [698030, 4424030]]
    island1 = [[698045, 4424045], [698045, 4424055], [698055, 4424055], [698055, 4424045], [698045, 4424045]]
    outer2 = [[698200, 4424200], [698200, 4424220], [698220, 4424220], [698220, 4424200], [698200, 4424200]]

    esri_poly_payload: Dict[str, Any] = {
        "geometryType": "esriGeometryPolygon",
        "spatialReference": {"wkid": 25830},
        "features": [
            {
                "attributes": {"n_pelig": 1, "d_pelig": "Peligrosidad 1"},
                "geometry": {"rings": [outer1, hole1, island1, outer2]},
            }
        ],
    }
    gdf_poly = parse_esri_json_to_gdf(esri_poly_payload)
    assert len(gdf_poly) == 1
    assert str(gdf_poly.crs) == "EPSG:25830"
    geom = gdf_poly.geometry.iloc[0]
    assert geom.is_valid
    assert isinstance(geom, MultiPolygon)
    assert geom.area == pytest.approx(8900.0, rel=1e-6)

    # Paths -> LineString y MultiLineString
    esri_line_payload: Dict[str, Any] = {
        "geometryType": "esriGeometryPolyline",
        "spatialReference": {"wkid": 25830},
        "features": [
            {
                "attributes": {"nomb_vp": "Cañada de Benabal", "tipo_leyen": "Cañada"},
                "geometry": {"paths": [[[698000, 4424200], [698100, 4424250]]]},
            },
            {
                "attributes": {"nomb_vp": "Vereda Sur", "tipo_leyen": "Vereda"},
                "geometry": {
                    "paths": [
                        [[698000, 4424000], [698050, 4424050]],
                        [[698100, 4424100], [698150, 4424150]],
                    ]
                },
            },
        ],
    }
    gdf_lines = parse_esri_json_to_gdf(esri_line_payload)
    assert len(gdf_lines) == 2
    assert isinstance(gdf_lines.geometry.iloc[0], LineString)
    assert isinstance(gdf_lines.geometry.iloc[1], MultiLineString)


@pytest.mark.rf("RF-011")
@pytest.mark.rf("RF-012")
def test_fetch_arcgis_rest_layer_pagination_and_error_handling(tmp_path: Path) -> None:
    """Gestiona paginación exceededTransferLimit=True con resultOffset y falla ante error JSON."""
    page1 = {
        "geometryType": "esriGeometryPolyline",
        "spatialReference": {"wkid": 25830},
        "exceededTransferLimit": True,
        "features": [
            {"attributes": {"id": 1}, "geometry": {"paths": [[[698000, 4424000], [698010, 4424010]]]}},
            {"attributes": {"id": 2}, "geometry": {"paths": [[[698020, 4424020], [698030, 4424030]]]}},
        ],
    }
    page2 = {
        "geometryType": "esriGeometryPolyline",
        "spatialReference": {"wkid": 25830},
        "exceededTransferLimit": False,
        "features": [
            {"attributes": {"id": 3}, "geometry": {"paths": [[[698040, 4424040], [698050, 4424050]]]}},
        ],
    }

    out_path = tmp_path / "data" / "raw" / "phase1" / "icv_vias_pecuarias_rest.json"
    with patch("fv_dani.regulatory.ogc_clients.requests.get") as mock_get:
        mock_get.side_effect = [
            _make_mock_response(status_code=200, json_data=page1),
            _make_mock_response(status_code=200, json_data=page2),
        ]
        consolidated, artifact = fetch_arcgis_rest_layer(
            service_url="https://carto.icv.gva.es/arcgis/rest/services/tm_medio_ambiente/forestal/MapServer",
            layer_id=9,
            bbox_25830=(696000.0, 4422000.0, 700000.0, 4426000.0),
            output_path=out_path,
            layer_key="icv_vias_pecuarias",
            layer_name="forestal/MapServer/9",
            repo_root=tmp_path,
        )

    assert mock_get.call_count == 2
    first_params = mock_get.call_args_list[0].kwargs["params"]
    second_params = mock_get.call_args_list[1].kwargs["params"]
    assert first_params["resultOffset"] == "0"
    assert second_params["resultOffset"] == "2"
    assert len(consolidated["features"]) == 3
    assert artifact.feature_count == 3
    assert artifact.service_type == "ARCGIS_REST"
    assert out_path.is_file()
    assert compute_sha256(out_path) == artifact.sha256

    gdf = parse_esri_json_to_gdf(consolidated)
    assert len(gdf) == 3
    assert list(gdf["id"]) == [1, 2, 3]

    # Error JSON en HTTP 200 -> lanza error y no persiste archivo
    err_out = tmp_path / "data" / "raw" / "phase1" / "err.json"
    with patch("fv_dani.regulatory.ogc_clients.requests.get") as mock_err:
        mock_err.return_value = _make_mock_response(
            status_code=200,
            json_data={"error": {"code": 500, "message": "Unable to complete operation."}},
        )
        with pytest.raises(RuntimeError, match="Unable to complete operation"):
            fetch_arcgis_rest_layer(
                service_url="https://carto.icv.gva.es/arcgis/rest/services/tm_medio_ambiente/forestal/MapServer",
                layer_id=25,
                bbox_25830=(696000.0, 4422000.0, 700000.0, 4426000.0),
                output_path=err_out,
                layer_key="montes_25",
                layer_name="forestal/MapServer/25",
            )
    assert not err_out.exists()


# ---------------------------------------------------------------------------
# fetch_wms_getfeatureinfo_json
# ---------------------------------------------------------------------------


@pytest.mark.rf("RF-010")
def test_fetch_wms_getfeatureinfo_params_nodata_and_errors(tmp_path: Path) -> None:
    """Valida parámetros WMS 1.1.1, manejo de features: [] / fuera de 0..4 como NODATA y fallo en HTTP>=400 o XML."""
    wms_url = "https://gis.miteco.gob.es/geoserver/evaluacionambiental/ea_clasificacion_energia_fotovoltaica/wms"
    layer = "ea_clasificacion_energia_fotovoltaica"

    # 1) Respuesta válida con GRAY_INDEX=3 (Moderada)
    ok_json = {
        "type": "FeatureCollection",
        "features": [{"type": "Feature", "properties": {"GRAY_INDEX": 3.0}}],
    }
    ok_path = tmp_path / "wms_ok.json"
    with patch("fv_dani.regulatory.ogc_clients.requests.get") as mock_get:
        mock_get.return_value = _make_mock_response(status_code=200, json_data=ok_json)
        info, artifact = fetch_wms_getfeatureinfo_json(
            wms_url=wms_url,
            layer_name=layer,
            x_epsg25830=698112.93,
            y_epsg25830=4424304.50,
            output_path=ok_path,
            layer_key="wms_sensibilidad_clasif_centroide",
            repo_root=tmp_path,
        )
    sent_params = mock_get.call_args.kwargs["params"]
    assert sent_params["LAYERS"] == layer
    assert sent_params["QUERY_LAYERS"] == layer
    assert sent_params["INFO_FORMAT"] == "application/json"
    assert sent_params["SRS"] == "EPSG:25830"
    assert sent_params["VERSION"] == "1.1.1"
    assert info["status"] == "OK"
    assert info["gray_index"] == 3
    assert artifact.service_type == "WMS_GETFEATUREINFO"
    assert ok_path.is_file()

    # 2) features: [] -> status="NODATA" (sin error)
    nodata_path = tmp_path / "wms_empty.json"
    with patch("fv_dani.regulatory.ogc_clients.requests.get") as mock_get:
        mock_get.return_value = _make_mock_response(
            status_code=200, json_data={"type": "FeatureCollection", "features": []}
        )
        info_empty, _ = fetch_wms_getfeatureinfo_json(
            wms_url=wms_url,
            layer_name=layer,
            x_epsg25830=698112.93,
            y_epsg25830=4424304.50,
            output_path=nodata_path,
            layer_key="wms_empty",
        )
    assert info_empty["status"] == "NODATA"
    assert info_empty["gray_index"] is None

    # 3) GRAY_INDEX fuera de 0..4 (ej. 255) -> status="NODATA"
    oob_path = tmp_path / "wms_oob.json"
    with patch("fv_dani.regulatory.ogc_clients.requests.get") as mock_get:
        mock_get.return_value = _make_mock_response(
            status_code=200,
            json_data={"type": "FeatureCollection", "features": [{"type": "Feature", "properties": {"GRAY_INDEX": 255}}]},
        )
        info_oob, _ = fetch_wms_getfeatureinfo_json(
            wms_url=wms_url,
            layer_name=layer,
            x_epsg25830=698112.93,
            y_epsg25830=4424304.50,
            output_path=oob_path,
            layer_key="wms_oob",
        )
    assert info_oob["status"] == "NODATA"
    assert info_oob["gray_index"] is None

    # 4) HTTP >= 400 -> RuntimeError explícito, sin archivo en disco
    http_err_path = tmp_path / "wms_http_err.json"
    with patch("fv_dani.regulatory.ogc_clients.requests.get") as mock_get, patch(
        "fv_dani.regulatory.ogc_clients.time.sleep"
    ):
        mock_get.return_value = _make_mock_response(status_code=502, content=b"Bad Gateway")
        with pytest.raises(RuntimeError):
            fetch_wms_getfeatureinfo_json(
                wms_url=wms_url,
                layer_name=layer,
                x_epsg25830=698112.93,
                y_epsg25830=4424304.50,
                output_path=http_err_path,
                layer_key="wms_http_err",
            )
    assert not http_err_path.exists()

    # 5) XML ServiceExceptionReport con HTTP 200 -> RuntimeError explícito
    xml_err_path = tmp_path / "wms_xml_err.json"
    svc_xml = b'<?xml version="1.0"?><ServiceExceptionReport version="1.1.1"><ServiceException>Invalid layer</ServiceException></ServiceExceptionReport>'
    with patch("fv_dani.regulatory.ogc_clients.requests.get") as mock_get:
        mock_get.return_value = _make_mock_response(status_code=200, content=svc_xml)
        with pytest.raises(RuntimeError, match="Invalid layer"):
            fetch_wms_getfeatureinfo_json(
                wms_url=wms_url,
                layer_name=layer,
                x_epsg25830=698112.93,
                y_epsg25830=4424304.50,
                output_path=xml_err_path,
                layer_key="wms_xml_err",
            )
    assert not xml_err_path.exists()

    # 6) Capa continua ea_energia_fotovoltaica acepta valores > 4 y cachea en disco
    idx_path = tmp_path / "wms_idx.json"
    with patch("fv_dani.regulatory.ogc_clients.requests.get") as mock_get:
        mock_get.return_value = _make_mock_response(
            status_code=200,
            json_data={
                "type": "FeatureCollection",
                "features": [{"type": "Feature", "properties": {"GRAY_INDEX": 47.25}}],
            },
        )
        info_idx, _ = fetch_wms_getfeatureinfo_json(
            wms_url="https://gis.miteco.gob.es/geoserver/evaluacionambiental/ea_energia_fotovoltaica/wms",
            layer_name="ea_energia_fotovoltaica",
            x_epsg25830=698112.93,
            y_epsg25830=4424304.50,
            output_path=idx_path,
            layer_key="wms_idx",
        )
    assert info_idx["status"] == "OK"
    assert info_idx["gray_index"] == pytest.approx(47.25)

    # Segunda llamada con force_refresh=False lee caché sin red
    with patch("fv_dani.regulatory.ogc_clients.requests.get") as mock_get:
        info_cached, _ = fetch_wms_getfeatureinfo_json(
            wms_url="https://gis.miteco.gob.es/geoserver/evaluacionambiental/ea_energia_fotovoltaica/wms",
            layer_name="ea_energia_fotovoltaica",
            x_epsg25830=698112.93,
            y_epsg25830=4424304.50,
            output_path=idx_path,
            layer_key="wms_idx",
            force_refresh=False,
        )
        mock_get.assert_not_called()
    assert info_cached["gray_index"] == pytest.approx(47.25)


@pytest.mark.rf("RF-012")
def test_gml_feature_members_holes_coordinates_and_esri_reprojection() -> None:
    """Cubre gml:featureMembers, huecos GML, gml:coordinates, Point, MultiLineString y Esri 4326->25830."""
    gml_extra = b"""<?xml version='1.0' encoding="UTF-8" ?>
<wfs:FeatureCollection xmlns:ms="http://mapserver.gis.umn.edu/mapserver"
                       xmlns:wfs="http://www.opengis.net/wfs"
                       xmlns:gml="http://www.opengis.net/gml">
  <gml:featureMembers>
    <ms:Planeamiento.Zonificacion>
      <ms:msGeometry>
        <gml:Polygon srsName="EPSG:25830">
          <gml:exterior>
            <gml:LinearRing>
              <gml:coordinates>698000,4424000 698100,4424000 698100,4424100 698000,4424100 698000,4424000</gml:coordinates>
            </gml:LinearRing>
          </gml:exterior>
          <gml:interior>
            <gml:LinearRing>
              <gml:pos>698020 4424020</gml:pos>
              <gml:pos>698040 4424020</gml:pos>
              <gml:pos>698040 4424040</gml:pos>
              <gml:pos>698020 4424040</gml:pos>
              <gml:pos>698020 4424020</gml:pos>
            </gml:LinearRing>
          </gml:interior>
        </gml:Polygon>
      </ms:msGeometry>
      <ms:zona>SNU_COMUN</ms:zona>
    </ms:Planeamiento.Zonificacion>
    <ms:PatrimonioPunto>
      <ms:msGeometry>
        <gml:Point srsName="EPSG:25830"><gml:pos>698112 4424304</gml:pos></gml:Point>
      </ms:msGeometry>
      <ms:nombre>Hito</ms:nombre>
    </ms:PatrimonioPunto>
  </gml:featureMembers>
</wfs:FeatureCollection>"""
    gdf_gml = parse_mapserver_gml_to_gdf(gml_extra)
    assert len(gdf_gml) == 2
    assert gdf_gml.iloc[0]["zona"] == "SNU_COMUN"
    assert gdf_gml.geometry.iloc[0].area == pytest.approx(9600.0, rel=1e-6)
    assert isinstance(gdf_gml.geometry.iloc[1], Point)

    # Esri JSON en EPSG:4326 con Point y GeoJSON vacío
    esri_4326 = {
        "spatialReference": {"wkid": 4326},
        "features": [{"attributes": {"cod": "PT1"}, "geometry": {"x": -0.68103, "y": 39.945692}}],
    }
    gdf_esri_pt = parse_esri_json_to_gdf(esri_4326)
    assert str(gdf_esri_pt.crs) == "EPSG:25830"
    assert isinstance(gdf_esri_pt.geometry.iloc[0], Point)
    assert 697000.0 < gdf_esri_pt.geometry.iloc[0].x < 699500.0
    assert 4423000.0 < gdf_esri_pt.geometry.iloc[0].y < 4425500.0


@pytest.mark.rf("RF-010")
@pytest.mark.rf("RF-012")
def test_wfs_geojson_and_gml_fetchers_mocked_with_cache(tmp_path: Path) -> None:
    """Verifica fetch_wfs_geojson_layer y fetch_wfs_gml_layer con mocks HTTP y caché local."""
    geojson_bytes = json.dumps(
        {
            "type": "FeatureCollection",
            "crs": {"type": "name", "properties": {"name": "EPSG:25830"}},
            "features": [
                {
                    "type": "Feature",
                    "properties": {"id_rn": "ES5220001"},
                    "geometry": {
                        "type": "Polygon",
                        "coordinates": [
                            [[698000, 4424000], [698050, 4424000], [698050, 4424050], [698000, 4424050], [698000, 4424000]]
                        ],
                    },
                }
            ],
        }
    ).encode("utf-8")
    wfs_json_path = tmp_path / "data" / "raw" / "phase1" / "iepnb" / "rn2000.json"
    with patch("fv_dani.regulatory.ogc_clients.requests.get") as mock_get:
        mock_get.return_value = _make_mock_response(status_code=200, content=geojson_bytes)
        gdf1, art1 = fetch_wfs_geojson_layer(
            wfs_url="https://iepnb.gob.es/geoserver/wfs",
            type_name="RN2000:rn2000_2024",
            bbox_25830=(696000, 4422000, 700000, 4426000),
            output_path=wfs_json_path,
            layer_key="rn2000",
            source_agency="IEPNB",
            repo_root=tmp_path,
        )
    assert len(gdf1) == 1
    assert art1.feature_count == 1
    assert art1.service_type == "WFS_GEOJSON"

    # Reutilización de caché sin llamada HTTP
    with patch("fv_dani.regulatory.ogc_clients.requests.get") as mock_get:
        gdf_cached, _ = fetch_wfs_geojson_layer(
            wfs_url="https://iepnb.gob.es/geoserver/wfs",
            type_name="RN2000:rn2000_2024",
            bbox_25830=(696000, 4422000, 700000, 4426000),
            output_path=wfs_json_path,
            layer_key="rn2000",
            source_agency="IEPNB",
            repo_root=tmp_path,
            force_refresh=False,
        )
        mock_get.assert_not_called()
    assert len(gdf_cached) == 1

    # WFS GML mock
    gml_bytes = b"""<?xml version='1.0' encoding='UTF-8'?>
<wfs:FeatureCollection xmlns:wfs="http://www.opengis.net/wfs" xmlns:gml="http://www.opengis.net/gml">
  <gml:boundedBy><gml:null>missing</gml:null></gml:boundedBy>
</wfs:FeatureCollection>"""
    wfs_gml_path = tmp_path / "data" / "raw" / "phase1" / "gva" / "wfs_clasificacion.gml"
    with patch("fv_dani.regulatory.ogc_clients.requests.get") as mock_get:
        mock_get.return_value = _make_mock_response(status_code=200, content=gml_bytes)
        gdf_gml, art_gml = fetch_wfs_gml_layer(
            wfs_url="https://terramapas.icv.gva.es/0702_Planeamiento",
            type_name="ms:Planeamiento.Clasificacion",
            bbox_25830=(696000, 4422000, 700000, 4426000),
            output_path=wfs_gml_path,
            layer_key="clasificacion",
            repo_root=tmp_path,
        )
    assert gdf_gml.empty
    assert art_gml.service_type == "WFS_GML"
    assert art_gml.feature_count == 0

