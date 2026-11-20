# Plan Técnico de Implementación — `SPEC-03-simulacion-pvlib`

## 1. Arquitectura de Módulos y Trazabilidad de Requisitos (`RF`)

La Fase 3 introduce el subpaquete `src/fv_dani/simulation/` preservando al **100 % intactos todos los módulos, contratos Pydantic, configuraciones YAML y 94 tests de Fase 0, Fase 1 y Fase 2**. Toda la ejecución de Fase 3 es **100 % offline** (consume exclusivamente archivos locales de `data/raw/phase2/`, `data/processed/` y `config/project_params.yaml`, sin ninguna llamada de red) y simula únicamente los dos escenarios aprobados por el usuario (**`B2_FIXED`** y **`B2_TRACKER`**; **`B1` descartado**).

| Módulo / Archivo | Responsabilidad Principal | Requisitos Cubiertos |
| :--- | :--- | :--- |
| `src/fv_dani/schemas.py` | Añade al final los contratos Pydantic v2 de Fase 3 con sufijos de unidad explícitos (`_deg`, `_m`, `_c`, `_kw`, `_kwp`, `_kwac`, `_kwh`, `_mwh`, `_kwh_m2`, `_kwh_kwp`, `_pct`, `_h`) y validadores estrictos (conservación telescópica del *waterfall*, orden `P99 < P90 < P75 < P50`, exclusión de `B1`, `12` meses, `30` años), preservando intactos los contratos de Fases 0, 1 y 2. | `RF-030` a `RF-035` |
| `config/project_params.yaml` | Añade al final el bloque literal `simulation_phase3` (parámetros ópticos, térmicos, viento, pérdidas secuenciales, degradación anual, incertidumbres de modelo y umbrales Gate 3), preservando al 100 % las claves de Fases 0, 1 y 2. | `RF-030` a `RF-034` |
| `src/fv_dani/simulation/__init__.py` | Inicializa el subpaquete exclusivamente con docstring y `__all__: list[str] = []` (sin re-exportar submódulos de `T3.2`–`T3.6`, garantizando aislamiento total de `T3.1`). | Infraestructura base |
| `src/fv_dani/simulation/inputs_loader.py` | Carga y valida `pvgis_tmy_8760h.json` (`8.760 h`, normalización a año no bisiesto `2019` UTC, cero `NaN`, metadata `irradiance_time_offset`), `pvgis_printhorizon.json` (conversión azimut PVGIS → brújula e interpolación cíclica `0..360°`) y layouts aprobados `B2_FIXED`/`B2_TRACKER` desde `phase2_layout_comparison.json` (rechazando explícitamente `B1`). | `RF-030` |
| `src/fv_dani/simulation/pvlib_engine.py` | Motor físico horario `8.760 h` con **`pvlib 0.16.1`**: posición solar en `timestamp_utc + irradiance_time_offset`, máscara de horizonte DEM, `singleaxis` + *backtracking* (`GCR 0,38`, `±55°`), transposición **Perez**, `iam.physical`, ley potencial de viento `10 m → 2 m`, `pvsyst_cell`, cadena térmica y eléctrica DC/AC con *clipping* en `power_kwac`, y exportación CSV (`phase3_hourly_b2_fixed.csv`, `phase3_hourly_b2_tracker.csv`). | `RF-031` |
| `src/fv_dani/simulation/loss_analysis.py` | Árbol completo de `12` etapas de pérdidas (*waterfall* con conservación exacta), `PR` IEC 61724-1, rendimiento específico, factores de capacidad DC/AC, horas equivalentes, métricas de *clipping*, tabla mensual (`12` meses), proyección de degradación compuesta a `30` años y comparativa cuantitativa `B2_FIXED` vs. `B2_TRACKER`. | `RF-032` |
| `src/fv_dani/simulation/uncertainty.py` | Combinación en cuadratura (`RSS`) de `σ_interanual` verificada de `MRcalc` (`GII_design` `3,54 %` para fija; `GII_opt` `3,68 %` como proxy documentado para seguidor) con incertidumbres YAML (`assumption_not_datasheet`), cálculo `P50/P75/P90/P99` con `scipy.stats.norm.ppf` para Año 1, serie anual `1..30` y acumulado bancable `30` años (`σ_interanual / sqrt(N)`). | `RF-033` |
| `src/fv_dani/simulation/gate3_matrix.py` | Validación cruzada `pvlib` vs. `PVGIS` (`H(i)_y` y `E_y`), matriz determinista **Gate 3** (`5` criterios técnicos + doble veredicto explícito frente a `NO_GO` heredado de Fase 1/2), registro explícito de supuestos `assumption_not_datasheet`, manifiesto `SHA-256` (`phase3_inputs_manifest.json`) y contrato consolidado `data/processed/phase3_summary.json`. | `RF-034` |
| `src/fv_dani/simulation/phase3_reporting.py` | Generación *headless* (`matplotlib` backend `Agg`) de las `4` figuras PNG en `reports/figures/` y redacción del informe didáctico obligatorio `reports/03_informe_fase3.md` (`AGENTS.md` §1) con trazabilidad numérica 100 % a `phase3_summary.json` y separación explícita datos verificados vs. supuestos de ingeniería. | `RF-035` |

---

## 2. Contratos de Datos Exactos (`src/fv_dani/schemas.py`)

Se conservan sin modificación todos los modelos de Fase 0, Fase 1 y Fase 2 (`GateVerdict`, `Phase0Summary`, `Phase1Summary`, `LayoutScenarioResult`, `PvgisSolarResourceResult`, `Phase2Summary`, etc.) y se añaden al final de `src/fv_dani/schemas.py` los siguientes contratos Pydantic v2 de Fase 3:

