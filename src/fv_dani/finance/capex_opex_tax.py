"""Funciones puras de CAPEX, evacuación MT, OPEX indexado y fiscalidad española para Fase 4 (RF-041).

Implementa el presupuesto desglosado en Año 0 (€ y €/kWp) diferenciando estructura fija frente a
seguidor a 1 eje, la línea de evacuación de Media Tensión (3,00 km + CSM) frente a acometida corta
en autoconsumo, el ICIO municipal sobre PEM elegible, la reposición de inversores en Año 15, el
OPEX anual indexado a inflación (O&M, seguro, gestión, arrendamiento rústico con mínimo anual e
IBI/BICE) y la fiscalidad solar española completa (IVPEE 7 % vs. 0 % autoconsumido, amortización
lineal a 20 años + reposición, compensación de BINs art. 26 LIS e Impuesto de Sociedades 25 %).
"""

from __future__ import annotations

from typing import Any

import numpy as np

from fv_dani.schemas import CapexBreakdown, CommercialScenarioId, OpexYear1Breakdown


_APPROVED_LAYOUT_IDS: frozenset[str] = frozenset({"B2_FIXED", "B2_TRACKER"})
_VALID_STRUCTURE_TYPES: frozenset[str] = frozenset({"FIXED_SOUTH_2V", "TRACKER_1AX_NS_1V"})


def _check_finite_non_negative(value: float, name: str) -> float:
    num = float(value)
    if not np.isfinite(num) or num < 0.0:
        raise ValueError(f"'{name}' debe ser un número finito >= 0; recibido {value!r}.")
    return num


def _check_finite_positive(value: float, name: str) -> float:
    num = float(value)
    if not np.isfinite(num) or num <= 0.0:
        raise ValueError(f"'{name}' debe ser un número finito > 0; recibido {value!r}.")
    return num


