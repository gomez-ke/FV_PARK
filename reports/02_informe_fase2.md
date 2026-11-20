# Informe Didáctico — Fase 2: Retranqueos, Layout, Recurso Solar (PVGIS) y Evacuación Eléctrica (Gate 2)

**Proyecto:** Estudio de Viabilidad Solar Fotovoltaica (`FV_DANI`)  
**Referencia Catastral analizada:** `12114A002001050000QP`  
**Ubicación verificada:** **TORAS** (INE `12114`), **CASTELLÓN**, **Comunitat Valenciana**  
**Especificación SDD:** `SPEC-02-red-recurso-layout` (`RF-020` a `RF-025`)  
**Sistema métrico oficial:** `EPSG:25830` (visualización web en `EPSG:4326` sin cálculos métricos)  
**Fuentes de datos verificadas:** [`phase2_summary.json`](../data/processed/phase2_summary.json) | [`manifest_phase2.json`](../data/raw/phase2/manifest_phase2.json) | [`02_red_recurso_layout.html`](maps/02_red_recurso_layout.html)

---

## 1. Continuidad desde Fase 1: ¿Por qué seguimos si el Gate 1 fue `NO_GO`?

En la **Fase 1** (`SPEC-01-urban-ambiental`), el dictamen regulatorio del **Gate 1** fue 🔴 **`NO_GO`** con **0,00 m² libres** debido al solape completo de la parcela con catalogación forestal (`ms:IVM.Montes` al 100 % y subparcela `b` `PINAR MADERABLE`), además de la sensibilidad ambiental MITECO máxima (`GRAY_INDEX = 0`, `ind_15_cam_sant`).

En desarrollo solar profesional es fundamental **no mezclar** dos preguntas distintas:
1. **¿Permite la regulación actual construir en esta parcela hoy?** → Respuesta heredada de Fase 1: 🔴 **`NO_GO`**.
2. **Desde el punto de vista de la ingeniería pura (espacio tras retranqueos, radiación solar y proximidad a red), ¿cómo se diseñaría la planta y qué dictamen técnico obtendría?** → Respuesta propia de Fase 2: 🟡 **`CONDICIONADO`**.

> **Nota metodológica de Fase 2:** El dictamen regulatorio vinculante de Fase 1 (Gate 1) permanece en NO_GO con 0.00 m² libres por catalogación forestal (IVM.Montes 100 % y subparcela 'b' PINAR MADERABLE) y sensibilidad ambiental MITECO máxima (GRAY_INDEX=0). Por instrucción expresa del estudio técnico-didáctico se calculan en EPSG:25830 los escenarios físicos B1 (retranqueo a linderos 5.0 m + viario 10.0 m sobre 12114A00209019 y Carretera de la Estación) y B2 (descuento adicional de la mancha forestal MFE25 ∪ MFE50).

---

## 2. Retranqueos Físicos y Superficie Edificable Neta (`Escenarios B1 y B2` en `EPSG:25830`)

### ¿Qué son los retranqueos y por qué reducen la superficie útil?
Aunque dispongamos de una finca rústica completa, nunca se pueden clavar paneles justo encima de la valla ni pegados al arcén de una carretera. Un **retranqueo** (*setback*) es una franja de seguridad perimetral obligatoria para:
* Permitir el **paso de vehículos de mantenimiento y bomberos** alrededor de los seguidores o mesas.
* Evitar **sombras de vallado** y cumplir las distancias mínimas a propiedades colindantes (**`5,0 m` a linderos**).
* Respetar las zonas de servidumbre y seguridad de carreteras públicas (**`10,0 m` al dominio público viario** colindante).

Además, para evitar el error de **doble conteo** en las esquinas donde se cruzan la banda perimetral de 5,0 m y la banda viaria de 10,0 m, el cálculo geométrico en `EPSG:25830` resta primero el retranqueo a linderos y después únicamente la fracción adicional neta del retranqueo viario.

| Escenario (`EPSG:25830`) | Superficie Bruta | Exclusión Linderos (5,0 m) | Exclusión Viaria Adic. (10,0 m) | Exclusión Forestal `MFE` | Superficie Neta Resultante |
| :--- | ---: | ---: | ---: | ---: | :--- |
| **Escenario B1** (Solo retranqueos físicos) | 6.854,64 m² | -2.569,38 m² | -125,49 m² | 0,00 m² | **4.159,77 m²** (0,4160 ha · 60,69 %) |
| **Escenario B2** (`B1` menos mancha `MFE25 ∪ MFE50`) | 6.854,64 m² | -2.569,38 m² | -125,49 m² | -662,99 m² | **3.496,78 m²** (0,3497 ha · 51,01 %) |

