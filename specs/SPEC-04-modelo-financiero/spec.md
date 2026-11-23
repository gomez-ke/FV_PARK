# SPEC-04: Modelo Económico-Financiero en España a `30` Años (`CAPEX`, Evacuación MT `3,00 km`, `OPEX`, Fiscalidad, `LCOE`, `VAN`, `TIR`, Sensibilidad, Monte Carlo y Gate 4)

- **ID:** `SPEC-04-modelo-financiero`
- **Fase:** 4 — Modelado Económico-Financiero Completo (`30` Años), Comparativa `B2_FIXED` vs. `B2_TRACKER`, Escenarios Comerciales (`PPA`, *Merchant*, Autoconsumo Local), Sensibilidad Tornado, Simulación de Monte Carlo, Gate 4 e Informe Didáctico Final
- **Estado:** Aprobada (Validación Final Fase 4)
- **Referencia Catastral Objetivo:** `12114A002001050000QP` (Polígono `002`, Parcela `00105`, Paraje `LLANO`)
- **Ubicación Verificada (Fases 0–3):** Municipio **Torás** (INE `12114`), Provincia **Castellón**, **Comunitat Valenciana** (superficie catastral verificada `0,6855 ha` / `6.855,0 m²`; corredor de evacuación Media Tensión `3.004,09 m` hasta línea MT OSM `way/362296924`)
- **Alcance de Escenarios (Decisión Vigente del Usuario):** Únicamente **`B2_FIXED`** y **`B2_TRACKER`** (envolvente `B2`, respetuosa con la mancha forestal `MFE25 ∪ MFE50`). El escenario **`B1`** (`B1_FIXED`, `B1_TRACKER`) permanece **definitivamente descartado** y queda excluido del modelo financiero.
- **Entradas de Referencia (100 % Locales / Offline, sin llamadas de red):**
  - [`data/processed/phase0_summary.json`](../../data/processed/phase0_summary.json)
  - [`data/processed/phase2_summary.json`](../../data/processed/phase2_summary.json)
  - [`data/processed/phase3_summary.json`](../../data/processed/phase3_summary.json)
  - [`config/project_params.yaml`](../../config/project_params.yaml)

---

## 1. Propósito Didáctico y Funcional (El QUÉ y el POR QUÉ)

### 1.1 Contexto Heredado de Fases 0–3 y Continuidad del Doble Veredicto
A lo largo de las cuatro etapas previas del proyecto `FV_DANI`, el análisis progresivo sobre la parcela `12114A002001050000QP` ha establecido hechos físicos y regulatorios verificados que condicionan directamente la viabilidad económica:

1. **Bloqueo regulatorio heredado vinculante (`Fase 1` — `Gate 1 = NO_GO`):** La parcela presenta `0,00 m²` libres legales debido al solape del `100 %` con catalogación forestal (`ms:IVM.Montes`), el rodal arbolado `MFE25`/`MFE50` (`1.458,55 m²`, subparcela `b` `PINAR MADERABLE`) y sensibilidad ambiental MITECO máxima (`GRAY_INDEX = 0`). Este bloqueo permanece vigente e inalterable en `overall_verdict`.
2. **Ingeniería preliminar y evacuación (`Fase 2` — `Gate 2 técnico = CONDICIONADO`, `global = NO_GO`):** Sobre la envolvente `B2` (`3.496,78 m²` netos), la potencia instalable queda en escala pequeña (`203,00 kWp` fija / `211,12 kWp` seguidor), mientras que el punto de conexión más próximo en Media Tensión se encuentra a **`3.004,09 m`** (con `14` cruzamientos territoriales/ambientales en los primeros `2.000 m`), lo que anticipa un sobrecoste crítico de línea de evacuación por kilovatio instalado.
3. **Producción energética horaria validada (`Fase 3` — `Gate 3 técnico = CONDICIONADO`, `global = NO_GO`):** La simulación horaria (`8.760 h`) sobre los dos escenarios aprobados (`B1` descartado) cuantificó:
   - **`B2_FIXED`** (`203,00 kWp` / `169,17 kWac`): Año 1 `P50 = 352,49 MWh` (`P90 = 327,72 MWh`); acumulado `30` años `P50 = 9.912,72 MWh` (`P90 = 9.371,23 MWh`), incertidumbre media a `30` años `σ_30yr = 4,26 %`.
   - **`B2_TRACKER`** (`211,12 kWp` / `175,93 kWac`, opción técnica recomendada): Año 1 `P50 = 412,03 MWh` (`P90 = 382,60 MWh`); acumulado `30` años `P50 = 11.587,26 MWh` (`P90 = 10.953,72 MWh`), incertidumbre media a `30` años `σ_30yr = 4,27 %`.

