# Plan Técnico de Implementación — `SPEC-04-modelo-financiero`

## 1. Arquitectura de Módulos y Trazabilidad de Requisitos (`RF`)

La Fase 4 introduce el subpaquete `src/fv_dani/finance/` preservando al **100 % intactos todos los módulos, contratos Pydantic, configuraciones YAML (`financial_defaults` incluido) y los `175` tests existentes de Fases 0, 1, 2 y 3**. Toda la ejecución de Fase 4 es **100 % offline** (consume exclusivamente archivos locales de `data/processed/` y `config/project_params.yaml`, sin llamadas de red) y evalúa únicamente los dos escenarios aprobados por el usuario (**`B2_FIXED`** y **`B2_TRACKER`**; **`B1` descartado**).

| Módulo / Archivo | Responsabilidad Principal | Requisitos Cubiertos |
| :--- | :--- | :--- |
| `src/fv_dani/schemas.py` | Añade al final los contratos Pydantic v2 de Fase 4 con sufijos de unidad explícitos (`_eur`, `_eur_per_kwp`, `_eur_per_mwh`, `_eur_per_m`, `_eur_per_ha_yr`, `_m`, `_ha`, `_kwp`, `_kwac`, `_mwh`, `_pct`, `_years`) y validadores estrictos (sumas exactas `CAPEX`/`OPEX`, exclusión de `B1`, orden `min <= P10 <= P50 <= P90 <= max`, `valid_irr + invalid_irr == N`, clasificación `assumption_market_benchmark`), preservando intactas Fases 0–3. | `RF-040` a `RF-045` |
| `config/project_params.yaml` | Añade al final el bloque literal `financial_phase4` (`capex`, `opex`, `tax`, `prices`, `sensitivity_delta_pct`, `monte_carlo`, `gate4_thresholds`), preservando al 100 % `financial_defaults` y las claves de Fases 0–3. | `RF-040` a `RF-044` |
| `src/fv_dani/finance/__init__.py` | Inicializa el subpaquete exclusivamente con docstring y `__all__: list[str] = []` (sin re-exportar submódulos de `T4.2`–`T4.6`, garantizando aislamiento total de `T4.1`). | Infraestructura base |
| `src/fv_dani/finance/inputs_loader.py` | Carga y valida dinámicamente `phase0_summary.json` (`0,6855 ha`), `phase2_summary.json` (`3.004,087 m` evacuación MT), `phase3_summary.json` (potencias, series `30` años `P50`/`P90`, `σ_lifetime_avg_pct`, veredictos heredados) y `config/project_params.yaml` (`financial_defaults` + `financial_phase4`), rechazando `B1` y construyendo el registro completo de `40` supuestos `assumption_market_benchmark`. | `RF-040` |
| `src/fv_dani/finance/capex_opex_tax.py` | Funciones puras de presupuesto `CAPEX` Año 0 (`€` y `€/kWp`) diferenciado fija vs. seguidor + evacuación MT `3,00 km` (desactivable en autoconsumo) + `ICIO` + reemplazo inversores Año `15`, `OPEX` anual indexado a inflación (`O&M`, seguro, gestión/representación, arrendamiento con mínimo anual, `IBI/BICE`), y fiscalidad española (`IVPEE 7 %` / `0 %` autoconsumo, amortización lineal `20` años + reposición, `BINs` art. 26 LIS, `IS 25 %`). | `RF-041` |
| `src/fv_dani/finance/cashflow_model.py` | Motor de flujos de caja libres (`FCFF`, años `0..30`) para `B2_FIXED` y `B2_TRACKER` en `PPA_10Y_MERCHANT_20Y`, `MERCHANT_100` y `AUTOCONSUMO_LOCAL` bajo `P50` y `P90` (`12` escenarios), cálculo con `numpy_financial` + `scipy.optimize.brentq` de `LCOE` (pre/post-impuestos), `VAN`, `TIR`, *Payback* simple/descontado y `PI`, exportación de los `12` CSV de `31` filas y del intermedio `data/processed/phase4_cashflows_summary.json`. | `RF-042` |
| `src/fv_dani/finance/risk_analysis.py` | Análisis de sensibilidad univariante Tornado (`±20 %` sobre `6` palancas) y simulación de Monte Carlo vectorizada determinista (`N = 5.000`, `seed = 42`, `np.random.default_rng`) con `σ_lifetime_avg_pct` real de Fase 3 para `PPA_10Y_MERCHANT_20Y` y `AUTOCONSUMO_LOCAL` sobre `B2_TRACKER`, exportando `data/processed/phase4_risk_analysis.json` y `data/processed/phase4_montecarlo_samples.csv`. | `RF-043` |
| `src/fv_dani/finance/gate4_matrix.py` | Matriz determinista **Gate 4** (`5` criterios sobre `PPA_10Y_MERCHANT_20Y` `P50` + sensibilidad `AUTOCONSUMO_LOCAL`), doble veredicto obligatorio, comparativa económica `B2_FIXED` vs. `B2_TRACKER`, manifiesto criptográfico `SHA-256` (`data/processed/phase4_inputs_manifest.json`) y contrato consolidado `data/processed/phase4_summary.json`. | `RF-044` |
| `src/fv_dani/finance/phase4_reporting.py` | Generación *headless* (`matplotlib` backend `Agg`) de las `4` figuras PNG en `reports/figures/` y redacción del informe didáctico obligatorio `reports/04_informe_fase4.md` (`AGENTS.md` §1) con trazabilidad numérica 100 % y conclusión integral del estudio `FV_DANI` (Fases 0–4). | `RF-045` |

---

## 2. Contratos de Datos Exactos (`src/fv_dani/schemas.py`)

Se conservan sin modificación todos los modelos de Fase 0, Fase 1, Fase 2 y Fase 3 y se añaden al final de `src/fv_dani/schemas.py` los siguientes contratos Pydantic v2 de Fase 4:

