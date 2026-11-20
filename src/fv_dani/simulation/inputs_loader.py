"""Carga, normalización temporal y validación de entradas locales para Fase 3 (RF-030).

Consume exclusivamente artefactos locales sellados en Fase 2 (100 % offline):
- Serie meteorológica TMY de 8.760 h (`data/raw/phase2/pvgis/pvgis_tmy_8760h.json`)
- Perfil de horizonte DEM 360° (`data/raw/phase2/pvgis/pvgis_printhorizon.json`)
- Layouts aprobados B2 (`data/processed/phase2_layout_comparison.json`), rechazando explícitamente B1.
"""

from __future__ import annotations

import calendar
from dataclasses import dataclass
import json
from pathlib import Path
import re
from typing import Any, Sequence, overload

import numpy as np
import pandas as pd
import yaml

from fv_dani.schemas import (
    LayoutComparisonResult,
    LayoutScenarioResult,
    MeteoInputSummary,
)


_TMY_REQUIRED_KEYS: tuple[str, ...] = (
    "time(UTC)",
    "T2m",
    "RH",
    "G(h)",
    "Gb(n)",
    "Gd(h)",
    "WS10m",
    "SP",
)

_TMY_COLUMN_RENAME: tuple[tuple[str, str], ...] = (
    ("G(h)", "ghi_w_m2"),
    ("Gb(n)", "dni_raw_w_m2"),
    ("Gd(h)", "dhi_w_m2"),
    ("T2m", "temp_air_c"),
    ("RH", "rh_pct"),
    ("WS10m", "wind_speed_10m_m_s"),
    ("SP", "pressure_pa"),
)

_TMY_TIMESTAMP_RE = re.compile(r"^(\d{4})(\d{2})(\d{2}):(\d{2})(\d{2})$")

_APPROVED_B2_LAYOUT_IDS: frozenset[str] = frozenset({"B2_FIXED", "B2_TRACKER"})

TMY_REL_PATH = "data/raw/phase2/pvgis/pvgis_tmy_8760h.json"
HORIZON_REL_PATH = "data/raw/phase2/pvgis/pvgis_printhorizon.json"
LAYOUT_COMPARISON_REL_PATH = "data/processed/phase2_layout_comparison.json"


@dataclass(frozen=True)
class Phase3LoadedInputs:
    """Contenedor inmutable de entradas validadas de Fase 3 (RF-030)."""

    tmy_df: pd.DataFrame
    location_meta: dict[str, Any]
    az_compass_grid: np.ndarray
    horizon_deg_grid: np.ndarray
    layouts_b2: dict[str, LayoutScenarioResult]
    sim_cfg: dict[str, Any]
    lifetime_years: int
    meteo_summary: MeteoInputSummary


def _to_finite_float(value: Any, field_name: str) -> float:
    """Convierte un valor escalar a float finito o lanza ValueError explícito."""
    if value is None or isinstance(value, bool):
        raise ValueError(f"Valor inválido para '{field_name}': {value!r} (se esperaba número finito).")
    try:
        numeric = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"No se puede convertir '{field_name}' ({value!r}) a float.") from exc
    if not np.isfinite(numeric):
        raise ValueError(f"Valor no finito (NaN/inf) detectado en '{field_name}': {value!r}.")
    return numeric


