"""Tests TDD (unitarios offline + integración real PVGIS v5.3) para T2.4: RF-022."""

from __future__ import annotations

import json
from pathlib import Path
import shutil
from typing import Any, Dict, List
from unittest.mock import MagicMock

import numpy as np
import pytest
import requests

from fv_dani.engineering.pvgis_client import (
    parse_pvgis_horizon_json,
    parse_pvgis_mrcalc_json,
    parse_pvgis_pvcalc_json,
    parse_pvgis_tmy_json,
    run_pvgis_resource_assessment,
)
from fv_dani.regulatory.ogc_clients import compute_sha256
from fv_dani.schemas import PvgisSolarResourceResult


REPO_ROOT = Path(__file__).resolve().parent.parent


# ---------------------------------------------------------------------------
# Builders de payloads sintéticos PVGIS v5.3 (100 % offline)
# ---------------------------------------------------------------------------


def _sample_pvcalc_fixed_payload(
    *,
    slope: float = 28.0,
    azimuth: Any = 0,
    l_spec: Any = "0.62",
    n_months: int = 12,
    radiation_db: str = "PVGIS-SARAH3",
) -> Dict[str, Any]:
    monthly = [
        {
            "month": m,
            "E_d": 4.3,
            "E_m": 130.0 + m,
            "H(i)_d": 5.5,
            "H(i)_m": 165.0 + m,
            "SD_m": 10.0,
        }
        for m in range(1, n_months + 1)
    ]
    return {
        "inputs": {
            "location": {"latitude": 39.945692, "longitude": -0.68103, "elevation": 915.0},
            "meteo_data": {"radiation_db": radiation_db, "use_horizon": True},
            "mounting_system": {
                "fixed": {
                    "slope": {"value": slope, "optimal": False},
                    "azimuth": {"value": azimuth, "optimal": False},
                    "type": "free-standing",
                }
            },
        },
        "outputs": {
            "monthly": {"fixed": monthly},
            "totals": {
                "fixed": {
                    "E_d": 4.34,
                    "E_m": 131.91,
                    "E_y": 1582.93,
                    "H(i)_d": 5.55,
                    "H(i)_m": 168.89,
                    "H(i)_y": 2026.72,
                    "SD_m": 4.61,
                    "SD_y": 55.36,
                    "l_aoi": -2.73,
                    "l_spec": l_spec,
                    "l_tg": -7.20,
                    "l_total": -21.90,
                }
            },
        },
    }


def _sample_pvcalc_tracker_payload(*, l_spec: Any = "N/A") -> Dict[str, Any]:
    monthly_fixed = [
        {"month": m, "E_d": 3.5, "E_m": 110.0, "H(i)_d": 4.7, "H(i)_m": 143.0, "SD_m": 6.0}
        for m in range(1, 13)
    ]
    monthly_axis = [
        {"month": m, "E_d": 5.2, "E_m": 159.0, "H(i)_d": 6.6, "H(i)_m": 202.0, "SD_m": 12.0}
        for m in range(1, 13)
    ]
    return {
        "inputs": {
            "location": {"latitude": 39.945692, "longitude": -0.68103, "elevation": 915.0},
            "meteo_data": {"radiation_db": "PVGIS-SARAH3", "use_horizon": True},
            "mounting_system": {
                "fixed": {"slope": {"value": 0, "optimal": False}, "azimuth": {"value": 0, "optimal": False}},
                "inclined_axis": {
                    "slope": {"value": 0, "optimal": False},
                    "azimuth": {"value": "-", "optimal": "-"},
                },
            },
        },
        "outputs": {
            "monthly": {"fixed": monthly_fixed, "inclined_axis": monthly_axis},
            "totals": {
                "fixed": {
                    "E_d": 3.65,
                    "E_m": 110.91,
                    "E_y": 1330.98,
                    "H(i)_d": 4.72,
                    "H(i)_m": 143.64,
                    "H(i)_y": 1723.67,
                    "SD_m": 3.26,
                    "SD_y": 39.07,
                    "l_aoi": -3.90,
                    "l_spec": "0.48",
                    "l_tg": -7.01,
                    "l_total": -22.78,
                },
                "inclined_axis": {
                    "E_d": 5.26,
                    "E_m": 159.95,
                    "E_y": 1919.42,
                    "H(i)_d": 6.66,
                    "H(i)_m": 202.43,
                    "H(i)_y": 2429.15,
                    "SD_m": 5.74,
                    "SD_y": 68.90,
                    "l_aoi": -1.71,
                    "l_spec": l_spec,
                    "l_tg": -7.02,
                    "l_total": -20.98,
                },
            },
        },
    }


