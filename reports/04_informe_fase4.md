# Informe Didáctico — Fase 4: Modelo Económico-Financiero en España a `30` Años, Sensibilidad Tornado, Monte Carlo, Gate 4 y Conclusión Integral (`FV_DANI`)

**Proyecto:** Estudio de Viabilidad Solar Fotovoltaica (`FV_DANI`)  
**Referencia Catastral analizada:** `12114A002001050000QP`  
**Ubicación verificada:** **TORAS**, **CASTELLÓN**, **Comunitat Valenciana** — Superficie catastral **`0,6855 ha`** · Corredor MT **`3.004,09 m`** (`3,00 km`) hasta `Línea MT OSM way/362296924`  
**Especificación SDD:** `SPEC-04-modelo-financiero` (`RF-040` a `RF-045`) · Ejecución **100 % offline** sobre artefactos verificados de Fases 0–3  
**Layouts evaluados:** `B2_FIXED`, `B2_TRACKER` | **Layouts descartados:** `B1_FIXED`, `B1_TRACKER`  
**Fuentes verificadas:** [`phase4_summary.json`](../data/processed/phase4_summary.json) | [`phase4_inputs_manifest.json`](../data/processed/phase4_inputs_manifest.json) | [`phase4_montecarlo_samples.csv`](../data/processed/phase4_montecarlo_samples.csv)

---

## 1. Continuidad del Estudio `FV_DANI`, Descarte de `B1` y Doble Veredicto frente a Fases 0–3

Esta **Fase 4** cierra el estudio integral de viabilidad técnica, territorial, energética y económica del proyecto `FV_DANI`. Para mantener un rigor impecable bajo la metodología de decisiones por puertas (*Stage-Gate*), establecemos dos reglas previas inalterables:

1. **Descarte definitivo de `B1` (`B1_FIXED`, `B1_TRACKER`):** Los escenarios B1_FIXED y B1_TRACKER permanecen definitivamente descartados por decisión vigente del usuario. El modelo económico-financiero de Fase 4 evalúa únicamente la envolvente B2 (B2_FIXED y B2_TRACKER), respetuosa con la mancha forestal MFE25 ∪ MFE50 (1458.55 m²), conservando explícitamente el bloqueo regulatorio heredado de Fases 1–3.
2. **Doble veredicto obligatorio (Regulatorio Heredado vs. Rentabilidad Financiera de Fase 4):**
   * **Bloqueo territorial/ambiental heredado (`Gate 1`):** 🔴 **NO_GO** (superficie libre legal: **0,00 m²**). Las Fases 2 y 3 ya preservaron este bloqueo en su veredicto global (`Gate 2`: técnico 🟡 **CONDICIONADO** / global 🔴 **NO_GO**; `Gate 3`: técnico 🟡 **CONDICIONADO** / global 🔴 **NO_GO**).
   * **Dictamen Económico-Financiero Propio de Fase 4 (Caso Base Venta a Red `PPA_10Y_MERCHANT_20Y`, `P50`, `B2_TRACKER`):** 🔴 **NO_GO**.
   * **Sensibilidad Comercial Informativa (`AUTOCONSUMO_LOCAL`, `P50`, `B2_TRACKER`, eliminando la línea MT de `3,00 km`):** 🟢 **GO**.
   * **Veredicto Global Consolidado (`Gate 4`):** 🔴 **NO_GO** (prioridad determinista `NO_GO > CONDICIONADO > GO`).

---

## 2. Estructura de `CAPEX`, Peso Determinante de los `3,00 km` de Línea MT, Reposición de Inversores (Año `15`) y `OPEX` Indexado

### ¿Qué son `CAPEX` y `OPEX` y por qué la escala y la distancia a red deciden un proyecto solar?
* **`CAPEX` (*Capital Expenditure*):** es el desembolso de inversión inicial en el **Año 0** para comprar equipos, construir la planta, tender la línea eléctrica de conexión, pagar ingeniería y abonar el impuesto municipal de obras (`ICIO`). También incluye inversiones mayores posteriores, como la **reposición de inversores en el Año 15** (cuya vida útil típica es de `15` años frente a los `30` años de los módulos fotovoltaicos).
* **`OPEX` (*Operational Expenditure*):** son los gastos anuales recurrentes necesarios para operar, vigilar, asegurar y mantener la planta en marcha durante los `30` años (mantenimiento `O&M`, seguro, gestión/representación en el mercado eléctrico, alquiler del terreno e impuesto municipal `IBI/BICE`), que crecen cada año con la inflación (`2,00 %/año`).

### El efecto crítico de los `3.004,09 m` (`3,00 km`) de línea de Media Tensión en una planta de `~211 kWp`
En el sector fotovoltaico existen **costes fijos de conexión** (tender una línea de Media Tensión a `55,00 €/m` y construir un Centro de Seccionamiento y Medida **`CSM`** exigido por la distribuidora) que apenas cambian si la planta mide `200 kWp` o `5.000 kWp`. En un parque grande de `5 MWp`, una evacuación de `195.224,79 €` solo añade `~39,0 €/kWp`. Sin embargo, al dividir ese mismo coste entre los **`211,12 kWp`** que caben en la envolvente `B2`, la evacuación dispara la inversión inicial hasta **`1.989,18 €/kWp`** (y **`1.933,19 €/kWp`** en fija), acaparando el **`46,49 %`** (`B2_TRACKER`) y **`49,75 %`** (`B2_FIXED`) de todo el `CAPEX` del Año 0.

Al eliminar la línea MT de `3,00 km` y el `CSM` en el escenario alternativo de **`AUTOCONSUMO_LOCAL`** (sustituyéndolos por una acometida local corta de `12.000,00 €`), el `CAPEX` total cae prácticamente a la mitad: de **`419.955,53 €`** a **`222.072,76 €`** (`1.051,88 €/kWp`) en `B2_TRACKER`.

![Desglose CAPEX Año 0 y comparativa LCOE en envolvente B2](figures/04_desglose_capex_lcoe_b2.png)

### A. Presupuesto Detallado de `CAPEX` Año 0 y Reposición de Inversores (Año `15`)

| Partida de Inversión (`CAPEX`) | `B2_FIXED` Venta a Red | `B2_TRACKER` Venta a Red | `B2_FIXED` Autoconsumo | `B2_TRACKER` Autoconsumo |
| :--- | ---: | ---: | ---: | ---: |
| Módulos fotovoltaicos | 44.660,00 € | 46.446,40 € | 44.660,00 € | 46.446,40 € |
| Inversores DC/AC | 19.285,00 € | 20.056,40 € | 19.285,00 € | 20.056,40 € |
| Estructura (Fija vs. Seguidor 1 eje) | 23.345,00 € | 43.279,60 € | 23.345,00 € | 43.279,60 € |
| BOS eléctrico, obra civil y vallado | 39.585,00 € | 41.168,40 € | 39.585,00 € | 41.168,40 € |
| Centro de Transformación BT/MT (`CT`) | 32.000,00 € | 32.000,00 € | 32.000,00 € | 32.000,00 € |
| **Subtotal EPC Directo Planta** | **158.875,00 €** | **182.950,80 €** | **158.875,00 €** | **182.950,80 €** |
| Ingeniería, dirección de obra y desarrollo | 9.532,50 € | 10.977,05 € | 9.532,50 € | 10.977,05 € |
| Línea de evacuación Media Tensión (`3.004,09 m`) | 165.224,79 € | 165.224,79 € | 0,00 € | 0,00 € |
| Centro de Seccionamiento y Medida (`CSM`) | 30.000,00 € | 30.000,00 € | 0,00 € | 0,00 € |
| Acometida corta local (Autoconsumo) | 0,00 € | 0,00 € | 12.000,00 € | 12.000,00 € |
| Contingencia de construcción | 18.181,61 € | 19.457,63 € | 9.020,38 € | 10.296,39 € |
| Impuesto municipal `ICIO` (`4,00 %` sobre `75 %` PEM) | 10.622,99 € | 11.345,27 € | 5.126,25 € | 5.848,52 € |
| **TOTAL `CAPEX` Año 0 (€)** | **392.436,89 €** | **419.955,53 €** | **194.554,12 €** | **222.072,76 €** |
| **Coste unitario (`€/kWp`)** | **1.933,19 €/kWp** | **1.989,18 €/kWp** | **958,39 €/kWp** | **1.051,88 €/kWp** |
| **Peso de evacuación / acometida (`%` del CAPEX)** | **49,75 %** | **46,49 %** | 6,17 % | 5,40 % |
| Reposición inversores Año `15` (real / nominal indexado) | 14.210,00 € / 18.749,79 € | 14.778,40 € / 19.499,78 € | 14.210,00 € / 18.749,79 € | 14.778,40 € / 19.499,78 € |

### B. Desglose del `OPEX` Anual (Año 1 Base Real e Indexación `2,00 %/año` a `30` Años)