def compute_capex_breakdown(
    layout_id: str,
    structure_type: str,
    power_kwp: float,
    evacuation_mt_length_m: float,
    commercial_scenario: CommercialScenarioId,
    capex_cfg: dict[str, Any],
    inflation_pct: float,
    plant_capex_mult: float = 1.0,
    evacuation_capex_mult: float = 1.0,
) -> CapexBreakdown:
    """Calcula el desglose completo de CAPEX Año 0 (€ y €/kWp) y reposición de inversores Año 15 (RF-041)."""
    if layout_id.startswith("B1") or layout_id not in _APPROVED_LAYOUT_IDS:
        raise ValueError(
            f"layout_id inválido o descartado en Fase 4: '{layout_id}'. "
            f"Únicamente se permiten {sorted(_APPROVED_LAYOUT_IDS)}."
        )
    if structure_type not in _VALID_STRUCTURE_TYPES:
        raise ValueError(
            f"structure_type desconocido: '{structure_type}'. "
            f"Esperado uno de {sorted(_VALID_STRUCTURE_TYPES)}."
        )

    p_kwp = _check_finite_positive(power_kwp, "power_kwp")
    mt_len = _check_finite_non_negative(evacuation_mt_length_m, "evacuation_mt_length_m")
    infl = _check_finite_non_negative(inflation_pct, "inflation_pct")
    p_mult = _check_finite_positive(plant_capex_mult, "plant_capex_mult")
    e_mult = _check_finite_non_negative(evacuation_capex_mult, "evacuation_capex_mult")

    is_tracker = structure_type == "TRACKER_1AX_NS_1V"

    # Partidas de planta EPC (multiplicadas por plant_capex_mult)
    modules_eur = p_kwp * float(capex_cfg["modules_eur_per_kwp"]) * p_mult
    inverters_eur = p_kwp * float(capex_cfg["inverters_eur_per_kwp"]) * p_mult
    structure_unit = (
        float(capex_cfg["structure_tracker_eur_per_kwp"])
        if is_tracker
        else float(capex_cfg["structure_fixed_eur_per_kwp"])
    )
    structure_eur = p_kwp * structure_unit * p_mult
    bos_civil_fencing_eur = p_kwp * float(capex_cfg["bos_civil_fencing_eur_per_kwp"]) * p_mult
    ct_transformer_eur = float(capex_cfg["ct_transformer_fixed_eur"]) * p_mult
    direct_epc_plant_eur = (
        modules_eur + inverters_eur + structure_eur + bos_civil_fencing_eur + ct_transformer_eur
    )
    engineering_dev_eur = direct_epc_plant_eur * (float(capex_cfg["engineering_dev_pct_of_epc"]) / 100.0)

    # Infraestructura de evacuación MT vs. acometida corta de autoconsumo
    if commercial_scenario != CommercialScenarioId.AUTOCONSUMO_LOCAL:
        evacuation_mt_line_eur = mt_len * float(capex_cfg["mt_line_eur_per_m"]) * e_mult
        evacuation_csm_eur = float(capex_cfg["csm_metering_center_eur"]) * e_mult
        self_consumption_connection_eur = 0.0
    else:
        evacuation_mt_line_eur = 0.0
        evacuation_csm_eur = 0.0
        self_consumption_connection_eur = float(capex_cfg["self_consumption_connection_eur"]) * e_mult

    evacuation_total_eur = (
        evacuation_mt_line_eur + evacuation_csm_eur + self_consumption_connection_eur
    )

    # Contingencia e ICIO municipal sobre PEM elegible
    contingency_eur = (direct_epc_plant_eur + engineering_dev_eur + evacuation_total_eur) * (
        float(capex_cfg["contingency_pct_of_capex"]) / 100.0
    )
    icio_base_pem_eur = (direct_epc_plant_eur + evacuation_total_eur) * float(
        capex_cfg["icio_pem_eligible_share"]
    )
    icio_tax_eur = icio_base_pem_eur * float(capex_cfg["icio_tax_rate"])

    total_capex_year0_eur = (
        direct_epc_plant_eur
        + engineering_dev_eur
        + evacuation_total_eur
        + contingency_eur
        + icio_tax_eur
    )
    total_capex_eur_per_kwp = total_capex_year0_eur / p_kwp
    evacuation_share_of_capex_pct = (evacuation_total_eur / total_capex_year0_eur) * 100.0

    # Reposición integral de inversores en el año parametrizado (indexada a inflación desde Año 1)
    y_rep = int(capex_cfg["inverter_replacement_year"])
    if y_rep < 1:
        raise ValueError(f"inverter_replacement_year debe ser >= 1; recibido {y_rep}.")
    inverter_replacement_real_eur = p_kwp * float(capex_cfg["inverter_replacement_eur_per_kwp"]) * p_mult
    inverter_replacement_nominal_eur = inverter_replacement_real_eur * (
        (1.0 + infl / 100.0) ** (y_rep - 1)
    )

    return CapexBreakdown(
        layout_id=layout_id,
        commercial_scenario=commercial_scenario,
        power_kwp=p_kwp,
        modules_eur=modules_eur,
        inverters_eur=inverters_eur,
        structure_eur=structure_eur,
        bos_civil_fencing_eur=bos_civil_fencing_eur,
        ct_transformer_eur=ct_transformer_eur,
        direct_epc_plant_eur=direct_epc_plant_eur,
        engineering_dev_eur=engineering_dev_eur,
        evacuation_mt_line_eur=evacuation_mt_line_eur,
        evacuation_csm_eur=evacuation_csm_eur,
        self_consumption_connection_eur=self_consumption_connection_eur,
        evacuation_total_eur=evacuation_total_eur,
        contingency_eur=contingency_eur,
        icio_base_pem_eur=icio_base_pem_eur,
        icio_tax_eur=icio_tax_eur,
        total_capex_year0_eur=total_capex_year0_eur,
        total_capex_eur_per_kwp=total_capex_eur_per_kwp,
        evacuation_share_of_capex_pct=evacuation_share_of_capex_pct,
        inverter_replacement_year=y_rep,
        inverter_replacement_real_eur=inverter_replacement_real_eur,
        inverter_replacement_nominal_eur=inverter_replacement_nominal_eur,
    )