def _sample_mrcalc_payload(start_year: int = 2005, end_year: int = 2023) -> Dict[str, Any]:
    rows: List[Dict[str, Any]] = []
    for idx, yr in enumerate(range(start_year, end_year + 1)):
        factor = 1.0 + (idx - (end_year - start_year) / 2.0) * 0.01
        for m in range(1, 13):
            rows.append(
                {
                    "year": yr,
                    "month": m,
                    "H(h)_m": round(140.0 * factor, 4),
                    "H(i_opt)_m": round(170.0 * factor, 4),
                    "H(i)_m": round(168.0 * factor, 4),
                    "Hb(n)_m": round(160.0 * factor, 4),
                }
            )
    return {
        "inputs": {"location": {"latitude": 39.945692, "longitude": -0.68103, "elevation": 915.0}},
        "outputs": {"monthly": rows},
    }


def _sample_horizon_payload() -> Dict[str, Any]:
    return {
        "inputs": {"location": {"latitude": 39.945692, "longitude": -0.68103, "elevation": 915.0}},
        "outputs": {
            "horizon_profile": [
                {"A": -180.0, "H_hor": 4.2},
                {"A": -90.0, "H_hor": 6.8},
                {"A": 0.0, "H_hor": 1.5},
                {"A": 90.0, "H_hor": 5.1},
                {"A": 180.0, "H_hor": 4.2},
            ]
        },
    }


def _sample_tmy_payload(n_hours: int = 8760) -> Dict[str, Any]:
    return {
        "inputs": {"location": {"latitude": 39.945692, "longitude": -0.68103, "elevation": 915.0}},
        "outputs": {
            "tmy_hourly": [
                {
                    "time(UTC)": f"20160101:{h % 24:02d}00",
                    "T2m": 12.5,
                    "RH": 60.0,
                    "G(h)": 300.0 if 7 <= (h % 24) <= 17 else 0.0,
                    "Gb(n)": 450.0 if 7 <= (h % 24) <= 17 else 0.0,
                    "Gd(h)": 100.0 if 7 <= (h % 24) <= 17 else 0.0,
                    "IR(h)": 320.0,
                    "WS10m": 2.5,
                    "WD10m": 180.0,
                    "SP": 91500.0,
                }
                for h in range(n_hours)
            ]
        },
    }


def _setup_tmp_repo(tmp_path: Path) -> Path:
    (tmp_path / "config").mkdir(parents=True, exist_ok=True)
    (tmp_path / "data" / "processed").mkdir(parents=True, exist_ok=True)
    shutil.copy(REPO_ROOT / "config" / "project_params.yaml", tmp_path / "config" / "project_params.yaml")
    shutil.copy(REPO_ROOT / "config" / "wfs_wms_catalog.yaml", tmp_path / "config" / "wfs_wms_catalog.yaml")
    shutil.copy(
        REPO_ROOT / "data" / "processed" / "phase0_summary.json",
        tmp_path / "data" / "processed" / "phase0_summary.json",
    )
    return tmp_path


