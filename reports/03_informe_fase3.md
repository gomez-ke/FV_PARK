# Informe Didáctico — Fase 3: Simulación Energética Horaria (`8.760 h` con `pvlib`), Árbol de Pérdidas, Análisis Probabilístico `P50/P90` y Gate 3

**Proyecto:** Estudio de Viabilidad Solar Fotovoltaica (`FV_DANI`)  
**Referencia Catastral analizada:** `12114A002001050000QP`  
**Ubicación verificada:** **TORAS** (INE `12114`), **CASTELLÓN**, **Comunitat Valenciana** — Lat `39,945692°`, Lon `-0,68103°`, altitud DEM PVGIS `915,0 m` (MDT05 IGN `917,02 m`)  
**Especificación SDD:** `SPEC-03-simulacion-pvlib` (`RF-030` a `RF-035`) · Motor físico **`pvlib 0.16.1`** (100 % offline)  
**Escenarios simulados:** `B2_FIXED`, `B2_TRACKER` | **Escenarios descartados:** `B1_FIXED`, `B1_TRACKER`  
**Fuentes verificadas:** [`phase3_summary.json`](../data/processed/phase3_summary.json) | [`phase3_inputs_manifest.json`](../data/processed/phase3_inputs_manifest.json) | [`phase3_hourly_b2_fixed.csv`](../data/processed/phase3_hourly_b2_fixed.csv) | [`phase3_hourly_b2_tracker.csv`](../data/processed/phase3_hourly_b2_tracker.csv)

---

## 1. Continuidad desde Fases 1 y 2, Descarte Explícito de `B1` y Doble Veredicto

Antes de analizar un solo kilovatio-hora, es imprescindible situar esta simulación dentro de la disciplina de decisiones por puertas (*Stage-Gate*) del proyecto:

1. **Descarte definitivo de `B1` (`B1_FIXED`, `B1_TRACKER`):** Los escenarios B1_FIXED y B1_TRACKER han sido descartados definitivamente por decisión expresa del usuario. La Fase 3 simula únicamente la envolvente B2 (B2_FIXED y B2_TRACKER), respetuosa con la mancha forestal MFE25 ∪ MFE50 (1458.55 m²), manteniendo explícito el bloqueo regulatorio heredado de Fases 1 y 2. Por tanto, en esta Fase 3 trabajamos únicamente sobre la envolvente **`B2`** (**3.496,78 m²** (`0,3497 ha`, `51,01 %` de la parcela bruta)), que respeta íntegramente la mancha forestal arbolada (`MFE25 ∪ MFE50`).
2. **Doble veredicto obligatorio (Regulatorio Heredado vs. Ingeniería Energética Fase 3):**
   * **¿Se puede construir legalmente hoy en esta parcela?** → **Dictamen heredado de Fase 1 (`Gate 1`):** 🔴 **NO_GO** (superficie libre legal: **0,00 m²**) y **Veredicto global heredado de Fase 2 (`Gate 2`):** 🔴 **NO_GO** (técnico Fase 2: 🟡 **CONDICIONADO**). Ningún cálculo energético de Fase 3 puede anular un bloqueo ambiental/forestal previo.
   * **¿Cómo se comporta físicamente la planta simulada hora a hora en `B2`?** → **Dictamen técnico propio de Fase 3 (`Gate 3`):** 🟡 **CONDICIONADO**.
   * **Veredicto Global Consolidado (`Gate 3`):** 🔴 **NO_GO** (regla de prioridad determinista `NO_GO > CONDICIONADO > GO`).

---

## 2. Anatomía del Recurso Meteorológico (`TMY 8.760 h`), `irradiance_time_offset` y Horizonte DEM

### ¿Qué es un Año Meteorológico Típico (`TMY`) y por qué se normaliza a `2019` UTC?
Un **`TMY` (*Typical Meteorological Year*)** no es un año histórico concreto, sino un año sintético compuesto por **12 meses reales representativos** seleccionados estadísticamente de distintos años del periodo histórico de `PVGIS-SARAH3` + `ERA5`. En total suma exactamente **`8.760` horas** (un año completo no bisiesto: `365 × 24 = 8.760 h`).

Como cada mes procede de un año distinto en el JSON bruto (`data/raw/phase2/pvgis/pvgis_tmy_8760h.json`), para poder operar con una serie temporal continua en `pandas` y `pvlib` normalizamos todas las marcas `YYYYMMDD:HHMM` a un **año calendario de referencia no bisiesto (`2019` UTC)**, con índice estrictamente horario y monótono (`2019-01-01T00:00:00+00:00` a `2019-12-31T23:00:00+00:00`) y **cero valores nulos (`NaN`)**.

### ¿Por qué es tan importante `irradiance_time_offset`?
En el satélite europeo `PVGIS-SARAH3`, la irradiancia registrada en la marca horaria `HH:00 UTC` no se mide exactamente en el minuto `:00` ni en el centro `:30`, sino en el instante de barrido del satélite Meteosat sobre nuestra latitud, documentado oficialmente en el fichero `TMY` como **`irradiance_time_offset = +0,1699 h`** (`+10,19 min`).

> **Justificación física aplicada:** Desfase satelital oficial PVGIS-SARAH3 (+0.1699 h = +10.19 min) aplicado sobre las marcas HH:00 UTC para alinear la geometría solar G(h) ≈ Gb(n)·cos(θ_z) + Gd(h) sin artefactos de masa de aire. Si desplazáramos arbitrariamente `+30 min`, al amanecer y al atardecer la posición solar calculada estaría desfasada respecto al haz medido por el satélite, introduciendo errores severos en la masa de aire y la transposición `Perez`.

### Resumen Climático Verificado del Emplazamiento (`TMY 8.760 h`)

| Magnitud Meteorológica (`TMY` Oficial) | Valor Verificado | Significado Didáctico |
| :--- | ---: | :--- |
| Irradiación Horizontal Global (`GHI` anual) | **1.726,99 kWh/m²/año** | Energía total sobre suelo plano horizontal. |
| Irradiación Directa Normal (`DNI` anual) | **2.027,51 kWh/m²/año** | Haz directo perpendicular al Sol (clave para seguidores a 1 eje). |
| Irradiación Difusa Horizontal (`DHI` anual) | **595,40 kWh/m²/año** | Radiación dispersada por atmósfera y nubes. |
| Temperatura ambiente media (mín. / máx.) | **14,10 °C** (`-5,32` / `34,57 °C`) | Clima continental de montaña media (`915,0 m`): favorece la eficiencia FV. |
| Velocidad del viento oficial a `10 m` (`WS10m`) | **2,45 m/s** | Medida meteorológica estándar `ERA5` a 10 metros sobre el suelo. |
| Velocidad del viento ajustada a `2 m` (altura de módulos) | **1,94 m/s** | Trasladada con ley potencial (`10 m → 2 m`) para el enfriamiento convectivo real. |

