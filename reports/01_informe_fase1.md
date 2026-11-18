# Informe Didáctico — Fase 1: Filtro Urbanístico, Ambiental y Regulatorio (Gate 1)

**Proyecto:** Estudio de Viabilidad Solar Fotovoltaica (`FV_DANI`)  
**Referencia Catastral analizada:** `12114A002001050000QP`  
**Ubicación verificada:** **TORAS** (INE `12114`), **CASTELLÓN**, **Comunitat Valenciana**  
**Especificación SDD:** `SPEC-01-urban-ambiental` (`RF-010` a `RF-014`)  
**Fuentes de datos verificadas:** [`phase1_summary.json`](../data/processed/phase1_summary.json) | [`phase1_exclusion_zones_epsg25830.geojson`](../data/processed/phase1_exclusion_zones_epsg25830.geojson) | [`phase1_net_buildable_epsg25830.geojson`](../data/processed/phase1_net_buildable_epsg25830.geojson) | [`manifest_phase1.json`](../data/raw/phase1/manifest_phase1.json) | [`01_afecciones_ambientales.html`](maps/01_afecciones_ambientales.html)

---

## 1. ¿Qué hemos hecho en esta Fase 1 y por qué es decisiva?

En la **Fase 0** analizamos la parte física de la parcela (`12114A002001050000QP`): comprobamos que tiene relieve suave (pendiente media **5,17 %**), buena orientación (`SE`) y carretera inmediata a **3,82 m**, aunque con tamaño individual reducido (**0,6855 ha**). Además, detectamos dos alertas importantes para comprobar en esta fase: la **subparcela `b` (`MM — PINAR MADERABLE`, 1.402 m²)** y la cercana **`Cañada de Benabal`**.

En la **Fase 1** respondemos a la pregunta jurídica y ambiental clave antes de diseñar paneles ni pedir punto de conexión eléctrica: **¿permite la ley construir una planta solar fotovoltaica sobre este terreno?**

Para garantizar trazabilidad total (*Zero-Hallucination*), se han descargado y cruzado **en un radio de 2.000 metros** y exclusivamente en el sistema métrico oficial **`EPSG:25830`** un total de **54 artefactos brutos oficiales** (MITECO, IEPNB y Generalitat Valenciana / ICV), cada uno sellado con su huella criptográfica `SHA-256`.

---

## 2. Balance Superficial Sin Doble Conteo (`unary_union`) y Veredicto Global Gate 1

Cuando varias prohibiciones legales coinciden sobre el mismo metro cuadrado (por ejemplo, suelo urbanístico protegido y terreno forestal), un error típico de principiante sería sumar ambas áreas y decir que está afectado el 170 % de la parcela. Para evitar ese **doble conteo**, en ingeniería GIS aplicamos la operación geométrica **`unary_union`** (unión de polígonos de exclusión dura) antes de restar la superficie excluida del contorno de la parcela:

| Magnitud de Superficie (`EPSG:25830`) | Valor Exacto | % sobre Parcela | Significado |
| :--- | ---: | ---: | :--- |
| **Superficie geométrica bruta** | **6.854,64 m²** (0,6855 ha) | 100,00 % | Área real del polígono catastral en `EPSG:25830`. |
| **Exclusiones duras combinadas (`unary_union`)** | **6.854,64 m²** (0,6855 ha) | **100,00 %** | Unión sin solapes de todas las capas vinculantes incompatibles dentro de la finca. |
| **Superficie libre neta tras Fase 1** | **0,00 m²** (0,0000 ha) | **0,00 %** | Terreno legalmente despejado disponible para implantar paneles solares. |
| **Veredicto Global Gate 1** | 🔴 **NO_GO** | — | Dictamen consolidado de la matriz de 8 criterios. |

---

## 3. Sensibilidad Ambiental Fotovoltaica del MITECO (`WMS` + `ind_15_cam_sant` / `ind_4_zpa`)

El Ministerio para la Transición Ecológica (**MITECO**) publica una **Zonificación Ambiental Orientativa para Energía Fotovoltaica** que clasifica el territorio en 5 niveles (`GRAY_INDEX` de **`0 = Máxima (no recomendado)`** hasta **`4 = Baja`**). No es una prohibición automática por sí sola, pero alerta de conflictos ambientales relevantes y condiciona la tramitación ambiental.

### A. Muestreo puntual ráster WMS (`ea_clasificacion_energia_fotovoltaica`)
Se muestrearon **5 puntos interiores** dentro de la parcela en `EPSG:25830`:

