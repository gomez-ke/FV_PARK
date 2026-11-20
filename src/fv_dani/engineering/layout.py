"""Dimensionamiento geométrico y comparativa de layout (Fija Sur 2V vs. Seguidor 1 Eje N-S) en EPSG:25830 (RF-021)."""

from __future__ import annotations

from dataclasses import dataclass
import json
import math
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import geopandas as gpd
import numpy as np
from shapely.geometry import Point, box
from shapely.geometry.base import BaseGeometry
from shapely.ops import unary_union
from shapely.prepared import prep
import yaml

from fv_dani.engineering.setbacks import (
    CRS_METRIC,
    _atomic_write_geojson_25830,
    _atomic_write_text,
    _ensure_epsg25830_gdf,
    _extract_polygonal_geometry,
)
from fv_dani.schemas import (
    LayoutComparisonResult,
    LayoutScenarioResult,
    SolsticeShadingAnalysis,
)


_SOLSTICE_DECLINATION_DEG = -23.44
_AREA_EPSILON_M2 = 1e-4

LAYOUT_COLUMNS: List[str] = [
    "layout_id",
    "feature_role",
    "table_id",
    "row_index",
    "string_id",
    "n_modules",
    "power_kwp",
    "tilt_deg",
    "azimuth_deg",
    "geometry",
]


@dataclass(frozen=True)
class LayoutPlacementComputation:
    """Resultado en memoria de place_tables_in_envelope_25830."""

    scenario: LayoutScenarioResult
    layout_gdf: gpd.GeoDataFrame
    ct_pad_geom: Optional[BaseGeometry]
    usable_geom: Optional[BaseGeometry]