### Perfil de Horizonte Topográfico DEM y Conversión de Azimut
El perfil de relieve circundante (`data/raw/phase2/pvgis/pvgis_printhorizon.json`) contiene **`49` puntos** alrededor de los `360°`, con una obstrucción máxima de **`5,00°`** y una media de **`2,33°`**. Un punto técnico crítico donde suelen producirse errores graves es la **convención de azimut**:
* **Convención PVGIS (`A`):** `0° = Sur`, `-90° = Este`, `+90° = Oeste`, `±180° = Norte`.
* **Convención brújula (`pvlib`):** `0° = Norte`, `90° = Este`, `180° = Sur`, `270° = Oeste`.
* **Conversión aplicada:** `az_brújula = (A + 180) mod 360`, cerrando el ciclo en `0°/360°` para interpolar continuamente sin saltos en el Norte.

Al aplicar la máscara de horizonte DEM sobre el `TMY`, el número de horas con `DNI > 0` bloqueadas residualmente es **`0` h** en `B2_FIXED` y **`0` h** en `B2_TRACKER`. Esto es completamente esperado y saludable: el `TMY` descargado de PVGIS ya incorpora el horizonte local (`use_horizon = true`), de modo que la etapa `horizon_dem` de nuestro motor garantiza coherencia física sin doble contaje y protege el código ante cualquier `TMY` sin horizonte.

---

## 3. Cadena Física de Simulación Horaria (`pvlib` `8.760 h`)

En la Fase 2 obtuvimos una primera estimación multiplicando la potencia por un valor anual de PVGIS con pérdidas fijas del `14 %`. En esta Fase 3 modelamos la física completa hora a hora con **`pvlib 0.16.1`** siguiendo una cadena rigurosa de 6 eslabones:

1. **Posición solar aparente (`nrel_numpy`):** calcula altura, cenit y azimut solar exactos en `timestamp_utc + 0,1699 h` usando la altitud (`915,0 m`), presión y temperatura reales de cada hora.
2. **Orientación fija vs. seguimiento 1 eje con *backtracking*:**
   * **`B2_FIXED`:** mesas fijas a **`28,0°`** mirando al Sur (**`180,0°`** brújula, `GCR = 0,4379`).
   * **`B2_TRACKER`:** eje horizontal Norte-Sur (`0,0°`, `180,0°`), giro máximo mecánico **`±55,0°`**, **`GCR = 0,38`** y algoritmo ***backtracking* activado** (`pvlib.tracking.singleaxis`). Al amanecer y al atardecer, en lugar de dejar que una fila proyecte sombra sobre la siguiente, el *backtracking* aplana progresivamente el ángulo de los seguidores para evitar el autosombreado directo entre filas.
3. **Transposición anisotrópica `Perez` (`POA`):** convierte `GHI`, `DNI` y `DHI` en irradiancia real sobre el plano del módulo (`POA`, *Plane of Array*), considerando el cielo circunsolar, el brillo del horizonte y la reflexión del suelo (albedo).
4. **Óptica del vidrio frontal (`IAM` físico) y suciedad (*soiling*):** cuando la luz incide muy oblicua sobre el cristal, parte rebota. Aplicamos el modelo físico de Fresnel (`pvlib.iam.physical`) con recubrimiento antirreflejo (`n_ar`) para la componente directa y un factor difuso parametrizado, seguido de las pérdidas por polvo/suciedad superficial (*soiling*).
5. **Ajuste de viento `10 m → 2 m` y temperatura real de célula (`pvsyst_cell`):** el viento a altura de paneles (`2 m`) es menor que a `10 m` por rozamiento con el terreno (`v_2m = v_10m · (2/10)^0,143`, factor `0,7944`). Con `pvlib.temperature.pvsyst_cell` (`U_c`, `U_v`) obtenemos la temperatura de cada hora: el calor reduce la potencia (`γ_pdc = -0,30 %/°C`), mientras que en mañanas frías de invierno a alta cota (`T_cell < 25 °C`) los módulos experimentan incluso **ganancia térmica real**. La temperatura diurna media de célula resulta **29,11 °C** (máx. **59,66 °C**) en `B2_FIXED` y **30,57 °C** (máx. **59,43 °C**) en `B2_TRACKER`.
6. **Cadena eléctrica DC → Inversor AC (`DC/AC = 1,20`) y *clipping* AC:** tras `LID`, *mismatch*, cableado DC y eficiencia del inversor, si la potencia generada supera la potencia nominal del inversor (`169,17 kWac` en fija / `175,93 kWac` en seguidor), el inversor recorta el excedente (***clipping* AC**). Lejos de ser un fallo, un *clipping* muy moderado demuestra que el ratio **`DC/AC = 1,20`** aprovecha mejor el inversor durante la mayor parte del año: solo se recorta el **0,67 %** (**2.434,16 kWh** en **324 h**, día pico `2019-04-09`) en `B2_FIXED` y el **0,34 %** (**1.441,43 kWh** en **310 h**, día pico `2019-05-16`) en `B2_TRACKER`. Finalmente se aplican cableado AC, transformador BT/MT y disponibilidad técnica.

---

## 4. Política *Zero-Hallucination*: Datos Oficiales Verificados vs. Supuestos de Ingeniería (`27` parámetros `assumption_not_datasheet`)

Para mantener transparencia total y evitar confundir datos medidos oficialmente con hipótesis de ingeniería preliminar, separamos en dos tablas estrictamente diferenciadas qué valores proceden de fuentes oficiales y cuáles son supuestos parametrizados (`assumption_not_datasheet`) pendientes de sustituir por hojas de fabricante (*datasheets*) y campañas de campo:

### 4.A. Datos Oficiales Verificados (Leídos Dinámicamente de Fuentes Oficiales / Fase 2)

| Bloque de Datos Oficiales | Magnitudes Verificadas | Fuente / Archivo Trazable |
| :--- | :--- | :--- |
| **Emplazamiento y Parcela** | RC `12114A002001050000QP`, Lat `39,945692°`, Lon `-0,68103°`, altitud `915,0 m` | Catastro INSPIRE/OVC · IGN MDT05 · PVGIS DEM |
| **Layout `B2_FIXED`** | `25` mesas, `350` módulos, **203,00 kWp** / **169,17 kWac** (`DC/AC = 1,20`), `28,0°` Sur, `GCR = 0,4379` | `data/processed/phase2_layout_comparison.json` |
| **Layout `B2_TRACKER`** | `26` mesas, `364` módulos, **211,12 kWp** / **175,93 kWac** (`DC/AC = 1,20`), eje `0,0°` N-S, `±55,0°`, `GCR = 0,38` | `data/processed/phase2_layout_comparison.json` |
| **Serie Meteorológica `TMY`** | `8760` horas (`PVGIS-SARAH3` + `ERA5`), `irradiance_time_offset = +0,1699 h`, `WS10m` a `10,0 m` | `data/raw/phase2/pvgis/pvgis_tmy_8760h.json` |
| **Horizonte Topográfico DEM** | `49` puntos 360°, máx. `5,00°`, media `2,33°` | `data/raw/phase2/pvgis/pvgis_printhorizon.json` |
| **Variabilidad Interanual `MRcalc` (19 años)** | `GII_design`: `σ = 3,54 %` · `GII_opt`: `σ = 3,68 %` · `DNI` ref.: `5,32 %` | `data/processed/phase2_pvgis_resource.json` |
| **Referencias Cruzadas `PVGIS PVcalc`** | `fixed_design`: `2.026,72 kWh/m²`, `1.582,93 kWh/kWp` · `tracker_1axis`: `2.429,15 kWh/m²`, `1.919,42 kWh/kWp` | `data/processed/phase2_pvgis_resource.json` |