| Punto de Muestreo | Coordenadas (`EPSG:25830`) | Estado | `GRAY_INDEX` | Clasificación Oficial | Índice Numérico |
| :--- | :--- | :---: | :---: | :--- | ---: |
| `centroide` | `X=698.112,93`, `Y=4.424.304,50` | `OK` | `4` | **Baja** | 9.470,0 |
| `cuadrante_ne` | `X=698.168,55`, `Y=4.424.334,67` | `OK` | `0` | **Máxima (no recomendado)** | 0,0 |
| `cuadrante_nw` | `X=698.102,85`, `Y=4.424.309,92` | `OK` | `4` | **Baja** | 9.470,0 |
| `cuadrante_sw` | `X=698.057,38`, `Y=4.424.274,38` | `OK` | `4` | **Baja** | 9.470,0 |
| `cuadrante_se` | `X=698.123,34`, `Y=4.424.299,25` | `OK` | `4` | **Baja** | 9.470,0 |

* **Peor índice detectado en parcela:** `GRAY_INDEX = 0` (**Máxima (no recomendado)**).

### B. ¿Por qué sube a Sensibilidad Máxima? Indicadores Vectoriales WFS (`ea_indicador_excl_ftv` y `ea_indicador_pond_ftv`)
Al cruzar las capas vectoriales que explican el mapa del MITECO descubrimos el motivo exacto:
* **Capa de indicadores de exclusión (`evaluacionambiental:ea_indicador_excl_ftv`):** Solapa **2.446,72 m²** (35,69 %). Se activa el indicador **`ind_15_cam_sant`** (*Caminos históricos / culturales / jacobeos contemplados en la metodología de exclusión orientativa del MITECO*).
* **Capa de indicadores ponderados (`evaluacionambiental:ea_indicador_pond_ftv`):** Solapa **6.854,64 m²** (100,00 %). Se activa el indicador **`ind_4_zpa`** (*Zonas de Protección para la Alimentación de aves necrófagas — ZPA*).
* **Conclusión del criterio (🔴 `NO_GO`):** Sensibilidad Máxima (GRAY_INDEX=0) con indicador WFS de exclusión coincidente (ind_15_cam_sant).

---

## 4. Biodiversidad y Espacios Protegidos (`Red Natura 2000`, `ENP`, `IBAs`, `Humedales`)

La **Red Natura 2000** es la red ecológica europea de conservación de la biodiversidad (regulada en España por la **Ley 42/2007**). Incluye los **LIC / ZEC** (Lugares de Importancia Comunitaria / Zonas de Especial Conservación para hábitats) y las **ZEPA** (Zonas de Especial Protección para las Aves).

* **Red Natura 2000 (`RN2000:rn2000_2024` y espejo autonómico `ms:IVM.RN2000`):** Solape directo dentro de la parcela de **0,00 m²** (`0,00 %`). Sin embargo, el espacio protegido **LIC/ZEC `Alt Palància` (`ES5223005`)** (26.281,87 ha) se encuentra a tan solo **8,07 metros** del linde de la parcela (`<= 500 m`).
  * **Implicación práctica:** Aunque los paneles no pisen físicamente el LIC, al estar casi colindante (`8,07 m`), la ley obliga a realizar un **Estudio / Evaluación de Repercusiones sobre Red Natura 2000** (ruido de obra, polvo, escorrentía, efecto barrera o reflejo).
* **Espacios Naturales Protegidos (`ENP:enp_2024` / `ms:IVM.ENP`):** Sin elementos detectados en el radio de 2.000 m.
* **Áreas Importantes para las Aves (`espacios_protegidos:ibas`):** Sin elementos detectados en el radio de 2.000 m.
* **Zonas Húmedas (`ms:IVM.Humedales`):** Sin elementos detectados en el radio de 2.000 m.

---

## 5. Hidrología e Inundabilidad (`DPH`, `SNCZI` y `PATRICOVA`)

Antes de construir una planta solar es obligatorio comprobar que no invadimos el lecho de un río o barranco (**Dominio Público Hidráulico — DPH**), su banda de control de 100 metros (**Zona de Policía** de la Confederación Hidrográfica) ni zonas inundables:
* **SNCZI (Sistema Nacional de Cartografía de Zonas Inundables, MITECO):** Mapea las zonas de flujo preferente (`ZFP`) y láminas de avenida para periodos de retorno de **10, 100 y 500 años** (`Q10`, `Q100`, `Q500`).
* **PATRICOVA (Plan de Acción Territorial sobre Riesgo de Inundación de la Comunitat Valenciana):** Clasifica la peligrosidad oficial valenciana de nivel **1 (máxima)** a **6 (mínima)** más la **peligrosidad geomorfológica** (vaguadas y barrancos de fondo plano, nivel 7).