```python
# ---------------------------------------------------------------------------
# Contratos de datos Pydantic v2 — Fase 3 (SPEC-03-simulacion-pvlib)
# ---------------------------------------------------------------------------


class Phase3FileDigest(BaseModel):
    """Registro de integridad SHA-256 de un archivo de entrada o salida de Fase 3 (RF-034)."""

    artifact_key: str
    role: str  # "INPUT_PHASE2_RAW", "INPUT_PHASE2_PROCESSED", "INPUT_CONFIG", "OUTPUT_HOURLY_CSV"
    file_path: str
    sha256: str = Field(..., min_length=64, max_length=64)
    size_bytes: int = Field(..., ge=0)
    verified_at_utc: str


class EngineeringAssumptionRecord(BaseModel):
    """Registro explícito de supuesto parametrizado de ingeniería (Política assumption_not_datasheet)."""

    parameter_key: str
    label: str
    value: float
    unit: str
    classification: str = Field(
        default="assumption_not_datasheet",
        pattern=r"^assumption_not_datasheet$",
    )
    yaml_section: str = "simulation_phase3"
    rationale: str


class MeteoInputSummary(BaseModel):
    """Resumen validado de las entradas meteorológicas TMY y horizonte DEM (RF-030)."""

    tmy_file_path: str
    horizon_file_path: str
    radiation_db: str
    meteo_db: str
    latitude_deg: float = Field(..., ge=-90.0, le=90.0)
    longitude_deg: float = Field(..., ge=-180.0, le=180.0)
    elevation_m: float
    reference_year_utc: int
    irradiance_time_offset_h: float
    solar_time_offset_applied_h: float
    solar_time_offset_justification: str
    tmy_hours_count: int = Field(..., ge=8760, le=8760)
    annual_ghi_kwh_m2: float = Field(..., ge=0.0)
    annual_dni_kwh_m2: float = Field(..., ge=0.0)
    annual_dhi_kwh_m2: float = Field(..., ge=0.0)
    temp_air_mean_c: float
    temp_air_min_c: float
    temp_air_max_c: float
    wind_speed_10m_mean_m_s: float = Field(..., ge=0.0)
    wind_speed_2m_mean_m_s: float = Field(..., ge=0.0)
    horizon_points_count: int = Field(..., ge=2)
    horizon_max_deg: float = Field(..., ge=0.0, le=90.0)
    horizon_mean_deg: float = Field(..., ge=0.0, le=90.0)


class LossWaterfallStep(BaseModel):
    """Etapa secuencial del árbol completo de pérdidas (RF-032)."""

    stage_id: str
    stage_label: str
    energy_in_kwh: float = Field(..., ge=0.0)
    loss_kwh: float  # Puede ser negativo en la etapa térmica si hay ganancia neta en clima frío
    loss_pct_of_prev: float
    loss_pct_of_nominal: float
    energy_out_kwh: float = Field(..., ge=0.0)

    @model_validator(mode="after")
    def _check_step_conservation(self) -> "LossWaterfallStep":
        expected_loss = self.energy_in_kwh - self.energy_out_kwh
        if abs(self.loss_kwh - expected_loss) > 1e-2:
            raise ValueError(
                f"Descuadre en etapa {self.stage_id}: "
                f"energy_in ({self.energy_in_kwh}) - energy_out ({self.energy_out_kwh}) != loss ({self.loss_kwh})"
            )
        return self


class LossTreeResult(BaseModel):
    """Árbol completo de pérdidas (12 etapas telescópicas) y PR IEC 61724-1 (RF-032)."""

    poa_unshaded_energy_kwh: float = Field(..., ge=0.0)
    poa_nominal_energy_kwh: float = Field(..., ge=0.0)  # Base IEC 61724 (tras máscara horizonte DEM)
    annual_energy_net_kwh: float = Field(..., ge=0.0)
    total_loss_from_nominal_kwh: float
    total_loss_from_nominal_pct: float
    performance_ratio_pct: float = Field(..., ge=0.0)
    steps: List[LossWaterfallStep] = Field(..., min_length=12, max_length=12)

    @model_validator(mode="after")
    def _check_telescopic_conservation(self) -> "LossTreeResult":
        if abs(self.steps[0].energy_in_kwh - self.poa_unshaded_energy_kwh) > 1e-2:
            raise ValueError("La etapa 0 del waterfall debe iniciar en poa_unshaded_energy_kwh.")
        if abs(self.steps[0].energy_out_kwh - self.poa_nominal_energy_kwh) > 1e-2:
            raise ValueError("La salida de la etapa horizon_dem debe coincidir con poa_nominal_energy_kwh.")
        for idx in range(len(self.steps) - 1):
            curr_out = self.steps[idx].energy_out_kwh
            next_in = self.steps[idx + 1].energy_in_kwh
            if abs(curr_out - next_in) > 1e-2:
                raise ValueError(
                    f"Ruptura telescópica entre {self.steps[idx].stage_id} ({curr_out}) "
                    f"y {self.steps[idx + 1].stage_id} ({next_in})."
                )
        if abs(self.steps[-1].energy_out_kwh - self.annual_energy_net_kwh) > 1e-2:
            raise ValueError("La salida final del waterfall debe coincidir con annual_energy_net_kwh.")
        sum_losses = sum(s.loss_kwh for s in self.steps)
        expected_total = self.poa_unshaded_energy_kwh - self.annual_energy_net_kwh
        if abs(sum_losses - expected_total) > 0.05:
            raise ValueError(
                f"Suma de pérdidas ({sum_losses}) != diferencia inicio-fin ({expected_total})."
            )
        return self


class MonthlySimulationEntry(BaseModel):
    """Agregación mensual (12 meses) de la simulación horaria pvlib (RF-032)."""

    month: int = Field(..., ge=1, le=12)
    poa_kwh_m2: float = Field(..., ge=0.0)
    energy_net_kwh: float = Field(..., ge=0.0)
    energy_net_mwh: float = Field(..., ge=0.0)
    specific_yield_kwh_kwp: float = Field(..., ge=0.0)
    performance_ratio_pct: float = Field(..., ge=0.0)
    clipping_loss_kwh: float = Field(..., ge=0.0)
    mean_temp_cell_c: float


class UncertaintyBudget(BaseModel):
    """Desglose del presupuesto de incertidumbre combinado en cuadratura RSS (RF-033)."""

    interannual_source_variable: str  # "GII_design" (fija) o "GII_opt" (proxy documentado seguidor)
    interannual_proxy_note: str
    sigma_interannual_pct: float = Field(..., ge=0.0)
    sigma_dni_reference_pct: float = Field(..., ge=0.0)
    sigma_satellite_data_pct: float = Field(..., ge=0.0)
    sigma_transposition_pct: float = Field(..., ge=0.0)
    sigma_pv_model_pct: float = Field(..., ge=0.0)
    sigma_soiling_availability_pct: float = Field(..., ge=0.0)
    sigma_degradation_pct: float = Field(..., ge=0.0)
    sigma_total_year1_pct: float = Field(..., ge=0.0)
    sigma_lifetime_avg_pct: float = Field(..., ge=0.0)


class ExceedanceMetrics(BaseModel):
    """Niveles probabilísticos de excedencia P50 / P75 / P90 / P99 (RF-033)."""

    sigma_applied_pct: float = Field(..., ge=0.0)
    p50_mwh: float = Field(..., ge=0.0)
    p75_mwh: float = Field(..., ge=0.0)
    p90_mwh: float = Field(..., ge=0.0)
    p99_mwh: float = Field(..., ge=0.0)
    p50_specific_yield_kwh_kwp: float = Field(..., ge=0.0)
    p75_specific_yield_kwh_kwp: float = Field(..., ge=0.0)
    p90_specific_yield_kwh_kwp: float = Field(..., ge=0.0)
    p99_specific_yield_kwh_kwp: float = Field(..., ge=0.0)
    p90_to_p50_ratio: float = Field(..., ge=0.0, le=1.0)

    @model_validator(mode="after")
    def _check_exceedance_ordering(self) -> "ExceedanceMetrics":
        if self.sigma_applied_pct == 0.0:
            for val_name, val in (
                ("p75_mwh", self.p75_mwh),
                ("p90_mwh", self.p90_mwh),
                ("p99_mwh", self.p99_mwh),
            ):
                if abs(val - self.p50_mwh) > 1e-6:
                    raise ValueError(
                        f"Con sigma_applied_pct == 0.0, {val_name} ({val}) debe igualar p50_mwh ({self.p50_mwh})."
                    )
        elif self.p50_mwh > 0.0:
            if not (self.p75_mwh < self.p50_mwh):
                raise ValueError(
                    f"Orden probabilístico violado con sigma > 0: "
                    f"P75={self.p75_mwh} debe ser < P50={self.p50_mwh}."
                )
            if self.p75_mwh > 0.0:
                if not (self.p90_mwh < self.p75_mwh):
                    raise ValueError(
                        f"Orden probabilístico violado con sigma > 0: "
                        f"P90={self.p90_mwh} debe ser < P75={self.p75_mwh}."
                    )
            elif self.p90_mwh != 0.0:
                raise ValueError(
                    f"Con P75 saturado en 0.0, P90 ({self.p90_mwh}) debe ser 0.0."
                )
            if self.p90_mwh > 0.0:
                if not (self.p99_mwh < self.p90_mwh):
                    raise ValueError(
                        f"Orden probabilístico violado: P99={self.p99_mwh} debe ser < P90={self.p90_mwh}."
                    )
            elif self.p99_mwh != 0.0:
                raise ValueError(
                    f"Con P90 saturado en 0.0, P99 ({self.p99_mwh}) debe ser 0.0."
                )
        return self


class AnnualDegradationExceedanceEntry(BaseModel):
    """Producción degradada y niveles P50/P75/P90/P99 para un año de vida útil (RF-032, RF-033)."""

    year: int = Field(..., ge=1)
    degradation_factor: float = Field(..., gt=0.0, le=1.0)
    sigma_year_pct: float = Field(..., ge=0.0)
    p50_mwh: float = Field(..., ge=0.0)
    p75_mwh: float = Field(..., ge=0.0)
    p90_mwh: float = Field(..., ge=0.0)
    p99_mwh: float = Field(..., ge=0.0)


class ExceedanceAnalysisResult(BaseModel):
    """Consolidado probabilístico Año 1, serie 30 años y acumulado bancable 30 años (RF-033)."""

    lifetime_years: int = Field(..., ge=1)
    annual_degradation_pct: float = Field(..., ge=0.0, le=5.0)
    year_final_retention_pct: float = Field(..., gt=0.0, le=100.0)
    uncertainty_budget: UncertaintyBudget
    year1: ExceedanceMetrics
    lifetime_total_p50_mwh: float = Field(..., ge=0.0)
    lifetime_total_p75_mwh: float = Field(..., ge=0.0)
    lifetime_total_p90_mwh: float = Field(..., ge=0.0)
    lifetime_total_p99_mwh: float = Field(..., ge=0.0)
    annual_series: List[AnnualDegradationExceedanceEntry] = Field(..., min_length=1)

    @model_validator(mode="after")
    def _check_series_length_and_year1_match(self) -> "ExceedanceAnalysisResult":
        if len(self.annual_series) != self.lifetime_years:
            raise ValueError(
                f"annual_series debe tener {self.lifetime_years} años, tiene {len(self.annual_series)}."
            )
        y1 = self.annual_series[0]
        if abs(y1.p50_mwh - self.year1.p50_mwh) > 1e-4 or abs(y1.p90_mwh - self.year1.p90_mwh) > 1e-4:
            raise ValueError("El Año 1 de annual_series debe coincidir exactamente con year1.")
        return self


class ScenarioSimulationSummary(BaseModel):
    """Resultado completo de simulación horaria, pérdidas y excedencia para B2_FIXED o B2_TRACKER."""

    layout_id: str = Field(..., pattern=r"^B2_(FIXED|TRACKER)$")
    envelope_scenario: str = Field(default="B2", pattern=r"^B2$")
    structure_type: str  # "FIXED_SOUTH_2V" o "TRACKER_1AX_NS_1V"
    n_tables: int = Field(..., gt=0)
    n_modules: int = Field(..., gt=0)
    power_kwp: float = Field(..., gt=0.0)
    power_kwac: float = Field(..., gt=0.0)
    dc_ac_ratio: float = Field(..., gt=0.0)
    tilt_deg: float = Field(..., ge=0.0, le=90.0)
    azimuth_deg: float = Field(..., ge=0.0, le=360.0)
    gcr: float = Field(..., gt=0.0, le=1.0)
    tracker_max_tilt_deg: Optional[float] = Field(default=None, ge=0.0, le=90.0)
    backtracking_enabled: bool
    hourly_csv_path: str
    hours_simulated: int = Field(..., ge=8760, le=8760)
    horizon_shaded_hours_with_raw_dni: int = Field(..., ge=0)
    annual_poa_unshaded_kwh_m2: float = Field(..., ge=0.0)
    annual_poa_kwh_m2: float = Field(..., ge=0.0)
    annual_energy_net_kwh: float = Field(..., ge=0.0)
    annual_energy_net_mwh: float = Field(..., ge=0.0)
    specific_yield_kwh_kwp_yr: float = Field(..., ge=0.0)
    performance_ratio_pct: float = Field(..., ge=0.0)
    equivalent_hours_dc_h: float = Field(..., ge=0.0)
    equivalent_hours_ac_h: float = Field(..., ge=0.0)
    capacity_factor_dc_pct: float = Field(..., ge=0.0, le=100.0)
    capacity_factor_ac_pct: float = Field(..., ge=0.0, le=100.0)
    clipping_hours_count: int = Field(..., ge=0)
    clipping_loss_kwh: float = Field(..., ge=0.0)
    clipping_loss_pct_of_ac_preclip: float = Field(..., ge=0.0, le=100.0)
    peak_day_clipping_date_utc: Optional[str] = None
    mean_daytime_temp_cell_c: float
    max_temp_cell_c: float
    monthly: List[MonthlySimulationEntry] = Field(..., min_length=12, max_length=12)
    loss_tree: LossTreeResult
    exceedance: ExceedanceAnalysisResult


class FixedVsTrackerComparison(BaseModel):
    """Comparativa cuantitativa directa B2_TRACKER vs. B2_FIXED (RF-032)."""

    fixed_layout_id: str = "B2_FIXED"
    tracker_layout_id: str = "B2_TRACKER"
    delta_power_kwp: float
    delta_power_pct: float
    delta_poa_kwh_m2: float
    poa_gain_pct: float
    delta_specific_yield_kwh_kwp: float
    specific_yield_gain_pct: float
    delta_annual_energy_p50_mwh: float
    annual_energy_p50_gain_pct: float
    delta_annual_energy_p90_mwh: float
    annual_energy_p90_gain_pct: float
    delta_pr_pct_points: float
    delta_lifetime_30yr_p50_mwh: float
    delta_lifetime_30yr_p90_mwh: float
    recommended_technical_layout_id: str = Field(..., pattern=r"^B2_(FIXED|TRACKER)$")
    recommendation_note: str


class Phase3AnalyticsIntermediate(BaseModel):
    """JSON intermedio producido por T3.4 y consumido de forma no destructiva por T3.5."""

    meteo_inputs: MeteoInputSummary
    scenarios: List[ScenarioSimulationSummary] = Field(..., min_length=2, max_length=2)
    comparison: FixedVsTrackerComparison

    @model_validator(mode="after")
    def _enforce_both_b2_scenarios(self) -> "Phase3AnalyticsIntermediate":
        scenario_ids = {s.layout_id for s in self.scenarios}
        if scenario_ids != {"B2_FIXED", "B2_TRACKER"}:
            raise ValueError(
                f"Phase3AnalyticsIntermediate debe contener exactamente B2_FIXED y B2_TRACKER; "
                f"recibido {[s.layout_id for s in self.scenarios]}."
            )
        return self


class PvgisCrossValidationItem(BaseModel):
    """Validación cruzada cuantitativa pvlib vs. PVGIS v5.3 (RF-034).

    Convención de signo para pérdidas totales: tanto ``pvgis_loss_total_pct`` como
    ``pvlib_loss_total_pct`` usan signo negativo al estilo PVGIS (p. ej. ``-21.90`` y ``-15.50``),
    calculándose ``pvlib_loss_total_pct = -scenario.loss_tree.total_loss_from_nominal_pct``.
    """

    layout_id: str = Field(..., pattern=r"^B2_(FIXED|TRACKER)$")
    pvgis_config_id: str  # "fixed_design" o "tracker_1axis"
    poa_pvlib_kwh_m2: float = Field(..., ge=0.0)
    poa_pvgis_kwh_m2: float = Field(..., gt=0.0)
    poa_delta_kwh_m2: float
    poa_delta_pct: float
    yield_pvlib_kwh_kwp: float = Field(..., ge=0.0)
    yield_pvgis_kwh_kwp: float = Field(..., gt=0.0)
    yield_delta_kwh_kwp: float
    yield_delta_pct: float
    pvgis_loss_total_pct: float  # Signo negativo estilo PVGIS (ref.loss_total_pct)
    pvlib_loss_total_pct: float  # Signo negativo estilo PVGIS (-loss_tree.total_loss_from_nominal_pct)
    within_poa_go_tolerance: bool
    within_yield_go_tolerance: bool
    discrepancy_explanation: str


class Gate3CriterionEvaluation(BaseModel):
    """Evaluación individual de criterio técnico en la matriz del Gate 3 (RF-034)."""

    criterion_name: str
    verdict: GateVerdict
    measured_value: str
    threshold_reference: str
    justification: str


class Gate3Assessment(BaseModel):
    """Matriz Gate 3 distinguiendo bloqueo regulatorio heredado Fase 1/2 vs. simulación Fase 3 (RF-034)."""

    inherited_phase1_verdict: GateVerdict
    inherited_phase1_net_free_area_m2: float = Field(..., ge=0.0)
    inherited_phase2_technical_verdict: GateVerdict
    inherited_phase2_overall_verdict: GateVerdict
    technical_phase3_verdict: GateVerdict
    overall_verdict: GateVerdict
    criteria: List[Gate3CriterionEvaluation] = Field(..., min_length=5, max_length=5)
    recommended_technical_option: str = Field(..., pattern=r"^B2_(FIXED|TRACKER)$")
    conditions_for_phase4: List[str] = Field(default_factory=list)
    summary_explanation: str


class Phase3Summary(BaseModel):
    """Contrato raíz exportado a data/processed/phase3_summary.json (RF-034, RF-035)."""

    phase: str = "SPEC-03-simulacion-pvlib"
    cadastral_reference_20: str = Field(..., min_length=20, max_length=20)
    pvlib_version: str
    evaluated_layout_ids: List[str] = Field(..., min_length=2, max_length=2)
    discarded_layout_ids: List[str] = Field(..., min_length=2, max_length=2)
    discarded_scenarios_note: str
    meteo_inputs: MeteoInputSummary
    engineering_assumptions: List[EngineeringAssumptionRecord] = Field(..., min_length=15)
    scenarios: List[ScenarioSimulationSummary] = Field(..., min_length=2, max_length=2)
    comparison: FixedVsTrackerComparison
    pvgis_cross_validation: List[PvgisCrossValidationItem] = Field(..., min_length=2, max_length=2)
    gate3: Gate3Assessment
    inputs_manifest_path: str
    figure_paths: List[str] = Field(..., min_length=4, max_length=4)
    didactic_report_md_path: str

    @model_validator(mode="after")
    def _enforce_only_b2_scenarios(self) -> "Phase3Summary":
        if set(self.evaluated_layout_ids) != {"B2_FIXED", "B2_TRACKER"}:
            raise ValueError(
                f"Fase 3 solo puede evaluar B2_FIXED y B2_TRACKER; recibido {self.evaluated_layout_ids}."
            )
        if set(self.discarded_layout_ids) != {"B1_FIXED", "B1_TRACKER"}:
            raise ValueError(
                f"discarded_layout_ids debe registrar exactamente B1_FIXED y B1_TRACKER; "
                f"recibido {self.discarded_layout_ids}."
            )
        if any(lid.startswith("B1") for lid in self.evaluated_layout_ids):
            raise ValueError("Escenario B1 descartado por el usuario; prohibido en evaluated_layout_ids.")
        scenario_ids = [s.layout_id for s in self.scenarios]
        if set(scenario_ids) != {"B2_FIXED", "B2_TRACKER"}:
            raise ValueError(f"scenarios debe contener exactamente B2_FIXED y B2_TRACKER; recibido {scenario_ids}.")
        return self
```