En la **Fase 4** cerramos el estudio de viabilidad integral evaluando la **rentabilidad económico-financiera** del proyecto en España durante `30` años, manteniendo **estrictamente separado** el bloqueo regulatorio heredado (`inherited_phase1_verdict = NO_GO`) del dictamen económico-financiero propio de Fase 4 (`financial_phase4_verdict`).

### 1.2 ¿Qué preguntas resuelve la Fase 4?
1. **¿Cuánto cuesta construir y operar esta planta de `~203–211 kWp` en España y cuánto pesa realmente la línea de evacuación MT de `3,00 km`?** Desglosamos partida por partida el `CAPEX` de planta (módulos, inversores, estructura fija vs. seguidor, BOS/obra civil/vallado, Centro de Transformación BT/MT, ingeniería y contingencia), el coste real de construir `3.004,09 m` de línea MT + Centro de Seccionamiento y Medida (`CSM`), el `ICIO` municipal, el reemplazo de inversores en el Año `15` y el `OPEX` anual indexado a inflación (`O&M`, seguro, gestión/representación en mercado, arrendamiento rústico e `IBI/BICE`).
2. **¿Cómo impacta la fiscalidad española específica del sector renovable?** Modelamos con transparencia el **Impuesto sobre el Valor de la Producción de la Energía Eléctrica (`IVPEE = 7 %`)** sobre ventas a red (y su exención del `0 %` sobre energía autoconsumida), la **amortización fiscal lineal a `20` años**, el arrastre y compensación de **Bases Imponibles Negativas (`BINs`)** y el **Impuesto de Sociedades (`IS = 25 %`)**.
3. **¿Es rentable vender electricidad a red (`PPA` o *Merchant*) con una línea de `3,00 km`, o cambia radicalmente el resultado en un escenario de autoconsumo local sin línea MT?** Calculamos a `30` años (`LCOE`, `VAN`, `TIR`, *Payback* simple/descontado e Índice de Rentabilidad `PI`) para `B2_FIXED` y `B2_TRACKER` en `3` modalidades comerciales (**`PPA_10Y_MERCHANT_20Y`**, **`MERCHANT_100`** y **`AUTOCONSUMO_LOCAL`**) tanto bajo producción esperada **`P50`** como bajo producción bancable **`P90`**.
4. **¿Compensa económicamente el sobrecoste de `B2_TRACKER` frente a `B2_FIXED`?** Comparamos si el `+16,89 %` de energía adicional del seguidor compensa su mayor `CAPEX` estructural y mayor `O&M` anual bajo precios de venta a red frente a autoconsumo.
5. **¿Qué variables gobiernan el riesgo financiero y cuál es la probabilidad real de no perder dinero?** Cuantificamos la sensibilidad univariante (`Tornado ±20 %`) y la distribución probabilística mediante **Simulación de Monte Carlo (`5.000` iteraciones deterministas)** incorporando la incertidumbre energética real de Fase 3 (`σ_30yr`), consolidando el **Gate 4** y la conclusión integral de todo el estudio `FV_DANI` (Fases 0 a 4).

### 1.3 Política de Cero Invención (*Zero-Hallucination*) y Supuestos de Mercado (`assumption_market_benchmark`)
- **Datos verificados del emplazamiento (leídos dinámicamente, nunca hardcodeados):** Las series anuales de energía a `30` años (`P50` y `P90`), potencias (`kWp`/`kWac`), incertidumbres `σ_lifetime_avg_pct`, longitud de evacuación MT (`3.004,09 m`), superficie catastral (`0,6855 ha`) y veredictos heredados de Fases 1–3 deben leerse exclusivamente desde `phase0_summary.json`, `phase2_summary.json` y `phase3_summary.json`.
- **Prohibición de presentar precios de mercado como ofertas vinculantes u ordenanzas locales:** Ningún precio unitario EPC (`€/kWp`), coste lineal de línea MT (`€/m`), coste de Centro de Seccionamiento, tipo municipal de `ICIO`/`IBI` de Torás, canon de arrendamiento rústico ni curva de precios `PPA`/*Merchant*/Autoconsumo proviene de presupuestos firmados ni de ordenanzas fiscales descargadas del Ayuntamiento de Torás. En consecuencia, **todos los parámetros económico-financieros de mercado** deben declararse en un bloque parametrizado nuevo (`financial_phase4`) y etiquetarse obligatoriamente como **`assumption_market_benchmark`** tanto en `phase4_summary.json` como en una tabla explícita en `reports/04_informe_fase4.md`, diferenciándolos claramente de los datos verificados de Fases 0–3 y de los tipos fiscales estatales vigentes (`IVPEE 7 %`, `IS 25 %` de `financial_defaults`).
- **Ejecución 100 % offline y trazabilidad criptográfica:** Toda la Fase 4 se ejecuta sin llamadas de red, sin modificar ningún artefacto de Fases 0–3, y sella mediante huellas `SHA-256` todas las entradas consumidas y los flujos de caja CSV generados.