| Capa Oficial Consultada | Organismo | Entidades en 2.000 m | Resultado sobre Parcela | Veredicto |
| :--- | :--- | ---: | :--- | :---: |
| `agua:DPH_Deslindado` | MITECO | 0 | Sin elementos detectados en el radio de 2.000 m | 🟢 **GO** |
| `agua:DPH_Estimado` | MITECO | 0 | Sin elementos detectados en el radio de 2.000 m | 🟢 **GO** |
| `agua:ZI_Laminas_ZFP` | MITECO | 0 | Sin elementos detectados en el radio de 2.000 m | 🟢 **GO** |
| `agua:Zi_laminas_q10` | MITECO | 0 | Sin elementos detectados en el radio de 2.000 m | 🟢 **GO** |
| `agua:Zi_laminas_q100` | MITECO | 0 | Sin elementos detectados en el radio de 2.000 m | 🟢 **GO** |
| `agua:Zi_laminas_q500` | MITECO | 0 | Sin elementos detectados en el radio de 2.000 m | 🟢 **GO** |
| `agua:rios_mdt100` | MITECO | 0 | Sin elementos detectados en el radio de 2.000 m | 🟢 **GO** |
| `ms:IVR.Inundacion` | GVA_ICV | 5 | 0,00 m² solape (elemento más próximo a **1.065,06 m**) | 🟢 **GO** |
| `ordenacion_territorial/MapServer/4 (PATRICOVA Peligrosidad 1)` | GVA_ICV | 0 | Sin elementos detectados en el radio de 2.000 m | 🟢 **GO** |
| `ordenacion_territorial/MapServer/5 (PATRICOVA Peligrosidad 2)` | GVA_ICV | 0 | Sin elementos detectados en el radio de 2.000 m | 🟢 **GO** |
| `ordenacion_territorial/MapServer/6 (PATRICOVA Peligrosidad 3)` | GVA_ICV | 0 | Sin elementos detectados en el radio de 2.000 m | 🟢 **GO** |
| `ordenacion_territorial/MapServer/7 (PATRICOVA Peligrosidad 4)` | GVA_ICV | 0 | Sin elementos detectados en el radio de 2.000 m | 🟢 **GO** |
| `ordenacion_territorial/MapServer/8 (PATRICOVA Peligrosidad 5)` | GVA_ICV | 0 | Sin elementos detectados en el radio de 2.000 m | 🟢 **GO** |
| `ordenacion_territorial/MapServer/9 (PATRICOVA Peligrosidad 6)` | GVA_ICV | 0 | Sin elementos detectados en el radio de 2.000 m | 🟢 **GO** |
| `ordenacion_territorial/MapServer/10 (PATRICOVA Peligrosidad Geomorfológica)` | GVA_ICV | 5 | 0,00 m² solape (elemento más próximo a **1.065,06 m**) | 🟢 **GO** |
| `ordenacion_territorial/MapServer/3 (Red de Cauces PATRICOVA)` | GVA_ICV | 41 | 0,00 m² solape (elemento más próximo a **696,84 m**) | 🟢 **GO** |

* **Resultado:** Todos los cauces y zonas geomorfológicas están muy alejados (más de 100 m de Zona de Policía), por lo que el riesgo hidrológico e inundabilidad es **`GO`**.

---

## 6. Vías Pecuarias y Verificación Oficial de la `Cañada de Benabal`

Las **Vías Pecuarias** (*cañadas, cordeles, veredas y coladas*) son bienes de dominio público protegidos por la **Ley 3/1995** (estatal) y la **Ley 3/2014** (Comunitat Valenciana). Son **inalienables e imprescriptibles**: aunque en el campo parezcan un camino rural sin vallar, no se pueden ocupar con paneles solares y tienen anchuras legales fijadas por ley (**Cañada = 75 m** / 37,5 m por lado; **Cordel = 37,5 m** / 18,75 m; **Vereda = 20 m** / 10 m).

