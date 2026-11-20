"""Cliente HTTP con caché atómica, SHA-256 y parsers puros para PVGIS v5.3 JRC (RF-022)."""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timezone
import json
import math
import os
from pathlib import Path
import tempfile
import time
from typing import Any, Callable, Dict, List, Optional, Tuple, Union

import numpy as np
import requests
import yaml

from fv_dani.regulatory.ogc_clients import compute_sha256, save_raw_payload_with_artifact
from fv_dani.schemas import (
    PvgisHorizonPoint,
    PvgisMonthlyEntry,
    PvgisPvcalcSummary,
    PvgisSolarResourceResult,
    PvgisVariableStats,
    RawLayerArtifact,
)


_DEFAULT_HEADERS = {
    "User-Agent": "FV_DANI-SDD-SolarViability/0.1 (Python requests; PVGIS-v5.3)",
    "Accept": "application/json",
}

PVGIS_RAW_FILENAMES: Dict[str, str] = {
    "fixed_optimal": "pvgis_pvcalc_fixed_optimal.json",
    "fixed_design": "pvgis_pvcalc_fixed_design.json",
    "tracker_1axis": "pvgis_pvcalc_tracker_1axis.json",
    "mrcalc": "pvgis_mrcalc_2005_2023.json",
    "printhorizon": "pvgis_printhorizon.json",
    "tmy": "pvgis_tmy_8760h.json",
}


def _format_pvgis_num(value: float) -> Union[int, float]:
    """Formatea valores enteros exactos como int (p. ej. 28.0 -> 28) para query params de PVGIS."""
    num = float(value)
    return int(num) if num.is_integer() else num


def _compass_to_pvgis_aspect(compass_azimuth_deg: float) -> float:
    """Convierte azimut brújula (180°=Sur, 90°=Este, 270°=Oeste) a convención PVGIS (0°=Sur)."""
    return ((float(compass_azimuth_deg) - 180.0 + 180.0) % 360.0) - 180.0


def _parse_optional_float(value: Any) -> Optional[float]:
    """Convierte números o strings numéricos a float, normalizando '-', 'N/A' y None a None."""
    if value is None:
        return None
    if isinstance(value, bool):
        raise ValueError(f"Valor booleano no válido como numérico: {value!r}")
    if isinstance(value, (int, float)):
        num = float(value)
        if not math.isfinite(num):
            raise ValueError(f"Valor numérico no finito: {value!r}")
        return num
    if isinstance(value, str):
        cleaned = value.strip()
        if cleaned in ("", "-", "N/A", "n/a", "NA", "null", "None"):
            return None
        num = float(cleaned)
        if not math.isfinite(num):
            raise ValueError(f"Valor numérico no finito: {value!r}")
        return num
    raise ValueError(f"Tipo no convertible a float: {type(value).__name__} ({value!r})")


def _parse_required_float(value: Any, field_name: str) -> float:
    """Convierte un campo numérico obligatorio a float o lanza ValueError explícito."""
    parsed = _parse_optional_float(value)
    if parsed is None:
        raise ValueError(f"Campo numérico obligatorio '{field_name}' ausente o inválido: {value!r}")
    return parsed


def _validate_pvgis_payload_dict(payload: Any, context: str = "") -> Dict[str, Any]:
    """Verifica que el payload JSON de PVGIS sea un dict válido sin errores y con bloque 'outputs'."""
    ctx = f" [{context}]" if context else ""
    if not isinstance(payload, dict):
        raise RuntimeError(f"Respuesta PVGIS no es un objeto JSON{ctx}.")
    if payload.get("error") is not None:
        raise RuntimeError(f"Error en respuesta PVGIS{ctx}: {payload['error']}")
    status_val = payload.get("status")
    if isinstance(status_val, (int, float)) and not isinstance(status_val, bool) and status_val >= 400:
        detail = payload.get("message") or payload
        raise RuntimeError(f"Error PVGIS status={status_val}{ctx}: {detail}")
    outputs = payload.get("outputs")
    if not isinstance(outputs, dict):
        detail = payload.get("message") or "falta clave 'outputs'"
        raise RuntimeError(f"Respuesta PVGIS inválida sin bloque 'outputs'{ctx}: {detail}")
    return payload


