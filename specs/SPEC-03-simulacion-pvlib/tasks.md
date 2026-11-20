# Descomposición de Tareas (`tasks.md`) — `SPEC-03-simulacion-pvlib`

Las tareas siguen el grafo secuencial de dependencias indicado abajo (100 % **offline**, sin llamadas de red, consumiendo exclusivamente caché local de Fase 2) y tienen **alcance de ficheros estrictamente disjunto (`Owned Files`)** para trabajar mediante TDD (`@pytest.mark.rf("RF-03X")`) sin colisiones ni regresiones sobre los `94` tests existentes de Fase 0, Fase 1 y Fase 2.

```text
T3.1 (Schemas + YAML + simulation/__init__)
  └──▶ T3.2 (Loader TMY + Horizonte DEM + Layouts B2)                [RF-030]
         └──▶ T3.3 (Motor pvlib 8.760 h + CSVs B2_FIXED/B2_TRACKER)  [RF-031]
                └──▶ T3.4 (Waterfall + PR + 30 años + P50/P75/P90)   [RF-032, RF-033]
                       └──▶ T3.5 (PVGIS Cross-Val + Gate 3 + JSON)   [RF-034]
                              └──▶ T3.6 (4 Figuras PNG + Informe 03) [RF-035]
```

---

### Tarea T3.1: Contratos Pydantic Fase 3, Bloque `simulation_phase3` en YAML e Inicialización de Subpaquete (`RF-030`–`RF-035`)
- **Depends on:** Ninguna
- **Requisitos cubiertos:** Contratos de datos y parametrización base (`assumption_not_datasheet`) para `RF-030`, `RF-031`, `RF-032`, `RF-033`, `RF-034`, `RF-035`.
- **Owned Files (Archivos exclusivos de esta tarea):**
  - `src/fv_dani/schemas.py`
  - `src/fv_dani/simulation/__init__.py`
  - `config/project_params.yaml`
  - `tests/test_rf030_schemas_and_config.py`
- **Descripción de implementación (TDD):**
  1. Escribir primero `tests/test_rf030_schemas_and_config.py` con marcadores `@pytest.mark.rf("RF-030")`, `@pytest.mark.rf("RF-031")`, `@pytest.mark.rf("RF-032")`, `@pytest.mark.rf("RF-033")`, `@pytest.mark.rf("RF-034")` y `@pytest.mark.rf("RF-035")` comprobando:
     - Que `src/fv_dani/simulation/__init__.py` expone únicamente docstring y `__all__ = []` sin importar submódulos de `T3.2`–`T3.6`.
     - Que `config/project_params.yaml` conserva al 100 % todas las claves de Fase 0, Fase 1 y Fase 2 (`audit_harness(REPO_ROOT)` en verde) e incorpora exactamente el bloque literal `simulation_phase3` de `plan.md` §3.0 (`allowed_layout_ids == ["B2_FIXED", "B2_TRACKER"]`, `discarded_layout_ids == ["B1_FIXED", "B1_TRACKER"]`, parámetros `IAM`, `pvsyst_cell`, viento, `losses_pct`, `annual_degradation_pct`, `uncertainty_pct` y `gate3_thresholds`).
     - Validación de todos los contratos Pydantic v2 de Fase 3 en `schemas.py` y sus `@model_validator`: conservación telescópica exacta en `LossTreeResult` (y rechazo ante descuadre), orden estricto `P99 < P90 < P75 < P50` cuando `sigma > 0` y `P99 == P90 == P75 == P50` cuando `sigma == 0` en `ExceedanceMetrics`, coincidencia de Año 1 y longitud `30` años en `ExceedanceAnalysisResult`, etiqueta estricta `assumption_not_datasheet` en `EngineeringAssumptionRecord`, y rechazo explícito de cualquier escenario `B1` en `ScenarioSimulationSummary` y `Phase3Summary`.
  2. Actualizar `config/project_params.yaml`, añadir al final de `src/fv_dani/schemas.py` los contratos de Fase 3 sin alterar Fase 0/1/2 y crear `src/fv_dani/simulation/__init__.py`.