En la Fase 0, OpenStreetMap nos dio un aviso de proximidad (`69,07 m`) de la `Cañada de Benabal`. Al cruzar ahora las capas oficiales (`vias_pecuarias:rgvp_2024` estatal e `ICV MapServer/9` autonómica, deduplicadas priorizando la ficha oficial valenciana), **resuelves la duda al 100 %**:

* **Confirmación oficial (`canada_de_benabal_verified = True`):** Verificada en ICV MapServer/9 como 'Cañada de Benabal' (Cañada, anchura legal 75.0 m / semiancho 37.50 m). Distancia al trazado oficial: 70.33 m (distancia a banda legal: 32.84 m). No solapa con la parcela (0,00 m² de afección).
* **Solape de la banda legal con la parcela:** **0,00 m²**.

| Vía Pecuaria en `< 2.000 m` (Deduplicada) | Categoría | Anchura Legal (Semiancho) | Dist. al Eje Oficial | Dist. a Banda Legal | Solape Parcela |
| :--- | :--- | ---: | ---: | ---: | ---: |
| **Cañada de Benabal** | Cañada | 75,0 m (±37,50 m) | 70,33 m | **32,84 m** | 0,00 m² |
| **Colada de Monleon** | Colada | 8,0 m (±4,00 m) | 409,69 m | **405,69 m** | 0,00 m² |
| **Paso de la Losa** | Colada | 10,0 m (±5,00 m) | 973,03 m | **968,04 m** | 0,00 m² |
| **Cordel de Aragón** | Cordel | 37,5 m (±18,75 m) | 1.009,41 m | **990,67 m** | 0,00 m² |
| **Colada del Corral del Calvo** | Colada | 7,0 m (±3,50 m) | 1.314,78 m | **1.311,28 m** | 0,00 m² |
| **Cañada Real de Benabal** | Cañada | 75,0 m (±37,50 m) | 1.372,52 m | **1.335,04 m** | 0,00 m² |
| **Paso de los Balsares** | Cordel | 37,5 m (±18,75 m) | 1.475,85 m | **1.457,12 m** | 0,00 m² |

---

## 7. Urbanismo y Planeamiento Municipal (`SNU-P` vs. `SNU-C` en TORAS)

En la Comunitat Valenciana, el planeamiento urbanístico municipal (**PGOU**) divide el suelo rural en:
* **`SNU-C` (Suelo No Urbanizable Común):** Suelo rústico ordinario donde, en principio, las plantas solares pueden tramitarse si cumplen el resto de requisitos sectoriales.
* **`SNU-P` (Suelo No Urbanizable Protegido):** Suelo rústico sujeto a protección especial (forestal, ambiental, cauces o carreteras) donde la implantación solar está restringida o prohibida salvo desclasificación expresa.

El cruce con el servicio oficial **`ms:Planeamiento.Clasificacion` / `Zonificacion`** de la Generalitat Valenciana arroja el siguiente desglose exacto dentro de la parcela:

* **Torás** (exp. `20180054`): **`SNU-P`** / **`ZRP-NA-MU`** (Zona rural protegida municipal (forestal, paisajística, medioambiental) — *Protección forestal*) → **4.857,37 m²** (70,86 %)
* **Viver** (exp. `20170231`): **`SNU-C`** / **`ZRC-FO`** (Zona rural común forestal) → **1.967,91 m²** (28,71 %)
* **Torás** (exp. `20180054`): **`SNU-P`** / **`ZRP-CR`** (Zona rural protegida carreteras — *CV-236;Toras circular*) → **29,35 m²** (0,43 %)

* **Superficie urbanísticamente incompatible (`SNU-P` / Urbano):** **4.886,73 m²** (**71,29 %**) sobre **6.854,64 m²** totales clasificados en WFS (veredicto urbanístico: **`CONDICIONADO`**).
* **Detalle técnico GIS interesante:** Aunque el Catastro ubica el 100 % de la parcela en **TORAS (`12114`)**, la cartografía del PGOU en el WFS autonómico tiene un ligero desplazamiento en el límite municipal con **Viver** (`12140`), haciendo que una franja del borde recaiga geométricamente en esa capa vecina. Por ello, es imprescindible solicitar un **Certificado de Compatibilidad Urbanística al Ayuntamiento de TORAS**.
* **Suelo Urbano / Urbanizable (`ms:IVM.Urbano`):** Sin elementos detectados en el radio de 2.000 m.

---

## 8. Análisis Forestal Combinado (`IVM.Montes`, `MFE25`, `MFE50`, `PATFOR`) y Subparcela `b`

