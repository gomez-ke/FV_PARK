# Descomposición de Tareas (`tasks.md`) — `SPEC-00-bootstrap-catastro`

Las tareas están ordenadas secuencialmente y tienen **alcance de ficheros estrictamente aislado (`Owned Files`)** para que los agentes `implementer` trabajen mediante TDD sin colisionar entre sí.

---

### Tarea T0.1: Contratos Pydantic de Fase 0 y Auditoría del Harness (`RF-000`)
- **Requisitos cubiertos:** `RF-000` (y contratos base para `RF-001` a `RF-004`).
- **Owned Files (Archivos exclusivos de esta tarea):**
  - `src/fv_dani/__init__.py`
  - `src/fv_dani/gis/__init__.py`
  - `src/fv_dani/schemas.py`
  - `tests/test_rf000_harness.py`
- **Descripción de implementación (TDD):**
  1. Escribir primero `tests/test_rf000_harness.py` con marcadores `@pytest.mark.rf("RF-000")` verificando:
     - Que `audit_harness()` valida la existencia de `AGENTS.md`, `MEMORY.md` ($\le 50$ líneas), `config/project_params.yaml` (`cadastral_reference == "12114A002001050000QP"`, `crs_metric == "EPSG:25830"`), `config/wfs_wms_catalog.yaml` y las carpetas de datos.
     - Que si un archivo `MEMORY.md` simulado (`tmp_path`) supera las 50 líneas, `audit_harness()` o `HarnessAuditResult` lanza `ValidationError` / `ValueError`.
     - Que todos los esquemas Pydantic (`CadastralParcelData`, `TopographyMetrics`, `AccessAndAdjacencyMetrics`, `Gate0Assessment`, `Phase0Summary`) están definidos y validan restricciones de rangos y unidades.
  2. Implementar `src/fv_dani/schemas.py` hasta que los tests pasen en verde.
- **Hecho cuando:**
  - Existen todos los modelos Pydantic de la Fase 0 en `src/fv_dani/schemas.py`.
  - Comando de verificación pasa al 100 %:
    ```bash
    uv run pytest tests/test_rf000_harness.py -v
    ```

---

### Tarea T0.2: Cliente Catastro OVC + WFS INSPIRE y Caracterización de Parcela (`RF-001`)
- **Requisitos cubiertos:** `RF-001`
- **Owned Files (Archivos exclusivos de esta tarea):**
  - `src/fv_dani/gis/catastro.py`
  - `tests/test_rf001_catastro.py`
  - `data/raw/catastro/ovc_dnprc_12114A002001050000QP.json`
  - `data/raw/catastro/wfs_parcel_12114A00200105.gml`
  - `data/processed/parcel_12114A002001050000QP_epsg25830.geojson`
- **Descripción de implementación (TDD):**
  1. Escribir primero `tests/test_rf001_catastro.py` con marcadores `@pytest.mark.rf("RF-001")` comprobando:
     - Consulta real y persistencia en `data/raw/catastro/` del JSON alfanumérico OVC (`Consulta_DNPRC`) y del GML vectorial WFS INSPIRE (`GetParcel` para `12114A00200105` en `EPSG:25830`).
     - Extracción exacta de provincia, municipio, código INE, paraje, clase de suelo, uso principal y desglose de subparcelas/cultivos (`SubparcelCrop`).
     - Geometría válida en `EPSG:25830`, cálculo de superficie geométrica (`m²` y `ha`) vs. superficie catastral OVC, discrepancia porcentual, perímetro y centroide en `EPSG:25830` y `EPSG:4326`.
     - Exportación de `data/processed/parcel_12114A002001050000QP_epsg25830.geojson`.
  2. Implementar `src/fv_dani/gis/catastro.py` y ejecutar la adquisición de datos reales.
- **Hecho cuando:**
  - Los archivos brutos y el GeoJSON en `EPSG:25830` existen en disco con datos reales de la parcela `12114A002001050000QP` y validan contra `CadastralParcelData`.
  - Comando de verificación pasa al 100 %:
    ```bash
    uv run pytest tests/test_rf001_catastro.py -v
    ```