- **Hecho cuando:**
  - Existen todos los contratos Pydantic v2 de Fase 3, el bloque `simulation_phase3` en YAML y el subpaquete `src/fv_dani/simulation/`, sin regresiones sobre Fase 0, Fase 1 ni Fase 2.
  - Comando de verificación pasa al 100 %:
    ```bash
    uv run pytest tests/test_rf000_harness.py tests/test_rf020_schemas_and_config.py tests/test_rf030_schemas_and_config.py -v
    ```

---

### Tarea T3.2: Carga, Normalización Temporal y Validación de Entradas (`TMY 8.760 h`, Horizonte DEM y Layouts `B2`) (`RF-030`)
- **Depends on:** `T3.1`
- **Requisitos cubiertos:** `RF-030`
- **Owned Files (Archivos exclusivos de esta tarea):**
  - `src/fv_dani/simulation/inputs_loader.py`
  - `tests/test_rf030_inputs_loader.py`
- **Descripción de implementación (TDD):**
  1. Escribir primero `tests/test_rf030_inputs_loader.py` con marcador `@pytest.mark.rf("RF-030")` comprobando:
     - **Unitarios 100 % offline:**
       - `parse_and_normalize_tmy_payload`: normalización de años mezclados (`YYYYMMDD:HHMM`) al año no bisiesto `2019` UTC con índice horario monótono de `8.760` filas sin `NaN`; rechazo de año bisiesto (`2020`), de TMY truncado (`!= 8760`), con `NaN`/`inf`, irradiancias negativas o presión `<= 0`.
       - `parse_horizon_profile_compass` e `interpolate_horizon_elevation_deg`: conversión exacta `(A + 180.0) % 360.0` (`0° -> 180° Sur`, `-90° -> 90° Este`, `+90° -> 270° Oeste`, `±180° -> 0° Norte`) y continuidad cíclica exacta en `0°`, `359,9°` y `360°`.
       - `adjust_wind_speed_height`: ley potencial exacta `10 m → 2 m` (`0,7944 × WS10m`) y rechazo de alturas/viento/exponente inválidos (`ValueError`).
       - `load_approved_b2_layouts`: carga exclusiva de `B2_FIXED` y `B2_TRACKER` desde JSON y **rechazo explícito (`ValueError`) si se solicita `B1_FIXED` o `B1_TRACKER`**.
     - **Integración offline sobre caché real Fase 2:**
       - `load_phase3_inputs(REPO_ROOT)` lee `pvgis_tmy_8760h.json` (`8.760` filas, `lat=39.945692`, `lon=-0.68103`, `elevation=915.0`, `irradiance_time_offset=0.1699`), `pvgis_printhorizon.json` (`49` puntos, `max=5.0°`, `mean=2.33°`) y `phase2_layout_comparison.json` (`B2_FIXED` `203,00 kWp`/`169,1667 kWac`; `B2_TRACKER` `211,12 kWp`/`175,9333 kWac`), calculando `wind_speed_2m_mean_m_s` con `adjust_wind_speed_height` y validando `MeteoInputSummary`.
  2. Implementar `src/fv_dani/simulation/inputs_loader.py` hasta pasar todos los tests.
- **Hecho cuando:**
  - Todas las entradas locales de Fase 3 se cargan, normalizan y validan dinámicamente sin hardcodear cifras ni permitir escenarios `B1`.
  - Comando de verificación pasa al 100 %:
    ```bash
    uv run pytest tests/test_rf030_inputs_loader.py -v
    ```

---

