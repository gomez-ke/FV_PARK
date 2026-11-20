# Descomposición de Tareas (`tasks.md`) — `SPEC-02-red-recurso-layout`

Las tareas siguen el grafo de dependencias indicado abajo (permitiendo **ejecución paralela real** entre la rama `T2.2 -> T2.3`, la rama `T2.4` y la rama `T2.5` una vez completada `T2.1`) y tienen **alcance de ficheros estrictamente aislado (`Owned Files`)** para trabajar mediante TDD (`@pytest.mark.rf("RF-02X")`) sin colisiones ni regresiones sobre los 49 tests existentes de Fase 0 y Fase 1.

```text
T2.1 ──┬──▶ T2.2 (Retranqueos B1/B2) ──▶ T2.3 (Layout Fija vs. Seguidor) ──┐
       ├──▶ T2.4 (Recurso Solar PVGIS v5.3 + TMY 8760 h)                   ├──▶ T2.6 (Gate 2 + Manifest) ──▶ T2.7 (Mapa + Informe)
       └──▶ T2.5 (Red OSM + GVA 2601 + Corredor + Capacidad)               ┘
```

---

### Tarea T2.1: Contratos Pydantic Fase 2, Configuración YAML Retrocompatible e Inicialización de Subpaquete (`RF-020`–`RF-025`)
- **Depends on:** Ninguna
- **Requisitos cubiertos:** Contratos de datos y parametrización base para `RF-020`, `RF-021`, `RF-022`, `RF-023`, `RF-024`, `RF-025`.
- **Owned Files (Archivos exclusivos de esta tarea):**
  - `src/fv_dani/schemas.py`
  - `src/fv_dani/engineering/__init__.py`
  - `config/project_params.yaml`
  - `config/wfs_wms_catalog.yaml`
  - `tests/test_rf020_schemas_and_config.py`
- **Descripción de implementación (TDD):**
  1. Escribir primero `tests/test_rf020_schemas_and_config.py` con marcadores `@pytest.mark.rf("RF-020")`, `@pytest.mark.rf("RF-021")`, `@pytest.mark.rf("RF-022")`, `@pytest.mark.rf("RF-023")`, `@pytest.mark.rf("RF-024")` y `@pytest.mark.rf("RF-025")` comprobando:
     - Que `src/fv_dani/engineering/__init__.py` expone únicamente docstring y `__all__ = []` sin importar submódulos de `T2.2`–`T2.7`.
     - Que `config/project_params.yaml` y `config/wfs_wms_catalog.yaml` conservan al 100 % todas las claves de Fase 0 y Fase 1 (`audit_harness(REPO_ROOT)` en verde) e incorporan los bloques literales `engineering_phase2`, `services.pvgis` y `services.gva_icv.wfs_fotovoltaicas` definidos en `plan.md` §3.0.
     - Validación de todos los modelos Pydantic v2 de Fase 2 en `schemas.py` (incluyendo `Phase2Summary` con `didactic_report_md_path` e `interactive_map_html_path`), validador simétrico de capacidad en `GridAndEvacuationResult` (rechazo de `available_capacity_mw != None` bajo `CONSULTA_PORTAL_REQUERIDA` y de `available_capacity_mw is None` bajo `VERIFICADA_ARCHIVO_LOCAL`), validación completa en `LayoutScenarioResult` (`n_modules`, `power_kwp`, `power_mwp`, `power_mwac`, `dc_ac_ratio`, `tracker_max_tilt_deg`), `tmy_hours_count == 8760` y `12` meses en `PvgisPvcalcSummary`.
  2. Actualizar `config/project_params.yaml`, `config/wfs_wms_catalog.yaml`, `src/fv_dani/schemas.py` y crear `src/fv_dani/engineering/__init__.py` hasta que los tests pasen en verde.
- **Hecho cuando:**
  - Existen todos los contratos Pydantic v2 de Fase 2, las nuevas claves YAML y el subpaquete `engineering/`, sin regresiones sobre Fase 0 ni Fase 1.
  - Comando de verificación pasa al 100 %:
    ```bash
    uv run pytest tests/test_rf000_harness.py tests/test_rf020_schemas_and_config.py -v
    ```

---

