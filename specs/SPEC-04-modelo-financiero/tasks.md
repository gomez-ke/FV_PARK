# Descomposición de Tareas (`tasks.md`) — `SPEC-04-modelo-financiero`

Las tareas siguen el grafo secuencial de dependencias indicado abajo (100 % **offline**, sin llamadas de red, consumiendo exclusivamente artefactos locales verificados de Fases 0–3) y tienen **alcance de ficheros estrictamente disjunto (`Owned Files`)** para trabajar mediante TDD (`@pytest.mark.rf("RF-04X")`) sin colisiones ni regresiones sobre los `175` tests existentes de Fase 0, Fase 1, Fase 2 y Fase 3.

```text
T4.1 (Schemas Fase 4 + YAML financial_phase4 + finance/__init__)      [RF-040..RF-045]
  └──▶ T4.2 (Loader Offline + Registro Supuestos Market Benchmark)    [RF-040]
         └──▶ T4.3 (CAPEX/OPEX/Fiscalidad + Flujos 30a + 12 CSVs)     [RF-041, RF-042]
                └──▶ T4.4 (Sensibilidad Tornado + Monte Carlo N=5000) [RF-043]
                       └──▶ T4.5 (Gate 4 + Manifiesto SHA-256 + JSON) [RF-044]
                              └──▶ T4.6 (4 Figuras PNG + Informe 04)  [RF-045]
```

---

### Tarea T4.1: Contratos Pydantic Fase 4, Bloque `financial_phase4` en YAML e Inicialización de Subpaquete (`RF-040`–`RF-045`)
- **Depends on:** Ninguna
- **Requisitos cubiertos:** Contratos de datos y parametrización base (`assumption_market_benchmark`) para `RF-040`, `RF-041`, `RF-042`, `RF-043`, `RF-044`, `RF-045`.
- **Owned Files (Archivos exclusivos de esta tarea):**
  - `src/fv_dani/schemas.py`
  - `src/fv_dani/finance/__init__.py`
  - `config/project_params.yaml`
  - `tests/test_rf040_schemas_and_config.py`
- **Descripción de implementación (TDD):**
  1. Escribir primero `tests/test_rf040_schemas_and_config.py` con marcadores `@pytest.mark.rf("RF-040")`, `@pytest.mark.rf("RF-041")`, `@pytest.mark.rf("RF-042")`, `@pytest.mark.rf("RF-043")`, `@pytest.mark.rf("RF-044")` y `@pytest.mark.rf("RF-045")` comprobando:
     - Que `src/fv_dani/finance/__init__.py` expone únicamente docstring y `__all__ = []` sin importar submódulos de `T4.2`–`T4.6`.
     - Que `config/project_params.yaml` conserva al 100 % todas las claves de Fases 0–3 y en especial `financial_defaults` (`lifetime_years == 30`, `wacc_nominal == 0.075`, `ppa_duration_years == 10`, `ivpee_tax_rate == 0.07`, `corporate_tax_rate == 0.25`, `audit_harness(REPO_ROOT)` en verde) e incorpora exactamente el bloque literal `financial_phase4` de `plan.md` §3.0 (`allowed_layout_ids == ["B2_FIXED", "B2_TRACKER"]`, `discarded_layout_ids == ["B1_FIXED", "B1_TRACKER"]`, `capex`, `opex`, `tax`, `prices`, `sensitivity_delta_pct`, `monte_carlo`, `gate4_thresholds`).
     - Validación de todos los contratos Pydantic v2 de Fase 4 en `schemas.py` y sus `@model_validator`: sumas exactas y rechazo ante descuadre en `CapexBreakdown` y `OpexYear1Breakdown`; orden `payback_discounted >= payback_simple` en `ScenarioFinancialResult`; exactitud de las `12` combinaciones `B2` en `Phase4CashflowsIntermediate`; orden descendente de `swing_eur` en `TornadoAnalysisResult`; orden de cuantiles en `DistributionStats`; suma `valid_irr_count + invalid_irr_count == n_iterations` y coherencia simétrica `valid_irr_count == 0 ⟺ irr_stats is None` en `MonteCarloResult`; etiqueta estricta `assumption_market_benchmark` en `MarketAssumptionRecord`; y rechazo explícito de cualquier escenario `B1` en `Phase4Summary`.
  2. Actualizar `config/project_params.yaml`, añadir al final de `src/fv_dani/schemas.py` los contratos de Fase 4 sin alterar Fases 0–3 y crear `src/fv_dani/finance/__init__.py`.