```python
# ---------------------------------------------------------------------------
# Contratos de datos Pydantic v2 — Fase 4 (SPEC-04-modelo-financiero)
# ---------------------------------------------------------------------------


class CommercialScenarioId(str, Enum):
    """Modalidad comercial evaluada en el modelo financiero de Fase 4 (RF-042)."""

    PPA_10Y_MERCHANT_20Y = "PPA_10Y_MERCHANT_20Y"
    MERCHANT_100 = "MERCHANT_100"
    AUTOCONSUMO_LOCAL = "AUTOCONSUMO_LOCAL"


class ExceedanceLevel(str, Enum):
    """Nivel probabilístico de producción consumido desde Fase 3 (RF-042)."""

    P50 = "P50"
    P90 = "P90"


class Phase4FileDigest(BaseModel):
    """Registro de integridad SHA-256 de un archivo de entrada o salida de Fase 4 (RF-044)."""

    artifact_key: str
    role: str  # "INPUT_PHASE0_PROCESSED", "INPUT_PHASE2_PROCESSED", "INPUT_PHASE3_PROCESSED", "INPUT_CONFIG", "OUTPUT_CASHFLOW_CSV", "OUTPUT_MONTECARLO_CSV"
    file_path: str
    sha256: str = Field(..., min_length=64, max_length=64)
    size_bytes: int = Field(..., ge=0)
    verified_at_utc: str


class MarketAssumptionRecord(BaseModel):
    """Registro explícito de supuesto de mercado (Política assumption_market_benchmark, RF-040)."""

    parameter_key: str
    label: str
    value: float
    unit: str
    classification: str = Field(
        default="assumption_market_benchmark",
        pattern=r"^assumption_market_benchmark$",
    )
    yaml_section: str = "financial_phase4"
    rationale: str


class Phase4VerifiedInputsSummary(BaseModel):
    """Resumen de datos físicos, territoriales y energéticos verificados leídos de Fases 0–3 (RF-040)."""

    cadastral_reference_20: str = Field(..., min_length=20, max_length=20)
    municipality_name: str
    province_name: str
    autonomous_community: str
    parcel_area_ha: float = Field(..., gt=0.0)
    evacuation_mt_length_m: float = Field(..., ge=0.0)
    evacuation_mt_target: str
    evacuation_mt_crossed_layers_count: int = Field(..., ge=0)
    lifetime_years: int = Field(..., ge=1)
    wacc_nominal_pct: float = Field(..., ge=0.0)
    ppa_duration_years: int = Field(..., ge=0)
    ivpee_tax_rate_pct: float = Field(..., ge=0.0, le=100.0)
    corporate_tax_rate_pct: float = Field(..., ge=0.0, le=100.0)
    b2_fixed_power_kwp: float = Field(..., gt=0.0)
    b2_fixed_power_kwac: float = Field(..., gt=0.0)
    b2_fixed_year1_p50_mwh: float = Field(..., ge=0.0)
    b2_fixed_year1_p90_mwh: float = Field(..., ge=0.0)
    b2_fixed_lifetime_p50_mwh: float = Field(..., ge=0.0)
    b2_fixed_lifetime_p90_mwh: float = Field(..., ge=0.0)
    b2_fixed_sigma_lifetime_pct: float = Field(..., ge=0.0)
    b2_tracker_power_kwp: float = Field(..., gt=0.0)
    b2_tracker_power_kwac: float = Field(..., gt=0.0)
    b2_tracker_year1_p50_mwh: float = Field(..., ge=0.0)
    b2_tracker_year1_p90_mwh: float = Field(..., ge=0.0)
    b2_tracker_lifetime_p50_mwh: float = Field(..., ge=0.0)
    b2_tracker_lifetime_p90_mwh: float = Field(..., ge=0.0)
    b2_tracker_sigma_lifetime_pct: float = Field(..., ge=0.0)


class CapexBreakdown(BaseModel):
    """Desglose completo de CAPEX Año 0 (€ y €/kWp) y reemplazo de inversores Año 15 (RF-041)."""

    layout_id: str = Field(..., pattern=r"^B2_(FIXED|TRACKER)$")
    commercial_scenario: CommercialScenarioId
    power_kwp: float = Field(..., gt=0.0)
    modules_eur: float = Field(..., ge=0.0)
    inverters_eur: float = Field(..., ge=0.0)
    structure_eur: float = Field(..., ge=0.0)
    bos_civil_fencing_eur: float = Field(..., ge=0.0)
    ct_transformer_eur: float = Field(..., ge=0.0)
    direct_epc_plant_eur: float = Field(..., ge=0.0)
    engineering_dev_eur: float = Field(..., ge=0.0)
    evacuation_mt_line_eur: float = Field(..., ge=0.0)
    evacuation_csm_eur: float = Field(..., ge=0.0)
    self_consumption_connection_eur: float = Field(..., ge=0.0)
    evacuation_total_eur: float = Field(..., ge=0.0)
    contingency_eur: float = Field(..., ge=0.0)
    icio_base_pem_eur: float = Field(..., ge=0.0)
    icio_tax_eur: float = Field(..., ge=0.0)
    total_capex_year0_eur: float = Field(..., gt=0.0)
    total_capex_eur_per_kwp: float = Field(..., gt=0.0)
    evacuation_share_of_capex_pct: float = Field(..., ge=0.0, le=100.0)
    inverter_replacement_year: int = Field(..., ge=1)
    inverter_replacement_real_eur: float = Field(..., ge=0.0)
    inverter_replacement_nominal_eur: float = Field(..., ge=0.0)

    @model_validator(mode="after")
    def _check_capex_sums(self) -> "CapexBreakdown":
        direct_sum = (
            self.modules_eur
            + self.inverters_eur
            + self.structure_eur
            + self.bos_civil_fencing_eur
            + self.ct_transformer_eur
        )
        if abs(direct_sum - self.direct_epc_plant_eur) > 1e-2:
            raise ValueError(
                f"Descuadre direct_epc_plant_eur: suma={direct_sum:.4f} vs {self.direct_epc_plant_eur:.4f}"
            )
        evac_sum = (
            self.evacuation_mt_line_eur
            + self.evacuation_csm_eur
            + self.self_consumption_connection_eur
        )
        if abs(evac_sum - self.evacuation_total_eur) > 1e-2:
            raise ValueError(
                f"Descuadre evacuation_total_eur: suma={evac_sum:.4f} vs {self.evacuation_total_eur:.4f}"
            )
        total_sum = (
            self.direct_epc_plant_eur
            + self.engineering_dev_eur
            + self.evacuation_total_eur
            + self.contingency_eur
            + self.icio_tax_eur
        )
        if abs(total_sum - self.total_capex_year0_eur) > 1e-2:
            raise ValueError(
                f"Descuadre total_capex_year0_eur: suma={total_sum:.4f} vs {self.total_capex_year0_eur:.4f}"
            )
        expected_unit = self.total_capex_year0_eur / self.power_kwp
        if abs(expected_unit - self.total_capex_eur_per_kwp) > 1e-2:
            raise ValueError(
                f"Descuadre total_capex_eur_per_kwp: esperado={expected_unit:.4f} vs {self.total_capex_eur_per_kwp:.4f}"
            )
        return self


class OpexYear1Breakdown(BaseModel):
    """Desglose del OPEX operativo en Año 1 base real (RF-041)."""

    om_eur: float = Field(..., ge=0.0)
    insurance_eur: float = Field(..., ge=0.0)
    asset_mgmt_eur: float = Field(..., ge=0.0)
    land_lease_eur: float = Field(..., ge=0.0)
    ibi_bice_eur: float = Field(..., ge=0.0)
    total_opex_year1_eur: float = Field(..., ge=0.0)
    total_opex_year1_eur_per_kwp: float = Field(..., ge=0.0)

    @model_validator(mode="after")
    def _check_opex_sum(self) -> "OpexYear1Breakdown":
        opex_sum = (
            self.om_eur
            + self.insurance_eur
            + self.asset_mgmt_eur
            + self.land_lease_eur
            + self.ibi_bice_eur
        )
        if abs(opex_sum - self.total_opex_year1_eur) > 1e-2:
            raise ValueError(
                f"Descuadre total_opex_year1_eur: suma={opex_sum:.4f} vs {self.total_opex_year1_eur:.4f}"
            )
        return self


class AnnualCashflowRow(BaseModel):
    """Fila anual (años 0..30) de cuenta de resultados, fiscalidad y FCFF (RF-041, RF-042)."""

    year: int = Field(..., ge=0)
    energy_mwh: float = Field(..., ge=0.0)
    effective_price_eur_per_mwh: float = Field(..., ge=0.0)
    gross_revenue_eur: float = Field(..., ge=0.0)
    revenue_self_consumed_eur: float = Field(..., ge=0.0)
    revenue_surplus_eur: float = Field(..., ge=0.0)
    ivpee_tax_eur: float = Field(..., ge=0.0)
    opex_om_eur: float = Field(..., ge=0.0)
    opex_insurance_eur: float = Field(..., ge=0.0)
    opex_asset_mgmt_eur: float = Field(..., ge=0.0)
    opex_land_lease_eur: float = Field(..., ge=0.0)
    opex_ibi_bice_eur: float = Field(..., ge=0.0)
    total_opex_eur: float = Field(..., ge=0.0)
    ebitda_eur: float
    depreciation_eur: float = Field(..., ge=0.0)
    ebit_eur: float
    bin_pool_start_eur: float = Field(..., ge=0.0)
    bin_applied_eur: float = Field(..., ge=0.0)
    bin_pool_end_eur: float = Field(..., ge=0.0)
    taxable_income_eur: float = Field(..., ge=0.0)
    corporate_tax_eur: float = Field(..., ge=0.0)
    capex_year_eur: float = Field(..., ge=0.0)
    fcf_eur: float
    cumulative_fcf_eur: float
    discount_factor: float = Field(..., gt=0.0, le=1.0)
    discounted_fcf_eur: float
    cumulative_discounted_fcf_eur: float


class ScenarioFinancialResult(BaseModel):
    """Resultado financiero consolidado a 30 años para una terna (layout, escenario, P50/P90) (RF-042)."""

    scenario_key: str
    layout_id: str = Field(..., pattern=r"^B2_(FIXED|TRACKER)$")
    commercial_scenario: CommercialScenarioId
    exceedance_level: ExceedanceLevel
    power_kwp: float = Field(..., gt=0.0)
    power_kwac: float = Field(..., gt=0.0)
    wacc_nominal_pct: float = Field(..., ge=0.0)
    total_energy_30yr_mwh: float = Field(..., ge=0.0)
    discounted_energy_30yr_mwh: float = Field(..., ge=0.0)
    capex: CapexBreakdown
    opex_year1: OpexYear1Breakdown
    total_revenue_30yr_eur: float = Field(..., ge=0.0)
    total_ivpee_30yr_eur: float = Field(..., ge=0.0)
    total_opex_30yr_eur: float = Field(..., ge=0.0)
    total_corporate_tax_30yr_eur: float = Field(..., ge=0.0)
    total_fcf_30yr_eur: float
    lcoe_pre_tax_eur_per_mwh: Optional[float] = Field(default=None, ge=0.0)
    lcoe_eur_per_mwh: Optional[float] = Field(default=None, ge=0.0)
    npv_eur: float
    irr_pct: Optional[float] = None
    payback_simple_years: Optional[float] = Field(default=None, ge=0.0)
    payback_discounted_years: Optional[float] = Field(default=None, ge=0.0)
    profitability_index: Optional[float] = None
    cashflow_csv_path: str

    @model_validator(mode="after")
    def _check_payback_ordering(self) -> "ScenarioFinancialResult":
        if (
            self.payback_simple_years is not None
            and self.payback_discounted_years is not None
            and self.payback_discounted_years < self.payback_simple_years - 1e-6
        ):
            raise ValueError(
                f"Payback descontado ({self.payback_discounted_years}) no puede ser menor que "
                f"Payback simple ({self.payback_simple_years}) con WACC >= 0."
            )
        return self


class Phase4CashflowsIntermediate(BaseModel):
    """JSON intermedio producido por T4.3 con las 12 evaluaciones financieras (RF-041, RF-042)."""

    verified_inputs: Phase4VerifiedInputsSummary
    scenarios: List[ScenarioFinancialResult] = Field(..., min_length=12, max_length=12)

    @model_validator(mode="after")
    def _enforce_exact_12_b2_scenarios(self) -> "Phase4CashflowsIntermediate":
        expected = {
            (lid, cs, ex)
            for lid in ("B2_FIXED", "B2_TRACKER")
            for cs in CommercialScenarioId
            for ex in ExceedanceLevel
        }
        actual = {(s.layout_id, s.commercial_scenario, s.exceedance_level) for s in self.scenarios}
        if actual != expected:
            raise ValueError(
                f"Se esperaban exactamente las 12 combinaciones B2 (2×3×2); recibidas {len(actual)}."
            )
        return self


class TornadoSensitivityItem(BaseModel):
    """Resultado univariante (±delta_pct) de una palanca del análisis Tornado (RF-043)."""

    variable_key: str
    variable_label: str
    delta_pct: float = Field(..., gt=0.0)
    base_npv_eur: float
    npv_low_input_eur: float
    npv_high_input_eur: float
    min_npv_eur: float
    max_npv_eur: float
    swing_eur: float = Field(..., ge=0.0)


class TornadoAnalysisResult(BaseModel):
    """Análisis de sensibilidad Tornado sobre 6 palancas ordenado por swing descendente (RF-043)."""

    layout_id: str = Field(..., pattern=r"^B2_(FIXED|TRACKER)$")
    commercial_scenario: CommercialScenarioId
    exceedance_level: ExceedanceLevel = ExceedanceLevel.P50
    delta_pct: float = Field(..., gt=0.0)
    base_npv_eur: float
    items: List[TornadoSensitivityItem] = Field(..., min_length=6, max_length=6)

    @model_validator(mode="after")
    def _check_sorted_descending(self) -> "TornadoAnalysisResult":
        swings = [item.swing_eur for item in self.items]
        if any(swings[i] < swings[i + 1] - 1e-6 for i in range(len(swings) - 1)):
            raise ValueError(f"Los ítems del Tornado deben ordenarse descendentemente por swing_eur: {swings}")
        return self


class DistributionStats(BaseModel):
    """Estadísticos de distribución de una variable de salida de Monte Carlo (RF-043)."""

    mean: float
    std: float = Field(..., ge=0.0)
    p10: float
    p50: float
    p90: float
    min_val: float
    max_val: float

    @model_validator(mode="after")
    def _check_quantile_order(self) -> "DistributionStats":
        if not (self.min_val <= self.p10 + 1e-9 <= self.p50 + 2e-9 <= self.p90 + 3e-9 <= self.max_val + 4e-9):
            raise ValueError(
                f"Orden de cuantiles violado: min={self.min_val}, P10={self.p10}, "
                f"P50={self.p50}, P90={self.p90}, max={self.max_val}."
            )
        return self


class MonteCarloResult(BaseModel):
    """Resultado estadístico de la simulación de Monte Carlo determinista (RF-043)."""

    layout_id: str = Field(..., pattern=r"^B2_(FIXED|TRACKER)$")
    commercial_scenario: CommercialScenarioId
    n_iterations: int = Field(..., ge=100)
    seed: int
    energy_sigma_used_pct: float = Field(..., ge=0.0)
    price_sigma_pct: float = Field(..., ge=0.0)
    npv_stats: DistributionStats
    lcoe_stats: DistributionStats
    irr_stats: Optional[DistributionStats] = None
    valid_irr_count: int = Field(..., ge=0)
    invalid_irr_count: int = Field(..., ge=0)
    prob_npv_positive_pct: float = Field(..., ge=0.0, le=100.0)
    prob_irr_gt_wacc_pct: float = Field(..., ge=0.0, le=100.0)
    samples_csv_path: str

    @model_validator(mode="after")
    def _check_irr_counts(self) -> "MonteCarloResult":
        if self.valid_irr_count + self.invalid_irr_count != self.n_iterations:
            raise ValueError(
                f"valid_irr_count ({self.valid_irr_count}) + invalid_irr_count ({self.invalid_irr_count}) "
                f"debe igualar n_iterations ({self.n_iterations})."
            )
        if self.valid_irr_count == 0 and self.irr_stats is not None:
            raise ValueError("Si valid_irr_count == 0, irr_stats debe ser None.")
        if self.valid_irr_count > 0 and self.irr_stats is None:
            raise ValueError("Si valid_irr_count > 0, irr_stats no puede ser None.")
        return self


class Phase4RiskIntermediate(BaseModel):
    """JSON intermedio producido por T4.4 con Tornado y Monte Carlo (RF-043)."""

    tornado_ppa: TornadoAnalysisResult
    tornado_autoconsumo: TornadoAnalysisResult
    montecarlo_ppa: MonteCarloResult
    montecarlo_autoconsumo: MonteCarloResult
    samples_csv_path: str


class LayoutEconomicComparisonItem(BaseModel):
    """Comparativa económica directa B2_FIXED vs. B2_TRACKER por escenario comercial (RF-044)."""

    commercial_scenario: CommercialScenarioId
    exceedance_level: ExceedanceLevel
    fixed_capex_eur: float = Field(..., gt=0.0)
    tracker_capex_eur: float = Field(..., gt=0.0)
    delta_capex_eur: float
    fixed_lcoe_eur_per_mwh: Optional[float] = None
    tracker_lcoe_eur_per_mwh: Optional[float] = None
    delta_lcoe_eur_per_mwh: Optional[float] = None
    fixed_npv_eur: float
    tracker_npv_eur: float
    delta_npv_eur: float
    fixed_irr_pct: Optional[float] = None
    tracker_irr_pct: Optional[float] = None
    better_npv_layout_id: str = Field(..., pattern=r"^B2_(FIXED|TRACKER)$")


class Gate4CriterionEvaluation(BaseModel):
    """Evaluación individual de criterio económico-financiero en Gate 4 (RF-044)."""

    criterion_name: str
    verdict: GateVerdict
    measured_value: str
    threshold_reference: str
    justification: str


class Gate4Assessment(BaseModel):
    """Matriz Gate 4 con doble veredicto obligatorio frente al bloqueo heredado de Fase 1 (RF-044)."""

    inherited_phase1_verdict: GateVerdict
    inherited_phase1_net_free_area_m2: float = Field(..., ge=0.0)
    inherited_phase2_technical_verdict: GateVerdict
    inherited_phase2_overall_verdict: GateVerdict
    inherited_phase3_technical_verdict: GateVerdict
    inherited_phase3_overall_verdict: GateVerdict
    financial_phase4_verdict: GateVerdict
    self_consumption_sensitivity_verdict: GateVerdict
    overall_verdict: GateVerdict
    reference_layout_id: str = Field(..., pattern=r"^B2_(FIXED|TRACKER)$")
    reference_commercial_scenario: CommercialScenarioId = CommercialScenarioId.PPA_10Y_MERCHANT_20Y
    criteria: List[Gate4CriterionEvaluation] = Field(..., min_length=5, max_length=5)
    self_consumption_criteria: List[Gate4CriterionEvaluation] = Field(..., min_length=5, max_length=5)
    strategic_recommendations: List[str] = Field(default_factory=list)
    summary_explanation: str


class Phase4Summary(BaseModel):
    """Contrato raíz exportado a data/processed/phase4_summary.json (RF-044, RF-045)."""

    phase: str = "SPEC-04-modelo-financiero"
    cadastral_reference_20: str = Field(..., min_length=20, max_length=20)
    evaluated_layout_ids: List[str] = Field(..., min_length=2, max_length=2)
    discarded_layout_ids: List[str] = Field(..., min_length=2, max_length=2)
    discarded_scenarios_note: str
    verified_inputs: Phase4VerifiedInputsSummary
    market_assumptions: List[MarketAssumptionRecord] = Field(..., min_length=30)
    scenarios: List[ScenarioFinancialResult] = Field(..., min_length=12, max_length=12)
    layout_comparisons: List[LayoutEconomicComparisonItem] = Field(..., min_length=6, max_length=6)
    tornado_ppa: TornadoAnalysisResult
    tornado_autoconsumo: TornadoAnalysisResult
    montecarlo_ppa: MonteCarloResult
    montecarlo_autoconsumo: MonteCarloResult
    gate4: Gate4Assessment
    inputs_manifest_path: str
    figure_paths: List[str] = Field(..., min_length=4, max_length=4)
    didactic_report_md_path: str

    @model_validator(mode="after")
    def _enforce_only_b2_scenarios_phase4(self) -> "Phase4Summary":
        if set(self.evaluated_layout_ids) != {"B2_FIXED", "B2_TRACKER"}:
            raise ValueError(
                f"Fase 4 solo puede evaluar B2_FIXED y B2_TRACKER; recibido {self.evaluated_layout_ids}."
            )
        if set(self.discarded_layout_ids) != {"B1_FIXED", "B1_TRACKER"}:
            raise ValueError(
                f"discarded_layout_ids debe registrar exactamente B1_FIXED y B1_TRACKER; "
                f"recibido {self.discarded_layout_ids}."
            )
        if any(lid.startswith("B1") for lid in self.evaluated_layout_ids):
            raise ValueError("Escenario B1 descartado por el usuario; prohibido en evaluated_layout_ids.")
        if any(s.layout_id.startswith("B1") for s in self.scenarios):
            raise ValueError("Escenario B1 descartado por el usuario; prohibido en scenarios.")
        return self
```