### 4.B. Tabla Completa de Supuestos Parametrizados de Ingeniería (`27` parámetros `assumption_not_datasheet`)

| # | Clave YAML (`parameter_key`) | Parámetro de Ingeniería | Valor | Unidad | Clasificación | Sección YAML | Justificación Técnica |
| :---: | :--- | :--- | ---: | :--- | :---: | :--- | :--- |
| 1 | `albedo` | Albedo del terreno circundante | **0,20** | adimensional | `assumption_not_datasheet` | `simulation_phase3` | Valor estándar de suelo agrícola/rústico mediterráneo sin campaña de albedómetro in situ. |
| 2 | `iam_physical_n` | Índice de refracción del vidrio frontal (IAM físico) | **1,526** | adimensional | `assumption_not_datasheet` | `simulation_phase3` | Vidrio solar templado de bajo contenido en hierro típico en módulos utility-scale sin datasheet firmado. |
| 3 | `iam_physical_k` | Coeficiente de extinción del vidrio (IAM físico K) | **4,0** | 1/m | `assumption_not_datasheet` | `simulation_phase3` | Coeficiente de absorción óptica estándar del vidrio solar en el modelo de Fresnel de pvlib. |
| 4 | `iam_physical_l` | Espesor del vidrio frontal (IAM físico L) | **0,0020** | m | `assumption_not_datasheet` | `simulation_phase3` | Espesor representativo de 2 mm característico de módulos vidrio-vidrio o vidrio-backsheet modernos. |
| 5 | `iam_physical_n_ar` | Índice de refracción del recubrimiento antirreflejo (n_ar) | **1,29** | adimensional | `assumption_not_datasheet` | `simulation_phase3` | Capa antirreflejo estándar (AR coating) en módulos monocristalinos modernos de alta eficiencia. |
| 6 | `iam_diffuse_factor` | Factor de transmitancia óptica para irradiancia difusa | **0,97** | adimensional | `assumption_not_datasheet` | `simulation_phase3` | Atenuación media por ángulo de incidencia sobre el hemisferio difuso en ausencia de ensayo IAM específico. |
| 7 | `pvsyst_u_c` | Coeficiente térmico constante U_c (modelo PVsyst) | **25,0** | W/(m²·K) | `assumption_not_datasheet` | `simulation_phase3` | Transferencia térmica convectiva/radiativa en estructura abierta en suelo con viento moderado (base PVsyst). |
| 8 | `pvsyst_u_v` | Coeficiente térmico dependiente del viento U_v (modelo PVsyst) | **1,2** | W/(m²·K·(m/s)) | `assumption_not_datasheet` | `simulation_phase3` | Sensibilidad convectiva al enfriamiento por viento a altura de módulo en montaje abierto sobre suelo. |
| 9 | `alpha_absorption` | Absortividad óptica efectiva del módulo (α) | **0,90** | adimensional | `assumption_not_datasheet` | `simulation_phase3` | Fracción estándar de irradiancia incidente absorbida por el encapsulado y célula en el balance térmico. |
| 10 | `module_efficiency_stc` | Eficiencia nominal del módulo en condiciones STC | **0,2245** | adimensional | `assumption_not_datasheet` | `simulation_phase3` | Coherente geométricamente con módulo de referencia 580 Wp (2,278 × 1,134 m = 22,45 %) sin datasheet comercial. |
| 11 | `gamma_pdc_per_c` | Coeficiente térmico de potencia máxima (γ_pdc) | **-0,0030** | 1/°C | `assumption_not_datasheet` | `simulation_phase3` | Valor típico de tecnología monocristalina N-type TOPCon (-0,30 %/°C) pendiente de hoja de fabricante definitiva. |
| 12 | `wind_module_height_m` | Altura efectiva del plano de módulos para ajuste de viento | **2,0** | m | `assumption_not_datasheet` | `simulation_phase3` | Altura media representativa sobre el terreno para mesas 2V fijas / seguidores 1V en planta en suelo. |
| 13 | `wind_shear_exponent` | Exponente de cizalladura vertical del viento (ley potencial) | **0,143** | adimensional | `assumption_not_datasheet` | `simulation_phase3` | Exponente clásico 1/7 (0,143) para terreno abierto agrícola al trasladar WS10m oficial a 2 m de altura. |
| 14 | `losses_pct.soiling_pct` | Pérdidas por suciedad superficial (soiling) | **2,0** | % | `assumption_not_datasheet` | `simulation_phase3.losses_pct` | Estimación conservadora anual en entorno rural interior sin campaña de estación de suciedad in situ. |
| 15 | `losses_pct.lid_pct` | Degradación inicial inducida por la luz (LID) | **1,0** | % | `assumption_not_datasheet` | `simulation_phase3.losses_pct` | Pérdida inicial típica de puesta en marcha en módulos cristalinos hasta disponer de garantía de fabricante. |
| 16 | `losses_pct.mismatch_pct` | Pérdidas por desajuste eléctrico entre módulos/strings (mismatch) | **1,5** | % | `assumption_not_datasheet` | `simulation_phase3.losses_pct` | Dispersión eléctrica estándar entre módulos en serie y paralelo a nivel de diseño preliminar. |
| 17 | `losses_pct.dc_wiring_pct` | Pérdidas óhmicas en cableado DC | **1,5** | % | `assumption_not_datasheet` | `simulation_phase3.losses_pct` | Caída de tensión de diseño estándar en circuitos DC de strings y cajas hasta entrada de inversor. |
| 18 | `losses_pct.inverter_efficiency_pct` | Eficiencia ponderada de conversión del inversor DC/AC | **98,0** | % | `assumption_not_datasheet` | `simulation_phase3.losses_pct` | Eficiencia europea representativa de inversores string/centrales modernos sin modelo comercial asignado. |
| 19 | `losses_pct.ac_wiring_pct` | Pérdidas óhmicas en cableado AC de planta | **0,50** | % | `assumption_not_datasheet` | `simulation_phase3.losses_pct` | Pérdidas de diseño en circuito BT entre inversores y centro de transformación. |
| 20 | `losses_pct.transformer_loss_pct` | Pérdidas en centro de transformación BT/MT | **1,0** | % | `assumption_not_datasheet` | `simulation_phase3.losses_pct` | Pérdidas combinadas en vacío y carga del transformador elevador BT/MT para planta de pequeña escala. |
| 21 | `losses_pct.availability_loss_pct` | Indisponibilidad técnica y paradas de mantenimiento | **1,0** | % | `assumption_not_datasheet` | `simulation_phase3.losses_pct` | Supuesto de disponibilidad técnica del 99,0 % (1,0 % de pérdidas) conforme a contratos O&M estándar. |
| 22 | `annual_degradation_pct` | Tasa de degradación anual compuesta de módulos | **0,45** | %/año | `assumption_not_datasheet` | `simulation_phase3` | Degradación lineal/compuesta estándar de módulos N-type modernos (retención 87,74 % al Año 30). |
| 23 | `uncertainty_pct.sigma_satellite_data_pct` | Incertidumbre del recurso solar satelital (PVGIS-SARAH3) | **3,0** | % | `assumption_not_datasheet` | `simulation_phase3.uncertainty_pct` | Desviación típica asumida para sesgo satelital en ausencia de piranómetro calibrado en emplazamiento. |
| 24 | `uncertainty_pct.sigma_transposition_pct` | Incertidumbre del modelo de transposición al plano inclinado (Perez) | **1,5** | % | `assumption_not_datasheet` | `simulation_phase3.uncertainty_pct` | Incertidumbre típica de conversión de GHI/DNI/DHI a POA en estudios bancables de recurso solar. |
| 25 | `uncertainty_pct.sigma_pv_model_pct` | Incertidumbre del modelo físico FV (óptica, térmica y eléctrica) | **2,0** | % | `assumption_not_datasheet` | `simulation_phase3.uncertainty_pct` | Error combinado de parametrización IAM, temperatura celular y eficiencia de conversión sin datasheets. |
| 26 | `uncertainty_pct.sigma_soiling_availability_pct` | Incertidumbre en suciedad superficial y disponibilidad operativa | **1,5** | % | `assumption_not_datasheet` | `simulation_phase3.uncertainty_pct` | Variabilidad operativa anual de soiling y mantenimiento en planta sin histórico de operación local. |
| 27 | `uncertainty_pct.sigma_degradation_pct` | Incertidumbre en la tasa de degradación a largo plazo | **0,50** | % | `assumption_not_datasheet` | `simulation_phase3.uncertainty_pct` | Dispersión acumulada a 30 años sobre la degradación real de los módulos respecto a la tasa asumida. |