---

## 2. Requisitos Funcionales (Formato EARS + Criterios de Aceptación)

### `RF-040`: Contratos, Configuración Parametrizada y Carga/Validación Offline de Entradas Financieras
- **Declaración (EARS):** **Cuando** se inicie la Fase 4 sobre los artefactos locales verificados de Fases 0, 2 y 3 y la configuración del proyecto, el sistema **deberá**: **(1)** cargar y validar de forma 100 % offline la superficie catastral y ubicación desde `phase0_summary.json`, la longitud real del corredor de evacuación MT y sus metadatos desde `phase2_summary.json`, y las potencias, series anuales de `30` años (`P50` y `P90`), incertidumbres `σ_lifetime_avg_pct` y veredictos heredados desde `phase3_summary.json`; **(2)** leer los parámetros base existentes de `financial_defaults` (`lifetime_years = 30`, `wacc_nominal = 0,075`, `ppa_duration_years = 10`, `ivpee_tax_rate = 0,07`, `corporate_tax_rate = 0,25`) junto con el nuevo bloque parametrizado `financial_phase4` sin alterar ni romper ninguna configuración de Fases 0–3; **(3)** rechazar explícitamente cualquier escenario descartado **`B1`** (`B1_FIXED`, `B1_TRACKER`) y cualquier serie anual truncada, negativa o con valores `NaN`/infinitos; y **(4)** construir el registro completo y trazable de todos los supuestos de mercado etiquetados estrictamente como **`assumption_market_benchmark`**.
- **Por qué:** Garantiza integridad referencial y trazabilidad *Zero-Hallucination* entre la física/ingeniería de Fases 0–3 y el modelo económico, evitando valores hardcodeados, regresiones sobre fases previas o confusión entre datos verificados y referencias de mercado.
- **Criterios de Aceptación (`Given / When / Then`):**
  - **Given** los archivos verificados `phase0_summary.json`, `phase2_summary.json`, `phase3_summary.json` y `config/project_params.yaml` (`financial_defaults` + `financial_phase4`),
  - **When** se ejecuta la carga y validación de entradas de Fase 4,
  - **Then** se obtienen exactamente los dos escenarios aprobados (`B2_FIXED` y `B2_TRACKER`) con sus series de `30` años `P50` y `P90` bancables sin `NaN` (cuyas sumas coinciden exactamente con `lifetime_total_p50_mwh` y `lifetime_total_p90_mwh` de Fase 3), la longitud de línea MT verificada (`3.004,087 m`), la superficie catastral verificada (`0,6855 ha`), los parámetros fiscales y financieros sin alterar `financial_defaults`, y el registro completo de supuestos `assumption_market_benchmark`.
- **Casos Límite (`Edge Cases`):**
  - **Inclusión de escenario descartado `B1`:** Si en las entradas o en la lista de escenarios solicitados aparece `B1_FIXED`, `B1_TRACKER` o cualquier identificador que comience por `B1`, el sistema debe lanzar un error explícito (`ValueError`).
  - **Serie anual incompleta o corrupta:** Si la serie energética tiene una longitud distinta de `lifetime_years` (`30`), contiene `NaN`, infinitos o energías negativas, debe rechazarse con `ValueError`.
  - **Parámetros económicos físicamente imposibles:** Tasas de impuestos fuera de `[0, 1]`, `wacc_nominal < 0`, costes unitarios negativos o `self_consumption_ratio` fuera de `[0, 1]` deben rechazarse explícitamente.

---