def compute_opex_year1_breakdown(
    structure_type: str,
    power_kwp: float,
    parcel_area_ha: float,
    commercial_scenario: CommercialScenarioId,
    opex_cfg: dict[str, Any],
    opex_mult: float = 1.0,
) -> OpexYear1Breakdown:
    """Calcula el desglose anual del OPEX operativo en Año 1 base real (RF-041)."""
    if structure_type not in _VALID_STRUCTURE_TYPES:
        raise ValueError(
            f"structure_type desconocido: '{structure_type}'. "
            f"Esperado uno de {sorted(_VALID_STRUCTURE_TYPES)}."
        )

    p_kwp = _check_finite_positive(power_kwp, "power_kwp")
    area_ha = _check_finite_non_negative(parcel_area_ha, "parcel_area_ha")
    mult = _check_finite_non_negative(opex_mult, "opex_mult")

    is_tracker = structure_type == "TRACKER_1AX_NS_1V"
    om_unit = (
        float(opex_cfg["om_tracker_eur_per_kwp_yr"])
        if is_tracker
        else float(opex_cfg["om_fixed_eur_per_kwp_yr"])
    )
    om_eur = p_kwp * om_unit * mult
    insurance_eur = p_kwp * float(opex_cfg["insurance_eur_per_kwp_yr"]) * mult
    asset_mgmt_base = (
        float(opex_cfg["self_consumption_mgmt_eur_yr"])
        if commercial_scenario == CommercialScenarioId.AUTOCONSUMO_LOCAL
        else float(opex_cfg["asset_mgmt_market_rep_eur_yr"])
    )
    asset_mgmt_eur = asset_mgmt_base * mult
    land_lease_eur = (
        max(
            area_ha * float(opex_cfg["land_lease_eur_per_ha_yr"]),
            float(opex_cfg["land_lease_min_eur_yr"]),
        )
        * mult
    )
    ibi_bice_eur = p_kwp * float(opex_cfg["ibi_bice_eur_per_kwp_yr"]) * mult
    total_opex_year1_eur = om_eur + insurance_eur + asset_mgmt_eur + land_lease_eur + ibi_bice_eur
    total_opex_year1_eur_per_kwp = total_opex_year1_eur / p_kwp

    return OpexYear1Breakdown(
        om_eur=om_eur,
        insurance_eur=insurance_eur,
        asset_mgmt_eur=asset_mgmt_eur,
        land_lease_eur=land_lease_eur,
        ibi_bice_eur=ibi_bice_eur,
        total_opex_year1_eur=total_opex_year1_eur,
        total_opex_year1_eur_per_kwp=total_opex_year1_eur_per_kwp,
    )


def compute_annual_opex_components(
    opex_year1: OpexYear1Breakdown,
    year: int,
    inflation_pct: float,
) -> tuple[float, float, float, float, float, float]:
    """Devuelve las partidas nominales de OPEX en el año operativo ``year >= 1`` indexadas por inflación.

    Returns
    -------
    tuple[float, float, float, float, float, float]
        ``(opex_om_eur, opex_insurance_eur, opex_asset_mgmt_eur, opex_land_lease_eur, opex_ibi_bice_eur, total_opex_eur)``
    """
    if year < 1:
        raise ValueError(f"year debe ser >= 1; recibido {year}.")
    infl = _check_finite_non_negative(inflation_pct, "inflation_pct")
    factor = (1.0 + infl / 100.0) ** (year - 1)
    om = opex_year1.om_eur * factor
    insurance = opex_year1.insurance_eur * factor
    asset_mgmt = opex_year1.asset_mgmt_eur * factor
    land_lease = opex_year1.land_lease_eur * factor
    ibi_bice = opex_year1.ibi_bice_eur * factor
    total = om + insurance + asset_mgmt + land_lease + ibi_bice
    return om, insurance, asset_mgmt, land_lease, ibi_bice, total