Este punto resuelve la segunda gran alerta de la Fase 0 (**subparcela catastral `b`, `MM — PINAR MADERABLE`, 1.402 m²**) comparando el Catastro frente a la cartografía forestal oficial estatal y autonómica:

1. **Catálogo municipal de montes (`ms:IVM.Montes` — Infraestructura Verde Municipal):** La cartografía de Infraestructura Verde Municipal en TORAS cataloga **6.854,64 m²** (**100,00 %** de la parcela) dentro de la capa **`IVM-MON` (*Masas forestales / Montes*)**.
2. **Mapa Forestal de España 1:25.000 (`mfe25:mfe25_uso`, estatal IEPNB):** Solapa **1.391,79 m²** (20,30 %). Clasificación oficial intersectada: **`Superficies arboladas quemadas (Monte arbolado temporalmente sin cobertura. Incendios)`**.
   * *¿Qué implica legalmente una superficie forestal quemada?* Tanto la **Ley 43/2003 de Montes** estatal como la **Ley 3/1993 Forestal de la Comunitat Valenciana** prohíben terminantemente el cambio de uso de terrenos forestales incendiados durante al menos **30 años** (un incendio no "desclasifica" el monte ni lo vuelve suelo agrícola).
3. **Mapa Forestal `MFE50` (`forestal/MapServer/41`, GVA):** Solapa **1.394,32 m²** (20,34 %). Masa forestal descrita: **`Coníferas — Pinares de pino carrasco (Pinus halepensis) (Monte arbolado. Bosque de plantaciones)`**.
4. **Montes Públicos y Catalogados (`propiedad_montes_2025`, `ms:IVR.Montes`, `forestal/MapServer/25`):** **0,00 m²** dentro de la parcela (no es monte público); Monte `LAS CAMBRAS` (`CS3039`, AYUNTAMIENTO) a **35,33 m**.
5. **Terrenos Forestales Estratégicos PATFOR (`ms:IVR.TFEPATFOR`):** Sin elementos detectados en el radio de 2.000 m.
6. **Masas Forestales Conselleria (`forestal/MapServer/49`):** 0,00 m² solape (elemento más próximo a **1.361,79 m**).

* **Unión forestal total combinada (Estatal + GVA sin doble conteo):** **6.854,64 m²** (**100,00 %**).
* **Indicador `scale_discrepancy_warning`:** `False` *(Este aviso se activa cuando las capas forestales GVA marcan 0 m² frente al pinar catastral; aquí las capas GVA suman 6.854,64 m² dentro de la finca)*.

---

## 9. Patrimonio Cultural, Paisaje y Conectividad Territorial

| Capa Autonómica (GVA / ICV) | Entidades en 2.000 m | Resultado sobre Parcela | Veredicto |
| :--- | ---: | :--- | :---: |
| `ms:IVM.CulturalPol` | 0 | Sin elementos detectados en el radio de 2.000 m | 🟢 **GO** |
| `ms:IVR.Cultura.BIC.Entornos` | 0 | Sin elementos detectados en el radio de 2.000 m | 🟢 **GO** |
| `ms:IVM.PaisajePol` | 2 | 0,00 m² solape (elemento más próximo a **313,29 m**) | 🟢 **GO** |
| `ms:IVM.ConectoresPol` | 0 | Sin elementos detectados en el radio de 2.000 m | 🟢 **GO** |
| `ms:IVR.CorredoresTerritoriales` | 0 | Sin elementos detectados en el radio de 2.000 m | 🟢 **GO** |

* No existe ninguna afección sobre **Bienes de Interés Cultural (`BIC`)**, yacimientos arqueológicos ni corredores ecológicos. La unidad paisajística más cercana (La Rocha y Aguamala a **313,29 m**, El Cerro y la Losa / La Atalaya a **411,81 m**) queda fuera de la parcela (**0,00 m²** de solape).

---

## 10. Encuadre Normativo (`EIA RD 445/2023` y `DL 14/2020 + Ley 6/2024`)

### A. Evaluación de Impacto Ambiental Estatal (`Ley 21/2013 modificada por RD 445/2023`)
La normativa estatal distingue tres escenarios según tamaño y ubicación:
* **Anexo I (EIA Ordinaria):** Plantas solares $> 100\text{ ha}$.
* **Anexo II (EIA Simplificada):** Plantas solares $> 5\text{ ha}$ o cualquier superficie que invada directamente **Red Natura 2000** o **ENP**.
* **Exenta por umbral (`EXENTA_UMBRAL_ESTATAL`):** Plantas $\le 5\text{ ha}$ sin solape directo con RN2000/ENP.