| Partida Operativa (`OPEX` Año 1) | `B2_FIXED` Venta a Red | `B2_TRACKER` Venta a Red | `B2_FIXED` Autoconsumo | `B2_TRACKER` Autoconsumo |
| :--- | ---: | ---: | ---: | ---: |
| Operación y Mantenimiento (`O&M`) | 3.654,00 € | 5.066,88 € | 3.654,00 € | 5.066,88 € |
| Seguro todo riesgo y RC | 1.218,00 € | 1.266,72 € | 1.218,00 € | 1.266,72 € |
| Gestión y representación en mercado | 1.800,00 € | 1.800,00 € | 600,00 € | 600,00 € |
| Arrendamiento de suelo (`0,6855 ha`, mín. `0 €/año`) | 0,00 € | 0,00 € | 0,00 € | 0,00 € |
| Tributo local `IBI / BICE` | 913,50 € | 950,04 € | 913,50 € | 950,04 € |
| **TOTAL `OPEX` Año 1 (€/año)** | **7.585,50 €** | **9.083,64 €** | **6.385,50 €** | **7.883,64 €** |
| **Coste unitario Año 1 (`€/kWp/año`)** | 37,37 | 43,03 | 31,46 | 37,34 |
| **Acumulado `30` años indexado (€)** | 307.729,16 € | 368.505,83 € | 259.047,47 € | 319.824,13 € |

> **Nota sobre el arrendamiento del terreno (promotor oficial = familiar propietario):** Al coincidir el promotor oficial con el familiar propietario de la parcela (`0,6855 ha`), no existe contrato de alquiler ni salida de caja por arrendamiento (`0,00 €/año`). Se mantienen íntegros el resto de costes operativos (`O&M`, seguro, gestión e `IBI/BICE`), así como el coste de oportunidad implícito del suelo.

---

## 3. Guía Didáctica de la Fiscalidad Solar en España

En un proyecto renovable en España no basta con restar `OPEX` a los ingresos: la carga fiscal (local y estatal) altera significativamente la caja disponible. Nuestro modelo refleja seis piezas fiscales clave (excluyendo el IVA, que es fiscalmente neutro/recuperable para sociedades mercantiles):

1. **`ICIO` (Impuesto sobre Construcciones, Instalaciones y Obras):** impuesto municipal de pago único en el Año 0 que grava la obra civil e instalación (`4,00 %` sobre el `75 %` del PEM elegible). Conforme al Plan General de Contabilidad (NRV 2ª), al ser un tributo indirecto no recuperable inherente a la construcción, se **capitaliza** dentro del inmovilizado amortizable (en `B2_TRACKER` venta a red asciende a **`11.345,27 €`**).
2. **`IBI / BICE` (Impuesto sobre Bienes Inmuebles / Características Especiales):** impuesto local anual recurrente incluido en el `OPEX` (`950,04 €/año` en Año 1 para `B2_TRACKER`), que crece con la inflación.
3. **`IVPEE` (`7 %`, Ley 15/2012) frente a la Exención `0 %` en Autoconsumo:** el Impuesto sobre el Valor de la Producción de la Energía Eléctrica grava directamente el **`7 %` de los ingresos brutos** por electricidad vendida e incorporada a la red (`PPA` y *Merchant*, sin importar si el proyecto gana o pierde dinero). Por el contrario, la energía consumida directamente in situ en **`AUTOCONSUMO_LOCAL` (`85 %` de la producción) tributa al `0 %`** (`IVPEE = 0 €`), aplicándose el `7 %` únicamente sobre el pequeño bloque de excedentes vertidos. En `B2_TRACKER` (`P50`), esta diferencia supone **`43.282,39 €`** de `IVPEE` acumulado en `PPA` frente a solo **`5.301,71 €`** en `AUTOCONSUMO_LOCAL` (ahorro fiscal de **`37.980,68 €`**).
4. **Amortización fiscal lineal (`20` años):** Hacienda permite deducir cada año durante `20` años un `5,00 %` del `CAPEX` inicial (y amortizar linealmente la reposición de inversores del Año `15` durante los `16` años restantes hasta el Año `30`). La amortización **no es una salida de caja**, pero actúa como escudo fiscal al reducir el beneficio imponible (`EBIT`).
5. **Compensación de Bases Imponibles Negativas (`BINs`, art. 26 Ley 27/2014 LIS):** si en un ejercicio el beneficio antes de impuestos (`EBIT`) es negativo, el Impuesto de Sociedades es exactamente **`0,00 €`** y esa pérdida se acumula en una *hucha fiscal* (`BINs`). En años posteriores con `EBIT > 0`, las `BINs` reducen la base imponible (con el límite legal del `70 %` y mínimo compensable de `1.000.000 €`, que en una planta de esta escala permite compensar hasta el `100 %` del beneficio hasta agotar el saldo).
6. **Impuesto de Sociedades (`IS = 25 %`, Ley 27/2014):** grava el beneficio fiscal positivo restante tras aplicar `BINs`. En `B2_TRACKER` (`P50`), el `IS` acumulado a `30` años es **`0,00 €`** en `PPA` (porque el proyecto acumula pérdidas contables por la fuerte amortización de la línea MT) y **`257.630,81 €`** en `AUTOCONSUMO_LOCAL` (porque genera beneficios sólidos tras recuperar la inversión).

---

## 4. Indicadores Financieros (`WACC`, `LCOE`, `VAN`, `TIR`, *Payback*, `PI`), Tabla de los `12` Escenarios (`P50`/`P90`) y Comparativa `B2_FIXED` vs. `B2_TRACKER`

### Definiciones Intuitivas para Interpretar los Resultados
* **`WACC` (`7,50 %` nominal *unlevered*):** coste medio ponderado del capital o rentabilidad mínima anual que exige un inversor por inmovilizar su dinero durante `30` años en este proyecto en lugar de en otra alternativa de riesgo similar. Sirve para traer los euros futuros a *euros de hoy* (valor temporal del dinero).
* **`LCOE` (*Levelized Cost of Energy*, `€/MWh`):** es el «coste medio de fabricación» de cada megavatio-hora a lo largo de toda la vida útil, descontado al `WACC`. Distinguimos dos métricas complementarias:
  * **`LCOE` pre-impuestos:** incluye únicamente `CAPEX`, reposición de inversores y `OPEX` (eficiencia técnico-operativa pura).
  * **`LCOE` total post-impuestos:** suma además `IVPEE` e `IS` descontados. Cumple la propiedad exacta de equilibrio económico: **si el precio medio de venta iguala al `LCOE` post-impuestos, el `VAN` es exactamente `0 €`**.
* **`VAN` (`NPV`, Valor Actual Neto, `€`):** suma de todos los flujos de caja libres (`FCFF`) durante `30` años traídos a hoy al `WACC`, menos el `CAPEX` inicial. Si **`VAN > 0`**, el proyecto crea riqueza por encima del `WACC`; si **`VAN < 0`**, destruye capital.
* **`TIR` (`IRR`, Tasa Interna de Retorno, `%`):** tipo de interés anual compuesto real que ofrece la inversión. Un proyecto solo resulta atractivo si **`TIR > WACC`**. Cuando los flujos son insuficientes o cambian de signo sin raíz real única, se muestra limpiamente como **`N/A (sin TIR real)`**.
* ***Payback* simple y descontado (`años`):** tiempo necesario para recuperar el `CAPEX` inicial. El *Payback* simple suma euros sin descontar; el **descontado** (más riguroso) incluye el coste de oportunidad del dinero (`WACC`). Si en `30` años no se recupera la inversión, se indica **`N/A (no recuperable)`**.
* **Índice de Rentabilidad (`PI`):** igual a `1 + VAN / CAPEX_0`. Indica cuántos euros en valor actual devuelve el proyecto por cada euro invertido (`PI > 1,0×` rentable; `PI < 1,0×` deficitario).

### A. Cuadro Completo de los `12` Escenarios Evaluados (`B2_FIXED` y `B2_TRACKER` × `3` Modalidades × `P50`/`P90`)

