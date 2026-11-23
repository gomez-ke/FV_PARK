"""Tests TDD (100 % offline) para T4.3 (RF-041): CAPEX, Evacuación MT, OPEX y Fiscalidad Española."""

from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

import numpy as np
import pytest
import yaml

from fv_dani.finance.capex_opex_tax import (
    compute_annual_depreciation_schedule,
    compute_annual_opex_components,
    compute_annual_revenue_and_ivpee,
    compute_capex_breakdown,
    compute_corporate_tax_with_bins,
    compute_opex_year1_breakdown,
)
from fv_dani.schemas import CapexBreakdown, CommercialScenarioId, OpexYear1Breakdown


REPO_ROOT = Path(__file__).resolve().parent.parent


def _load_real_financial_cfg() -> tuple[dict[str, Any], dict[str, Any]]:
    params = yaml.safe_load((REPO_ROOT / "config" / "project_params.yaml").read_text(encoding="utf-8"))
    return copy.deepcopy(params["financial_defaults"]), copy.deepcopy(params["financial_phase4"])


# ---------------------------------------------------------------------------
# CAPEX Año 0, Evacuación MT 3,00 km, ICIO y Reposición Inversores Año 15
# ---------------------------------------------------------------------------


@pytest.mark.rf("RF-041")
def test_compute_capex_breakdown_fixed_vs_tracker_and_grid_vs_autoconsumo() -> None:
    """Verifica desglose exacto de CAPEX, sobreprecio de seguidor, línea MT vs autoconsumo, ICIO y Año 15."""
    _, fin_p4 = _load_real_financial_cfg()
    capex_cfg = fin_p4["capex"]
    infl_pct = float(fin_p4["opex"]["inflation_pct"])
    mt_len_m = 3004.087

    fixed_ppa = compute_capex_breakdown(
        layout_id="B2_FIXED",
        structure_type="FIXED_SOUTH_2V",
        power_kwp=203.0,
        evacuation_mt_length_m=mt_len_m,
        commercial_scenario=CommercialScenarioId.PPA_10Y_MERCHANT_20Y,
        capex_cfg=capex_cfg,
        inflation_pct=infl_pct,
    )
    tracker_ppa = compute_capex_breakdown(
        layout_id="B2_TRACKER",
        structure_type="TRACKER_1AX_NS_1V",
        power_kwp=211.12,
        evacuation_mt_length_m=mt_len_m,
        commercial_scenario=CommercialScenarioId.PPA_10Y_MERCHANT_20Y,
        capex_cfg=capex_cfg,
        inflation_pct=infl_pct,
    )
    tracker_merchant = compute_capex_breakdown(
        layout_id="B2_TRACKER",
        structure_type="TRACKER_1AX_NS_1V",
        power_kwp=211.12,
        evacuation_mt_length_m=mt_len_m,
        commercial_scenario=CommercialScenarioId.MERCHANT_100,
        capex_cfg=capex_cfg,
        inflation_pct=infl_pct,
    )
    tracker_auto = compute_capex_breakdown(
        layout_id="B2_TRACKER",
        structure_type="TRACKER_1AX_NS_1V",
        power_kwp=211.12,
        evacuation_mt_length_m=mt_len_m,
        commercial_scenario=CommercialScenarioId.AUTOCONSUMO_LOCAL,
        capex_cfg=capex_cfg,
        inflation_pct=infl_pct,
    )

    assert isinstance(fixed_ppa, CapexBreakdown)
    assert isinstance(tracker_ppa, CapexBreakdown)

    # Seguidor > Fija en coste estructural unitario y absoluto
    assert tracker_ppa.structure_eur / tracker_ppa.power_kwp == pytest.approx(205.0)
    assert fixed_ppa.structure_eur / fixed_ppa.power_kwp == pytest.approx(115.0)
    assert tracker_ppa.structure_eur > fixed_ppa.structure_eur

    # Evacuación MT en venta a red (PPA y MERCHANT idénticos)
    expected_mt_line = mt_len_m * 55.0
    for sc in (fixed_ppa, tracker_ppa, tracker_merchant):
        assert sc.evacuation_mt_line_eur == pytest.approx(expected_mt_line, rel=1e-12)
        assert sc.evacuation_csm_eur == pytest.approx(30000.0, rel=1e-12)
        assert sc.self_consumption_connection_eur == 0.0
        assert sc.evacuation_total_eur == pytest.approx(expected_mt_line + 30000.0, rel=1e-12)

    assert tracker_ppa.total_capex_year0_eur == pytest.approx(tracker_merchant.total_capex_year0_eur, rel=1e-12)

    # Autoconsumo elimina línea MT y CSM y aplica únicamente acometida corta
    assert tracker_auto.evacuation_mt_line_eur == 0.0
    assert tracker_auto.evacuation_csm_eur == 0.0
    assert tracker_auto.self_consumption_connection_eur == pytest.approx(12000.0, rel=1e-12)
    assert tracker_auto.evacuation_total_eur == pytest.approx(12000.0, rel=1e-12)
    assert tracker_auto.total_capex_year0_eur < tracker_ppa.total_capex_year0_eur

    # Comprobación exacta de ingeniería, contingencia, ICIO y totales en tracker_ppa
    expected_direct = (
        211.12 * 220.0
        + 211.12 * 95.0
        + 211.12 * 205.0
        + 211.12 * 195.0
        + 32000.0
    )
    expected_eng = expected_direct * 0.06
    expected_evac = expected_mt_line + 30000.0
    expected_cont = (expected_direct + expected_eng + expected_evac) * 0.05
    expected_pem = (expected_direct + expected_evac) * 0.75
    expected_icio = expected_pem * 0.04
    expected_total = expected_direct + expected_eng + expected_evac + expected_cont + expected_icio

    assert tracker_ppa.direct_epc_plant_eur == pytest.approx(expected_direct, rel=1e-12)
    assert tracker_ppa.engineering_dev_eur == pytest.approx(expected_eng, rel=1e-12)
    assert tracker_ppa.contingency_eur == pytest.approx(expected_cont, rel=1e-12)
    assert tracker_ppa.icio_base_pem_eur == pytest.approx(expected_pem, rel=1e-12)
    assert tracker_ppa.icio_tax_eur == pytest.approx(expected_icio, rel=1e-12)
    assert tracker_ppa.total_capex_year0_eur == pytest.approx(expected_total, rel=1e-12)
    assert tracker_ppa.total_capex_eur_per_kwp == pytest.approx(expected_total / 211.12, rel=1e-12)
    assert tracker_ppa.evacuation_share_of_capex_pct == pytest.approx(
        (expected_evac / expected_total) * 100.0, rel=1e-12
    )

    # Reemplazo de inversores Año 15 indexado por inflación (y_rep - 1 = 14)
    expected_inv_real = 211.12 * 70.0
    expected_inv_nom = expected_inv_real * (1.02**14)
    assert tracker_ppa.inverter_replacement_year == 15
    assert tracker_ppa.inverter_replacement_real_eur == pytest.approx(expected_inv_real, rel=1e-12)
    assert tracker_ppa.inverter_replacement_nominal_eur == pytest.approx(expected_inv_nom, rel=1e-12)


