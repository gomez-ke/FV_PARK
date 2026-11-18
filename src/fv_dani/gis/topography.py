"""Descarga de MDT oficial del IGN (WCS INSPIRE) y análisis topográfico en EPSG:25830 (RF-002)."""

from __future__ import annotations

from pathlib import Path
import time
import geopandas as gpd
import numpy as np
import rasterio
from rasterio.io import MemoryFile
from rasterio.mask import mask as rasterio_mask
import requests

from fv_dani.schemas import TopographyMetrics


IGN_WCS_MDT_URL = "https://servicios.idee.es/wcs-inspire/mdt"
IGN_WCS_COVERAGE_ID = "Elevacion25830_5"

CARDINAL_SECTORS = ("N", "NE", "E", "SE", "S", "SW", "W", "NW")


def aspect_deg_to_cardinal(aspect_deg: float) -> str:
    """Convierte un acimut en grados (0-360°, sentido horario desde el Norte) en rumbo cardinal (8 sectores)."""
    normalized = float(aspect_deg) % 360.0
    idx = int(((normalized + 22.5) % 360.0) // 45.0)
    return CARDINAL_SECTORS[idx]


def compute_slope_and_aspect_arrays(
    elevation: np.ndarray,
    res_x: float,
    res_y: float,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Calcula matrices de pendiente (% y grados) y orientación (aspect 0-360°) a partir del MDT en EPSG:25830.

    En un ráster Norte-arriba en EPSG:25830:
    - El eje de filas (eje 0) avanza de Norte a Sur con paso `res_y` (m).
    - El eje de columnas (eje 1) avanza de Oeste a Este con paso `res_x` (m).
    """
    if res_x <= 0 or res_y <= 0:
        raise ValueError(f"Las resoluciones espaciales deben ser positivas: res_x={res_x}, res_y={res_y}")

    elev = np.asarray(elevation, dtype=np.float64)
    if elev.ndim != 2:
        raise ValueError(f"La matriz de elevación debe ser 2D, recibido shape={elev.shape}")

    # dz_drow: cambio de cota hacia el Sur (m/m); dz_dcol: cambio de cota hacia el Este (m/m)
    dz_drow, dz_dcol = np.gradient(elev, float(res_y), float(res_x))

    grad_mag = np.hypot(dz_dcol, dz_drow)
    slope_pct = 100.0 * grad_mag
    slope_deg = np.degrees(np.arctan(grad_mag))

    # Vector de máxima pendiente descendente (downhill):
    # Componente Este = -dz_dcol; Componente Norte = -(-dz_drow) = +dz_drow
    down_east = -dz_dcol
    down_north = dz_drow

    aspect_rad = np.arctan2(down_east, down_north)
    aspect_deg = np.mod(np.degrees(aspect_rad) + 360.0, 360.0)

    # Píxeles completamente planos (gradiente nulo) tienen orientación indeterminada
    flat_mask = grad_mag <= 1e-9
    if np.any(flat_mask):
        aspect_deg = np.where(flat_mask, np.nan, aspect_deg)

    return slope_pct, slope_deg, aspect_deg


def compute_dominant_aspect(
    aspect_deg_array: np.ndarray,
    slope_pct_array: np.ndarray,
    min_slope_pct: float = 0.1,
) -> tuple[float, str]:
    """Calcula la orientación dominante mediante media circular trigonométrica excluyendo píxeles planos."""
    aspects = np.asarray(aspect_deg_array, dtype=np.float64).ravel()
    slopes = np.asarray(slope_pct_array, dtype=np.float64).ravel()

    valid_mask = np.isfinite(aspects) & np.isfinite(slopes) & (slopes > min_slope_pct)
    if not np.any(valid_mask):
        valid_mask = np.isfinite(aspects) & np.isfinite(slopes) & (slopes > 0.0)
    if not np.any(valid_mask):
        return 180.0, "S"

    valid_aspects_rad = np.radians(aspects[valid_mask])
    # Media circular sobre los píxeles con pendiente significativa (> min_slope_pct)
    mean_sin = float(np.mean(np.sin(valid_aspects_rad)))
    mean_cos = float(np.mean(np.cos(valid_aspects_rad)))

    if np.hypot(mean_sin, mean_cos) <= 1e-9:
        return 180.0, "S"

    dom_deg = float((np.degrees(np.arctan2(mean_sin, mean_cos)) + 360.0) % 360.0)
    if np.isclose(dom_deg, 360.0, atol=1e-6):
        dom_deg = 0.0
    return round(dom_deg, 2), aspect_deg_to_cardinal(dom_deg)


def download_ign_mdt_wcs(
    bbox_25830: tuple[float, float, float, float],
    output_tif: Path,
    buffer_m: float = 250.0,
    force_refresh: bool = False,
) -> Path:
    """Descarga un recorte GeoTIFF del MDT05 oficial del IGN vía WCS INSPIRE en EPSG:25830."""
    output_tif = Path(output_tif)
    output_tif.parent.mkdir(parents=True, exist_ok=True)

    if output_tif.is_file() and output_tif.stat().st_size > 500 and not force_refresh:
        try:
            with rasterio.open(output_tif) as src:
                if (
                    src.crs
                    and src.crs.to_epsg() == 25830
                    and src.width > 5
                    and src.height > 5
                    and src.dtypes[0] in ("float32", "float64")
                ):
                    return output_tif
        except Exception:
            pass

    xmin, ymin, xmax, ymax = (float(v) for v in bbox_25830)
    # Redondear a múltiplos de 5 m para alinear con la malla MDT05
    b_xmin = float(np.floor((xmin - buffer_m) / 5.0) * 5.0)
    b_ymin = float(np.floor((ymin - buffer_m) / 5.0) * 5.0)
    b_xmax = float(np.ceil((xmax + buffer_m) / 5.0) * 5.0)
    b_ymax = float(np.ceil((ymax + buffer_m) / 5.0) * 5.0)

    width_px = max(10, int(round((b_xmax - b_xmin) / 5.0)))
    height_px = max(10, int(round((b_ymax - b_ymin) / 5.0)))

    # Priorizar application/asc y ArcGrid en WCS IGN para preservar precisión float32 sub-métrica
    # (el formato image/tiff de MapServer IGN trunca a GEOTIFFINT16).
    candidate_requests = [
        (
            "asc",
            {
                "service": "WCS",
                "version": "2.0.1",
                "request": "GetCoverage",
                "coverageId": IGN_WCS_COVERAGE_ID,
                "format": "application/asc",
                "subset": [f"x({b_xmin},{b_xmax})", f"y({b_ymin},{b_ymax})"],
            },
        ),
        (
            "asc",
            {
                "service": "WCS",
                "version": "1.0.0",
                "request": "GetCoverage",
                "coverage": IGN_WCS_COVERAGE_ID,
                "CRS": "EPSG:25830",
                "RESPONSE_CRS": "EPSG:25830",
                "BBOX": f"{b_xmin},{b_ymin},{b_xmax},{b_ymax}",
                "RESX": "5",
                "RESY": "5",
                "FORMAT": "ArcGrid",
            },
        ),
        (
            "tiff",
            {
                "service": "WCS",
                "version": "2.0.1",
                "request": "GetCoverage",
                "coverageId": IGN_WCS_COVERAGE_ID,
                "format": "image/tiff",
                "subset": [f"X({b_xmin},{b_xmax})", f"Y({b_ymin},{b_ymax})"],
            },
        ),
    ]

    last_error: Exception | None = None
    headers = {"User-Agent": "FV_DANI-SDD-Harness/0.1 (Python requests)"}

    for kind, params in candidate_requests:
        for attempt in range(2):
            try:
                resp = requests.get(IGN_WCS_MDT_URL, params=params, headers=headers, timeout=45)
                if resp.status_code != 200 or len(resp.content) < 500:
                    last_error = RuntimeError(
                        f"Respuesta WCS HTTP {resp.status_code} ({len(resp.content)} bytes): "
                        f"{resp.text[:250]}"
                    )
                    continue

                if kind == "asc":
                    text_body = resp.text
                    idx = text_body.find("ncols")
                    if idx < 0:
                        raise ValueError("No se encontró cabecera AAIGrid ('ncols') en respuesta WCS.")
                    asc_clean = text_body[idx:].split("--wcs")[0].encode("utf-8")
                    mem_kwargs = {"ext": ".asc"}
                    raw_bytes = asc_clean
                else:
                    mem_kwargs = {}
                    raw_bytes = resp.content

                with MemoryFile(raw_bytes, **mem_kwargs) as memfile:
                    with memfile.open() as dataset:
                        if dataset.count < 1 or dataset.width < 2 or dataset.height < 2:
                            raise ValueError("Cobertura WCS descargada inválida o vacía.")
                        data = dataset.read(1).astype(np.float32)
                        profile = {
                            "driver": "GTiff",
                            "dtype": "float32",
                            "nodata": -9999.0,
                            "width": dataset.width,
                            "height": dataset.height,
                            "count": 1,
                            "crs": "EPSG:25830",
                            "transform": dataset.transform,
                        }

                with rasterio.open(output_tif, "w", **profile) as dst:
                    dst.write(data, 1)

                return output_tif
            except Exception as exc:
                last_error = exc
                time.sleep(1.0 * (attempt + 1))

    raise RuntimeError(f"No se pudo descargar el MDT del WCS IGN ({IGN_WCS_MDT_URL}): {last_error}")


def analyze_parcel_topography(
    parcel_gdf_25830: gpd.GeoDataFrame,
    mdt_tif_path: Path,
) -> TopographyMetrics:
    """Analiza el relieve de la parcela en EPSG:25830 sobre el recorte MDT del IGN (RF-002)."""
    if parcel_gdf_25830.crs is None or parcel_gdf_25830.crs.to_epsg() != 25830:
        raise ValueError("parcel_gdf_25830 debe estar proyectado en EPSG:25830")

    mdt_tif_path = Path(mdt_tif_path)
    if not mdt_tif_path.is_file():
        raise FileNotFoundError(f"No existe el archivo MDT GeoTIFF en {mdt_tif_path}")

    geom = parcel_gdf_25830.geometry.iloc[0]
    parcel_area_ha = float(geom.area) / 10000.0

    with rasterio.open(mdt_tif_path) as src:
        if src.crs is None or src.crs.to_epsg() != 25830:
            raise ValueError(f"El MDT GeoTIFF debe estar en EPSG:25830, encontrado: {src.crs}")

        res_x, res_y = (abs(float(src.res[0])), abs(float(src.res[1])))
        full_elev = src.read(1).astype(np.float64)
        nodata_val = src.nodata

        if nodata_val is not None:
            full_elev = np.where(np.isclose(full_elev, float(nodata_val)), np.nan, full_elev)
        full_elev = np.where(full_elev < -500.0, np.nan, full_elev)

        # Calcular pendiente y orientación sobre la malla continua antes de recortar la máscara
        full_slope_pct, full_slope_deg, full_aspect_deg = compute_slope_and_aspect_arrays(
            full_elev, res_x=res_x, res_y=res_y
        )

        # Usar rasterio.mask.mask para identificar los píxeles dentro del polígono de la parcela
        masked_elev, _ = rasterio_mask(
            src,
            [geom],
            crop=False,
            filled=False,
            all_touched=False,
        )
        inside_mask = ~np.ma.getmaskarray(masked_elev[0]) & np.isfinite(full_elev) & np.isfinite(full_slope_pct)

        # Caso límite: parcela pequeña con pocos centros de píxel interiores -> usar all_touched=True
        if int(np.count_nonzero(inside_mask)) < 10:
            masked_elev_touched, _ = rasterio_mask(
                src,
                [geom],
                crop=False,
                filled=False,
                all_touched=True,
            )
            inside_mask = (
                ~np.ma.getmaskarray(masked_elev_touched[0])
                & np.isfinite(full_elev)
                & np.isfinite(full_slope_pct)
            )

    pixel_count = int(np.count_nonzero(inside_mask))
    if pixel_count == 0:
        raise ValueError("No se encontraron píxeles válidos del MDT dentro del polígono de la parcela.")

    elev_vals = full_elev[inside_mask]
    slope_pct_vals = full_slope_pct[inside_mask]
    slope_deg_vals = full_slope_deg[inside_mask]
    aspect_deg_vals = full_aspect_deg[inside_mask]

    elev_min = round(float(np.min(elev_vals)), 2)
    elev_max = round(float(np.max(elev_vals)), 2)
    elev_mean = round(float(np.mean(elev_vals)), 2)
    elev_range = round(float(elev_max - elev_min), 2)

    slope_mean_pct = float(np.mean(slope_pct_vals))
    slope_median_pct = float(np.median(slope_pct_vals))
    slope_p90_pct = float(np.percentile(slope_pct_vals, 90))
    slope_max_pct = float(np.max(slope_pct_vals))
    slope_mean_deg = float(np.mean(slope_deg_vals))

    n_total = float(pixel_count)
    pct_lt_12 = float(np.count_nonzero(slope_pct_vals < 12.0) / n_total * 100.0)
    pct_12_to_15 = float(
        np.count_nonzero((slope_pct_vals >= 12.0) & (slope_pct_vals < 15.0)) / n_total * 100.0
    )
    pct_15_to_20 = float(
        np.count_nonzero((slope_pct_vals >= 15.0) & (slope_pct_vals <= 20.0)) / n_total * 100.0
    )
    pct_gt_20 = float(np.count_nonzero(slope_pct_vals > 20.0) / n_total * 100.0)

    usable_area_ha = parcel_area_ha * ((100.0 - pct_gt_20) / 100.0)
    dom_aspect_deg, dom_aspect_cardinal = compute_dominant_aspect(aspect_deg_vals, slope_pct_vals)

    # Ruta relativa al repositorio si es posible
    try:
        repo_root = Path(__file__).resolve().parents[3]
        rel_tif_path = str(mdt_tif_path.resolve().relative_to(repo_root))
    except ValueError:
        rel_tif_path = str(mdt_tif_path)

    return TopographyMetrics(
        crs="EPSG:25830",
        mdt_source=f"IGN WCS INSPIRE ({IGN_WCS_COVERAGE_ID})",
        mdt_resolution_m=round(float((res_x + res_y) / 2.0), 2),
        pixel_count_inside_parcel=pixel_count,
        elevation_min_m=round(elev_min, 2),
        elevation_max_m=round(elev_max, 2),
        elevation_mean_m=round(elev_mean, 2),
        elevation_range_m=round(elev_range, 2),
        slope_mean_pct=round(slope_mean_pct, 2),
        slope_median_pct=round(slope_median_pct, 2),
        slope_p90_pct=round(slope_p90_pct, 2),
        slope_max_pct=round(slope_max_pct, 2),
        slope_mean_deg=round(slope_mean_deg, 2),
        area_pct_slope_lt_12=round(pct_lt_12, 2),
        area_pct_slope_12_to_15=round(pct_12_to_15, 2),
        area_pct_slope_15_to_20=round(pct_15_to_20, 2),
        area_pct_slope_gt_20=round(pct_gt_20, 2),
        usable_area_slope_le_20_ha=round(usable_area_ha, 4),
        dominant_aspect_deg=dom_aspect_deg,
        dominant_aspect_cardinal=dom_aspect_cardinal,
        raw_mdt_tif_path=rel_tif_path,
    )
