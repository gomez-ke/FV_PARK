# SPEC-00: Bootstrap del Harness SDD y Caracterización Catastral y Física

- **ID:** `SPEC-00-bootstrap-catastro`
- **Fase:** 0 — Inicialización, Validación Catastral, Topografía y Gate 0 Físico
- **Estado:** Borrador (Pendiente de Auditoría SDD)
- **Referencia Catastral Objetivo:** `12114A002001050000QP`
- **CRS Oficial de Trabajo:** `EPSG:25830` (ETRS89 / UTM zone 30N)

---

## 1. Propósito Didáctico y Funcional (El QUÉ y el POR QUÉ)

### 1.1 ¿Por qué existe la Fase 0 en un proyecto solar fotovoltaico?
Antes de invertir recursos en estudios ambientales, solicitudes de punto de conexión a red o ingeniería de detalle, todo promotor renovable ejecuta una **criba física preliminar (*Site Identification & Physical Screening* o *Gate 0*)**. Su objetivo es responder con datos oficiales y sin suposiciones a tres preguntas fundamentales:
1. **¿Dónde está exactamente la tierra y cuánto mide de verdad?** En España, la superficie alfanumérica inscrita en el Catastro (o en el Registro de la Propiedad) puede diferir de la superficie geométrica real medida sobre la cartografía vectorial oficial (Directiva INSPIRE). Además, una parcela rústica puede dividirse internamente en varias **subparcelas de cultivo** (olivar, labor, pastos, improductivo) que condicionan tanto el contrato de arrendamiento como la tramitación urbanística.
2. **¿Es el relieve apto para hincar estructuras solares?** Los seguidores solares a un eje (*single-axis trackers*) requieren pendientes suaves (idealmente $< 12\%$, admisible hasta $15\%$ con movimiento de tierras moderado). Pendientes superiores al $20\%$ o una orientación fuertemente Norte penalizan el coste de obra civil (CAPEX), generan sombras entre filas y aumentan el riesgo de erosión.
3. **¿Cómo llegarán los camiones en fase de obra?** Un parque solar requiere el transporte de transformadores pesados, contenedores de inversores y miles de módulos y perfiles de acero. Si la parcela está aislada sin colindancia o cercanía a caminos públicos o carreteras, será necesario negociar servidumbres de paso con vecinos o construir viales nuevos.

### 1.2 Objetivo dentro del Flujo SDD (`FV_DANI`)
Establecer la base verificable de datos físicos de la parcela `12114A002001050000QP` aplicando la **Política de Cero Invención (Zero-Hallucination)**: ningún dato geográfico, municipal, agronómico o topográfico puede ser asumido, sino descargado de las fuentes oficiales españolas (Dirección General del Catastro e Instituto Geográfico Nacional / CNIG), procesado en el sistema métrico oficial **`EPSG:25830`** y persistido de forma trazable.

---

## 2. Requisitos Funcionales (Formato EARS + Criterios de Aceptación)

### `RF-000`: Auditoría del Harness SDD y Gobernanza del Repositorio
- **Declaración (EARS):** **Cuando** se inicialice o audite el entorno del proyecto, el sistema **deberá** verificar que existen la constitución `AGENTS.md`, la memoria activa `MEMORY.md` con un máximo estricto de 50 líneas, los catálogos de configuración (`config/project_params.yaml` y `config/wfs_wms_catalog.yaml`) y la estructura de directorios de datos (`data/raw/`, `data/processed/`, `reports/maps/`, `specs/`).
- **Por qué:** Garantiza que todos los agentes trabajan bajo las mismas reglas de trazabilidad, unidades explícitas y ventana de memoria acotada sin degradación de contexto.
- **Criterios de Aceptación (`Given / When / Then`):**
  - **Given** el directorio raíz del repositorio `/home/kev/Projects/FV_DANI`,
  - **When** se ejecuta el validador de gobernanza del harness,
  - **Then** confirma que `AGENTS.md` existe, `MEMORY.md` tiene $\le 50$ líneas, `config/project_params.yaml` define `cadastral_reference == "12114A002001050000QP"` y `crs_metric == "EPSG:25830"`, y las carpetas de artefactos están presentes y accesibles.
- **Casos Límite (Edge Cases):**
  - Si `MEMORY.md` supera las 50 líneas (por ejemplo, 51 líneas), la validación debe fallar explícitamente indicando el número de líneas excedido.
  - Si falta una clave obligatoria en `config/project_params.yaml` o `config/wfs_wms_catalog.yaml`, debe lanzarse un error de validación estructurado.

---