* **Mancha forestal `MFE` dentro de la parcela bruta:** `MFE25` (**1.391,79 m²**) y `MFE50` (**1.394,32 m²**), formando una unión sin solapes de **1.458,55 m²**. Al restarla sobre `B1`, descuenta **662,99 m²** netos adicionales (la parte restante ya quedaba dentro de las franjas de retranqueo).
* **Construcción agraria catastral (`20,0 m²`):** Catastro OVC DNPRC declara una construcción agraria de 20.0 m² (uso AGRARIO / INDUSTRIA NO FABRIL, año 1999). Sin embargo, el servicio WFS INSPIRE cp:CadastralParcel del Catastro únicamente entrega el contorno exterior de la parcela sin huella vectorial independiente de edificación, por lo que bajo política Zero-Hallucination no se resta una geometría inventada de B1/B2 y su implantación exacta deberá replantearse en levantamiento topográfico.

---

## 3. Dimensionamiento Geométrico y Comparativa de Layout (`Fija Sur 2V` vs. `Seguidor 1 Eje N-S 1V`)

### Conceptos clave de diseño fotovoltaico en planta
1. **Peor día de sombreado (`21 de diciembre (solsticio de invierno)`, `9:00–15:00` hora solar):** El **21 de diciembre** el Sol alcanza su altura más baja del año. A la latitud real de la parcela (**39,945692°**), la elevación solar cae hasta **14,00°** a las 09:00/15:00 h (y **26,61°** al mediodía solar).
2. ***Pitch* entre filas:** Es la distancia centro a centro entre dos filas consecutivas de paneles. Si las mesas tienen una cuerda inclinada de **4,576 m** a **28,0°**, el *pitch* mínimo teórico para que la fila delantera no arroje sombra sobre la trasera el 21 de diciembre es **10,45 m** (equivalente a un `max_gcr_no_shading = 0,4380`). En diseño aplicamos **10,45 m**.
3. **GCR (*Ground Coverage Ratio*):** Es la relación entre la superficie de módulos (cuerda) y la superficie total ocupada entre filas (`table_chord_m / pitch_m`).
   * En **Estructura Fija `2V`**, el GCR es **0,4379** (más compacto en dirección N-S, pero requiere 10,45 m de *pitch* para evitar sombras de invierno).
   * En **Seguidor Solar 1 Eje N-S `1V`**, el eje va horizontal (`0,0°`) orientado Norte-Sur y los módulos giran Este-Oeste hasta **±55°**, con un GCR nominal de **0,3800** (*pitch* **5,99 m**).
4. ***Backtracking*:** Al amanecer y al atardecer, si dos filas paralelas de seguidores siguieran apuntando al Sol con ángulo muy inclinado, se harían sombra entre ellas. El algoritmo de ***backtracking*** empieza a aplanar gradualmente los seguidores en cuanto el ángulo solar transversal supera el **ángulo crítico $\arccos(\text{GCR}) = 67,67°$**, eliminando el sombreado directo entre filas.
5. **Strings, reserva de Centro de Transformación (`CT`) y Ratio `DC/AC`:**
   * Los paneles de **Utility 580 Wp (144 half-cell, 2.278 x 1.134 m)** se conectan en serie formando **cadenas (*strings*) completas de 14 módulos**.
   * Antes de colocar mesas se reserva dentro del polígono neto la losa del **Centro de Transformación / inversores (`6,0 × 4,0 m = 24,00 m²`)** lo más cerca posible del acceso viario (`Carretera de la Estación`).
   * El **Ratio `DC/AC` (`1,20`)** expresa cuántos vatios pico de paneles (`kWp` en corriente continua) se instalan por cada vatio nominal del inversor (`kWac` en corriente alterna). Sobredimensionar un 20 % el campo DC aprovecha mejor las horas de radiación media sin encarecer innecesariamente los inversores.

| Layout ID | Env. | Tecnología | Inclinación / Giro | *Pitch* | GCR | Áng. Crítico *Backtracking* | Mesas | Módulos (Strings) | Potencia Pico / AC | DC/AC | Huella Planta | Área Útil tras CT | Densidad (MWp/ha) |
| :--- | :---: | :--- | :---: | ---: | ---: | :---: | ---: | :---: | :--- | ---: | ---: | ---: | ---: |
| **B1_FIXED** | B1 | Fija Sur (`2V`) | 28,0° | 10,45 m | 0,4379 | — | 31 | 434 (31×14) | **251,72 kWp** (0,2098 MWac) | 1,20 | 1.009,28 m² | 4.135,77 m² | 0,6086 |
| **B1_TRACKER** | B1 | Seguidor 1 Eje N-S (`1V`) | 0,0° (máx. 55°) | 5,99 m | 0,3800 | 67,67° | 31 | 434 (31×14) | **251,72 kWp** (0,2098 MWac) | 1,20 | 1.139,49 m² | 4.135,77 m² | 0,6086 |
| **B2_FIXED** | B2 | Fija Sur (`2V`) | 28,0° | 10,45 m | 0,4379 | — | 25 | 350 (25×14) | **203,00 kWp** (0,1692 MWac) | 1,20 | 813,93 m² | 3.472,78 m² | 0,5845 |
| **B2_TRACKER** ⭐ | B2 | Seguidor 1 Eje N-S (`1V`) | 0,0° (máx. 55°) | 5,99 m | 0,3800 | 67,67° | 26 | 364 (26×14) | **211,12 kWp** (0,1759 MWac) | 1,20 | 955,70 m² | 3.472,78 m² | 0,6079 |