---

## 3. Configuración YAML, Esquemas CSV, Fórmulas Exactas y Funciones Puras

### 3.0 Configuración YAML Literal (`T3.1`, 100 % Retrocompatible)

Se añade al final de `config/project_params.yaml` (conservando intactos `project`, `technical_thresholds`, `financial_defaults` y `engineering_phase2`):

```yaml
simulation_phase3:
  allowed_layout_ids:
    - "B2_FIXED"
    - "B2_TRACKER"
  discarded_layout_ids:
    - "B1_FIXED"
    - "B1_TRACKER"
  reference_year_utc: 2019
  solar_position_method: "nrel_numpy"
  solar_time_offset_mode: "tmy_irradiance_offset"
  fallback_time_offset_hours: 0.5
  transposition_model: "perez"
  albedo: 0.20
  iam_model: "physical"
  iam_physical_n: 1.526
  iam_physical_k: 4.0
  iam_physical_l: 0.002
  iam_physical_n_ar: 1.29
  iam_diffuse_factor: 0.97
  temperature_model: "pvsyst_cell"
  pvsyst_u_c: 25.0
  pvsyst_u_v: 1.2
  alpha_absorption: 0.90
  module_efficiency_stc: 0.2245
  gamma_pdc_per_c: -0.0030
  wind_ref_height_m: 10.0
  wind_module_height_m: 2.0
  wind_shear_exponent: 0.143
  losses_pct:
    soiling_pct: 2.0
    lid_pct: 1.0
    mismatch_pct: 1.5
    dc_wiring_pct: 1.5
    inverter_efficiency_pct: 98.0
    ac_wiring_pct: 0.5
    transformer_loss_pct: 1.0
    availability_loss_pct: 1.0
  annual_degradation_pct: 0.45
  uncertainty_pct:
    sigma_satellite_data_pct: 3.0
    sigma_transposition_pct: 1.5
    sigma_pv_model_pct: 2.0
    sigma_soiling_availability_pct: 1.5
    sigma_degradation_pct: 0.5
  gate3_thresholds:
    optimal_specific_yield_kwh_kwp: 1500.0
    min_acceptable_specific_yield_kwh_kwp: 1300.0
    min_optimal_pr_pct: 78.0
    max_optimal_pr_pct: 90.0
    min_acceptable_pr_pct: 72.0
    max_physical_pr_pct: 92.0
    max_poa_pvgis_delta_go_pct: 5.0
    max_poa_pvgis_delta_cond_pct: 10.0
    max_yield_pvgis_delta_go_pct: 10.0
    max_yield_pvgis_delta_cond_pct: 15.0
    max_clipping_go_pct: 3.0
    max_clipping_cond_pct: 6.0
    max_sigma_total_go_pct: 7.0
    max_sigma_total_cond_pct: 10.0
```