### `RF-041`: Modelo Desglosado de `CAPEX`, Evacuación MT (`3,00 km`), `OPEX` Indexado y Fiscalidad Española
- **Declaración (EARS):** **Cuando** se evalúe una configuración de planta (`B2_FIXED` o `B2_TRACKER`) bajo un escenario comercial (`PPA_10Y_MERCHANT_20Y`, `MERCHANT_100` o `AUTOCONSUMO_LOCAL`), el sistema **deberá** calcular con desglose auditable: **(1)** el **`CAPEX` en Año 0** (`€` y `€/kWp`), diferenciando estructura fija frente a seguidor a `1` eje (módulos, inversores, estructura, BOS/obra civil/vallado, Centro de Transformación BT/MT, ingeniería/desarrollo y contingencia), la **infraestructura de evacuación MT** (`longitud_MT × €/m` + Centro de Seccionamiento y Medida en venta a red; desactivable a `0 €` en `AUTOCONSUMO_LOCAL` y sustituida por una acometida local corta parametrizada), y el **`ICIO`** municipal sobre la base PEM elegible; **(2)** el **`CAPEX` de reposición de inversores** en el Año `15` (`inverter_replacement_year`) ajustado por inflación; **(3)** el **`OPEX` anual** (Año `1` a `30`, indexado por `inflation_pct`), desglosado en `O&M` (diferenciado fija vs. seguidor), seguro, gestión/representación en mercado (reducida en autoconsumo), arrendamiento del terreno calculado sobre la superficie catastral real (`0,6855 ha`, sujeto a mínimo anual parametrizado) e **`IBI / BICE`**; y **(4)** el **módulo fiscal español completo**: **`IVPEE` (`7 %`)** sobre ingresos de venta a red (y **`0 %` sobre energía autoconsumida** en `AUTOCONSUMO_LOCAL`, documentado explícitamente), **amortización fiscal lineal** (`20` años para `CAPEX` inicial y años restantes para reposición de inversores), compensación determinista de **Bases Imponibles Negativas (`BINs`)** arrastrables conforme a la normativa española, e **Impuesto de Sociedades (`25 %`)** sobre base imponible positiva.
- **Por qué:** Refleja fielmente la estructura real de costes y tributación de un proyecto fotovoltaico en España, permitiendo aislar el impacto económico determinante de la línea MT de `3,00 km` y de cada impuesto (`ICIO`, `IBI/BICE`, `IVPEE`, `IS`) en la viabilidad del activo.
- **Criterios de Aceptación (`Given / When / Then`):**
  - **Given** los datos verificados de `B2_FIXED`/`B2_TRACKER`, la longitud de evacuación `3.004,087 m`, la superficie `0,6855 ha` y los parámetros de `financial_defaults` y `financial_phase4`,
  - **When** se calcula el presupuesto `CAPEX`, el `OPEX` plurianual y el cálculo fiscal anual para cada combinación,
  - **Then**:
    1. La suma de partidas de `CAPEX` Año 0 coincide exactamente con `total_capex_year0_eur` y `total_capex_eur_per_kwp == total_capex_year0_eur / power_kwp`.
    2. En `PPA_10Y_MERCHANT_20Y` y `MERCHANT_100`, `evacuation_mt_line_eur == evacuation_mt_length_m * mt_line_eur_per_m` y `evacuation_csm_eur == csm_metering_center_eur`; en `AUTOCONSUMO_LOCAL`, ambos son exactamente `0,0 €` y se aplica únicamente la acometida corta parametrizada.
    3. `B2_TRACKER` presenta estrictamente mayor `CAPEX` unitario de estructura y mayor `O&M` unitario que `B2_FIXED`.
    4. En venta a red, `ivpee_tax_eur == gross_revenue_eur * ivpee_tax_rate`; en `AUTOCONSUMO_LOCAL`, el `IVPEE` sobre la energía autoconsumida es exactamente `0,0 €`.
    5. La suma de amortizaciones fiscales acumuladas del `CAPEX` inicial a lo largo de `20` años iguala exactamente la base amortizable inicial; las pérdidas fiscales (`EBIT < 0`) generan `IS == 0,0 €` y acumulan `BINs` que reducen el impuesto en ejercicios positivos posteriores sin generar impuestos negativos.
- **Casos Límite (`Edge Cases`):**
  - **Longitud de línea MT nula (`0,0 m`):** Debe producir `evacuation_mt_line_eur == 0,0 €` sin errores.
  - **Arrendamiento por hectárea inferior al mínimo anual:** Cuando `parcel_area_ha * land_lease_eur_per_ha_yr < land_lease_min_eur_yr` (como ocurre con `0,6855 ha`), debe aplicarse el mínimo anual parametrizado; si la superficie fuera mayor y superase el mínimo, debe aplicarse el producto `area_ha × €/ha/año`.
  - **Inflación nula (`0,0 %`):** Todas las partidas de `OPEX` y el reemplazo de inversores deben permanecer constantes en términos nominales durante los `30` años.
  - **Arrastre de `BINs` con varios años consecutivos de pérdidas seguidos de beneficios:** Debe reducir progresivamente la bolsa de `BINs` hasta agotarla (respetando la regla legal de compensación) sin dejar saldo negativo de `BINs` ni `corporate_tax_eur < 0`.

---