@pytest.mark.rf("RF-041")
def test_compute_capex_breakdown_edge_cases_zero_mt_zero_inflation_and_multipliers() -> None:
    """Valida casos límite: longitud MT 0 m, inflación 0 %, multiplicadores Tornado y rechazo de B1."""
    _, fin_p4 = _load_real_financial_cfg()
    capex_cfg = fin_p4["capex"]

    # Longitud MT nula + inflación nula
    zero_mt_zero_infl = compute_capex_breakdown(
        layout_id="B2_FIXED",
        structure_type="FIXED_SOUTH_2V",
        power_kwp=203.0,
        evacuation_mt_length_m=0.0,
        commercial_scenario=CommercialScenarioId.PPA_10Y_MERCHANT_20Y,
        capex_cfg=capex_cfg,
        inflation_pct=0.0,
    )
    assert zero_mt_zero_infl.evacuation_mt_line_eur == 0.0
    assert zero_mt_zero_infl.evacuation_csm_eur == pytest.approx(30000.0)
    assert zero_mt_zero_infl.inverter_replacement_nominal_eur == pytest.approx(
        zero_mt_zero_infl.inverter_replacement_real_eur, rel=1e-12
    )

    # Multiplicadores independientes de planta y evacuación
    base = compute_capex_breakdown(
        layout_id="B2_TRACKER",
        structure_type="TRACKER_1AX_NS_1V",
        power_kwp=211.12,
        evacuation_mt_length_m=3004.087,
        commercial_scenario=CommercialScenarioId.PPA_10Y_MERCHANT_20Y,
        capex_cfg=capex_cfg,
        inflation_pct=2.0,
    )
    scaled_plant = compute_capex_breakdown(
        layout_id="B2_TRACKER",
        structure_type="TRACKER_1AX_NS_1V",
        power_kwp=211.12,
        evacuation_mt_length_m=3004.087,
        commercial_scenario=CommercialScenarioId.PPA_10Y_MERCHANT_20Y,
        capex_cfg=capex_cfg,
        inflation_pct=2.0,
        plant_capex_mult=1.2,
        evacuation_capex_mult=1.0,
    )
    scaled_evac = compute_capex_breakdown(
        layout_id="B2_TRACKER",
        structure_type="TRACKER_1AX_NS_1V",
        power_kwp=211.12,
        evacuation_mt_length_m=3004.087,
        commercial_scenario=CommercialScenarioId.PPA_10Y_MERCHANT_20Y,
        capex_cfg=capex_cfg,
        inflation_pct=2.0,
        plant_capex_mult=1.0,
        evacuation_capex_mult=1.2,
    )
    assert scaled_plant.direct_epc_plant_eur == pytest.approx(base.direct_epc_plant_eur * 1.2, rel=1e-12)
    assert scaled_plant.evacuation_total_eur == pytest.approx(base.evacuation_total_eur, rel=1e-12)
    assert scaled_plant.inverter_replacement_real_eur == pytest.approx(
        base.inverter_replacement_real_eur * 1.2, rel=1e-12
    )
    assert scaled_evac.direct_epc_plant_eur == pytest.approx(base.direct_epc_plant_eur, rel=1e-12)
    assert scaled_evac.evacuation_total_eur == pytest.approx(base.evacuation_total_eur * 1.2, rel=1e-12)

    # Rechazo explícito de escenario B1 o entradas negativas
    with pytest.raises(ValueError):
        compute_capex_breakdown(
            layout_id="B1_FIXED",
            structure_type="FIXED_SOUTH_2V",
            power_kwp=203.0,
            evacuation_mt_length_m=1000.0,
            commercial_scenario=CommercialScenarioId.PPA_10Y_MERCHANT_20Y,
            capex_cfg=capex_cfg,
            inflation_pct=2.0,
        )
    with pytest.raises(ValueError):
        compute_capex_breakdown(
            layout_id="B2_FIXED",
            structure_type="FIXED_SOUTH_2V",
            power_kwp=203.0,
            evacuation_mt_length_m=-10.0,
            commercial_scenario=CommercialScenarioId.PPA_10Y_MERCHANT_20Y,
            capex_cfg=capex_cfg,
            inflation_pct=2.0,
        )