- **Hecho cuando:**
  - Existen todos los contratos Pydantic v2 de Fase 4, el bloque `financial_phase4` en YAML y el subpaquete `src/fv_dani/finance/`, sin regresiones sobre Fases 0–3.
  - Comando de verificación pasa al 100 %:
    ```bash
    uv run pytest tests/test_rf000_harness.py tests/test_rf030_schemas_and_config.py tests/test_rf040_schemas_and_config.py -v
    ```

---

### Tarea T4.2: Carga y Validación Offline de Entradas Financieras y Registro de Supuestos `assumption_market_benchmark` (`RF-040`)
- **Depends on:** `T4.1`
- **Requisitos cubiertos:** `RF-040`
- **Owned Files (Archivos exclusivos de esta tarea):**
  - `src/fv_dani/finance/inputs_loader.py`
  - `tests/test_rf040_inputs_loader.py`
- **Descripción de implementación (TDD):**
  1. Escribir primero `tests/test_rf040_inputs_loader.py` con marcador `@pytest.mark.rf("RF-040")` comprobando:
     - **Unitarios 100 % offline:**
       - `extract_bankable_energy_series`: rechazo explícito (`ValueError`) de escenarios `B1_FIXED`/`B1_TRACKER`, rechazo de series con longitud `!= 30`, con `NaN`/`inf` o energías negativas; comprobación exacta de que la suma de `p50_series` iguala `lifetime_total_p50_mwh` y la suma de `p90_series` escalada iguala `lifetime_total_p90_mwh`.
       - `validate_financial_config`: rechazo (`ValueError`) de `B1` en `allowed_layout_ids`, `wacc_nominal < 0`, impuestos fuera de `[0, 1]`, `self_consumption_ratio` fuera de `[0, 1]`, `inverter_replacement_year > lifetime_years`, costes negativos o cotas triangulares invertidas.
       - `build_market_assumptions_registry`: genera exactamente los `40` registros `MarketAssumptionRecord` (`1` `wacc_nominal` + `15` `capex` + `9` `opex` + `1` `depreciation_years` + `7` `prices` + `7` dispersión `monte_carlo`, excluyendo los parámetros legales LIS/Ley 15/2012) con `classification == "assumption_market_benchmark"` y `rationale` no vacía.
     - **Integración offline sobre datos reales de Torás (`phase0_summary.json`, `phase2_summary.json`, `phase3_summary.json`):**
       - `load_phase4_inputs(REPO_ROOT)` lee dinámicamente `parcel_area_ha == 0.6855`, `evacuation_mt_length_m == 3004.087`, `B2_FIXED` (`203.0 kWp`, `9912.72 / 9371.23 MWh`, `σ_30yr = 4.26 %`) y `B2_TRACKER` (`211.12 kWp`, `11587.26 / 10953.72 MWh`, `σ_30yr = 4.27 %`), validando `Phase4VerifiedInputsSummary`.
  2. Implementar `src/fv_dani/finance/inputs_loader.py` hasta pasar todos los tests.
- **Hecho cuando:**
  - Todas las entradas verificadas de Fases 0–3 y los supuestos `assumption_market_benchmark` se cargan y validan dinámicamente sin hardcodear cifras ni permitir escenarios `B1`.
  - Comando de verificación pasa al 100 %:
    ```bash
    uv run pytest tests/test_rf040_inputs_loader.py -v
    ```

---

### Tarea T4.3: Modelo de `CAPEX`, Evacuación MT (`3,00 km`), `OPEX`, Fiscalidad Española y Flujos de Caja a `30` Años (`12` Escenarios y CSVs) (`RF-041`, `RF-042`)
- **Depends on:** `T4.2`
- **Requisitos cubiertos:** `RF-041`, `RF-042`
- **Owned Files (Archivos exclusivos de esta tarea):**
  - `src/fv_dani/finance/capex_opex_tax.py`
  - `src/fv_dani/finance/cashflow_model.py`
  - `tests/test_rf041_capex_opex_tax.py`
  - `tests/test_rf042_cashflow_model.py`
  - `data/processed/phase4_cashflows_b2_fixed_ppa_p50.csv`
  - `data/processed/phase4_cashflows_b2_fixed_ppa_p90.csv`
  - `data/processed/phase4_cashflows_b2_fixed_merchant_p50.csv`
  - `data/processed/phase4_cashflows_b2_fixed_merchant_p90.csv`
  - `data/processed/phase4_cashflows_b2_fixed_autoconsumo_p50.csv`
  - `data/processed/phase4_cashflows_b2_fixed_autoconsumo_p90.csv`
  - `data/processed/phase4_cashflows_b2_tracker_ppa_p50.csv`
  - `data/processed/phase4_cashflows_b2_tracker_ppa_p90.csv`
  - `data/processed/phase4_cashflows_b2_tracker_merchant_p50.csv`
  - `data/processed/phase4_cashflows_b2_tracker_merchant_p90.csv`
  - `data/processed/phase4_cashflows_b2_tracker_autoconsumo_p50.csv`
  - `data/processed/phase4_cashflows_b2_tracker_autoconsumo_p90.csv`
  - `data/processed/phase4_cashflows_summary.json`