### `RF-042`: Flujos de Caja a `30` Años, Escenarios Comerciales (`PPA`, *Merchant*, Autoconsumo) sobre `P50`/`P90`, KPIs Financieros y Exportación CSV
- **Declaración (EARS):** **Cuando** el modelo de `CAPEX`, `OPEX` y fiscalidad (`RF-041`) y las series energéticas de `30` años (`RF-040`) estén disponibles, el sistema **deberá** simular la cuenta de resultados y el flujo de caja libre del proyecto (*Unlevered Free Cash Flow*, años `0..30`) para **`B2_FIXED`** y **`B2_TRACKER`** en los **`3` escenarios comerciales** (**`PPA_10Y_MERCHANT_20Y`**, **`MERCHANT_100`** y **`AUTOCONSUMO_LOCAL`**) tanto bajo producción esperada **`P50`** como bajo producción bancable **`P90`** (`12` evaluaciones completas), calculando para cada combinación: **(1)** `LCOE` pre-impuestos (`€/MWh`, coste técnico-operativo descontado) y `LCOE` total post-impuestos (`€/MWh`, incluyendo `IVPEE` e `IS`); **(2)** **`VAN` (`NPV`, `€`)** descontado al `wacc_nominal` (`7,5 %`); **(3)** **`TIR` (`IRR`, `%`)**, devolviendo `None` de forma segura si no existe solución real financieramente válida; **(4)** ***Payback* simple y descontado** (en años con interpolación fraccional, o `None` si no se recupera la inversión en `30` años); **(5)** **Índice de Rentabilidad (`PI`)**; y **(6)** exportar el detalle anual `0..30` de cada evaluación en archivos CSV auditables (`data/processed/phase4_cashflows_*.csv`).
- **Por qué:** Proporciona el cuadro económico completo que permite evaluar la bancabilidad (`P90`) frente al retorno esperado (`P50`), comparar con rigor `B2_FIXED` vs. `B2_TRACKER` y demostrar cuantitativamente la brecha económica entre venta a red con línea de `3,00 km` y autoconsumo local.
- **Criterios de Aceptación (`Given / When / Then`):**
  - **Given** las `2` configuraciones (`B2_FIXED`, `B2_TRACKER`), los `3` escenarios comerciales y las `2` series energéticas (`P50` y `P90`),
  - **When** se ejecuta el motor de flujos de caja a `30` años,
  - **Then**:
    1. Se generan las `12` evaluaciones completas (`6` en `P50` y `6` en `P90`) y sus correspondientes `12` CSV de `31` filas (`year = 0..30`, cero `NaN`/`inf`), con el reemplazo de inversores reflejado exactamente en `year == 15`.
    2. Para cada escenario, el `VAN` bajo `P90` es estrictamente menor o igual que bajo `P50` (a igual CAPEX y menor energía).
    3. Se cumple la coherencia financiera fundamental: `PI > 1,0 ⟺ VAN > 0,0` (cuando `CAPEX_0 > 0`), `payback_discounted_years >= payback_simple_years` cuando ambos existen, y en cualquier año `y >= 1`, `fcf_eur == ebitda_eur - corporate_tax_eur - capex_year_eur`.
- **Casos Límite (`Edge Cases`):**
  - **Tasa de descuento nula (`WACC == 0,0`):** El `VAN` debe igualar exactamente la suma algebraica de los flujos `0..30`, y el *Payback* descontado debe coincidir exactamente con el *Payback* simple.
  - **Precio de energía nulo (`0,0 €/MWh`):** Debe producir `VAN < 0`, `TIR = None`, `payback_simple_years = None` y `payback_discounted_years = None` sin excepciones.
  - **Producción energética nula (`0,0 MWh` en todos los años):** Debe devolver `lcoe_pre_tax_eur_per_mwh = None` y `lcoe_eur_per_mwh = None` sin `ZeroDivisionError` ni `NaN`.
  - **Flujos exclusivamente negativos o sin raíz real de `TIR`:** Debe devolver `irr_pct = None` de forma controlada sin lanzar errores numéricos ni devolver raíces complejas o `NaN`.

---