> **Nota `assumption_not_datasheet`:** El parámetro `module_efficiency_stc = 0.2245` corresponde geométricamente al módulo de referencia de Fase 2 ($580 / (2,278 \times 1,134 \times 1000) = 0,22452$). Todos los parámetros físicos, pérdidas porcentuales, degradación e incertidumbres de modelo de `simulation_phase3` se registran explícitamente en `Phase3Summary.engineering_assumptions` con `classification = "assumption_not_datasheet"`.

### 3.1 Convención de Archivos Procesados, Columnas Exactas CSV y Manifiesto `SHA-256`

- **Series horarias CSV (`8.760` filas exactas, UTF-8, separador `,`, cero `NaN` en todas las columnas):**
  - `data/processed/phase3_hourly_b2_fixed.csv` (producido por `T3.3`)
  - `data/processed/phase3_hourly_b2_tracker.csv` (producido por `T3.3`)
  - **Columnas exactas (34 columnas en orden fijo):**
    1. `timestamp_utc` (`YYYY-MM-DDTHH:MM:SS+00:00`, año `2019` UTC)
    2. `month` (`1..12`), `hour_utc` (`0..23`)
    3. `ghi_w_m2`, `dni_raw_w_m2`, `dni_effective_w_m2`, `dhi_w_m2`
    4. `temp_air_c`, `wind_speed_10m_m_s`, `wind_speed_2m_m_s`, `pressure_pa`
    5. `apparent_zenith_deg`, `apparent_elevation_deg`, `solar_azimuth_deg`, `horizon_height_deg`, `horizon_shaded` (`bool`)
    6. `surface_tilt_deg`, `surface_azimuth_deg`, `tracker_theta_deg`, `aoi_deg`
    7. `poa_unshaded_w_m2`, `poa_global_w_m2`, `poa_direct_w_m2`, `poa_diffuse_w_m2`, `poa_after_iam_w_m2`, `poa_effective_w_m2`
    8. `iam_beam_factor`, `temp_cell_c`
    9. `p_dc_after_temp_kw`, `p_dc_net_kw`, `p_ac_unclipped_kw`, `p_ac_after_clipping_kw`, `p_clipping_loss_kw`, `p_ac_net_kw`
    *(Total exacto: 34 columnas — todas numéricas `float64`/`int64` salvo `timestamp_utc` string ISO y `horizon_shaded` bool; prohibido cualquier `NaN` o `inf`.)*
- **JSON intermedio de analítica (`T3.4` → `T3.5`):** `data/processed/phase3_analytics_b2.json` (`Phase3AnalyticsIntermediate`).
- **Manifiesto de trazabilidad (`T3.5`):** `data/processed/phase3_inputs_manifest.json` conteniendo `phase`, `generated_at_utc` y `artifacts: List[Phase3FileDigest]` para:
  - `data/raw/phase2/pvgis/pvgis_tmy_8760h.json`
  - `data/raw/phase2/pvgis/pvgis_printhorizon.json`
  - `data/processed/phase2_layout_comparison.json`
  - `data/processed/phase2_pvgis_resource.json`
  - `data/processed/phase2_summary.json`
  - `config/project_params.yaml`
  - `data/processed/phase3_hourly_b2_fixed.csv`
  - `data/processed/phase3_hourly_b2_tracker.csv`
- **Contrato raíz consolidado (`T3.5`):** `data/processed/phase3_summary.json` (`Phase3Summary`).
- **Figuras e informe (`T3.6`):**
  - `reports/figures/03_produccion_mensual_b2.png`
  - `reports/figures/03_perfil_diario_solsticios_clipping.png`
  - `reports/figures/03_waterfall_perdidas_b2.png`
  - `reports/figures/03_curva_excedencia_p50_p90.png`
  - `reports/03_informe_fase3.md`

### 3.2 `src/fv_dani/simulation/inputs_loader.py` (`RF-030`)

- **`parse_and_normalize_tmy_payload(payload: dict, reference_year_utc: int = 2019) -> tuple[pd.DataFrame, dict]` (función pura):**
  - Valida que `reference_year_utc` no es bisiesto (`not calendar.isleap(reference_year_utc)`); si lo es, lanza `ValueError`.
  - Extrae `outputs.tmy_hourly` y exige `len(records) == 8760` (si no, `ValueError`).
  - Exige en cada registro las claves `"time(UTC)"`, `"T2m"`, `"RH"`, `"G(h)"`, `"Gb(n)"`, `"Gd(h)"`, `"WS10m"`, `"SP"`.
  - Parsea `"YYYYMMDD:HHMM"` extrayendo `(month, day, hour, minute)` y construye timestamps en `reference_year_utc` con zona horaria `UTC` (`pd.Timestamp(year=reference_year_utc, month=m, day=d, hour=h, minute=mi, tz="UTC")`). Valida que no existen duplicados, que es estrictamente creciente y que coincide exactamente con `pd.date_range(f"{reference_year_utc}-01-01", periods=8760, freq="1h", tz="UTC")`.
  - Renombra columnas a unidades explícitas: `ghi_w_m2`, `dni_raw_w_m2`, `dhi_w_m2`, `temp_air_c`, `rh_pct`, `wind_speed_10m_m_s`, `pressure_pa`.
  - Valida ausencia total de `NaN`/`inf` y cotas físicas (`ghi_w_m2 >= 0`, `dni_raw_w_m2 >= 0`, `dhi_w_m2 >= 0`, `wind_speed_10m_m_s >= 0`, `pressure_pa > 0`, `-60.0 <= temp_air_c <= 70.0`).
  - Devuelve `(tmy_df, location_meta)` donde `location_meta` incluye `latitude_deg`, `longitude_deg`, `elevation_m`, `irradiance_time_offset_h`, `radiation_db`, `meteo_db`.
- **`parse_horizon_profile_compass(payload: dict) -> tuple[np.ndarray, np.ndarray]` (función pura):**
  - Extrae `outputs.horizon_profile` (`>= 2` puntos con `A` en `[-180, 180]` y `H_hor` en `[0, 90]`).
  - Convierte azimut PVGIS (`0° = Sur`) a brújula (`0° = Norte, 180° = Sur`):
    $$\text{az}_{\text{compass}} = (A + 180.0) \bmod 360.0$$
  - Agrupa/deduplica puntos equivalentes en `0°` (`A = -180°` y `A = +180°` mapean ambos a `0.0°`, verificando consistencia o promediando), ordena crecientemente en `[0.0, 360.0)` y añade el punto de cierre cíclico `(360.0, h_at_0)` para continuidad exacta en la frontera Norte `0°/360°`.
- **`interpolate_horizon_elevation_deg(solar_azimuth_deg: np.ndarray | pd.Series, az_compass_grid: np.ndarray, horizon_deg_grid: np.ndarray) -> np.ndarray` (función pura):**
  - Calcula `np.interp(np.mod(solar_azimuth_deg, 360.0), az_compass_grid, horizon_deg_grid)`.
- **`adjust_wind_speed_height(wind_speed_ref_m_s: np.ndarray | pd.Series | float, z_ref_m: float = 10.0, z_target_m: float = 2.0, shear_exponent: float = 0.143)` (función pura en `inputs_loader.py`, reutilizada por `pvlib_engine.py`):**
  $$v_{z_{\text{target}}} = v_{z_{\text{ref}}} \cdot \left(\frac{z_{\text{target}}}{z_{\text{ref}}}\right)^{\alpha_{\text{wind}}}$$
  Con `z_ref_m = 10.0 m`, `z_target_m = 2.0 m`, `shear_exponent = 0.143` (factor `0,7944`). Valida `z_ref_m > 0`, `z_target_m > 0`, `shear_exponent >= 0`, y `wind_speed_ref_m_s >= 0` (si incumple, lanza `ValueError`). Permite que `load_phase3_inputs` calcule `wind_speed_2m_mean_m_s` de forma totalmente autónoma sin dependencia circular con `T3.3`.
- **`load_approved_b2_layouts(layout_comparison_path: Path, allowed_layout_ids: Sequence[str] = ("B2_FIXED", "B2_TRACKER")) -> dict[str, LayoutScenarioResult]`:**
  - Valida que ningún `layout_id` solicitado comience por `"B1"` (si se solicita `"B1_FIXED"` o `"B1_TRACKER"`, lanza `ValueError("Escenario B1 descartado por decisión vigente del usuario")`).
  - Parsea `phase2_layout_comparison.json` con `LayoutComparisonResult.model_validate(...)`, verifica que existen `B2_FIXED` y `B2_TRACKER` con `power_kwp > 0`, `power_kwac > 0`, `n_modules > 0`, y devuelve `{"B2_FIXED": ..., "B2_TRACKER": ...}` sin hardcodear ninguna cifra.
- **`load_phase3_inputs(repo_root: Path) -> Phase3LoadedInputs`** *(dataclass conteniendo `tmy_df`, `location_meta`, `az_compass_grid`, `horizon_deg_grid`, `layouts_b2`, `sim_cfg`, `lifetime_years`, `meteo_summary`, calculando `wind_speed_2m_mean_m_s` vía `adjust_wind_speed_height`)*.

### 3.3 `src/fv_dani/simulation/pvlib_engine.py` (`RF-031`)