### Tarea T2.2: Retranqueos Físicos y Envolventes Edificables Netas `B1` y `B2` en `EPSG:25830` (`RF-020`)
- **Depends on:** `T2.1` *(ejecutable en paralelo con `T2.4` y `T2.5`)*
- **Requisitos cubiertos:** `RF-020`
- **Owned Files (Archivos exclusivos de esta tarea):**
  - `src/fv_dani/engineering/setbacks.py`
  - `tests/test_rf020_setbacks.py`
  - `data/processed/phase2_setbacks_epsg25830.geojson`
  - `data/processed/phase2_net_b1_epsg25830.geojson`
  - `data/processed/phase2_net_b2_epsg25830.geojson`
  - `data/processed/phase2_setbacks_summary.json`
- **Descripción de implementación (TDD):**
  1. Escribir primero `tests/test_rf020_setbacks.py` con marcador `@pytest.mark.rf("RF-020")` comprobando:
     - Función pura `compute_net_envelopes_25830` sobre geometría sintética en `EPSG:25830`: detección de dominio público viario `090xx`, balance exacto sin doble conteo (`parcel_gross_area_m2 - boundary_excluded_area_m2 - road_excluded_area_m2 == net_b1.net_area_m2`), y descuento adicional forestal `MFE` en `B2` (`net_b1.net_area_m2 - mfe_forest_excluded_area_m2 == net_b2.net_area_m2`).
     - **Caso límite de polígono neto vacío** cuando los retranqueos superan el ancho de la parcela (`is_empty = True`, `net_area_m2 = 0.0`, exportación de GeoJSON `FeatureCollection` válido con `0` entidades sin excepciones).
     - Rechazo o conversión explícita si entra un GeoDataFrame en `EPSG:4326` (prohibición de cálculo métrico en grados).
     - Integración real sobre `12114A002001050000QP` leyendo `phase1_summary.json` (preservando `phase1_gate1_verdict == NO_GO` y `phase1_net_free_area_m2 == 0.0`), `neighbors_12114A00200105_epsg25830.geojson` (`12114A00209019`), `roads_12114A00200105_epsg25830.geojson` (`Carretera de la Estación` a `3,82 m`), `MFE25`/`MFE50` de Fase 1 y `ovc_dnprc_12114A002001050000QP.json` (`20 m²` edificación agraria), validando contra `SetbacksAnalysisResult`.
  2. Implementar `src/fv_dani/engineering/setbacks.py` (`run_setbacks_analysis`) y generar los artefactos reales en `data/processed/`.
- **Hecho cuando:**
  - Existen los GeoJSON `B1`, `B2` y franjas de retranqueo en `EPSG:25830` junto con `phase2_setbacks_summary.json` validado contra `SetbacksAnalysisResult`.
  - Comando de verificación pasa al 100 %:
    ```bash
    uv run pytest tests/test_rf020_setbacks.py -v
    ```

---

### Tarea T2.3: Dimensionamiento y Comparativa Geométrica de Layout (`Estructura Fija Sur vs. Seguidor 1 Eje N-S`) (`RF-021`)
- **Depends on:** `T2.2` *(ejecutable en paralelo con `T2.4` y `T2.5`)*
- **Requisitos cubiertos:** `RF-021`
- **Owned Files (Archivos exclusivos de esta tarea):**
  - `src/fv_dani/engineering/layout.py`
  - `tests/test_rf021_layout.py`
  - `data/processed/phase2_layout_b1_fixed_epsg25830.geojson`
  - `data/processed/phase2_layout_b1_tracker_epsg25830.geojson`
  - `data/processed/phase2_layout_b2_fixed_epsg25830.geojson`
  - `data/processed/phase2_layout_b2_tracker_epsg25830.geojson`
  - `data/processed/phase2_layout_comparison.json`