* **Validación geométrica (`within`):** Todas las mesas generadas cumplen estrictamente `within(usable_envelope)` en `EPSG:25830` sin invadir retranqueos, mancha MFE en `B2` ni la huella del Centro de Transformación.
* **Selección técnica recomendada:** Se recomienda B2_TRACKER (211.12 kWp / 26 mesas / 364 módulos): prioriza la envolvente B2 respetuosa con la mancha forestal MFE y maximiza la potencia pico instalable dentro de B2.

---

## 4. Recurso Solar Oficial (`PVGIS v5.3` JRC), Incerteza Interanual y `TMY 8.760 h`

### ¿Qué significan `GHI`, `DNI` y `GII`?
* **`GHI` (*Global Horizontal Irradiance*):** Energía solar total que llega por metro cuadrado sobre una superficie plana horizontal (útil para comparar climas entre regiones).
* **`DNI` (*Direct Normal Irradiance*):** Energía del haz solar directo que llega perpendicular al disco solar (crucial para seguidores a 1 eje y zonas de cielo despejado).
* **`GII` (*Global In-plane Irradiance*, `H(i)_y`):** Irradiación real que incide **sobre el plano inclinado de nuestros paneles** tras considerar inclinación, orientación y sombras del horizonte topográfico.

> **Convención de azimut PVGIS vs. brújula:** En ingeniería de layout usamos el rumbo brújula (`180° = Sur`), mientras que la API europea **PVGIS** define `aspect = 0°` como **Sur** (`-90° = Este`, `+90° = Oeste`). Para seguidores horizontales `inclined_axis`, PVGIS devuelve azimut `"-"` (`None`).

### A. Comparativa de Producción Específica `PVcalc` (`PVGIS-SARAH3`, horizonte DEM activado, pérdidas sistema `14 %`)
La altitud registrada por PVGIS en la celda DEM es **915,0 m** (coherente con los 917,02 m del MDT05 IGN), con un perfil de horizonte 360° (`printhorizon`) de **49 puntos** (obstrucción máxima **5,0°**, media **2,33°**).

| Configuración PVGIS | Inclinación | Azimut PVGIS | Producción Específica (`E_y`) | Irradiación Plano (`H(i)_y`) | Desv. Est. (`SD_y`) | Pérd. AOI | Pérd. Espectral | Pérd. Temp/Irrad | Pérd. Totales |
| :--- | ---: | :---: | ---: | ---: | :---: | ---: | ---: | ---: | ---: |
| **Fija Óptima PVGIS** (`fixed_optimal`) | 38,0° | -4,0° (PVGIS) | **1.603,26 kWh/kWp** | 2.049,77 kWh/m² | ±58,00 kWh/kWp | -2,62 % | 0,65 % | -7,21 % | **-21,78 %** |
| **Fija Diseño** (`fixed_design`) | 28,0° | 0,0° (PVGIS) | **1.582,93 kWh/kWp** | 2.026,72 kWh/m² | ±55,36 kWh/kWp | -2,73 % | 0,62 % | -7,20 % | **-21,90 %** |
| **Seguidor 1 Eje Horiz.** (`tracker_1axis`) | 0,0° | Eje N-S (`-` en PVGIS) | **1.919,42 kWh/kWp** | 2.429,15 kWh/m² | ±68,90 kWh/kWp | -1,71 % | 0,53 % | -7,02 % | **-20,98 %** |

* **Ganancia del seguidor 1 eje frente a fija `28°`:** El seguidor genera **1.919,42 kWh/kWp/año** frente a **1.582,93 kWh/kWp/año** en fija de diseño (**+21,26 %** por unidad de potencia instalada).

### B. Distribución Mensual (`12` meses — Fija Diseño vs. Seguidor 1 Eje)