---

## 5. Resultados Horarios, Estacionalidad, Árbol de Pérdidas (`12` Etapas), `PR` IEC 61724 y Comparativa `B2_FIXED` vs. `B2_TRACKER`

### ¿Qué es el *Performance Ratio* (`PR`) según la norma IEC 61724-1?
El ***Performance Ratio* (`PR`)** mide qué porcentaje de la energía solar que incide sobre los módulos acaba convirtiéndose realmente en electricidad AC neta inyectada a red, descontando todas las pérdidas ópticas, térmicas, eléctricas y de disponibilidad:

$$\text{PR} = \frac{E_{\text{AC,neta}}}{P_{\text{DC,nom}} \cdot H_{\text{POA}}} \times 100$$

Un `PR` moderno en plantas utility-scale suele situarse entre el **`78 %` y el `88 %`**; en climas frescos de media montaña como el analizado (con temperaturas medias moderadas y tecnología N-type eficiente) es normal observar valores en torno al **`84 %–85 %`**.

### A. Tabla Comparativa Principal (`B2_FIXED` vs. `B2_TRACKER`)

| Indicador Técnico (Año 1 `P50` y `30` Años) | `B2_FIXED` (Fija 28° Sur) | `B2_TRACKER` (Seguidor 1 Eje) | Diferencia (`TRACKER - FIXED`) |
| :--- | ---: | ---: | ---: |
| Potencia DC instalada (`kWp`) | 203,00 kWp | **211,12 kWp** | +8,12 kWp (+4,00 %) |
| Potencia AC nominal inversor (`kWac`) | 169,17 kWac | **175,93 kWac** | +6,77 kWac |
| Irradiación en plano `POA` (`H(i)_y`) | 2.056,40 kWh/m² | **2.297,43 kWh/m²** | +241,02 kWh/m² (+11,72 %) |
| **Energía AC Neta Anual `P50` (Año 1)** | **352,49 MWh/año** | **412,03 MWh/año** | **+59,55 MWh/año (+16,89 %)** |
| **Energía AC Bancable `P90` (Año 1)** | **327,72 MWh/año** | **382,60 MWh/año** | **+54,88 MWh/año (+16,75 %)** |
| Rendimiento Específico `P50` (`kWh/kWp/año`) | 1.736,39 | **1.951,65** | +215,26 (+12,40 %) |
| ***Performance Ratio* (`PR` IEC 61724-1)** | **84,44 %** | **84,95 %** | +0,51 pp |
| Horas equivalentes DC / AC (`h/año`) | 1.736,4 / 2.083,7 h | 1.951,6 / 2.342,0 h | — |
| Factor de capacidad DC / AC (`%`) | 19,82 % / 23,79 % | 22,28 % / 26,73 % | — |
| Pérdida por *clipping* AC (`%` / `kWh` / `h`) | 0,67 % (2.434,2 kWh · 324 h) | 0,34 % (1.441,4 kWh · 310 h) | -0,33 pp |
| Energía Acumulada `30` Años (`P50` / `P90`) | 9.912,72 / 9.371,23 MWh | **11.587,26 / 10.953,72 MWh** | +1.674,55 / +1.582,49 MWh |

> **Selección técnica determinista (mayor energía bancable `P90` Año 1):** Se recomienda técnicamente B2_TRACKER por mayor energía anual bancable P90 Año 1 (382.60 MWh/año frente a 327.72 MWh/año en B2_FIXED; +54.88 MWh/año, +16.75 %), manteniendo la envolvente B2 respetuosa con la mancha forestal MFE.

### B. Estacionalidad Mensual (`12` Meses) y Perfiles Horarios

![Producción mensual B2_FIXED vs B2_TRACKER](figures/03_produccion_mensual_b2.png)

| Mes | Fija `POA` (`kWh/m²`) | Fija `E_net` (`MWh`) | Fija `E_esp` (`kWh/kWp`) | Fija `PR` | Seguidor `POA` (`kWh/m²`) | Seguidor `E_net` (`MWh`) | Seguidor `E_esp` (`kWh/kWp`) | Seguidor `PR` | `Δ E_net` (`MWh`) |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Enero (01) | 116,87 | **20,88** | 102,88 | 88,03 % | 98,28 | **18,25** | 86,43 | 87,94 % | -2,64 |
| Febrero (02) | 138,48 | **24,46** | 120,51 | 87,02 % | 130,49 | **24,23** | 114,77 | 87,95 % | -0,23 |
| Marzo (03) | 175,12 | **30,29** | 149,23 | 85,21 % | 185,77 | **34,11** | 161,57 | 86,97 % | +3,82 |
| Abril (04) | 181,24 | **30,99** | 152,67 | 84,24 % | 214,31 | **38,94** | 184,46 | 86,07 % | +7,95 |
| Mayo (05) | 183,72 | **31,12** | 153,29 | 83,44 % | 236,10 | **41,95** | 198,69 | 84,16 % | +10,83 |
| Junio (06) | 218,37 | **36,55** | 180,04 | 82,45 % | 292,98 | **51,29** | 242,95 | 82,92 % | +14,74 |
| Julio (07) | 226,85 | **37,75** | 185,94 | 81,97 % | 302,70 | **52,76** | 249,90 | 82,56 % | +15,01 |
| Agosto (08) | 197,61 | **33,16** | 163,37 | 82,68 % | 245,15 | **43,29** | 205,07 | 83,65 % | +10,13 |
| Septiembre (09) | 167,10 | **28,16** | 138,73 | 83,02 % | 188,48 | **33,61** | 159,19 | 84,46 % | +5,45 |
| Octubre (10) | 174,83 | **30,08** | 148,19 | 84,77 % | 173,08 | **31,24** | 147,99 | 85,50 % | +1,16 |
| Noviembre (11) | 143,48 | **25,22** | 124,26 | 86,60 % | 123,97 | **22,70** | 107,51 | 86,72 % | -2,53 |
| Diciembre (12) | 132,74 | **23,81** | 117,28 | 88,35 % | 106,10 | **19,66** | 93,11 | 87,76 % | -4,15 |
| **TOTAL ANUAL** | **2.056,40** | **352,49** | **1.736,39** | **84,44 %** | **2.297,43** | **412,03** | **1.951,65** | **84,95 %** | **+59,55** |