def compute_min_no_shading_pitch_m(
    latitude_deg: float,
    table_chord_m: float,
    tilt_deg: float,
    azimuth_deg: float = 180.0,
    start_hour: float = 9.0,
    end_hour: float = 15.0,
    step_hours: float = 0.25,
) -> SolsticeShadingAnalysis:
    """Calcula el pitch mínimo sin autosombreado el 21 de diciembre (solsticio de invierno)."""
    if not math.isfinite(latitude_deg) or abs(latitude_deg) > 90.0:
        raise ValueError(f"Latitud fuera de rango físico [-90°, 90°]: {latitude_deg}")
    if not math.isfinite(table_chord_m) or table_chord_m <= 0.0:
        raise ValueError(f"table_chord_m debe ser > 0.0 m: {table_chord_m}")
    if not math.isfinite(tilt_deg) or not (0.0 < tilt_deg < 90.0):
        raise ValueError(f"tilt_deg debe estar estrictamente en (0°, 90°): {tilt_deg}")
    if not math.isfinite(azimuth_deg):
        raise ValueError(f"azimuth_deg debe ser finito: {azimuth_deg}")
    if not math.isfinite(step_hours) or step_hours <= 0.0:
        raise ValueError(f"step_hours debe ser > 0.0 h: {step_hours}")
    if not (0.0 <= start_hour < end_hour <= 24.0):
        raise ValueError(
            f"Ventana solar inválida: start_hour={start_hour}, end_hour={end_hour} (debe cumplir 0 <= start < end <= 24)."
        )

    lat_rad = math.radians(latitude_deg)
    dec_rad = math.radians(_SOLSTICE_DECLINATION_DEG)
    tilt_rad = math.radians(tilt_deg)
    panel_az_rad = math.radians(azimuth_deg)

    # Elevación solar exacta al mediodía solar (hora = 12.0, ángulo horario = 0)
    sin_noon = math.sin(lat_rad) * math.sin(dec_rad) + math.cos(lat_rad) * math.cos(dec_rad)
    noon_alt_deg = math.degrees(math.asin(max(-1.0, min(1.0, sin_noon))))

    eval_hours: List[float] = []
    t = float(start_hour)
    while t <= end_hour + 1e-9:
        eval_hours.append(min(float(end_hour), t))
        t += float(step_hours)
    if abs(eval_hours[-1] - end_hour) > 1e-6:
        eval_hours.append(float(end_hour))

    min_alt_deg = float("inf")
    max_pitch_m = 0.0

    for hour in eval_hours:
        omega_rad = math.radians(15.0 * (hour - 12.0))
        sin_alt = (
            math.sin(lat_rad) * math.sin(dec_rad)
            + math.cos(lat_rad) * math.cos(dec_rad) * math.cos(omega_rad)
        )
        alt_rad = math.asin(max(-1.0, min(1.0, sin_alt)))
        alt_deg = math.degrees(alt_rad)
        if alt_deg < min_alt_deg:
            min_alt_deg = alt_deg

        if alt_deg > 0.0:
            s_east = -math.cos(dec_rad) * math.sin(omega_rad)
            s_north = (
                math.cos(lat_rad) * math.sin(dec_rad)
                - math.sin(lat_rad) * math.cos(dec_rad) * math.cos(omega_rad)
            )
            sun_az_rad = math.atan2(s_east, s_north) % (2.0 * math.pi)
            cos_delta_az = max(0.0, math.cos(sun_az_rad - panel_az_rad))
            shadow_factor = 0.0 if alt_deg >= 89.999 else (math.sin(tilt_rad) / math.tan(alt_rad)) * cos_delta_az
            pitch_t = table_chord_m * (math.cos(tilt_rad) + shadow_factor)
            if pitch_t > max_pitch_m:
                max_pitch_m = pitch_t

    if min_alt_deg <= 0.0 or noon_alt_deg <= 0.0:
        raise ValueError(
            f"Elevación solar mínima <= 0° el 21 de diciembre en [{start_hour:.2f}h, {end_hour:.2f}h] "
            f"para latitud {latitude_deg:.4f}° (min_alt={min_alt_deg:.2f}°, noon_alt={noon_alt_deg:.2f}°)."
        )
    if abs(latitude_deg) > 66.5:
        raise ValueError(
            f"Latitud polar fuera del rango [-66.5°, 66.5°] para cálculo de solsticio de invierno: {latitude_deg}°."
        )

    min_pitch_m = max(max_pitch_m, table_chord_m)
    max_gcr_no_shading = min(1.0, table_chord_m / min_pitch_m)

    return SolsticeShadingAnalysis(
        latitude_deg=float(latitude_deg),
        solar_window_start_h=float(start_hour),
        solar_window_end_h=float(end_hour),
        min_solar_altitude_deg=float(min_alt_deg),
        noon_solar_altitude_deg=float(noon_alt_deg),
        table_chord_m=float(table_chord_m),
        tilt_deg=float(tilt_deg),
        min_pitch_m=float(min_pitch_m),
        max_gcr_no_shading=float(max_gcr_no_shading),
    )


def compute_backtracking_critical_angle_deg(gcr: float) -> float:
    """Calcula el ángulo transversal solar crítico de backtracking arccos(GCR) en grados."""
    if isinstance(gcr, bool) or not isinstance(gcr, (int, float)) or not math.isfinite(float(gcr)):
        raise ValueError(f"GCR debe ser numérico y finito: {gcr!r}")
    gcr_val = float(gcr)
    if not (0.0 < gcr_val <= 1.0):
        raise ValueError(f"GCR debe estar en (0.0, 1.0]: {gcr_val}")
    return math.degrees(math.acos(gcr_val))


def _place_ct_pad_25830(
    net_geom: Optional[BaseGeometry],
    *,
    ct_pad_width_m: float,
    ct_pad_height_m: float,
    access_point_epsg25830: Optional[Tuple[float, float]] = None,
    step_m: float = 0.25,
) -> Optional[BaseGeometry]:
    """Coloca la reserva de CT (ancho x alto) dentro de net_geom lo más cerca del acceso viario."""
    if net_geom is None or net_geom.is_empty or net_geom.area < (ct_pad_width_m * ct_pad_height_m - 1e-6):
        return None
    minx, miny, maxx, maxy = net_geom.bounds
    if (maxx - minx) < (ct_pad_width_m - 1e-6) or (maxy - miny) < (ct_pad_height_m - 1e-6):
        return None

    half_w = ct_pad_width_m / 2.0
    half_h = ct_pad_height_m / 2.0
    p_net = prep(net_geom)
    ref_x, ref_y = access_point_epsg25830 if access_point_epsg25830 is not None else (minx, miny)

    for current_step in (step_m, 0.1):
        xs = np.arange(minx + half_w, maxx - half_w + 1e-9, current_step)
        ys = np.arange(miny + half_h, maxy - half_h + 1e-9, current_step)
        if len(xs) == 0 or len(ys) == 0:
            continue
        gx, gy = np.meshgrid(xs, ys)
        pts_x = gx.ravel()
        pts_y = gy.ravel()
        order = np.argsort((pts_x - ref_x) ** 2 + (pts_y - ref_y) ** 2)
        for idx in order:
            cx = float(pts_x[idx])
            cy = float(pts_y[idx])
            if not p_net.contains(Point(cx, cy)):
                continue
            cand = box(cx - half_w, cy - half_h, cx + half_w, cy + half_h)
            if p_net.contains(cand):
                return cand
    return None