| Layout | Escenario Comercial | Nivel | Energía `30 a` (`MWh`) | `CAPEX` Año 0 | `OPEX` Año 1 | `LCOE` Pre-Imp. | `LCOE` Total | `VAN` (`NPV`) | `TIR` (`IRR`) | *Payback* Simple | *Payback* Desc. | `PI` |
| :--- | :--- | :---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `B2_FIXED` | `PPA_10Y_MERCHANT_20Y` | **P50** | 9.912,72 | 392.436,89 € | 7.585,50 € | 127,31 €/MWh | **130,85 €/MWh** | **-320.506,75 €** | -5,07 % | N/A (no recuperable) | N/A (no recuperable) | 0,18× |
| `B2_FIXED` | `PPA_10Y_MERCHANT_20Y` | **P90** | 9.371,23 | 392.436,89 € | 7.585,50 € | 134,67 €/MWh | **138,21 €/MWh** | **-330.757,26 €** | -6,03 % | N/A (no recuperable) | N/A (no recuperable) | 0,16× |
| `B2_FIXED` | `MERCHANT_100` | **P50** | 9.912,72 | 392.436,89 € | 7.585,50 € | 127,31 €/MWh | **130,71 €/MWh** | **-328.173,82 €** | -5,23 % | N/A (no recuperable) | N/A (no recuperable) | 0,16× |
| `B2_FIXED` | `MERCHANT_100` | **P90** | 9.371,23 | 392.436,89 € | 7.585,50 € | 134,67 €/MWh | **138,06 €/MWh** | **-338.005,51 €** | -6,18 % | N/A (no recuperable) | N/A (no recuperable) | 0,14× |
| `B2_FIXED` | `AUTOCONSUMO_LOCAL` | **P50** | 9.912,72 | 194.554,12 € | 6.385,50 € | 73,40 €/MWh | **92,68 €/MWh** | **+127.978,24 €** | 13,36 % | 7,53 años | 11,25 años | 1,66× |
| `B2_FIXED` | `AUTOCONSUMO_LOCAL` | **P90** | 9.371,23 | 194.554,12 € | 6.385,50 € | 77,64 €/MWh | **96,22 €/MWh** | **+107.648,61 €** | 12,49 % | 7,99 años | 12,32 años | 1,55× |
| `B2_TRACKER` | `PPA_10Y_MERCHANT_20Y` | **P50** | 11.587,26 | 419.955,53 € | 9.083,64 € | 119,50 €/MWh | **123,03 €/MWh** | **-338.182,51 €** | -4,83 % | N/A (no recuperable) | N/A (no recuperable) | 0,19× |
| `B2_TRACKER` | `PPA_10Y_MERCHANT_20Y` | **P90** | 10.953,72 | 419.955,53 € | 9.083,64 € | 126,41 €/MWh | **129,95 €/MWh** | **-350.175,63 €** | -5,85 % | N/A (no recuperable) | N/A (no recuperable) | 0,17× |
| `B2_TRACKER` | `MERCHANT_100` | **P50** | 11.587,26 | 419.955,53 € | 9.083,64 € | 119,50 €/MWh | **122,89 €/MWh** | **-347.144,77 €** | -5,00 % | N/A (no recuperable) | N/A (no recuperable) | 0,17× |
| `B2_TRACKER` | `MERCHANT_100` | **P90** | 10.953,72 | 419.955,53 € | 9.083,64 € | 126,41 €/MWh | **129,80 €/MWh** | **-358.647,88 €** | -6,01 % | N/A (no recuperable) | N/A (no recuperable) | 0,15× |
| `B2_TRACKER` | `AUTOCONSUMO_LOCAL` | **P50** | 11.587,26 | 222.072,76 € | 7.883,64 € | 73,37 €/MWh | **92,51 €/MWh** | **+150.418,61 €** | 13,52 % | 7,46 años | 11,09 años | 1,68× |
| `B2_TRACKER` | `AUTOCONSUMO_LOCAL` | **P90** | 10.953,72 | 222.072,76 € | 7.883,64 € | 77,62 €/MWh | **96,03 €/MWh** | **+126.632,88 €** | 12,63 % | 7,92 años | 12,15 años | 1,57× |

### B. Comparativa Directa `B2_FIXED` vs. `B2_TRACKER`: ¿Compensa el Seguidor?

| Escenario Comercial | Nivel | `Δ CAPEX` (`TRK - FIX`) | `Δ LCOE` Post-Imp. | `VAN` `B2_FIXED` | `VAN` `B2_TRACKER` | `Δ VAN` (`TRK - FIX`) | Mejor `VAN` |
| :--- | :---: | ---: | ---: | ---: | ---: | ---: | :---: |
| `PPA_10Y_MERCHANT_20Y` | **P50** | +27.518,64 € | -7,82 €/MWh | -320.506,75 € | -338.182,51 € | **-17.675,76 €** | `B2_FIXED` |
| `PPA_10Y_MERCHANT_20Y` | **P90** | +27.518,64 € | -8,26 €/MWh | -330.757,26 € | -350.175,63 € | **-19.418,37 €** | `B2_FIXED` |
| `MERCHANT_100` | **P50** | +27.518,64 € | -7,82 €/MWh | -328.173,82 € | -347.144,77 € | **-18.970,95 €** | `B2_FIXED` |
| `MERCHANT_100` | **P90** | +27.518,64 € | -8,26 €/MWh | -338.005,51 € | -358.647,88 € | **-20.642,36 €** | `B2_FIXED` |
| `AUTOCONSUMO_LOCAL` | **P50** | +27.518,64 € | -0,18 €/MWh | +127.978,24 € | +150.418,61 € | **+22.440,37 €** | `B2_TRACKER` |
| `AUTOCONSUMO_LOCAL` | **P90** | +27.518,64 € | -0,18 €/MWh | +107.648,61 € | +126.632,88 € | **+18.984,27 €** | `B2_TRACKER` |

> **Lectura económica clave:** Aunque `B2_TRACKER` genera más energía (`+16,89 %` en el emplazamiento) y logra un **`LCOE` más bajo** en los seis pares, la conclusión sobre qué tecnología maximiza el `VAN` depende del modelo comercial: en **venta a red (`PPA` y *Merchant*)**, el precio capturado (`48,00` / `42,00 €/MWh`) está tan por debajo del coste que invertir `27.518,64 €` extra en seguidores empeora el `VAN` (ambas opciones pierden mucho dinero y `B2_FIXED` pierde algo menos). En cambio, en **`AUTOCONSUMO_LOCAL`** (`103,00 €/MWh` efectivos en Año 1), la producción extra del seguidor amortiza con holgura su mayor `CAPEX` y `O&M`, situando a **`B2_TRACKER`** por delante en `VAN` (`+22.440,37 €` en `P50`) y `TIR` (`13,52 %` vs. `13,36 %`).

### C. Evolución de Flujos de Caja Acumulados y Anuales a `30` Años

![Flujos de caja acumulados descontados y FCFF anual a 30 años](figures/04_flujos_caja_acumulados_30a.png)

---

## 5. Política *Zero-Hallucination*: Datos Verificados, Normativa Fiscal Estatal vs. `40` Supuestos de Mercado (`assumption_market_benchmark`)

En cumplimiento estricto de `AGENTS.md` §2, distinguimos tres categorías de parámetros para que ningún lector confunda mediciones físicas oficiales con referencias de mercado no vinculantes:

### 5.A. Datos Verificados del Emplazamiento (Leídos Dinámicamente de Fases 0–3)

| Bloque de Datos Verificados | Valor Medido / Simulado | Fuente Trazable |
| :--- | :--- | :--- |
| **Parcela Catastral y Ubicación** | RC `12114A002001050000QP` · **TORAS** (`CASTELLÓN`, `Comunitat Valenciana`) · Superficie **`0,6855 ha`** | `data/processed/phase0_summary.json` |
| **Corredor de Evacuación MT** | Longitud **`3.004,09 m`** (`3,00 km`) hasta `Línea MT OSM way/362296924` (`14` capas territoriales/ambientales cruzadas) | `data/processed/phase2_summary.json` |
| **`B2_FIXED` (Energía `30` años e Incertidumbre)** | `203,00 kWp` / `169,17 kWac` · Año 1 `P50 = 352,49 MWh`, `P90 = 327,72 MWh` · `30` años `P50 = 9.912,72 MWh`, `P90 = 9.371,23 MWh` · `σ_30a = 4,26 %` | `data/processed/phase3_summary.json` |
| **`B2_TRACKER` (Energía `30` años e Incertidumbre)** | `211,12 kWp` / `175,93 kWac` · Año 1 `P50 = 412,03 MWh`, `P90 = 382,60 MWh` · `30` años `P50 = 11.587,26 MWh`, `P90 = 10.953,72 MWh` · `σ_30a = 4,27 %` | `data/processed/phase3_summary.json` |

### 5.B. Normativa Fiscal Estatal Vigente y Parámetros de Control Numérico

| Parámetro Legal / Control | Valor Aplicado | Fundamento Normativo o Metodológico |
| :--- | ---: | :--- |
| Tipo estatal `IVPEE` sobre electricidad incorporada a red | **7,00 %** (`0,00 %` autoconsumida) | Ley 15/2012, de medidas fiscales para la sostenibilidad energética (`financial_defaults.ivpee_tax_rate`). |
| Tipo general Impuesto de Sociedades (`IS`) | **25,00 %** | Ley 27/2014 del Impuesto sobre Sociedades (`financial_defaults.corporate_tax_rate`). |
| Límite compensación `BINs` | **70,0 %** (mín. **1.000.000 €**) | Art. 26 Ley 27/2014 LIS (`financial_phase4.tax.bin_offset_limit_pct` / `bin_min_offset_eur`). |
| Horizonte económico y plazo contrato `PPA` | **30 años** / **10 años** | Parámetros estructurales de evaluación (`financial_defaults`). |
| Control sensibilidad Tornado y Monte Carlo | **±20 %** · **`N = 5.000`** · `seed = 42` | Parámetros de convergencia y reproducibilidad determinista (`financial_phase4`). |