![Perfiles diarios en solsticios y día máximo de clipping AC](figures/03_perfil_diario_solsticios_clipping.png)

* **Lectura física de los solsticios:** En invierno (`21 de diciembre`), el Sol describe un arco bajo al Sur y la mesa fija a `28°` capta mejor la radiación que el eje horizontal del seguidor; en primavera y verano (`21 de junio`), el seguidor sigue al Sol de Este a Oeste ensanchando notablemente la curva de potencia durante la mañana y la tarde.
* **Lectura física del *clipping* AC:** Con `DC/AC = 1,20`, el recorte se concentra en horas centrales despejadas y frescas de primavera (día pico `2019-04-09` en fija y `2019-05-16` en seguidor), cuando la radiación es alta pero la temperatura ambiente aún no calienta en exceso las células.

### C. Árbol Completo de Pérdidas (`12` Etapas Telescópicas — *Waterfall*)

![Árbol de pérdidas waterfall B2_FIXED y B2_TRACKER](figures/03_waterfall_perdidas_b2.png)

#### Árbol de Pérdidas `B2_FIXED` (`203,00 kWp` · `PR = 84,44 %`)

| # | Etapa (`stage_id`) | Descripción Física | Energía Entrada (`kWh`) | Pérdida / Ganancia (`kWh`) | `%` sobre Etapa Previa | `%` sobre POA Nominal | Energía Salida (`kWh`) |
| :---: | :--- | :--- | ---: | ---: | ---: | ---: | ---: |
| 1 | `horizon_dem` | Sombreado por horizonte topográfico DEM | 417.449,58 | 0,00 | 0,00 % | 0,00 % | 417.449,58 |
| 2 | `iam_optical` | Pérdidas ópticas por ángulo de incidencia (IAM) | 417.449,58 | -8.745,24 | -2,09 % | -2,09 % | 408.704,34 |
| 3 | `soiling` | Pérdidas por suciedad superficial (soiling) | 408.704,34 | -8.174,09 | -2,00 % | -1,96 % | 400.530,26 |
| 4 | `temperature` | Efecto térmico de temperatura de célula (γ_pdc) | 400.530,26 | -13.958,63 | -3,49 % | -3,34 % | 386.571,62 |
| 5 | `lid` | Degradación inducida por la luz inicial (LID) | 386.571,62 | -3.865,72 | -1,00 % | -0,93 % | 382.705,91 |
| 6 | `mismatch` | Desajuste eléctrico entre módulos/strings (mismatch) | 382.705,91 | -5.740,59 | -1,50 % | -1,38 % | 376.965,32 |
| 7 | `dc_wiring` | Pérdidas óhmicas en cableado DC | 376.965,32 | -5.654,48 | -1,50 % | -1,35 % | 371.310,84 |
| 8 | `inverter_efficiency` | Eficiencia de conversión del inversor DC/AC | 371.310,84 | -7.426,22 | -2,00 % | -1,78 % | 363.884,62 |
| 9 | `inverter_clipping` | Recorte de potencia por saturación del inversor (clipping AC) | 363.884,62 | -2.434,16 | -0,67 % | -0,58 % | 361.450,46 |
| 10 | `ac_wiring` | Pérdidas óhmicas en cableado AC | 361.450,46 | -1.807,25 | -0,50 % | -0,43 % | 359.643,21 |
| 11 | `transformer` | Pérdidas en centro de transformación BT/MT | 359.643,21 | -3.596,43 | -1,00 % | -0,86 % | 356.046,78 |
| 12 | `availability` | Indisponibilidad técnica y mantenimiento | 356.046,78 | -3.560,47 | -1,00 % | -0,85 % | 352.486,31 |
| **Σ** | **TOTAL** | **Conservación telescópica (`POA sin horizonte → AC neta`)** | **417.449,58** | **-64.963,27** | — | **-15,56 %** | **352.486,31** |

#### Árbol de Pérdidas `B2_TRACKER` (`211,12 kWp` · `PR = 84,95 %`)

| # | Etapa (`stage_id`) | Descripción Física | Energía Entrada (`kWh`) | Pérdida / Ganancia (`kWh`) | `%` sobre Etapa Previa | `%` sobre POA Nominal | Energía Salida (`kWh`) |
| :---: | :--- | :--- | ---: | ---: | ---: | ---: | ---: |
| 1 | `horizon_dem` | Sombreado por horizonte topográfico DEM | 485.032,38 | 0,00 | 0,00 % | 0,00 % | 485.032,38 |
| 2 | `iam_optical` | Pérdidas ópticas por ángulo de incidencia (IAM) | 485.032,38 | -7.413,86 | -1,53 % | -1,53 % | 477.618,51 |
| 3 | `soiling` | Pérdidas por suciedad superficial (soiling) | 477.618,51 | -9.552,37 | -2,00 % | -1,97 % | 468.066,14 |
| 4 | `temperature` | Efecto térmico de temperatura de célula (γ_pdc) | 468.066,14 | -17.682,72 | -3,78 % | -3,65 % | 450.383,42 |
| 5 | `lid` | Degradación inducida por la luz inicial (LID) | 450.383,42 | -4.503,83 | -1,00 % | -0,93 % | 445.879,59 |
| 6 | `mismatch` | Desajuste eléctrico entre módulos/strings (mismatch) | 445.879,59 | -6.688,19 | -1,50 % | -1,38 % | 439.191,39 |
| 7 | `dc_wiring` | Pérdidas óhmicas en cableado DC | 439.191,39 | -6.587,87 | -1,50 % | -1,36 % | 432.603,52 |
| 8 | `inverter_efficiency` | Eficiencia de conversión del inversor DC/AC | 432.603,52 | -8.652,07 | -2,00 % | -1,78 % | 423.951,45 |
| 9 | `inverter_clipping` | Recorte de potencia por saturación del inversor (clipping AC) | 423.951,45 | -1.441,43 | -0,34 % | -0,30 % | 422.510,02 |
| 10 | `ac_wiring` | Pérdidas óhmicas en cableado AC | 422.510,02 | -2.112,55 | -0,50 % | -0,44 % | 420.397,47 |
| 11 | `transformer` | Pérdidas en centro de transformación BT/MT | 420.397,47 | -4.203,97 | -1,00 % | -0,87 % | 416.193,49 |
| 12 | `availability` | Indisponibilidad técnica y mantenimiento | 416.193,49 | -4.161,93 | -1,00 % | -0,86 % | 412.031,56 |
| **Σ** | **TOTAL** | **Conservación telescópica (`POA sin horizonte → AC neta`)** | **485.032,38** | **-73.000,82** | — | **-15,05 %** | **412.031,56** |