### Tarea T3.3: Motor de Simulación Física Horaria (`8.760 h`) con `pvlib 0.16.1` y Exportación CSV (`RF-031`)
- **Depends on:** `T3.2`
- **Requisitos cubiertos:** `RF-031`
- **Owned Files (Archivos exclusivos de esta tarea):**
  - `src/fv_dani/simulation/pvlib_engine.py`
  - `tests/test_rf031_pvlib_engine.py`
  - `data/processed/phase3_hourly_b2_fixed.csv`
  - `data/processed/phase3_hourly_b2_tracker.csv`
- **Descripción de implementación (TDD):**
  1. Escribir primero `tests/test_rf031_pvlib_engine.py` con marcador `@pytest.mark.rf("RF-031")` comprobando:
     - **Unitarios 100 % offline:**
       - Reutilización de `adjust_wind_speed_height` desde `inputs_loader.py` y efecto térmico real del viento en `pvsyst_cell` (`u_c=25,0`, `u_v=1,2`): mayor velocidad de viento reduce estrictamente `temp_cell_c`.
       - Máscara de horizonte DEM: cuando `apparent_elevation < horizon_height_deg`, `dni_effective == 0.0` mientras `dhi_w_m2` se conserva; y saneamiento coherente por componentes (`poa_global == poa_direct + poa_diffuse`, `poa_unshaded_w_m2 >= poa_global`).
       - Seguimiento `pvlib.tracking.singleaxis` (`backtrack=True`, `gcr=0,38`, `max_angle=55,0`): `tracker_theta` acotado en `[-55°, +55°]` y cero `NaN` nocturnos.
       - Ganancia térmica en día sintético frío (`T_cell < 25 °C` con `gamma_pdc = -0,0030`), recorte exacto por *clipping* (`p_ac_after_clipping_kw <= power_kwac` y `p_clipping_loss_kw == p_ac_unclipped_kw - p_ac_after_clipping_kw`), y caso límite de irradiancia nula (`0,0 kW`, cero `NaN`).
     - **Integración offline sobre datos reales de Torás:**
       - `run_phase3_hourly_simulations(REPO_ROOT)` genera `data/processed/phase3_hourly_b2_fixed.csv` y `data/processed/phase3_hourly_b2_tracker.csv` con exactamente `8.760` filas, las `34` columnas exactas de `plan.md` §3.1, cero `NaN`/`inf`, potencia nocturna `== 0,0`, `p_ac_after_clipping_kw <= power_kwac + 1e-6`, y mayor energía anual en `B2_TRACKER` que en `B2_FIXED`.
  2. Implementar `src/fv_dani/simulation/pvlib_engine.py` y ejecutar la simulación real generando ambos CSV en `data/processed/`.
- **Hecho cuando:**
  - Existen `data/processed/phase3_hourly_b2_fixed.csv` y `data/processed/phase3_hourly_b2_tracker.csv` con `8.760` filas limpias sin `NaN` verificadas físicamente.
  - Comando de verificación pasa al 100 %:
    ```bash
    uv run pytest tests/test_rf031_pvlib_engine.py -v
    ```

---

### Tarea T3.4: Árbol de Pérdidas, `PR` IEC 61724, Degradación `30` Años y Análisis Probabilístico `P50/P75/P90/P99` (`RF-032`, `RF-033`)
- **Depends on:** `T3.3`
- **Requisitos cubiertos:** `RF-032`, `RF-033`
- **Owned Files (Archivos exclusivos de esta tarea):**
  - `src/fv_dani/simulation/loss_analysis.py`
  - `src/fv_dani/simulation/uncertainty.py`
  - `tests/test_rf032_loss_analysis.py`
  - `tests/test_rf033_uncertainty.py`
  - `data/processed/phase3_analytics_b2.json`