def compute_annual_revenue_and_ivpee(
    year: int,
    energy_mwh: float,
    commercial_scenario: CommercialScenarioId,
    ppa_duration_years: int,
    prices_cfg: dict[str, Any],
    inflation_pct: float,
    ivpee_tax_rate: float,
    apply_ivpee_on_surplus: bool = True,
    price_mult: float = 1.0,
) -> tuple[float, float, float, float, float]:
    """Calcula ingresos brutos, desglose autoconsumo/excedentes, precio efectivo e IVPEE (RF-041).

    Returns
    -------
    tuple[float, float, float, float, float]
        ``(gross_revenue_eur, revenue_self_consumed_eur, revenue_surplus_eur, effective_price_eur_per_mwh, ivpee_tax_eur)``
    """
    if year < 1:
        raise ValueError(f"year debe ser >= 1; recibido {year}.")
    e_mwh = _check_finite_non_negative(energy_mwh, "energy_mwh")
    infl = _check_finite_non_negative(inflation_pct, "inflation_pct")
    p_mult = _check_finite_non_negative(price_mult, "price_mult")
    ivpee = _check_finite_non_negative(ivpee_tax_rate, "ivpee_tax_rate")
    if ivpee > 1.0:
        raise ValueError(f"ivpee_tax_rate debe estar en [0, 1]; recibido {ivpee_tax_rate}.")
    if ppa_duration_years < 0:
        raise ValueError(f"ppa_duration_years no puede ser negativo: {ppa_duration_years}.")

    ppa_price = float(prices_cfg["ppa_price_eur_per_mwh"])
    ppa_esc = float(prices_cfg["ppa_escalation_pct"]) / 100.0
    merch_price = float(prices_cfg["merchant_price_eur_per_mwh"])
    merch_esc = float(prices_cfg["merchant_escalation_pct"]) / 100.0

    if commercial_scenario == CommercialScenarioId.PPA_10Y_MERCHANT_20Y:
        if year <= ppa_duration_years:
            price_y = ppa_price * ((1.0 + ppa_esc) ** (year - 1)) * p_mult
        else:
            price_y = merch_price * ((1.0 + merch_esc) ** (year - 1)) * p_mult
        gross_revenue_eur = e_mwh * price_y
        ivpee_tax_eur = gross_revenue_eur * ivpee
        return gross_revenue_eur, 0.0, 0.0, price_y, ivpee_tax_eur

    if commercial_scenario == CommercialScenarioId.MERCHANT_100:
        price_y = merch_price * ((1.0 + merch_esc) ** (year - 1)) * p_mult
        gross_revenue_eur = e_mwh * price_y
        ivpee_tax_eur = gross_revenue_eur * ivpee
        return gross_revenue_eur, 0.0, 0.0, price_y, ivpee_tax_eur

    if commercial_scenario == CommercialScenarioId.AUTOCONSUMO_LOCAL:
        sc_ratio = float(prices_cfg["self_consumption_ratio"])
        if not (0.0 <= sc_ratio <= 1.0):
            raise ValueError(f"self_consumption_ratio debe estar en [0, 1]; recibido {sc_ratio}.")
        self_tariff = float(prices_cfg["self_consumption_tariff_eur_per_mwh"])
        surplus_price = float(prices_cfg["self_consumption_surplus_eur_per_mwh"])

        tariff_y = self_tariff * ((1.0 + infl / 100.0) ** (year - 1)) * p_mult
        surplus_y = surplus_price * ((1.0 + merch_esc) ** (year - 1)) * p_mult

        rev_self = e_mwh * sc_ratio * tariff_y
        rev_surplus = e_mwh * (1.0 - sc_ratio) * surplus_y
        gross_revenue_eur = rev_self + rev_surplus
        # Calculado directamente desde los precios unitarios ponderados para soportar energy_mwh == 0.0
        effective_price_eur_per_mwh = sc_ratio * tariff_y + (1.0 - sc_ratio) * surplus_y
        # Energía autoconsumida exenta de IVPEE (0 % Ley 15/2012); solo excedentes si apply_ivpee_on_surplus
        ivpee_tax_eur = (rev_surplus * ivpee) if apply_ivpee_on_surplus else 0.0
        return gross_revenue_eur, rev_self, rev_surplus, effective_price_eur_per_mwh, ivpee_tax_eur

    raise ValueError(f"Escenario comercial no soportado: {commercial_scenario!r}.")