# ---------------------------------------------------------------------------
# OPEX Año 1 y escalado por inflación
# ---------------------------------------------------------------------------


@pytest.mark.rf("RF-041")
def test_compute_opex_year1_breakdown_fixed_tracker_lease_and_autoconsumo() -> None:
    """Verifica O&M diferenciado, mínimo de arrendamiento vs superficie grande, gestión e IBI/BICE."""
    _, fin_p4 = _load_real_financial_cfg()
    opex_cfg = fin_p4["opex"]

    fixed_ppa = compute_opex_year1_breakdown(
        structure_type="FIXED_SOUTH_2V",
        power_kwp=203.0,
        parcel_area_ha=0.6855,
        commercial_scenario=CommercialScenarioId.PPA_10Y_MERCHANT_20Y,
        opex_cfg=opex_cfg,
    )
    tracker_ppa = compute_opex_year1_breakdown(
        structure_type="TRACKER_1AX_NS_1V",
        power_kwp=211.12,
        parcel_area_ha=0.6855,
        commercial_scenario=CommercialScenarioId.PPA_10Y_MERCHANT_20Y,
        opex_cfg=opex_cfg,
    )
    tracker_auto = compute_opex_year1_breakdown(
        structure_type="TRACKER_1AX_NS_1V",
        power_kwp=211.12,
        parcel_area_ha=0.6855,
        commercial_scenario=CommercialScenarioId.AUTOCONSUMO_LOCAL,
        opex_cfg=opex_cfg,
    )
    large_parcel = compute_opex_year1_breakdown(
        structure_type="TRACKER_1AX_NS_1V",
        power_kwp=211.12,
        parcel_area_ha=2.0,
        commercial_scenario=CommercialScenarioId.PPA_10Y_MERCHANT_20Y,
        opex_cfg=opex_cfg,
    )

    assert isinstance(fixed_ppa, OpexYear1Breakdown)

    # O&M diferenciado fija vs seguidor
    assert fixed_ppa.om_eur == pytest.approx(203.0 * 18.0, rel=1e-12)
    assert tracker_ppa.om_eur == pytest.approx(211.12 * 24.0, rel=1e-12)
    assert tracker_ppa.om_eur / 211.12 > fixed_ppa.om_eur / 203.0

    # Arrendamiento = 0 € cuando el promotor oficial es el familiar propietario del terreno
    assert fixed_ppa.land_lease_eur == pytest.approx(0.0, abs=1e-12)
    assert tracker_ppa.land_lease_eur == pytest.approx(0.0, abs=1e-12)
    assert large_parcel.land_lease_eur == pytest.approx(0.0, abs=1e-12)

    # Verifica también la regla max(area_ha * €/ha, mínimo) cuando existe contrato de arrendamiento
    leased_opex_cfg = {**opex_cfg, "land_lease_eur_per_ha_yr": 1800.0, "land_lease_min_eur_yr": 1500.0}
    leased_small = compute_opex_year1_breakdown(
        structure_type="TRACKER_1AX_NS_1V",
        power_kwp=211.12,
        parcel_area_ha=0.6855,
        commercial_scenario=CommercialScenarioId.PPA_10Y_MERCHANT_20Y,
        opex_cfg=leased_opex_cfg,
    )
    leased_large = compute_opex_year1_breakdown(
        structure_type="TRACKER_1AX_NS_1V",
        power_kwp=211.12,
        parcel_area_ha=2.0,
        commercial_scenario=CommercialScenarioId.PPA_10Y_MERCHANT_20Y,
        opex_cfg=leased_opex_cfg,
    )
    assert leased_small.land_lease_eur == pytest.approx(1500.0, rel=1e-12)
    assert leased_large.land_lease_eur == pytest.approx(3600.0, rel=1e-12)

    # Gestión reducida en autoconsumo
    assert tracker_ppa.asset_mgmt_eur == pytest.approx(1800.0, rel=1e-12)
    assert tracker_auto.asset_mgmt_eur == pytest.approx(600.0, rel=1e-12)

    # Seguro e IBI/BICE
    assert tracker_ppa.insurance_eur == pytest.approx(211.12 * 6.0, rel=1e-12)
    assert tracker_ppa.ibi_bice_eur == pytest.approx(211.12 * 4.5, rel=1e-12)

    # Escalado por opex_mult
    scaled = compute_opex_year1_breakdown(
        structure_type="TRACKER_1AX_NS_1V",
        power_kwp=211.12,
        parcel_area_ha=0.6855,
        commercial_scenario=CommercialScenarioId.PPA_10Y_MERCHANT_20Y,
        opex_cfg=opex_cfg,
        opex_mult=1.15,
    )
    assert scaled.total_opex_year1_eur == pytest.approx(tracker_ppa.total_opex_year1_eur * 1.15, rel=1e-12)