- **Reutilización sin dependencia circular:** Importa `adjust_wind_speed_height`, `interpolate_horizon_elevation_deg` y `load_phase3_inputs` desde `fv_dani.simulation.inputs_loader` (`T3.2`).
- **Justificación y manejo explícito de `irradiance_time_offset`:**
  - En `PVGIS-SARAH3` `TMY`, cada marca `HH:00 UTC` corresponde a una imagen satelital capturada con un desfase medio `irradiance_time_offset = 0,1699 h` (`+10,19 min`) respecto al inicio de la hora. Comprobado directamente sobre los registros reales de `pvgis_tmy_8760h.json` (p. ej. `20160102`), aplicar `+0,1699 h` alinea la geometría solar `G(h) ≈ Gb(n)·cos(θ_z) + Gd(h)` con error `< 0,5°` tanto al amanecer (`08:00`) como al mediodía (`12:00`) y al atardecer (`16:00`), evitando los artefactos de masa de aire extrema que provocaría un desplazamiento arbitrario de `+30 min` a las `16:30 UTC`.
  - Cuando `solar_time_offset_mode == "tmy_irradiance_offset"`, el motor evalúa `pvlib.solarposition.get_solarposition` en `solar_times = tmy_df.index + pd.to_timedelta(irradiance_time_offset_h, unit="h")` (con respaldo `fallback_time_offset_hours = 0.5` si el metadato estuviera ausente) y reindexa el resultado al índice limpio `tmy_df.index`.
- **Cadena física exacta (`simulate_scenario_hourly`, función pura con `pvlib 0.16.1`):**
  1. **Posición solar:**
     ```python
     solpos = pvlib.solarposition.get_solarposition(
         time=solar_times,
         latitude=latitude_deg,
         longitude=longitude_deg,
         altitude=elevation_m,
         pressure=tmy_df["pressure_pa"].to_numpy(),
         temperature=tmy_df["temp_air_c"].to_numpy(),
         method=sim_cfg["solar_position_method"],  # "nrel_numpy"
     )
     solpos.index = tmy_df.index
     ```
  2. **Máscara de horizonte DEM:**
     ```python
     horizon_height_deg = interpolate_horizon_elevation_deg(
         solpos["azimuth"], az_compass_grid, horizon_deg_grid
     )
     is_day = solpos["apparent_elevation"] > 0.0
     horizon_shaded = is_day & (solpos["apparent_elevation"] < horizon_height_deg)
     dni_effective = np.where(is_day & (~horizon_shaded), tmy_df["dni_raw_w_m2"], 0.0)
     ghi_effective = np.where(horizon_shaded, tmy_df["dhi_w_m2"], np.where(is_day, tmy_df["ghi_w_m2"], 0.0))
     ```
     *(Nota: si una hora nocturna tuviera algún residuo `> 0`, queda forzada a `0.0`. Se contabiliza `horizon_shaded_hours_with_raw_dni = int((horizon_shaded & (tmy_df["dni_raw_w_m2"] > 0.0)).sum())`.)*
  3. **Orientación y seguimiento:**
     - Si `layout.structure_type == "FIXED_SOUTH_2V"`:
       - `surface_tilt = pd.Series(layout.tilt_deg, index=idx)` (`28.0°`)
       - `surface_azimuth = pd.Series(layout.azimuth_deg, index=idx)` (`180.0°`)
       - `tracker_theta = pd.Series(0.0, index=idx)`
       - `aoi_deg = pvlib.irradiance.aoi(surface_tilt, surface_azimuth, solpos["apparent_zenith"], solpos["azimuth"])`
       - `aoi_deg = aoi_deg.where(is_day, 90.0).fillna(90.0).clip(0.0, 180.0)`
     - Si `layout.structure_type == "TRACKER_1AX_NS_1V"`:
       ```python
       trk = pvlib.tracking.singleaxis(
           apparent_zenith=solpos["apparent_zenith"],
           solar_azimuth=solpos["azimuth"],
           axis_tilt=layout.tilt_deg,                 # 0.0°
           axis_azimuth=layout.azimuth_deg,           # 180.0° (N-S)
           max_angle=layout.tracker_max_tilt_deg,     # 55.0°
           backtrack=True,
           gcr=layout.gcr,                            # 0.38
       )
       tracker_theta = trk["tracker_theta"].where(is_day, 0.0).fillna(0.0)
       surface_tilt = trk["surface_tilt"].where(is_day, 0.0).fillna(0.0)
       surface_azimuth = trk["surface_azimuth"].where(is_day, layout.azimuth_deg).fillna(layout.azimuth_deg)
       aoi_deg = trk["aoi"].where(is_day, 90.0).fillna(90.0).clip(0.0, 180.0)
       ```
  4. **Irradiación extraterrestre, masa de aire y transposición Perez:**
     ```python
     dni_extra = pvlib.irradiance.get_extra_radiation(solar_times)
     dni_extra.index = idx
     airmass_rel = pvlib.atmosphere.get_relative_airmass(solpos["apparent_zenith"], model="kastenyoung1989")
     poa_unshaded = pvlib.irradiance.get_total_irradiance(
         surface_tilt=surface_tilt,
         surface_azimuth=surface_azimuth,
         solar_zenith=solpos["apparent_zenith"],
         solar_azimuth=solpos["azimuth"],
         dni=tmy_df["dni_raw_w_m2"],
         ghi=tmy_df["ghi_w_m2"],
         dhi=tmy_df["dhi_w_m2"],
         dni_extra=dni_extra,
         airmass=airmass_rel,
         albedo=sim_cfg["albedo"],
         model=sim_cfg["transposition_model"],  # "perez"
     )
     poa = pvlib.irradiance.get_total_irradiance(
         surface_tilt=surface_tilt,
         surface_azimuth=surface_azimuth,
         solar_zenith=solpos["apparent_zenith"],
         solar_azimuth=solpos["azimuth"],
         dni=dni_effective,
         ghi=ghi_effective,
         dhi=tmy_df["dhi_w_m2"],
         dni_extra=dni_extra,
         airmass=airmass_rel,
         albedo=sim_cfg["albedo"],
         model=sim_cfg["transposition_model"],  # "perez"
     )
     ```
     **Saneamiento coherente por componentes:** primero se sanean las componentes directas y difusas:
     ```python
     poa_direct = poa["poa_direct"].where(is_day, 0.0).fillna(0.0).clip(lower=0.0)
     poa_diffuse = poa["poa_diffuse"].where(is_day, 0.0).fillna(0.0).clip(lower=0.0)
     poa_global = poa_direct + poa_diffuse
     poa_unshaded_direct = poa_unshaded["poa_direct"].where(is_day, 0.0).fillna(0.0).clip(lower=0.0)
     poa_unshaded_diffuse = poa_unshaded["poa_diffuse"].where(is_day, 0.0).fillna(0.0).clip(lower=0.0)
     poa_unshaded_w_m2 = np.maximum(poa_unshaded_direct + poa_unshaded_diffuse, poa_global)
     ```
     De este modo `poa_global == poa_direct + poa_diffuse` se cumple exactamente en todas las horas (garantizando consistencia exacta en el paso `IAM`), `poa_unshaded_w_m2 >= poa_global` sin anomalías numéricas y cero `NaN`/negativos nocturnos.
  5. **IAM físico y suciedad (*soiling*):**
     ```python
     iam_beam = pvlib.iam.physical(
         aoi_deg,
         n=sim_cfg["iam_physical_n"],      # 1.526
         K=sim_cfg["iam_physical_k"],      # 4.0
         L=sim_cfg["iam_physical_l"],      # 0.002
         n_ar=sim_cfg["iam_physical_n_ar"],# 1.29
     )
     iam_beam = pd.Series(iam_beam, index=idx).where(is_day, 0.0).fillna(0.0).clip(0.0, 1.0)
     poa_after_iam = poa_direct * iam_beam + poa_diffuse * sim_cfg["iam_diffuse_factor"]
     poa_effective = poa_after_iam * (1.0 - losses["soiling_pct"] / 100.0)
     ```
  6. **Temperatura de célula (`pvlib.temperature.pvsyst_cell`):**
     ```python
     wind_2m = adjust_wind_speed_height(
         tmy_df["wind_speed_10m_m_s"],
         z_ref_m=sim_cfg["wind_ref_height_m"],
         z_target_m=sim_cfg["wind_module_height_m"],
         shear_exponent=sim_cfg["wind_shear_exponent"],
     )
     temp_cell_c = pvlib.temperature.pvsyst_cell(
         poa_global=poa_effective,
         temp_air=tmy_df["temp_air_c"],
         wind_speed=wind_2m,
         u_c=sim_cfg["pvsyst_u_c"],                    # 25.0
         u_v=sim_cfg["pvsyst_u_v"],                    # 1.2
         module_efficiency=sim_cfg["module_efficiency_stc"],  # 0.2245
         alpha_absorption=sim_cfg["alpha_absorption"], # 0.90
     )
     ```
  7. **Cadena eléctrica DC → Inversor (+ *clipping*) → AC neta:**
     - `p_after_soiling_kw = layout.power_kwp * (poa_effective / 1000.0)`
     - `p_dc_after_temp_kw = np.maximum(0.0, p_after_soiling_kw * (1.0 + gamma_pdc_per_c * (temp_cell_c - 25.0)))`
     - `p_dc_after_lid_kw = p_dc_after_temp_kw * (1.0 - lid_pct / 100.0)`
     - `p_dc_after_mismatch_kw = p_dc_after_lid_kw * (1.0 - mismatch_pct / 100.0)`
     - `p_dc_net_kw = p_dc_after_mismatch_kw * (1.0 - dc_wiring_pct / 100.0)`
     - `p_ac_unclipped_kw = p_dc_net_kw * (inverter_efficiency_pct / 100.0)`
     - `p_ac_after_clipping_kw = np.minimum(p_ac_unclipped_kw, layout.power_kwac)`
     - `p_clipping_loss_kw = p_ac_unclipped_kw - p_ac_after_clipping_kw`
     - `p_ac_after_wiring_kw = p_ac_after_clipping_kw * (1.0 - ac_wiring_pct / 100.0)`
     - `p_ac_after_trafo_kw = p_ac_after_wiring_kw * (1.0 - transformer_loss_pct / 100.0)`
     - `p_ac_net_kw = p_ac_after_trafo_kw * (1.0 - availability_loss_pct / 100.0)`