---

## 3. Configuración YAML, Esquemas CSV, Fórmulas Exactas y Funciones Puras

### 3.0 Configuración YAML Literal (`T4.1`, 100 % Retrocompatible)

Se conservan **íntegramente intactos** `project`, `technical_thresholds`, `financial_defaults` (`lifetime_years: 30`, `wacc_nominal: 0.075`, `ppa_duration_years: 10`, `ivpee_tax_rate: 0.07`, `corporate_tax_rate: 0.25`), `engineering_phase2` y `simulation_phase3`, y se añade al final de `config/project_params.yaml` el siguiente bloque literal:

```yaml
financial_phase4:
  allowed_layout_ids:
    - "B2_FIXED"
    - "B2_TRACKER"
  discarded_layout_ids:
    - "B1_FIXED"
    - "B1_TRACKER"
  capex:
    modules_eur_per_kwp: 220.0
    inverters_eur_per_kwp: 95.0
    structure_fixed_eur_per_kwp: 115.0
    structure_tracker_eur_per_kwp: 205.0
    bos_civil_fencing_eur_per_kwp: 195.0
    ct_transformer_fixed_eur: 32000.0
    engineering_dev_pct_of_epc: 6.0
    contingency_pct_of_capex: 5.0
    mt_line_eur_per_m: 55.0
    csm_metering_center_eur: 30000.0
    self_consumption_connection_eur: 12000.0
    icio_tax_rate: 0.04
    icio_pem_eligible_share: 0.75
    inverter_replacement_year: 15
    inverter_replacement_eur_per_kwp: 70.0
  opex:
    inflation_pct: 2.0
    om_fixed_eur_per_kwp_yr: 18.0
    om_tracker_eur_per_kwp_yr: 24.0
    insurance_eur_per_kwp_yr: 6.0
    asset_mgmt_market_rep_eur_yr: 1800.0
    self_consumption_mgmt_eur_yr: 600.0
    land_lease_eur_per_ha_yr: 1800.0
    land_lease_min_eur_yr: 1500.0
    ibi_bice_eur_per_kwp_yr: 4.5
  tax:
    depreciation_years: 20
    bin_offset_limit_pct: 70.0
    bin_min_offset_eur: 1000000.0
    apply_ivpee_on_surplus: true
  prices:
    ppa_price_eur_per_mwh: 48.0
    ppa_escalation_pct: 0.0
    merchant_price_eur_per_mwh: 42.0
    merchant_escalation_pct: 1.5
    self_consumption_tariff_eur_per_mwh: 115.0
    self_consumption_surplus_eur_per_mwh: 35.0
    self_consumption_ratio: 0.85
  sensitivity_delta_pct: 20.0
  monte_carlo:
    n_iterations: 5000
    seed: 42
    price_sigma_pct: 15.0
    capex_min_mult: 0.90
    capex_mode_mult: 1.00
    capex_max_mult: 1.20
    opex_min_mult: 0.90
    opex_mode_mult: 1.00
    opex_max_mult: 1.15
  gate4_thresholds:
    min_npv_go_eur: 0.0
    min_npv_cond_pct_of_capex: -15.0
    min_irr_spread_go_pp: 1.5
    min_irr_spread_cond_pp: 0.0
    max_lcoe_to_price_ratio_go: 1.00
    max_lcoe_to_price_ratio_cond: 1.25
    max_discounted_payback_go_years: 15.0
    max_discounted_payback_cond_years: 22.0
    min_mc_prob_npv_positive_go_pct: 75.0
    min_mc_prob_npv_positive_cond_pct: 40.0
```