def parse_and_normalize_tmy_payload(
    payload: dict[str, Any],
    reference_year_utc: int = 2019,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Parsea, normaliza al año no bisiesto UTC y valida físicamente un payload TMY de PVGIS.

    Parameters
    ----------
    payload:
        Diccionario JSON oficial de PVGIS (`tmy` endpoint).
    reference_year_utc:
        Año calendario no bisiesto de referencia en UTC (por defecto ``2019``).

    Returns
    -------
    tuple[pd.DataFrame, dict[str, Any]]
        ``(tmy_df, location_meta)`` con índice horario UTC exacto de 8.760 filas sin ``NaN``.
    """
    if isinstance(reference_year_utc, bool) or not isinstance(reference_year_utc, int) or reference_year_utc <= 0:
        raise ValueError(f"reference_year_utc debe ser un entero positivo, recibido: {reference_year_utc!r}.")
    if calendar.isleap(reference_year_utc):
        raise ValueError(
            f"Año de referencia bisiesto rechazado ({reference_year_utc}): "
            "se requiere un año no bisiesto para correspondencia exacta con 8.760 horas."
        )

    if not isinstance(payload, dict):
        raise ValueError("El payload TMY debe ser un diccionario JSON válido.")

    outputs = payload.get("outputs")
    if not isinstance(outputs, dict) or not isinstance(outputs.get("tmy_hourly"), list):
        raise ValueError("El payload TMY carece de la lista obligatoria 'outputs.tmy_hourly'.")

    records = outputs["tmy_hourly"]
    if len(records) != 8760:
        raise ValueError(f"El TMY debe contener exactamente 8760 registros horarios; recibidos {len(records)}.")

    inputs_section = payload.get("inputs")
    if not isinstance(inputs_section, dict) or not isinstance(inputs_section.get("location"), dict):
        raise ValueError("El payload TMY carece de metadatos obligatorios 'inputs.location'.")

    loc = inputs_section["location"]
    latitude_deg = _to_finite_float(loc.get("latitude"), "inputs.location.latitude")
    longitude_deg = _to_finite_float(loc.get("longitude"), "inputs.location.longitude")
    elevation_m = _to_finite_float(loc.get("elevation"), "inputs.location.elevation")
    if not (-90.0 <= latitude_deg <= 90.0):
        raise ValueError(f"Latitud fuera de rango [-90, 90]: {latitude_deg}.")
    if not (-180.0 <= longitude_deg <= 180.0):
        raise ValueError(f"Longitud fuera de rango [-180, 180]: {longitude_deg}.")

    raw_offset = loc.get("irradiance_time_offset")
    irradiance_time_offset_h: float | None = (
        None if raw_offset is None else _to_finite_float(raw_offset, "inputs.location.irradiance_time_offset")
    )

    meteo_data = inputs_section.get("meteo_data") or {}
    if not isinstance(meteo_data, dict):
        raise ValueError("'inputs.meteo_data' debe ser un diccionario cuando está presente.")

    timestamps: list[pd.Timestamp] = []
    columns_data: dict[str, list[float]] = {dst_col: [] for _, dst_col in _TMY_COLUMN_RENAME}

    for idx_row, rec in enumerate(records):
        if not isinstance(rec, dict):
            raise ValueError(f"Registro TMY #{idx_row} no es un diccionario válido.")
        for req_key in _TMY_REQUIRED_KEYS:
            if req_key not in rec:
                raise ValueError(f"Falta la clave obligatoria '{req_key}' en el registro TMY #{idx_row}.")

        raw_ts = rec["time(UTC)"]
        if not isinstance(raw_ts, str):
            raise ValueError(f"Marca temporal 'time(UTC)' inválida en registro #{idx_row}: {raw_ts!r}.")
        match = _TMY_TIMESTAMP_RE.match(raw_ts.strip())
        if match is None:
            raise ValueError(
                f"Formato de marca temporal inválido en registro #{idx_row}: '{raw_ts}' (esperado YYYYMMDD:HHMM)."
            )
        _, month_s, day_s, hour_s, minute_s = match.groups()
        try:
            ts = pd.Timestamp(
                year=reference_year_utc,
                month=int(month_s),
                day=int(day_s),
                hour=int(hour_s),
                minute=int(minute_s),
                tz="UTC",
            )
        except ValueError as exc:
            raise ValueError(
                f"Fecha/hora inválida al normalizar '{raw_ts}' al año {reference_year_utc} (registro #{idx_row})."
            ) from exc
        timestamps.append(ts)

        for src_key, dst_col in _TMY_COLUMN_RENAME:
            columns_data[dst_col].append(_to_finite_float(rec[src_key], f"tmy_hourly[{idx_row}].{src_key}"))

    dt_index = pd.DatetimeIndex(timestamps, name="timestamp_utc")
    if dt_index.has_duplicates:
        raise ValueError("El TMY contiene marcas temporales duplicadas tras normalizar al año de referencia.")
    if not dt_index.is_monotonic_increasing:
        raise ValueError("El índice temporal del TMY no es estrictamente creciente tras la normalización.")

    expected_index = pd.date_range(
        f"{reference_year_utc}-01-01 00:00",
        periods=8760,
        freq="1h",
        tz="UTC",
        name="timestamp_utc",
    )
    if not dt_index.equals(expected_index):
        raise ValueError(
            f"El índice normalizado del TMY no coincide exactamente con las 8.760 horas UTC de {reference_year_utc}."
        )

    tmy_df = pd.DataFrame(columns_data, index=dt_index, dtype=float)

    # Validación física estricta de cotas y finitud
    for col in tmy_df.columns:
        arr = tmy_df[col].to_numpy(dtype=float)
        if not np.all(np.isfinite(arr)):
            raise ValueError(f"La columna '{col}' contiene valores NaN o infinitos.")

    for non_neg_col in ("ghi_w_m2", "dni_raw_w_m2", "dhi_w_m2", "wind_speed_10m_m_s"):
        min_val = float(tmy_df[non_neg_col].min())
        if min_val < 0.0:
            raise ValueError(f"Magnitud física negativa prohibida en '{non_neg_col}': mínimo = {min_val}.")

    min_pressure = float(tmy_df["pressure_pa"].min())
    if min_pressure <= 0.0:
        raise ValueError(f"Presión atmosférica no positiva prohibida en 'pressure_pa': mínimo = {min_pressure}.")

    min_temp = float(tmy_df["temp_air_c"].min())
    max_temp = float(tmy_df["temp_air_c"].max())
    if min_temp < -60.0 or max_temp > 70.0:
        raise ValueError(
            f"Temperatura del aire fuera de rango físico [-60, 70] °C: [{min_temp}, {max_temp}]."
        )

    min_rh = float(tmy_df["rh_pct"].min())
    max_rh = float(tmy_df["rh_pct"].max())
    if min_rh < 0.0 or max_rh > 100.0:
        raise ValueError(f"Humedad relativa fuera de rango [0, 100] %: [{min_rh}, {max_rh}].")

    location_meta: dict[str, Any] = {
        "latitude_deg": latitude_deg,
        "longitude_deg": longitude_deg,
        "elevation_m": elevation_m,
        "irradiance_time_offset_h": irradiance_time_offset_h,
        "radiation_db": str(meteo_data.get("radiation_db", "UNKNOWN")),
        "meteo_db": str(meteo_data.get("meteo_db", "UNKNOWN")),
    }
    return tmy_df, location_meta


def parse_horizon_profile_compass(payload: dict[str, Any]) -> tuple[np.ndarray, np.ndarray]:
    """Convierte el horizonte DEM de PVGIS (`0° = Sur`) a azimut brújula (`0° = Norte`) con cierre `0°..360°`.

    Fórmula oficial de conversión:
    ``az_compass = (A + 180.0) % 360.0``
    """
    if not isinstance(payload, dict):
        raise ValueError("El payload de horizonte debe ser un diccionario JSON válido.")

    outputs = payload.get("outputs")
    if not isinstance(outputs, dict) or not isinstance(outputs.get("horizon_profile"), list):
        raise ValueError("El payload de horizonte carece de la lista 'outputs.horizon_profile'.")

    raw_points = outputs["horizon_profile"]
    if len(raw_points) < 2:
        raise ValueError(f"El perfil de horizonte debe tener al menos 2 puntos; recibidos {len(raw_points)}.")

    grouped: dict[float, list[float]] = {}
    for idx, pt in enumerate(raw_points):
        if not isinstance(pt, dict) or "A" not in pt or "H_hor" not in pt:
            raise ValueError(f"Punto de horizonte #{idx} inválido: se requieren claves 'A' y 'H_hor'.")
        az_pvgis = _to_finite_float(pt["A"], f"horizon_profile[{idx}].A")
        h_hor = _to_finite_float(pt["H_hor"], f"horizon_profile[{idx}].H_hor")
        if not (-180.0 <= az_pvgis <= 180.0):
            raise ValueError(f"Azimut PVGIS fuera de [-180, 180] en punto #{idx}: {az_pvgis}.")
        if not (0.0 <= h_hor <= 90.0):
            raise ValueError(f"Elevación de horizonte fuera de [0, 90]° en punto #{idx}: {h_hor}.")

        az_compass = (az_pvgis + 180.0) % 360.0
        if np.isclose(az_compass, 360.0, atol=1e-12) or np.isclose(az_compass, 0.0, atol=1e-12):
            az_compass = 0.0
        az_key = round(float(az_compass), 9)
        grouped.setdefault(az_key, []).append(h_hor)

    if len(grouped) < 2:
        raise ValueError("El perfil de horizonte debe contener al menos 2 azimuts brújula distintos.")

    sorted_az = sorted(grouped.keys())
    sorted_h = [float(np.mean(grouped[az])) for az in sorted_az]

    if sorted_az[0] == 0.0:
        az_closed = sorted_az + [360.0]
        h_closed = sorted_h + [sorted_h[0]]
    else:
        # Interpola de forma cíclica el valor en el Norte (0° / 360°) entre el último y el primer punto
        h_at_0 = float(
            np.interp(
                0.0,
                [sorted_az[-1] - 360.0, sorted_az[0]],
                [sorted_h[-1], sorted_h[0]],
            )
        )
        az_closed = [0.0] + sorted_az + [360.0]
        h_closed = [h_at_0] + sorted_h + [h_at_0]

    return np.asarray(az_closed, dtype=float), np.asarray(h_closed, dtype=float)


def interpolate_horizon_elevation_deg(
    solar_azimuth_deg: np.ndarray | pd.Series | float,
    az_compass_grid: np.ndarray,
    horizon_deg_grid: np.ndarray,
) -> np.ndarray:
    """Interpola cíclicamente la elevación del horizonte (grados) para uno o varios azimuts brújula."""
    az_grid = np.asarray(az_compass_grid, dtype=float)
    h_grid = np.asarray(horizon_deg_grid, dtype=float)
    if az_grid.ndim != 1 or h_grid.ndim != 1 or len(az_grid) != len(h_grid) or len(az_grid) < 2:
        raise ValueError("az_compass_grid y horizon_deg_grid deben ser arrays 1D de igual longitud >= 2.")
    if not (np.all(np.isfinite(az_grid)) and np.all(np.isfinite(h_grid))):
        raise ValueError("La malla de horizonte contiene valores no finitos (NaN/inf).")
    if not np.all(np.diff(az_grid) > 0.0):
        raise ValueError("az_compass_grid debe ser estrictamente creciente.")

    az_query = np.asarray(solar_azimuth_deg, dtype=float)
    if not np.all(np.isfinite(az_query)):
        raise ValueError("solar_azimuth_deg contiene valores no finitos (NaN/inf).")

    az_wrapped = np.mod(az_query, 360.0)
    return np.asarray(np.interp(az_wrapped, az_grid, h_grid), dtype=float)


@overload
def adjust_wind_speed_height(
    wind_speed_ref_m_s: float,
    z_ref_m: float = 10.0,
    z_target_m: float = 2.0,
    shear_exponent: float = 0.143,
) -> float: ...


@overload
def adjust_wind_speed_height(
    wind_speed_ref_m_s: pd.Series,
    z_ref_m: float = 10.0,
    z_target_m: float = 2.0,
    shear_exponent: float = 0.143,
) -> pd.Series: ...


@overload
def adjust_wind_speed_height(
    wind_speed_ref_m_s: np.ndarray,
    z_ref_m: float = 10.0,
    z_target_m: float = 2.0,
    shear_exponent: float = 0.143,
) -> np.ndarray: ...


def adjust_wind_speed_height(
    wind_speed_ref_m_s: np.ndarray | pd.Series | float,
    z_ref_m: float = 10.0,
    z_target_m: float = 2.0,
    shear_exponent: float = 0.143,
) -> np.ndarray | pd.Series | float:
    """Ajusta velocidad de viento de altura de referencia a altura de módulo mediante ley potencial.

    Fórmula: ``v_target = v_ref * (z_target_m / z_ref_m) ** shear_exponent``
    """
    z_ref = _to_finite_float(z_ref_m, "z_ref_m")
    z_target = _to_finite_float(z_target_m, "z_target_m")
    alpha = _to_finite_float(shear_exponent, "shear_exponent")

    if z_ref <= 0.0:
        raise ValueError(f"z_ref_m debe ser estrictamente positiva; recibido {z_ref}.")
    if z_target <= 0.0:
        raise ValueError(f"z_target_m debe ser estrictamente positiva; recibido {z_target}.")
    if alpha < 0.0:
        raise ValueError(f"shear_exponent debe ser >= 0.0; recibido {alpha}.")

    factor = (z_target / z_ref) ** alpha

    if isinstance(wind_speed_ref_m_s, pd.Series):
        arr = wind_speed_ref_m_s.to_numpy(dtype=float)
        if not np.all(np.isfinite(arr)):
            raise ValueError("wind_speed_ref_m_s (Series) contiene valores NaN o infinitos.")
        if np.any(arr < 0.0):
            raise ValueError("wind_speed_ref_m_s (Series) no puede contener velocidades negativas.")
        return pd.Series(arr * factor, index=wind_speed_ref_m_s.index, name="wind_speed_2m_m_s")

    if isinstance(wind_speed_ref_m_s, (int, float, np.number)) and not isinstance(wind_speed_ref_m_s, bool):
        val = _to_finite_float(wind_speed_ref_m_s, "wind_speed_ref_m_s")
        if val < 0.0:
            raise ValueError(f"wind_speed_ref_m_s no puede ser negativa; recibido {val}.")
        return float(val * factor)

    arr = np.asarray(wind_speed_ref_m_s, dtype=float)
    if not np.all(np.isfinite(arr)):
        raise ValueError("wind_speed_ref_m_s contiene valores NaN o infinitos.")
    if np.any(arr < 0.0):
        raise ValueError("wind_speed_ref_m_s no puede contener velocidades negativas.")
    return arr * factor


def load_approved_b2_layouts(
    layout_comparison_path: Path,
    allowed_layout_ids: Sequence[str] = ("B2_FIXED", "B2_TRACKER"),
) -> dict[str, LayoutScenarioResult]:
    """Carga exclusivamente los layouts aprobados B2_FIXED y B2_TRACKER rechazando cualquier B1."""
    if not allowed_layout_ids:
        raise ValueError("allowed_layout_ids no puede estar vacío; debe contener B2_FIXED y B2_TRACKER.")

    requested_ids = [str(lid).strip() for lid in allowed_layout_ids]
    for lid in requested_ids:
        if lid.upper().startswith("B1"):
            raise ValueError(
                f"Escenario B1 descartado por decisión vigente del usuario: '{lid}' está prohibido en Fase 3."
            )
        if lid not in _APPROVED_B2_LAYOUT_IDS:
            raise ValueError(
                f"Layout '{lid}' no aprobado para Fase 3. Únicamente se permiten B2_FIXED y B2_TRACKER."
            )

    if set(requested_ids) != _APPROVED_B2_LAYOUT_IDS:
        raise ValueError(
            f"Fase 3 requiere exactamente los layouts B2_FIXED y B2_TRACKER; solicitados: {requested_ids}."
        )

    path = Path(layout_comparison_path)
    if not path.is_file():
        raise ValueError(f"No existe el archivo de comparación de layouts de Fase 2: {path}")

    raw_payload = json.loads(path.read_text(encoding="utf-8"))
    comparison = LayoutComparisonResult.model_validate(raw_payload)
    by_id = {sc.layout_id: sc for sc in comparison.scenarios}

    approved: dict[str, LayoutScenarioResult] = {}
    for lid in ("B2_FIXED", "B2_TRACKER"):
        if lid not in by_id:
            raise ValueError(f"El archivo {path} no contiene el escenario obligatorio '{lid}'.")
        sc = by_id[lid]
        if sc.envelope_scenario.upper() == "B1" or sc.envelope_scenario != "B2":
            raise ValueError(
                f"Escenario B1 descartado por decisión vigente del usuario: "
                f"el layout '{lid}' declara envelope_scenario='{sc.envelope_scenario}' (esperado 'B2')."
            )
        if sc.power_kwp <= 0.0 or sc.power_kwac <= 0.0 or sc.n_modules <= 0 or sc.n_tables <= 0:
            raise ValueError(
                f"Layout '{lid}' inválido: power_kwp={sc.power_kwp}, power_kwac={sc.power_kwac}, "
                f"n_modules={sc.n_modules}, n_tables={sc.n_tables}."
            )
        approved[lid] = sc

    return approved


def load_phase3_inputs(repo_root: Path) -> Phase3LoadedInputs:
    """Carga, normaliza y valida de forma 100 % offline todas las entradas de Fase 3."""
    root = Path(repo_root)
    params_path = root / "config" / "project_params.yaml"
    if not params_path.is_file():
        raise ValueError(f"No existe config/project_params.yaml en {root}")

    params = yaml.safe_load(params_path.read_text(encoding="utf-8")) or {}
    sim_cfg = params.get("simulation_phase3")
    fin_cfg = params.get("financial_defaults")
    if not isinstance(sim_cfg, dict):
        raise ValueError("Falta el bloque obligatorio 'simulation_phase3' en config/project_params.yaml.")
    if not isinstance(fin_cfg, dict) or "lifetime_years" not in fin_cfg:
        raise ValueError("Falta 'financial_defaults.lifetime_years' en config/project_params.yaml.")

    reference_year_utc = int(sim_cfg["reference_year_utc"])
    lifetime_years = int(fin_cfg["lifetime_years"])

    tmy_path = root / TMY_REL_PATH
    horizon_path = root / HORIZON_REL_PATH
    layouts_path = root / LAYOUT_COMPARISON_REL_PATH

    if not tmy_path.is_file():
        raise ValueError(f"No existe el fichero TMY oficial en caché: {tmy_path}")
    if not horizon_path.is_file():
        raise ValueError(f"No existe el fichero de horizonte DEM oficial en caché: {horizon_path}")

    tmy_payload = json.loads(tmy_path.read_text(encoding="utf-8"))
    horizon_payload = json.loads(horizon_path.read_text(encoding="utf-8"))

    tmy_df, location_meta = parse_and_normalize_tmy_payload(
        tmy_payload,
        reference_year_utc=reference_year_utc,
    )
    az_compass_grid, horizon_deg_grid = parse_horizon_profile_compass(horizon_payload)
    layouts_b2 = load_approved_b2_layouts(
        layouts_path,
        allowed_layout_ids=sim_cfg["allowed_layout_ids"],
    )

    # Estadísticas oficiales del perfil de horizonte DEM (49 puntos brutos)
    raw_horizon_points = horizon_payload["outputs"]["horizon_profile"]
    raw_horizon_heights = np.asarray([float(p["H_hor"]) for p in raw_horizon_points], dtype=float)
    horizon_points_count = len(raw_horizon_points)
    horizon_max_deg = float(np.max(raw_horizon_heights))
    horizon_mean_deg = float(np.mean(raw_horizon_heights))

    # Resolución explícita del desfase temporal solar
    offset_mode = str(sim_cfg.get("solar_time_offset_mode", "tmy_irradiance_offset"))
    fallback_offset_h = float(sim_cfg.get("fallback_time_offset_hours", 0.5))
    raw_offset = location_meta.get("irradiance_time_offset_h")

    if offset_mode == "tmy_irradiance_offset" and raw_offset is not None:
        irradiance_time_offset_h = float(raw_offset)
        solar_time_offset_applied_h = irradiance_time_offset_h
        solar_time_offset_justification = (
            f"Desfase satelital oficial PVGIS-SARAH3 ({irradiance_time_offset_h:+.4f} h = "
            f"+{irradiance_time_offset_h * 60.0:.2f} min) aplicado sobre las marcas HH:00 UTC "
            "para alinear la geometría solar G(h) ≈ Gb(n)·cos(θ_z) + Gd(h) sin artefactos de masa de aire."
        )
    else:
        irradiance_time_offset_h = float(raw_offset) if raw_offset is not None else fallback_offset_h
        solar_time_offset_applied_h = fallback_offset_h
        solar_time_offset_justification = (
            f"Desfase de respaldo configurado ({fallback_offset_h:+.4f} h) aplicado por modo "
            f"'{offset_mode}' o ausencia de metadato irradiance_time_offset."
        )

    wind_2m_series = adjust_wind_speed_height(
        tmy_df["wind_speed_10m_m_s"],
        z_ref_m=float(sim_cfg["wind_ref_height_m"]),
        z_target_m=float(sim_cfg["wind_module_height_m"]),
        shear_exponent=float(sim_cfg["wind_shear_exponent"]),
    )

    meteo_summary = MeteoInputSummary(
        tmy_file_path=TMY_REL_PATH,
        horizon_file_path=HORIZON_REL_PATH,
        radiation_db=str(location_meta["radiation_db"]),
        meteo_db=str(location_meta["meteo_db"]),
        latitude_deg=float(location_meta["latitude_deg"]),
        longitude_deg=float(location_meta["longitude_deg"]),
        elevation_m=float(location_meta["elevation_m"]),
        reference_year_utc=reference_year_utc,
        irradiance_time_offset_h=irradiance_time_offset_h,
        solar_time_offset_applied_h=solar_time_offset_applied_h,
        solar_time_offset_justification=solar_time_offset_justification,
        tmy_hours_count=len(tmy_df),
        annual_ghi_kwh_m2=float(tmy_df["ghi_w_m2"].sum() / 1000.0),
        annual_dni_kwh_m2=float(tmy_df["dni_raw_w_m2"].sum() / 1000.0),
        annual_dhi_kwh_m2=float(tmy_df["dhi_w_m2"].sum() / 1000.0),
        temp_air_mean_c=float(tmy_df["temp_air_c"].mean()),
        temp_air_min_c=float(tmy_df["temp_air_c"].min()),
        temp_air_max_c=float(tmy_df["temp_air_c"].max()),
        wind_speed_10m_mean_m_s=float(tmy_df["wind_speed_10m_m_s"].mean()),
        wind_speed_2m_mean_m_s=float(wind_2m_series.mean()),
        horizon_points_count=horizon_points_count,
        horizon_max_deg=horizon_max_deg,
        horizon_mean_deg=horizon_mean_deg,
    )

    return Phase3LoadedInputs(
        tmy_df=tmy_df,
        location_meta=location_meta,
        az_compass_grid=az_compass_grid,
        horizon_deg_grid=horizon_deg_grid,
        layouts_b2=layouts_b2,
        sim_cfg=sim_cfg,
        lifetime_years=lifetime_years,
        meteo_summary=meteo_summary,
    )
