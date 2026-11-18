"""Tests TDD (unitarios sin red + integración real) para T1.2: RF-010 y RF-011."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict

import geopandas as gpd
import pytest
from shapely.geometry import LineString, MultiPolygon, Point, Polygon, box
import yaml

from fv_dani.regulatory.ogc_clients import compute_sha256
from fv_dani.regulatory.state_screening import (
    MITECO_GRAY_INDEX_LABELS,
    compute_layer_intersection_metrics,
    evaluate_drove_roads_and_benabal,
    evaluate_miteco_sensitivity,
    filter_active_sensitivity_indicators,
    filter_mfe25_forest_features,
    generate_parcel_sample_points_25830,
    run_state_screening,
)
from fv_dani.schemas import (
    GateVerdict,
    RestrictionSeverity,
    StateScreeningResult,
    WmsSensitivitySample,
)


REPO_ROOT = Path(__file__).resolve().parent.parent
RC20 = "12114A002001050000QP"
PARCEL_GEOJSON = REPO_ROOT / "data" / "processed" / f"parcel_{RC20}_epsg25830.geojson"
CATALOG_YAML = REPO_ROOT / "config" / "wfs_wms_catalog.yaml"


# ---------------------------------------------------------------------------
# RF-010: Tests unitarios deterministas (sin red)
# ---------------------------------------------------------------------------


@pytest.mark.rf("RF-010")
def test_compute_layer_intersection_metrics_overlap_tangential_line_and_empty() -> None:
    """Valida solape parcial, contacto tangencial (touches -> intersects=False, min_distance=0), línea y vacío."""
    parcel = box(698000.0, 4424200.0, 698100.0, 4424300.0)  # 10.000 m2

    # 1) Solape poligonal parcial (20x50 = 1.000 m2 -> 10%)
    overlap_gdf = gpd.GeoDataFrame(
        [{"site_name": "ZEC Test", "geometry": box(698080.0, 4424200.0, 698150.0, 4424250.0)}],
        crs="EPSG:25830",
    )
    res_overlap = compute_layer_intersection_metrics(
        parcel,
        overlap_gdf,
        layer_key="red_natura_2000",
        layer_name="RN2000:rn2000_2024",
        source_agency="IEPNB",
        category="Biodiversidad",
        restriction_severity_on_intersect=RestrictionSeverity.HARD_EXCLUSION,
        nearby_conditional_distance_m=500.0,
    )
    assert res_overlap.intersects is True
    assert res_overlap.affected_area_m2 == pytest.approx(1000.0, abs=1e-3)
    assert res_overlap.affected_area_ha == pytest.approx(0.1, abs=1e-6)
    assert res_overlap.affected_pct == pytest.approx(10.0, abs=1e-3)
    assert res_overlap.min_distance_m == pytest.approx(0.0, abs=1e-6)
    assert res_overlap.restriction_severity == RestrictionSeverity.HARD_EXCLUSION
    assert res_overlap.verdict == GateVerdict.CONDICIONADO
    assert res_overlap.features_in_buffer_count == 1
    assert len(res_overlap.intersecting_attributes) == 1

    # 2) Contacto tangencial por arista (touches, area == 0.0 -> intersects=False, min_distance_m=0.0)
    edge_touch_gdf = gpd.GeoDataFrame(
        [{"site_name": "ENP Adyacente", "geometry": box(698100.0, 4424200.0, 698200.0, 4424300.0)}],
        crs="EPSG:25830",
    )
    res_touch_edge = compute_layer_intersection_metrics(
        parcel,
        edge_touch_gdf,
        layer_key="enp",
        layer_name="ENP:enp_2024",
        source_agency="IEPNB",
        category="Biodiversidad",
        restriction_severity_on_intersect=RestrictionSeverity.HARD_EXCLUSION,
        nearby_conditional_distance_m=500.0,
    )
    assert res_touch_edge.intersects is False
    assert res_touch_edge.affected_area_m2 == 0.0
    assert res_touch_edge.min_distance_m == pytest.approx(0.0, abs=1e-6)
    assert res_touch_edge.verdict == GateVerdict.CONDICIONADO  # <= 500m

    # 3) Contacto tangencial por vértice (corner touch) sin umbral de proximidad -> GO
    corner_touch_gdf = gpd.GeoDataFrame(
        [{"nombre": "Monte Tangente", "geometry": box(698100.0, 4424300.0, 698200.0, 4424400.0)}],
        crs="EPSG:25830",
    )
    res_touch_corner = compute_layer_intersection_metrics(
        parcel,
        corner_touch_gdf,
        layer_key="propiedad_montes",
        layer_name="propiedad_montes:propiedad_montes_2025",
        source_agency="IEPNB",
        category="Forestal",
        restriction_severity_on_intersect=RestrictionSeverity.HARD_EXCLUSION,
    )
    assert res_touch_corner.intersects is False
    assert res_touch_corner.affected_area_m2 == 0.0
    assert res_touch_corner.min_distance_m == pytest.approx(0.0, abs=1e-6)
    assert res_touch_corner.restriction_severity == RestrictionSeverity.NONE
    assert res_touch_corner.verdict == GateVerdict.GO

    # 4) Elemento lineal (rios_mdt100) cruzando parcela -> intersects=True, area=0.0
    river_gdf = gpd.GeoDataFrame(
        [{"nom_rio": "Rambla de Prueba", "geometry": LineString([(697950.0, 4424250.0), (698150.0, 4424250.0)])}],
        crs="EPSG:25830",
    )
    res_line = compute_layer_intersection_metrics(
        parcel,
        river_gdf,
        layer_key="rios_mdt100",
        layer_name="agua:rios_mdt100",
        source_agency="MITECO",
        category="Hidrología",
        restriction_severity_on_intersect=RestrictionSeverity.CONDITIONAL,
        nearby_conditional_distance_m=100.0,
    )
    assert res_line.intersects is True
    assert res_line.affected_area_m2 == 0.0
    assert res_line.min_distance_m == pytest.approx(0.0, abs=1e-6)
    assert res_line.verdict == GateVerdict.CONDICIONADO

    # 5) Capa vacía o solo fuera del buffer de 2000 m -> features=0, min_distance_m is None
    empty_gdf = gpd.GeoDataFrame(geometry=[], crs="EPSG:25830")
    res_empty = compute_layer_intersection_metrics(
        parcel,
        empty_gdf,
        layer_key="snczi_q10",
        layer_name="agua:Zi_laminas_q10",
        source_agency="MITECO",
        category="Hidrología",
        restriction_severity_on_intersect=RestrictionSeverity.HARD_EXCLUSION,
    )
    assert res_empty.features_in_buffer_count == 0
    assert res_empty.intersects is False
    assert res_empty.affected_area_m2 == 0.0
    assert res_empty.min_distance_m is None
    assert res_empty.verdict == GateVerdict.GO

    far_gdf = gpd.GeoDataFrame(
        [{"nombre": "Muy Lejos", "geometry": box(701000.0, 4424200.0, 701100.0, 4424300.0)}],
        crs="EPSG:25830",
    )
    res_far = compute_layer_intersection_metrics(
        parcel,
        far_gdf,
        layer_key="snczi_q100",
        layer_name="agua:Zi_laminas_q100",
        source_agency="MITECO",
        category="Hidrología",
        search_buffer_m=2000.0,
    )
    assert res_far.features_in_buffer_count == 0
    assert res_far.min_distance_m is None


@pytest.mark.rf("RF-010")
def test_generate_sample_points_and_miteco_wms_sensitivity_rules() -> None:
    """Valida muestreo interior multipunto, mapeo GRAY_INDEX 0..4, NODATA y regla con ea_indicador_excl_ftv."""
    # Polígono en L donde el centroide de bbox cae fuera -> puntos deben estar estrictamente dentro
    l_shape = Polygon(
        [
            (698000.0, 4424200.0),
            (698100.0, 4424200.0),
            (698100.0, 4424220.0),
            (698020.0, 4424220.0),
            (698020.0, 4424300.0),
            (698000.0, 4424300.0),
            (698000.0, 4424200.0),
        ]
    )
    pts = generate_parcel_sample_points_25830(l_shape)
    assert len(pts) >= 3
    for label, x, y in pts:
        assert isinstance(label, str)
        assert l_shape.buffer(1e-6).contains(Point(x, y))

    # Mapeo verificado 0..4
    assert MITECO_GRAY_INDEX_LABELS[0] == "Máxima (no recomendado)"
    assert MITECO_GRAY_INDEX_LABELS[1] == "Muy alta"
    assert MITECO_GRAY_INDEX_LABELS[2] == "Alta"
    assert MITECO_GRAY_INDEX_LABELS[3] == "Moderada"
    assert MITECO_GRAY_INDEX_LABELS[4] == "Baja"

    def _sample(lbl: str, g: int | None, idx: float | None = 25.0) -> WmsSensitivitySample:
        return WmsSensitivitySample(
            sample_label=lbl,
            x_epsg25830=698100.0,
            y_epsg25830=4424300.0,
            status="NODATA" if g is None else "OK",
            gray_index=g,
            class_label="NODATA" if g is None else MITECO_GRAY_INDEX_LABELS[g],
            sensitivity_index_value=idx,
        )

    # Caso A: Parcial NODATA + [3, 2, 4] -> toma el peor válido (2: Alta) -> CONDICIONADO
    res_partial = evaluate_miteco_sensitivity([_sample("c", 3), _sample("ne", None, None), _sample("sw", 2), _sample("se", 4)])
    assert res_partial.worst_gray_index == 2
    assert res_partial.worst_class_label == "Alta"
    assert res_partial.verdict == GateVerdict.CONDICIONADO

    # Caso B: 100% NODATA -> worst_gray_index=None, verdict=CONDICIONADO
    res_all_nodata = evaluate_miteco_sensitivity([_sample("c", None, None), _sample("ne", None, None)])
    assert res_all_nodata.worst_gray_index is None
    assert res_all_nodata.worst_class_label == "NODATA"
    assert res_all_nodata.verdict == GateVerdict.CONDICIONADO

    # Caso C: GRAY_INDEX=3 (Moderada) o 4 (Baja) sin exclusión -> GO
    res_go = evaluate_miteco_sensitivity([_sample("c", 3), _sample("ne", 4)])
    assert res_go.worst_gray_index == 3
    assert res_go.verdict == GateVerdict.GO

    # Caso D: GRAY_INDEX=0 sin ea_indicador_excl_ftv -> CONDICIONADO
    res_zero_no_excl = evaluate_miteco_sensitivity([_sample("c", 0), _sample("ne", 2)])
    assert res_zero_no_excl.worst_gray_index == 0
    assert res_zero_no_excl.verdict == GateVerdict.CONDICIONADO

    # Caso E: GRAY_INDEX=0 CON ea_indicador_excl_ftv intersectando -> NO_GO
    res_zero_excl = evaluate_miteco_sensitivity(
        [_sample("c", 0), _sample("ne", 1)],
        exclusion_indicators_intersecting=["Red Natura 2000"],
    )
    assert res_zero_excl.worst_gray_index == 0
    assert res_zero_excl.verdict == GateVerdict.NO_GO

    # Caso F: ea_indicador_excl_ftv intersecta aunque worst_gray_index != 0 (ej. 3) -> al menos CONDICIONADO
    res_nonzero_excl = evaluate_miteco_sensitivity(
        [_sample("c", 3), _sample("ne", 4)],
        exclusion_indicators_intersecting=["Indicador Exclusión FTV"],
    )
    assert res_nonzero_excl.worst_gray_index == 3
    assert res_nonzero_excl.verdict in (GateVerdict.CONDICIONADO, GateVerdict.NO_GO)
    assert res_nonzero_excl.verdict == GateVerdict.CONDICIONADO


@pytest.mark.rf("RF-010")
def test_filter_mfe25_and_active_sensitivity_indicators() -> None:
    """Verifica que MFE25 excluye agrícolas/artificiales y ea_excl_ftv filtra teselas con ind_* == 0."""
    gdf = gpd.GeoDataFrame(
        [
            {"des_uso": "Agrícola", "tipo_bosque": "Cultivos herbáceos", "geometry": box(0, 0, 10, 10)},
            {"des_uso": "Artificial", "tipo_bosque": "Urbano", "geometry": box(10, 0, 20, 10)},
            {"des_uso": "Forestal arbolado", "tipo_bosque": "Pinar", "geometry": box(20, 0, 30, 10)},
            {"des_uso": "Forestal desarbolado", "tipo_bosque": "Matorral", "geometry": box(30, 0, 40, 10)},
        ],
        crs="EPSG:25830",
    )
    filtered = filter_mfe25_forest_features(gdf)
    assert len(filtered) == 2
    assert set(filtered["des_uso"]) == {"Forestal arbolado", "Forestal desarbolado"}

    ind_gdf = gpd.GeoDataFrame(
        [
            {"id": 1, "gridcode": 4, "ind_15_cam_sant": 0, "ind_16_vp": 0, "geometry": box(0, 0, 10, 10)},
            {"id": 2, "gridcode": 74, "ind_15_cam_sant": 1, "ind_16_vp": 0, "geometry": box(10, 0, 20, 10)},
        ],
        crs="EPSG:25830",
    )
    filtered_ind = filter_active_sensitivity_indicators(ind_gdf)
    assert len(filtered_ind) == 1
    assert int(filtered_ind.iloc[0]["id"]) == 2


# ---------------------------------------------------------------------------
# RF-011: Tests unitarios deterministas de Vías Pecuarias (sin red)
# ---------------------------------------------------------------------------


@pytest.mark.rf("RF-011")
def test_evaluate_drove_roads_dedup_legal_bands_and_benabal_scenarios() -> None:
    """Valida deduplicación ICV vs rgvp_2024, bandas legales (37.5/18.75/10/poligonal 0) y escenarios con/sin Benabal."""
    parcel = box(698000.0, 4424200.0, 698100.0, 4424300.0)  # 10.000 m2

    # Escenario 1: Con Cañada de Benabal presente en ambas fuentes (ICV prioritaria), más un Cordel exclusivo de rgvp_2024,
    # una Vereda en ICV y un polígono deslindado
    icv_gdf = gpd.GeoDataFrame(
        [
            {
                "nomb_vp": "Cañada de Benabal",
                "tipo_leyen": "Cañada",
                "legal_1": 75.0,
                "deslinde": "No",
                # Eje a 20 m al oeste del borde de la parcela (x=697980): semiancho 37.5 m -> invade 17.5 m * 100 m = ~1750 m2
                "geometry": LineString([(697980.0, 4424150.0), (697980.0, 4424350.0)]),
            },
            {
                "nomb_vp": "Vereda de la Fuente",
                "tipo_leyen": "Vereda",
                "legal_1": 20.0,
                "deslinde": "No",
                "geometry": LineString([(698300.0, 4424200.0), (698300.0, 4424300.0)]),
            },
            {
                "nomb_vp": "Descansadero Deslindado",
                "tipo_leyen": "Otros",
                "legal_1": 0.0,
                "deslinde": "Sí",
                "geometry": box(698400.0, 4424200.0, 698430.0, 4424230.0),
            },
        ],
        crs="EPSG:25830",
    )
    rgvp_gdf = gpd.GeoDataFrame(
        [
            {
                "nb_via": "CAÑADA DE BENABAL",
                "nb_tipo_vp": "Cañada",
                # Duplicada de ICV (a 5 m del trazo ICV) -> debe deduplicarse priorizando ICV
                "geometry": LineString([(697985.0, 4424150.0), (697985.0, 4424350.0)]),
            },
            {
                "nb_via": "Cordel del Norte",
                "nb_tipo_vp": "Cordel",
                # Exclusivo de rgvp_2024 (a 300 m) -> semiancho 18.75 m
                "geometry": LineString([(698000.0, 4424600.0), (698100.0, 4424600.0)]),
            },
        ],
        crs="EPSG:25830",
    )

    evals, bands_gdf, benabal_verified, benabal_overlap_m2, benabal_summary = evaluate_drove_roads_and_benabal(
        parcel_geom_25830=parcel,
        rgvp_gdf_25830=rgvp_gdf,
        icv_gdf_25830=icv_gdf,
        search_buffer_m=2000.0,
    )
    # 3 ICV + 1 exclusivo rgvp_2024 = 4 vías pecuarias (Cañada de Benabal deduplicada)
    assert len(evals) == 4
    assert benabal_verified is True
    assert benabal_overlap_m2 > 1500.0
    assert "Benabal" in benabal_summary

    by_name = {e.name: e for e in evals}
    benabal = by_name["Cañada de Benabal"]
    assert benabal.source_layer == "ICV MapServer/9"
    assert benabal.category == "Cañada"
    assert benabal.legal_width_m == 75.0
    assert benabal.half_buffer_applied_m == 37.5
    assert benabal.official_geom_intersects_parcel is False
    assert benabal.legal_band_intersects_parcel is True
    assert benabal.is_canada_de_benabal is True

    cordel = by_name["Cordel del Norte"]
    assert cordel.source_layer == "IEPNB rgvp_2024"
    assert cordel.half_buffer_applied_m == 18.75

    vereda = by_name["Vereda de la Fuente"]
    assert vereda.half_buffer_applied_m == 10.0

    poligonal = by_name["Descansadero Deslindado"]
    assert poligonal.half_buffer_applied_m == 0.0

    required_band_cols = {
        "name",
        "source_layer",
        "category",
        "legal_width_m",
        "half_buffer_applied_m",
        "is_canada_de_benabal",
        "geometry",
    }
    assert required_band_cols.issubset(set(bands_gdf.columns))
    assert str(bands_gdf.crs) == "EPSG:25830"
    assert len(bands_gdf) == 4

    # Escenario 2: Sin "BENABAL" en fuentes oficiales -> verified=False, overlap=0.0, contraste OSM
    icv_no_benabal = gpd.GeoDataFrame(
        [
            {
                "nomb_vp": "Vereda Local",
                "tipo_leyen": "Vereda",
                "geometry": LineString([(698500.0, 4424200.0), (698500.0, 4424300.0)]),
            }
        ],
        crs="EPSG:25830",
    )
    rgvp_empty = gpd.GeoDataFrame(geometry=[], crs="EPSG:25830")
    evals2, bands2, verified2, overlap2, summary2 = evaluate_drove_roads_and_benabal(
        parcel_geom_25830=parcel,
        rgvp_gdf_25830=rgvp_empty,
        icv_gdf_25830=icv_no_benabal,
        search_buffer_m=2000.0,
    )
    assert len(evals2) == 1
    assert verified2 is False
    assert overlap2 == 0.0
    assert "69,07" in summary2 or "69.07" in summary2


# ---------------------------------------------------------------------------
# RF-010 & RF-011: Integración real sobre parcela 12114A002001050000QP (2.000 m)
# ---------------------------------------------------------------------------


@pytest.mark.rf("RF-010")
@pytest.mark.rf("RF-011")
def test_run_state_screening_real_parcel_and_artifacts() -> None:
    """Ejecuta el cruce real estatal + vías pecuarias (2.000 m, EPSG:25830) y valida artefactos y SHA-256."""
    assert PARCEL_GEOJSON.is_file(), f"Falta geometría de parcela Fase 0: {PARCEL_GEOJSON}"
    assert CATALOG_YAML.is_file(), f"Falta catálogo OGC: {CATALOG_YAML}"

    parcel_gdf = gpd.read_file(PARCEL_GEOJSON)
    catalog_cfg: Dict[str, Any] = yaml.safe_load(CATALOG_YAML.read_text(encoding="utf-8"))

    raw_dir = REPO_ROOT / "data" / "raw" / "phase1"
    processed_dir = REPO_ROOT / "data" / "processed"

    result = run_state_screening(
        parcel_gdf_25830=parcel_gdf,
        catalog_cfg=catalog_cfg,
        raw_dir=raw_dir,
        processed_dir=processed_dir,
        force_refresh=False,
    )
    assert isinstance(result, StateScreeningResult)
    assert result.crs == "EPSG:25830"
    assert result.search_buffer_m == 2000.0

    # Verificar cobertura completa de capas RF-010 y RF-011
    assert len(result.sensitivity_indicator_layers) == 2
    assert {l.layer_key for l in result.sensitivity_indicator_layers} == {"ea_excl_ftv", "ea_pond_ftv"}

    assert len(result.biodiversity_and_forest_layers) == 5
    assert {l.layer_key for l in result.biodiversity_and_forest_layers} == {
        "red_natura_2000",
        "enp",
        "ibas",
        "propiedad_montes",
        "mfe25_uso",
    }

    assert len(result.hydrology_layers) == 7
    assert {l.layer_key for l in result.hydrology_layers} == {
        "dph_deslindado",
        "dph_estimado",
        "snczi_zfp",
        "snczi_q10",
        "snczi_q100",
        "snczi_q500",
        "rios_mdt100",
    }

    assert len(result.drove_road_layers) == 2
    assert {l.layer_key for l in result.drove_road_layers} == {"vias_pecuarias", "icv_vias_pecuarias_9"}

    # Verificar muestras WMS MITECO
    assert len(result.miteco_sensitivity.samples) == 5
    assert result.miteco_sensitivity.worst_class_label in (
        set(MITECO_GRAY_INDEX_LABELS.values()) | {"NODATA"}
    )

    # Verificar artefactos brutos en data/raw/phase1/ y SHA-256
    assert len(result.raw_artifacts) == 26
    assert (raw_dir / "icv_vias_pecuarias_rest.json").is_file()
    for art in result.raw_artifacts:
        raw_path = REPO_ROOT / art.raw_file_path
        assert raw_path.is_file(), f"Falta fichero raw: {raw_path}"
        assert compute_sha256(raw_path) == art.sha256

    # Verificar JSON procesado
    state_json_path = processed_dir / "phase1_state_screening.json"
    assert state_json_path.is_file()
    loaded = StateScreeningResult.model_validate_json(state_json_path.read_text(encoding="utf-8"))
    assert loaded.canada_de_benabal_verified == result.canada_de_benabal_verified
    assert loaded.benabal_band_overlap_m2 == result.benabal_band_overlap_m2

    # Verificar GeoJSONs en EPSG:25830 y columnas obligatorias
    state_geojson_path = REPO_ROOT / result.state_layers_geojson_path
    assert state_geojson_path.is_file()
    state_layers_gdf = gpd.read_file(state_geojson_path)
    assert str(state_layers_gdf.crs) == "EPSG:25830"
    required_state_cols = {
        "layer_key",
        "layer_title",
        "source_provider",
        "category",
        "feature_name",
        "restriction_severity",
        "geometry",
    }
    assert required_state_cols.issubset(set(state_layers_gdf.columns))

    bands_geojson_path = REPO_ROOT / result.drove_roads_bands_geojson_path
    assert bands_geojson_path.is_file()
    bands_gdf = gpd.read_file(bands_geojson_path)
    assert str(bands_gdf.crs) == "EPSG:25830"
    required_band_cols = {
        "name",
        "source_layer",
        "category",
        "legal_width_m",
        "half_buffer_applied_m",
        "is_canada_de_benabal",
        "geometry",
    }
    assert required_band_cols.issubset(set(bands_gdf.columns))