---

## 6. Análisis Probabilístico (`P50 / P75 / P90 / P99`) y Proyección de Degradación a `30` Años

### ¿Qué significan `P50`, `P75`, `P90` y `P99` y por qué los bancos financian con `P90`?
La producción real de un parque solar varía cada año porque el clima cambia y porque cualquier modelo físico tiene margen de incertidumbre. Los niveles **`PXX`** indican la energía mínima que la planta **superará con una probabilidad del `XX %`**:
* **`P50` (mediana esperada):** 50 % de probabilidad de superarla (caso base para evaluar rentabilidad esperada del accionista).
* **`P75` (escenario moderadamente conservador):** 75 % de probabilidad de superarla.
* **`P90` (escenario bancable en *project finance*):** 90 % de probabilidad de superarla (solo 1 de cada 10 años quedaría por debajo). **Los bancos dimensionan la deuda sobre `P90`** (exigiendo un ratio de cobertura del servicio de la deuda `DSCR` suficiente incluso en un año malo) porque su prioridad no es capturar beneficios extraordinarios en años soleados, sino asegurarse de cobrar puntualmente las cuotas del préstamo incluso en un año nublado.
* **`P99` (estrés extremo):** escenario de cola muy desfavorable (99 % de probabilidad de superación).

### A. Presupuesto de Incertidumbre Combinado en Cuadratura (`RSS`)
Las fuentes de incertidumbre independientes se combinan en cuadratura (*Root Sum of Squares*, `RSS`: $\sigma_{\text{total}} = \sqrt{\sum \sigma_i^2}$). A largo plazo (`N = 30` años), la variabilidad climática aleatoria año a año se promedia y se reduce por un factor **`1 / sqrt(N)`** (`1 / √30`), mientras que las incertidumbres sistemáticas (satélite, transposición, modelo FV, suciedad/disponibilidad y degradación) permanecen:

| Componente de Incertidumbre (`σ`, %) | `B2_FIXED` | `B2_TRACKER` | Origen / Clasificación |
| :--- | ---: | ---: | :--- |
| Variabilidad climática interanual (`MRcalc 2005–2023`) | 3,54 % (`GII_design`) | 3,68 % (`GII_opt` proxy) | Oficial PVGIS `MRcalc` (`DNI` ref.: `5,32 %`) |
| Sesgo de datos satelitales (`PVGIS-SARAH3`) | 3,00 % | 3,00 % | `assumption_not_datasheet` |
| Modelo de transposición `Perez` | 1,50 % | 1,50 % | `assumption_not_datasheet` |
| Modelo físico FV (óptico/térmico/eléctrico) | 2,00 % | 2,00 % | `assumption_not_datasheet` |
| Suciedad superficial y disponibilidad | 1,50 % | 1,50 % | `assumption_not_datasheet` |
| Incertidumbre de degradación largo plazo | 0,50 % | 0,50 % | `assumption_not_datasheet` |
| **Incerteza Combinada Año 1 (`σ_total,1yr`)** | **5,48 %** | **5,57 %** | `RSS` Año 1 |
| **Incerteza Combinada Promedio `30` Años (`σ_lifetime`)** | **4,26 %** | **4,27 %** | `RSS` con reducción `1/√30` |

> **Nota sobre el proxy interanual del seguidor:** Proxy documentado: PVGIS MRcalc (2005-2023, 19 años) no publica serie multianual para seguidor 1 eje, por lo que se adopta la desviación interanual del plano óptimo inclinado (GII_opt: σ = 3.68 %), registrando DNI (5.32 %) como cota superior informativa (la componente difusa amortigua la variabilidad frente a DNI pura).

### B. Niveles de Excedencia Año 1 y Acumulado Bancable a `30` Años

| Escenario | `P50` Año 1 (`MWh`) | `P75` Año 1 (`MWh`) | `P90` Año 1 (`MWh`) | `P99` Año 1 (`MWh`) | Ratio `P90/P50` | Acum. `30 a` `P50` (`MWh`) | Acum. `30 a` `P75` (`MWh`) | Acum. `30 a` `P90` (`MWh`) | Acum. `30 a` `P99` (`MWh`) |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **`B2_FIXED`** | 352,49 | 339,45 | **327,72** | 307,53 | 0,9297 | 9.912,72 | 9.627,73 | **9.371,23** | 8.929,78 |
| **`B2_TRACKER`** | 412,03 | 396,54 | **382,60** | 358,61 | 0,9286 | 11.587,26 | 11.253,83 | **10.953,72** | 10.437,22 |

### C. Proyección de Degradación Compuesta (`0,45 %/año`, Retención Año `30` = `87,74 %`)

![Curva de excedencia P50/P90 y degradación a 30 años](figures/03_curva_excedencia_p50_p90.png)

| Hito Temporal | Retención Módulo | `B2_FIXED` `P50` (`MWh`) | `B2_FIXED` `P90` (`MWh`) | `B2_TRACKER` `P50` (`MWh`) | `B2_TRACKER` `P90` (`MWh`) | Ventaja `P90` (`MWh`) |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| Año 01 | 100,00 % | 352,49 | 327,72 | **412,03** | **382,60** | +54,88 |
| Año 05 | 98,21 % | 346,18 | 321,86 | **404,66** | **375,76** | +53,90 |
| Año 10 | 96,02 % | 338,46 | 314,68 | **395,64** | **367,37** | +52,70 |
| Año 15 | 93,88 % | 330,92 | 307,65 | **386,82** | **359,17** | +51,52 |
| Año 20 | 91,79 % | 323,54 | 300,77 | **378,19** | **351,14** | +50,37 |
| Año 25 | 89,74 % | 316,32 | 294,04 | **369,76** | **343,28** | +49,24 |
| Año 30 | 87,74 % | 309,27 | 287,45 | **361,52** | **335,59** | +48,14 |

---

## 7. Validación Cruzada Independiente: `pvlib` vs. `PVGIS v5.3`

Comparar nuestro modelo horario detallado contra la herramienta oficial europea **JRC PVGIS** es una prueba fundamental de calidad en ingeniería: evita errores silenciosos de signos, unidades o geometría y permite entender exactamente de dónde proviene cada punto porcentual de diferencia.

| Escenario | Config. PVGIS | `POA` `pvlib` (`kWh/m²`) | `POA` `PVGIS` (`kWh/m²`) | `Δ POA` (`%`) | `E_y` `pvlib` (`kWh/kWp`) | `E_y` `PVGIS` (`kWh/kWp`) | `Δ E_y` (`%`) | Pérd. `pvlib` | Pérd. `PVGIS` |
| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **`B2_FIXED`** | `fixed_design` | 2.056,40 | 2.026,72 | **+1,46 %** | 1.736,39 | 1.582,93 | **+9,69 %** | -15,56 % | -21,90 % |
| **`B2_TRACKER`** | `tracker_1axis` | 2.297,43 | 2.429,15 | **-5,42 %** | 1.951,65 | 1.919,42 | **+1,68 %** | -15,05 % | -20,98 % |