def compute_annual_depreciation_schedule(
    total_capex_year0_eur: float,
    inverter_replacement_nominal_eur: float,
    inverter_replacement_year: int,
    depreciation_years: int,
    lifetime_years: int,
) -> np.ndarray:
    """Calcula el vector de amortización fiscal lineal anual para los años ``1..lifetime_years`` (RF-041).

    - El CAPEX inicial (100 % capitalizable conforme PGC NRV 2ª, IVA excluido) se amortiza
      linealmente durante ``min(depreciation_years, lifetime_years)`` años (años ``1..20``).
    - La reposición de inversores del año ``y_rep`` se amortiza linealmente durante los años
      restantes ``lifetime_years - y_rep + 1`` (años ``15..30``, es decir, ``16`` años).
    """
    capex0 = _check_finite_non_negative(total_capex_year0_eur, "total_capex_year0_eur")
    inv_rep = _check_finite_non_negative(
        inverter_replacement_nominal_eur, "inverter_replacement_nominal_eur"
    )
    if lifetime_years < 1:
        raise ValueError(f"lifetime_years debe ser >= 1; recibido {lifetime_years}.")
    if depreciation_years < 1:
        raise ValueError(f"depreciation_years debe ser >= 1; recibido {depreciation_years}.")
    if not (1 <= inverter_replacement_year <= lifetime_years):
        raise ValueError(
            f"inverter_replacement_year ({inverter_replacement_year}) debe estar en [1, {lifetime_years}]."
        )

    schedule = np.zeros(lifetime_years, dtype=np.float64)
    eff_dep_years = min(depreciation_years, lifetime_years)
    schedule[:eff_dep_years] += capex0 / float(eff_dep_years)

    rem_years = lifetime_years - inverter_replacement_year + 1
    schedule[inverter_replacement_year - 1 :] += inv_rep / float(rem_years)
    return schedule


def compute_corporate_tax_with_bins(
    ebit_eur: float,
    bin_pool_start_eur: float,
    corporate_tax_rate: float,
    bin_offset_limit_pct: float = 70.0,
    bin_min_offset_eur: float = 1_000_000.0,
) -> tuple[float, float, float, float]:
    """Aplica la compensación determinista de BINs (art. 26 Ley 27/2014 LIS) e Impuesto de Sociedades (RF-041).

    Returns
    -------
    tuple[float, float, float, float]
        ``(bin_applied_eur, bin_pool_end_eur, taxable_income_eur, corporate_tax_eur)``
    """
    ebit = float(ebit_eur)
    if not np.isfinite(ebit):
        raise ValueError(f"ebit_eur debe ser finito; recibido {ebit_eur!r}.")
    pool_start = _check_finite_non_negative(bin_pool_start_eur, "bin_pool_start_eur")
    tax_rate = _check_finite_non_negative(corporate_tax_rate, "corporate_tax_rate")
    if tax_rate > 1.0:
        raise ValueError(f"corporate_tax_rate debe estar en [0, 1]; recibido {corporate_tax_rate}.")
    limit_pct = _check_finite_non_negative(bin_offset_limit_pct, "bin_offset_limit_pct")
    if limit_pct > 100.0:
        raise ValueError(
            f"bin_offset_limit_pct debe estar en [0, 100]; recibido {bin_offset_limit_pct}."
        )
    min_offset = _check_finite_non_negative(bin_min_offset_eur, "bin_min_offset_eur")

    if ebit < 0.0:
        return 0.0, pool_start + abs(ebit), 0.0, 0.0

    max_offset = max(min_offset, (limit_pct / 100.0) * ebit)
    bin_applied = min(pool_start, ebit, max_offset)
    bin_pool_end = max(0.0, pool_start - bin_applied)
    taxable_income = max(0.0, ebit - bin_applied)
    corporate_tax = taxable_income * tax_rate
    return bin_applied, bin_pool_end, taxable_income, corporate_tax