> **Política `assumption_market_benchmark` (exactamente `40` supuestos):** Se registran programáticamente en `Phase4Summary.market_assumptions` con `classification = "assumption_market_benchmark"` los **`40`** parámetros siguientes: `financial_defaults.wacc_nominal` (`1`) + `financial_phase4.capex.*` (`15`) + `financial_phase4.opex.*` (`9`) + `financial_phase4.tax.depreciation_years` (`1`) + `financial_phase4.prices.*` (`7`) + dispersión `financial_phase4.monte_carlo` (`price_sigma_pct`, `capex_min_mult`, `capex_mode_mult`, `capex_max_mult`, `opex_min_mult`, `opex_mode_mult`, `opex_max_mult`: `7`). Por el contrario, `financial_defaults.ivpee_tax_rate = 0,07` (Ley 15/2012), `financial_defaults.corporate_tax_rate = 0,25` (Ley 27/2014), `financial_phase4.tax.bin_offset_limit_pct = 70,0 %` y `financial_phase4.tax.bin_min_offset_eur = 1.000.000 €` (art. 26 Ley 27/2014 LIS) son **normativa fiscal estatal vigente**, y `financial_phase4.tax.apply_ivpee_on_surplus` es un **interruptor fiscal booleano** (Ley 15/2012), por lo que quedan documentados aparte de los supuestos de mercado.

### 3.1 Convención de Archivos Procesados, Esquemas CSV y Manifiesto `SHA-256`

- **CSVs de flujos de caja (`12` archivos simétricos, `31` filas `year = 0..30`, UTF-8, separador `,`, cero `NaN`):**
  - Convención de nombres: `data/processed/phase4_cashflows_{layout_slug}_{scenario_slug}_{exceedance_slug}.csv`, donde:
    - `layout_slug` ∈ `{"b2_fixed", "b2_tracker"}`
    - `scenario_slug` ∈ `{"ppa", "merchant", "autoconsumo"}` (correspondientes a `PPA_10Y_MERCHANT_20Y`, `MERCHANT_100`, `AUTOCONSUMO_LOCAL`)
    - `exceedance_slug` ∈ `{"p50", "p90"}`
  - **Columnas exactas (`27` columnas en orden fijo, correspondiendo 1:1 a `AnnualCashflowRow`):**
    `year`, `energy_mwh`, `effective_price_eur_per_mwh`, `gross_revenue_eur`, `revenue_self_consumed_eur`, `revenue_surplus_eur`, `ivpee_tax_eur`, `opex_om_eur`, `opex_insurance_eur`, `opex_asset_mgmt_eur`, `opex_land_lease_eur`, `opex_ibi_bice_eur`, `total_opex_eur`, `ebitda_eur`, `depreciation_eur`, `ebit_eur`, `bin_pool_start_eur`, `bin_applied_eur`, `bin_pool_end_eur`, `taxable_income_eur`, `corporate_tax_eur`, `capex_year_eur`, `fcf_eur`, `cumulative_fcf_eur`, `discount_factor`, `discounted_fcf_eur`, `cumulative_discounted_fcf_eur`.
- **CSV de muestras Monte Carlo (`T4.4`, `5.000` filas, UTF-8):**
  - `data/processed/phase4_montecarlo_samples.csv`
  - **Columnas exactas (`7` columnas):** `iteration`, `ppa_npv_eur`, `ppa_irr_pct`, `ppa_lcoe_eur_per_mwh`, `autoconsumo_npv_eur`, `autoconsumo_irr_pct`, `autoconsumo_lcoe_eur_per_mwh` *(nota: en las columnas `*_irr_pct`, las iteraciones sin TIR real se almacenan vacías / `NaN` en CSV y se contabilizan en `invalid_irr_count`; las columnas `*_npv_eur` y `*_lcoe_eur_per_mwh` tienen cero `NaN`)*.
- **JSONs intermedios:**
  - `data/processed/phase4_cashflows_summary.json` (`Phase4CashflowsIntermediate`, `T4.3` → `T4.4`/`T4.5`)
  - `data/processed/phase4_risk_analysis.json` (`Phase4RiskIntermediate`, `T4.4` → `T4.5`)
- **Manifiesto `SHA-256` (`T4.5`):** `data/processed/phase4_inputs_manifest.json` sellando `17` archivos (`phase0_summary.json`, `phase2_summary.json`, `phase3_summary.json`, `config/project_params.yaml`, los `12` CSV de flujos de caja y `phase4_montecarlo_samples.csv`).
- **Contrato raíz consolidado (`T4.5`):** `data/processed/phase4_summary.json` (`Phase4Summary`).
- **Figuras e informe (`T4.6`):**
  - `reports/figures/04_desglose_capex_lcoe_b2.png`
  - `reports/figures/04_flujos_caja_acumulados_30a.png`
  - `reports/figures/04_sensibilidad_tornado_van.png`
  - `reports/figures/04_montecarlo_van_distribucion.png`
  - `reports/04_informe_fase4.md`

### 3.2 `src/fv_dani/finance/inputs_loader.py` (`RF-040`)

- **`extract_bankable_energy_series(scenario: ScenarioSimulationSummary, lifetime_years: int) -> tuple[np.ndarray, np.ndarray]` (función pura):**
  - Valida que `scenario.layout_id` no comience por `"B1"` y pertenezca a `{"B2_FIXED", "B2_TRACKER"}`.
  - Extrae `p50_series = np.array([row.p50_mwh for row in scenario.exceedance.annual_series], dtype=np.float64)`.
  - Valida `len(p50_series) == lifetime_years`, finitud (`np.all(np.isfinite(p50_series))`) y no negatividad (`np.all(p50_series >= 0.0)`).
  - Construye la serie bancable `P90` de `30` años escalando `p50_series` por el factor de excedencia a vida útil de Fase 3:
    $$k_{P90,\text{30a}} = \begin{cases} \frac{E_{\text{30a,P90}}}{E_{\text{30a,P50}}} & \text{si } E_{\text{30a,P50}} > 0 \\ 0.0 & \text{si } E_{\text{30a,P50}} = 0 \end{cases}, \qquad E_{P90,\text{bancable}}(y) = E_{P50}(y) \cdot k_{P90,\text{30a}}$$
    Garantizando que $\sum_{y=1}^{30} E_{P90,\text{bancable}}(y) == \texttt{lifetime\_total\_p90\_mwh}$ exactamente (`9.371,23 MWh` en `B2_FIXED` y `10.953,72 MWh` en `B2_TRACKER`).
- **`validate_financial_config(fin_defaults: dict, fin_phase4: dict) -> None` (función pura):**
  - Valida que ningún `allowed_layout_ids` empiece por `"B1"`, que `lifetime_years >= 1`, `wacc_nominal >= 0.0`, `0.0 <= ivpee_tax_rate <= 1.0`, `0.0 <= corporate_tax_rate <= 1.0`, `0.0 <= icio_tax_rate <= 1.0`, `0.0 <= icio_pem_eligible_share <= 1.0`, `0.0 <= self_consumption_ratio <= 1.0`, `1 <= inverter_replacement_year <= lifetime_years`, `depreciation_years >= 1`, todos los costes unitarios `>= 0.0` y cotas triangulares Monte Carlo `min <= mode <= max` (`> 0`). Lanza `ValueError` explícito ante cualquier violación.