- **`run_phase3_hourly_simulations(repo_root: Path) -> dict[str, Path]`:**
  - Ejecuta `simulate_scenario_hourly` exclusivamente para `B2_FIXED` y `B2_TRACKER`, verifica `len == 8760` y cero `NaN`, y exporta `data/processed/phase3_hourly_b2_fixed.csv` y `data/processed/phase3_hourly_b2_tracker.csv`.

### 3.4 `src/fv_dani/simulation/loss_analysis.py` (`RF-032`)

- **`compute_loss_tree(hourly_df: pd.DataFrame, layout: LayoutScenarioResult, losses_cfg: dict) -> LossTreeResult` (función pura):**
  - Calcula los totales anuales exactos en `kWh` ($\Delta t = 1\text{ h}$) para las `12` etapas telescópicas consecutivas:
    1. `horizon_dem`: `E_poa_unshaded = power_kwp * sum(poa_unshaded_w_m2) / 1000` → `E_poa_nom = power_kwp * sum(poa_global_w_m2) / 1000`
    2. `iam_optical`: `E_poa_nom` → `E_after_iam = power_kwp * sum(poa_after_iam_w_m2) / 1000`
    3. `soiling`: `E_after_iam` → `E_after_soiling = power_kwp * sum(poa_effective_w_m2) / 1000`
    4. `temperature`: `E_after_soiling` → `E_after_temp = sum(p_dc_after_temp_kw)`
    5. `lid`: `E_after_temp` → `E_after_lid = E_after_temp * (1 - lid_pct/100)`
    6. `mismatch`: `E_after_lid` → `E_after_mismatch = E_after_lid * (1 - mismatch_pct/100)`
    7. `dc_wiring`: `E_after_mismatch` → `E_dc_net = sum(p_dc_net_kw)`
    8. `inverter_efficiency`: `E_dc_net` → `E_ac_unclipped = sum(p_ac_unclipped_kw)`
    9. `inverter_clipping`: `E_ac_unclipped` → `E_ac_clipped = sum(p_ac_after_clipping_kw)`
    10. `ac_wiring`: `E_ac_clipped` → `E_ac_wired = E_ac_clipped * (1 - ac_wiring_pct/100)`
    11. `transformer`: `E_ac_wired` → `E_ac_trafo = E_ac_wired * (1 - transformer_loss_pct/100)`
    12. `availability`: `E_ac_trafo` → `E_ac_net = sum(p_ac_net_kw)`
  - **Fórmulas exactas de etapa y precisión numérica:** Para cada etapa `i`:
    - `loss_kwh = energy_in_kwh - energy_out_kwh`
    - `loss_pct_of_prev = 0.0 if energy_in_kwh == 0.0 else (loss_kwh / energy_in_kwh) * 100.0`
    - `loss_pct_of_nominal = 0.0 if poa_nominal_energy_kwh == 0.0 else (loss_kwh / poa_nominal_energy_kwh) * 100.0`
    - `total_loss_from_nominal_kwh = poa_nominal_energy_kwh - annual_energy_net_kwh`
    - `total_loss_from_nominal_pct = 0.0 if poa_nominal_energy_kwh == 0.0 else (total_loss_from_nominal_kwh / poa_nominal_energy_kwh) * 100.0`
    - *Precisión telescópica:* Conservar coma flotante completa (`float64`) o al menos `>= 4` decimales (sin redondeo agresivo a `2` decimales en pasos intermedios) al construir `LossWaterfallStep` y `LossTreeResult` para garantizar conservación telescópica `<= 1e-3 kWh`.
  - Calcula `PR` IEC 61724-1 y los KPIs de `ScenarioSimulationSummary`:
    $$\text{PR}_{\%} = \begin{cases} \frac{E_{\text{AC,net}}}{E_{\text{POA,nom}}} \times 100 & \text{si } E_{\text{POA,nom}} > 0 \\ 0.0 & \text{si } E_{\text{POA,nom}} = 0 \end{cases}$$
    - `annual_energy_net_mwh = annual_energy_net_kwh / 1000.0`
    - `specific_yield_kwh_kwp_yr = annual_energy_net_kwh / layout.power_kwp`
    - `equivalent_hours_dc_h = specific_yield_kwh_kwp_yr`
    - `equivalent_hours_ac_h = annual_energy_net_kwh / layout.power_kwac`
    - `capacity_factor_dc_pct = (annual_energy_net_kwh / (layout.power_kwp * 8760.0)) * 100.0`
    - `capacity_factor_ac_pct = (annual_energy_net_kwh / (layout.power_kwac * 8760.0)) * 100.0`
    - `clipping_hours_count = int((hourly_df["p_clipping_loss_kw"] > 1e-6).sum())`
    - `clipping_loss_kwh = float(hourly_df["p_clipping_loss_kw"].sum())`
    - `clipping_loss_pct_of_ac_preclip = 0.0 if sum(p_ac_unclipped_kw) == 0.0 else (clipping_loss_kwh / sum(p_ac_unclipped_kw)) * 100.0`
    - `peak_day_clipping_date_utc`: fecha `YYYY-MM-DD` del día UTC con mayor suma diaria de `p_clipping_loss_kw`, o **`None` si `clipping_hours_count == 0`**.
    - `mean_daytime_temp_cell_c`: media de `temp_cell_c` sobre las horas con `poa_global_w_m2 > 0.0`; **fallback `float(hourly_df["temp_cell_c"].mean())`** si dicho filtro está vacío (p. ej. test sintético `GHI = 0`).
- **`compute_monthly_summary(hourly_df: pd.DataFrame, layout: LayoutScenarioResult) -> List[MonthlySimulationEntry]` (función pura):** agrupa por `month = 1..12` asegurando exactitud de la suma anual; calcula `monthly.mean_temp_cell_c` sobre horas con `poa_global_w_m2 > 0.0` en el mes con **fallback `float(month_df["temp_cell_c"].mean())`** si el filtro está vacío.
- **`compute_degradation_factors(lifetime_years: int, annual_degradation_pct: float) -> List[float]` (función pura):**
  $$f(y) = \left(1 - \frac{d}{100}\right)^{y - 1}, \quad y \in \{1, \dots, N\}$$
  Con `y = 1 -> 1.0`, `N = 30`, `d = 0.45 %` → `f(30) = (0.9955)^29 = 0.8774` (`87,74 %` de retención al año 30).
- **`compare_fixed_vs_tracker(fixed: ScenarioSimulationSummary, tracker: ScenarioSimulationSummary) -> FixedVsTrackerComparison` (función pura):**
  - Calcula deltas absolutos y porcentuales de potencia, POA, rendimiento específico, energía P50 y P90 Año 1, `PR` (en puntos porcentuales) y acumulado 30 años P50/P90.
  - Regla determinista de `recommended_technical_layout_id`: elige el escenario con mayor `exceedance.year1.p90_mwh` (empate a favor de `"B2_FIXED"`).

### 3.5 `src/fv_dani/simulation/uncertainty.py` (`RF-033`)

- **`compute_exceedance_analysis(annual_p50_mwh: float, power_kwp: float, sigma_interannual_pct: float, interannual_source_variable: str, interannual_proxy_note: str, sigma_dni_reference_pct: float, uncertainty_cfg: dict, lifetime_years: int, annual_degradation_pct: float) -> ExceedanceAnalysisResult` (función pura):**
  - Valida que todas las desviaciones sean `>= 0.0` (si alguna `< 0.0` lanza `ValueError`).
  - **Incerteza combinada RSS Año 1:**
    $$\sigma_{\text{total,1yr}} = \sqrt{\sigma_{\text{interanual}}^2 + \sigma_{\text{satélite}}^2 + \sigma_{\text{transposición}}^2 + \sigma_{\text{modelo\_pv}}^2 + \sigma_{\text{suciedad\_disp}}^2}$$
  - **Incerteza combinada RSS del año $y \in \{1, \dots, N\}$:**
    $$\sigma_{y} = \sqrt{\sigma_{\text{total,1yr}}^2 + \left(\sigma_{\text{degradación}} \cdot \frac{y - 1}{\max(1, N - 1)}\right)^2}$$
    *(Garantiza que en $y = 1$, $\sigma_1 = \sigma_{\text{total,1yr}}$ y la fila 1 coincide exactamente con el resumen Año 1).*
  - **Incerteza combinada RSS del acumulado/promedio bancable a $N$ años:**
    $$\sigma_{\text{lifetime},N} = \sqrt{\frac{\sigma_{\text{interanual}}^2}{N} + \sigma_{\text{satélite}}^2 + \sigma_{\text{transposición}}^2 + \sigma_{\text{modelo\_pv}}^2 + \sigma_{\text{suciedad\_disp}}^2 + \sigma_{\text{degradación}}^2}$$
  - **Cálculo de cuantiles con `scipy.stats.norm.ppf` (Año 1 y cada año `y`):**
    $$z_p = \texttt{scipy.stats.norm.ppf}(1.0 - p / 100.0) \quad \text{para } p \in \{50, 75, 90, 99\}$$
    $$E_p = \max\left(0.0,\; E_{P50} \cdot \left(1.0 + z_p \cdot \frac{\sigma}{100.0}\right)\right)$$
    - `p90_to_p50_ratio = 0.0 if p50_mwh == 0.0 else p90_mwh / p50_mwh`
    - `p{50,75,90,99}_specific_yield_kwh_kwp = 0.0 if power_kwp <= 0.0 else (e_p_mwh * 1000.0) / power_kwp`
  - **Acumulados bancables a `N` años (`lifetime_total_p*_mwh`):**
    - `lifetime_total_p50_mwh = sum(entry.p50_mwh for entry in annual_series)`
    - `lifetime_total_p{75,90,99}_mwh = max(0.0, lifetime_total_p50_mwh * (1.0 + z_p * sigma_lifetime_avg_pct / 100.0))` *(aplicando `sigma_lifetime_avg_pct` sobre el total `P50` de `N` años, **NO** sumando los `p90` año a año, lo que sobreestimaría el riesgo al ignorar el promediado `1/sqrt(N)` del clima interanual)*.
  - **Mapeo de `sigma_interannual_pct` desde `phase2_pvgis_resource.json`:**
    - `B2_FIXED`: `solar_resource.mrcalc_gii_design.std_pct` (`3,5434 %`, plano exacto `28°`).
    - `B2_TRACKER`: `solar_resource.mrcalc_gii_opt.std_pct` (`3,6820 %`, proxy documentado de plano óptimo; `mrcalc_dni.std_pct = 5,3198 %` registrado como referencia informativa en `sigma_dni_reference_pct`).