### `RF-043`: Análisis de Sensibilidad Univariante (Tornado `±20 %`) y Simulación de Monte Carlo Determinista (`N = 5.000`)
- **Declaración (EARS):** **Cuando** el motor de flujos de caja (`RF-042`) esté operativo, el sistema **deberá** ejecutar dos análisis de riesgo complementarios sobre el layout técnico recomendado de Fase 3 (`B2_TRACKER`) tanto para el **caso comercial base de venta a red (`PPA_10Y_MERCHANT_20Y`)** como para el **escenario de sensibilidad (`AUTOCONSUMO_LOCAL`)**: **(1)** un **análisis de sensibilidad univariante (Tornado `±20 %`)** perturbando de forma aislada `6` palancas clave (*CAPEX planta*, *CAPEX evacuación MT / acometida*, *Precio electricidad*, *Producción anual*, *OPEX* y *WACC*) y ordenando los factores de mayor a menor impacto (`swing_eur`) sobre el `VAN`; y **(2)** una **simulación de Monte Carlo determinista** de **`N = 5.000` iteraciones** con semilla fija (`seed = 42`), muestreando de forma documentada la producción energética (usando la desviación típica real `sigma_lifetime_avg_pct` leída de `phase3_summary.json`), el precio eléctrico, el `CAPEX` total y el `OPEX` anual, reportando estadísticos (`mean`, `std`, `P10`, `P50`, `P90`) de `VAN`, `LCOE` y `TIR` (contabilizando explícitamente las iteraciones con y sin `TIR` real), así como **`prob_npv_positive_pct`** (`%` de iteraciones con `VAN > 0`) y **`prob_irr_gt_wacc_pct`** (`%` de iteraciones con `TIR > WACC`).
- **Por qué:** Un modelo determinista de valor único oculta el riesgo real del proyecto; el diagrama Tornado identifica qué palanca económica importa más en cada modelo de negocio y Monte Carlo cuantifica objetivamente la probabilidad de rentabilidad bajo incertidumbre combinada.
- **Criterios de Aceptación (`Given / When / Then`):**
  - **Given** el modelo financiero calibrado (`RF-042`), `sigma_lifetime_avg_pct` leída de `phase3_summary.json`, `delta_pct = 20,0 %`, `n_iterations = 5.000` y `seed = 42`,
  - **When** se ejecutan el análisis Tornado y la simulación de Monte Carlo para `PPA_10Y_MERCHANT_20Y` y `AUTOCONSUMO_LOCAL`,
  - **Then**:
    1. Cada análisis Tornado contiene exactamente `6` palancas ordenadas en orden descendente de `swing_eur`, verificando monotonicidad financiera correcta (mayor precio o mayor producción incrementan el `VAN`; mayor `CAPEX`, mayor `OPEX` o mayor `WACC` —en flujos positivos netos— reducen el `VAN`).
    2. La simulación de Monte Carlo ejecuta exactamente `5.000` iteraciones con **reproducibilidad bit a bit** al repetir la ejecución con `seed = 42`, cumpliendo `P10 <= P50 <= P90` en `VAN` y `LCOE`, `valid_irr_count + invalid_irr_count == 5.000`, `0,0 <= prob_npv_positive_pct <= 100,0` y `0,0 <= prob_irr_gt_wacc_pct <= 100,0`, y exportando las muestras a `data/processed/phase4_montecarlo_samples.csv`.
- **Casos Límite (`Edge Cases`):**
  - **Reproducibilidad exacta frente a cambio de semilla:** Dos ejecuciones con `seed = 42` deben arrojar resultados idénticos; una ejecución con distinta semilla (`seed = 99`) debe producir muestras distintas pero estadísticamente coherentes.
  - **Iteraciones sin `TIR` real:** Cuando un escenario (como venta a red con línea de `3 km`) genera mayoritariamente flujos negativos sin `TIR` real, `invalid_irr_count` debe contabilizarlos con exactitud y si `valid_irr_count == 0`, `irr_stats` debe ser `None` sin fallar ni producir `NaN`.
  - **Dispersión nula en todas las entradas:** Si las volatilidades de muestreo se configuran a `0`, todas las iteraciones deben colapsar al valor determinista base (`std == 0,0` y `P10 == P50 == P90`).

---