- **`build_market_assumptions_registry(fin_defaults: dict, fin_phase4: dict) -> List[MarketAssumptionRecord]` (función pura):**
  - Extrae programáticamente exactamente los **`40`** parámetros de referencia de mercado:
    1. `financial_defaults.wacc_nominal` (`1` parámetro, `yaml_section = "financial_defaults"`).
    2. `financial_phase4.capex.*` (`15` parámetros: `modules_eur_per_kwp`, `inverters_eur_per_kwp`, `structure_fixed_eur_per_kwp`, `structure_tracker_eur_per_kwp`, `bos_civil_fencing_eur_per_kwp`, `ct_transformer_fixed_eur`, `engineering_dev_pct_of_epc`, `contingency_pct_of_capex`, `mt_line_eur_per_m`, `csm_metering_center_eur`, `self_consumption_connection_eur`, `icio_tax_rate`, `icio_pem_eligible_share`, `inverter_replacement_year`, `inverter_replacement_eur_per_kwp`).
    3. `financial_phase4.opex.*` (`9` parámetros: `inflation_pct`, `om_fixed_eur_per_kwp_yr`, `om_tracker_eur_per_kwp_yr`, `insurance_eur_per_kwp_yr`, `asset_mgmt_market_rep_eur_yr`, `self_consumption_mgmt_eur_yr`, `land_lease_eur_per_ha_yr`, `land_lease_min_eur_yr`, `ibi_bice_eur_per_kwp_yr`).
    4. `financial_phase4.tax.depreciation_years` (`1` parámetro; excluyendo `bin_offset_limit_pct` y `bin_min_offset_eur` por ser normativa estatal vigente art. 26 Ley 27/2014 LIS, y `apply_ivpee_on_surplus` por ser interruptor fiscal booleano Ley 15/2012).
    5. `financial_phase4.prices.*` (`7` parámetros: `ppa_price_eur_per_mwh`, `ppa_escalation_pct`, `merchant_price_eur_per_mwh`, `merchant_escalation_pct`, `self_consumption_tariff_eur_per_mwh`, `self_consumption_surplus_eur_per_mwh`, `self_consumption_ratio`).
    6. Dispersión `financial_phase4.monte_carlo` (`7` parámetros: `price_sigma_pct`, `capex_min_mult`, `capex_mode_mult`, `capex_max_mult`, `opex_min_mult`, `opex_mode_mult`, `opex_max_mult`; excluyendo `n_iterations` y `seed` por ser parámetros de control numérico).
  - Etiqueta los `40` registros estrictamente con `classification = "assumption_market_benchmark"` y explicación didáctica en español.
- **`load_phase4_inputs(repo_root: Path) -> Phase4LoadedInputs`** *(dataclass conteniendo `phase0_summary`, `phase2_summary`, `phase3_summary`, `fin_defaults`, `fin_phase4`, `verified_inputs`, `energy_series_by_layout`, `scenarios_phase3_by_layout`, `market_assumptions`)*.

### 3.3 `src/fv_dani/finance/capex_opex_tax.py` (`RF-041`)

- **`compute_capex_breakdown(layout_id: str, structure_type: str, power_kwp: float, evacuation_mt_length_m: float, commercial_scenario: CommercialScenarioId, capex_cfg: dict, inflation_pct: float, plant_capex_mult: float = 1.0, evacuation_capex_mult: float = 1.0) -> CapexBreakdown` (función pura):**
  - `is_tracker = (structure_type == "TRACKER_1AX_NS_1V")`
  - Partidas planta multiplicadas por `plant_capex_mult` (`> 0` para sensibilidad Tornado/Monte Carlo):
    - `modules_eur = power_kwp * modules_eur_per_kwp * plant_capex_mult`
    - `inverters_eur = power_kwp * inverters_eur_per_kwp * plant_capex_mult`
    - `structure_eur = power_kwp * (structure_tracker_eur_per_kwp if is_tracker else structure_fixed_eur_per_kwp) * plant_capex_mult`
    - `bos_civil_fencing_eur = power_kwp * bos_civil_fencing_eur_per_kwp * plant_capex_mult`
    - `ct_transformer_eur = ct_transformer_fixed_eur * plant_capex_mult`
    - `direct_epc_plant_eur = modules_eur + inverters_eur + structure_eur + bos_civil_fencing_eur + ct_transformer_eur`
    - `engineering_dev_eur = direct_epc_plant_eur * (engineering_dev_pct_of_epc / 100.0)`
  - Evacuación / acometida multiplicada por `evacuation_capex_mult`:
    - Si `commercial_scenario != AUTOCONSUMO_LOCAL`:
      - `evacuation_mt_line_eur = evacuation_mt_length_m * mt_line_eur_per_m * evacuation_capex_mult`
      - `evacuation_csm_eur = csm_metering_center_eur * evacuation_capex_mult`
      - `self_consumption_connection_eur = 0.0`
    - Si `commercial_scenario == AUTOCONSUMO_LOCAL`:
      - `evacuation_mt_line_eur = 0.0`, `evacuation_csm_eur = 0.0`
      - `self_consumption_connection_eur = self_consumption_connection_eur_cfg * evacuation_capex_mult`
    - `evacuation_total_eur = evacuation_mt_line_eur + evacuation_csm_eur + self_consumption_connection_eur`
  - Contingencia e `ICIO`:
    - `contingency_eur = (direct_epc_plant_eur + engineering_dev_eur + evacuation_total_eur) * (contingency_pct_of_capex / 100.0)`
    - `icio_base_pem_eur = (direct_epc_plant_eur + evacuation_total_eur) * icio_pem_eligible_share`
    - `icio_tax_eur = icio_base_pem_eur * icio_tax_rate`
    - `total_capex_year0_eur = direct_epc_plant_eur + engineering_dev_eur + evacuation_total_eur + contingency_eur + icio_tax_eur`
    - `evacuation_share_of_capex_pct = (evacuation_total_eur / total_capex_year0_eur) * 100.0`
  - Reposición inversores Año `y_rep = inverter_replacement_year` (`15`):
    - `inverter_replacement_real_eur = power_kwp * inverter_replacement_eur_per_kwp * plant_capex_mult`
    - `inverter_replacement_nominal_eur = inverter_replacement_real_eur * ((1.0 + inflation_pct / 100.0) ** (y_rep - 1))`
- **`compute_opex_year1_breakdown(structure_type: str, power_kwp: float, parcel_area_ha: float, commercial_scenario: CommercialScenarioId, opex_cfg: dict, opex_mult: float = 1.0) -> OpexYear1Breakdown` (función pura):**
  - `om_eur = power_kwp * (om_tracker_eur_per_kwp_yr if is_tracker else om_fixed_eur_per_kwp_yr) * opex_mult`
  - `insurance_eur = power_kwp * insurance_eur_per_kwp_yr * opex_mult`
  - `asset_mgmt_eur = (self_consumption_mgmt_eur_yr if commercial_scenario == AUTOCONSUMO_LOCAL else asset_mgmt_market_rep_eur_yr) * opex_mult`
  - `land_lease_eur = max(parcel_area_ha * land_lease_eur_per_ha_yr, land_lease_min_eur_yr) * opex_mult`
  - `ibi_bice_eur = power_kwp * ibi_bice_eur_per_kwp_yr * opex_mult`
  - Año `y ∈ {1..30}`: cada partida multiplicada por `(1.0 + inflation_pct / 100.0) ** (y - 1)`.
- **`compute_annual_revenue_and_ivpee(year: int, energy_mwh: float, commercial_scenario: CommercialScenarioId, ppa_duration_years: int, prices_cfg: dict, inflation_pct: float, ivpee_tax_rate: float, apply_ivpee_on_surplus: bool = True, price_mult: float = 1.0) -> tuple[float, float, float, float, float]` (función pura):**
  - Devuelve `(gross_revenue_eur, revenue_self_consumed_eur, revenue_surplus_eur, effective_price_eur_per_mwh, ivpee_tax_eur)`:
    - `PPA_10Y_MERCHANT_20Y`: años `1..ppa_duration_years` → `price_y = ppa_price * (1 + ppa_esc)^(y-1) * price_mult`; años `> ppa_duration_years` → `price_y = merchant_price * (1 + merch_esc)^(y-1) * price_mult`; `gross_revenue_eur = energy_mwh * price_y`, `revenue_self_consumed_eur = 0.0`, `revenue_surplus_eur = 0.0`, `effective_price_eur_per_mwh = price_y`, `ivpee_tax_eur = gross_revenue_eur * ivpee_tax_rate`.
    - `MERCHANT_100`: años `1..30` → `price_y = merchant_price * (1 + merch_esc)^(y-1) * price_mult`; `gross_revenue_eur = energy_mwh * price_y`, `revenue_self_consumed_eur = 0.0`, `revenue_surplus_eur = 0.0`, `effective_price_eur_per_mwh = price_y`, `ivpee_tax_eur = gross_revenue_eur * ivpee_tax_rate`.
    - `AUTOCONSUMO_LOCAL`:
      - `tariff_y = self_tariff * (1 + infl)^(y-1) * price_mult` y `surplus_y = surplus_price * (1 + merch_esc)^(y-1) * price_mult`
      - `rev_self = energy_mwh * self_consumption_ratio * tariff_y` (`IVPEE = 0 %` exento Ley 15/2012)
      - `rev_surplus = energy_mwh * (1.0 - self_consumption_ratio) * surplus_y`
      - `gross_revenue_eur = rev_self + rev_surplus`
      - `effective_price_eur_per_mwh = self_consumption_ratio * tariff_y + (1.0 - self_consumption_ratio) * surplus_y` *(calculado directamente desde los precios unitarios ponderados sin dividir por `energy_mwh`, evitando `ZeroDivisionError` cuando `energy_mwh == 0.0`)*
      - `ivpee_tax_eur = (rev_surplus * ivpee_tax_rate) if apply_ivpee_on_surplus else 0.0`
