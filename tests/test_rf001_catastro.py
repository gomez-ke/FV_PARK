"""Tests TDD para RF-001: Caracterización Catastral Oficial (OVC + WFS INSPIRE)."""

from pathlib import Path
import geopandas as gpd
import pytest
from shapely.geometry import Polygon

from fv_dani.gis.catastro import (
    build_cadastral_parcel_data,
    fetch_inspire_parcel_gml,
    fetch_ovc_alphanumeric,
    parse_inspire_gml_to_polygon_25830,
    parse_ovc_dnprc_payload,
)
from fv_dani.schemas import CadastralParcelData


REPO_ROOT = Path(__file__).resolve().parent.parent
RC20 = "12114A002001050000QP"
RC14 = "12114A00200105"


@pytest.mark.rf("RF-001")
def test_rf001_parse_inspire_gml_with_interior_ring(tmp_path: Path) -> None:
    """Verifica el caso límite de parseo de un polígono GML INSPIRE con anillo interior (hueco)."""
    sample_gml = """<?xml version="1.0" encoding="UTF-8"?>
<wfs:FeatureCollection xmlns:wfs="http://www.opengis.net/wfs/2.0"
                       xmlns:cp="http://inspire.ec.europa.eu/schemas/cp/4.0"
                       xmlns:gml="http://www.opengis.net/gml/3.2">
  <wfs:member>
    <cp:CadastralParcel gml:id="ES.SDGC.CP.TEST">
      <cp:geometry>
        <gml:MultiSurface gml:id="MS_1" srsName="urn:ogc:def:crs:EPSG::25830">
          <gml:surfaceMember>
            <gml:Surface gml:id="S_1" srsName="urn:ogc:def:crs:EPSG::25830">
              <gml:patches>
                <gml:PolygonPatch>
                  <gml:exterior>
                    <gml:LinearRing>
                      <gml:posList srsDimension="2">
                        750000 4450000 750100 4450000 750100 4450100 750000 4450100 750000 4450000
                      </gml:posList>
                    </gml:LinearRing>
                  </gml:exterior>
                  <gml:interior>
                    <gml:LinearRing>
                      <gml:posList srsDimension="2">
                        750020 4450020 750040 4450020 750040 4450040 750020 4450040 750020 4450020
                      </gml:posList>
                    </gml:LinearRing>
                  </gml:interior>
                </gml:PolygonPatch>
              </gml:patches>
            </gml:Surface>
          </gml:surfaceMember>
        </gml:MultiSurface>
      </cp:geometry>
    </cp:CadastralParcel>
  </wfs:member>
</wfs:FeatureCollection>
"""
    gml_file = tmp_path / "sample_with_hole.gml"
    gml_file.write_text(sample_gml, encoding="utf-8")

    geom = parse_inspire_gml_to_polygon_25830(gml_file)
    assert isinstance(geom, Polygon)
    assert geom.is_valid
    assert len(geom.interiors) == 1
    # Exterior 100x100 = 10000 m2 minus interior 20x20 = 400 m2 -> 9600 m2
    assert pytest.approx(geom.area, rel=1e-6) == 9600.0


@pytest.mark.rf("RF-001")
def test_rf001_real_catastro_ovc_and_wfs_characterization() -> None:
    """Verifica la descarga real, persistencia y caracterización completa de 12114A002001050000QP."""
    raw_dir = REPO_ROOT / "data" / "raw" / "catastro"
    ovc_payload = fetch_ovc_alphanumeric(RC20, raw_dir)
    assert isinstance(ovc_payload, dict)

    parsed_ovc = parse_ovc_dnprc_payload(ovc_payload, RC20)
    assert parsed_ovc["cadastral_reference_20"] == RC20
    assert parsed_ovc["cadastral_reference_14"] == RC14
    assert len(parsed_ovc["subparcels"]) >= 1
    assert parsed_ovc["cadastral_area_m2"] > 0

    gml_path = fetch_inspire_parcel_gml(RC14, raw_dir)
    assert gml_path.is_file()
    assert gml_path.stat().st_size > 100

    parcel_data, gdf = build_cadastral_parcel_data(RC20, REPO_ROOT)
    assert isinstance(parcel_data, CadastralParcelData)
    assert isinstance(gdf, gpd.GeoDataFrame)

    # Verificar existencia de artefactos en disco
    raw_json_file = REPO_ROOT / parcel_data.raw_ovc_json_path
    raw_gml_file = REPO_ROOT / parcel_data.raw_wfs_gml_path
    processed_geojson_file = REPO_ROOT / parcel_data.processed_geojson_path

    assert raw_json_file.is_file()
    assert raw_gml_file.is_file()
    assert processed_geojson_file.is_file()

    # Verificar CRS y validez geométrica en EPSG:25830
    reloaded_gdf = gpd.read_file(processed_geojson_file)
    assert reloaded_gdf.crs is not None
    assert reloaded_gdf.crs.to_epsg() == 25830
    geom = reloaded_gdf.geometry.iloc[0]
    assert geom.is_valid
    assert not geom.is_empty
    assert geom.area > 0

    # Verificar coherencia de métricas calculadas
    assert pytest.approx(parcel_data.geometric_area_m2, rel=1e-4) == geom.area
    assert pytest.approx(parcel_data.geometric_area_ha, rel=1e-4) == geom.area / 10000.0
    assert pytest.approx(parcel_data.cadastral_area_ha, rel=1e-4) == parcel_data.cadastral_area_m2 / 10000.0
    expected_discrepancy = (
        (parcel_data.geometric_area_m2 - parcel_data.cadastral_area_m2)
        / parcel_data.cadastral_area_m2
        * 100.0
    )
    assert pytest.approx(parcel_data.area_discrepancy_pct, abs=0.05) == expected_discrepancy
    assert parcel_data.province_code == "12"
    assert parcel_data.province_name == "CASTELLÓN"
    assert parcel_data.autonomous_community == "Comunitat Valenciana"
    assert parcel_data.municipality_name == "TORAS"
    assert parcel_data.municipality_ine_code == "12114"
    assert parcel_data.polygon_number == "002"
    assert parcel_data.parcel_number == "00105"
    assert parcel_data.paraje_name == "LLANO"
    assert parcel_data.land_class == "Rústico"
    assert parcel_data.main_use == "Agrario"
    assert parcel_data.cadastral_area_m2 == 6855.0
    assert pytest.approx(parcel_data.geometric_area_m2, abs=1.0) == 6854.64
    assert len(parcel_data.subparcels) == 2
    assert parcel_data.subparcels[0].subparcel_code == "a"
    assert parcel_data.subparcels[0].crop_code == "F-"
    assert parcel_data.subparcels[0].area_m2 == 5433.0
    assert parcel_data.subparcels[1].subparcel_code == "b"
    assert parcel_data.subparcels[1].crop_code == "MM"
    assert parcel_data.subparcels[1].area_m2 == 1402.0