### 5.C. Tabla Completa de los `40` Supuestos de Referencia de Mercado (`assumption_market_benchmark`)

Todos los precios EPC, costes de evacuación, gastos operativos, tipos municipales estimados (`ICIO`/`IBI` sin ordenanza local descargada), tarifas eléctricas y rangos de volatilidad son **referencias de mercado no vinculantes** y quedan etiquetados explícitamente como **`assumption_market_benchmark`**:

| # | Clave YAML (`parameter_key`) | Parámetro Económico-Financiero | Valor | Unidad | Clasificación | Sección YAML | Justificación |
| :---: | :--- | :--- | ---: | :--- | :---: | :--- | :--- |
| 1 | `financial_defaults.wacc_nominal` | Tasa de descuento nominal del proyecto (WACC unlevered) | **0,075** | proporción anual | `assumption_market_benchmark` | `financial_defaults` | Coste medio ponderado de capital de referencia para activos solares pequeños en España sin estructura de deuda firmada. |
| 2 | `financial_phase4.capex.modules_eur_per_kwp` | Suministro de módulos fotovoltaicos (580 Wp) | **220,0** | €/kWp | `assumption_market_benchmark` | `financial_phase4.capex` | Referencia de mercado europeo para suministro de módulos monocristalinos en compras de pequeña escala (~200 kWp), sin oferta vinculante. |
| 3 | `financial_phase4.capex.inverters_eur_per_kwp` | Inversores string DC/AC y protecciones asociadas | **95,0** | €/kWp | `assumption_market_benchmark` | `financial_phase4.capex` | Coste unitario orientativo de inversores string comerciales con monitorización en España, pendiente de presupuesto de fabricante. |
| 4 | `financial_phase4.capex.structure_fixed_eur_per_kwp` | Estructura metálica fija hincada (2V Sur 28°) | **115,0** | €/kWp | `assumption_market_benchmark` | `financial_phase4.capex` | Referencia EPC de mercado para suministro e hincado de estructura fija en suelo rústico en proyecto de ~200 kWp. |
| 5 | `financial_phase4.capex.structure_tracker_eur_per_kwp` | Seguidor solar horizontal a 1 eje con backtracking (1V) | **205,0** | €/kWp | `assumption_market_benchmark` | `financial_phase4.capex` | Referencia EPC de mercado para seguidores monofila con motorización y control en pequeña escala, sin oferta vinculante. |
| 6 | `financial_phase4.capex.bos_civil_fencing_eur_per_kwp` | BOS eléctrico, obra civil, zanjas, vallado perimetral y montaje | **195,0** | €/kWp | `assumption_market_benchmark` | `financial_phase4.capex` | Referencia de mercado en España para obra civil ligera, cableado DC/BT, vallado y mano de obra de montaje en parcela de 0,69 ha. |
| 7 | `financial_phase4.capex.ct_transformer_fixed_eur` | Centro de Transformación elevador BT/MT (prefabricado + celda) | **32.000,0** | € | `assumption_market_benchmark` | `financial_phase4.capex` | Coste fijo de referencia de un CT compacto de ~250 kVA con aparamenta de media tensión para evacuación, sin presupuesto firmado. |
| 8 | `financial_phase4.capex.engineering_dev_pct_of_epc` | Ingeniería de detalle, dirección de obra y tramitación | **6,0** | % sobre EPC directo | `assumption_market_benchmark` | `financial_phase4.capex` | Porcentaje de referencia de mercado para proyecto visado, tramitación administrativa y seguridad y salud en plantas < 1 MW. |
| 9 | `financial_phase4.capex.contingency_pct_of_capex` | Reserva de contingencia de construcción | **5,0** | % sobre CAPEX base | `assumption_market_benchmark` | `financial_phase4.capex` | Margen estándar de contingencia técnica y de ejecución en estudios de viabilidad previos a licitación EPC. |
| 10 | `financial_phase4.capex.mt_line_eur_per_m` | Coste unitario de línea de evacuación Media Tensión (20–30 kV) | **55,0** | €/m | `assumption_market_benchmark` | `financial_phase4.capex` | Referencia media de mercado en España para línea aérea/mixta de MT por terreno rural con cruzamientos, sin proyecto de detalle ni ofertas. |
| 11 | `financial_phase4.capex.csm_metering_center_eur` | Centro de Seccionamiento, Medida y Protección (CSM) en punto de conexión | **30.000,0** | € | `assumption_market_benchmark` | `financial_phase4.capex` | Coste de referencia de mercado para edificio prefabricado, celdas MT y equipo de medida fiscal exigido por distribuidora (i-DE). |
| 12 | `financial_phase4.capex.self_consumption_connection_eur` | Acometida eléctrica corta para escenario de autoconsumo local | **12.000,0** | € | `assumption_market_benchmark` | `financial_phase4.capex` | Estimación orientativa de interconexión en baja/media tensión cercana al punto de consumo en la hipótesis alternativa sin línea MT de 3 km. |
| 13 | `financial_phase4.capex.icio_tax_rate` | Tipo impositivo estimado del ICIO municipal | **0,04** | proporción (0-1) | `assumption_market_benchmark` | `financial_phase4.capex` | Tipo máximo legal del 4 % (TRLRHL) adoptado de forma conservadora al no disponer de ordenanza fiscal descargada del Ayuntamiento de Torás. |
| 14 | `financial_phase4.capex.icio_pem_eligible_share` | Fracción del CAPEX elegible como base imponible PEM del ICIO | **0,75** | proporción (0-1) | `assumption_market_benchmark` | `financial_phase4.capex` | Estimación de mercado sobre el Presupuesto de Ejecución Material sujeto a ICIO (excluyendo equipos no integrados según jurisprudencia TS). |
| 15 | `financial_phase4.capex.inverter_replacement_year` | Año operativo de reposición integral de inversores | **15,0** | año | `assumption_market_benchmark` | `financial_phase4.capex` | Vida útil estándar de mercado de inversores string fotovoltaicos (15 años) previa a sustitución en horizonte de 30 años. |
| 16 | `financial_phase4.capex.inverter_replacement_eur_per_kwp` | Coste unitario de reposición de inversores (base real Año 1) | **70,0** | €/kWp | `assumption_market_benchmark` | `financial_phase4.capex` | Referencia de mercado para sustitución de inversores y mano de obra al Año 15 en términos reales, indexada luego por inflación. |
| 17 | `financial_phase4.opex.inflation_pct` | Inflación general anual (IPC) aplicada a OPEX y reposición | **2,0** | %/año | `assumption_market_benchmark` | `financial_phase4.opex` | Objetivo de inflación a largo plazo del Banco Central Europeo (2,0 %/año) adoptado como referencia macroeconómica. |
| 18 | `financial_phase4.opex.om_fixed_eur_per_kwp_yr` | Operación y Mantenimiento (O&M) para estructura fija | **18,0** | €/kWp/año | `assumption_market_benchmark` | `financial_phase4.opex` | Referencia de mercado para contratos O&M preventivo/correctivo en plantas pequeñas (< 1 MW) sin economías de escala utility. |
| 19 | `financial_phase4.opex.om_tracker_eur_per_kwp_yr` | Operación y Mantenimiento (O&M) para seguidor a 1 eje | **24,0** | €/kWp/año | `assumption_market_benchmark` | `financial_phase4.opex` | Referencia de mercado incorporando mantenimiento electromecánico de motores, actuadores y sensores de seguimiento solar. |
| 20 | `financial_phase4.opex.insurance_eur_per_kwp_yr` | Seguro todo riesgo de daños materiales y responsabilidad civil | **6,0** | €/kWp/año | `assumption_market_benchmark` | `financial_phase4.opex` | Prima anual orientativa de mercado asegurador español para instalaciones fotovoltaicas en suelo de pequeña potencia. |
| 21 | `financial_phase4.opex.asset_mgmt_market_rep_eur_yr` | Gestión de activos, telemedida y representación en mercado eléctrico | **1.800,0** | €/año | `assumption_market_benchmark` | `financial_phase4.opex` | Cuota fija anual de referencia para representante OMIE/REE, contabilidad y supervisión técnica en venta a red. |
| 22 | `financial_phase4.opex.self_consumption_mgmt_eur_yr` | Gestión técnica y monitorización en escenario de autoconsumo local | **600,0** | €/año | `assumption_market_benchmark` | `financial_phase4.opex` | Coste anual reducido de gestión administrativa y telemedida cuando no se opera como productor independiente en mercado mayorista. |
| 23 | `financial_phase4.opex.land_lease_eur_per_ha_yr` | Canon anual de arrendamiento de suelo rústico por hectárea | **0,00** | €/ha/año | `assumption_market_benchmark` | `financial_phase4.opex` | Promotor oficial = familiar propietario del terreno: sin alquiler de suelo (0,00 €/ha/año de salida de caja; el coste de oportunidad se documenta aparte). |
| 24 | `financial_phase4.opex.land_lease_min_eur_yr` | Renta mínima anual de arrendamiento del terreno | **0,00** | €/año | `assumption_market_benchmark` | `financial_phase4.opex` | Promotor oficial = familiar propietario del terreno: sin renta mínima contractual de arrendamiento (0,00 €/año). |
| 25 | `financial_phase4.opex.ibi_bice_eur_per_kwp_yr` | Impuesto sobre Bienes Inmuebles / BICE estimado | **4,5** | €/kWp/año | `assumption_market_benchmark` | `financial_phase4.opex` | Estimación de mercado en España para tributación local IBI/BICE de parques solares al no existir valoración catastral ni ordenanza de Torás. |
| 26 | `financial_phase4.tax.depreciation_years` | Plazo de amortización fiscal lineal de la planta fotovoltaica | **20,0** | años | `assumption_market_benchmark` | `financial_phase4.tax` | Plazo lineal habitual (20 años, 5 % anual) dentro de las tablas oficiales de amortización fiscal española (art. 12 Ley 27/2014 LIS). |
| 27 | `financial_phase4.prices.ppa_price_eur_per_mwh` | Precio base PPA solar a 10 años (venta a red) | **48,0** | €/MWh | `assumption_market_benchmark` | `financial_phase4.prices` | Referencia orientativa de mercado PPA fotovoltaico en España (Pexapark/OMIP) ajustada por perfil solar y canibalización, sin oferta vinculante. |
| 28 | `financial_phase4.prices.ppa_escalation_pct` | Escalado nominal anual del precio durante el periodo PPA | **0,00** | %/año | `assumption_market_benchmark` | `financial_phase4.prices` | Supuesto estándar de mercado de PPA a precio fijo sin indexación durante los 10 primeros años. |
| 29 | `financial_phase4.prices.merchant_price_eur_per_mwh` | Precio capturado solar en mercado mayorista (Merchant, Año 1) | **42,0** | €/MWh | `assumption_market_benchmark` | `financial_phase4.prices` | Referencia conservadora de precio capturado fotovoltaico en OMIE (descontando efecto apuntamiento solar) sin curva bancaria contratada. |
| 30 | `financial_phase4.prices.merchant_escalation_pct` | Escalado nominal anual del precio capturado Merchant | **1,5** | %/año | `assumption_market_benchmark` | `financial_phase4.prices` | Evolución nominal moderada a largo plazo (inferior al IPC por penetración renovable) empleada en modelado financiero preliminar. |
| 31 | `financial_phase4.prices.self_consumption_tariff_eur_per_mwh` | Tarifa eléctrica evitada en autoconsumo local (energía + peajes) | **115,0** | €/MWh | `assumption_market_benchmark` | `financial_phase4.prices` | Referencia de coste total evitado (término de energía, peajes y cargos) para un consumidor PYME/industrial en España sin factura real vinculada. |
| 32 | `financial_phase4.prices.self_consumption_surplus_eur_per_mwh` | Precio de compensación de excedentes en autoconsumo | **35,0** | €/MWh | `assumption_market_benchmark` | `financial_phase4.prices` | Referencia orientativa de retribución de excedentes vertidos a red en modalidad de autoconsumo con compensación en España. |
| 33 | `financial_phase4.prices.self_consumption_ratio` | Fracción de energía autoconsumida directamente in situ | **0,85** | proporción (0-1) | `assumption_market_benchmark` | `financial_phase4.prices` | Ratio de aprovechamiento horario (85 %) representativo de un perfil de demanda industrial diurno acoplado a la curva solar. |
| 34 | `financial_phase4.monte_carlo.price_sigma_pct` | Volatilidad relativa del precio eléctrico en Monte Carlo (1σ) | **15,0** | % | `assumption_market_benchmark` | `financial_phase4.monte_carlo` | Desviación típica de largo plazo sobre el nivel medio de precios eléctricos en España en ausencia de cobertura total a 30 años. |
| 35 | `financial_phase4.monte_carlo.capex_min_mult` | Multiplicador mínimo de CAPEX (distribución triangular Monte Carlo) | **0,90** | multiplicador | `assumption_market_benchmark` | `financial_phase4.monte_carlo` | Escenario optimista (-10 % en CAPEX) por competencia EPC o bajada de precios de equipos respecto al presupuesto base. |
| 36 | `financial_phase4.monte_carlo.capex_mode_mult` | Multiplicador modal de CAPEX (distribución triangular Monte Carlo) | **1,0** | multiplicador | `assumption_market_benchmark` | `financial_phase4.monte_carlo` | Valor más probable (1,00×) coincidente con el presupuesto determinista de referencia de Fase 4. |
| 37 | `financial_phase4.monte_carlo.capex_max_mult` | Multiplicador máximo de CAPEX (distribución triangular Monte Carlo) | **1,2** | multiplicador | `assumption_market_benchmark` | `financial_phase4.monte_carlo` | Escenario pesimista (+20 % en CAPEX) reflejando asimetría al alza típica de sobrecostes de obra civil y línea de evacuación MT. |
| 38 | `financial_phase4.monte_carlo.opex_min_mult` | Multiplicador mínimo de OPEX (distribución triangular Monte Carlo) | **0,90** | multiplicador | `assumption_market_benchmark` | `financial_phase4.monte_carlo` | Escenario optimista (-10 % en OPEX) por optimización de mantenimiento y renegociación de servicios operativos. |
| 39 | `financial_phase4.monte_carlo.opex_mode_mult` | Multiplicador modal de OPEX (distribución triangular Monte Carlo) | **1,0** | multiplicador | `assumption_market_benchmark` | `financial_phase4.monte_carlo` | Valor más probable (1,00×) coincidente con el presupuesto operativo determinista de Año 1. |
| 40 | `financial_phase4.monte_carlo.opex_max_mult` | Multiplicador máximo de OPEX (distribución triangular Monte Carlo) | **1,15** | multiplicador | `assumption_market_benchmark` | `financial_phase4.monte_carlo` | Escenario pesimista (+15 % en OPEX) capturando desviaciones al alza en seguros, correctivos o tributos locales. |