- **`run_phase3_analytics(repo_root: Path) -> Phase3AnalyticsIntermediate`** (en `loss_analysis.py` orquestando `loss_analysis.py` + `uncertainty.py` sobre los CSV de `T3.3` y persistiendo `data/processed/phase3_analytics_b2.json`).

### 3.6 `src/fv_dani/simulation/gate3_matrix.py` (`RF-034`)

- **`build_engineering_assumptions_registry(sim_cfg: dict) -> List[EngineeringAssumptionRecord]`:** extrae programáticamente los `27` parámetros de supuesto de `simulation_phase3` en `config/project_params.yaml` (`albedo`, 5 parámetros `IAM`, 4 constantes térmicas/módulo, `gamma_pdc_per_c`, los 2 parámetros de cizalladura de viento `wind_module_height_m` y `wind_shear_exponent` —excluyendo `wind_ref_height_m = 10,0 m` por ser la altura oficial de `WS10m` en PVGIS/ERA5—, 8 porcentajes de `losses_pct`, `annual_degradation_pct` y 5 incertidumbres `uncertainty_pct`) etiquetándolos todos con `classification="assumption_not_datasheet"` y explicación técnica en español.
- **`compute_pvgis_cross_validation(scenarios: Sequence[ScenarioSimulationSummary], solar_resource: PvgisSolarResourceResult, thresholds: dict) -> List[PvgisCrossValidationItem]` (función pura):**
  - Cruza `B2_FIXED` vs. `solar_resource.fixed_design` (`H(i)_y = 2.026,72`, `E_y = 1.582,93`) y `B2_TRACKER` vs. `solar_resource.tracker_1axis` (`H(i)_y = 2.429,15`, `E_y = 1.919,42`).
  - Convención de signo homogénea estilo PVGIS (negativo para pérdidas): `pvgis_loss_total_pct = ref.loss_total_pct` y `pvlib_loss_total_pct = -scenario.loss_tree.total_loss_from_nominal_pct`.
  - Calcula `delta_pct = ((pvlib_val - pvgis_val) / pvgis_val) * 100.0`, verifica `abs(poa_delta_pct) <= max_poa_pvgis_delta_go_pct` y `abs(yield_delta_pct) <= max_yield_pvgis_delta_go_pct`, y genera `discrepancy_explanation` detallando las diferencias físicas: TMY compuesto de años representativos vs. media 19 años, transposición Perez vs. PVGIS, **en `B2_TRACKER` el límite mecánico real `±55°` y el *backtracking* (`GCR = 0,38`) frente al seguidor horizontal ideal sin límites ni sombras mutuas de PVGIS**, módulo N-type `γ = -0,30 %/°C` + árbol detallado vs. `crystSi` genérico con `14 %` global, y *clipping* AC `DC/AC 1,20`.
- **`evaluate_gate3_matrix(analytics: Phase3AnalyticsIntermediate, cross_validation: Sequence[PvgisCrossValidationItem], phase2_summary: Phase2Summary, thresholds: dict) -> Gate3Assessment` (función pura):**
  - Evalúa los `5` criterios deterministas definidos en `spec.md` (`RF-034`):
    1. Rendimiento específico `P50` Año 1 (opción recomendada)
    2. `PR` IEC 61724 (`min`/`max` en ambos escenarios `B2`)
    3. Validación cruzada `pvlib` vs. `PVGIS` (`max(|ΔPOA|)` y `max(|ΔE_y|)`)
    4. Pérdida por *clipping* AC (`max(clipping_loss_pct_of_ac_preclip)`)
    5. Incerteza probabilística Año 1 (`max(sigma_total_year1_pct)`)
  - Separa explícitamente `inherited_phase1_verdict` (`NO_GO`), `inherited_phase2_technical_verdict` (`CONDICIONADO`), `inherited_phase2_overall_verdict` (`NO_GO`), `technical_phase3_verdict` y `overall_verdict` (aplicando prioridad determinista `NO_GO > CONDICIONADO > GO` sobre `(inherited_phase1_verdict, inherited_phase2_overall_verdict, technical_phase3_verdict)`).
- **`run_gate3_evaluation(repo_root: Path) -> Phase3Summary`:** lee de forma no destructiva `phase2_summary.json`, `phase2_pvgis_resource.json`, `phase3_analytics_b2.json` y `config/project_params.yaml`, calcula los `8` digests `SHA-256` en `data/processed/phase3_inputs_manifest.json` y escribe `data/processed/phase3_summary.json` fijando las rutas canónicas esperadas de `figure_paths` (`reports/figures/03_*.png`) y `didactic_report_md_path` (`reports/03_informe_fase3.md`) sin exigir aún su existencia en disco (se crean en `T3.6`).

### 3.7 `src/fv_dani/simulation/phase3_reporting.py` (`RF-035`)

- **Backend gráfico obligatorio:** Configura `matplotlib.use("Agg")` antes de importar `pyplot` para garantizar ejecución 100 % *headless* en CI/Linux sin pantalla.
- **`generate_phase3_figures(phase3_summary: Phase3Summary, fixed_hourly_df: pd.DataFrame, tracker_hourly_df: pd.DataFrame, repo_root: Path) -> List[Path]`:**
  1. `reports/figures/03_produccion_mensual_b2.png`: Barras agrupadas `Ene..Dic` de energía neta AC (`MWh/mes`) `B2_FIXED` vs. `B2_TRACKER` + eje secundario o panel inferior con rendimiento específico mensual (`kWh/kWp/mes`) y totales anuales en leyenda.
  2. `reports/figures/03_perfil_diario_solsticios_clipping.png`: `3` subgráficos en una figura (`1×3` o `3×1`, `150+ dpi`): (a) Solsticio de Invierno (`2019-12-21`), (b) Solsticio de Verano (`2019-06-21`), y (c) Día de máximo *clipping* AC anual (`peak_day_clipping_date_utc`, o anotación explícita si `clipping_hours_count == 0`), trazando `p_ac_unclipped_kw`, `p_ac_after_clipping_kw`, línea horizontal discontinua `power_kwac` y área sombreada del recorte por *clipping* para `B2_FIXED` y `B2_TRACKER`.
  3. `reports/figures/03_waterfall_perdidas_b2.png`: `2` paneles comparativos (`B2_FIXED` y `B2_TRACKER`) con diagrama en cascada de las etapas de pérdidas (`kWh/año` y `%`), mostrando claramente la energía POA nominal inicial, cada barra de pérdida (coloreando ganancia térmica si existiera) y la barra final de energía neta AC con el `PR` (`%`) anotado.
  4. `reports/figures/03_curva_excedencia_p50_p90.png`: `2` paneles: (a) Curva de probabilidad de excedencia Año 1 (`P1..P99` en `MWh/año`) para `B2_FIXED` y `B2_TRACKER` marcando `P50`, `P75`, `P90` y `P99`; (b) Evolución de degradación a `30` años (`Año 1..30`) con curva `P50` y bandas sombreadas `P75` y `P90`.
- **`generate_phase3_didactic_report(phase2_summary: Phase2Summary, phase3_summary: Phase3Summary, repo_root: Path) -> Path`:**
  - Genera `reports/03_informe_fase3.md` leyendo al 100 % sus cifras desde `phase3_summary` y `phase2_summary`, incluyendo:
    1. Continuidad desde Fases 1 y 2, descarte explícito de `B1` y doble veredicto regulatorio vs. técnico.
    2. Explicación didáctica de `TMY 8.760 h`, año de referencia `2019` UTC, `irradiance_time_offset = 0,1699 h` y horizonte DEM (`49` puntos, conversión azimut PVGIS → brújula).
    3. Explicación paso a paso del motor físico `pvlib 0.16.1` (seguimiento + *backtracking*, transposición Perez, `IAM`, viento `10 m → 2 m`, temperatura `pvsyst_cell` y *clipping* `DC/AC = 1,20`).
    4. **Tabla obligatoria de trazabilidad: Datos Oficiales Verificados vs. Supuestos Parametrizados de Ingeniería (`assumption_not_datasheet`)** enumerando todos los registros de `phase3_summary.engineering_assumptions`.
    5. Resultados horarios, mensuales, árbol de pérdidas (*waterfall*), `PR` IEC 61724 y comparativa `B2_FIXED` vs. `B2_TRACKER` (con imágenes incrustadas `figures/03_*.png`).
    6. Análisis probabilístico `P50/P75/P90/P99` (explicando `RSS`, proxy `GII_opt` vs. `DNI` en seguidor y reducción `1/sqrt(30)` a largo plazo) y proyección de degradación a `30` años.
    7. Validación cruzada `pvlib` vs. `PVGIS` (`H(i)_y` y `E_y`) explicando las causas físicas de las diferencias.
    8. Matriz final **Gate 3**, condiciones y traspaso de insumos hacia la **Fase 4 (Modelo Económico-Financiero)**, más sección de control de calidad SDD y manifiesto `SHA-256`.