- **Descripción de implementación (TDD):**
  1. Escribir primero `tests/test_rf041_capex_opex_tax.py` (`@pytest.mark.rf("RF-041")`) y `tests/test_rf042_cashflow_model.py` (`@pytest.mark.rf("RF-042")`) comprobando:
     - **`RF-041` (unitarios 100 % offline):**
       - `compute_capex_breakdown`: exactitud de partidas (`B2_TRACKER` > `B2_FIXED` en estructura), inclusión exacta de `evacuation_mt_length_m * mt_line_eur_per_m + csm_metering_center_eur` en `PPA`/`MERCHANT` frente a `0,0 €` + acometida corta en `AUTOCONSUMO_LOCAL`, cálculo de `ICIO` sobre `PEM` elegible, reemplazo de inversores Año `15` indexado (y caso inflación `0 %`), y caso límite longitud MT `0,0 m`.
       - `compute_opex_year1_breakdown`: `O&M` diferenciado fija vs. seguidor, mínimo anual de arrendamiento (`1.500 €` para `0,6855 ha`) vs. superficie grande (`2,0 ha` → `3.600 €`), reducción de gestión en autoconsumo e `IBI/BICE`.
       - `compute_annual_revenue_and_ivpee`: `IVPEE 7 %` en `PPA`/`MERCHANT` (con `revenue_self_consumed_eur == 0.0` y `revenue_surplus_eur == 0.0`), exención `0 %` sobre energía autoconsumida en `AUTOCONSUMO_LOCAL` (`7 %` solo sobre excedentes) y cálculo directo de `effective_price_eur_per_mwh` sin `ZeroDivisionError` cuando `energy_mwh == 0.0`.
       - `compute_annual_depreciation_schedule` y `compute_corporate_tax_with_bins`: suma exacta de amortizaciones sobre base inicial y reposición, acumulación de `BINs` con `EBIT < 0` (`IS == 0`), compensación determinista art. 26 LIS en años positivos posteriores sin `IS < 0` ni saldo `BIN < 0`.
     - **`RF-042` (unitarios de casos límite + integración real `12` escenarios):**
       - Casos límite: `WACC == 0,0` (`VAN == sum(fcf)` y `payback_discounted == payback_simple`); `compute_payback_years` devuelve `0.0` si `cum[0] >= 0.0` y todo el acumulado es `>= 0.0`; precio `0,0 €/MWh` (`VAN < 0`, `TIR is None`, `payback_simple is None`, `payback_discounted is None`); energía `0,0 MWh` (`lcoe_pre_tax is None`, `lcoe is None`, cero `ZeroDivisionError`); identidad `PI > 1.0 ⟺ VAN > 0.0` y `VAN(P90) <= VAN(P50)`.
       - Integración real `run_phase4_cashflows(REPO_ROOT)`: genera los `12` CSV de `31` filas (`27` columnas exactas, cero `NaN`/`inf`) y `data/processed/phase4_cashflows_summary.json` validado contra `Phase4CashflowsIntermediate`, verificando el fuerte impacto económico de la línea MT `3,00 km` en `PPA`/`MERCHANT` frente a la rentabilidad de `AUTOCONSUMO_LOCAL`.
  2. Implementar `src/fv_dani/finance/capex_opex_tax.py` y `src/fv_dani/finance/cashflow_model.py` y generar los `12` CSV y `phase4_cashflows_summary.json`.
- **Hecho cuando:**
  - Existen los `12` CSV de flujos de caja (`31` filas, cero `NaN`) y `data/processed/phase4_cashflows_summary.json` validado al 100 % contra `Phase4CashflowsIntermediate`.
  - Comando de verificación pasa al 100 %:
    ```bash
    uv run pytest tests/test_rf041_capex_opex_tax.py tests/test_rf042_cashflow_model.py -v
    ```