- **`compute_annual_depreciation_schedule(total_capex_year0_eur: float, inverter_replacement_nominal_eur: float, inverter_replacement_year: int, depreciation_years: int, lifetime_years: int) -> np.ndarray` (función pura):**
  - Vector de longitud `lifetime_years` (`index 0 = Año 1`):
    - Amortización CAPEX inicial (100 % capitalizable conforme PGC NRV 2ª, IVA excluido por recuperable): lineal durante `eff_dep_years = min(depreciation_years, lifetime_years)` años (`1..20`).
    - Amortización reemplazo inversores Año `y_rep`: lineal durante `rem_years = lifetime_years - y_rep + 1` años (`15..30`, es decir, `16` años).
- **`compute_corporate_tax_with_bins(ebit_eur: float, bin_pool_start_eur: float, corporate_tax_rate: float, bin_offset_limit_pct: float = 70.0, bin_min_offset_eur: float = 1_000_000.0) -> tuple[float, float, float, float]` (función pura):**
  - Devuelve `(bin_applied_eur, bin_pool_end_eur, taxable_income_eur, corporate_tax_eur)`:
    - Si `ebit_eur < 0.0`: `(0.0, bin_pool_start_eur + abs(ebit_eur), 0.0, 0.0)`.
    - Si `ebit_eur >= 0.0`:
      - `max_offset = max(bin_min_offset_eur, (bin_offset_limit_pct / 100.0) * ebit_eur)`
      - `bin_applied = min(bin_pool_start_eur, ebit_eur, max_offset)`
      - `bin_pool_end = bin_pool_start_eur - bin_applied`
      - `taxable_income = ebit_eur - bin_applied`
      - `corporate_tax = taxable_income * corporate_tax_rate`

### 3.4 `src/fv_dani/finance/cashflow_model.py` (`RF-042`)

- **`compute_safe_irr_pct(cashflows: Sequence[float]) -> Optional[float]` (función pura):**
  - Si no existen simultáneamente al menos un valor `> 0` y uno `< 0`, o si `sum(cashflows[1:]) <= 0.0` (suma de flujos operativos no positiva), devuelve `None`.
  - Verifica además existencia de cambio de signo terminal coherente en el intervalo `[-0.95, 10.0]` (`npv(-0.95) * npv(10.0) <= 0.0`) para descartar trayectorias con flujos terminales negativos y raíces múltiples sin `TIR` única (en coherencia exacta con el filtro de Monte Carlo); si no hay cambio de signo válido, devuelve `None`.
  - Intenta `r = float(npf.irr(cashflows))`. Si `np.isfinite(r)` y `-0.95 <= r <= 10.0` y `abs(float(npf.npv(r, cashflows))) < 1e-2`, devuelve `r * 100.0`.
  - Respaldo determinista con `scipy.optimize.brentq(lambda x: float(npf.npv(x, cashflows)), -0.95, 10.0)`; en caso contrario devuelve `None`.
- **`compute_payback_years(cashflows: Sequence[float], wacc_nominal: Optional[float] = None) -> Optional[float]` (función pura):**
  - Si `wacc_nominal is None`, usa flujos simples (`cf_t`); si se proporciona `wacc_nominal >= 0`, usa flujos descontados `cf_t / ((1 + wacc_nominal) ** t)`.
  - Calcula acumulado `cum[t] = sum(step[0..t])`. Si `cum[0] >= 0.0` y `all(c >= 0.0 for c in cum)`, devuelve `0.0`. Si `cum[-1] < 0.0`, devuelve `None`.
  - Busca el último índice `t >= 1` tal que `cum[t - 1] < 0.0 <= cum[t]` (maneja limpiamente cualquier cruce temporal previo al reemplazo de inversores en Año `15`) e interpola: `(t - 1) + (-cum[t - 1]) / step[t]`.
- **`compute_lcoe_metrics(capex: CapexBreakdown, annual_rows: Sequence[AnnualCashflowRow], wacc_nominal: float) -> tuple[float, Optional[float], Optional[float]]` (función pura):**
  - $E_{\text{disc}} = \sum_{y=1}^{N} E_y \cdot \text{df}_y$, con $\text{df}_y = (1 + r)^{-y}$.
  - Si $E_{\text{disc}} \le 0.0$, devuelve `(0.0, None, None)` sin `ZeroDivisionError`.
  - `pv_pre_tax_costs = capex.total_capex_year0_eur + sum((row.total_opex_eur + row.capex_year_eur) * row.discount_factor for row in rows[1:])`
  - `pv_post_tax_costs = pv_pre_tax_costs + sum((row.ivpee_tax_eur + row.corporate_tax_eur) * row.discount_factor for row in rows[1:])`
  - `lcoe_pre_tax = pv_pre_tax_costs / E_disc`
  - `lcoe_post_tax = pv_post_tax_costs / E_disc`
- **`simulate_scenario_cashflows(...) -> tuple[ScenarioFinancialResult, List[AnnualCashflowRow]]` (función pura):**
  - Construye las `31` filas (`year = 0..30`), calcula `VAN` (`npf.npv`), `TIR`, `LCOE` pre/post impuestos, *Payback* simple y descontado, y `PI = 1.0 + npv_eur / capex.total_capex_year0_eur`.
- **`run_phase4_cashflows(repo_root: Path) -> Phase4CashflowsIntermediate`:**
  - Ejecuta las `12` combinaciones (`2` layouts `B2` × `3` escenarios comerciales × `2` excedencias `P50`/`P90`), escribe los `12` CSV de `31` filas en `data/processed/phase4_cashflows_*.csv` y persiste `data/processed/phase4_cashflows_summary.json`.

### 3.5 `src/fv_dani/finance/risk_analysis.py` (`RF-043`)

- **`run_tornado_sensitivity(loaded_inputs, layout_id, commercial_scenario, delta_pct: float = 20.0) -> TornadoAnalysisResult` (función pura):**
  - Evalúa `base_npv_eur` en `P50` y perturba aisladamente cada una de las `6` palancas en `1 - delta_pct/100` (`low`) y `1 + delta_pct/100` (`high`):
    1. `plant_capex` (`CAPEX planta EPC e ingeniería`)
    2. `evacuation_capex` (`CAPEX evacuación MT / acometida`)
    3. `electricity_price` (`Precio electricidad (PPA / Merchant / Tarifa)`)
    4. `annual_energy` (`Producción energética anual (30 años)`)
    5. `opex` (`OPEX operativo anual`)
    6. `wacc` (`Tasa de descuento WACC`)
  - Calcula `swing_eur = abs(npv_high_input_eur - npv_low_input_eur)` y ordena descendentemente por `swing_eur`.
  - *Nota didáctica sobre empate bilineal:* Dado que los ingresos anuales dependen bilinealmente de `energía × precio` (`(1 ± 0,20) × E × P`), las palancas `electricity_price` y `annual_energy` producen exactamente el mismo `swing_eur` en el análisis Tornado; el desempate determinista conserva el orden de declaración (`electricity_price` antes de `annual_energy`) y este hecho se explica explícitamente en `reports/04_informe_fase4.md`.
- **`run_monte_carlo_simulation(loaded_inputs, layout_id, commercial_scenario, n_iterations: int = 5000, seed: int = 42, mc_cfg: dict | None = None) -> tuple[MonteCarloResult, dict[str, np.ndarray]]` (función pura vectorizada):**
  - Usa `rng = np.random.default_rng(seed)` para reproducibilidad exacta bit a bit.
  - Muestrea `4` factores multiplicadores independientes de tamaño `(n_iterations,)`:
    - `energy_mult`: `np.clip(rng.normal(1.0, sigma_lifetime_avg_pct / 100.0, n_iterations), 0.50, 1.50)` (usando `sigma_lifetime_avg_pct` real leída de `phase3_summary.json`!).
    - `price_mult`: `np.clip(rng.normal(1.0, price_sigma_pct / 100.0, n_iterations), 0.25, 2.50)`.
    - `capex_mult`: `rng.triangular(capex_min_mult, capex_mode_mult, capex_max_mult, n_iterations)` (si `min == mode == max`, vector constante `mode` — soporta caso límite dispersión nula!). Se aplica uniformemente como **`plant_capex_mult = evacuation_capex_mult = capex_mult`**, escalando tanto el `CAPEX` de planta y evacuación/acometida Año `0` (incluyendo contingencia e `ICIO` proporcionales) como el reemplazo de inversores del Año `15`.
    - `opex_mult`: `rng.triangular(opex_min_mult, opex_mode_mult, opex_max_mult, n_iterations)` (si `min == mode == max`, vector constante `mode`).
  - Construye la matriz de flujos de caja vectorizada `(n_iterations, 31)` replicando exactamente la fiscalidad española (`IVPEE`, amortización `20` años + reposición, `BINs` art. 26 LIS, `IS 25 %`) — validada en tests unitarios contra `simulate_scenario_cashflows` con tolerancia `< 1e-6 €` cuando los `4` multiplicadores son `1.0`!
  - Calcula `npv_vec` y **`lcoe_vec`** vectorialmente usando **`lcoe_eur_per_mwh` (`LCOE` total post-impuestos: `CAPEX` + reposición + `OPEX` + `IVPEE` + `IS` descontados entre energía descontada)**, coherente con `*_lcoe_eur_per_mwh` en CSV y con la identidad `VAN == 0 ⟺ Precio_disc == LCOE_post_tax`.
  - Resuelve `irr_vec` (en `%`) con bisección vectorizada sobre `[-0.95, 5.0]` (`60` iteraciones, precisión `< 1e-10`) únicamente en aquellas iteraciones con cambio de signo válido `npv(-0.95) * npv(5.0) <= 0` y suma de flujos operativos `> 0`; este filtro descarta intencionadamente las trayectorias con flujos terminales negativos (`fcf[30] < 0`) que presentan múltiples raíces sin `TIR` única, dejándolas como `NaN` y contabilizándolas en `invalid_irr_count`.
  - Calcula `prob_npv_positive_pct = 100.0 * float(np.mean(npv_vec > 0.0))` y `prob_irr_gt_wacc_pct = 100.0 * float(np.mean(np.isfinite(irr_vec) & (irr_vec > wacc_nominal_pct)))` sobre el total de las `n_iterations` (`0,0 %` si `valid_irr_count == 0`).