### Explicación Física de las Diferencias Observadas
* **En `B2_TRACKER` (`ΔPOA = -5,42 %`, `ΔE_y = +1,68 %`):** En B2_TRACKER, el seguidor modelado en pvlib incorpora el límite mecánico real de giro ±55° y el algoritmo de backtracking (GCR = 0.38) para evitar autosombreado al amanecer y atardecer, reduciendo la irradiación POA captada frente al seguidor horizontal ideal sin tope mecánico ni sombras mutuas de PVGIS (tracker_1axis). Las discrepancias (-5.42 % en H(i)_y y +1.68 % en E_y) responden a diferencias físicas entre modelos: (1) el TMY de pvlib concatena 12 meses representativos frente al promedio multianual de 19 años (2005–2023) de PVGIS; (2) transposición anisotrópica Perez en pvlib frente a la transposición interna de PVGIS; (3) árbol detallado de 12 pérdidas con módulo N-type (γ_pdc = -0,30 %/°C, pérdida total -15.05 %) frente al modelo genérico crystSi de PVGIS con 14 % de pérdidas globales de sistema (-20.98 %); y (4) recorte horario explícito por clipping AC (DC/AC = 1.20, 0.34 %).
* **En `B2_FIXED` (`ΔPOA = +1,46 %`, `ΔE_y = +9,69 %`):** En B2_FIXED (estructura fija 28° Sur frente a PVGIS fixed_design), la geometría del plano coincide exactamente y la menor pérdida térmica/de sistema del árbol detallado eleva el rendimiento específico frente al 14 % genérico de PVGIS. Las discrepancias (+1.46 % en H(i)_y y +9.69 % en E_y) responden a diferencias físicas entre modelos: (1) el TMY de pvlib concatena 12 meses representativos frente al promedio multianual de 19 años (2005–2023) de PVGIS; (2) transposición anisotrópica Perez en pvlib frente a la transposición interna de PVGIS; (3) árbol detallado de 12 pérdidas con módulo N-type (γ_pdc = -0,30 %/°C, pérdida total -15.56 %) frente al modelo genérico crystSi de PVGIS con 14 % de pérdidas globales de sistema (-21.90 %); y (4) recorte horario explícito por clipping AC (DC/AC = 1.20, 0.67 %).

> **Conclusión de validación cruzada:** La diferencia negativa en irradiación `POA` del seguidor (`-5,42 %`) **no es un fallo del modelo**, sino la firma física esperada de introducir las restricciones reales de una planta en suelo (tope mecánico **`±55°`** y ***backtracking*** con `GCR = 0,38`) frente al seguidor ideal sin límites de giro ni filas adyacentes que calcula PVGIS.

---

## 8. Matriz Final Gate 3 (`Doble Veredicto`) e Insumos Preparados para la Fase 4 (Modelo Financiero)

### A. Resumen del Doble Veredicto Gate 3

| Dimensión del Dictamen Gate 3 | Veredicto | Lectura Práctica |
| :--- | :---: | :--- |
| **Dictamen Heredado Fase 1 (`Gate 1` Regulatorio)** | 🔴 **NO_GO** | Bloqueo ambiental/forestal vigente (**0,00 m²** libres legales). |
| **Dictamen Heredado Fase 2 (`Gate 2` Técnico / Global)** | 🟡 **CONDICIONADO** / 🔴 **NO_GO** | Recurso óptimo (`GO`), escala reducida y evacuación MT condicionada. |
| **Dictamen Técnico Propio de Simulación Fase 3** | 🟡 **CONDICIONADO** | Evalúa exclusivamente los `5` criterios físicos, probabilísticos y de validación cruzada de `pvlib`. |
| **Veredicto Global Consolidado (`Gate 3`)** | 🔴 **NO_GO** | Prioridad determinista `NO_GO > CONDICIONADO > GO` preservando el bloqueo regulatorio de Fase 1. |

### B. Evaluación Detallada de los `5` Criterios Técnicos del Gate 3

| Criterio Técnico Gate 3 | Valor Medido (`pvlib`) | Umbral / Referencia | Veredicto | Justificación Técnica |
| :--- | :--- | :--- | :---: | :--- |
| 1. **Rendimiento Específico pvlib (P50, Año 1 — Opción Recomendada)** | 1951.65 kWh/kWp/año (B2_TRACKER) \| P50: 412.03 MWh/año \| P90: 382.60 MWh/año | GO >= 1500 kWh/kWp/año \| CONDICIONADO [1300, 1500) \| NO_GO < 1300 | 🟢 **GO** | La opción técnica recomendada (B2_TRACKER) alcanza 1951.65 kWh/kWp/año (P50 Año 1), superando ampliamente el umbral óptimo de 1500 kWh/kWp/año. |
| 2. **Performance Ratio (PR IEC 61724 — Coherencia Física B2)** | B2_FIXED: 84.44 % \| B2_TRACKER: 84.95 % | GO [78.0 %, 90.0 %] \| CONDICIONADO [72.0 %, 78.0 %) o (90.0 %, 92.0 %] \| NO_GO < 72.0 % o > 92.0 % | 🟢 **GO** | Ambos escenarios exhiben un PR IEC 61724 físicamente coherente y óptimo (B2_FIXED: 84.44 %, B2_TRACKER: 84.95 %), dentro de [78.0 %, 90.0 %]. |
| 3. **Validación Cruzada pvlib vs. PVGIS (H(i)_y y E_y)** | B2_FIXED: ΔPOA +1.46 %, ΔE_y +9.69 % \| B2_TRACKER: ΔPOA -5.42 %, ΔE_y +1.68 % | GO: \|ΔPOA\| <= 5.0 % y \|ΔE_y\| <= 10.0 % \| CONDICIONADO: <= 10.0 % y <= 15.0 % \| NO_GO: > 10.0 % o > 15.0 % | 🟡 **CONDICIONADO** | Desviación moderada y físicamente explicada frente a PVGIS: max(\|ΔPOA\|) = 5.42 % (B2_TRACKER, debido al tope mecánico ±55° y backtracking frente al seguidor ideal de PVGIS) y max(\|ΔE_y\|) = 9.69 % (B2_FIXED); ambas dentro de la banda condicionada (<= 10.0 % POA / <= 15.0 % E_y). |
| 4. **Pérdida por Clipping AC (DC/AC = 1,20)** | B2_FIXED: 0.67 % (324 h) \| B2_TRACKER: 0.34 % (310 h) | GO <= 3.0 % \| CONDICIONADO (3.0 %, 6.0 %] \| NO_GO > 6.0 % | 🟢 **GO** | Recorte por saturación del inversor muy contenido con DC/AC = 1.20: máximo de 0.67 % (B2_FIXED), muy por debajo del umbral óptimo de 3.0 %. |
| 5. **Incerteza Probabilística Año 1 (σ_total y Ratio P90/P50)** | B2_FIXED: σ=5.48 % (P90/P50=0.9297) \| B2_TRACKER: σ=5.57 % (P90/P50=0.9286) | GO <= 7.0 % \| CONDICIONADO (7.0 %, 10.0 %] \| NO_GO > 10.0 % | 🟢 **GO** | Incerteza combinada RSS Año 1 controlada en ambos escenarios (máx. 5.57 % en B2_TRACKER <= 7.0 %), con ratios bancables P90/P50 de 0.9297 (fija) y 0.9286 (seguidor). |