### `RF-001`: Caracterización Catastral Oficial (Alfanumérica OVC + Geométrica WFS INSPIRE)
- **Declaración (EARS):** **Cuando** se consulte la referencia catastral `12114A002001050000QP`, el sistema **deberá** interrogar tanto el servicio alfanumérico OVC (`Consulta_DNPRC`) como el servicio vectorial WFS INSPIRE de la Dirección General del Catastro, obteniendo y almacenando la ubicación administrativa oficial (provincia, municipio, códigos INE/Catastro y comunidad autónoma), el uso principal, el desglose de subparcelas/cultivos con sus superficies e intensidades productivas, y la geometría poligonal exacta proyectada en `EPSG:25830` junto con su centroide (en `EPSG:25830` y `EPSG:4326`), perímetro, superficie catastral alfanumérica (`m²` y `ha`), superficie geométrica real (`m²` y `ha`) y la discrepancia relativa (`%`) entre ambas.
- **Por qué:** Permite identificar sin ambigüedad dónde se ubica la parcela, qué régimen autonómico le aplica en fases posteriores y cuál es la superficie real disponible frente a la declarada administrativamente.
- **Criterios de Aceptación (`Given / When / Then`):**
  - **Given** la referencia catastral `12114A002001050000QP` (y su código de parcela de 14 caracteres `12114A00200105`),
  - **When** se ejecutan las consultas a OVC y WFS INSPIRE del Catastro,
  - **Then** se guardan las respuestas brutas en `data/raw/catastro/` (`ovc_dnprc_12114A002001050000QP.json` y `wfs_parcel_12114A00200105.gml`), se exporta la geometría procesada en `data/processed/parcel_12114A002001050000QP_epsg25830.geojson`, y se verifica que la geometría es válida (`is_valid`), no vacía, con CRS `EPSG:25830`, área geométrica $> 0$ y discrepancia porcentual calculada respecto a la superficie alfanumérica OVC.
- **Casos Límite (Edge Cases):**
  - Diferencia entre RC de 20 caracteres (inmueble `12114A002001050000QP`) y RC de 14 caracteres (parcela física `12114A00200105` requerida por el `StoredQuery_ID=GetParcel` de INSPIRE).
  - Parcelas compuestas por múltiples subparcelas rústicas o con anillos interiores (enclaves o huecos dentro del polígono GML).
  - Reintentos controlados o manejo de errores HTTP/timeout ante inestabilidad temporal de los servidores de `ovc.catastro.meh.es`.

---

### `RF-002`: Modelo Digital del Terreno (MDT IGN) y Análisis Topográfico en `EPSG:25830`
- **Declaración (EARS):** **Cuando** se disponga del polígono de la parcela en `EPSG:25830`, el sistema **deberá** descargar un recorte oficial del Modelo Digital del Terreno (MDT) del IGN/CNIG vía WCS INSPIRE cubriendo la envolvente de la parcela con un margen mínimo de 250 m, y calcular sobre los píxeles interiores a la parcela las estadísticas altimétricas (cota mínima, máxima, media y desnivel máximo en `m`), las estadísticas de pendiente en porcentaje (`%`) y grados (`°`) (media, mediana, percentil 90 y máxima), la distribución superficial por rangos de pendiente ($<12\%$, $12\text{--}15\%$, $15\text{--}20\%$, $>20\%$) y la orientación dominante del terreno (*aspect* en grados acimutales $0\text{--}360^\circ$ y rumbo cardinal).
- **Por qué:** Cuantifica la aptitud real de la parcela para estructuras solares fijas o con seguidor a un eje e identifica posibles zonas de exclusión topográfica interna ($>20\%$).
- **Criterios de Aceptación (`Given / When / Then`):**
  - **Given** el polígono de la parcela `12114A00200105` en `EPSG:25830`,
  - **When** se descarga el MDT desde el WCS del IGN (`https://servicios.idee.es/wcs-inspire/mdt`) y se ejecuta el análisis topográfico en `EPSG:25830`,
  - **Then** el archivo GeoTIFF bruto queda almacenado en `data/raw/ign/mdt_12114A00200105_epsg25830.tif`, la suma de los porcentajes de área en las 4 bandas de pendiente ($<12\%$, $12\text{--}15\%$, $15\text{--}20\%$, $>20\%$) es igual a $100.0\% \pm 0.1\%$, las cotas están dentro de rangos físicos terrestres válidos en la Península Ibérica ($0\text{ m} \le \text{cota} \le 3500\text{ m}$), y la orientación media se reporta en grados ($0\text{--}360^\circ$) y sector cardinal (`N`, `NE`, `E`, `SE`, `S`, `SW`, `W`, `NW`).
- **Casos Límite (Edge Cases):**
  - Píxeles con valor `NoData` en los bordes del recorte o parcelas pequeñas con pocos centros de píxel interiores (usar `all_touched=True` en la máscara si el número de píxeles estrictamente interiores es insuficiente).
  - Píxeles totalmente planos ($\nabla z = 0$) donde el cálculo trigonométrico de *aspect* es indeterminado: deben excluirse del promedio vectorial circular de orientación.

---