- **`run_phase4_risk_analysis(repo_root: Path) -> Phase4RiskIntermediate`:**
  - Ejecuta Tornado y Monte Carlo (`N = 5.000`, `seed = 42`) sobre `B2_TRACKER` para `PPA_10Y_MERCHANT_20Y` y `AUTOCONSUMO_LOCAL`, exporta `data/processed/phase4_montecarlo_samples.csv` y persiste `data/processed/phase4_risk_analysis.json`.

### 3.6 `src/fv_dani/finance/gate4_matrix.py` (`RF-044`)

- **`build_layout_economic_comparisons(scenarios: Sequence[ScenarioFinancialResult]) -> List[LayoutEconomicComparisonItem]` (función pura):**
  - Compara `B2_FIXED` vs. `B2_TRACKER` para cada una de las `6` combinaciones `(CommercialScenarioId, ExceedanceLevel)`, seleccionando `better_npv_layout_id` por mayor `npv_eur` (empate a favor de `"B2_FIXED"`).
- **`evaluate_gate4_criteria_for_case(scenario: ScenarioFinancialResult, mc_result: MonteCarloResult, reference_price_eur_per_mwh: float, thresholds: dict, p90_scenario: Optional[ScenarioFinancialResult] = None, autoconsumo_scenario: Optional[ScenarioFinancialResult] = None) -> tuple[GateVerdict, List[Gate4CriterionEvaluation]]` (función pura):**
  - Evalúa de forma determinista los `5` criterios definidos en `spec.md` (`RF-044`):
    1. *Rentabilidad `VAN` (`P50`)* (`> 0 €` `GO`; `[-15 %·CAPEX_0, 0]` `CONDICIONADO`; `< -15 %·CAPEX_0` `NO_GO`)
    2. *`TIR` frente a `WACC`* (`>= WACC + 1,5 p.p.` `GO`; `[WACC, WACC + 1,5 p.p.)` `CONDICIONADO`; `None` o `< WACC` `NO_GO`)
    3. *Competitividad `LCOE` frente a Precio de Referencia* (usa estrictamente **`scenario.lcoe_eur_per_mwh`**, `LCOE` total post-impuestos: `<= 1,00 × P_ref` `GO`; `(1,00, 1,25] × P_ref` `CONDICIONADO`; `None` o `> 1,25 × P_ref` `NO_GO`)
    4. *Recuperación de Inversión (Payback Descontado)* (`<= 15,0` años `GO`; `(15,0, 22,0]` `CONDICIONADO`; `None` o `> 22,0` `NO_GO`)
    5. *Robustez al Riesgo (Monte Carlo `P(VAN > 0)`)* (`>= 75,0 %` `GO`; `[40,0 %, 75,0 %)` `CONDICIONADO`; `< 40,0 %` `NO_GO`)
- **`evaluate_gate4_matrix(...) -> Gate4Assessment` (función pura):**
  - Evalúa los `5` criterios sobre el caso comercial base (`PPA_10Y_MERCHANT_20Y`, `P50`, `B2_TRACKER`) con `reference_price = prices_cfg["ppa_price_eur_per_mwh"]` (`48,0 €/MWh`), obteniendo `financial_phase4_verdict`.
  - Evalúa en paralelo los mismos `5` criterios sobre `AUTOCONSUMO_LOCAL` (`P50`, `B2_TRACKER`) calculando `effective_price_year1` directamente desde `prices_cfg` de forma pura (`self_consumption_ratio * self_consumption_tariff_eur_per_mwh + (1.0 - self_consumption_ratio) * self_consumption_surplus_eur_per_mwh`, `103,0 €/MWh`), obteniendo `self_consumption_sensitivity_verdict`.
  - Consolida el **doble veredicto obligatorio**: `overall_verdict` aplica prioridad `NO_GO > CONDICIONADO > GO` sobre `(inherited_phase1_verdict, inherited_phase2_overall_verdict, inherited_phase3_overall_verdict, financial_phase4_verdict)`.
- **`run_gate4_evaluation(repo_root: Path) -> Phase4Summary`:**
  - Lee de forma no destructiva Fases 0–3 + intermedios `T4.3`/`T4.4`, calcula los `17` digests `SHA-256` en `data/processed/phase4_inputs_manifest.json` y escribe `data/processed/phase4_summary.json` fijando las rutas canónicas de `figure_paths` y `didactic_report_md_path`.

### 3.7 `src/fv_dani/finance/phase4_reporting.py` (`RF-045`)

- **Backend gráfico obligatorio:** Configura `matplotlib.use("Agg")` antes de importar `pyplot` para ejecución 100 % *headless*.
- **`generate_phase4_figures(phase4_summary: Phase4Summary, repo_root: Path) -> List[Path]`:**
  1. `reports/figures/04_desglose_capex_lcoe_b2.png`: `2` paneles (`1×2`, `150+ dpi`): (a) Barras apiladas de `CAPEX` Año 0 (`k€` y `€/kWp`) para `B2_FIXED` y `B2_TRACKER` en Venta a Red (`PPA`) vs. `AUTOCONSUMO_LOCAL`, resaltando visualmente el peso de los `3,00 km` de línea MT + `CSM`; (b) Comparativa de `LCOE` (`€/MWh`, pre-impuestos y total) frente a líneas horizontales de referencia `PPA` (`48 €/MWh`), *Merchant* (`42 €/MWh`) y Autoconsumo efectivo (`103 €/MWh`).
  2. `reports/figures/04_flujos_caja_acumulados_30a.png`: `2` paneles: (a) Curvas de flujo de caja acumulado descontado (`Año 0..30`, `k€`) para `B2_TRACKER` y `B2_FIXED` en `PPA`, *Merchant* y `AUTOCONSUMO_LOCAL` (`P50` en trazo sólido y `P90` en banda/discontinuo), marcando la línea cero (`Payback`) y el escalón de reposición de inversores en Año `15`; (b) Flujo de caja anual `FCFF` (`Año 1..30`) de `B2_TRACKER` en `PPA` vs. `AUTOCONSUMO_LOCAL`.
  3. `reports/figures/04_sensibilidad_tornado_van.png`: `2` paneles horizontales comparativos (`Tornado ±20 %` sobre `VAN`): (a) Caso base Venta a Red (`PPA_10Y_MERCHANT_20Y`, `B2_TRACKER`) y (b) Sensibilidad `AUTOCONSUMO_LOCAL` (`B2_TRACKER`), diferenciando claramente impacto a la baja (`-20 %`) y al alza (`+20 %`) alrededor del `VAN` base.
  4. `reports/figures/04_montecarlo_van_distribucion.png`: `2` paneles de histogramas de distribución del `VAN` (`N = 5.000` iteraciones desde `phase4_montecarlo_samples.csv`): (a) `PPA_10Y_MERCHANT_20Y` (`B2_TRACKER`) y (b) `AUTOCONSUMO_LOCAL` (`B2_TRACKER`), señalando línea vertical `VAN = 0 €`, cuantiles `P10`, `P50`, `P90` y cajetín con `P(VAN > 0)` y `P(TIR > WACC)`.
- **`generate_phase4_didactic_report(phase4_summary: Phase4Summary, repo_root: Path) -> Path`:**
  - Genera `reports/04_informe_fase4.md` leyendo al 100 % sus cifras de `phase4_summary.json`, con lenguaje claro y formato seguro para valores `None` (`"N/A"`), incluyendo:
    1. Continuidad del estudio `FV_DANI`, descarte de `B1` y doble veredicto frente a Fases 0–3.
    2. Estructura de `CAPEX`, impacto cuantitativo de los `3,00 km` de línea MT en `~211 kWp`, reemplazo de inversores Año `15` y `OPEX` indexado (con `04_desglose_capex_lcoe_b2.png`).
    3. Guía didáctica de fiscalidad solar española (`ICIO`, `IBI/BICE`, `IVPEE 7 %` vs. `0 %` autoconsumo, amortización `20` años, `BINs` art. 26 LIS e `IS 25 %`).
    4. Explicación intuitiva de `WACC`, `LCOE`, `VAN`, `TIR`, *Payback* y `PI`, tabla completa de los `12` escenarios (`B2_FIXED` vs. `B2_TRACKER` en `PPA`, *Merchant*, `AUTOCONSUMO_LOCAL` × `P50`/`P90`) y curvas a `30` años (`04_flujos_caja_acumulados_30a.png`).
    5. Política *Zero-Hallucination*: tabla separada de **Datos Verificados (Fases 0–3)**, **Tipos Fiscales Estatales (`financial_defaults`)** y **Tabla Completa de `40` Supuestos de Mercado (`assumption_market_benchmark`)**.
    6. Análisis de Riesgo: Tornado `±20 %` (`04_sensibilidad_tornado_van.png`, explicando didácticamente el empate exacto `electricity_price` vs. `annual_energy` por la naturaleza bilineal `energía × precio` del ingreso anual) y Simulación de Monte Carlo `N = 5.000` (`04_montecarlo_van_distribucion.png`).
    7. Matriz final **Gate 4** (doble veredicto + comparativa autoconsumo).
    8. **Conclusión Integral del Estudio de Viabilidad `FV_DANI` (Fases 0 a 4):** síntesis consolidada de los Gates `0 → 1 → 2 → 3 → 4`, lecciones técnicas/regulatorias/económicas aprendidas y opciones realistas de re-enfoque.
    9. Control de calidad SDD y manifiesto criptográfico `SHA-256` (`17` artefactos).

