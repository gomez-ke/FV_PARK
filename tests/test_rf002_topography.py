"""Tests TDD para RF-002: Modelo Digital del Terreno (MDT IGN) y Análisis Topográfico en EPSG:25830."""

from pathlib import Path
import geopandas as gpd
import numpy as np
import pytest
import rasterio

from fv_dani.gis.topography import (
    analyze_parcel_topography,
    compute_dominant_aspect,
    compute_slope_and_aspect_arrays,
    download_ign_mdt_wcs,
)
from fv_dani.schemas import TopographyMetrics


REPO_ROOT = Path(__file__).resolve().parent.parent
RC14 = "12114A00200105"
PARCEL_GEOJSON = REPO_ROOT / "data" / "processed" / "parcel_12114A002001050000QP_epsg25830.geojson"
RAW_MDT_TIF = REPO_ROOT / "data" / "raw" / "ign" / f"mdt_{RC14}_epsg25830.tif"


@pytest.mark.rf("RF-002")
def test_rf002_compute_slope_and_aspect_synthetic_ramps() -> None:
    """Verifica la exactitud matemática de compute_slope_and_aspect_arrays en rampas sintéticas."""
    res_x = 5.0
    res_y = 5.0
    rows, cols = 20, 20
    ii, jj = np.meshgrid(np.arange(rows, dtype=float), np.arange(cols, dtype=float), indexing="ij")

    # 1. Rampa inclinada un 10% hacia el Sur (la cota disminuye al aumentar la fila i hacia el Sur)
    z_south = 500.0 - 0.10 * (ii * res_y)
    slope_pct, slope_deg, aspect_deg = compute_slope_and_aspect_arrays(z_south, res_x=res_x, res_y=res_y)
    assert np.allclose(slope_pct, 10.0, atol=1e-4)
    assert np.allclose(slope_deg, np.degrees(np.arctan(0.10)), atol=1e-4)
    assert np.allclose(aspect_deg, 180.0, atol=1e-4)

    # 2. Rampa inclinada un 15% hacia el Este (la cota disminuye al aumentar la columna j hacia el Este)
    z_east = 500.0 - 0.15 * (jj * res_x)
    slope_pct_e, _, aspect_deg_e = compute_slope_and_aspect_arrays(z_east, res_x=res_x, res_y=res_y)
    assert np.allclose(slope_pct_e, 15.0, atol=1e-4)
    assert np.allclose(aspect_deg_e, 90.0, atol=1e-4)

    # 3. Rampa inclinada un 20% hacia el Oeste (la cota aumenta hacia el Este -> cae hacia el Oeste)
    z_west = 500.0 + 0.20 * (jj * res_x)
    slope_pct_w, _, aspect_deg_w = compute_slope_and_aspect_arrays(z_west, res_x=res_x, res_y=res_y)
    assert np.allclose(slope_pct_w, 20.0, atol=1e-4)
    assert np.allclose(aspect_deg_w, 270.0, atol=1e-4)

    # 4. Rampa inclinada un 12% hacia el Norte (la cota aumenta hacia el Sur -> cae hacia el Norte)
    z_north = 500.0 + 0.12 * (ii * res_y)
    slope_pct_n, _, aspect_deg_n = compute_slope_and_aspect_arrays(z_north, res_x=res_x, res_y=res_y)
    assert np.allclose(slope_pct_n, 12.0, atol=1e-4)
    # 0 o 360 grados equivalen a Norte
    assert np.allclose(np.mod(aspect_deg_n, 360.0), 0.0, atol=1e-4)


@pytest.mark.rf("RF-002")
def test_rf002_circular_aspect_and_flat_pixel_exclusion() -> None:
    """Verifica media circular en torno al Norte (355° y 5°) y exclusión de píxeles planos."""
    # Dos píxeles orientados casi al Norte (355° y 5°) y dos píxeles planos (pendiente 0%)
    aspects = np.array([355.0, 5.0, 180.0, 90.0], dtype=float)
    slopes_pct = np.array([10.0, 10.0, 0.0, 0.0], dtype=float)

    dom_deg, dom_cardinal = compute_dominant_aspect(aspects, slopes_pct)
    # El promedio circular entre 355° y 5° debe ser 0° (o 360°), nunca 180°
    assert dom_deg == pytest.approx(0.0, abs=1e-3) or dom_deg == pytest.approx(360.0, abs=1e-3)
    assert dom_cardinal == "N"