---

## 6. Análisis de Riesgo: Sensibilidad Univariante Tornado (`±20 %`) y Simulación de Monte Carlo (`N = 5.000`)

### 6.A. Sensibilidad Univariante (Diagrama Tornado `±20 %` sobre el `VAN`)

El diagrama Tornado perturba **una sola variable cada vez** (`-20 %` y `+20 %`) manteniendo constantes las demás, ordenando arriba las palancas que más mueven el `VAN`:

![Análisis de sensibilidad Tornado sobre el VAN](figures/04_sensibilidad_tornado_van.png)

#### Caso Base Venta a Red (`PPA_10Y_MERCHANT_20Y`, `B2_TRACKER`, `VAN` base = `-338.182,51 €`)

| Pos. | Clave (`variable_key`) | Palanca Perturbada (`±20 %`) | VAN Entrada Baja (`-20 %`) | VAN Entrada Alta (`+20 %`) | Amplitud Total (`swing`) |
| :---: | :--- | :--- | ---: | ---: | ---: |
| 1 | `electricity_price` | Precio electricidad (PPA / Merchant / Tarifa) | -382.052,53 € | -294.312,48 € | **87.740,04 €** |
| 2 | `annual_energy` | Producción energética anual (30 años) | -382.052,53 € | -294.312,48 € | **87.740,04 €** |
| 3 | `plant_capex` | CAPEX planta EPC e ingeniería | -295.041,90 € | -381.323,11 € | **86.281,21 €** |
| 4 | `evacuation_capex` | CAPEX evacuación MT / acometida | -296.013,95 € | -380.351,06 € | **84.337,11 €** |
| 5 | `opex` | OPEX operativo anual | -311.985,14 € | -364.379,87 € | **52.394,73 €** |
| 6 | `wacc` | Tasa de descuento WACC | -326.661,05 € | -347.343,49 € | **20.682,45 €** |

#### Escenario de Sensibilidad (`AUTOCONSUMO_LOCAL`, `B2_TRACKER`, `VAN` base = `+150.418,61 €`)