---

### Tarea T4.4: Análisis de Sensibilidad Tornado (`±20 %`) y Simulación de Monte Carlo Determinista (`N = 5.000`, `seed = 42`) (`RF-043`)
- **Depends on:** `T4.3`
- **Requisitos cubiertos:** `RF-043`
- **Owned Files (Archivos exclusivos de esta tarea):**
  - `src/fv_dani/finance/risk_analysis.py`
  - `tests/test_rf043_risk_analysis.py`
  - `data/processed/phase4_risk_analysis.json`
  - `data/processed/phase4_montecarlo_samples.csv`
- **Descripción de implementación (TDD):**
  1. Escribir primero `tests/test_rf043_risk_analysis.py` con marcador `@pytest.mark.rf("RF-043")` comprobando:
     - **Unitarios 100 % offline:**
       - `run_tornado_sensitivity`: exactamente `6` palancas ordenadas descendentemente por `swing_eur`, monotonicidad económica correcta (mayor precio/energía sube `VAN`; mayor `CAPEX`/`OPEX` baja `VAN`), y contraste físico del peso de `evacuation_capex` en `PPA_10Y_MERCHANT_20Y` vs. `AUTOCONSUMO_LOCAL`.
       - `run_monte_carlo_simulation`: equivalencia exacta (`< 1e-6 €` en `VAN` y `< 1e-6 €/MWh` en `LCOE`) del motor vectorizado frente a `simulate_scenario_cashflows` cuando los `4` multiplicadores son `1,0`; reproducibilidad exacta bit a bit con `seed = 42`; divergencia con `seed = 99`; colapso determinista (`std == 0,0`, `P10 == P50 == P90`) con dispersión nula; manejo seguro de `valid_irr_count == 0` (`irr_stats is None`, `invalid_irr_count == N`, sin `NaN`); y uso efectivo de `sigma_lifetime_avg_pct` real de Fase 3.
     - **Integración real sobre Torás (`B2_TRACKER`):**
       - `run_phase4_risk_analysis(REPO_ROOT)` ejecuta `N = 5.000` iteraciones deterministas generando `data/processed/phase4_risk_analysis.json` (validado contra `Phase4RiskIntermediate`) y `data/processed/phase4_montecarlo_samples.csv` (`5.000` filas, `7` columnas exactas).
  2. Implementar `src/fv_dani/finance/risk_analysis.py` y generar `phase4_risk_analysis.json` y `phase4_montecarlo_samples.csv`.
- **Hecho cuando:**
  - Existen `data/processed/phase4_risk_analysis.json` y `data/processed/phase4_montecarlo_samples.csv` (`5.000` filas reproducibles) validados al 100 % contra `Phase4RiskIntermediate`.
  - Comando de verificación pasa al 100 %:
    ```bash
    uv run pytest tests/test_rf043_risk_analysis.py -v
    ```

---

### Tarea T4.5: Matriz de Decisión Gate 4 (Doble Veredicto), Manifiesto `SHA-256` y Contrato Consolidado `phase4_summary.json` (`RF-044`)
- **Depends on:** `T4.4`
- **Requisitos cubiertos:** `RF-044`
- **Owned Files (Archivos exclusivos de esta tarea):**
  - `src/fv_dani/finance/gate4_matrix.py`
  - `tests/test_rf044_gate4_matrix.py`
  - `data/processed/phase4_inputs_manifest.json`
  - `data/processed/phase4_summary.json`