### `RF-044`: Matriz de Decisión Gate 4 (Doble Veredicto), Manifiesto `SHA-256` y Contrato Consolidado `phase4_summary.json`
- **Declaración (EARS):** **Cuando** hayan concluido los flujos de caja (`RF-042`) y el análisis de riesgo (`RF-043`), el sistema **deberá**: **(1)** evaluar la **matriz determinista Gate 4** sobre `5` criterios económico-financieros aplicados al caso comercial base de venta a red (`PPA_10Y_MERCHANT_20Y`, `P50`, layout técnico recomendado `B2_TRACKER`), acompañándola de la evaluación comparativa sobre `P90` y sobre el escenario de sensibilidad `AUTOCONSUMO_LOCAL`; **(2)** emitir explícitamente el **doble veredicto obligatorio** separando los dictámenes heredados (`inherited_phase1_verdict`, `inherited_phase2_technical_verdict`, `inherited_phase3_technical_verdict`) del dictamen económico-financiero propio de Fase 4 (`financial_phase4_verdict`) y consolidando `overall_verdict`; **(3)** generar la comparativa económica directa `B2_FIXED` vs. `B2_TRACKER` por modalidad comercial; **(4)** sellar el manifiesto criptográfico `data/processed/phase4_inputs_manifest.json` con huellas `SHA-256` de las entradas consumidas y de los archivos CSV generados; y **(5)** exportar el contrato raíz `data/processed/phase4_summary.json` incluyendo la tabla íntegra de supuestos `assumption_market_benchmark` sin modificar ningún archivo de Fases 0–3.
- **Por qué:** Cierra el gobierno por puertas (*Stage-Gate*) del proyecto con criterios cuantitativos auditables, preservando la trazabilidad hacia el bloqueo ambiental heredado de Fase 1 y sintetizando en un contrato único la decisión financiera del estudio.
- **Reglas de Negocio Deterministas del Gate 4:**
  - **Doble Veredicto Obligatorio:**
    - `inherited_phase1_verdict`: leído desde `phase3_summary.json` (`NO_GO`, `0,00 m²` libres).
    - `inherited_phase2_technical_verdict` / `inherited_phase3_technical_verdict`: leídos desde `phase3_summary.json` (`CONDICIONADO` / `CONDICIONADO`).
    - `financial_phase4_verdict`: evaluado exclusivamente sobre los `5` criterios económico-financieros del caso comercial base de venta a red (`PPA_10Y_MERCHANT_20Y`, `P50`): `NO_GO` si algún criterio es `NO_GO`; `CONDICIONADO` si ninguno es `NO_GO` y al menos uno es `CONDICIONADO`; `GO` si los `5` criterios son `GO`.
    - `self_consumption_sensitivity_verdict`: evaluación informativa aplicando los mismos `5` criterios (comparando `LCOE` contra el precio efectivo capturado en autoconsumo) al escenario `AUTOCONSUMO_LOCAL` (`P50`, `B2_TRACKER`), documentando si la viabilidad cambia al eliminar la línea MT de `3,00 km`.
    - `overall_verdict`: aplica la prioridad determinista **`NO_GO` > `CONDICIONADO` > `GO`** sobre `(inherited_phase1_verdict, inherited_phase2_overall_verdict, inherited_phase3_overall_verdict, financial_phase4_verdict)`.
  - **Reglas de los `5` Criterios Económico-Financieros (umbrales parametrizados en `financial_phase4.gate4_thresholds`):**
    1. *Rentabilidad `VAN` (`P50` venta a red):* `GO` si `VAN > 0,0 €`; `CONDICIONADO` si `-15,0 % × CAPEX_0 <= VAN <= 0,0 €`; `NO_GO` si `VAN < -15,0 % × CAPEX_0` (justificación incluye además `VAN P90` y `VAN AUTOCONSUMO_LOCAL`).
    2. *`TIR` frente a `WACC` (`7,5 %`):* `GO` si `TIR` existe y `TIR >= WACC + 1,5 p.p.` (`>= 9,0 %`); `CONDICIONADO` si `TIR` existe y `WACC <= TIR < WACC + 1,5 p.p.` (`[7,5 %, 9,0 %)`); `NO_GO` si `TIR is None` o `TIR < WACC`.
    3. *Competitividad `LCOE` frente a Precio de Referencia (`precio_ppa`):* Evalúa **`lcoe_eur_per_mwh` (`LCOE` total post-impuestos)** —coherente con la identidad exacta `VAN == 0 ⟺ Precio_disc == LCOE_post_tax`—: `GO` si `LCOE` existe y `LCOE <= 1,00 × precio_ppa`; `CONDICIONADO` si `1,00 × precio_ppa < LCOE <= 1,25 × precio_ppa`; `NO_GO` si `LCOE is None` o `LCOE > 1,25 × precio_ppa`.
    4. *Recuperación de Inversión (*Payback* Descontado):* `GO` si existe y `<= 15,0` años; `CONDICIONADO` si existe y `15,0 < Payback <= 22,0` años; `NO_GO` si `Payback is None` o `> 22,0` años.
    5. *Robustez al Riesgo (Monte Carlo `P(VAN > 0)`):* `GO` si `prob_npv_positive_pct >= 75,0 %`; `CONDICIONADO` si `40,0 % <= prob_npv_positive_pct < 75,0 %`; `NO_GO` si `< 40,0 %`.
  - **Simulación de Monte Carlo (`RF-043` — aclaración `LCOE`):** Los estadísticos `lcoe_stats` de Monte Carlo se calculan igualmente sobre **`lcoe_eur_per_mwh` (`LCOE` total post-impuestos)** para mantener coherencia directa con el `VAN` y con el Criterio 3 del Gate 4.
- **Criterios de Aceptación (`Given / When / Then`):**
  - **Given** los resultados de flujos de caja (`RF-042`), análisis de riesgo (`RF-043`) y resúmenes verificados de Fases 0–3,
  - **When** se ejecuta la evaluación Gate 4 de forma no destructiva,
  - **Then** se generan `data/processed/phase4_inputs_manifest.json` (con todos los `SHA-256` verificados) y `data/processed/phase4_summary.json` validado al 100 % contra el esquema raíz `Phase4Summary`, preservando `evaluated_layout_ids == ["B2_FIXED", "B2_TRACKER"]`, `discarded_layout_ids == ["B1_FIXED", "B1_TRACKER"]`, todos los supuestos `assumption_market_benchmark` y el doble veredicto explícito sin modificar ningún archivo de Fases 0–3.