En nuestro proyecto (`0,6855 ha <= 5,0 ha` y `rn2000_or_enp_direct_overlap = False`), el encuadre estatal base es **`EXENTA_UMBRAL_ESTATAL`**. Sin embargo, al existir sensibilidad ambiental MITECO elevada (`GRAY_INDEX = 0`), se activa la alerta **`annex_iii_sensitivity_triggered = True`**, lo que faculta al órgano ambiental para exigir igualmente tramitación ambiental simplificada o estudio de repercusiones bajo el **Anexo III**.

### B. Marco Valenciano (`Decreto-ley 14/2020 modificado por Ley 6/2024, PATFOR (D 58/2013), Ley 3/1993 Forestal CV, Ley 3/2014 Vías Pecuarias y PATRICOVA`)
* Regla municipal del 10 % del SNU (DL 14/2020 modificado por Ley 6/2024): la ocupación de la parcela (0.6855 ha) debe computarse dentro del límite máximo de ocupación municipal del 10 % del Suelo No Urbanizable de TORAS (verificación en tramitación municipal/GVA). Aunque la Ley 6/2024 flexibilizó restricciones por capacidad agrológica, mantiene intactas las exclusiones sectoriales vinculantes (forestal/PATFOR, vías pecuarias, cauces/PATRICOVA y RN2000).
* **Autorizaciones e informes sectoriales requeridos en este emplazamiento:**
1. Evaluación de repercusiones sobre Red Natura 2000 / Espacios Protegidos (Ley 42/2007 y órgano ambiental GVA).
2. Informe de compatibilidad urbanística municipal (TORAS) y tramitación territorial DL 14/2020 / Ley 6/2024.
3. Autorización excepcional de cambio de uso forestal / informe vinculante de Conselleria (Ley 3/1993 Forestal CV y PATFOR).
4. Estudio de Integración Paisajística (EIP) y documento ambiental para valoración del Anexo III (Ley 21/2013 y DL 14/2020).

---

## 11. Matriz Final Gate 1 (`Go / Condicionado / No-Go`) y Lectura Práctica