---

## 4. Decisiones Técnicas y Alternativas Descartadas

1. **Modelo financiero *Unlevered* (Proyecto Puro al `WACC = 7,5 %`) en lugar de *Project Finance* apalancado con deuda bancaria:**
   - *Decisión:* Descontar el flujo de caja libre del proyecto (`FCFF`) al `wacc_nominal = 7,5 %` ya existente en `config/project_params.yaml` (`financial_defaults`), midiendo la viabilidad intrínseca del activo sin distorsiones de ingeniería financiera.
   - *Alternativa descartada:* Introducir un préstamo *project finance* (`70 %` deuda / `DSCR`), inviable en la práctica para una instalación de `211 kWp` (`~220–420 k€`) donde no existen costes de transacción de *project finance* sin recurso y además exigiría inventar tipos de interés y comisiones bancarias adicionales.
2. **Escalado de la serie `P90` de `30` años por el factor bancable de vida útil (`lifetime_total_p90_mwh / lifetime_total_p50_mwh`):**
   - *Decisión:* Multiplicar la serie anual `P50(y)` de Fase 3 por `lifetime_total_p90_mwh / lifetime_total_p50_mwh` (`σ_lifetime_avg_pct`, que reduce la variabilidad interanual por `1/sqrt(30)`), logrando que la suma energética de los `30` años del modelo financiero coincida exactamente con `lifetime_total_p90_mwh` (`9.371,23 MWh` / `10.953,72 MWh`).
   - *Alternativa descartada:* Usar directamente `annual_series[y].p90_mwh` en cada año (que aplicaría un año climático malo 1-en-10 los `30` años consecutivos, sobreestimando artificialmente el riesgo climático acumulado).
3. **Capitalización del `ICIO` en la base amortizable conforme al PGC español (NRV 2ª) y exclusión del IVA:**
   - *Decisión:* Excluir el IVA (neutro/recuperable para sociedades promotoras) y capitalizar el `ICIO` (tributo indirecto no recuperable inherente a la construcción) amortizándolo linealmente junto al inmovilizado durante `20` años, aplicando además la regla española de `BINs` (art. 26 LIS: `70 %` con mínimo `1.000.000 €`).
   - *Alternativa descartada:* Gasto fiscal inmediato del `ICIO` en Año `0` sin amortización o ignorar `BINs` (que sobreestimaría artificialmente el Impuesto de Sociedades tras años iniciales de pérdidas contables).
4. **Cálculo vectorizado de Monte Carlo en NumPy (`5.000` iteraciones) con bisección vectorizada para `TIR`:**
   - *Decisión:* Vectorizar la matriz `(5000, 31)` en NumPy y resolver la `TIR` mediante `60` iteraciones de bisección vectorizada sobre `[-0,95, 5,0]` (validada contra `npf.irr` en tests unitarios), manteniendo el tiempo total de Monte Carlo en `< 0,2 s` y evitando raíces complejas espurias.
   - *Alternativa descartada:* Bucle Python llamando `5.000 × 2 = 10.000` veces a `npf.irr` (resolución de autovalores de matrices `30 × 30`), mucho más lento (`~6–10 s` en cada ejecución de tests) y propenso a ambigüedad de raíces múltiples por el flujo negativo del Año `15`.
5. **Dos definiciones explícitas de `LCOE` (`lcoe_pre_tax_eur_per_mwh` y `lcoe_eur_per_mwh` post-impuestos):**
   - *Decisión:* Calcular y reportar ambos `LCOE` descontados al `WACC`, garantizando que `lcoe_eur_per_mwh` (incluyendo `CAPEX`, reposición, `OPEX`, `IVPEE` e `IS`) cumple la identidad económica exacta de umbral de rentabilidad frente al precio medio descontado (`VAN == 0 ⟺ Precio == LCOE_post_tax`), mientras `lcoe_pre_tax_eur_per_mwh` aísla el coste técnico puro para fines didácticos.
   - *Alternativa descartada:* Reportar solo `LCOE` pre-impuestos, lo que podría generar aparente contradicción en casos donde `Precio > LCOE_pre_tax` pero `VAN < 0` debido al impacto del `IVPEE 7 %` e `IS 25 %`.

---

## 5. Estrategia de Tests (`pytest` + `@pytest.mark.rf`)

Toda la suite de Fase 4 se ejecuta **100 % offline (0 llamadas de red)** y marca cada test con `@pytest.mark.rf("RF-04X")`:

- **Tests unitarios deterministas (datos sintéticos / `tmp_path`, 100 % offline):**
  - `T4.1` (`test_rf040_schemas_and_config.py`, `RF-040`–`RF-045`): Retrocompatibilidad total (`audit_harness`, `financial_defaults` intacto), bloque literal `financial_phase4` en YAML, aislamiento de `finance/__init__.py` (`__all__ == []`), todos los modelos Pydantic Fase 4 y sus `@model_validator` (descuadre en `CapexBreakdown`/`OpexYear1Breakdown` → `ValueError`; `payback_discounted < payback_simple` → `ValueError`; orden de cuantiles violado en `DistributionStats` → `ValueError`; `valid_irr + invalid_irr != N` → `ValueError`; Tornado desordenado → `ValueError`; inclusión de `B1` en `Phase4Summary` → `ValueError`; clasificación distinta de `assumption_market_benchmark` → `ValueError`).
  - `T4.2` (`test_rf040_inputs_loader.py`, `RF-040`): Rechazo de escenarios `B1`, rechazo de series anuales truncadas/negativas/con `NaN`, validación exacta de sumas `P50`/`P90` bancables frente a Fase 3, rechazo de parámetros fiscales/financieros inválidos, construcción de los `40` supuestos `assumption_market_benchmark`, e integración offline leyendo `phase0_summary.json`, `phase2_summary.json` y `phase3_summary.json` reales.
  - `T4.3` (`test_rf041_capex_opex_tax.py` y `test_rf042_cashflow_model.py`, `RF-041`, `RF-042`): Desglose exacto `CAPEX` (`B2_TRACKER > B2_FIXED`), evacuación MT `3.004,087 m` vs. `0 €` en autoconsumo, mínimo anual de arrendamiento vs. superficie grande, inflación `0 %` vs. `2 %`, `IVPEE 7 %` en venta a red vs. `0 %` en autoconsumido, amortización `20` años + reposición Año `15`, arrastre/agotamiento de `BINs` sin impuestos negativos; casos límite `WACC == 0`, precio `0 €/MWh` (`VAN < 0`, `TIR = None`, `Payback = None`), energía `0 MWh` (`LCOE = None`, cero `ZeroDivisionError`), `PI > 1 ⟺ VAN > 0`, `VAN(P90) <= VAN(P50)`, y generación de los `12` CSV reales de `31` filas sin `NaN`.
  - `T4.4` (`test_rf043_risk_analysis.py`, `RF-043`): Orden descendente y monotonicidad del Tornado (`6` palancas), equivalencia exacta `< 1e-6 €` del motor vectorizado Monte Carlo frente a `simulate_scenario_cashflows` con multiplicadores `1,0`, reproducibilidad bit a bit con `seed = 42`, divergencia controlada con `seed = 99`, colapso determinista con dispersión nula (`std == 0`), manejo seguro de `valid_irr_count == 0`, y ejecución real `N = 5.000` generando `phase4_risk_analysis.json` y `phase4_montecarlo_samples.csv`.
  - `T4.5` (`test_rf044_gate4_matrix.py`, `RF-044`): Evaluación determinista de los `5` criterios Gate 4 en casos sintéticos `GO`, `CONDICIONADO` y `NO_GO`, preservación obligatoria de `overall_verdict == NO_GO` cuando `inherited_phase1_verdict == NO_GO` incluso si `financial_phase4_verdict == GO`, comparativa `B2_FIXED` vs. `B2_TRACKER`, manifiesto `SHA-256` (`17` artefactos), verificación no destructiva de Fases 0–3 y validación de `phase4_summary.json`.
  - `T4.6` (`test_rf045_phase4_reporting.py`, `RF-045`): Generación *headless* (`Agg`) de las `4` figuras PNG sobre `tmp_path` con cabeceras PNG válidas (`\x89PNG`), manejo seguro de `TIR = None` / `Payback = None` sin `"None"` literal, presencia de todas las secciones didácticas obligatorias y tabla de `40` supuestos `assumption_market_benchmark` en `reports/04_informe_fase4.md`, trazabilidad numérica contra `phase4_summary.json` y suite completa del repositorio (`Fases 0 + 1 + 2 + 3 + 4`) al 100 % en verde.