- **Descripción de implementación (TDD):**
  1. Escribir primero `tests/test_rf021_layout.py` con marcador `@pytest.mark.rf("RF-021")` comprobando:
     - Exactitud matemática de `compute_min_no_shading_pitch_m` para el **21 de diciembre (`09:00–15:00` hora solar)** a latitud `39,945692°` (`pitch_m > chord_m`, `0 < gcr <= 1`), y **caso límite de ángulo solar mínimo `<= 0°`** (p. ej. latitud polar `70°` -> `ValueError` explícito).
     - Exactitud de `compute_backtracking_critical_angle_deg(gcr)` ($\arccos(\text{gcr})$).
     - Colocación geométrica `place_tables_in_envelope_25830`: huella horizontal proyectada en planta (`cos(28°)` en Fija), reserva CT (`6,0 × 4,0 m`) descontada en `usable_envelope_area_m2`, `gcr = table_chord_m / pitch_m > 0`, todas las mesas `within(usable_envelope)`, strings completos (`n_modules`, `power_mwp`, `power_mwac`, `dc_ac_ratio`), regla determinista de `recommended_layout_id`, y **caso límite de envolvente vacía o demasiado estrecha (`n_tables == 0`, `power_kwp == 0.0`, `dc_ac_ratio == 0.0`, GeoJSON válido vacío)**.
     - Ejecución real sobre las envolventes `B1` y `B2` de `T2.2` exportando los 4 GeoJSON de mesas reales en `EPSG:25830` y `data/processed/phase2_layout_comparison.json` validado con `LayoutComparisonResult`.
  2. Implementar `src/fv_dani/engineering/layout.py` (`run_layout_sizing`) y generar las geometrías reales.
- **Hecho cuando:**
  - Los 4 GeoJSON de layout en `EPSG:25830` y `phase2_layout_comparison.json` existen y validan al 100 % contra `LayoutComparisonResult`.
  - Comando de verificación pasa al 100 %:
    ```bash
    uv run pytest tests/test_rf021_layout.py -v
    ```

---

### Tarea T2.4: Recurso Solar Oficial PVGIS v5.3 (`PVcalc`, `MRcalc 2005–2023`, `printhorizon` y `TMY 8760 h`) (`RF-022`)
- **Depends on:** `T2.1` *(ejecutable en paralelo con `T2.2`/`T2.3` y `T2.5`)*
- **Requisitos cubiertos:** `RF-022`
- **Owned Files (Archivos exclusivos de esta tarea):**
  - `src/fv_dani/engineering/pvgis_client.py`
  - `tests/test_rf022_pvgis.py`
  - `data/raw/phase2/pvgis/`
  - `data/processed/phase2_pvgis_resource.json`
- **Descripción de implementación (TDD):**
  1. Escribir primero `tests/test_rf022_pvgis.py` con marcador `@pytest.mark.rf("RF-022")` comprobando:
     - Parsers puros 100 % offline (`parse_pvgis_pvcalc_json` sobre `outputs.totals.fixed` y `outputs.totals.inclined_axis` con `l_aoi`/`l_spec`/`l_tg`/`l_total` dentro de `totals[key]`, soporte para `l_spec="N/A"` o string numérico y `azimuth="-"` en `inclined_axis`; `parse_pvgis_mrcalc_json` verificando media y desviación estándar interanual; `parse_pvgis_horizon_json`; `parse_pvgis_tmy_json` exigiendo `8.760` horas exactas y rechazando payloads truncados).
     - Manejo de errores HTTP `>= 400`, HTML o JSON de error PVGIS sin cachear basura, lectura offline desde caché + cálculo de `SHA-256` cuando `force_refresh=False` y `tmy_file_path == "data/raw/phase2/pvgis/pvgis_tmy_8760h.json"`.
     - Integración real para `(39.945692, -0.68103)` en PVGIS v5.3 (`PVcalc` óptima, diseño `28°` y seguidor `inclined_axis=1&inclined_axisangle=0`; `MRcalc 2005–2023`; `printhorizon`; `tmy` de `8.760` horas) persistiendo los 6 JSON brutos en `data/raw/phase2/pvgis/` con `SHA-256` y validando `data/processed/phase2_pvgis_resource.json` contra `PvgisSolarResourceResult`.
  2. Implementar `src/fv_dani/engineering/pvgis_client.py` (`run_pvgis_resource_assessment`) y ejecutar la descarga oficial.
- **Hecho cuando:**
  - Los 6 payloads brutos existen en `data/raw/phase2/pvgis/` (incluyendo `pvgis_tmy_8760h.json` de `8.760` horas) con `SHA-256` y `phase2_pvgis_resource.json` valida al 100 %.
  - Comando de verificación pasa al 100 %:
    ```bash
    uv run pytest tests/test_rf022_pvgis.py -v
    ```

---