| Criterio Gate 1 | Valor Medido (`EPSG:25830`) | Umbral / Referencia Legal | Veredicto | Justificación Técnica |
| :--- | :--- | :--- | :---: | :--- |
| 1. **Biodiversidad y Espacios Protegidos** | Solape vinculante: 0.00 m² (0.00 %) · Dist. mín.: 8.07 m | Ley 42/2007 y Red Natura 2000 · NO_GO >= 80% · CONDICIONADO < 80% o <= 500 m / IBAs | 🟡 **CONDICIONADO** | Condicionado en Biodiversidad por proximidad de figura vinculante a 8.07 m (<= 500 m). Exige estudio de repercusiones indirectas sobre Red Natura 2000 / hábitats. |
| 2. **Sensibilidad Ambiental MITECO (Orientativa)** | Peor GRAY_INDEX: 0 (Máxima (no recomendado)) · ea_excl_ftv: 2446.72 m² | Zonificación Ambiental MITECO · GO: 3-4 sin ea_excl · CONDICIONADO: 1-2/NODATA/0 solo · NO_GO: 0 + ea_excl | 🔴 **NO_GO** | Sensibilidad ambiental MITECO Máxima (GRAY_INDEX=0) coincidente con indicador WFS de exclusión ea_indicador_excl_ftv (ind_15_cam_sant). |
| 3. **Hidrología e Inundabilidad** | Solape duro: 0.00 m² (0.00 %) · Dist. cauce/DPH: 696.84 m | TRLA (DPH y Zona Policía <= 100 m), SNCZI y PATRICOVA · NO_GO >= 80% duro | 🟢 **GO** | Sin solape con DPH, láminas SNCZI (ZFP/Q10/Q100/Q500) ni PATRICOVA 1-6/Geomorfológica; cauce/DPH más próximo a 696.84 m (> 100 m). |
| 4. **Vías Pecuarias** | Solape banda legal: 0.00 m² · Dist. banda mín.: 32.84 m | Ley 3/1995 y Ley 3/2014 CV · GO: 0 m² y >= 5,0 m · CONDICIONADO: > 0 m² o < 5,0 m · NO_GO >= 80% | 🟢 **GO** | Sin solape con banda legal de vías pecuarias (0,00 m²; distancia mínima 32.84 m >= 5,0 m). Cañada de Benabal verificada oficialmente (banda legal a 32.84 m >= 5,0 m). Nota para Fase 2: considerar las 7 vías pecuarias en < 2.000 m para logística y evacuación. |
| 5. **Urbanismo y Planeamiento (Torás)** | Superficie incompatible (SNU-P/Urbano): 4886.73 m² (71.29 %) | LOTUP / PGOU Torás y DL 14/2020 + Ley 6/2024 · GO: SNU-C · CONDICIONADO < 80% o N/D · NO_GO >= 80% | 🟡 **CONDICIONADO** | Solape parcial incompatible con planeamiento (4886.73 m² / 71.29 % < 80 %, SNU-P protegido forestal/carreteras en Torás frente a resto SNU-C por ajuste de linde municipal). Exige informe de compatibilidad urbanística municipal y verificación bajo PGOU. |
| 6. **Forestal, PATFOR y Subparcela b** | Unión forestal estatal+GVA: 6854.64 m² (100.00 %) · MFE25: 1391.79 m² · GVA: 6854.64 m² | Ley 43/2003, Ley 3/1993 Forestal CV y PATFOR (D 58/2013) · NO_GO >= 80% | 🔴 **NO_GO** | La unión combinada de cartografía forestal oficial (Estatal MFE25/Montes Públicos + GVA IVM.Montes/MFE50/PATFOR) cubre 6854.64 m² (100.00 % >= 80 %) de la parcela [Montes Públicos: 0.00 m²; MFE25: 1391.79 m²; Unión GVA: 6854.64 m²], englobando la subparcela catastral 'b' (PINAR MADERABLE, 1402 m²). Incompatibilidad forestal severa bajo Ley 3/1993 Forestal CV y PATFOR (Decreto 58/2013). |
| 7. **Patrimonio Cultural, Paisaje y Conectividad** | Solape BIC: 0.00 m² (0.00 %) · Otras capas: 0 solape(s) | Ley 4/1998 Patrimonio Cultural CV y Estrategia Territorial CV · NO_GO >= 80% BIC | 🟢 **GO** | Sin solape con BIC, patrimonio cultural, paisaje protegido ni corredores ecológicos (elemento más cercano a 313.29 m). |
| 8. **Encaje EIA y Normativa Valenciana** | EIA: EXENTA_UMBRAL_ESTATAL · Área neta libre: 0.00 m² (0.00 %) | Ley 21/2013 + RD 445/2023 y DL 14/2020 + Ley 6/2024 | 🔴 **NO_GO** | Incompatibilidad territorial absoluta en la situación actual: superficie libre neta = 0.00 m² y veredicto forestal/PATFOR = NO_GO (encuadre EIA estatal: EXENTA_UMBRAL_ESTATAL). No es viable implantar paneles sin desclasificación/autorización sectorial previa o cambio de emplazamiento. |

### Condiciones y Seguimiento hacia la Fase 2
1. Criterio Biodiversidad: verificar afección indirecta a RN2000 (distancia 8.07 m).
2. Seguimiento Fase 2 (Vías Pecuarias): mantener retranqueo de vallado/zanjas respecto a Cañada de Benabal (banda legal a 32.84 m).
3. Criterio Urbanismo: obtener certificado de compatibilidad urbanística en TORAS para SNU-P/SNU-C.

> **Lectura didáctica del Gate 1 (`NO_GO`):** En desarrollo solar profesional, detectar un **`NO_GO` regulatorio en Fase 1 es un éxito técnico y económico**, porque impide invertir dinero en ingeniería de detalle, tasas de acceso a red y contratos de arrendamiento sobre un suelo que hoy resulta inviable (**100,00 % de exclusión dura**; superficie libre neta = **0,00 m²**). Para continuar el estudio en la Fase 2 como proyecto viable o comparativo, sería necesario cambiar de emplazamiento hacia parcelas agrícolas despejadas en **`SNU-C`** del entorno libres de catalogación forestal y exclusiones vinculantes.

---

## 12. Control de Calidad SDD (`pytest`) y Capas Sin Afección en `2.000 m`