def _sweep_axis_aligned_tables(
    usable_geom: BaseGeometry,
    *,
    ct_pad_geom: Optional[BaseGeometry],
    table_ew_m: float,
    table_ns_m: float,
    pitch_m: float,
    aisle_m: float,
    sweep_rows_ew: bool,
    phase_step_m: float,
    scan_step_m: float,
) -> List[Tuple[int, BaseGeometry]]:
    """Barre fases en Y (filas E-W fijas) o en X (columnas N-S seguidor) maximizando mesas contenidas."""
    minx, miny, maxx, maxy = usable_geom.bounds
    if (maxx - minx) < (table_ew_m - 1e-6) or (maxy - miny) < (table_ns_m - 1e-6):
        return []

    p_usable = prep(usable_geom)
    pri_min, pri_max = (miny, maxy) if sweep_rows_ew else (minx, maxx)
    pri_span = table_ns_m if sweep_rows_ew else table_ew_m
    sec_span = table_ew_m if sweep_rows_ew else table_ns_m

    best_placed: List[Tuple[int, BaseGeometry]] = []
    phase_offsets = np.arange(0.0, pitch_m, phase_step_m)

    for offset in phase_offsets:
        placed: List[Tuple[int, BaseGeometry]] = []
        pri = pri_min + float(offset)
        group_idx = 1

        while pri + pri_span <= pri_max + 1e-6:
            strip_box = (
                box(minx, pri, maxx, pri + pri_span)
                if sweep_rows_ew
                else box(pri, miny, pri + pri_span, maxy)
            )
            strip = usable_geom.intersection(strip_box)
            group_tables: List[Tuple[int, BaseGeometry]] = []

            if not strip.is_empty:
                s_minx, s_miny, s_maxx, s_maxy = strip.bounds
                sec_min, sec_max = (s_minx, s_maxx) if sweep_rows_ew else (s_miny, s_maxy)
                sec = sec_min
                while sec + sec_span <= sec_max + 1e-6:
                    cand = (
                        box(sec, pri, sec + sec_span, pri + pri_span)
                        if sweep_rows_ew
                        else box(pri, sec, pri + pri_span, sec + sec_span)
                    )
                    if p_usable.contains(cand) and (ct_pad_geom is None or not cand.intersects(ct_pad_geom)):
                        group_tables.append((group_idx, cand))
                        sec += sec_span + aisle_m
                    else:
                        sec += scan_step_m

            if group_tables:
                placed.extend(group_tables)
                group_idx += 1
            pri += pitch_m

        if len(placed) > len(best_placed):
            best_placed = placed

    return best_placed


def _format_table_string_id(
    layout_id: str,
    table_idx: int,
    modules_per_table: int,
    modules_per_string: int,
) -> str:
    if modules_per_table == modules_per_string:
        return f"{layout_id}_S{table_idx:03d}"
    if modules_per_table > modules_per_string and modules_per_table % modules_per_string == 0:
        per_table = modules_per_table // modules_per_string
        s_start = (table_idx - 1) * per_table + 1
        s_end = table_idx * per_table
        return f"{layout_id}_S{s_start:03d}-S{s_end:03d}"
    string_num = ((table_idx - 1) * modules_per_table) // modules_per_string + 1
    return f"{layout_id}_S{string_num:03d}"


