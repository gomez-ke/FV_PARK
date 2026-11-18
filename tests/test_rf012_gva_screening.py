"""Tests TDD (unitarios sin red e integración real) para T1.3: Cruce Autonómico GVA / ICV (RF-012)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, Tuple
from unittest.mock import patch

import geopandas as gpd
import pytest
from shapely.geometry import LineString, Polygon

from fv_dani.regulatory.gva_screening import (
    check_subparcel_b_forestry,
    compute_gva_layer_metrics,
    filter_mfe50_forest_features,
    resolve_municipality_planning,
    run_gva_screening,
)
from fv_dani.regulatory.ogc_clients import compute_sha256
from fv_dani.schemas import (
    CadastralParcelData,
    GateVerdict,
    GvaScreeningResult,
    Phase0Summary,
    RawLayerArtifact,
    RestrictionSeverity,
)


def _sample_parcel_data(with_subparcel_b: bool = True) -> CadastralParcelData:
    subparcels = [
        {
            "subparcel_code": "a",
            "crop_code": "F-",
            "crop_description": "FRUTALES SECANO",
            "productive_intensity": 0,
            "area_m2": 5433.0,
            "area_ha": 0.5433,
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
        cadastral_area_m2=6855.0,
        cadastral_area_ha=0.6855,
        geometric_area_m2=6854.64,
        geometric_area_ha=0.685464,
        area_discrepancy_pct=-0.0053,
        perimeter_m=536.13,
        centroid_epsg25830_x=698050.0,
        centroid_epsg25830_y=4424250.0,
        centroid_epsg4326_lon=-0.68103,
        centroid_epsg4326_lat=39.945692,
        bbox_epsg25830=[698000.0, 4424200.0, 698100.0, 4424300.0],
        subparcels=subparcels,
        raw_ovc_json_path="data/raw/catastro/ovc.json",
        raw_wfs_gml_path="data/raw/catastro/wfs.gml",
        processed_geojson_path="data/processed/parcel.geojson",
    )


def _sample_parcel_gdf() -> gpd.GeoDataFrame:
    # Parcela sintética 100 m x 68.5464 m en EPSG:25830
    poly = Polygon([(698000.0, 4424200.0), (698100.0, 4424200.0), (698100.0, 4424268.5464), (698000.0, 4424268.5464)])
    return gpd.GeoDataFrame(
        [{"cadastral_reference_20": "12114A002001050000QP", "geometry": poly}],
        geometry="geometry",
        crs="EPSG:25830",
    )


# ---------------------------------------------------------------------------
# Tests unitarios deterministas (sin red)
# ---------------------------------------------------------------------------


@pytest.mark.rf("RF-012")
def test_filter_mfe50_forest_features_excludes_agricultural_and_artificial() -> None:
    """El filtro de MFE50 (/41) debe excluir Agrícola/Artificial/Agua y conservar usos forestales."""
    base_poly = Polygon([(0, 0), (10, 0), (10, 10), (0, 10)])
    gdf = gpd.GeoDataFrame(
        [
            {
                "objectid": 1,
                "usos_general": "Agrícola",
                "usos_suelo": "Agrícola",
                "tipo_bosque": None,
                "especie": None,
                "geometry": base_poly,
            },
            {
                "objectid": 2,
                "usos_general": "Artificial",
                "usos_suelo": "Artificial",
                "tipo_bosque": None,
                "especie": None,
                "geometry": base_poly,
            },
            {
                "objectid": 3,
                "usos_general": "Agua",
                "usos_suelo": "Agua",
                "tipo_bosque": None,
                "especie": None,
                "geometry": base_poly,
            },
            {
                "objectid": 4,
                "usos_general": "Arbolado",
                "usos_suelo": "Monte arbolado. Bosque de plantaciones",
                "tipo_bosque": "Coníferas",
                "especie": "Pinares de pino carrasco (Pinus halepensis)",
                "geometry": base_poly,
            },
            {
                "objectid": 5,
                "usos_general": "Desarbolado",
                "usos_suelo": "Monte desarbolado. Matorral",
                "tipo_bosque": None,
                "especie": None,
                "geometry": base_poly,
            },
            {
                "objectid": 6,
                "usos_general": "Arbolado ralo",
                "usos_suelo": "Monte con arbolado ralo. Bosque",
                "tipo_bosque": "Mixto de coníferas y frondosas",
                "especie": "Encinar",
                "geometry": base_poly,
            },
        ],
        geometry="geometry",
        crs="EPSG:25830",
    )

    filtered = filter_mfe50_forest_features(gdf)
    assert str(filtered.crs) == "EPSG:25830"
    assert list(filtered["objectid"]) == [4, 5, 6]


@pytest.mark.rf("RF-012")
def test_check_subparcel_b_forestry_with_official_gva_overlap_no_double_counting() -> None:
    """check_subparcel_b_forestry cuantifica solape GVA sin doble conteo ni aviso de discrepancia."""
    parcel_gdf = _sample_parcel_gdf()
    parcel_geom = parcel_gdf.geometry.iloc[0]
    parcel_data = _sample_parcel_data()

    # TFEPATFOR: x in [698000, 698020], y in [4424200, 4424240] -> 20 * 40 = 800 m²
    tfe_poly = Polygon([(698000, 4424200), (698020, 4424200), (698020, 4424240), (698000, 4424240)])
    # Masas forestales (/49): x in [698010, 698030], y in [4424200, 4424230] -> 20 * 30 = 600 m²
    # (solapa 10 * 30 = 300 m² con TFEPATFOR)
    masas_poly = Polygon([(698010, 4424200), (698030, 4424200), (698030, 4424230), (698010, 4424230)])
    # MFE50 forestal (/41): x in [698000, 698030], y in [4424200, 4424240] -> 30 * 40 = 1200 m²
    mfe_poly = Polygon([(698000, 4424200), (698030, 4424200), (698030, 4424240), (698000, 4424240)])

    empty = gpd.GeoDataFrame(geometry=[], crs="EPSG:25830")
    forest_gdfs = {
        "tfepatfor": gpd.GeoDataFrame([{"categoria": "TFE PATFOR", "geometry": tfe_poly}], crs="EPSG:25830"),
        "ivm_montes": empty,
        "ivr_montes": empty,
        "montes_conselleria": empty,
        "masas_forestales": gpd.GeoDataFrame([{"nom_monte": "Monte Demo", "pino": "SI", "geometry": masas_poly}], crs="EPSG:25830"),
        "mfe50_forest": gpd.GeoDataFrame(
            [
                {
                    "usos_general": "Arbolado",
                    "usos_suelo": "Monte arbolado. Bosque de plantaciones",
                    "tipo_bosque": "Coníferas",
                    "especie": "Pinares de pino carrasco (Pinus halepensis)",
                    "geometry": mfe_poly,
                }
            ],
            crs="EPSG:25830",
        ),
    }

    res = check_subparcel_b_forestry(parcel_geom, parcel_data, forest_gdfs)
    assert res.subparcel_code == "b"
    assert res.cadastral_crop_code == "MM"
    assert res.cadastral_area_m2 == pytest.approx(1402.0)
    assert res.tfepatfor_affected_area_m2 == pytest.approx(800.0, abs=0.05)
    assert res.masas_forestales_affected_area_m2 == pytest.approx(600.0, abs=0.05)
    assert res.mfe50_forest_affected_area_m2 == pytest.approx(1200.0, abs=0.05)
    # La unión geométrica cubre exactamente [698000..698030] x [4424200..4424240] = 1200 m² (no 800+600+1200)
    assert res.union_gva_forest_inside_parcel_m2 == pytest.approx(1200.0, abs=0.05)
    assert res.union_gva_forest_inside_parcel_ha == pytest.approx(0.12, abs=1e-4)
    assert res.scale_discrepancy_warning is False
    assert res.forestry_species_or_type is not None and "Pinus halepensis" in res.forestry_species_or_type
    assert "PATFOR" in res.legal_implication_summary
    assert "3/1993" in res.legal_implication_summary


@pytest.mark.rf("RF-012")
def test_check_subparcel_b_forestry_zero_official_activates_scale_discrepancy_warning() -> None:
    """Si las capas forestales GVA suman 0 m² pese al PINAR MADERABLE catastral, activa scale_discrepancy_warning."""
    parcel_geom = _sample_parcel_gdf().geometry.iloc[0]
    parcel_data = _sample_parcel_data()
    outside_poly = Polygon([(698500, 4424500), (698600, 4424500), (698600, 4424600), (698500, 4424600)])
    empty = gpd.GeoDataFrame(geometry=[], crs="EPSG:25830")
    forest_gdfs = {
        "tfepatfor": empty,
        "ivm_montes": gpd.GeoDataFrame([{"descripcion": "Masas forestales", "geometry": outside_poly}], crs="EPSG:25830"),
        "ivr_montes": empty,
        "montes_conselleria": empty,
        "masas_forestales": empty,
        "mfe50_forest": empty,
    }

    res = check_subparcel_b_forestry(parcel_geom, parcel_data, forest_gdfs)
    assert res.union_gva_forest_inside_parcel_m2 == 0.0
    assert res.union_gva_forest_inside_parcel_ha == 0.0
    assert res.scale_discrepancy_warning is True
    assert "3/1993" in res.legal_implication_summary
    assert "1.402" in res.legal_implication_summary or "1402" in res.legal_implication_summary


@pytest.mark.rf("RF-012")
def test_layer_metrics_tangential_touch_and_overlapping_polys() -> None:
    """Contacto tangencial (area==0) da intersects=False y min_distance_m=0.0; polígonos solapados no superan 100%."""
    parcel_geom = _sample_parcel_gdf().geometry.iloc[0]
    # Polígono tocando únicamente la arista derecha x=698100
    touching_poly = Polygon([(698100, 4424200), (698150, 4424200), (698150, 4424260), (698100, 4424260)])
    gdf_touch = gpd.GeoDataFrame([{"nombre": "Borde", "geometry": touching_poly}], crs="EPSG:25830")

    res_touch = compute_gva_layer_metrics(
        gdf=gdf_touch,
        parcel_geom=parcel_geom,
        layer_key="gva_ivm_enp",
        layer_name="ms:IVM.ENP",
        category="Biodiversidad y Humedales GVA",
        search_buffer_m=2000.0,
        raw_artifact_paths=["data/raw/phase1/gva/wfs_gva_ivm_enp.gml"],
    )
    assert res_touch.intersects is False
    assert res_touch.affected_area_m2 == 0.0
    assert res_touch.min_distance_m == 0.0

    # Dos polígonos idénticos cubriendo toda la parcela en IVM.Montes -> union = 100%, nunca 200%
    gdf_double = gpd.GeoDataFrame(
        [
            {"descripcion": "Masas forestales", "geometry": parcel_geom},
            {"descripcion": "Montes", "geometry": parcel_geom},
        ],
        crs="EPSG:25830",
    )
    res_double = compute_gva_layer_metrics(
        gdf=gdf_double,
        parcel_geom=parcel_geom,
        layer_key="gva_ivm_montes",
        layer_name="ms:IVM.Montes",
        category="Forestal y PATFOR",
        search_buffer_m=2000.0,
        raw_artifact_paths=["data/raw/phase1/gva/wfs_gva_ivm_montes.gml"],
    )
    assert res_double.intersects is True
    assert res_double.affected_pct == pytest.approx(100.0, abs=0.01)
    assert res_double.affected_area_m2 == pytest.approx(parcel_geom.area, abs=0.05)


@pytest.mark.rf("RF-012")
def test_planning_fallback_no_disponible_en_wfs_gva_and_mocked_pipeline(tmp_path: Path) -> None:
    """Si 0702_Planeamiento devuelve 0 polígonos sobre la parcela, reporta NO_DISPONIBLE_EN_WFS_GVA y evita Group Layer /2."""
    parcel_gdf = _sample_parcel_gdf()
    parcel_geom = parcel_gdf.geometry.iloc[0]
    parcel_data = _sample_parcel_data()
    empty = gpd.GeoDataFrame(geometry=[], crs="EPSG:25830")

    clasif_txt, zonif_txt = resolve_municipality_planning(
        clasif_gdf=empty,
        zonif_gdf=empty,
        ivm_plan_gdf=empty,
        ivm_urbano_gdf=empty,
        ivm_agricolas_gdf=empty,
        parcel_geom_25830=parcel_geom,
        parcel_data=parcel_data,
    )
    assert "NO_DISPONIBLE_EN_WFS_GVA" in clasif_txt
    assert "NO_DISPONIBLE_EN_WFS_GVA" in zonif_txt
    assert "Rústico" in clasif_txt

    catalog_cfg = {
        "services": {
            "gva_icv": {
                "wfs_infraestructura_verde": "https://terramapas.icv.gva.es/0701_InfraestructuraVerde",
                "wfs_planeamiento": "https://terramapas.icv.gva.es/0702_Planeamiento",
                "rest_forestal": "https://carto.icv.gva.es/arcgis/rest/services/tm_medio_ambiente/forestal/MapServer",
                "rest_ordenacion_territorial": "https://carto.icv.gva.es/arcgis/rest/services/tm_infraestructuras/ordenacion_territorial/MapServer",
                "layers_plan_wfs": {
                    "clasificacion": "ms:Planeamiento.Clasificacion",
                    "zonificacion": "ms:Planeamiento.Zonificacion",
                },
                "layers_iv_wfs": {
                    "montes": "ms:IVM.Montes",
                    "montes_catalogados": "ms:IVR.Montes",
                    "patfor_estrategico": "ms:IVR.TFEPATFOR",
                    "agricolas": "ms:IVM.Agricolas",
                    "urbano": "ms:IVM.Urbano",
                    "planeamiento": "ms:IVM.Planeamiento",
                    "rn2000": "ms:IVM.RN2000",
                    "enp": "ms:IVM.ENP",
                    "inundacion": "ms:IVR.Inundacion",
                    "humedales": "ms:IVM.Humedales",
                    "paisaje": "ms:IVM.PaisajePol",
                    "cultural": "ms:IVM.CulturalPol",
                    "bic_entornos": "ms:IVR.Cultura.BIC.Entornos",
                    "conectores": "ms:IVM.ConectoresPol",
                    "corredores": "ms:IVR.CorredoresTerritoriales",
                },
                "layers_rest_forestal": {
                    "masas_forestales_id": 49,
                    "montes_conselleria_id": 25,
                    "mfe50_id": 41,
                },
                "layers_rest_ot": {
                    "patricova_peligrosidad_1_id": 4,
                    "patricova_peligrosidad_2_id": 5,
                    "patricova_peligrosidad_3_id": 6,
                    "patricova_peligrosidad_4_id": 7,
                    "patricova_peligrosidad_5_id": 8,
                    "patricova_peligrosidad_6_id": 9,
                    "patricova_geomorfologica_id": 10,
                    "patricova_cauces_id": 3,
                },
            }
        }
    }

    called_rest_endpoints: list[Tuple[str, int]] = []

    def _fake_wfs_gml(
        wfs_url: str,
        type_name: str,
        bbox_25830: Any,
        output_path: Path,
        layer_key: str,
        **kwargs: Any,
    ) -> Tuple[gpd.GeoDataFrame, RawLayerArtifact]:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_bytes(b"<FeatureCollection/>")
        gdf = gpd.GeoDataFrame(geometry=[], crs="EPSG:25830")
        if type_name == "ms:IVM.RN2000":
            near_poly = Polygon([(698110, 4424200), (698200, 4424200), (698200, 4424260), (698110, 4424260)])
            gdf = gpd.GeoDataFrame([{"descripcion": "LIC", "infoadicio": "Alt Palància", "geometry": near_poly}], crs="EPSG:25830")
        art = RawLayerArtifact(
            layer_key=layer_key,
            layer_name=type_name,
            source_agency="GVA_ICV",
            service_type="WFS_GML",
            endpoint_url=wfs_url,
            raw_file_path=output_path.as_posix(),
            sha256=compute_sha256(output_path),
            downloaded_at_utc="2026-11-18T12:00:00+00:00",
            http_status=200,
            feature_count=len(gdf),
        )
        return gdf, art

    def _fake_arcgis_rest(
        service_url: str,
        layer_id: int,
        bbox_25830: Any,
        output_path: Path,
        layer_key: str = "",
        layer_name: str = "",
        **kwargs: Any,
    ) -> Tuple[Dict[str, Any], RawLayerArtifact]:
        called_rest_endpoints.append((service_url, layer_id))
        output_path.parent.mkdir(parents=True, exist_ok=True)
        payload: Dict[str, Any] = {"spatialReference": {"wkid": 25830}, "features": []}
        if "forestal" in service_url and layer_id == 41:
            # 1 polígono Agrícola (debe filtrarse) + 1 línea en /3
            payload["features"] = [
                {
                    "attributes": {"objectid": 1, "usos_general": "Agrícola", "usos_suelo": "Agrícola"},
                    "geometry": {"rings": [[[698000, 4424200], [698100, 4424200], [698100, 4424260], [698000, 4424260], [698000, 4424200]]]},
                }
            ]
        elif "ordenacion_territorial" in service_url and layer_id == 3:
            payload["features"] = [
                {
                    "attributes": {"objectid": 10, "hyperlink": "http://example.com"},
                    "geometry": {"paths": [[[698200, 4424200], [698300, 4424250]]]},
                }
            ]
        output_path.write_text(json.dumps(payload), encoding="utf-8")
        art = RawLayerArtifact(
            layer_key=layer_key,
            layer_name=layer_name or str(layer_id),
            source_agency="GVA_ICV",
            service_type="ARCGIS_REST",
            endpoint_url=f"{service_url}/{layer_id}/query",
            raw_file_path=output_path.as_posix(),
            sha256=compute_sha256(output_path),
            downloaded_at_utc="2026-11-18T12:00:00+00:00",
            http_status=200,
            feature_count=len(payload["features"]),
        )
        return payload, art

    raw_dir = tmp_path / "data" / "raw" / "phase1"
    processed_dir = tmp_path / "data" / "processed"

    with (
        patch("fv_dani.regulatory.gva_screening.fetch_wfs_gml_layer", side_effect=_fake_wfs_gml),
        patch("fv_dani.regulatory.gva_screening.fetch_arcgis_rest_layer", side_effect=_fake_arcgis_rest),
    ):
        result = run_gva_screening(
            parcel_gdf_25830=parcel_gdf,
            parcel_data=parcel_data,
            catalog_cfg=catalog_cfg,
            raw_dir=raw_dir,
            processed_dir=processed_dir,
            force_refresh=True,
        )

    assert isinstance(result, GvaScreeningResult)
    assert "NO_DISPONIBLE_EN_WFS_GVA" in result.municipality_planning_classification
    assert "NO_DISPONIBLE_EN_WFS_GVA" in result.municipality_planning_zonification
    assert not any("ordenacion_territorial" in url and lid == 2 for url, lid in called_rest_endpoints)  # Prohibido Group Layer /2
    assert not any("forestal" in url and lid == 9 for url, lid in called_rest_endpoints)  # Vías pecuarias /9 pertenece a T1.2
    assert result.subparcel_b_forestry_check.scale_discrepancy_warning is True
    # El único polígono en MFE50 era Agrícola, por lo que tras filtrarse queda 0 forestal
    mfe50_layer = next(x for x in result.forest_and_green_infra_layers if x.layer_key == "gva_forestal_mfe50_41")
    assert mfe50_layer.features_in_buffer_count == 0
    assert mfe50_layer.intersects is False
    # IVM.RN2000 estaba a 10 m (<= 500 m) -> CONDICIONADO
    rn_layer = next(x for x in result.biodiversity_flood_and_wetlands_layers if x.layer_key == "gva_ivm_rn2000")
    assert rn_layer.min_distance_m == pytest.approx(10.0, abs=0.05)
    assert rn_layer.verdict == GateVerdict.CONDICIONADO


# ---------------------------------------------------------------------------
# Test de integración real (2.000 m, EPSG:25830) sobre 12114A002001050000QP
# ---------------------------------------------------------------------------


@pytest.mark.rf("RF-012")
def test_run_gva_screening_real_parcel_integration() -> None:
    """Ejecuta y valida el cruce autonómico GVA/ICV real (2.000 m, EPSG:25830) para la parcela Torás."""
    import yaml

    repo_root = Path(__file__).resolve().parents[1]
    phase0_path = repo_root / "data" / "processed" / "phase0_summary.json"
    parcel_geojson_path = repo_root / "data" / "processed" / "parcel_12114A002001050000QP_epsg25830.geojson"
    catalog_path = repo_root / "config" / "wfs_wms_catalog.yaml"

    phase0 = Phase0Summary.model_validate_json(phase0_path.read_text(encoding="utf-8"))
    parcel_gdf = gpd.read_file(parcel_geojson_path)
    catalog_cfg = yaml.safe_load(catalog_path.read_text(encoding="utf-8"))

    result = run_gva_screening(
        parcel_gdf_25830=parcel_gdf,
        parcel_data=phase0.parcel,
        catalog_cfg=catalog_cfg,
        raw_dir=repo_root / "data" / "raw" / "phase1",
        processed_dir=repo_root / "data" / "processed",
        force_refresh=False,
    )

    assert isinstance(result, GvaScreeningResult)
    assert result.crs == "EPSG:25830"
    assert result.search_buffer_m == 2000.0
    assert len(result.planning_layers) == 5
    assert len(result.forest_and_green_infra_layers) == 6
    assert len(result.biodiversity_flood_and_wetlands_layers) == 12
    assert len(result.heritage_and_landscape_layers) == 5
    assert len(result.raw_artifacts) == 28

    # Verificar que no se consultó ni guardó Group Layer /2 ni Vías Pecuarias /9
    for art in result.raw_artifacts:
        assert "ordenacion_territorial/MapServer/2/query" not in art.endpoint_url
        assert "forestal/MapServer/9/query" not in art.endpoint_url
        raw_file = repo_root / art.raw_file_path
        assert raw_file.is_file(), f"Falta archivo bruto {art.raw_file_path}"
        assert compute_sha256(raw_file) == art.sha256

    # Verificar persistencia JSON y validación estricta Pydantic
    out_json = repo_root / "data" / "processed" / "phase1_gva_screening.json"
    assert out_json.is_file()
    loaded = GvaScreeningResult.model_validate_json(out_json.read_text(encoding="utf-8"))
    assert loaded.subparcel_b_forestry_check.cadastral_area_m2 == pytest.approx(1402.0)
    assert loaded.subparcel_b_forestry_check.union_gva_forest_inside_parcel_m2 > 0.0
    assert loaded.subparcel_b_forestry_check.mfe50_forest_affected_area_m2 > 1000.0

    # Verificar GeoJSON procesado con columnas obligatorias en EPSG:25830
    out_geojson = repo_root / "data" / "processed" / "phase1_gva_layers_epsg25830.geojson"
    assert out_geojson.is_file()
    assert result.gva_layers_geojson_path == "data/processed/phase1_gva_layers_epsg25830.geojson"
    gva_gdf = gpd.read_file(out_geojson)
    assert str(gva_gdf.crs) == "EPSG:25830"
    expected_cols = {
        "layer_key",
        "layer_title",
        "source_provider",
        "category",
        "feature_name",
        "restriction_severity",
        "geometry",
    }
    assert expected_cols.issubset(set(gva_gdf.columns))

    # Asegurar que ninguna capa supera el 100% de la parcela
    all_layers = (
        loaded.planning_layers
        + loaded.forest_and_green_infra_layers
        + loaded.biodiversity_flood_and_wetlands_layers
        + loaded.heritage_and_landscape_layers
    )
    for layer in all_layers:
        assert 0.0 <= layer.affected_pct <= 100.0