### Capas oficiales sin presencia en el entorno de 2.000 m
* `ENP:enp_2024` (IEPNB — Biodiversidad): *Sin elementos detectados en el radio de 2.000 m*
* `espacios_protegidos:ibas` (IEPNB — Biodiversidad): *Sin elementos detectados en el radio de 2.000 m*
* `agua:DPH_Deslindado` (MITECO — Hidrología): *Sin elementos detectados en el radio de 2.000 m*
* `agua:DPH_Estimado` (MITECO — Hidrología): *Sin elementos detectados en el radio de 2.000 m*
* `agua:ZI_Laminas_ZFP` (MITECO — Hidrología): *Sin elementos detectados en el radio de 2.000 m*
* `agua:Zi_laminas_q10` (MITECO — Hidrología): *Sin elementos detectados en el radio de 2.000 m*
* `agua:Zi_laminas_q100` (MITECO — Hidrología): *Sin elementos detectados en el radio de 2.000 m*
* `agua:Zi_laminas_q500` (MITECO — Hidrología): *Sin elementos detectados en el radio de 2.000 m*
* `agua:rios_mdt100` (MITECO — Hidrología): *Sin elementos detectados en el radio de 2.000 m*
* `ms:IVM.Urbano` (GVA_ICV — Planeamiento y Usos del Suelo): *Sin elementos detectados en el radio de 2.000 m*
* `ms:IVR.TFEPATFOR` (GVA_ICV — Forestal y PATFOR): *Sin elementos detectados en el radio de 2.000 m*
* `ms:IVM.ENP` (GVA_ICV — Biodiversidad y Humedales GVA): *Sin elementos detectados en el radio de 2.000 m*
* `ms:IVM.Humedales` (GVA_ICV — Biodiversidad y Humedales GVA): *Sin elementos detectados en el radio de 2.000 m*
* `ordenacion_territorial/MapServer/4 (PATRICOVA Peligrosidad 1)` (GVA_ICV — Inundabilidad PATRICOVA y Cauces): *Sin elementos detectados en el radio de 2.000 m*
* `ordenacion_territorial/MapServer/5 (PATRICOVA Peligrosidad 2)` (GVA_ICV — Inundabilidad PATRICOVA y Cauces): *Sin elementos detectados en el radio de 2.000 m*
* `ordenacion_territorial/MapServer/6 (PATRICOVA Peligrosidad 3)` (GVA_ICV — Inundabilidad PATRICOVA y Cauces): *Sin elementos detectados en el radio de 2.000 m*
* `ordenacion_territorial/MapServer/7 (PATRICOVA Peligrosidad 4)` (GVA_ICV — Inundabilidad PATRICOVA y Cauces): *Sin elementos detectados en el radio de 2.000 m*
* `ordenacion_territorial/MapServer/8 (PATRICOVA Peligrosidad 5)` (GVA_ICV — Inundabilidad PATRICOVA y Cauces): *Sin elementos detectados en el radio de 2.000 m*
* `ordenacion_territorial/MapServer/9 (PATRICOVA Peligrosidad 6)` (GVA_ICV — Inundabilidad PATRICOVA y Cauces): *Sin elementos detectados en el radio de 2.000 m*
* `ms:IVM.CulturalPol` (GVA_ICV — Patrimonio, Paisaje y Conectividad): *Sin elementos detectados en el radio de 2.000 m*
* `ms:IVR.Cultura.BIC.Entornos` (GVA_ICV — Patrimonio, Paisaje y Conectividad): *Sin elementos detectados en el radio de 2.000 m*
* `ms:IVM.ConectoresPol` (GVA_ICV — Patrimonio, Paisaje y Conectividad): *Sin elementos detectados en el radio de 2.000 m*
* `ms:IVR.CorredoresTerritoriales` (GVA_ICV — Patrimonio, Paisaje y Conectividad): *Sin elementos detectados en el radio de 2.000 m*

### Resumen de Trazabilidad y Artefactos
* **Manifiesto de descargas brutas (`SHA-256`):** [`data/raw/phase1/manifest_phase1.json`](../data/raw/phase1/manifest_phase1.json) (**54 artefactos oficiales** verificados).
* **Zonas de exclusión en `EPSG:25830`:** [`data/processed/phase1_exclusion_zones_epsg25830.geojson`](../data/processed/phase1_exclusion_zones_epsg25830.geojson).
* **Superficie libre neta en `EPSG:25830`:** [`data/processed/phase1_net_buildable_epsg25830.geojson`](../data/processed/phase1_net_buildable_epsg25830.geojson).
* **Mapa interactivo multicapa (`EPSG:4326`):** [`reports/maps/01_afecciones_ambientales.html`](maps/01_afecciones_ambientales.html).
* **Contrato JSON consolidado:** [`data/processed/phase1_summary.json`](../data/processed/phase1_summary.json).