- **Descripción de implementación (TDD):**
  1. Escribir primero `tests/test_rf032_loss_analysis.py` (`@pytest.mark.rf("RF-032")`) y `tests/test_rf033_uncertainty.py` (`@pytest.mark.rf("RF-033")`) comprobando:
     - **`RF-032` (unitarios offline + integración CSV real):**
       - `compute_loss_tree`: exactamente `12` etapas con conservación telescópica exacta (`sum(loss_kwh) == poa_unshaded - ac_net`), tolerancia de etapa térmica negativa (ganancia en clima frío), fórmula exacta `PR` IEC 61724-1 (`E_AC_net / (P_DC_nom · H_POA)`), y caso límite `H_POA == 0` sin `ZeroDivisionError`.
       - `compute_monthly_summary` (`12` meses cuya suma iguala la energía anual neta), `compute_degradation_factors` (`30` años decrecientes con `d = 0,45 %/año` y constante con `d = 0,0 %`), y `compare_fixed_vs_tracker` (deltas absolutos/porcentuales y regla determinista de recomendación).
     - **`RF-033` (unitarios offline + integración con `MRcalc` real):**
       - `compute_exceedance_analysis`: combinación en cuadratura `RSS` + `scipy.stats.norm.ppf` verificando estrictamente `0 <= P99 < P90 < P75 < P50` cuando `σ_total > 0`, `P99 == P90 == P75 == P50` cuando `σ_total == 0`, rechazo de `σ < 0`, cota inferior `0,0 MWh` ante `σ` extrema, coincidencia exacta Año 1 vs. `annual_series[0]` y reducción `1/sqrt(30)` en `sigma_lifetime_avg_pct`.
       - Integración `run_phase3_analytics(REPO_ROOT)` sobre los CSV de `T3.3` y `phase2_pvgis_resource.json` (`mrcalc_gii_design.std_pct = 3,54 %` para `B2_FIXED`; `mrcalc_gii_opt.std_pct = 3,68 %` como proxy documentado para `B2_TRACKER`) validando `data/processed/phase3_analytics_b2.json` contra `Phase3AnalyticsIntermediate`.
  2. Implementar `src/fv_dani/simulation/uncertainty.py` y `src/fv_dani/simulation/loss_analysis.py` y generar `data/processed/phase3_analytics_b2.json`.
- **Hecho cuando:**
  - `data/processed/phase3_analytics_b2.json` existe y valida al 100 % contra `Phase3AnalyticsIntermediate` con árboles de pérdidas, `PR`, degradación `30` años y `P50/P75/P90/P99` completos para `B2_FIXED` y `B2_TRACKER`.
  - Comando de verificación pasa al 100 %:
    ```bash
    uv run pytest tests/test_rf032_loss_analysis.py tests/test_rf033_uncertainty.py -v
    ```

---

### Tarea T3.5: Validación Cruzada `pvlib` vs. `PVGIS`, Matriz Gate 3, Manifiesto `SHA-256` y `phase3_summary.json` (`RF-034`)
- **Depends on:** `T3.4`
- **Requisitos cubiertos:** `RF-034`
- **Owned Files (Archivos exclusivos de esta tarea):**
  - `src/fv_dani/simulation/gate3_matrix.py`
  - `tests/test_rf034_gate3_matrix.py`
  - `data/processed/phase3_inputs_manifest.json`
  - `data/processed/phase3_summary.json`
- **Descripción de implementación (TDD):**
  1. Escribir primero `tests/test_rf034_gate3_matrix.py` con marcador `@pytest.mark.rf("RF-034")` comprobando:
     - **Unitarios 100 % offline:**
       - `build_engineering_assumptions_registry`: extrae todos los parámetros de supuesto de `simulation_phase3` con `classification == "assumption_not_datasheet"`.
       - `compute_pvgis_cross_validation`: cálculo exacto de deltas `H(i)_y` y `E_y` (`pvlib` vs. `PVGIS` `fixed_design` y `tracker_1axis`) y comprobación de tolerancias `gate3_thresholds`.
       - `evaluate_gate3_matrix`: evaluación determinista de los `5` criterios en casos `GO`, `CONDICIONADO` y `NO_GO` (incluyendo disparo `NO_GO` por `PR > 92 %`, `|ΔE_y| > 15 %` o *clipping* `> 6 %`) y separación obligatoria del doble veredicto (`inherited_phase1_verdict == NO_GO` y `overall_verdict == NO_GO` incluso si `technical_phase3_verdict == GO`).
     - **Integración offline no destructiva:**
       - `run_gate3_evaluation(REPO_ROOT)` genera `data/processed/phase3_inputs_manifest.json` (`8` huellas `SHA-256` válidas) y `data/processed/phase3_summary.json` validado contra `Phase3Summary` (confirmando `evaluated_layout_ids == ["B2_FIXED", "B2_TRACKER"]`, `discarded_layout_ids == ["B1_FIXED", "B1_TRACKER"]`, sin alterar `phase0_summary.json`, `phase1_summary.json`, `phase2_summary.json` ni `data/raw/phase2/`).
  2. Implementar `src/fv_dani/simulation/gate3_matrix.py` y generar `phase3_inputs_manifest.json` y `phase3_summary.json`.