### Tarea T2.5: Infraestructura Eléctrica (`OSM` + `GVA 2601_Fotovoltaicas`), Corredor de Evacuación y Capacidad (`RF-023`)
- **Depends on:** `T2.1` *(ejecutable en paralelo con `T2.2`/`T2.3` y `T2.4`)*
- **Requisitos cubiertos:** `RF-023`
- **Owned Files (Archivos exclusivos de esta tarea):**
  - `src/fv_dani/engineering/grid_evacuation.py`
  - `tests/test_rf023_grid_evacuation.py`
  - `data/raw/phase2/osm/`
  - `data/raw/phase2/gva_fv/`
  - `data/raw/phase2/capacity/`
  - `data/processed/phase2_grid_infra_epsg25830.geojson`
  - `data/processed/phase2_gva_fv_epsg25830.geojson`
  - `data/processed/phase2_evacuation_corridor_epsg25830.geojson`
  - `data/processed/phase2_grid_evacuation.json`
- **Descripción de implementación (TDD):**
  1. Escribir primero `tests/test_rf023_grid_evacuation.py` con marcador `@pytest.mark.rf("RF-023")` comprobando:
     - `generate_bbox_tiles_4326` asegurando anchura/altura de tesela `<= 0,08°`, **subdivisión recursiva automática en 4 cuadrantes (hasta `0,01°`) cuando `map.json` responda `HTTP 400`** y lectura desde caché offline con `force_refresh=False`.
     - `parse_voltage_kv` (`"20000"`, `"132000;66000"`, `"20 kV"`), clasificación MT/AT (`< 66 kV` / `minor_line` / `cable` -> `line_mt`) y `parse_osm_power_elements` en `EPSG:25830` (deduplicación, filtro `<= 15.000 m`, tesela vacía sin errores y respaldo Overpass ante fallo mock de `map.json`).
     - `discover_gva_fotovoltaicas_layers` extrayendo todos los `<FeatureType><Name>` del XML `GetCapabilities`, normalización `:`/`.`, rechazo de `ExceptionReport` XML y reutilización de `fetch_wfs_gml_layer`/`parse_mapserver_gml_to_gdf` de `ogc_clients.py` con filtro `<= 20.000 m`.
     - Política **Zero-Hallucination de capacidad**: `capacity_status == "CONSULTA_PORTAL_REQUERIDA"` y `available_capacity_mw is None` sin fichero local; ingesta válida (`VERIFICADA_ARCHIVO_LOCAL` con MW obligatorio) vs. rechazo de fichero CSV/JSON corrupto en `capacity/`.
     - Cruce en `EPSG:25830` del corredor preliminar MT/AT contra capas de Fase 1 (`Cañada de Benabal`, `RN2000 Alt Palància`, `IVM.Montes`, viales) y señalización de `exceeds_phase1_2km_buffer = (line_length_m > 2000.0)`.
     - Integración real sobre OSM (`15 km`) y GVA `2601_Fotovoltaicas` (`20 km`) validando contra `GridAndEvacuationResult`.
  2. Implementar `src/fv_dani/engineering/grid_evacuation.py` (`run_grid_and_evacuation_analysis`) y generar los artefactos reales.
- **Hecho cuando:**
  - Todas las descargas OSM y GML GVA `2601_Fotovoltaicas` están cacheadas en `data/raw/phase2/` con `SHA-256`, los 3 GeoJSON en `EPSG:25830` existen y `data/processed/phase2_grid_evacuation.json` valida al 100 % contra `GridAndEvacuationResult`.
  - Comando de verificación pasa al 100 %:
    ```bash
    uv run pytest tests/test_rf023_grid_evacuation.py -v
    ```

---

### Tarea T2.6: Matriz Gate 2, Balance Energético Preliminar, Manifiesto `SHA-256` y `phase2_summary.json` (`RF-024`)
- **Depends on:** `T2.3`, `T2.4`, `T2.5`
- **Requisitos cubiertos:** `RF-024`
- **Owned Files (Archivos exclusivos de esta tarea):**
  - `src/fv_dani/engineering/gate2_matrix.py`
  - `tests/test_rf024_gate2_matrix.py`
  - `data/raw/phase2/manifest_phase2.json`
  - `data/processed/phase2_summary.json`