---

### Tarea T0.3: Descarga de MDT IGN (WCS INSPIRE) y Análisis Topográfico en `EPSG:25830` (`RF-002`)
- **Requisitos cubiertos:** `RF-002`
- **Owned Files (Archivos exclusivos de esta tarea):**
  - `src/fv_dani/gis/topography.py`
  - `tests/test_rf002_topography.py`
  - `data/raw/ign/mdt_12114A00200105_epsg25830.tif`
- **Descripción de implementación (TDD):**
  1. Escribir primero `tests/test_rf002_topography.py` con marcadores `@pytest.mark.rf("RF-002")` comprobando:
     - Exactitud matemática de la función pura `compute_slope_and_aspect_arrays` sobre una rampa sintética de pendiente conocida ($10\%$ hacia el Sur $\rightarrow 180^\circ$).
     - Descarga real del MDT oficial del IGN vía WCS INSPIRE (`https://servicios.idee.es/wcs-inspire/mdt`, cobertura `Elevacion25830_5`) cubriendo la caja envolvente de la parcela + 250 m de margen en `EPSG:25830`.
     - Enmascarado sobre el polígono de la parcela y obtención de `TopographyMetrics`: cotas mín/máx/media, pendientes media/mediana/P90/máx en `%` y `°`, suma de las 4 bandas de pendiente ($<12\%$, $12\text{--}15\%$, $15\text{--}20\%$, $>20\%$) igual a $100.0\% \pm 0.1\%$, y orientación dominante en grados y rumbo cardinal.
  2. Implementar `src/fv_dani/gis/topography.py` y ejecutar el análisis sobre el MDT real descargado.
- **Hecho cuando:**
  - `data/raw/ign/mdt_12114A00200105_epsg25830.tif` existe en disco en `EPSG:25830` y las métricas reales validan contra `TopographyMetrics`.
  - Comando de verificación pasa al 100 %:
    ```bash
    uv run pytest tests/test_rf002_topography.py -v
    ```

---

### Tarea T0.4: Colindancia, Accesos Viarios, Evaluación Gate 0 y Mapa Interactivo (`RF-003`, `RF-004`)
- **Requisitos cubiertos:** `RF-003`, `RF-004`
- **Owned Files (Archivos exclusivos de esta tarea):**
  - `src/fv_dani/gis/access_and_gate0.py`
  - `tests/test_rf003_rf004_access_gate0.py`
  - `data/raw/catastro/wfs_neighbors_12114A00200105.gml`
  - `data/processed/neighbors_12114A00200105_epsg25830.geojson`
  - `data/processed/roads_12114A00200105_epsg25830.geojson`
  - `data/processed/phase0_summary.json`
  - `reports/maps/00_catastro_topografia.html`
- **Descripción de implementación (TDD):**
  1. Escribir primero `tests/test_rf003_rf004_access_gate0.py` con marcadores `@pytest.mark.rf("RF-003")` y `@pytest.mark.rf("RF-004")` verificando:
     - Descarga e identificación de parcelas colindantes en buffer de 100 m (`EPSG:25830`) y red viaria cercana (caminos/carreteras en radio de 1000 m reproyectados a `EPSG:25830`), calculando `min_access_distance_m` y puntos más cercanos.
     - Evaluación determinista de la función pura `evaluate_gate0` para escenarios `GO`, `CONDICIONADO` y `NO_GO`.
     - Generación de `data/processed/phase0_summary.json` validado con `Phase0Summary.model_validate_json(...)`.
     - Generación del mapa interactivo `reports/maps/00_catastro_topografia.html` con capas PNOA, parcela objetivo, parcelas vecinas, accesos y cuadro resumen.
  2. Implementar `src/fv_dani/gis/access_and_gate0.py` y ejecutar el pipeline completo de la Fase 0.
- **Hecho cuando:**
  - `data/processed/phase0_summary.json` y `reports/maps/00_catastro_topografia.html` existen y toda la suite de tests de la Fase 0 pasa sin errores:
    ```bash
    uv run pytest tests/ -v
    ```