def _validate_pvgis_json_bytes(raw_bytes: bytes, context: str = "") -> Dict[str, Any]:
    """Detecta respuestas vacías, HTML/XML de error, JSON corrupto o payloads sin 'outputs'."""
    ctx = f" [{context}]" if context else ""
    stripped = raw_bytes.lstrip()
    if not stripped:
        raise RuntimeError(f"Respuesta vacía recibida de PVGIS{ctx}.")
    if stripped.startswith(b"<"):
        snippet = stripped[:250].decode("utf-8", errors="replace")
        raise RuntimeError(f"Respuesta HTML/XML inesperada de PVGIS{ctx}: {snippet}")
    try:
        payload = json.loads(raw_bytes.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"JSON malformado recibido de PVGIS{ctx}: {exc}") from exc
    return _validate_pvgis_payload_dict(payload, context=context)


def parse_pvgis_pvcalc_json(
    payload: Dict[str, Any],
    config_id: str,
    mounting_key: str,
) -> PvgisPvcalcSummary:
    """Parsea una respuesta JSON de PVGIS PVcalc para 'fixed' o 'inclined_axis' (100 % offline)."""
    data = _validate_pvgis_payload_dict(payload, context=f"PVcalc/{config_id}")
    inputs = data.get("inputs") or {}
    meteo_data = inputs.get("meteo_data") or {}
    radiation_db = str(meteo_data.get("radiation_db") or "PVGIS-SARAH3")

    mounting_system = inputs.get("mounting_system") or {}
    mounting_cfg = mounting_system.get(mounting_key)
    if not isinstance(mounting_cfg, dict):
        raise ValueError(
            f"Falta inputs.mounting_system[{mounting_key!r}] en PVcalc '{config_id}'."
        )

    slope_node = mounting_cfg.get("slope")
    slope_raw = slope_node.get("value") if isinstance(slope_node, dict) else slope_node
    slope_deg = _parse_required_float(slope_raw, f"mounting_system.{mounting_key}.slope")

    azimuth_node = mounting_cfg.get("azimuth")
    azimuth_raw = azimuth_node.get("value") if isinstance(azimuth_node, dict) else azimuth_node
    azimuth_deg = _parse_optional_float(azimuth_raw)

    outputs = data["outputs"]
    totals_block = outputs.get("totals")
    if not isinstance(totals_block, dict) or not isinstance(totals_block.get(mounting_key), dict):
        raise ValueError(
            f"Falta outputs.totals[{mounting_key!r}] en PVcalc '{config_id}'."
        )
    totals = totals_block[mounting_key]

    e_y_kwh_kwp = _parse_required_float(totals.get("E_y"), "E_y")
    h_i_y_kwh_m2 = _parse_required_float(totals.get("H(i)_y"), "H(i)_y")
    sd_y_kwh_kwp = _parse_optional_float(totals.get("SD_y"))
    loss_aoi_pct = _parse_required_float(totals.get("l_aoi"), "l_aoi")
    loss_spectral_pct = _parse_optional_float(totals.get("l_spec"))
    loss_temp_irrad_pct = _parse_required_float(totals.get("l_tg"), "l_tg")
    loss_total_pct = _parse_required_float(totals.get("l_total"), "l_total")

    monthly_block = outputs.get("monthly")
    raw_monthly = monthly_block.get(mounting_key) if isinstance(monthly_block, dict) else None
    if not isinstance(raw_monthly, list) or len(raw_monthly) != 12:
        got_len = len(raw_monthly) if isinstance(raw_monthly, list) else type(raw_monthly).__name__
        raise ValueError(
            f"PVcalc '{config_id}' ({mounting_key}) requiere exactamente 12 meses; recibido: {got_len}."
        )

    entries_by_month: Dict[int, PvgisMonthlyEntry] = {}
    for row in raw_monthly:
        if not isinstance(row, dict) or "month" not in row:
            raise ValueError(f"Registro mensual inválido en PVcalc '{config_id}': {row!r}")
        month_num = int(row["month"])
        if month_num in entries_by_month:
            raise ValueError(f"Mes duplicado ({month_num}) en PVcalc '{config_id}'.")
        entries_by_month[month_num] = PvgisMonthlyEntry(
            month=month_num,
            e_m_kwh_kwp=_parse_required_float(row.get("E_m"), "E_m"),
            h_i_m_kwh_m2=_parse_required_float(row.get("H(i)_m"), "H(i)_m"),
            sd_m_kwh_kwp=_parse_optional_float(row.get("SD_m")),
        )

    if set(entries_by_month.keys()) != set(range(1, 13)):
        raise ValueError(
            f"PVcalc '{config_id}' no cubre los 12 meses 1..12: {sorted(entries_by_month.keys())}."
        )

    monthly_sorted = [entries_by_month[m] for m in range(1, 13)]
    return PvgisPvcalcSummary(
        config_id=config_id,
        mounting_type=mounting_key,
        radiation_db=radiation_db,
        slope_deg=slope_deg,
        azimuth_deg=azimuth_deg,
        e_y_kwh_kwp=e_y_kwh_kwp,
        h_i_y_kwh_m2=h_i_y_kwh_m2,
        sd_y_kwh_kwp=sd_y_kwh_kwp,
        loss_aoi_pct=loss_aoi_pct,
        loss_spectral_pct=loss_spectral_pct,
        loss_temp_irrad_pct=loss_temp_irrad_pct,
        loss_total_pct=loss_total_pct,
        monthly=monthly_sorted,
    )