@pytest.mark.rf("RF-002")
def test_rf002_small_parcel_all_touched_fallback_and_nodata(tmp_path: Path) -> None:
    """Verifica el caso límite de parcela pequeña (<10 centros de píxel) y filtrado de NoData."""
    from rasterio.transform import from_origin
    from shapely.geometry import box

    tif_file = tmp_path / "synthetic_mdt.tif"
    transform = from_origin(698000.0, 4424300.0, 5.0, 5.0)
    ii, _ = np.meshgrid(np.arange(20, dtype=np.float32), np.arange(20, dtype=np.float32), indexing="ij")
    # Rampa 8% hacia el Sur con una esquina NoData (-9999.0)
    data = (900.0 - 0.08 * (ii * 5.0)).astype(np.float32)
    data[0, 0] = -9999.0

    with rasterio.open(
        tif_file,
        "w",
        driver="GTiff",
        height=20,
        width=20,
        count=1,
        dtype="float32",
        crs="EPSG:25830",
        transform=transform,
        nodata=-9999.0,
    ) as dst:
        dst.write(data, 1)

    # Polígono muy pequeño (6m x 6m = 36 m2) que contiene <10 centros de píxel de 5m
    tiny_poly = box(698020.0, 4424250.0, 698026.0, 4424256.0)
    tiny_gdf = gpd.GeoDataFrame({"id": [1]}, geometry=[tiny_poly], crs="EPSG:25830")

    metrics = analyze_parcel_topography(tiny_gdf, tif_file)
    assert metrics.pixel_count_inside_parcel >= 4
    assert metrics.slope_mean_pct == pytest.approx(8.0, abs=0.05)
    assert metrics.dominant_aspect_deg == pytest.approx(180.0, abs=0.1)
    assert metrics.dominant_aspect_cardinal == "S"



@pytest.mark.rf("RF-002")
def test_rf002_real_ign_mdt_wcs_and_parcel_topography() -> None:
    """Verifica la descarga real del MDT IGN vía WCS INSPIRE y las métricas topográficas en EPSG:25830."""
    assert PARCEL_GEOJSON.is_file(), f"Falta el GeoJSON de la parcela en {PARCEL_GEOJSON}"
    parcel_gdf = gpd.read_file(PARCEL_GEOJSON)
    assert parcel_gdf.crs is not None
    assert parcel_gdf.crs.to_epsg() == 25830

    bbox = tuple(float(v) for v in parcel_gdf.total_bounds)
    tif_path = download_ign_mdt_wcs(bbox_25830=bbox, output_tif=RAW_MDT_TIF, buffer_m=250.0)
    assert tif_path.is_file()
    assert tif_path.stat().st_size > 500

    with rasterio.open(tif_path) as src:
        assert src.crs is not None
        assert src.crs.to_epsg() == 25830
        res_x, res_y = src.res
        assert res_x > 0 and res_y > 0
        # Verificar que el recorte cubre el bbox de la parcela con margen de al menos ~245 m
        assert src.bounds.left <= bbox[0] - 245.0
        assert src.bounds.bottom <= bbox[1] - 245.0
        assert src.bounds.right >= bbox[2] + 245.0
        assert src.bounds.top >= bbox[3] + 245.0

    metrics = analyze_parcel_topography(parcel_gdf_25830=parcel_gdf, mdt_tif_path=tif_path)
    assert isinstance(metrics, TopographyMetrics)
    assert metrics.crs == "EPSG:25830"
    assert metrics.pixel_count_inside_parcel > 0
    assert metrics.mdt_resolution_m > 0.0

    # Cotas dentro de rangos físicos terrestres válidos en la Península Ibérica (0 m <= cota <= 3500 m)
    assert 0.0 <= metrics.elevation_min_m <= metrics.elevation_mean_m <= metrics.elevation_max_m <= 3500.0
    assert metrics.elevation_range_m == pytest.approx(
        metrics.elevation_max_m - metrics.elevation_min_m, abs=0.05
    )

    # Estadísticas de pendiente coherentes
    assert 0.0 <= metrics.slope_mean_pct <= metrics.slope_max_pct
    assert 0.0 <= metrics.slope_median_pct <= metrics.slope_p90_pct <= metrics.slope_max_pct
    assert 0.0 <= metrics.slope_mean_deg <= 90.0

    # Suma de las 4 bandas de pendiente == 100.0% +- 0.1%
    band_sum = (
        metrics.area_pct_slope_lt_12
        + metrics.area_pct_slope_12_to_15
        + metrics.area_pct_slope_15_to_20
        + metrics.area_pct_slope_gt_20
    )
    assert band_sum == pytest.approx(100.0, abs=0.1)

    # Superficie útil con pendiente <= 20% coherente con el área geométrica de la parcela
    parcel_area_ha = float(parcel_gdf.geometry.iloc[0].area) / 10000.0
    expected_usable_ha = parcel_area_ha * (100.0 - metrics.area_pct_slope_gt_20) / 100.0
    assert metrics.usable_area_slope_le_20_ha == pytest.approx(expected_usable_ha, abs=0.01)

    # Orientación dominante en grados (0-360) y sector cardinal válido
    assert 0.0 <= metrics.dominant_aspect_deg <= 360.0
    assert metrics.dominant_aspect_cardinal in {"N", "NE", "E", "SE", "S", "SW", "W", "NW"}
    assert (REPO_ROOT / metrics.raw_mdt_tif_path).is_file()