- **Hecho cuando:**
  - `data/processed/phase3_inputs_manifest.json` y `data/processed/phase3_summary.json` existen y validan al 100 % contra `Phase3Summary` sin modificar ningún artefacto de Fases 0–2.
  - Comando de verificación pasa al 100 %:
    ```bash
    uv run pytest tests/test_rf034_gate3_matrix.py -v
    ```

---

### Tarea T3.6: Generación de `4` Figuras `matplotlib` e Informe Didáctico Obligatorio de Fase 3 (`RF-035`)
- **Depends on:** `T3.5`
- **Requisitos cubiertos:** `RF-035`
- **Owned Files (Archivos exclusivos de esta tarea):**
  - `src/fv_dani/simulation/phase3_reporting.py`
  - `tests/test_rf035_phase3_reporting.py`
  - `reports/figures/03_produccion_mensual_b2.png`
  - `reports/figures/03_perfil_diario_solsticios_clipping.png`
  - `reports/figures/03_waterfall_perdidas_b2.png`
  - `reports/figures/03_curva_excedencia_p50_p90.png`
  - `reports/03_informe_fase3.md`
- **Descripción de implementación (TDD):**
  1. Escribir primero `tests/test_rf035_phase3_reporting.py` con marcador `@pytest.mark.rf("RF-035")` comprobando:
     - **Unitarios 100 % offline (*headless* sobre `tmp_path`):**
       - `generate_phase3_figures` con backend `Agg` crea las `4` figuras PNG con cabecera PNG válida (`\x89PNG`) y tamaño `> 0`, tolerando tanto un escenario con *clipping* como un escenario sintético con `clipping_hours_count == 0`.
       - `generate_phase3_didactic_report` escribe el informe Markdown verificando la presencia de las secciones obligatorias (`AGENTS.md` §1): descarte de `B1`, doble veredicto frente al `NO_GO` heredado, `TMY` e `irradiance_time_offset`, horizonte DEM, cadena física `pvlib`, tabla explícita de supuestos `assumption_not_datasheet`, *waterfall* y `PR` IEC 61724, `P50/P75/P90/P99` y degradación `30` años, validación cruzada `PVGIS`, matriz Gate 3 y referencias a las `4` figuras PNG.
     - **Integración sobre datos reales de Torás:**
       - Genera las `4` figuras reales en `reports/figures/` y `reports/03_informe_fase3.md`, verificando trazabilidad numérica directa contra `data/processed/phase3_summary.json` (potencias `203,00` / `211,12 kWp`, energías anuales, `PR`, `P90` y veredictos Gate 3).
  2. Implementar `src/fv_dani/simulation/phase3_reporting.py` y generar los `5` entregables reales en `reports/`.
- **Hecho cuando:**
  - Existen las `4` figuras PNG en `reports/figures/` y `reports/03_informe_fase3.md` trazables al 100 % a `phase3_summary.json`, y la suite completa del repositorio (Fase 0 + Fase 1 + Fase 2 + Fase 3) pasa al 100 % en verde:
    ```bash
    uv run pytest tests/ -v
    ```