### `RF-003`: Análisis de Colindancia Catastral y Accesos Viarios Cercanos
- **Declaración (EARS):** **Cuando** se evalúe el entorno inmediato de la parcela en `EPSG:25830`, el sistema **deberá** identificar las parcelas catastrales colindantes en un radio/buffer de 100 m (vía WFS INSPIRE del Catastro) y los viales, caminos o carreteras existentes en un entorno de hasta 1000 m (vía servicios oficiales IGN/Catastro y/u OpenStreetMap), calculando el número de parcelas que tocan o rodean la finca y la distancia euclídea mínima en metros (`EPSG:25830`) desde el linde de la parcela hasta el acceso viario más próximo.
- **Por qué:** Determina si existe acceso directo desde camino público para maquinaria de obra o si será necesario constituir servidumbres de paso sobre parcelas vecinas.
- **Criterios de Aceptación (`Given / When / Then`):**
  - **Given** el polígono de la parcela en `EPSG:25830`,
  - **When** se consultan las parcelas vecinas (buffer 100 m) y la red de caminos/carreteras del entorno,
  - **Then** se persisten las geometrías vecinas y viarias en `data/raw/` / `data/processed/`, se identifica cuántas parcelas son directamente colindantes (distancia $\le 1.0\text{ m}$) y cuántas se hallan en el buffer de 100 m, y se obtiene la distancia mínima `min_access_distance_m >= 0.0` junto con el tipo/nombre de la vía más cercana.
- **Casos Límite (Edge Cases):**
  - Si un camino o vía pública toca o atraviesa el límite de la parcela, la distancia mínima de acceso debe ser `0.0 m` (`direct_road_access = True`).
  - Huecos entre polígonos catastrales que corresponden a dominio público viario no catastrado como parcela (caminos rurales entre polígonos/parcelas).

---

### `RF-004`: Evaluación de Gate 0, Resumen Estructurado y Mapa Interactivo
- **Declaración (EARS):** **Cuando** concluyan los análisis catastral (`RF-001`), topográfico (`RF-002`) y de accesos (`RF-003`), el sistema **deberá** evaluar automáticamente la matriz de decisión **Gate 0 (`GO`, `CONDICIONADO`, `NO_GO`)** según los umbrales de `config/project_params.yaml`, generar el archivo validado `data/processed/phase0_summary.json` y renderizar el mapa interactivo multicapa `reports/maps/00_catastro_topografia.html` (reproyectado a `EPSG:4326` únicamente para visualización web).
- **Por qué:** Consolida todos los hallazgos verificados de la Fase 0 en un único contrato de datos inmutable para las Fases 1 a 5 y ofrece al usuario una inspección visual clara de la parcela, sus vecinas, la ortofoto PNOA y los accesos.
- **Reglas de Negocio del Gate 0:**
  - **Superficie:** Óptima si área bruta apta (con pendiente $\le 20\%$) $\ge 1.5\text{ ha}$; Condicionada si está entre $0.8\text{ ha}$ y $1.5\text{ ha}$; No-Go si es $< 0.8\text{ ha}$.
  - **Topografía:** Óptima si pendiente media $\le 12\%$ y área con pendiente $< 15\%$ es $\ge 70\%$; Condicionada si pendiente media está entre $12\%$ y $20\%$ o exige nivelación/estructura fija adaptada; No-Go si pendiente media $> 20\%$ o área útil con pendiente $\le 20\%$ es $< 0.8\text{ ha}$.
  - **Accesos:** Óptimo si distancia a camino/vial $\le 100\text{ m}$; Condicionado si distancia está entre $100\text{ m}$ y $1000\text{ m}$ (requiere servidumbre/vial de acceso); No-Go si distancia $> 1000\text{ m}$.
  - **Veredicto Global Gate 0:** `NO_GO` si cualquier criterio es No-Go; `CONDICIONADO` si no hay ningún No-Go pero al menos un criterio es Condicionado; `GO` si todos los criterios son Óptimos.
- **Criterios de Aceptación (`Given / When / Then`):**
  - **Given** los resultados validados de `RF-001`, `RF-002` y `RF-003`,
  - **When** se ejecuta el evaluador de Gate 0 y el generador de artefactos de la Fase 0,
  - **Then** se crea `data/processed/phase0_summary.json` cumpliendo estrictamente el esquema Pydantic `Phase0Summary`, y se genera `reports/maps/00_catastro_topografia.html` conteniendo la capa de la parcela objetivo, parcelas colindantes, accesos viarios, marcador con ficha resumen y capas base (Ortofoto PNOA IGN y OpenStreetMap).
- **Casos Límite (Edge Cases):**
  - Prohibición estricta de calcular áreas o distancias en `EPSG:4326` durante la generación del mapa: todas las métricas mostradas en los *tooltips/popups* del HTML deben provenir de los cálculos previos en `EPSG:25830`.