| Pos. | Clave (`variable_key`) | Palanca Perturbada (`±20 %`) | VAN Entrada Baja (`-20 %`) | VAN Entrada Alta (`+20 %`) | Amplitud Total (`swing`) |
| :---: | :--- | :--- | ---: | ---: | ---: |
| 1 | `electricity_price` | Precio electricidad (PPA / Merchant / Tarifa) | +63.412,05 € | +237.425,16 € | **174.013,11 €** |
| 2 | `annual_energy` | Producción energética anual (30 años) | +63.412,05 € | +237.425,16 € | **174.013,11 €** |
| 3 | `wacc` | Tasa de descuento WACC | +215.824,84 € | +99.429,97 € | **116.394,86 €** |
| 4 | `plant_capex` | CAPEX planta EPC e ingeniería | +188.027,33 € | +112.809,88 € | **75.217,45 €** |
| 5 | `opex` | OPEX operativo anual | +167.471,02 € | +133.366,20 € | **34.104,82 €** |
| 6 | `evacuation_capex` | CAPEX evacuación MT / acometida | +152.680,31 € | +148.156,91 € | **4.523,40 €** |

> **Nota didáctica sobre el empate bilineal exacto (`electricity_price` y `annual_energy`):** En ambos diagramas Tornado, las palancas `electricity_price` y `annual_energy` presentan exactamente la misma amplitud (`swing_eur`: `87.740,04 €` en PPA y `174.013,11 €` en Autoconsumo). Esto responde a una identidad algebraica exacta: los ingresos brutos anuales son el **producto bilineal** `Ingreso(y) = Energía(y) × Precio(y)`. Multiplicar aisladamente cualquiera de los dos factores por `0,80` (`-20 %`) o `1,20` (`+20 %`) produce exactamente la misma secuencia de ingresos, `IVPEE`, `EBITDA`, `BINs`, `IS` y `FCFF`. El orden en tabla preserva de forma determinista `electricity_price` antes de `annual_energy`.

* **Contraste estructural clave:** En venta a red (`PPA`), **`evacuation_capex`** es una de las mayores fuentes de impacto (`swing = 84.337,11 €`), casi al mismo nivel que el `CAPEX` completo de la planta. Al pasar a `AUTOCONSUMO_LOCAL`, `evacuation_capex` se desploma al último lugar (`4.523,40 €`) y el riesgo pasa a gobernarse por la tarifa evitada/producción y el `WACC`.

### 6.B. Simulación Probabilística de Monte Carlo (`N = 5.000` iteraciones deterministas, `seed = 42`)

Mientras Tornado mueve una variable cada vez, **Monte Carlo** simula simultáneamente **`5.000` futuros posibles** combinando: (1) incertidumbre energética real heredada de Fase 3 (`Normal`, `σ_30a = 4,27 %`), (2) volatilidad del precio eléctrico (`Normal`, `σ = 15,0 %`), (3) desviación asimétrica de `CAPEX` (`Triangular` `-10 % / 0 % / +20 %`, reflejando sobrecostes típicos de obra y línea MT) y (4) desviación de `OPEX` (`Triangular` `-10 % / 0 % / +15 %`).

![Distribución probabilística Monte Carlo del VAN](figures/04_montecarlo_van_distribucion.png)

| Métrica Monte Carlo (`B2_TRACKER`) | Media | Desv. Típica (`σ`) | `P10` (Pesimista) | `P50` (Mediana) | `P90` (Optimista) | Observaciones / Cobertura |
| :--- | ---: | ---: | ---: | ---: | ---: | :--- |
| **VAN — `PPA_10Y_MERCHANT_20Y`** | **-355.148,54 €** | 44.330,43 € | -412.139,60 € | **-354.194,83 €** | -299.738,73 € | **`P(VAN > 0) = 0,00 %`** · `P(TIR > WACC) = 0,00 %` |
| **LCOE post-imp. — `PPA_10Y_MERCHANT_20Y`** | 126,95 €/MWh | 7,96 €/MWh | 116,78 €/MWh | **126,46 €/MWh** | 137,42 €/MWh | Rango `[104,20, 157,65] €/MWh` |
| **TIR — `PPA_10Y_MERCHANT_20Y`** | **-5,44 %** | 2,82 % | -9,27 % | **-5,06 %** | -2,20 % | 4.676 / 5.000 válidas (324 excluidas) |
| **VAN — `AUTOCONSUMO_LOCAL`** | **+141.684,61 €** | 69.662,78 € | +52.586,58 € | **+140.532,85 €** | +231.365,19 € | **`P(VAN > 0) = 98,14 %`** · `P(TIR > WACC) = 98,14 %` |
| **LCOE post-imp. — `AUTOCONSUMO_LOCAL`** | 94,44 €/MWh | 6,21 €/MWh | 86,66 €/MWh | **94,39 €/MWh** | 102,37 €/MWh | Rango `[72,56, 123,05] €/MWh` |
| **TIR — `AUTOCONSUMO_LOCAL`** | **13,00 %** | 2,64 % | 9,64 % | **13,00 %** | 16,35 % | 5.000 / 5.000 válidas (0 excluidas) |

---

## 7. Matriz de Decisión Gate 4 (`Doble Veredicto` + Comparativa Sensibilidad Autoconsumo)

### A. Resumen del Doble Veredicto Gate 4

| Dimensión del Dictamen Gate 4 | Veredicto | Lectura Práctica |
| :--- | :---: | :--- |
| **Dictamen Heredado Fase 1 (`Gate 1` Regulatorio)** | 🔴 **NO_GO** | Bloqueo ambiental/forestal vinculante (**0,00 m²** libres legales). |
| **Dictamen Heredado Fase 2 (`Gate 2` Técnico / Global)** | 🟡 **CONDICIONADO** / 🔴 **NO_GO** | Recurso solar óptimo; escala reducida y evacuación MT larga condicionada. |
| **Dictamen Heredado Fase 3 (`Gate 3` Técnico / Global)** | 🟡 **CONDICIONADO** / 🔴 **NO_GO** | Producción `pvlib` horaria validada (`B2_TRACKER` recomendado técnicamente). |
| **Dictamen Económico-Financiero Fase 4 (Venta a Red `PPA` `P50`)** | 🔴 **NO_GO** | Evalúa los `5` criterios financieros sobre `B2_TRACKER` en `PPA_10Y_MERCHANT_20Y` (`VAN P50 = -338.182,51 €`, `P(VAN > 0) = 0,00 %`). |
| **Sensibilidad Informativa `AUTOCONSUMO_LOCAL` (`P50`, sin línea MT)** | 🟢 **GO** | Demuestra el salto radical al eliminar la línea MT de `3,00 km` (`VAN P50 = +150.418,61 €`, `P(VAN > 0) = 98,14 %`). |
| **Veredicto Global Consolidado (`Gate 4`)** | 🔴 **NO_GO** | Regla determinista `NO_GO > CONDICIONADO > GO` sobre bloqueo heredado + economía base. |

### B. Evaluación Detallada de los `5` Criterios Gate 4 — Caso Base Venta a Red (`B2_TRACKER` · `PPA_10Y_MERCHANT_20Y`)

| # | Criterio Económico-Financiero | Valor Medido | Umbral / Referencia | Veredicto | Justificación |
| :---: | :--- | :--- | :--- | :---: | :--- |
| 1 | **Rentabilidad VAN (P50 — PPA_10Y_MERCHANT_20Y)** | VAN P50: -338,182.51 € (-80.5 % de CAPEX_0) \| VAN P90: -350,175.63 € | GO: VAN > 0.00 € \| CONDICIONADO: [-15.0 %·CAPEX_0 (-62,993.33 €), 0.00 €] \| NO_GO: < -62,993.33 € | 🔴 **NO_GO** | El VAN P50 (-338,182.51 €, -80.53 % sobre CAPEX Año 0) cae muy por debajo del límite mínimo condicionado (-62,993.33 €, -15.0 % del CAPEX Año 0), destruyendo valor neto al WACC del 7.50 %. VAN P90 bancable: -350,175.63 € \| Referencia sensibilidad AUTOCONSUMO_LOCAL (P50): +150,418.61 €. |
| 2 | **TIR frente a WACC (7.50 %)** | TIR: -4.83 % vs. WACC: 7.50 % (spread: -12.33 p.p.) | GO: TIR >= 9.00 % (WACC + 1.5 p.p.) \| CONDICIONADO: [7.50 %, 9.00 %) \| NO_GO: sin TIR real o < 7.50 % | 🔴 **NO_GO** | La TIR del proyecto (-4.83 %) queda por debajo del WACC (7.50 %, spread -12.33 p.p.), insuficiente para remunerar el capital invertido. |
| 3 | **Competitividad LCOE (Post-Impuestos) frente a Precio de Referencia** | LCOE post-impuestos: 123.03 €/MWh vs. P_ref: 48.00 €/MWh (ratio: 2.56×) \| LCOE pre-impuestos: 119.50 €/MWh | GO: LCOE <= 1.00×P_ref (48.00 €/MWh) \| CONDICIONADO: (48.00, 60.00] €/MWh \| NO_GO: > 60.00 €/MWh o N/A | 🔴 **NO_GO** | El LCOE total post-impuestos (123.03 €/MWh) excede ampliamente el precio de referencia (48.00 €/MWh, ratio 2.56× > 1.25×), haciendo estructuralmente antieconómica la venta a ese precio. |
| 4 | **Recuperación de Inversión (Payback Descontado)** | Descontado: N/A (no recuperable en 30 años) \| Simple: N/A (no recuperable) | GO <= 15.0 años \| CONDICIONADO (15.0, 22.0] años \| NO_GO: > 22.0 años o no recuperable | 🔴 **NO_GO** | La inversión inicial (419,955.53 €) no se recupera en términos descontados al WACC del 7.50 % durante los 30 años de vida útil. |
| 5 | **Robustez al Riesgo (Monte Carlo P(VAN > 0))** | P(VAN > 0): 0.00 % \| P(TIR > WACC): 0.00 % (N=5000, seed=42) | GO >= 75.0 % \| CONDICIONADO [40.0 %, 75.0 %) \| NO_GO < 40.0 % | 🔴 **NO_GO** | Probabilidad de rentabilidad inaceptable: solo 0.00 % de las 5,000 iteraciones Monte Carlo obtienen VAN > 0 € (< 40.0 %; P50 VAN = -354,194.83 €, P90 VAN = -299,738.73 €). |