@pytest.mark.rf("RF-041")
def test_compute_annual_opex_components_inflation_zero_vs_positive() -> None:
    """Con inflación 0 %, el OPEX permanece constante nominalmente; con 2 %, escala por (1+i)^(y-1)."""
    _, fin_p4 = _load_real_financial_cfg()
    opex_y1 = compute_opex_year1_breakdown(
        structure_type="FIXED_SOUTH_2V",
        power_kwp=203.0,
        parcel_area_ha=0.6855,
        commercial_scenario=CommercialScenarioId.PPA_10Y_MERCHANT_20Y,
        opex_cfg=fin_p4["opex"],
    )

    y1_zero = compute_annual_opex_components(opex_y1, year=1, inflation_pct=0.0)
    y30_zero = compute_annual_opex_components(opex_y1, year=30, inflation_pct=0.0)
    assert y1_zero == pytest.approx(y30_zero, rel=1e-12)
    assert y30_zero[-1] == pytest.approx(opex_y1.total_opex_year1_eur, rel=1e-12)

    y15_pos = compute_annual_opex_components(opex_y1, year=15, inflation_pct=2.0)
    assert y15_pos[-1] == pytest.approx(opex_y1.total_opex_year1_eur * (1.02**14), rel=1e-12)


# ---------------------------------------------------------------------------
# Ingresos anuales e IVPEE (7 % venta a red vs 0 % autoconsumido)
# ---------------------------------------------------------------------------