def _mock_http_response(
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
        resp.raise_for_status.side_effect = requests.HTTPError(f"HTTP {status_code}", response=resp)
    else:
        resp.raise_for_status.return_value = None
    return resp


# ---------------------------------------------------------------------------
# Tests unitarios puros (100 % offline)
# ---------------------------------------------------------------------------


@pytest.mark.rf("RF-022")
def test_parse_pvgis_pvcalc_fixed_and_inclined_axis_with_edge_cases() -> None:
    """Valida parse_pvgis_pvcalc_json para fixed e inclined_axis (l_spec str/'N/A', azimuth='-', 12 meses)."""
    # 1) Estructura fija de diseño con l_spec string numérico
    fixed_payload = _sample_pvcalc_fixed_payload(slope=28.0, azimuth=0, l_spec="0.62")
    res_fixed = parse_pvgis_pvcalc_json(fixed_payload, config_id="fixed_design", mounting_key="fixed")
    assert res_fixed.config_id == "fixed_design"
    assert res_fixed.mounting_type == "fixed"
    assert res_fixed.radiation_db == "PVGIS-SARAH3"
    assert res_fixed.slope_deg == pytest.approx(28.0)
    assert res_fixed.azimuth_deg == pytest.approx(0.0)
    assert res_fixed.e_y_kwh_kwp == pytest.approx(1582.93)
    assert res_fixed.h_i_y_kwh_m2 == pytest.approx(2026.72)
    assert res_fixed.sd_y_kwh_kwp == pytest.approx(55.36)
    assert res_fixed.loss_aoi_pct == pytest.approx(-2.73)
    assert res_fixed.loss_spectral_pct == pytest.approx(0.62)
    assert res_fixed.loss_temp_irrad_pct == pytest.approx(-7.20)
    assert res_fixed.loss_total_pct == pytest.approx(-21.90)
    assert len(res_fixed.monthly) == 12
    assert [m.month for m in res_fixed.monthly] == list(range(1, 13))

    # 2) Seguidor 1 eje: debe leer totals["inclined_axis"] y monthly["inclined_axis"], azimuth="-" -> None, l_spec="N/A" -> None
    tracker_payload = _sample_pvcalc_tracker_payload(l_spec="N/A")
    res_tracker = parse_pvgis_pvcalc_json(
        tracker_payload,
        config_id="tracker_1axis",
        mounting_key="inclined_axis",
    )
    assert res_tracker.config_id == "tracker_1axis"
    assert res_tracker.mounting_type == "inclined_axis"
    assert res_tracker.slope_deg == pytest.approx(0.0)
    assert res_tracker.azimuth_deg is None
    assert res_tracker.loss_spectral_pct is None
    assert res_tracker.e_y_kwh_kwp == pytest.approx(1919.42)
    assert res_tracker.h_i_y_kwh_m2 == pytest.approx(2429.15)
    assert res_tracker.loss_aoi_pct == pytest.approx(-1.71)
    assert res_tracker.loss_temp_irrad_pct == pytest.approx(-7.02)
    assert res_tracker.loss_total_pct == pytest.approx(-20.98)
    assert len(res_tracker.monthly) == 12

    # 3) l_spec = None -> None
    none_spec_payload = _sample_pvcalc_fixed_payload(l_spec=None)
    assert parse_pvgis_pvcalc_json(none_spec_payload, "fixed_design", "fixed").loss_spectral_pct is None

    # 4) Meses != 12 -> ValueError explícito
    bad_months_payload = _sample_pvcalc_fixed_payload(n_months=11)
    with pytest.raises(ValueError, match="12"):
        parse_pvgis_pvcalc_json(bad_months_payload, "fixed_design", "fixed")

    # 5) Ausencia de outputs o JSON con error -> RuntimeError explícito
    with pytest.raises(RuntimeError):
        parse_pvgis_pvcalc_json({"message": "Error PVGIS"}, "fixed_design", "fixed")
    with pytest.raises(RuntimeError):
        parse_pvgis_pvcalc_json({"error": "Invalid coordinate"}, "fixed_design", "fixed")


@pytest.mark.rf("RF-022")
def test_parse_pvgis_mrcalc_json_annual_aggregation_and_truncation() -> None:
    """Valida agrupación anual MRcalc, media, desviación estándar muestral (ddof=1) y rechazo si truncado."""
    payload = _sample_mrcalc_payload(start_year=2021, end_year=2023)
    ghi, gii_opt, gii_design, dni = parse_pvgis_mrcalc_json(payload)

    assert ghi.variable_name == "GHI"
    assert gii_opt.variable_name == "GII_opt"
    assert gii_design.variable_name == "GII_design"
    assert dni.variable_name == "DNI"

    # 2021: 0.99 * 140 * 12 = 1663.2 | 2022: 1.00 * 140 * 12 = 1680.0 | 2023: 1.01 * 140 * 12 = 1696.8
    expected_ghi = np.array([1663.2, 1680.0, 1696.8])
    assert ghi.years_count == 3
    assert ghi.start_year == 2021
    assert ghi.end_year == 2023
    assert ghi.mean_kwh_m2_yr == pytest.approx(float(np.mean(expected_ghi)), rel=1e-5)
    assert ghi.std_kwh_m2_yr == pytest.approx(float(np.std(expected_ghi, ddof=1)), rel=1e-5)
    assert ghi.std_pct == pytest.approx(
        float(np.std(expected_ghi, ddof=1) / np.mean(expected_ghi) * 100.0),
        rel=1e-5,
    )
    assert ghi.min_kwh_m2_yr == pytest.approx(float(np.min(expected_ghi)), rel=1e-5)
    assert ghi.max_kwh_m2_yr == pytest.approx(float(np.max(expected_ghi)), rel=1e-5)

    # Año truncado (menos de 12 meses en 2023) -> ValueError
    truncated = _sample_mrcalc_payload(start_year=2021, end_year=2023)
    truncated["outputs"]["monthly"] = truncated["outputs"]["monthly"][:-2]
    with pytest.raises(ValueError):
        parse_pvgis_mrcalc_json(truncated)

    # Serie sin años esperados completos -> ValueError
    with pytest.raises(ValueError):
        parse_pvgis_mrcalc_json(payload, expected_start_year=2005, expected_end_year=2023)


@pytest.mark.rf("RF-022")
def test_parse_pvgis_horizon_and_tmy_8760_validation() -> None:
    """Valida printhorizon y la exigencia estricta de 8.760 horas en TMY."""
    horizon_pts = parse_pvgis_horizon_json(_sample_horizon_payload())
    assert len(horizon_pts) == 5
    assert horizon_pts[0].azimuth_deg == pytest.approx(-180.0)
    assert horizon_pts[0].horizon_height_deg == pytest.approx(4.2)

    with pytest.raises(ValueError):
        parse_pvgis_horizon_json({"outputs": {"horizon_profile": []}})

    tmy_ok = parse_pvgis_tmy_json(_sample_tmy_payload(8760))
    assert len(tmy_ok) == 8760

    for bad_len in (0, 100, 8759, 8761):
        with pytest.raises(ValueError, match="8760"):
            parse_pvgis_tmy_json(_sample_tmy_payload(bad_len))

    with pytest.raises(RuntimeError):
        parse_pvgis_tmy_json({"error": "No TMY data"})


@pytest.mark.rf("RF-022")
def test_pvgis_http_errors_html_and_corrupt_payloads_not_cached(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Ante HTTP >= 400, HTML, JSON sin outputs o TMY truncado, lanza error y NO cachea basura."""
    repo = _setup_tmp_repo(tmp_path)
    raw_dir = repo / "data" / "raw" / "phase2" / "pvgis"

    # 1) HTTP 400
    monkeypatch.setattr(
        requests,
        "get",
        lambda *args, **kwargs: _mock_http_response(status_code=400, content=b'{"message":"Bad lat"}'),
    )
    with pytest.raises(RuntimeError):
        run_pvgis_resource_assessment(repo, force_refresh=True)
    assert not list(raw_dir.glob("*")) if raw_dir.exists() else True

    # 2) HTTP 200 devolviendo HTML inesperado
    monkeypatch.setattr(
        requests,
        "get",
        lambda *args, **kwargs: _mock_http_response(
            status_code=200,
            content=b"<html><body><h1>502 Bad Gateway</h1></body></html>",
        ),
    )
    with pytest.raises(RuntimeError):
        run_pvgis_resource_assessment(repo, force_refresh=True)
    assert not list(raw_dir.glob("*")) if raw_dir.exists() else True

    # 3) HTTP 200 devolviendo JSON sin bloque 'outputs'
    monkeypatch.setattr(
        requests,
        "get",
        lambda *args, **kwargs: _mock_http_response(
            status_code=200,
            json_data={"status": 400, "message": "Over sea"},
        ),
    )
    with pytest.raises(RuntimeError):
        run_pvgis_resource_assessment(repo, force_refresh=True)
    assert not list(raw_dir.glob("*")) if raw_dir.exists() else True

    # 4) Las primeras 5 respuestas válidas pero TMY truncado (500 filas) -> ValueError sin cachear pvgis_tmy_8760h.json
    def _mock_truncated_tmy(url: str, params: Dict[str, Any] | None = None, **kwargs: Any) -> MagicMock:
        params = params or {}
        if url.endswith("/PVcalc"):
            if params.get("inclined_axis") == 1:
                return _mock_http_response(json_data=_sample_pvcalc_tracker_payload())
            return _mock_http_response(json_data=_sample_pvcalc_fixed_payload())
        if url.endswith("/MRcalc"):
            return _mock_http_response(json_data=_sample_mrcalc_payload(2005, 2023))
        if url.endswith("/printhorizon"):
            return _mock_http_response(json_data=_sample_horizon_payload())
        if url.endswith("/tmy"):
            return _mock_http_response(json_data=_sample_tmy_payload(500))
        raise AssertionError(f"URL inesperada: {url}")

    monkeypatch.setattr(requests, "get", _mock_truncated_tmy)
    with pytest.raises(ValueError, match="8760"):
        run_pvgis_resource_assessment(repo, force_refresh=True)
    assert not (raw_dir / "pvgis_tmy_8760h.json").exists()


@pytest.mark.rf("RF-022")
def test_pvgis_query_params_and_offline_cache_with_sha256(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verifica parámetros exactos PVGIS v5.3 al descargar y lectura 100 % offline con SHA-256."""
    repo = _setup_tmp_repo(tmp_path)
    captured_calls: List[tuple[str, Dict[str, Any]]] = []

    def _mock_pvgis_ok(url: str, params: Dict[str, Any] | None = None, **kwargs: Any) -> MagicMock:
        p = dict(params or {})
        captured_calls.append((url, p))
        if url.endswith("/PVcalc"):
            if p.get("optimalangles") == 1:
                return _mock_http_response(json_data=_sample_pvcalc_fixed_payload(slope=38.0, azimuth=-4.0))
            if p.get("inclined_axis") == 1:
                return _mock_http_response(json_data=_sample_pvcalc_tracker_payload(l_spec="0.53"))
            return _mock_http_response(json_data=_sample_pvcalc_fixed_payload(slope=28.0, azimuth=0.0))
        if url.endswith("/MRcalc"):
            return _mock_http_response(json_data=_sample_mrcalc_payload(2005, 2023))
        if url.endswith("/printhorizon"):
            return _mock_http_response(json_data=_sample_horizon_payload())
        if url.endswith("/tmy"):
            return _mock_http_response(json_data=_sample_tmy_payload(8760))
        raise AssertionError(f"URL inesperada: {url}")

    monkeypatch.setattr(requests, "get", _mock_pvgis_ok)
    first_res = run_pvgis_resource_assessment(repo, force_refresh=False)
    assert isinstance(first_res, PvgisSolarResourceResult)
    assert len(captured_calls) == 6
    assert first_res.tmy_file_path == "data/raw/phase2/pvgis/pvgis_tmy_8760h.json"
    assert first_res.tmy_hours_count == 8760

    # Verificar parámetros clave enviados a PVGIS v5.3
    calls_by_suffix = []
    for url, p in captured_calls:
        calls_by_suffix.append((url.rsplit("/", 1)[-1], p))
    assert any(ep == "PVcalc" and p.get("optimalangles") == 1 and p.get("usehorizon") == 1 for ep, p in calls_by_suffix)
    assert any(ep == "PVcalc" and p.get("angle") == 28 and p.get("aspect") == 0 for ep, p in calls_by_suffix)
    assert any(
        ep == "PVcalc" and p.get("inclined_axis") == 1 and p.get("inclined_axisangle") == 0
        for ep, p in calls_by_suffix
    )
    assert any(
        ep == "MRcalc" and p.get("startyear") == 2005 and p.get("endyear") == 2023 and p.get("mr_dni") == 1
        for ep, p in calls_by_suffix
    )

    # Segunda ejecución con force_refresh=False: 0 llamadas HTTP y SHA-256 recalculado desde disco
    def _forbid_network(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("No debe invocar la red cuando force_refresh=False y existe caché válida.")

    monkeypatch.setattr(requests, "get", _forbid_network)
    cached_res = run_pvgis_resource_assessment(repo, force_refresh=False)
    assert len(cached_res.raw_artifacts) == 6
    for art in cached_res.raw_artifacts:
        raw_file = repo / art.raw_file_path
        assert raw_file.is_file()
        assert compute_sha256(raw_file) == art.sha256


# ---------------------------------------------------------------------------
# Test de integración real contra PVGIS v5.3 (39.945692, -0.68103)
# ---------------------------------------------------------------------------


@pytest.mark.rf("RF-022")
def test_rf022_real_pvgis_v53_integration_and_processed_contract() -> None:
    """Valida la descarga real PVGIS v5.3 para Torás, 6 JSON brutos con SHA-256, TMY 8760 h y phase2_pvgis_resource.json."""
    result = run_pvgis_resource_assessment(REPO_ROOT, force_refresh=False)
    assert isinstance(result, PvgisSolarResourceResult)

    assert result.latitude_deg == pytest.approx(39.945692, abs=1e-5)
    assert result.longitude_deg == pytest.approx(-0.68103, abs=1e-5)
    assert result.radiation_db == "PVGIS-SARAH3"
    assert result.elevation_pvgis_m is not None and result.elevation_pvgis_m > 0.0

    # 3 simulaciones PVcalc (12 meses cada una)
    assert result.fixed_optimal.mounting_type == "fixed"
    assert len(result.fixed_optimal.monthly) == 12
    assert result.fixed_design.slope_deg == pytest.approx(28.0)
    assert result.fixed_design.azimuth_deg == pytest.approx(0.0)
    assert len(result.fixed_design.monthly) == 12
    assert result.tracker_1axis.mounting_type == "inclined_axis"
    assert result.tracker_1axis.slope_deg == pytest.approx(0.0)
    assert result.tracker_1axis.azimuth_deg is None
    assert len(result.tracker_1axis.monthly) == 12
    assert result.tracker_1axis.e_y_kwh_kwp > result.fixed_design.e_y_kwh_kwp > 1300.0

    # Serie multianual MRcalc 2005-2023 (19 años completos)
    for stats in (result.mrcalc_ghi, result.mrcalc_gii_opt, result.mrcalc_gii_design, result.mrcalc_dni):
        assert stats.years_count == 19
        assert stats.start_year == 2005
        assert stats.end_year == 2023
        assert stats.mean_kwh_m2_yr > 0.0
        assert stats.std_kwh_m2_yr > 0.0
        assert stats.std_pct > 0.0
        assert stats.min_kwh_m2_yr < stats.mean_kwh_m2_yr < stats.max_kwh_m2_yr

    # Horizonte DEM 360°
    assert result.horizon_points_count >= 36
    assert len(result.horizon_profile) == result.horizon_points_count
    assert result.horizon_max_deg >= result.horizon_mean_deg >= 0.0

    # TMY exactamente 8.760 horas
    assert result.tmy_hours_count == 8760
    assert result.tmy_file_path == "data/raw/phase2/pvgis/pvgis_tmy_8760h.json"

    # 6 archivos brutos en data/raw/phase2/pvgis/ con SHA-256 verificado
    expected_raw_files = {
        "data/raw/phase2/pvgis/pvgis_pvcalc_fixed_optimal.json",
        "data/raw/phase2/pvgis/pvgis_pvcalc_fixed_design.json",
        "data/raw/phase2/pvgis/pvgis_pvcalc_tracker_1axis.json",
        "data/raw/phase2/pvgis/pvgis_mrcalc_2005_2023.json",
        "data/raw/phase2/pvgis/pvgis_printhorizon.json",
        "data/raw/phase2/pvgis/pvgis_tmy_8760h.json",
    }
    assert len(result.raw_artifacts) == 6
    assert {art.raw_file_path for art in result.raw_artifacts} == expected_raw_files
    for art in result.raw_artifacts:
        raw_path = REPO_ROOT / art.raw_file_path
        assert raw_path.is_file(), f"Falta fichero raw: {raw_path}"
        assert compute_sha256(raw_path) == art.sha256

    tmy_raw = json.loads((REPO_ROOT / result.tmy_file_path).read_text(encoding="utf-8"))
    assert len(parse_pvgis_tmy_json(tmy_raw)) == 8760

    # Contrato procesado phase2_pvgis_resource.json
    processed_path = REPO_ROOT / "data" / "processed" / "phase2_pvgis_resource.json"
    assert processed_path.is_file()
    loaded = PvgisSolarResourceResult.model_validate_json(processed_path.read_text(encoding="utf-8"))
    assert loaded.fixed_design.e_y_kwh_kwp == pytest.approx(result.fixed_design.e_y_kwh_kwp)
    assert loaded.tmy_hours_count == 8760