- **Descripción de implementación (TDD):**
  1. Escribir primero `tests/test_rf044_gate4_matrix.py` con marcador `@pytest.mark.rf("RF-044")` comprobando:
     - **Unitarios 100 % offline:**
       - `build_layout_economic_comparisons`: genera las `6` comparativas `B2_FIXED` vs. `B2_TRACKER` eligiendo `better_npv_layout_id` por mayor `VAN` (empate → `B2_FIXED`).
       - `evaluate_gate4_criteria_for_case` y `evaluate_gate4_matrix`: evaluación determinista de los `5` criterios probando casos límite `GO`, `CONDICIONADO` y `NO_GO` en cada criterio (`VAN`, `TIR vs WACC`, `LCOE vs precio`, `Payback`, `Monte Carlo P(VAN > 0)`), y verificación estricta del doble veredicto (`overall_verdict == NO_GO` cuando `inherited_phase1_verdict == NO_GO` incluso si `financial_phase4_verdict == GO`).
     - **Integración offline no destructiva:**
       - `run_gate4_evaluation(REPO_ROOT)` genera `data/processed/phase4_inputs_manifest.json` (`17` huellas `SHA-256` válidas) y `data/processed/phase4_summary.json` validado al 100 % contra `Phase4Summary` (`evaluated_layout_ids == ["B2_FIXED", "B2_TRACKER"]`, `discarded_layout_ids == ["B1_FIXED", "B1_TRACKER"]`, `40` supuestos `assumption_market_benchmark`, sin modificar `phase0_summary.json`, `phase1_summary.json`, `phase2_summary.json` ni `phase3_summary.json`).
  2. Implementar `src/fv_dani/finance/gate4_matrix.py` y generar `phase4_inputs_manifest.json` y `phase4_summary.json`.
- **Hecho cuando:**
  - `data/processed/phase4_inputs_manifest.json` y `data/processed/phase4_summary.json` existen y validan al 100 % contra `Phase4Summary` sin modificar ningún artefacto de Fases 0–3.
  - Comando de verificación pasa al 100 %:
    ```bash
    uv run pytest tests/test_rf044_gate4_matrix.py -v
    ```

---

### Tarea T4.6: Generación de `4` Figuras `matplotlib` e Informe Didáctico Obligatorio Final de Fase 4 (`RF-045`)
- **Depends on:** `T4.5`
- **Requisitos cubiertos:** `RF-045`
- **Owned Files (Archivos exclusivos de esta tarea):**
  - `src/fv_dani/finance/phase4_reporting.py`
  - `tests/test_rf045_phase4_reporting.py`
  - `reports/figures/04_desglose_capex_lcoe_b2.png`
  - `reports/figures/04_flujos_caja_acumulados_30a.png`
  - `reports/figures/04_sensibilidad_tornado_van.png`
  - `reports/figures/04_montecarlo_van_distribucion.png`
  - `reports/04_informe_fase4.md`
- **Descripción de implementación (TDD):**
  1. Escribir primero `tests/test_rf045_phase4_reporting.py` con marcador `@pytest.mark.rf("RF-045")` comprobando:
     - **Unitarios 100 % offline (*headless* sobre `tmp_path`):**
       - `generate_phase4_figures` con backend `Agg` crea las `4` figuras PNG con firma `\x89PNG` y tamaño `> 0`, manejando limpiamente escenarios con `TIR is None` y `Payback is None`.
       - `generate_phase4_didactic_report` escribe el informe Markdown sin imprimir `"None"` literal, verificando la presencia de todas las secciones didácticas obligatorias (`AGENTS.md` §1): descarte de `B1`, doble veredicto, desglose `CAPEX`/`OPEX` y peso de los `3,00 km` de línea MT, guía fiscal española (`ICIO`, `IBI/BICE`, `IVPEE 7 %` vs. `0 %` autoconsumo, amortización `20` años, `BINs`, `IS 25 %`), definición de `WACC`/`LCOE`/`VAN`/`TIR`/`Payback`/`PI`, tabla de los `12` escenarios `P50`/`P90`, tabla explícita de los `40` supuestos `assumption_market_benchmark`, Tornado y Monte Carlo (`5.000` iteraciones), matriz Gate 4, conclusión integral de todo el estudio `FV_DANI` (Fases 0 a 4) y enlaces a las `4` figuras PNG.
     - **Integración sobre datos reales de Torás:**
       - Genera las `4` figuras reales en `reports/figures/` y `reports/04_informe_fase4.md`, verificando trazabilidad numérica directa contra `data/processed/phase4_summary.json` (longitud `3.004,09 m`, superficie `0,6855 ha`, `CAPEX`, `LCOE`, `VAN`, `P(VAN > 0)` y veredictos Gate 4).
  2. Implementar `src/fv_dani/finance/phase4_reporting.py` y generar los `5` entregables reales en `reports/`.
- **Hecho cuando:**
  - Existen las `4` figuras PNG en `reports/figures/` y `reports/04_informe_fase4.md` trazables al 100 % a `phase4_summary.json`, y la suite completa del repositorio (Fase 0 + Fase 1 + Fase 2 + Fase 3 + Fase 4) pasa al 100 % en verde:
    ```bash
    uv run pytest tests/ -v
    ```