@pytest.mark.rf("RF-041")
def test_compute_annual_revenue_and_ivpee_scenarios_and_zero_energy() -> None:
    """Valida ingresos, IVPEE 7 % vs 0 % autoconsumido, transición PPA->Merchant y energy_mwh == 0."""
    fin_def, fin_p4 = _load_real_financial_cfg()
    prices_cfg = fin_p4["prices"]
    infl_pct = float(fin_p4["opex"]["inflation_pct"])
    ivpee_rate = float(fin_def["ivpee_tax_rate"])
    ppa_dur = int(fin_def["ppa_duration_years"])

    # 1. PPA Año 10 (último año PPA) y Año 11 (primer año Merchant)
    rev10, self10, surp10, eff10, ivpee10 = compute_annual_revenue_and_ivpee(
        year=10,
        energy_mwh=400.0,
        commercial_scenario=CommercialScenarioId.PPA_10Y_MERCHANT_20Y,
        ppa_duration_years=ppa_dur,
        prices_cfg=prices_cfg,
        inflation_pct=infl_pct,
        ivpee_tax_rate=ivpee_rate,
    )
    assert self10 == 0.0
    assert surp10 == 0.0
    assert eff10 == pytest.approx(48.0, rel=1e-12)
    assert rev10 == pytest.approx(400.0 * 48.0, rel=1e-12)
    assert ivpee10 == pytest.approx(rev10 * 0.07, rel=1e-12)

    rev11, self11, surp11, eff11, ivpee11 = compute_annual_revenue_and_ivpee(
        year=11,
        energy_mwh=400.0,
        commercial_scenario=CommercialScenarioId.PPA_10Y_MERCHANT_20Y,
        ppa_duration_years=ppa_dur,
        prices_cfg=prices_cfg,
        inflation_pct=infl_pct,
        ivpee_tax_rate=ivpee_rate,
    )
    expected_m11 = 42.0 * (1.015**10)
    assert self11 == 0.0
    assert surp11 == 0.0
    assert eff11 == pytest.approx(expected_m11, rel=1e-12)
    assert rev11 == pytest.approx(400.0 * expected_m11, rel=1e-12)
    assert ivpee11 == pytest.approx(rev11 * 0.07, rel=1e-12)

    # 2. MERCHANT_100 Año 5
    rev_m5, self_m5, surp_m5, eff_m5, ivpee_m5 = compute_annual_revenue_and_ivpee(
        year=5,
        energy_mwh=350.0,
        commercial_scenario=CommercialScenarioId.MERCHANT_100,
        ppa_duration_years=ppa_dur,
        prices_cfg=prices_cfg,
        inflation_pct=infl_pct,
        ivpee_tax_rate=ivpee_rate,
    )
    expected_m5 = 42.0 * (1.015**4)
    assert self_m5 == 0.0
    assert surp_m5 == 0.0
    assert eff_m5 == pytest.approx(expected_m5, rel=1e-12)
    assert rev_m5 == pytest.approx(350.0 * expected_m5, rel=1e-12)
    assert ivpee_m5 == pytest.approx(rev_m5 * 0.07, rel=1e-12)

    # 3. AUTOCONSUMO_LOCAL Año 1: IVPEE 0 % sobre autoconsumido, 7 % solo sobre excedentes
    rev_a1, self_a1, surp_a1, eff_a1, ivpee_a1 = compute_annual_revenue_and_ivpee(
        year=1,
        energy_mwh=400.0,
        commercial_scenario=CommercialScenarioId.AUTOCONSUMO_LOCAL,
        ppa_duration_years=ppa_dur,
        prices_cfg=prices_cfg,
        inflation_pct=infl_pct,
        ivpee_tax_rate=ivpee_rate,
        apply_ivpee_on_surplus=True,
    )
    assert self_a1 == pytest.approx(400.0 * 0.85 * 115.0, rel=1e-12)
    assert surp_a1 == pytest.approx(400.0 * 0.15 * 35.0, rel=1e-12)
    assert rev_a1 == pytest.approx(self_a1 + surp_a1, rel=1e-12)
    assert eff_a1 == pytest.approx(0.85 * 115.0 + 0.15 * 35.0, rel=1e-12)
    assert ivpee_a1 == pytest.approx(surp_a1 * 0.07, rel=1e-12)
    # Comprueba explícitamente que la fracción autoconsumida NO tributa IVPEE
    assert ivpee_a1 < rev_a1 * 0.07

    # Sin IVPEE en excedentes -> 0.0 € exacto
    _, _, _, _, ivpee_a1_off = compute_annual_revenue_and_ivpee(
        year=1,
        energy_mwh=400.0,
        commercial_scenario=CommercialScenarioId.AUTOCONSUMO_LOCAL,
        ppa_duration_years=ppa_dur,
        prices_cfg=prices_cfg,
        inflation_pct=infl_pct,
        ivpee_tax_rate=ivpee_rate,
        apply_ivpee_on_surplus=False,
    )
    assert ivpee_a1_off == 0.0

    # 4. Caso límite energy_mwh == 0.0: sin ZeroDivisionError y precio efectivo calculado directamente
    for cs in CommercialScenarioId:
        rev0, self0, surp0, eff0, ivpee0 = compute_annual_revenue_and_ivpee(
            year=1,
            energy_mwh=0.0,
            commercial_scenario=cs,
            ppa_duration_years=ppa_dur,
            prices_cfg=prices_cfg,
            inflation_pct=infl_pct,
            ivpee_tax_rate=ivpee_rate,
        )
        assert rev0 == 0.0
        assert self0 == 0.0
        assert surp0 == 0.0
        assert ivpee0 == 0.0
        assert eff0 > 0.0