| Mes | Fija Diseño `H(i)_m` (kWh/m²) | Fija Diseño `E_m` (kWh/kWp) | Seguidor `H(i)_m` (kWh/m²) | Seguidor `E_m` (kWh/kWp) |
| :--- | ---: | ---: | ---: | ---: |
| Enero (01) | 132,52 | **110,44** | 125,35 | **106,06** |
| Febrero (02) | 135,80 | **111,55** | 141,05 | **118,10** |
| Marzo (03) | 167,10 | **134,26** | 191,84 | **157,25** |
| Abril (04) | 174,88 | **137,41** | 219,87 | **175,75** |
| Mayo (05) | 198,73 | **152,99** | 268,00 | **209,53** |
| Junio (06) | 208,92 | **156,71** | 290,04 | **220,81** |
| Julio (07) | 225,36 | **166,59** | 311,52 | **233,62** |
| Agosto (08) | 208,14 | **155,39** | 274,20 | **208,06** |
| Septiembre (09) | 171,24 | **130,83** | 204,45 | **159,23** |
| Octubre (10) | 154,48 | **121,40** | 166,05 | **133,16** |
| Noviembre (11) | 126,07 | **102,99** | 123,21 | **102,45** |
| Diciembre (12) | 123,48 | **102,37** | 113,56 | **95,40** |

### C. Serie Multianual `MRcalc` (`2005–2023`) e Incerteza Interanual para `P50 / P90`
Un único año puede ser excepcionalmente soleado o nublado. Para financiar una planta solar (*bankability*) analizamos la serie histórica de **19 años** en PVGIS `MRcalc` calculando la **desviación estándar interanual** ($\sigma$ en `kWh/m²` y `%`), que en la Fase 3 permitirá calcular la producción mediana **`P50`** y conservadora **`P75 / P90`**:

| Variable Solar | Periodo | Media Anual | Desv. Est. (`ddof=1`) | Incerteza Interanual ($\sigma$ %) | Mínimo Anual | Máximo Anual |
| :--- | :---: | ---: | ---: | ---: | ---: | ---: |
| **GHI** (Irradiación Horizontal Global) | 2005–2023 (19 años) | **1.723,67 kWh/m²** | ±51,62 kWh/m² | **2,99 %** | 1.634,47 | 1.822,44 |
| **GII_opt** (Irradiación en Plano Óptimo) | 2005–2023 (19 años) | **2.047,74 kWh/m²** | ±75,40 kWh/m² | **3,68 %** | 1.941,76 | 2.185,09 |
| **GII_design** (Irradiación en Plano Diseño (28°)) | 2005–2023 (19 años) | **2.026,72 kWh/m²** | ±71,81 kWh/m² | **3,54 %** | 1.921,09 | 2.159,52 |
| **DNI** (Irradiación Directa Normal) | 2005–2023 (19 años) | **2.026,61 kWh/m²** | ±107,81 kWh/m² | **5,32 %** | 1.855,93 | 2.240,99 |

* **Año Meteorológico Típico (`TMY`):** Descargado y validado con exactamente **8.760 horas** en [`data/raw/phase2/pvgis/pvgis_tmy_8760h.json`](../data/raw/phase2/pvgis/pvgis_tmy_8760h.json) listo para la simulación horaria `pvlib` en la Fase 3.

### D. Balance Energético Preliminar (`Layout × PVGIS`)

| Layout ID | Potencia DC | Potencia AC | Prod. Específica | Energía Anual Preliminar (`P50`) | Factor de Capacidad (DC) | Incerteza $\sigma$ |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| **B1_FIXED** | 251,72 kWp | 209,77 kWac | 1.582,93 kWh/kWp | **398,46 MWh/año** | 18,07 % | ±3,54 % |
| **B1_TRACKER** | 251,72 kWp | 209,77 kWac | 1.919,42 kWh/kWp | **483,16 MWh/año** | 21,91 % | ±3,68 % |
| **B2_FIXED** | 203,00 kWp | 169,17 kWac | 1.582,93 kWh/kWp | **321,33 MWh/año** | 18,07 % | ±3,54 % |
| **B2_TRACKER** | 211,12 kWp | 175,93 kWac | 1.919,42 kWh/kWp | **405,23 MWh/año** | 21,91 % | ±3,68 % |

---

## 5. Red Eléctrica (`OSM` + `GVA 2601_Fotovoltaicas`), Capacidad y Evacuación

### Red de Distribución (`i-DE`) vs. Red de Transporte (`REE`) y Regulación (`RD 1183/2020`)
En España, el sistema eléctrico se divide en dos niveles principales:
* **Red de Distribución (`i-DE Redes Eléctricas Inteligentes (Iberdrola Distribución)` en Castellón):** Opera líneas de **Media Tensión (`~20–30 kV`)** y subestaciones de reparto. Es el punto lógico de conexión para plantas pequeñas y medianas como la nuestra (**0,1759 MWac**), usando un Centro de Transformación que eleva de baja tensión (~`800 V`) a `20 kV`.
* **Red de Transporte (`Red Eléctrica de España (REE)`):** Opera las grandes autopistas eléctricas de **Alta Tensión (`>= 220 kV`, p. ej. `400 kV`)**. Construir una subestación elevadora de `220 kV` para una planta menor de `1 MW` es económicamente inviable, por lo que la referencia AT se analiza únicamente como contexto territorial.