### C. Evaluación Comparativa de los Mismos `5` Criterios — Sensibilidad `AUTOCONSUMO_LOCAL` (`B2_TRACKER`, sin línea MT)

| # | Criterio Económico-Financiero | Valor Medido | Umbral / Referencia | Veredicto | Justificación |
| :---: | :--- | :--- | :--- | :---: | :--- |
| 1 | **Rentabilidad VAN (P50 — AUTOCONSUMO_LOCAL)** | VAN P50: +150,418.61 € (+67.7 % de CAPEX_0) \| VAN P90: +126,632.88 € | GO: VAN > 0.00 € \| CONDICIONADO: [-15.0 %·CAPEX_0 (-33,310.91 €), 0.00 €] \| NO_GO: < -33,310.91 € | 🟢 **GO** | El VAN P50 de B2_TRACKER (AUTOCONSUMO_LOCAL) es positivo (+150,418.61 €, +67.73 % sobre CAPEX Año 0), creando valor neto por encima del WACC. VAN P90 bancable: +126,632.88 €. |
| 2 | **TIR frente a WACC (7.50 %)** | TIR: 13.52 % vs. WACC: 7.50 % (spread: +6.02 p.p.) | GO: TIR >= 9.00 % (WACC + 1.5 p.p.) \| CONDICIONADO: [7.50 %, 9.00 %) \| NO_GO: sin TIR real o < 7.50 % | 🟢 **GO** | La TIR del proyecto (13.52 %) supera holgadamente el coste de capital (WACC 7.50 % + 1.5 p.p. = 9.00 %), ofreciendo un margen de rentabilidad de +6.02 p.p. |
| 3 | **Competitividad LCOE (Post-Impuestos) frente a Precio de Referencia** | LCOE post-impuestos: 92.51 €/MWh vs. P_ref: 103.00 €/MWh (ratio: 0.90×) \| LCOE pre-impuestos: 73.37 €/MWh | GO: LCOE <= 1.00×P_ref (103.00 €/MWh) \| CONDICIONADO: (103.00, 128.75] €/MWh \| NO_GO: > 128.75 €/MWh o N/A | 🟢 **GO** | El LCOE total post-impuestos (92.51 €/MWh) es igual o inferior al precio de referencia (103.00 €/MWh, ratio 0.90× <= 1.00×), confirmando competitividad económica neta de fiscalidad. |
| 4 | **Recuperación de Inversión (Payback Descontado)** | Descontado: 11.09 años \| Simple: 7.46 años | GO <= 15.0 años \| CONDICIONADO (15.0, 22.0] años \| NO_GO: > 22.0 años o no recuperable | 🟢 **GO** | El Payback descontado (11.09 años) es inferior o igual al umbral óptimo de 15.0 años (Payback simple: 7.46 años), garantizando recuperación ágil. |
| 5 | **Robustez al Riesgo (Monte Carlo P(VAN > 0))** | P(VAN > 0): 98.14 % \| P(TIR > WACC): 98.14 % (N=5000, seed=42) | GO >= 75.0 % \| CONDICIONADO [40.0 %, 75.0 %) \| NO_GO < 40.0 % | 🟢 **GO** | Alta robustez probabilística en 5,000 simulaciones deterministas (seed=42): 98.14 % de escenarios con VAN > 0 € (>= 75.0 %; P10 VAN = +52,586.58 €, P50 VAN = +140,532.85 €). |

> **Síntesis oficial Gate 4:** Veredicto Global Gate 4: NO_GO | Heredado Fase 1 (Gate 1): NO_GO (0.00 m² libres) | Heredado Fase 2 (Gate 2): técnico CONDICIONADO / global NO_GO | Heredado Fase 3 (Gate 3): técnico CONDICIONADO / global NO_GO | Dictamen Financiero Fase 4 (B2_TRACKER, PPA_10Y_MERCHANT_20Y P50): NO_GO (VAN = -338,182.51 €, P(VAN > 0) = 0.00 %) | Sensibilidad AUTOCONSUMO_LOCAL (B2_TRACKER, P50, sin línea MT de 3 km): GO (VAN = +150,418.61 €, P(VAN > 0) = 98.14 %). Criterios financieros base NO_GO (5): Rentabilidad VAN (P50 — PPA_10Y_MERCHANT_20Y), TIR frente a WACC (7.50 %), Competitividad LCOE (Post-Impuestos) frente a Precio de Referencia, Recuperación de Inversión (Payback Descontado), Robustez al Riesgo (Monte Carlo P(VAN > 0)). Criterios financieros base CONDICIONADO (0): Ninguno.

---

## 8. Conclusión Integral Final del Estudio de Viabilidad `FV_DANI` (Fases 0 a 4) y Vías Reales de Re-Enfoque

Con la finalización de la Fase 4 disponemos de una fotografía completa, cuantitativa y 100 % trazable desde el dato catastral hasta el flujo de caja probabilístico a 30 años:

| Fase | Objeto del Análisis | Hallazgos Clave Verificados | Dictamen Técnico/Sectorial | Veredicto Global |
| :---: | :--- | :--- | :---: | :---: |
| **Fase 0** | Bootstrap, Catastro INSPIRE/OVC y MDT05 IGN | Parcela catastral `12114A002001050000QP` verificada en **TORAS** (`CASTELLÓN`): `6.855,0 m²` (`0,6855 ha`, umbral mínimo `0,80 ha`), pendiente media `5,17 %`, orientación `SE`, acceso viario a `3,82 m`. | Superficie Útil: 🔴 `NO_GO` · Topografía y Pendiente: 🟢 `GO` · Acceso Viario y Logística de Obra: 🟢 `GO` | 🔴 **NO_GO** |
| **Fase 1** | Cribado Ambiental y Territorial (MITECO, ICV/GVA, Red Natura, SNCZI, Montes) | Solape del `100 %` con catalogación forestal (`IVM.Montes`), rodal arbolado `MFE25`/`MFE50` y sensibilidad MITECO máxima (`GRAY_INDEX = 0`). Superficie libre legal: **`0,00 m²`**. | 🔴 **NO_GO** | 🔴 **NO_GO** |
| **Fase 2** | Ingeniería Preliminar, Retranqueos `B2`, Recurso PVGIS y Evacuación MT | Envolvente neta `B2` (`3.496,78 m²`), layouts `203,00 kWp` fija / `211,12 kWp` seguidor, recurso solar óptimo y corredor de evacuación MT de `3.004,09 m` (`14` capas cruzadas). | 🟡 **CONDICIONADO** | 🔴 **NO_GO** |
| **Fase 3** | Simulación Horaria `8.760 h` (`pvlib`), Árbol de Pérdidas y `P50/P90` | Simulación horaria `8.760 h` con `pvlib 0.16.1` (`B1` descartado): `B2_TRACKER` alcanza `412,03 MWh/año` `P50` (`382,60 MWh/año` `P90`, `30` años: `11.587,26 MWh`, `σ_30a = 4,27 %`). | 🟡 **CONDICIONADO** | 🔴 **NO_GO** |
| **Fase 4** | Modelo Financiero `30` Años, Fiscalidad Española, Tornado y Monte Carlo | Venta a red (`PPA` `P50`): `VAN = -338.182,51 €`, `LCOE = 123,03 €/MWh`, `P(VAN > 0) = 0,00 %`. Sensibilidad `AUTOCONSUMO_LOCAL` (`P50`): `VAN = +150.418,61 €`, `TIR = 13,52 %`, `P(VAN > 0) = 98,14 %` (🟢 **GO**). | 🔴 **NO_GO** | 🔴 **NO_GO** |