def parse_pvgis_mrcalc_json(
    payload: Dict[str, Any],
    *,
    expected_start_year: Optional[int] = None,
    expected_end_year: Optional[int] = None,
) -> Tuple[PvgisVariableStats, PvgisVariableStats, PvgisVariableStats, PvgisVariableStats]:
    """Agrupa series mensuales MRcalc en totales anuales y calcula media/desviación muestral (ddof=1)."""
    data = _validate_pvgis_payload_dict(payload, context="MRcalc")
    raw_monthly = data["outputs"].get("monthly")
    if not isinstance(raw_monthly, list) or not raw_monthly:
        raise ValueError("MRcalc outputs.monthly debe ser una lista no vacía.")

    by_year: Dict[int, Dict[int, Dict[str, Any]]] = defaultdict(dict)
    for row in raw_monthly:
        if not isinstance(row, dict) or "year" not in row or "month" not in row:
            raise ValueError(f"Fila inválida en MRcalc outputs.monthly: {row!r}")
        yr = int(row["year"])
        mo = int(row["month"])
        if mo < 1 or mo > 12:
            raise ValueError(f"Mes fuera de rango (1..12) en MRcalc: {mo}")
        if mo in by_year[yr]:
            raise ValueError(f"Mes duplicado ({yr}-{mo:02d}) en MRcalc.")
        by_year[yr][mo] = row

    years = sorted(by_year.keys())
    for yr in years:
        if set(by_year[yr].keys()) != set(range(1, 13)):
            raise ValueError(
                f"Año {yr} incompleto en MRcalc: se requieren exactamente los 12 meses (1..12), "
                f"encontrados {sorted(by_year[yr].keys())}."
            )

    if len(years) < 2:
        raise ValueError(
            "MRcalc requiere al menos 2 años completos para calcular la desviación estándar muestral (ddof=1)."
        )

    if expected_start_year is not None and expected_end_year is not None:
        expected_years = set(range(expected_start_year, expected_end_year + 1))
        if set(years) != expected_years:
            raise ValueError(
                f"Serie MRcalc incompleta: esperados {expected_start_year}-{expected_end_year}, "
                f"obtenidos {years[0]}-{years[-1]} ({len(years)} años)."
            )

    variables = (
        ("GHI", "H(h)_m"),
        ("GII_opt", "H(i_opt)_m"),
        ("GII_design", "H(i)_m"),
        ("DNI", "Hb(n)_m"),
    )
    stats_out: List[PvgisVariableStats] = []
    for var_name, field_key in variables:
        annual_totals = np.array(
            [
                sum(_parse_required_float(by_year[yr][mo].get(field_key), field_key) for mo in range(1, 13))
                for yr in years
            ],
            dtype=float,
        )
        mean_val = float(np.mean(annual_totals))
        std_val = float(np.std(annual_totals, ddof=1))
        std_pct = (std_val / mean_val * 100.0) if mean_val > 0.0 else 0.0
        stats_out.append(
            PvgisVariableStats(
                variable_name=var_name,
                years_count=len(years),
                start_year=years[0],
                end_year=years[-1],
                mean_kwh_m2_yr=mean_val,
                std_kwh_m2_yr=std_val,
                std_pct=std_pct,
                min_kwh_m2_yr=float(np.min(annual_totals)),
                max_kwh_m2_yr=float(np.max(annual_totals)),
            )
        )

    return stats_out[0], stats_out[1], stats_out[2], stats_out[3]