### A. Inventario de Infraestructura Eléctrica Próxima (`OSM` en 15 km + `GVA 2601` en 20 km)
En OpenStreetMap (`<= 15 km`) se inventariaron **5 subestaciones**, **3 líneas de Alta Tensión** y **40 líneas/cables de Media Tensión**:

| Elemento más próximo | Fuente | Nombre / Identificador | Categoría / Etiqueta | Tensión / Potencia | Distancia Mínima (`EPSG:25830`) |
| :--- | :---: | :--- | :---: | :---: | ---: |
| **Línea Media Tensión (OSM)** | OSM | Sin nombre | `power=minor_line` | N/D / N/D | **3.004,09 m** |
| **Subestación (OSM)** | OSM | Subestación El Campo | `power=substation` | 220 kV / N/D | **4.708,86 m** |
| **Línea Alta Tensión (OSM)** | OSM | Sin nombre | `power=line` | 220 kV / N/D | **4.758,76 m** |
| **Línea Evacuación (GVA 2601)** | GVA_2601 | VALENTIA EDETANOTUM FV3 | `Tramitacion` | 30 kV / N/D | **10.219,02 m** |
| **Subestación (GVA 2601)** | GVA_2601 | SET MUELA | `Tramitacion` | N/D / N/D | **12.706,07 m** |

### B. Competencia y Expedientes Fotovoltaicos (`GVA 2601_Fotovoltaicas`, radio `20 km`)
La consulta al WFS oficial de la Generalitat Valenciana permite conocer si otros promotores ya explotan plantas o tramitan expedientes que puedan saturar la capacidad de evacuación comarcal:

| Estado Administrativo (`GVA 2601_Fotovoltaicas`) | Entidades Detectadas (`<= 20 km`) |
| :--- | ---: |
| `Tramitacion` | 12 |
| `LocalizacionExpedientes` | 6 |
| `Desestimadas` | 2 |
| `Explotacion` | 2 |

| Expediente / Planta PV Cercana | Estado | Potencia Declarada | Distancia (`EPSG:25830`) |
| :--- | :---: | ---: | ---: |
| PARQUE SOLAR LA LAGUNA | `LocalizacionExpedientes` | N/D | **3.345,22 m** |
| PARQUE SOLAR LA LAGUNA | `Desestimadas` | 16,000 MW | **3.445,22 m** |
| PFV Viver | `LocalizacionExpedientes` | N/D | **3.979,45 m** |
| PFV Viver | `Explotacion` | 1,000 MW | **4.078,96 m** |
| PFV MARBRUMAU | `LocalizacionExpedientes` | N/D | **5.300,24 m** |
| PFV MARBRUMAU | `Desestimadas` | 47,500 MW | **5.399,92 m** |
| VALENTIA EDETANOTUM FV3 | `LocalizacionExpedientes` | N/D | **10.119,05 m** |
| VALENTIA EDETANOTUM FV3 | `Tramitacion` | N/D | **12.022,94 m** |
| VALENTIA EDETANOTUM FV3 | `Tramitacion` | 200,000 MW | **12.083,86 m** |
| PFV ALTURA III | `LocalizacionExpedientes` | N/D | **14.952,44 m** |
| PFV ALTURA III | `Tramitacion` | N/D | **15.036,02 m** |
| PF ALTURA III | `Tramitacion` | 0,990 MW | **15.052,06 m** |
| PFV Alcublas | `LocalizacionExpedientes` | N/D | **15.381,64 m** |
| PFV Alcublas | `Explotacion` | 2,076 MW | **15.481,37 m** |

### C. Capacidad de Acceso en Nudo (*Política Zero-Hallucination*)
* **Estado actual:** **`CONSULTA_PORTAL_REQUERIDA`**
* **Capacidad disponible verificada (`available_capacity_mw`):** **`None` (desconocida sin acceso oficial al portal)**
* **Justificación regulatoria (`RD 1183/2020` y `Circular 1/2021 CNMC`):** Sin fichero oficial local de capacidad en data/raw/phase2/capacity/. Política Zero-Hallucination: available_capacity_mw=None. Requiere consulta en portal oficial de i-DE Redes Eléctricas Inteligentes (distribución MT) o Red Eléctrica de España - REE (transporte AT) conforme al RD 1183/2020 y la Circular 1/2021 de la CNMC.

### D. Corredores Preliminares de Evacuación y Cruzamientos Territoriales