---

## 4. Decisiones Técnicas y Alternativas Descartadas

1. **Manejo explícito de `irradiance_time_offset` (`+0,1699 h`) en lugar de desplazamiento fijo `+30 min`:**
   - *Decisión:* Evaluar `pvlib.solarposition.get_solarposition` en `timestamp_utc + timedelta(hours=irradiance_time_offset_h)` leído directamente de `pvgis_tmy_8760h.json` (`+0,1699 h ≈ +10,2 min`), manteniendo el índice horario limpio `2019-01-01T00:00Z..2019-12-31T23:00Z` en los CSV.
   - *Alternativa descartada:* Aplicar `+30 min` fijos sobre `HH:00` en un TMY satelital PVGIS-SARAH3, lo cual desalinearía la altura solar al amanecer y atardecer (`16:30 UTC` con Sol a `< 2°` mientras el registro `16:00` tiene `DNI > 450 W/m²`), distorsionando la masa de aire y la transposición Perez.
2. **Modelo térmico `pvlib.temperature.pvsyst_cell` con `u_c = 25,0` y `u_v = 1,2` + ley potencial de viento `10 m → 2 m`:**
   - *Decisión:* Usar el modelo convectivo de PVsyst sensible al viento (`u_c = 25,0 W/(m²·K)`, `u_v = 1,2 W/(m²·K·(m/s))`, equivalente a `U ≈ 28,6 W/(m²·K)` con viento típico de `3 m/s` a `2 m` de altura) alimentado por `wind_speed_2m = WS10m * (2/10)^0.143`.
   - *Alternativa descartada:* Usar `u_v = 0,0` (que anularía por completo el efecto físico del viento haciendo inútil la corrección `10 m → 2 m`) o `sapm_cell` con coeficientes empíricos no trazables a un módulo de vidrio-backsheet 580 Wp.
3. **Modelo óptico `pvlib.iam.physical` (`n=1,526`, `K=4,0`, `L=0,002`, `n_ar=1,29`) + factor difuso parametrizado (`0,97`):**
   - *Decisión:* Usar el modelo físico de Fresnel con recubrimiento antirreflejo `n_ar = 1,29` representativo de módulos utility-scale modernos, con todos sus coeficientes en YAML (`assumption_not_datasheet`).
   - *Alternativa descartada:* `pvlib.iam.ashrae(b=0.05)` (aproximación empírica antigua sin capa antirreflejo que sobreestima pérdidas a ángulos altos y presenta singularidad cerca de `90°`).
4. **Exportación de series horarias en CSV (`phase3_hourly_b2_*.csv`) en lugar de Parquet:**
   - *Decisión:* Exportar CSV estándar UTF-8 de `8.760` filas (~`2,5 MB` por escenario), 100 % legible en `pandas`, Excel y git/auditoría sin dependencias extra.
   - *Alternativa descartada:* Parquet (requiere `pyarrow`/`fastparquet`, ausentes del entorno `uv` del repositorio).
5. **Verificación de horizonte DEM aplicada sobre `TMY` con explicación explícita de residualidad:**
   - *Decisión:* Aplicar siempre la máscara de horizonte `pvgis_printhorizon.json` en `pvlib_engine.py` (anulando `DNI` cuando `apparent_elevation < H_hor(azimuth)`) y registrar la etapa `horizon_dem` en el *waterfall*, documentando didácticamente que el `TMY` ya trae `use_horizon=true` por lo que el término mide únicamente el ajuste residual entre ambos algoritmos solares.
   - *Alternativa descartada:* Omitir la lectura y aplicación de `pvgis_printhorizon.json`, lo cual incumpliría `RF-030`/`RF-031` y dejaría el motor sin protección si se alimentara con un TMY sin horizonte.
6. **Proxy `mrcalc_gii_opt.std_pct` (`3,68 %`) para `σ_interanual` de `B2_TRACKER`:**
   - *Decisión:* Usar `mrcalc_gii_opt.std_pct` (`3,68 %`, plano inclinado óptimo) como proxy documentado de variabilidad interanual del seguidor (ya que PVGIS `MRcalc` no ofrece serie multianual en modo seguidor), registrando además `mrcalc_dni.std_pct` (`5,32 %`) como referencia superior informativa en `UncertaintyBudget` y en el informe didáctico.
   - *Alternativa descartada:* Inventar una serie sintética de 19 años para seguidor o usar directamente `DNI` (`5,32 %`, que ignora el amortiguamiento de la componente difusa en un seguidor plano PV).

---

## 5. Estrategia de Tests (`pytest` + `@pytest.mark.rf`)

Toda la suite de Fase 3 se ejecuta **100 % offline (0 llamadas de red)** y marca cada test con `@pytest.mark.rf("RF-03X")`:

- **Tests unitarios deterministas (datos sintéticos / `tmp_path`, 100 % offline):**
  - `T3.1` (`test_rf030_schemas_and_config.py`, `RF-030`–`RF-035`): Verifica compatibilidad retroactiva (`audit_harness`), bloque literal `simulation_phase3` en `config/project_params.yaml`, aislamiento de `simulation/__init__.py` (`__all__ == []`), todos los modelos Pydantic Fase 3 y sus `@model_validator` (ruptura telescópica en `LossTreeResult` → `ValueError`; violación de orden `P90 < P75 < P50` o `sigma == 0` con `P90 != P50` en `ExceedanceMetrics` → `ValueError`; inclusión de `B1_FIXED` en `Phase3Summary` → `ValueError`).
  - `T3.2` (`test_rf030_inputs_loader.py`, `RF-030`): Normalización de timestamps mixtos al año no bisiesto `2019` UTC, rechazo de año bisiesto, rechazo de TMY truncado (`!= 8760`), con `NaN` o irradiancia negativa; conversión PVGIS → brújula e interpolación cíclica continua en `0°/360°`; ley potencial de viento `adjust_wind_speed_height` (`10 m → 2 m`); y **rechazo explícito de `B1_FIXED`/`B1_TRACKER`**.
  - `T3.3` (`test_rf031_pvlib_engine.py`, `RF-031`): Reutilización de `adjust_wind_speed_height` (`inputs_loader.py`), verificación física de que mayor viento reduce `temp_cell_c`, enmascaramiento de `DNI` bajo horizonte DEM manteniendo `DHI`, saneamiento coherente por componentes de `poa_direct`/`poa_diffuse` y cero `NaN` nocturnos, acotamiento de `tracker_theta` en `[-55°, +55°]`, ganancia térmica en día frío (`T_cell < 25 °C`), recorte exacto por *clipping* (`p_ac_after_clipping_kw <= power_kwac`), y caso límite de irradiancia cero (`0.0 kW` sin `NaN`).
  - `T3.4` (`test_rf032_loss_analysis.py` y `test_rf033_uncertainty.py`, `RF-032`, `RF-033`): Conservación telescópica exacta de las `12` etapas del *waterfall*, `PR` IEC 61724-1 (incluyendo caso ganancia térmica negativa y caso irradiación cero sin `ZeroDivisionError`), proyección de degradación a `30` años (`d > 0` decreciente y `d == 0` constante); fórmula `RSS` + `scipy.stats.norm.ppf` verificando `P99 < P90 < P75 < P50` con `σ > 0`, `P99 == P90 == P75 == P50` con `σ == 0`, rechazo de `σ < 0`, cota inferior `0,0 MWh` y reducción `1/sqrt(30)` en el acumulado de 30 años.
  - `T3.5` (`test_rf034_gate3_matrix.py`, `RF-034`): Validación cruzada `pvlib` vs. `PVGIS`, matriz Gate 3 determinista probando `GO`, `CONDICIONADO` y `NO_GO` (incluyendo disparo por `PR > 92 %`, `|ΔE_y| > 15 %`, *clipping* `> 6 %` y preservación del `NO_GO` heredado de Fase 1/2), registro completo `assumption_not_datasheet` y verificación no destructiva de los ficheros de Fase 0/1/2.
  - `T3.6` (`test_rf035_phase3_reporting.py`, `RF-035`): Generación *headless* (`Agg`) de las `4` figuras PNG sobre `tmp_path` (incluyendo caso sintético sin *clipping* y caso con *clipping*), comprobación de firmas PNG válidas no vacías y presencia de todas las secciones didácticas obligatorias y separación `assumption_not_datasheet` en `reports/03_informe_fase3.md`.
- **Tests de integración con datos reales en caché (`data/raw/phase2/` y `data/processed/`, 0 llamadas de red):**
  - Validan la ejecución real completa sobre Torás (`B2_FIXED` `203,00 kWp` y `B2_TRACKER` `211,12 kWp`), `8.760` filas sin `NaN` en ambos CSV, coherencia física (`B2_TRACKER` supera a `B2_FIXED` en rendimiento específico y energía anual; `PR` en rango realista), `phase3_inputs_manifest.json` (`8` hashes `SHA-256` válidos), `phase3_summary.json` validado contra `Phase3Summary`, las `4` figuras reales en `reports/figures/`, `reports/03_informe_fase3.md`, y regresión completa `uv run pytest tests/ -v` (Fases 0 + 1 + 2 + 3 en verde).