# ---------------------------------------------------------------------------
# Amortización lineal y compensación de BINs (art. 26 LIS) + IS 25 %
# ---------------------------------------------------------------------------


@pytest.mark.rf("RF-041")
def test_compute_annual_depreciation_schedule_exact_totals() -> None:
    """La amortización lineal suma exactamente CAPEX inicial (años 1..20) + reposición inversores (años 15..30)."""
    capex0 = 400_000.0
    inv_rep = 19_500.0
    schedule = compute_annual_depreciation_schedule(
        total_capex_year0_eur=capex0,
        inverter_replacement_nominal_eur=inv_rep,
        inverter_replacement_year=15,
        depreciation_years=20,
        lifetime_years=30,
    )
    assert schedule.shape == (30,)
    assert np.all(schedule >= 0.0)
    # Años 1..14 (índices 0..13): solo CAPEX inicial / 20
    assert np.allclose(schedule[:14], capex0 / 20.0, rtol=1e-12)
    # Años 15..20 (índices 14..19): CAPEX inicial / 20 + reposición / 16
    assert np.allclose(schedule[14:20], capex0 / 20.0 + inv_rep / 16.0, rtol=1e-12)
    # Años 21..30 (índices 20..29): solo reposición / 16
    assert np.allclose(schedule[20:], inv_rep / 16.0, rtol=1e-12)
    assert float(np.sum(schedule)) == pytest.approx(capex0 + inv_rep, rel=1e-12)