def parse_pvgis_horizon_json(payload: Dict[str, Any]) -> List[PvgisHorizonPoint]:
    """Parsea el perfil de horizonte topográfico DEM 360° de PVGIS printhorizon (100 % offline)."""
    data = _validate_pvgis_payload_dict(payload, context="printhorizon")
    raw_profile = data["outputs"].get("horizon_profile")
    if not isinstance(raw_profile, list) or len(raw_profile) == 0:
        raise ValueError("printhorizon outputs.horizon_profile debe contener al menos un punto.")

    points: List[PvgisHorizonPoint] = []
    for item in raw_profile:
        if not isinstance(item, dict) or "A" not in item or "H_hor" not in item:
            raise ValueError(f"Punto de horizonte inválido (faltan 'A' o 'H_hor'): {item!r}")
        points.append(
            PvgisHorizonPoint(
                azimuth_deg=_parse_required_float(item["A"], "A"),
                horizon_height_deg=_parse_required_float(item["H_hor"], "H_hor"),
            )
        )
    return points


def parse_pvgis_tmy_json(payload: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Valida y extrae la serie horaria TMY exigiendo exactamente 8.760 registros (100 % offline)."""
    data = _validate_pvgis_payload_dict(payload, context="tmy")
    tmy_hourly = data["outputs"].get("tmy_hourly")
    if not isinstance(tmy_hourly, list):
        raise ValueError("TMY outputs.tmy_hourly debe ser una lista.")
    if len(tmy_hourly) != 8760:
        raise ValueError(
            f"TMY incompleto o inválido: se requieren exactamente 8760 horas, recibidas {len(tmy_hourly)}."
        )
    if not all(isinstance(row, dict) for row in tmy_hourly):
        raise ValueError("Todas las filas de TMY outputs.tmy_hourly deben ser diccionarios.")
    return tmy_hourly


def _http_get_pvgis(
    url: str,
    params: Dict[str, Any],
    *,
    timeout: int = 45,
    max_retries: int = 3,
    retry_backoff_s: float = 1.0,
) -> requests.Response:
    """Ejecuta HTTP GET contra PVGIS con reintentos en 5xx/429 y fallo inmediato en 4xx."""
    last_exc: Optional[Exception] = None
    for attempt in range(1, max_retries + 1):
        try:
            resp = requests.get(url, params=params, headers=_DEFAULT_HEADERS, timeout=timeout)
            status_code = int(resp.status_code)
            if 400 <= status_code < 500 and status_code not in (408, 429):
                raise RuntimeError(
                    f"Error HTTP {status_code} de PVGIS al consultar {url}: {resp.text[:300]}"
                )
            resp.raise_for_status()
            if status_code >= 400:
                raise requests.HTTPError(f"Error HTTP {status_code}", response=resp)
            return resp
        except RuntimeError:
            raise
        except Exception as exc:
            last_exc = exc
            if attempt < max_retries and retry_backoff_s > 0.0:
                time.sleep(retry_backoff_s * attempt)
    raise RuntimeError(
        f"Error al consultar PVGIS ({url}) tras {max_retries} intentos: {last_exc}"
    ) from last_exc


def _resolve_relative_path(path: Path, repo_root: Optional[Path]) -> str:
    """Devuelve ruta POSIX relativa a repo_root si está contenida en él."""
    if repo_root is not None:
        resolved_path = path.resolve()
        resolved_root = repo_root.resolve()
        if resolved_path.is_relative_to(resolved_root):
            return resolved_path.relative_to(resolved_root).as_posix()
    return path.as_posix()


def _fetch_and_cache_pvgis_json(
    url: str,
    params: Dict[str, Any],
    output_path: Path,
    layer_key: str,
    layer_name: str,
    count_validator: Callable[[Dict[str, Any]], int],
    *,
    force_refresh: bool = False,
    repo_root: Optional[Path] = None,
    timeout: int = 45,
    max_retries: int = 3,
) -> Tuple[Dict[str, Any], RawLayerArtifact]:
    """Lee payload PVGIS desde caché recalculando SHA-256 o descarga, valida y guarda atómicamente."""
    if output_path.is_file() and output_path.stat().st_size > 2 and not force_refresh:
        cached_bytes = output_path.read_bytes()
        payload = _validate_pvgis_json_bytes(cached_bytes, context=layer_key)
        feature_count = count_validator(payload)
        artifact = RawLayerArtifact(
            layer_key=layer_key,
            layer_name=layer_name,
            source_agency="PVGIS_JRC",
            service_type="REST_JSON",
            endpoint_url=url,
            raw_file_path=_resolve_relative_path(output_path, repo_root),
            sha256=compute_sha256(output_path),
            downloaded_at_utc=datetime.fromtimestamp(
                output_path.stat().st_mtime,
                tz=timezone.utc,
            ).isoformat(),
            http_status=200,
            feature_count=feature_count,
        )
        return payload, artifact

    resp = _http_get_pvgis(url, params=params, timeout=timeout, max_retries=max_retries)
    payload = _validate_pvgis_json_bytes(resp.content, context=layer_key)
    # Validación estructural previa a persistir: nunca cachear TMY truncado o series inválidas.
    feature_count = count_validator(payload)

    artifact = save_raw_payload_with_artifact(
        raw_bytes=resp.content,
        output_path=output_path,
        layer_key=layer_key,
        layer_name=layer_name,
        source_agency="PVGIS_JRC",
        service_type="REST_JSON",
        endpoint_url=url,
        http_status=int(resp.status_code),
        feature_count=feature_count,
        repo_root=repo_root,
    )
    return payload, artifact


def _write_text_atomic(output_path: Path, text_content: str) -> None:
    """Escribe un archivo de texto de forma atómica (temporal + fsync + os.replace)."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path: Optional[Path] = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=output_path.parent,
            prefix=f".{output_path.name}.",
            suffix=".tmp",
            delete=False,
        ) as tmp_file:
            tmp_path = Path(tmp_file.name)
            tmp_file.write(text_content)
            tmp_file.flush()
            os.fsync(tmp_file.fileno())
        os.replace(tmp_path, output_path)
    except Exception:
        if tmp_path is not None and tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise


def run_pvgis_resource_assessment(
    repo_root: Path,
    force_refresh: bool = False,
) -> PvgisSolarResourceResult:
    """Ejecuta la consulta completa PVGIS v5.3 (PVcalc, MRcalc, printhorizon, TMY) y guarda resultados."""
    params_path = repo_root / "config" / "project_params.yaml"
    catalog_path = repo_root / "config" / "wfs_wms_catalog.yaml"
    phase0_path = repo_root / "data" / "processed" / "phase0_summary.json"

    params_cfg = yaml.safe_load(params_path.read_text(encoding="utf-8")) or {}
    catalog_cfg = yaml.safe_load(catalog_path.read_text(encoding="utf-8")) or {}
    phase0_data = json.loads(phase0_path.read_text(encoding="utf-8"))

    eng_cfg = params_cfg["engineering_phase2"]
    pvgis_urls = catalog_cfg["services"]["pvgis"]
    parcel_cfg = phase0_data["parcel"]

    lat = float(parcel_cfg["centroid_epsg4326_lat"])
    lon = float(parcel_cfg["centroid_epsg4326_lon"])

    raddatabase = str(eng_cfg["pvgis_raddatabase"])
    loss_pct = _format_pvgis_num(float(eng_cfg["pvgis_system_loss_pct"]))
    fixed_tilt = _format_pvgis_num(float(eng_cfg["fixed_tilt_design_deg"]))
    fixed_aspect = _format_pvgis_num(_compass_to_pvgis_aspect(float(eng_cfg["fixed_azimuth_deg"])))
    tracker_axis_angle = _format_pvgis_num(float(eng_cfg["tracker_axis_tilt_deg"]))
    start_year = int(eng_cfg["pvgis_start_year"])
    end_year = int(eng_cfg["pvgis_end_year"])

    raw_dir = repo_root / "data" / "raw" / "phase2" / "pvgis"
    processed_path = repo_root / "data" / "processed" / "phase2_pvgis_resource.json"

    # 1. PVcalc: estructura fija con inclinación y azimut óptimos
    opt_payload, opt_art = _fetch_and_cache_pvgis_json(
        url=pvgis_urls["pvcalc"],
        params={
            "lat": lat,
            "lon": lon,
            "peakpower": 1,
            "loss": loss_pct,
            "pvtechchoice": "crystSi",
            "mountingplace": "free",
            "raddatabase": raddatabase,
            "usehorizon": 1,
            "optimalangles": 1,
            "outputformat": "json",
        },
        output_path=raw_dir / PVGIS_RAW_FILENAMES["fixed_optimal"],
        layer_key="pvgis_pvcalc_fixed_optimal",
        layer_name="PVGIS v5.3 PVcalc Fixed Optimal",
        count_validator=lambda p: len(parse_pvgis_pvcalc_json(p, "fixed_optimal", "fixed").monthly),
        force_refresh=force_refresh,
        repo_root=repo_root,
    )
    fixed_optimal = parse_pvgis_pvcalc_json(opt_payload, "fixed_optimal", "fixed")

    # 2. PVcalc: estructura fija con inclinación de diseño (28°, Sur aspect=0°)
    design_payload, design_art = _fetch_and_cache_pvgis_json(
        url=pvgis_urls["pvcalc"],
        params={
            "lat": lat,
            "lon": lon,
            "peakpower": 1,
            "loss": loss_pct,
            "pvtechchoice": "crystSi",
            "mountingplace": "free",
            "raddatabase": raddatabase,
            "usehorizon": 1,
            "angle": fixed_tilt,
            "aspect": fixed_aspect,
            "outputformat": "json",
        },
        output_path=raw_dir / PVGIS_RAW_FILENAMES["fixed_design"],
        layer_key="pvgis_pvcalc_fixed_design",
        layer_name="PVGIS v5.3 PVcalc Fixed Design",
        count_validator=lambda p: len(parse_pvgis_pvcalc_json(p, "fixed_design", "fixed").monthly),
        force_refresh=force_refresh,
        repo_root=repo_root,
    )
    fixed_design = parse_pvgis_pvcalc_json(design_payload, "fixed_design", "fixed")

    # 3. PVcalc: seguidor horizontal a 1 eje N-S (inclined_axis=1, inclined_axisangle=0)
    tracker_payload, tracker_art = _fetch_and_cache_pvgis_json(
        url=pvgis_urls["pvcalc"],
        params={
            "lat": lat,
            "lon": lon,
            "peakpower": 1,
            "loss": loss_pct,
            "pvtechchoice": "crystSi",
            "mountingplace": "free",
            "raddatabase": raddatabase,
            "usehorizon": 1,
            "inclined_axis": 1,
            "inclined_axisangle": tracker_axis_angle,
            "outputformat": "json",
        },
        output_path=raw_dir / PVGIS_RAW_FILENAMES["tracker_1axis"],
        layer_key="pvgis_pvcalc_tracker_1axis",
        layer_name="PVGIS v5.3 PVcalc Tracker 1-Axis",
        count_validator=lambda p: len(parse_pvgis_pvcalc_json(p, "tracker_1axis", "inclined_axis").monthly),
        force_refresh=force_refresh,
        repo_root=repo_root,
    )
    tracker_1axis = parse_pvgis_pvcalc_json(tracker_payload, "tracker_1axis", "inclined_axis")

    # 4. MRcalc: serie multianual 2005-2023 (GHI, GII_opt, GII_design, DNI)
    mrcalc_payload, mrcalc_art = _fetch_and_cache_pvgis_json(
        url=pvgis_urls["mrcalc"],
        params={
            "lat": lat,
            "lon": lon,
            "horirrad": 1,
            "optrad": 1,
            "selectrad": 1,
            "angle": fixed_tilt,
            "aspect": fixed_aspect,
            "mr_dni": 1,
            "startyear": start_year,
            "endyear": end_year,
            "raddatabase": raddatabase,
            "usehorizon": 1,
            "outputformat": "json",
        },
        output_path=raw_dir / PVGIS_RAW_FILENAMES["mrcalc"],
        layer_key="pvgis_mrcalc_2005_2023",
        layer_name="PVGIS v5.3 MRcalc 2005-2023",
        count_validator=lambda p: (
            parse_pvgis_mrcalc_json(p, expected_start_year=start_year, expected_end_year=end_year)[0].years_count
            * 12
        ),
        force_refresh=force_refresh,
        repo_root=repo_root,
    )
    mrcalc_ghi, mrcalc_gii_opt, mrcalc_gii_design, mrcalc_dni = parse_pvgis_mrcalc_json(
        mrcalc_payload,
        expected_start_year=start_year,
        expected_end_year=end_year,
    )

    # 5. printhorizon: perfil de horizonte DEM 360°
    horizon_payload, horizon_art = _fetch_and_cache_pvgis_json(
        url=pvgis_urls["printhorizon"],
        params={
            "lat": lat,
            "lon": lon,
            "outputformat": "json",
        },
        output_path=raw_dir / PVGIS_RAW_FILENAMES["printhorizon"],
        layer_key="pvgis_printhorizon",
        layer_name="PVGIS v5.3 Horizon Profile DEM",
        count_validator=lambda p: len(parse_pvgis_horizon_json(p)),
        force_refresh=force_refresh,
        repo_root=repo_root,
    )
    horizon_profile = parse_pvgis_horizon_json(horizon_payload)
    horizon_heights = [pt.horizon_height_deg for pt in horizon_profile]

    # 6. TMY: Año Meteorológico Típico de 8.760 horas
    tmy_payload, tmy_art = _fetch_and_cache_pvgis_json(
        url=pvgis_urls["tmy"],
        params={
            "lat": lat,
            "lon": lon,
            "usehorizon": 1,
            "outputformat": "json",
        },
        output_path=raw_dir / PVGIS_RAW_FILENAMES["tmy"],
        layer_key="pvgis_tmy_8760h",
        layer_name="PVGIS v5.3 TMY 8760h",
        count_validator=lambda p: len(parse_pvgis_tmy_json(p)),
        force_refresh=force_refresh,
        repo_root=repo_root,
    )
    tmy_rows = parse_pvgis_tmy_json(tmy_payload)

    elevation_pvgis_m = _parse_optional_float(
        ((design_payload.get("inputs") or {}).get("location") or {}).get("elevation")
    )

    result = PvgisSolarResourceResult(
        latitude_deg=lat,
        longitude_deg=lon,
        elevation_pvgis_m=elevation_pvgis_m,
        radiation_db=fixed_design.radiation_db,
        fixed_optimal=fixed_optimal,
        fixed_design=fixed_design,
        tracker_1axis=tracker_1axis,
        mrcalc_ghi=mrcalc_ghi,
        mrcalc_gii_opt=mrcalc_gii_opt,
        mrcalc_gii_design=mrcalc_gii_design,
        mrcalc_dni=mrcalc_dni,
        horizon_points_count=len(horizon_profile),
        horizon_max_deg=float(max(horizon_heights)),
        horizon_mean_deg=float(np.mean(horizon_heights)),
        horizon_profile=horizon_profile,
        tmy_hours_count=len(tmy_rows),
        tmy_file_path=tmy_art.raw_file_path,
        raw_artifacts=[
            opt_art,
            design_art,
            tracker_art,
            mrcalc_art,
            horizon_art,
            tmy_art,
        ],
    )

    _write_text_atomic(processed_path, result.model_dump_json(indent=2) + "\n")
    return result


if __name__ == "__main__":
    repo = Path(__file__).resolve().parents[3]
    summary = run_pvgis_resource_assessment(repo, force_refresh=False)
    print(
        f"PVGIS v5.3 OK: fixed_opt={summary.fixed_optimal.e_y_kwh_kwp:.2f} | "
        f"fixed_design={summary.fixed_design.e_y_kwh_kwp:.2f} | "
        f"tracker_1axis={summary.tracker_1axis.e_y_kwh_kwp:.2f} kWh/kWp | "
        f"TMY={summary.tmy_hours_count} h"
    )