> **Síntesis oficial Gate 3:** Veredicto Global Gate 3: NO_GO | Heredado Fase 1 (Gate 1): NO_GO (0.00 m² libres) | Heredado Fase 2 (Gate 2): técnico CONDICIONADO / global NO_GO | Dictamen Técnico Simulación Fase 3: CONDICIONADO. Opción técnica recomendada (mayor P90 Año 1): B2_TRACKER (211.12 kWp / 175.93 kWac, P50 = 412.03 MWh/año, P90 = 382.60 MWh/año, PR = 84.95 %). Criterios técnicos NO_GO (0): Ninguno. Criterios técnicos CONDICIONADO (1): Validación Cruzada pvlib vs. PVGIS (H(i)_y y E_y).

### C. Condiciones y Traspaso de Insumos hacia la Fase 4 (Modelo Económico-Financiero)

1. Bloqueo regulatorio heredado vinculante (Gate 1 = NO_GO, 0.00 m² libres; Gate 2 global = NO_GO): cualquier inversión real exige levantar la incompatibilidad forestal/MITECO o trasladar el emplazamiento.
2. Criterio 3 (Validación cruzada PVGIS: |ΔPOA|=5.42 % en B2_TRACKER, |ΔE_y|=9.69 % en B2_FIXED): documentar hipótesis de pérdidas y backtracking frente a PVGIS en el modelo financiero de Fase 4.
3. Supuestos parametrizados de ingeniería (27 parámetros marcados como assumption_not_datasheet): sustituir por hojas de datos firmadas de módulo/inversor y campaña de soiling/viento antes de decisión final de inversión.
4. Fase 4 (Modelo Financiero): incorporar las series P50/P75/P90 a 30 años de B2_TRACKER (y comparativa frente a B2_FIXED) junto con el CAPEX/OPEX de planta y la línea de evacuación MT de 3.00 km.

| Insumo Energético-Técnico para Fase 4 | Caso Base Recomendado (`B2_TRACKER`) | Caso Sensibilidad (`B2_FIXED`) | Fuente Trazable |
| :--- | ---: | ---: | :--- |
| Potencia DC / AC para dimensionamiento CAPEX y OPEX | **211,12 kWp** / 175,93 kWac | 203,00 kWp / 169,17 kWac | `phase3_summary.json` |
| Producción Año 1 `P50` (ingresos caso base) | **412,03 MWh/año** | 352,49 MWh/año | `phase3_summary.json` |
| Producción Año 1 `P75` / `P90` (deuda *project finance*) | **396,54** / **382,60 MWh/año** | 339,45 / 327,72 MWh/año | `phase3_summary.json` |
| Energía Acumulada `30` Años (`P50` / `P90`) | **11.587,26** / **10.953,72 MWh** | 9.912,72 / 9.371,23 MWh | Serie anual 1..30 en `phase3_summary.json` |
| Serie horaria `8.760 h` para captura de precios OMIE/PPA | `data/processed/phase3_hourly_b2_tracker.csv` | `data/processed/phase3_hourly_b2_fixed.csv` | CSVs horarios `RF-031` |
| Corredor de evacuación Media Tensión heredado (CAPEX línea) | **3.004,09 m** hasta `Línea MT OSM way/362296924` (`14` capas intersectadas en radio `2.000 m`) | **3.004,09 m** hasta `Línea MT OSM way/362296924` (`14` capas intersectadas en radio `2.000 m`) | `phase2_summary.json` |

---

## 9. Control de Calidad SDD, Artefactos Generados y Manifiesto `SHA-256`

* **Contrato consolidado Fase 3:** [`data/processed/phase3_summary.json`](../data/processed/phase3_summary.json)
* **Series horarias auditables (`8.760 h`, `34` columnas, `0 NaN`):** [`data/processed/phase3_hourly_b2_fixed.csv`](../data/processed/phase3_hourly_b2_fixed.csv) y [`data/processed/phase3_hourly_b2_tracker.csv`](../data/processed/phase3_hourly_b2_tracker.csv)
* **Figuras analíticas de alta resolución (`matplotlib` backend `Agg`):**
  1. [`figures/03_produccion_mensual_b2.png`](figures/03_produccion_mensual_b2.png) — Producción mensual y rendimiento específico `B2_FIXED` vs. `B2_TRACKER`.
  2. [`figures/03_perfil_diario_solsticios_clipping.png`](figures/03_perfil_diario_solsticios_clipping.png) — Perfiles diarios de solsticios y día de máximo *clipping* AC.
  3. [`figures/03_waterfall_perdidas_b2.png`](figures/03_waterfall_perdidas_b2.png) — Árbol completo de `12` etapas de pérdidas (*waterfall*) y `PR` IEC 61724.
  4. [`figures/03_curva_excedencia_p50_p90.png`](figures/03_curva_excedencia_p50_p90.png) — Curva probabilística `P1..P99` y degradación a `30` años.

### Manifiesto de Integridad Criptográfica (`SHA-256`)

| Clave | Rol | Ruta del Archivo | Tamaño | Huella `SHA-256` (prefijo) |
| :--- | :--- | :--- | ---: | :--- |
| `pvgis_tmy_8760h` | `INPUT_PHASE2_RAW` | `data/raw/phase2/pvgis/pvgis_tmy_8760h.json` | 1.265.912 B | `9380ca4e10545d7c...` |
| `pvgis_printhorizon` | `INPUT_PHASE2_RAW` | `data/raw/phase2/pvgis/pvgis_printhorizon.json` | 5.835 B | `7abdc8e9ffb7b00a...` |
| `phase2_layout_comparison` | `INPUT_PHASE2_PROCESSED` | `data/processed/phase2_layout_comparison.json` | 5.095 B | `06c675c297c1f1ae...` |
| `phase2_pvgis_resource` | `INPUT_PHASE2_PROCESSED` | `data/processed/phase2_pvgis_resource.json` | 14.168 B | `218c0488779c8d29...` |
| `phase2_summary` | `INPUT_PHASE2_PROCESSED` | `data/processed/phase2_summary.json` | 76.775 B | `6f89c913f38ba311...` |
| `project_params_yaml` | `INPUT_CONFIG` | `config/project_params.yaml` | 5.736 B | `03707e7127cb1cf8...` |
| `phase3_hourly_b2_fixed` | `OUTPUT_HOURLY_CSV` | `data/processed/phase3_hourly_b2_fixed.csv` | 2.960.954 B | `6afebfda67331818...` |
| `phase3_hourly_b2_tracker` | `OUTPUT_HOURLY_CSV` | `data/processed/phase3_hourly_b2_tracker.csv` | 3.074.557 B | `e57dac2a7dcc5a65...` |