@pytest.mark.rf("RF-041")
def test_compute_corporate_tax_with_bins_carryforward_and_lis_cap() -> None:
    """Comprueba acumulación de BINs en pérdidas, agotamiento progresivo sin IS < 0 ni BIN < 0 y tope 70 % LIS."""
    # Secuencia de 2 años de pérdidas seguidos de 3 años de beneficios (bajo mínimo de 1 M€)
    ebits = [-10_000.0, -5_000.0, 8_000.0, 10_000.0, 12_000.0]
    pool = 0.0
    results = []
    for ebit in ebits:
        applied, pool_end, taxable, tax = compute_corporate_tax_with_bins(
            ebit_eur=ebit,
            bin_pool_start_eur=pool,
            corporate_tax_rate=0.25,
            bin_offset_limit_pct=70.0,
            bin_min_offset_eur=1_000_000.0,
        )
        assert applied >= 0.0
        assert pool_end >= 0.0
        assert taxable >= 0.0
        assert tax >= 0.0
        results.append((applied, pool_end, taxable, tax))
        pool = pool_end

    # Año 1: EBIT -10k -> BIN acumulada 10k, IS 0
    assert results[0] == pytest.approx((0.0, 10_000.0, 0.0, 0.0))
    # Año 2: EBIT -5k -> BIN acumulada 15k, IS 0
    assert results[1] == pytest.approx((0.0, 15_000.0, 0.0, 0.0))
    # Año 3: EBIT +8k -> aplica 8k de BIN, quedan 7k, base 0, IS 0
    assert results[2] == pytest.approx((8_000.0, 7_000.0, 0.0, 0.0))
    # Año 4: EBIT +10k -> aplica 7k restantes, BIN=0, base 3k, IS 750
    assert results[3] == pytest.approx((7_000.0, 0.0, 3_000.0, 750.0))
    # Año 5: EBIT +12k -> sin BIN, base 12k, IS 3.000
    assert results[4] == pytest.approx((0.0, 0.0, 12_000.0, 3_000.0))

    # Caso art. 26 LIS por encima del umbral mínimo de 1 M€: aplica el límite del 70 %
    applied_big, pool_end_big, taxable_big, tax_big = compute_corporate_tax_with_bins(
        ebit_eur=2_000_000.0,
        bin_pool_start_eur=2_000_000.0,
        corporate_tax_rate=0.25,
        bin_offset_limit_pct=70.0,
        bin_min_offset_eur=1_000_000.0,
    )
    assert applied_big == pytest.approx(1_400_000.0, rel=1e-12)
    assert pool_end_big == pytest.approx(600_000.0, rel=1e-12)
    assert taxable_big == pytest.approx(600_000.0, rel=1e-12)
    assert tax_big == pytest.approx(150_000.0, rel=1e-12)