### Lecciones de Ingeniería y Desarrollo Solar Aprendidas
1. **Un buen recurso solar no basta por sí solo:** El emplazamiento ofrece una radiación excelente y una planta fotovoltaica técnicamente sana (`PR` IEC 61724 de `84,44 %`–`84,95 %`), pero el **doble filtro regulatorio (suelo forestal) y económico (distancia a la red)** determina la viabilidad real del proyecto.
2. **La evacuación eléctrica manda en proyectos pequeños:** En una instalación de `~211 kWp`, tender `3,00 km` de línea MT + `CSM` (`195.224,79 €`) destruye la economía de venta a red (`VAN P90 = -350.175,63 €` en `PPA` y `VAN P50 = -347.144,77 €` en *Merchant*). El mismo equipo solar, ubicado junto a un consumo local en autoconsumo, se transforma en un activo muy rentable (`VAN P90 = +126.632,88 €`).
3. **El valor del enfoque *Stage-Gate* y *Zero-Hallucination*:** Detectar un **`NO_GO`** sólido en fase de gabinete —apoyado en datos oficiales verificados, simulación física `pvlib` y análisis probabilístico— ahorra decenas de miles de euros en proyectos visados, fianzas de acceso y trámites condenados al fracaso.

### Vías Reales de Re-Enfoque y Próximos Pasos Recomendados

1. Bloqueo ambiental/territorial heredado vinculante (Gate 1 = NO_GO, 0.00 m² libres por catalogación forestal IVM/MFE y sensibilidad MITECO): no acometer inversión en la parcela actual 12114A002001050000QP; reubicar en suelo rústico común sin catalogación forestal ni restricción ambiental.
2. Descartar la modalidad de venta a red aislada sobre esta escala (~211.1 kWp) con línea MT de 3,00 km: la evacuación representa 195,224.79 € (46.5 % del CAPEX Año 0), elevando el LCOE post-impuestos a 123.03 €/MWh frente al PPA de 48.00 €/MWh.
3. Explorar un proyecto equivalente (~211.1 kWp) en régimen de autoconsumo industrial o comunidad energética local junto a un punto de consumo cercano (sin línea MT de 3 km): en esa sensibilidad el VAN P50 pasa a +150,418.61 €, TIR = 13.52 % y P(VAN > 0) = 98.14 %.
4. Si se persigue generación para venta a red (PPA/Merchant), agrupar parcelas sin afección forestal hasta alcanzar escala >= 1–2 MWp a < 500–1.000 m de línea MT/subestación con capacidad de acceso verificada en i-DE.
5. Antes de cualquier decisión real de inversión (FID), sustituir los 40 supuestos de referencia de mercado (assumption_market_benchmark) por ofertas EPC/evacuación vinculantes, ordenanzas municipales reales de ICIO/IBI y curva horaria bancaria de precios eléctricos.

---

## 9. Control de Calidad SDD, Artefactos Generados y Manifiesto Criptográfico `SHA-256` (`17` artefactos)

* **Contrato consolidado Fase 4:** [`data/processed/phase4_summary.json`](../data/processed/phase4_summary.json)
* **Manifiesto criptográfico `SHA-256`:** [`data/processed/phase4_inputs_manifest.json`](../data/processed/phase4_inputs_manifest.json)
* **Muestras Monte Carlo (`N = 5.000`):** [`data/processed/phase4_montecarlo_samples.csv`](../data/processed/phase4_montecarlo_samples.csv)
* **Figuras analíticas de alta resolución (`matplotlib` backend `Agg`):**
  1. [`figures/04_desglose_capex_lcoe_b2.png`](figures/04_desglose_capex_lcoe_b2.png) — Desglose `CAPEX` Año 0 (impacto línea MT) y comparativa `LCOE` pre/post-impuestos.
  2. [`figures/04_flujos_caja_acumulados_30a.png`](figures/04_flujos_caja_acumulados_30a.png) — Flujos de caja acumulados descontados (`P50`/`P90`) y `FCFF` anual a `30` años.
  3. [`figures/04_sensibilidad_tornado_van.png`](figures/04_sensibilidad_tornado_van.png) — Análisis de sensibilidad Tornado (`±20 %`) sobre `VAN` (`PPA` vs. Autoconsumo).
  4. [`figures/04_montecarlo_van_distribucion.png`](figures/04_montecarlo_van_distribucion.png) — Distribución probabilística Monte Carlo del `VAN` (`PPA` vs. Autoconsumo).

### Manifiesto de Integridad Criptográfica (`SHA-256`)

| Clave | Rol | Ruta del Archivo | Tamaño | Huella `SHA-256` (prefijo) |
| :--- | :--- | :--- | ---: | :--- |
| `phase0_summary` | `INPUT_PHASE0_PROCESSED` | `data/processed/phase0_summary.json` | 6.238 B | `51a802b1d814df84...` |
| `phase2_summary` | `INPUT_PHASE2_PROCESSED` | `data/processed/phase2_summary.json` | 76.775 B | `6f89c913f38ba311...` |
| `phase3_summary` | `INPUT_PHASE3_PROCESSED` | `data/processed/phase3_summary.json` | 66.278 B | `42f82a37297a9d85...` |
| `project_params_yaml` | `INPUT_CONFIG` | `config/project_params.yaml` | 5.736 B | `03707e7127cb1cf8...` |
| `phase4_cashflows_b2_fixed_ppa_p50` | `OUTPUT_CASHFLOW_CSV` | `data/processed/phase4_cashflows_b2_fixed_ppa_p50.csv` | 12.058 B | `130f30e6f29a1d37...` |
| `phase4_cashflows_b2_fixed_ppa_p90` | `OUTPUT_CASHFLOW_CSV` | `data/processed/phase4_cashflows_b2_fixed_ppa_p90.csv` | 12.047 B | `23de9ee011524b9d...` |
| `phase4_cashflows_b2_fixed_merchant_p50` | `OUTPUT_CASHFLOW_CSV` | `data/processed/phase4_cashflows_b2_fixed_merchant_p50.csv` | 12.170 B | `aec45062f948a9bb...` |
| `phase4_cashflows_b2_fixed_merchant_p90` | `OUTPUT_CASHFLOW_CSV` | `data/processed/phase4_cashflows_b2_fixed_merchant_p90.csv` | 12.135 B | `bccd3a42bf122a5d...` |
| `phase4_cashflows_b2_fixed_autoconsumo_p50` | `OUTPUT_CASHFLOW_CSV` | `data/processed/phase4_cashflows_b2_fixed_autoconsumo_p50.csv` | 12.671 B | `6d5efb98a1f8f796...` |
| `phase4_cashflows_b2_fixed_autoconsumo_p90` | `OUTPUT_CASHFLOW_CSV` | `data/processed/phase4_cashflows_b2_fixed_autoconsumo_p90.csv` | 12.657 B | `68958bc0f47e1793...` |
| `phase4_cashflows_b2_tracker_ppa_p50` | `OUTPUT_CASHFLOW_CSV` | `data/processed/phase4_cashflows_b2_tracker_ppa_p50.csv` | 11.953 B | `520a858c2b238184...` |
| `phase4_cashflows_b2_tracker_ppa_p90` | `OUTPUT_CASHFLOW_CSV` | `data/processed/phase4_cashflows_b2_tracker_ppa_p90.csv` | 11.959 B | `abd3a293e15ed1c3...` |
| `phase4_cashflows_b2_tracker_merchant_p50` | `OUTPUT_CASHFLOW_CSV` | `data/processed/phase4_cashflows_b2_tracker_merchant_p50.csv` | 12.069 B | `eca1f015e438c293...` |
| `phase4_cashflows_b2_tracker_merchant_p90` | `OUTPUT_CASHFLOW_CSV` | `data/processed/phase4_cashflows_b2_tracker_merchant_p90.csv` | 12.092 B | `3aaf30481484e43f...` |
| `phase4_cashflows_b2_tracker_autoconsumo_p50` | `OUTPUT_CASHFLOW_CSV` | `data/processed/phase4_cashflows_b2_tracker_autoconsumo_p50.csv` | 12.770 B | `95776a4c6af3f1db...` |
| `phase4_cashflows_b2_tracker_autoconsumo_p90` | `OUTPUT_CASHFLOW_CSV` | `data/processed/phase4_cashflows_b2_tracker_autoconsumo_p90.csv` | 12.762 B | `30b72315bf3fbe02...` |
| `phase4_montecarlo_samples` | `OUTPUT_MONTECARLO_CSV` | `data/processed/phase4_montecarlo_samples.csv` | 586.247 B | `8e7c8140e5b989c1...` |