#### Opción A — Conexión en Media Tensión (`MT_DISTRIBUTION`)
* **Destino de entronque:** Línea MT OSM way/362296924 (Media Tensión (tensión OSM no etiquetada))
* **Longitud rectilínea preliminar (`EPSG:25830`):** **3.004,09 m** (banda de servidumbre ±5,0 m → **30.119,29 m²**)
* **Alcance 2.000 m de Fase 1:** **Sí** — El corredor (3.004,09 m) **supera el radio cartográfico de 2.000 m** descargado en Fase 1 (`exceeds_phase1_2km_buffer = True`). Bajo política *Zero-Hallucination*, los cruzamientos exactos están verificados en los primeros 2.000 m y el tramo restante exige ampliar el inventario territorial.
* **Alertas territoriales críticas:** Cañada de Benabal: **No** | Red Natura 2000: **No** | Forestal (`IVM/MFE`): **Sí**
* **Capas de Fase 1 intersectadas (14):** `Montes Públicos y Catalogados`, `Mapa Forestal de España MFE25 (Usos Forestales)`, `ms:Planeamiento.Clasificacion`, `ms:Planeamiento.Zonificacion`, `ms:IVM.Montes`, `ms:IVR.Montes`, `forestal/MapServer/25 (Montes Conselleria)`, `forestal/MapServer/41 (MFE50 Forestal)`, `ordenacion_territorial/MapServer/3 (Red de Cauces PATRICOVA)`, `ms:IVM.PaisajePol`, `Vial (track)`, `Vial: Camino de Monleón (unclassified)`, `Vial: Pista Aguamala (track)`, `Vial: grade3 (track)`
* **Permisos y autorizaciones de cruzamiento requeridos:**
  1. Autorización forestal / ocupación de monte (Ley 3/1993 Forestal CV / PATFOR)
  2. Compatibilidad urbanística en Suelo No Urbanizable Protegido (LOTUP / Ayuntamiento)
  3. Autorización de cruzamiento de cauces / compatibilidad PATRICOVA
  4. Informe de integración paisajística / patrimonio o conectividad territorial
  5. Autorización de cruzamiento de carretera / dominio público viario (titular de la vía)
  6. Ampliación de inventario ambiental/territorial más allá del radio de 2.000 m de Fase 1 (Zero-Hallucination)

#### Opción B — Conexión en Subestación AT (`AT_SUBSTATION`)
* **Destino de entronque:** Subestación OSM Subestación El Campo (220 kV)
* **Longitud rectilínea preliminar (`EPSG:25830`):** **4.708,86 m** (banda de servidumbre ±5,0 m → **47.166,99 m²**)
* **Alcance 2.000 m de Fase 1:** **Sí** — El corredor (4.708,86 m) **supera el radio cartográfico de 2.000 m** descargado en Fase 1 (`exceeds_phase1_2km_buffer = True`). Bajo política *Zero-Hallucination*, los cruzamientos exactos están verificados en los primeros 2.000 m y el tramo restante exige ampliar el inventario territorial.
* **Alertas territoriales críticas:** Cañada de Benabal: **Sí** | Red Natura 2000: **Sí** | Forestal (`IVM/MFE`): **Sí**
* **Capas de Fase 1 intersectadas (18):** `Vía Pecuaria: Colada de Monleon`, `Cañada de Benabal`, `Indicador Exclusión Fotovoltaica MITECO`, `Red Natura 2000 (LIC/ZEC/ZEPA)`, `Montes Públicos y Catalogados`, `Mapa Forestal de España MFE25 (Usos Forestales)`, `Red General de Vías Pecuarias (IEPNB)`, `Vías Pecuarias Comunitat Valenciana (ICV MapServer/9)`, `ms:Planeamiento.Clasificacion`, `ms:Planeamiento.Zonificacion`, `ms:IVM.Montes`, `ms:IVR.Montes`, `forestal/MapServer/25 (Montes Conselleria)`, `forestal/MapServer/41 (MFE50 Forestal)`, `ms:IVM.RN2000`, `Vial: Cañada de Benabal (track)`, `Vial: Vía Verde Ojos Negros (path)`, `Vial: grade3 (track)`
* **Permisos y autorizaciones de cruzamiento requeridos:**
  1. Autorización de cruzamiento de Vía Pecuaria (Ley 3/2014 CV)
  2. Autorización de ocupación/cruzamiento de Vía Pecuaria (Cañada de Benabal, Ley 3/2014 CV)
  3. Evaluación ambiental / compatibilidad con espacio o indicador MITECO
  4. Evaluación de repercusiones sobre Red Natura 2000 (Art. 46 Ley 42/2007)
  5. Autorización forestal / ocupación de monte (Ley 3/1993 Forestal CV / PATFOR)
  6. Compatibilidad urbanística en Suelo No Urbanizable Protegido (LOTUP / Ayuntamiento)
  7. Autorización de cruzamiento de carretera / dominio público viario (titular de la vía)
  8. Ampliación de inventario ambiental/territorial más allá del radio de 2.000 m de Fase 1 (Zero-Hallucination)