- **Descripción de implementación (TDD):**
  1. Escribir primero `tests/test_rf024_gate2_matrix.py` con marcador `@pytest.mark.rf("RF-024")` comprobando:
     - `compute_preliminary_energy_estimates` (`fixed_design` + `mrcalc_gii_design.std_pct` para Fija; `tracker_1axis` + `mrcalc_gii_opt.std_pct` para Seguidor; `capacity_factor_pct` sobre `power_kwp`, y manejo seguro de layout con `0 kWp` -> `0,0 MWh/año`).
     - Evaluación determinista de `evaluate_gate2_matrix` en escenarios `GO`, `CONDICIONADO` y `NO_GO` (5 criterios con umbrales exactos de `project_params.yaml`: `max_power_kwp`, `E_y`, distancias MT/AT, corredor `<= 15.000 m` / `exceeds_phase1_2km_buffer`, `required_mwac = recommended_layout.power_mwac`), comprobando la separación explícita entre `inherited_phase1_verdict` (`NO_GO` de Fase 1) y `technical_phase2_verdict`.
     - Ejecución no destructiva `run_gate2_evaluation(repo_root, force_refresh=False)` leyendo `phase0_summary.json`, `phase1_summary.json` y los JSON de `T2.2`–`T2.5` sin modificarlos, consolidando `data/raw/phase2/manifest_phase2.json` (`SHA-256` únicos) y exportando `data/processed/phase2_summary.json` validado contra `Phase2Summary`.
  2. Implementar `src/fv_dani/engineering/gate2_matrix.py` y generar `manifest_phase2.json` y `phase2_summary.json`.
- **Hecho cuando:**
  - `data/raw/phase2/manifest_phase2.json` y `data/processed/phase2_summary.json` existen y validan al 100 % contra `Phase2Summary` sin haber alterado ningún artefacto de Fase 0 ni Fase 1.
  - Comando de verificación pasa al 100 %:
    ```bash
    uv run pytest tests/test_rf024_gate2_matrix.py -v
    ```

---

### Tarea T2.7: Mapa Interactivo Multicapa e Informe Didáctico Obligatorio de Fase 2 (`RF-025`)
- **Depends on:** `T2.6`
- **Requisitos cubiertos:** `RF-025`
- **Owned Files (Archivos exclusivos de esta tarea):**
  - `src/fv_dani/engineering/phase2_reporting.py`
  - `tests/test_rf025_phase2_reporting.py`
  - `reports/maps/02_red_recurso_layout.html`
  - `reports/02_informe_fase2.md`
- **Descripción de implementación (TDD):**
  1. Escribir primero `tests/test_rf025_phase2_reporting.py` con marcador `@pytest.mark.rf("RF-025")` comprobando:
     - `render_phase2_map(phase2_summary, repo_root)` lee únicamente geometrías en `EPSG:25830` (reproyectando a `EPSG:4326` solo al entregar a Folium, sin calcular áreas/distancias en 4326), tolera capas o layouts vacíos y **la ausencia opcional de GeoJSON de Fase 1 en `tmp_path`**, e incluye PNOA, OSM, parcela, retranqueos `B1`/`B2`, mancha `MFE`, layouts Fija vs. Seguidor, CT, red eléctrica OSM/GVA, expedientes PV, corredor de evacuación, `Cañada de Benabal`, `RN2000` y panel resumen Gate 2.
     - `generate_phase2_didactic_report(phase0_summary, phase1_summary, phase2_summary, repo_root)` genera `reports/02_informe_fase2.md` verificando las explicaciones didácticas obligatorias (`AGENTS.md` §1) y trazabilidad numérica exacta a `phase2_summary.json` (B1/B2, pitch solsticio, GCR, `E_y` PVGIS, desviación interanual `MRcalc`, `TMY 8.760 h`, distancias MT/AT, estado `CONSULTA_PORTAL_REQUERIDA` `i-DE`/`REE`, cruzamientos de corredor y doble veredicto Gate 2).
  2. Implementar `src/fv_dani/engineering/phase2_reporting.py` y generar ambos entregables reales.
- **Hecho cuando:**
  - Existen `reports/maps/02_red_recurso_layout.html` y `reports/02_informe_fase2.md` trazables al 100 % a `phase2_summary.json` y la suite completa de tests del proyecto (Fase 0 + Fase 1 + Fase 2) pasa en verde:
    ```bash
    uv run pytest tests/ -v
    ```