- **Casos Límite (`Edge Cases`):**
  - **Finanzas `GO` bajo bloqueo heredado `NO_GO`:** En un caso sintético donde los `5` criterios financieros resulten `GO` (`financial_phase4_verdict == GO`), si `inherited_phase1_verdict == NO_GO`, el sistema debe mantener obligatoriamente `overall_verdict == NO_GO`.
  - **Lectura estrictamente no destructiva:** Ningún fichero de Fases 0, 1, 2 o 3 puede alterarse durante la ejecución de Fase 4.

---

### `RF-045`: Generación de `4` Figuras Analíticas (`reports/figures/`) e Informe Didáctico Obligatorio (`reports/04_informe_fase4.md`)
- **Declaración (EARS):** **Cuando** `data/processed/phase4_summary.json`, los archivos CSV de flujos de caja y las muestras de Monte Carlo estén validados, el sistema **deberá** generar en modo no interactivo (*headless*) `4` figuras analíticas de alta resolución en `reports/figures/`:
  1. `reports/figures/04_desglose_capex_lcoe_b2.png`
  2. `reports/figures/04_flujos_caja_acumulados_30a.png`
  3. `reports/figures/04_sensibilidad_tornado_van.png`
  4. `reports/figures/04_montecarlo_van_distribucion.png`
  y redactar el **informe didáctico obligatorio legible para humanos `reports/04_informe_fase4.md`** conforme a `AGENTS.md` §1 y a la política *Zero-Hallucination*.
- **Por qué:** Hace comprensibles visualmente la estructura del `CAPEX` (y el peso de la línea MT de `3,00 km`), la curva de recuperación a `30` años, las palancas del diagrama Tornado y la distribución probabilística Monte Carlo, culminando el recorrido formativo de ingeniería solar con una síntesis completa de Fases 0 a 4.
- **Criterios de Aceptación (`Given / When / Then`):**
  - **Given** `data/processed/phase4_summary.json`, los CSV de flujos de caja y `phase4_montecarlo_samples.csv`,
  - **When** se ejecuta el generador de figuras e informe de Fase 4,
  - **Then**:
    1. Existen las `4` figuras PNG no vacías y válidas en `reports/figures/` con títulos, ejes, leyendas y unidades claras en español (`€`, `€/kWp`, `€/MWh`, `años`, `%`), coherentes con los valores de `phase4_summary.json`.
    2. Existe `reports/04_informe_fase4.md` explicando en lenguaje didáctico accesible: (a) continuidad del proyecto, descarte de `B1` y doble veredicto frente a Fases 0–3; (b) desglose de `CAPEX` y `OPEX`, explicando con claridad el peso determinante de los `3,00 km` de línea MT en una planta de `~211 kWp` y el reemplazo de inversores en Año `15`; (c) guía didáctica de la fiscalidad solar española (`ICIO`, `IBI/BICE`, `IVPEE 7 %` vs. `0 %` autoconsumo, amortización lineal `20` años, `BINs` e `IS 25 %`); (d) definición intuitiva de `WACC`, `LCOE`, `VAN`, `TIR`, *Payback* y `PI`, y comparativa completa `B2_FIXED` vs. `B2_TRACKER` en `PPA`, *Merchant* y `AUTOCONSUMO_LOCAL` (`P50` y `P90`); (e) tabla explícita separando datos verificados de Fases 0–3, tipos fiscales legales y **todos los supuestos de mercado `assumption_market_benchmark`**; (f) lectura del diagrama Tornado y de Monte Carlo (`5.000` iteraciones); (g) matriz **Gate 4**; y (h) **conclusión integral final del estudio `FV_DANI` (Fases 0 a 4)** con lecciones aprendidas y vías reales de re-enfoque.
- **Casos Límite (`Edge Cases`):**
  - **Ejecución *headless* sin servidor gráfico (`DISPLAY` ausente):** Las `4` figuras deben generarse sin abrir ventanas ni emitir errores bloqueantes.
  - **Escenarios con `TIR = None` o `Payback = None`:** Tanto las tablas del informe como las anotaciones de los gráficos deben formatear con claridad `"N/A (no recuperable / sin TIR real)"` en lugar de fallar con `TypeError` o imprimir `"None"`.
  - **Trazabilidad numérica 100 %:** Toda cifra mostrada en las figuras y en `reports/04_informe_fase4.md` debe provenir dinámicamente de `phase4_summary.json` y de los CSV generados; queda prohibido hardcodear resultados financieros en el generador.