---

## 6. Matriz Final Gate 2 (`Doble Veredicto: Heredado Fase 1 vs. Técnico Fase 2`)

| Dimensión del Dictamen Gate 2 | Veredicto | Lectura Práctica |
| :--- | :---: | :--- |
| **Dictamen Heredado de Fase 1 (`Gate 1`)** | 🔴 **NO_GO** | Mantiene el bloqueo territorial vigente (**0,00 m²** libres en Fase 1). |
| **Dictamen Técnico Propio de Fase 2** | 🟡 **CONDICIONADO** | Evalúa exclusivamente ingeniería: suelo tras retranqueos, PVGIS, red, corredor y capacidad. |
| **Veredicto Global Consolidado (`Gate 2`)** | 🔴 **NO_GO** | Combina el bloqueo de Fase 1 con el dictamen técnico de Fase 2. |

| Criterio Técnico Gate 2 | Valor Medido (`EPSG:25830`) | Umbral / Referencia | Veredicto | Justificación Técnica |
| :--- | :--- | :--- | :---: | :--- |
| 1. **Capacidad de Implantación tras Retranqueos (B1/B2)** | Máx.: 251.72 kWp (B1_FIXED) · Recomendado (B2_TRACKER): 211.12 kWp (0.1759 MWac) | GO >= 500 kWp · CONDICIONADO (0, 500) kWp · NO_GO <= 0 kWp | 🟡 **CONDICIONADO** | La potencia máxima encajada tras retranqueos es 251.72 kWp (B1_FIXED) y la opción recomendada (B2_TRACKER) alcanza 211.12 kWp (0.1759 MWac), inferior al umbral óptimo utility-scale de 500 kWp (escala reducida / autoconsumo / agrupación con parcelas colindantes). |
| 2. **Recurso Solar Oficial (PVGIS v5.3)** | 1919.42 kWh/kWp/año (tracker_1axis) · H(i)_y: 2429.15 kWh/m²/año | GO >= 1500 kWh/kWp/año · CONDICIONADO 1300–1500 · NO_GO < 1300 | 🟢 **GO** | Recurso solar oficial PVGIS (PVGIS-SARAH3) óptimo para seguidor 1 eje (tracker_1axis): 1919.42 kWh/kWp/año (>= 1500 kWh/kWp/año), con irradiación en plano 2429.15 kWh/m²/año. |
| 3. **Proximidad a Red Eléctrica (MT/AT)** | MT: 3004.09 m · Subestación: 4708.86 m · AT: 4758.76 m | GO <= 1000 m (MT/Subest.) · CONDICIONADO MT <= 5000 m, Subest. <= 15000 m o AT sola <= 5000 m · NO_GO > 15000 m | 🟡 **CONDICIONADO** | Infraestructura eléctrica a distancia intermedia (MT: 3004.09 m <= 5000 m; Subestación: 4708.86 m <= 15000 m), con sobrecoste de línea de evacuación. |
| 4. **Impacto Ambiental/Territorial del Corredor de Evacuación** | MT_DISTRIBUTION: 3004.09 m · Cruzamientos: 14 · >2 km Fase 1: Sí | GO: 0 cruzamientos en <= 2000 m · CONDICIONADO: cruzamientos o > 2.000 m · NO_GO: sin corredor o > 15000 m | 🟡 **CONDICIONADO** | Corredor principal MT_DISTRIBUTION (3004.09 m): intersecta 14 capa(s) territoriales/ambientales de Fase 1 y supera el radio cartográfico de 2000 m de Fase 1 (requiere ampliar inventario fuera de 2 km). |
| 5. **Capacidad de Acceso a Red (i-DE / REE)** | Estado: CONSULTA_PORTAL_REQUERIDA · Capacidad disp.: None · Requerida (B2_TRACKER): 0.1759 MWac | GO: VERIFICADA_ARCHIVO_LOCAL >= MWac · CONDICIONADO: CONSULTA_PORTAL_REQUERIDA · NO_GO: < MWac | 🟡 **CONDICIONADO** | Bajo política Zero-Hallucination no se asumen MW disponibles sin documento oficial local. Se requiere consulta formal de capacidad (0.1759 MWac) en portal de i-DE Redes Eléctricas Inteligentes (Iberdrola Distribución) o Red Eléctrica de España (REE) (RD 1183/2020 y Circular 1/2021 CNMC). |