def place_tables_in_envelope_25830(
    envelope_gdf: gpd.GeoDataFrame,
    *,
    layout_id: str,
    envelope_scenario: str,
    structure_type: str,
    pitch_m: float,
    access_point_epsg25830: Optional[Tuple[float, float]] = None,
    module_model_reference: str = "Utility 580 Wp (144 half-cell, 2.278 x 1.134 m)",
    module_power_wp: float = 580.0,
    module_length_m: float = 2.278,
    module_width_m: float = 1.134,
    module_gap_m: float = 0.02,
    modules_per_string: int = 14,
    modules_per_table: int = 14,
    rows_per_table: int = 2,
    cols_per_table: int = 7,
    tilt_deg: float = 28.0,
    azimuth_deg: float = 180.0,
    tracker_max_tilt_deg: Optional[float] = None,
    dc_ac_ratio_target: float = 1.20,
    ct_pad_width_m: float = 6.0,
    ct_pad_height_m: float = 4.0,
    inter_table_aisle_m: float = 1.0,
    geojson_path: str = "",
    allow_reproject: bool = False,
    phase_step_m: float = 0.5,
    scan_step_m: float = 0.1,
) -> LayoutPlacementComputation:
    """Reserva CT y posiciona mesas reales en proyección horizontal en planta dentro de la envolvente EPSG:25830."""
    if pitch_m <= 0.0 or not math.isfinite(pitch_m):
        raise ValueError(f"pitch_m debe ser > 0.0 m: {pitch_m}")
    if dc_ac_ratio_target <= 0.0 or not math.isfinite(dc_ac_ratio_target):
        raise ValueError(f"dc_ac_ratio_target debe ser > 0.0: {dc_ac_ratio_target}")

    env_25830 = _ensure_epsg25830_gdf(
        envelope_gdf, layer_label=f"envelope_{layout_id}", allow_reproject=allow_reproject
    )
    net_geom = _extract_polygonal_geometry(
        unary_union(list(env_25830.geometry)) if len(env_25830) > 0 else None
    )

    is_tracker = structure_type.upper().startswith("TRACKER")
    is_fixed = structure_type.upper().startswith("FIXED")
    if not (is_tracker or is_fixed):
        raise ValueError(f"structure_type no soportado: {structure_type!r}")

    if is_fixed:
        table_chord_m = rows_per_table * module_length_m + max(0, rows_per_table - 1) * module_gap_m
        table_ew_m = cols_per_table * module_width_m + max(0, cols_per_table - 1) * module_gap_m
        table_ns_m = table_chord_m * math.cos(math.radians(tilt_deg))
        effective_tilt_deg = float(tilt_deg)
        effective_tracker_max_tilt = None
        backtracking_angle_deg = None
        sweep_rows_ew = True
    else:
        table_chord_m = float(module_length_m)
        table_ew_m = float(module_length_m)
        table_ns_m = modules_per_table * module_width_m + max(0, modules_per_table - 1) * module_gap_m
        effective_tilt_deg = 0.0
        effective_tracker_max_tilt = float(tracker_max_tilt_deg) if tracker_max_tilt_deg is not None else 55.0
        sweep_rows_ew = False

    gcr = table_chord_m / pitch_m
    if not (0.0 < gcr <= 1.0):
        raise ValueError(
            f"GCR fuera de rango (0, 1] en {layout_id}: table_chord_m={table_chord_m:.4f} / pitch_m={pitch_m:.4f} = {gcr:.4f}"
        )
    if is_tracker:
        backtracking_angle_deg = compute_backtracking_critical_angle_deg(gcr)

    if net_geom is None or net_geom.area <= _AREA_EPSILON_M2:
        empty_gdf = gpd.GeoDataFrame(columns=LAYOUT_COLUMNS, geometry="geometry", crs=CRS_METRIC)
        empty_scenario = LayoutScenarioResult(
            layout_id=layout_id,
            envelope_scenario=envelope_scenario,
            structure_type=structure_type,
            crs=CRS_METRIC,
            module_model_reference=module_model_reference,
            module_power_wp=module_power_wp,
            modules_per_table=modules_per_table,
            modules_per_string=modules_per_string,
            tilt_deg=effective_tilt_deg,
            azimuth_deg=float(azimuth_deg),
            tracker_max_tilt_deg=effective_tracker_max_tilt,
            pitch_m=float(pitch_m),
            gcr=float(gcr),
            backtracking_critical_angle_deg=backtracking_angle_deg,
            ct_pad_placed=False,
            ct_pad_area_m2=0.0,
            n_tables=0,
            n_strings=0,
            n_modules=0,
            power_kwp=0.0,
            power_mwp=0.0,
            power_kwac=0.0,
            power_mwac=0.0,
            dc_ac_ratio=0.0,
            table_footprint_area_m2=0.0,
            usable_envelope_area_m2=0.0,
            usable_envelope_area_ha=0.0,
            power_density_mwp_per_ha=0.0,
            all_tables_within_envelope=True,
            geojson_path=geojson_path or f"data/processed/phase2_layout_{layout_id.lower()}_epsg25830.geojson",
        )
        return LayoutPlacementComputation(
            scenario=empty_scenario,
            layout_gdf=empty_gdf,
            ct_pad_geom=None,
            usable_geom=None,
        )

    ct_pad_geom = _place_ct_pad_25830(
        net_geom,
        ct_pad_width_m=ct_pad_width_m,
        ct_pad_height_m=ct_pad_height_m,
        access_point_epsg25830=access_point_epsg25830,
    )
    if ct_pad_geom is not None:
        ct_pad_placed = True
        ct_pad_area_m2 = round(float(ct_pad_geom.area), 2)
        usable_geom = _extract_polygonal_geometry(net_geom.difference(ct_pad_geom))
    else:
        ct_pad_placed = False
        ct_pad_area_m2 = 0.0
        usable_geom = net_geom

    if usable_geom is not None and usable_geom.area > _AREA_EPSILON_M2:
        raw_placed = _sweep_axis_aligned_tables(
            usable_geom,
            ct_pad_geom=ct_pad_geom,
            table_ew_m=table_ew_m,
            table_ns_m=table_ns_m,
            pitch_m=pitch_m,
            aisle_m=inter_table_aisle_m,
            sweep_rows_ew=sweep_rows_ew,
            phase_step_m=phase_step_m,
            scan_step_m=scan_step_m,
        )
    else:
        raw_placed = []

    # Ajuste exacto a número entero de strings completos
    table_step = modules_per_string // math.gcd(modules_per_table, modules_per_string)
    n_tables = (len(raw_placed) // table_step) * table_step
    selected_placed = raw_placed[:n_tables]

    n_modules = n_tables * modules_per_table
    n_strings = n_modules // modules_per_string

    power_kwp = round((n_modules * module_power_wp) / 1000.0, 4)
    power_mwp = round(power_kwp / 1000.0, 6)
    if n_modules > 0:
        power_kwac = round(power_kwp / dc_ac_ratio_target, 4)
        power_mwac = round(power_kwac / 1000.0, 6)
        actual_dc_ac = round(power_kwp / power_kwac, 4) if power_kwac > 0.0 else 0.0
    else:
        power_kwac = 0.0
        power_mwac = 0.0
        actual_dc_ac = 0.0

    usable_area_m2 = round(float(usable_geom.area), 2) if usable_geom is not None else 0.0
    usable_area_ha = round(usable_area_m2 / 10000.0, 6)
    table_footprint_area_m2 = round(sum(float(geom.area) for _, geom in selected_placed), 2)
    power_density_mwp_per_ha = (
        round(power_mwp / usable_area_ha, 4) if (usable_area_ha > 0.0 and power_mwp > 0.0) else 0.0
    )

    records: List[Dict[str, Any]] = []
    if ct_pad_geom is not None:
        records.append(
            {
                "layout_id": layout_id,
                "feature_role": "CT_INVERTER_PAD",
                "table_id": f"{layout_id}_CT_01",
                "row_index": 0,
                "string_id": "CT_PAD",
                "n_modules": 0,
                "power_kwp": 0.0,
                "tilt_deg": 0.0,
                "azimuth_deg": 0.0,
                "geometry": ct_pad_geom,
            }
        )

    table_kwp = round((modules_per_table * module_power_wp) / 1000.0, 4)
    all_within = True
    for idx, (row_idx, geom) in enumerate(selected_placed, start=1):
        if usable_geom is None or not geom.within(usable_geom):
            all_within = False
        if ct_pad_geom is not None and geom.intersects(ct_pad_geom):
            all_within = False
        records.append(
            {
                "layout_id": layout_id,
                "feature_role": "SOLAR_TABLE",
                "table_id": f"{layout_id}_T{idx:03d}",
                "row_index": int(row_idx),
                "string_id": _format_table_string_id(layout_id, idx, modules_per_table, modules_per_string),
                "n_modules": int(modules_per_table),
                "power_kwp": table_kwp,
                "tilt_deg": effective_tilt_deg,
                "azimuth_deg": float(azimuth_deg),
                "geometry": geom,
            }
        )

    layout_gdf = (
        gpd.GeoDataFrame(records, columns=LAYOUT_COLUMNS, geometry="geometry", crs=CRS_METRIC)
        if records
        else gpd.GeoDataFrame(columns=LAYOUT_COLUMNS, geometry="geometry", crs=CRS_METRIC)
    )

    scenario = LayoutScenarioResult(
        layout_id=layout_id,
        envelope_scenario=envelope_scenario,
        structure_type=structure_type,
        crs=CRS_METRIC,
        module_model_reference=module_model_reference,
        module_power_wp=float(module_power_wp),
        modules_per_table=int(modules_per_table),
        modules_per_string=int(modules_per_string),
        tilt_deg=effective_tilt_deg,
        azimuth_deg=float(azimuth_deg),
        tracker_max_tilt_deg=effective_tracker_max_tilt,
        pitch_m=float(pitch_m),
        gcr=float(gcr),
        backtracking_critical_angle_deg=backtracking_angle_deg,
        ct_pad_placed=ct_pad_placed,
        ct_pad_area_m2=ct_pad_area_m2,
        n_tables=n_tables,
        n_strings=n_strings,
        n_modules=n_modules,
        power_kwp=power_kwp,
        power_mwp=power_mwp,
        power_kwac=power_kwac,
        power_mwac=power_mwac,
        dc_ac_ratio=actual_dc_ac,
        table_footprint_area_m2=table_footprint_area_m2,
        usable_envelope_area_m2=usable_area_m2,
        usable_envelope_area_ha=usable_area_ha,
        power_density_mwp_per_ha=power_density_mwp_per_ha,
        all_tables_within_envelope=all_within,
        geojson_path=geojson_path or f"data/processed/phase2_layout_{layout_id.lower()}_epsg25830.geojson",
    )

    return LayoutPlacementComputation(
        scenario=scenario,
        layout_gdf=layout_gdf,
        ct_pad_geom=ct_pad_geom,
        usable_geom=usable_geom,
    )


def select_recommended_layout(scenarios: Sequence[LayoutScenarioResult]) -> Tuple[str, str]:
    """Selecciona el layout recomendado: prioriza B2 si tiene mesas (>0), luego mayor kWp, empate FIXED > TRACKER."""
    if not scenarios:
        raise ValueError("La lista de escenarios no puede estar vacía.")

    b2_active = [s for s in scenarios if s.envelope_scenario == "B2" and s.n_tables > 0]
    b1_active = [s for s in scenarios if s.envelope_scenario == "B1" and s.n_tables > 0]

    def _score(s: LayoutScenarioResult) -> Tuple[float, int]:
        is_fixed = 1 if s.structure_type.upper().startswith("FIXED") else 0
        return (float(s.power_kwp), is_fixed)

    if b2_active:
        winner = max(b2_active, key=_score)
        note = (
            f"Se recomienda {winner.layout_id} ({winner.power_kwp:.2f} kWp / {winner.n_tables} mesas / "
            f"{winner.n_modules} módulos): prioriza la envolvente B2 respetuosa con la mancha forestal MFE "
            "y maximiza la potencia pico instalable dentro de B2."
        )
        return winner.layout_id, note

    if b1_active:
        winner = max(b1_active, key=_score)
        note = (
            f"Se recomienda {winner.layout_id} ({winner.power_kwp:.2f} kWp / {winner.n_tables} mesas): "
            "ninguna alternativa B2 admite mesas completas, por lo que se recurre a la envolvente B1 "
            "maximizando la potencia pico instalable."
        )
        return winner.layout_id, note

    fallback_pool = [s for s in scenarios if s.envelope_scenario == "B2"] or list(scenarios)
    winner = max(fallback_pool, key=_score)
    note = (
        f"Ninguna envolvente admite mesas fotovoltaicas completas (0 mesas en B1 y B2); "
        f"se mantiene {winner.layout_id} como referencia nominal vacía."
    )
    return winner.layout_id, note


def run_layout_sizing(repo_root: Path) -> LayoutComparisonResult:
    """Ejecuta el dimensionamiento de los 4 layouts (B1/B2 x Fija/Seguidor) y persiste GeoJSON y JSON."""
    params_path = repo_root / "config" / "project_params.yaml"
    phase0_path = repo_root / "data" / "processed" / "phase0_summary.json"
    setbacks_path = repo_root / "data" / "processed" / "phase2_setbacks_summary.json"

    for req in (params_path, phase0_path, setbacks_path):
        if not req.is_file():
            raise FileNotFoundError(f"Falta artefacto requerido para RF-021: {req}")

    params = yaml.safe_load(params_path.read_text(encoding="utf-8")) or {}
    eng = params["engineering_phase2"]
    phase0_data = json.loads(phase0_path.read_text(encoding="utf-8"))
    setbacks_data = json.loads(setbacks_path.read_text(encoding="utf-8"))

    lat_deg = float(phase0_data["parcel"]["centroid_epsg4326_lat"])
    access_coords = phase0_data["access_and_adjacency"]["nearest_point_on_parcel_epsg25830"]
    access_pt = (float(access_coords[0]), float(access_coords[1]))

    b1_rel = setbacks_data["scenario_b1"]["geojson_path"]
    b2_rel = setbacks_data["scenario_b2"]["geojson_path"]
    for rel in (b1_rel, b2_rel):
        if not (repo_root / rel).is_file():
            raise FileNotFoundError(f"Falta GeoJSON de envolvente neta requerido para RF-021: {repo_root / rel}")

    b1_gdf = gpd.read_file(repo_root / b1_rel)
    b2_gdf = gpd.read_file(repo_root / b2_rel)

    module_ref = str(eng["module_model_reference"])
    module_power_wp = float(eng["module_power_wp"])
    module_length_m = float(eng["module_length_m"])
    module_width_m = float(eng["module_width_m"])
    module_gap_m = float(eng["module_gap_m"])
    modules_per_string = int(eng["modules_per_string"])

    fixed_type = str(eng["fixed_structure_type"])
    fixed_modules_per_table = int(eng["fixed_modules_per_table"])
    fixed_rows = int(eng["fixed_rows_per_table"])
    fixed_cols = int(eng["fixed_cols_per_table"])
    fixed_tilt_deg = float(eng["fixed_tilt_design_deg"])
    fixed_azimuth_deg = float(eng["fixed_azimuth_deg"])
    win_start_h = float(eng["solstice_window_start_h"])
    win_end_h = float(eng["solstice_window_end_h"])

    tracker_type = str(eng["tracker_structure_type"])
    tracker_modules_per_table = int(eng["tracker_modules_per_table"])
    tracker_gcr = float(eng["tracker_gcr"])
    tracker_max_tilt_deg = float(eng["tracker_max_tilt_deg"])
    tracker_axis_tilt_deg = float(eng["tracker_axis_tilt_deg"])
    tracker_axis_azimuth_deg = float(eng["tracker_axis_azimuth_deg"])

    dc_ac_ratio_target = float(eng["dc_ac_ratio_target"])
    ct_pad_width_m = float(eng["ct_pad_width_m"])
    ct_pad_height_m = float(eng["ct_pad_height_m"])
    inter_table_aisle_m = float(eng["inter_table_aisle_m"])

    fixed_chord_m = fixed_rows * module_length_m + max(0, fixed_rows - 1) * module_gap_m
    solstice_design = compute_min_no_shading_pitch_m(
        latitude_deg=lat_deg,
        table_chord_m=fixed_chord_m,
        tilt_deg=fixed_tilt_deg,
        azimuth_deg=fixed_azimuth_deg,
        start_hour=win_start_h,
        end_hour=win_end_h,
    )
    fixed_pitch_applied_m = round(math.ceil(solstice_design.min_pitch_m * 100.0) / 100.0, 2)
    tracker_pitch_m = module_length_m / tracker_gcr

    configs = [
        ("B1_FIXED", "B1", b1_gdf, True, "data/processed/phase2_layout_b1_fixed_epsg25830.geojson"),
        ("B1_TRACKER", "B1", b1_gdf, False, "data/processed/phase2_layout_b1_tracker_epsg25830.geojson"),
        ("B2_FIXED", "B2", b2_gdf, True, "data/processed/phase2_layout_b2_fixed_epsg25830.geojson"),
        ("B2_TRACKER", "B2", b2_gdf, False, "data/processed/phase2_layout_b2_tracker_epsg25830.geojson"),
    ]

    scenarios: List[LayoutScenarioResult] = []
    for layout_id, env_id, env_gdf, is_fixed_cfg, out_rel in configs:
        if is_fixed_cfg:
            comp = place_tables_in_envelope_25830(
                env_gdf,
                layout_id=layout_id,
                envelope_scenario=env_id,
                structure_type=fixed_type,
                pitch_m=fixed_pitch_applied_m,
                access_point_epsg25830=access_pt,
                module_model_reference=module_ref,
                module_power_wp=module_power_wp,
                module_length_m=module_length_m,
                module_width_m=module_width_m,
                module_gap_m=module_gap_m,
                modules_per_string=modules_per_string,
                modules_per_table=fixed_modules_per_table,
                rows_per_table=fixed_rows,
                cols_per_table=fixed_cols,
                tilt_deg=fixed_tilt_deg,
                azimuth_deg=fixed_azimuth_deg,
                tracker_max_tilt_deg=None,
                dc_ac_ratio_target=dc_ac_ratio_target,
                ct_pad_width_m=ct_pad_width_m,
                ct_pad_height_m=ct_pad_height_m,
                inter_table_aisle_m=inter_table_aisle_m,
                geojson_path=out_rel,
                allow_reproject=False,
            )
        else:
            comp = place_tables_in_envelope_25830(
                env_gdf,
                layout_id=layout_id,
                envelope_scenario=env_id,
                structure_type=tracker_type,
                pitch_m=tracker_pitch_m,
                access_point_epsg25830=access_pt,
                module_model_reference=module_ref,
                module_power_wp=module_power_wp,
                module_length_m=module_length_m,
                module_width_m=module_width_m,
                module_gap_m=module_gap_m,
                modules_per_string=modules_per_string,
                modules_per_table=tracker_modules_per_table,
                rows_per_table=1,
                cols_per_table=tracker_modules_per_table,
                tilt_deg=tracker_axis_tilt_deg,
                azimuth_deg=tracker_axis_azimuth_deg,
                tracker_max_tilt_deg=tracker_max_tilt_deg,
                dc_ac_ratio_target=dc_ac_ratio_target,
                ct_pad_width_m=ct_pad_width_m,
                ct_pad_height_m=ct_pad_height_m,
                inter_table_aisle_m=inter_table_aisle_m,
                geojson_path=out_rel,
                allow_reproject=False,
            )

        _atomic_write_geojson_25830(comp.layout_gdf, repo_root / out_rel, LAYOUT_COLUMNS)
        scenarios.append(comp.scenario)

    recommended_id, recommendation_note = select_recommended_layout(scenarios)
    result = LayoutComparisonResult(
        crs=CRS_METRIC,
        solstice_design_shading=solstice_design,
        solstice_optimal_shading_ref=None,
        scenarios=scenarios,
        recommended_layout_id=recommended_id,
        recommendation_note=recommendation_note,
    )

    out_json_path = repo_root / "data" / "processed" / "phase2_layout_comparison.json"
    _atomic_write_text(out_json_path, result.model_dump_json(indent=2))
    return result