### Condiciones y Próximos Pasos hacia la Fase 3 (`pvlib` + Modelo Financiero)
1. Bloqueo heredado de Fase 1 (Gate 1 = NO_GO, 0.00 m² libres): cualquier implantación real exige levantar incompatibilidad forestal/MITECO o cambio de emplazamiento.
2. Criterio 1 (Escala 211.12 kWp < 500 kWp): evaluar agrupación con parcelas vecinas o encaje en autoconsumo / pequeña generación.
3. Criterio 3 (Proximidad red MT 3004.09 m / Subestación 4708.86 m): confirmar punto de entronque MT y presupuesto de línea de evacuación en Fase 3.
4. Criterio 4 (Corredor MT_DISTRIBUTION 3004 m): tramitar autorizaciones sectoriales de cruzamiento y ampliar inventario más allá de 2.000 m.
5. Criterio 5 (Capacidad i-DE/REE): consultar disponibilidad real para 0.1759 MWac en portal oficial de distribuidora/REE (RD 1183/2020).
6. Replanteo topográfico de la construcción agraria declarada en Catastro (20.0 m²) sin huella vectorial en WFS INSPIRE.
7. Fase 3: ejecutar simulación horaria (8.760 h) con pvlib usando TMY oficial y análisis P50/P75/P90 + financiero.

> **Lectura didáctica de cierre de Fase 2:** Veredicto Global Gate 2: NO_GO | Heredado Fase 1 (Gate 1): NO_GO (0.00 m² libres) | Dictamen Técnico Fase 2: CONDICIONADO. Opción técnica recomendada: B2_TRACKER (211.12 kWp / 0.1759 MWac, estimación preliminar 405.23 MWh/año). Criterios técnicos NO_GO (0): Ninguno. Criterios técnicos CONDICIONADO (4): Capacidad de Implantación tras Retranqueos (B1/B2), Proximidad a Red Eléctrica (MT/AT), Impacto Ambiental/Territorial del Corredor de Evacuación, Capacidad de Acceso a Red (i-DE / REE). En términos de ingeniería pura, la ubicación posee un **recurso solar excelente** (**1.919,42 kWh/kWp/año** en seguidor, criterio **`GO`**), pero la **escala individual de la parcela** (**211,12 kWp** en `B2_TRACKER` tras retranqueos y respeto al pinar MFE) y los **3.004,09 m hasta la línea MT** condicionan la economía de escala (aspecto que cuantificaremos con precisión financiera en la **Fase 3** junto con la simulación horaria de 8.760 h en `pvlib`).

---

## 7. Control de Calidad SDD, Manifiesto `SHA-256` y Trazabilidad de Artefactos

* **Manifiesto de descargas brutas (`SHA-256`):** [`data/raw/phase2/manifest_phase2.json`](../data/raw/phase2/manifest_phase2.json) (**72 artefactos oficiales** verificados: 6 PVGIS v5.3 + 66 OSM/GVA `2601_Fotovoltaicas`).
* **Retranqueos y envolventes `EPSG:25830`:** [`data/processed/phase2_setbacks_epsg25830.geojson`](../data/processed/phase2_setbacks_epsg25830.geojson), [`data/processed/phase2_net_b1_epsg25830.geojson`](../data/processed/phase2_net_b1_epsg25830.geojson), [`data/processed/phase2_net_b2_epsg25830.geojson`](../data/processed/phase2_net_b2_epsg25830.geojson).
* **Layouts reales `EPSG:25830`:** [`data/processed/phase2_layout_b1_fixed_epsg25830.geojson`](../data/processed/phase2_layout_b1_fixed_epsg25830.geojson), [`data/processed/phase2_layout_b1_tracker_epsg25830.geojson`](../data/processed/phase2_layout_b1_tracker_epsg25830.geojson), [`data/processed/phase2_layout_b2_fixed_epsg25830.geojson`](../data/processed/phase2_layout_b2_fixed_epsg25830.geojson), [`data/processed/phase2_layout_b2_tracker_epsg25830.geojson`](../data/processed/phase2_layout_b2_tracker_epsg25830.geojson).
* **Red eléctrica, expedientes PV y corredor `EPSG:25830`:** [`data/processed/phase2_grid_infra_epsg25830.geojson`](../data/processed/phase2_grid_infra_epsg25830.geojson), [`data/processed/phase2_gva_fv_epsg25830.geojson`](../data/processed/phase2_gva_fv_epsg25830.geojson), [`data/processed/phase2_evacuation_corridor_epsg25830.geojson`](../data/processed/phase2_evacuation_corridor_epsg25830.geojson).
* **Mapa interactivo multicapa (`EPSG:4326`):** [`reports/maps/02_red_recurso_layout.html`](maps/02_red_recurso_layout.html).
* **Contrato JSON consolidado:** [`data/processed/phase2_summary.json`](../data/processed/phase2_summary.json).
