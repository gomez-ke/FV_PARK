# Descomposición de Tareas (`tasks.md`) — `SPEC-01-urban-ambiental`

Las tareas siguen el grafo de dependencias indicado abajo (permitiendo paralelismo real entre `T1.2` y `T1.3` tras `T1.1`) y tienen **alcance de ficheros estrictamente aislado (`Owned Files`)** para trabajar mediante TDD (`@pytest.mark.rf("RF-01X")`) sin colisiones ni regresiones sobre la Fase 0.

```text
T1.1 ──┬──▶ T1.2 (Estatal MITECO/IEPNB + VP) ──┐
       └──▶ T1.3 (Autonómico GVA/ICV)         ──┴──▶ T1.4 (Gate 1 + Exclusiones) ──▶ T1.5 (Mapa + Informe)
```

---

### Tarea T1.1: Contratos Pydantic Fase 1 y Clientes/Parsers OGC, REST y WMS (`RF-010`, `RF-011`, `RF-012`)
- **Depends on:** Ninguna
- **Requisitos cubiertos:** Contratos de datos e infraestructura de descarga/parseo para `RF-010`, `RF-011`, `RF-012`, `RF-013`, `RF-014`.
- **Owned Files (Archivos exclusivos de esta tarea):**
  - `src/fv_dani/schemas.py`
  - `src/fv_dani/regulatory/__init__.py`
  - `src/fv_dani/regulatory/ogc_clients.py`
  - `tests/test_rf010_schemas_and_ogc_clients.py`
- **Descripción de implementación (TDD):**
  1. Escribir primero `tests/test_rf010_schemas_and_ogc_clients.py` con marcadores `@pytest.mark.rf("RF-010")`, `@pytest.mark.rf("RF-011")` y `@pytest.mark.rf("RF-012")` probando:
     - Validación de todos los modelos Pydantic Fase 1 en `schemas.py` (incluyendo balance de `Gate1Assessment`, `WmsSensitivitySample` con estado `"NODATA"`, `parcel_geojson_path` en `Phase1Summary` y longitud `64` de `sha256` en `RawLayerArtifact`), manteniendo intactos los modelos de Fase 0.
     - Que `src/fv_dani/regulatory/__init__.py` inicializa el subpaquete únicamente con docstring y `__all__ = []` sin re-exportar funciones de `T1.2`–`T1.5`.
     - `parse_geoserver_geojson_to_gdf`: respuesta vacía (`0` features -> `GeoDataFrame` vacío en `EPSG:25830`), reproyección desde `EPSG:4326` con ejes `(Lat, Lon)` invertidos y desde `EPSG:25830` con ejes `(Northing, Easting)` invertidos, y rechazo explícito de `ows:ExceptionReport`.
     - `parse_mapserver_gml_to_gdf`: parseo de GML WFS 1.1.0 ICV vacío (`0` miembros), polígonos/multipolígonos/líneas con normalización de ejes `(Lat, Lon)` o `(Y, X)` y detección de `ServiceExceptionReport`.
     - `parse_esri_json_to_gdf` y `fetch_arcgis_rest_layer`: reconstrucción de `rings` con múltiples polígonos y huecos interiores, `paths` (`LineString`/`MultiLineString`), lanzamiento de error ante `{"error": {...}}`, y **paginación automática ante `exceededTransferLimit: true`** mediante mocks HTTP.
     - `fetch_wms_getfeatureinfo_json`: parámetros exactos `LAYERS`/`QUERY_LAYERS` y **manejo de errores HTTP `>= 400` o XML `ServiceExceptionReport`** (lanzando excepción explícita) frente a respuesta JSON vacía `features: []` (`status="NODATA"`).
     - `compute_sha256` y persistencia atómica de artefactos brutos (`RawLayerArtifact`).
  2. Añadir los modelos Fase 1 a `src/fv_dani/schemas.py` e implementar `src/fv_dani/regulatory/__init__.py` y `src/fv_dani/regulatory/ogc_clients.py` hasta que los tests pasen en verde.
- **Hecho cuando:**
  - Existen todos los contratos Pydantic de Fase 1 y los parsers/clientes probados al 100 % sin dependencias de red en sus tests unitarios.
  - Comando de verificación pasa al 100 % (incluyendo retrocompatibilidad con `RF-000`):
    ```bash
    uv run pytest tests/test_rf000_harness.py tests/test_rf010_schemas_and_ogc_clients.py -v
    ```

---

### Tarea T1.2: Cruce Estatal MITECO / IEPNB, Hidrología SNCZI y Vías Pecuarias (`RF-010`, `RF-011`)
- **Depends on:** `T1.1` *(ejecutable en paralelo con `T1.3`)*
- **Requisitos cubiertos:** `RF-010`, `RF-011`
- **Owned Files (Archivos exclusivos de esta tarea):**
  - `src/fv_dani/regulatory/state_screening.py`
  - `tests/test_rf010_rf011_state_screening.py`
  - `data/raw/phase1/miteco/`
  - `data/raw/phase1/iepnb/`
  - `data/raw/phase1/icv_vias_pecuarias_rest.json`
  - `data/processed/phase1_state_screening.json`
  - `data/processed/phase1_state_layers_epsg25830.geojson`
  - `data/processed/phase1_drove_roads_bands_epsg25830.geojson`
- **Descripción de implementación (TDD):**
  1. Escribir primero `tests/test_rf010_rf011_state_screening.py` con marcadores `@pytest.mark.rf("RF-010")` y `@pytest.mark.rf("RF-011")` comprobando:
     - Lógica unitaria determinista de `compute_layer_intersection_metrics`: solape parcial poligonal, **contacto tangencial (`touches` con `area == 0.0` -> `intersects=False`, `affected_area_m2=0.0`, `min_distance_m=0.0`)**, elemento lineal (`rios_mdt100`) y caso vacío (`min_distance_m is None`).
     - Mapeo WMS MITECO `GRAY_INDEX` (`0=Máxima`..`4=Baja`), tolerancia a muestra parcial `NODATA`, caída a `CONDICIONADO` si el 100 % es `NODATA`, y regla determinista `0` + `ea_indicador_excl_ftv` -> `NO_GO`.
     - Función pura `evaluate_drove_roads_and_benabal`: deduplicación entre `rgvp_2024` e `ICV MapServer/9`, banda legal (`Cañada`=37,5 m, `Cordel`=18,75 m, `Vereda`=10,0 m, poligonal=`0,0 m`) y escenarios con y sin `"BENABAL"`.
     - Integración real en `2.000 m` alrededor de `12114A002001050000QP` para `RN2000:rn2000_2024`, `ENP:enp_2024`, `espacios_protegidos:ibas`, `propiedad_montes:propiedad_montes_2025`, `mfe25:mfe25_uso`, WMS `ea_clasificacion_energia_fotovoltaica` y `ea_energia_fotovoltaica`, WFS `ea_indicador_excl_ftv` y `ea_indicador_pond_ftv` (`sensitivity_indicator_layers`), las 7 capas `agua:*` (incluyendo `agua:rios_mdt100`), `vias_pecuarias:rgvp_2024` e ICV `MapServer/9`, validando contra `StateScreeningResult` y verificando columnas obligatorias en `phase1_state_layers_epsg25830.geojson`.
  2. Implementar `src/fv_dani/regulatory/state_screening.py` y ejecutar `run_state_screening(...)` sobre la parcela real.
- **Hecho cuando:**
  - Todas las respuestas brutas existen en `data/raw/phase1/` siguiendo la convención de nombres con sus `SHA-256`, `data/processed/phase1_state_screening.json` valida con `StateScreeningResult`, y `canada_de_benabal_verified` / `benabal_band_overlap_m2` quedan verificados con datos reales.
  - Comando de verificación pasa al 100 %:
    ```bash
    uv run pytest tests/test_rf010_rf011_state_screening.py -v
    ```

---

### Tarea T1.3: Cruce Autonómico GVA / ICV y Verificación Subparcela `b` (`RF-012`)
- **Depends on:** `T1.1` *(ejecutable en paralelo con `T1.2`, sin leer ningún archivo de `T1.2`)*
- **Requisitos cubiertos:** `RF-012`
- **Owned Files (Archivos exclusivos de esta tarea):**
  - `src/fv_dani/regulatory/gva_screening.py`
  - `tests/test_rf012_gva_screening.py`
  - `data/raw/phase1/gva/`
  - `data/processed/phase1_gva_screening.json`
  - `data/processed/phase1_gva_layers_epsg25830.geojson`
- **Descripción de implementación (TDD):**
  1. Escribir primero `tests/test_rf012_gva_screening.py` con marcadores `@pytest.mark.rf("RF-012")` comprobando:
     - Filtro forestal de `MFE50` (`MapServer/41`) excluyendo usos `Agrícola`/`Artificial` y conservando `Arbolado`/`Forestal`/`Matorral`.
     - Función pura `check_subparcel_b_forestry` (100 % GVA-only) en escenarios sintéticos: (a) con solape oficial GVA (`TFEPATFOR`/`Masas Forestales`/`Montes Conselleria`) y (b) sin solape oficial activando `scale_discrepancy_warning = True` por el uso catastral `MM — PINAR MADERABLE` ($1.402\text{ m}^2$).
     - Respaldo `"NO_DISPONIBLE_EN_WFS_GVA"` cuando `0702_Planeamiento` devuelva 0 polígonos sobre la parcela.
     - Integración real (`2.000 m`, `EPSG:25830`) desde `0702_Planeamiento` (`Clasificacion`, `Zonificacion`), `0701_InfraestructuraVerde` (`IVR.TFEPATFOR`, `IVM.Montes`, `IVR.Montes`, `IVM.Agricolas`, `IVM.Urbano`, `IVM.Planeamiento`, `IVM.RN2000`, `IVM.ENP`, `IVR.Inundacion`, `IVM.Humedales`, `IVM.CulturalPol`, `IVR.Cultura.BIC.Entornos`, `IVM.PaisajePol`, `IVM.ConectoresPol`, `IVR.CorredoresTerritoriales`), REST `forestal/MapServer` (`/25`, `/49`, `/41`) y REST `ordenacion_territorial/MapServer` (`/4..10` PATRICOVA y `/3` Cauces, sin consultar el Group Layer `/2`).
     - Validación contra `GvaScreeningResult` y verificación de columnas obligatorias en `phase1_gva_layers_epsg25830.geojson`.
  2. Implementar `src/fv_dani/regulatory/gva_screening.py` (`run_gva_screening`) y ejecutar la consulta real de Comunitat Valenciana.
- **Hecho cuando:**
  - Todas las capas oficiales GVA/ICV brutas están en `data/raw/phase1/gva/` con `SHA-256`, `subparcel_b_forestry_check` resuelve con datos reales la situación autonómica de la subparcela `b`, y `GvaScreeningResult` valida al 100 %.
  - Comando de verificación pasa al 100 %:
    ```bash
    uv run pytest tests/test_rf012_gva_screening.py -v
    ```

---

### Tarea T1.4: Evaluación EIA / Normativa CV, Exclusiones sin Doble Conteo y Matriz Gate 1 (`RF-013`)
- **Depends on:** `T1.2`, `T1.3`
- **Requisitos cubiertos:** `RF-013`
- **Owned Files (Archivos exclusivos de esta tarea):**
  - `src/fv_dani/regulatory/gate1_matrix.py`
  - `tests/test_rf013_gate1_matrix.py`
  - `data/raw/phase1/manifest_phase1.json`
  - `data/processed/phase1_exclusion_zones_epsg25830.geojson`
  - `data/processed/phase1_net_buildable_epsg25830.geojson`
  - `data/processed/phase1_summary.json`
- **Descripción de implementación (TDD):**
  1. Escribir primero `tests/test_rf013_gate1_matrix.py` con marcadores `@pytest.mark.rf("RF-013")` comprobando:
     - `evaluate_eia_thresholds` sobre `gross_parcel_area_ha` en casos $> 100\text{ ha}$ (Anexo I), $> 5\text{ ha}$ (Anexo II), $\le 5\text{ ha}$ con RN2000 (Anexo II) y $\le 5\text{ ha}$ sin RN2000 (`EXENTA_UMBRAL_ESTATAL` + `annex_iii_sensitivity_triggered`).
     - `compute_exclusion_union_and_net_area`: verificación determinista con dos polígonos solapados parcialmente y una línea dentro de una parcela de $10.000\text{ m}^2$, asegurando cero doble conteo, exclusión exclusiva de geometrías poligonales (`area > 0`) y `hard_exclusion_area_m2 + net_free_area_m2 == 10000.0`.
     - Evaluación determinista de los 8 criterios de `evaluate_gate1_matrix` cubriendo escenarios `GO`, `CONDICIONADO` y `NO_GO` (incluyendo cruce combinado de `propiedad_montes_2025` + `mfe25` con capas forestales GVA y `scale_discrepancy_warning`).
     - Ejecución no destructiva `run_gate1_evaluation(repo_root, force_refresh=False)` leyendo los JSON/GeoJSON generados por `T1.2` y `T1.3` sin modificarlos, generando `manifest_phase1.json`, `phase1_exclusion_zones_epsg25830.geojson`, `phase1_net_buildable_epsg25830.geojson` y `phase1_summary.json` (con `parcel_geojson_path` informado) y validando contra `Phase1Summary`.
  2. Implementar `src/fv_dani/regulatory/gate1_matrix.py` y generar los artefactos consolidados del Gate 1.
- **Hecho cuando:**
  - `data/processed/phase1_summary.json` valida al 100 % contra `Phase1Summary`, los GeoJSON de exclusiones (solo polígonos `area > 0`) y superficie neta cumplen sus columnas obligatorias en `EPSG:25830`, y `manifest_phase1.json` consolida todos los `SHA-256`.
  - Comando de verificación pasa al 100 %:
    ```bash
    uv run pytest tests/test_rf013_gate1_matrix.py -v
    ```

---

### Tarea T1.5: Mapa Interactivo de Afecciones e Informe Didáctico Obligatorio de Fase 1 (`RF-014`)
- **Depends on:** `T1.4`
- **Requisitos cubiertos:** `RF-014`
- **Owned Files (Archivos exclusivos de esta tarea):**
  - `src/fv_dani/regulatory/phase1_reporting.py`
  - `tests/test_rf014_phase1_reporting.py`
  - `reports/maps/01_afecciones_ambientales.html`
  - `reports/01_informe_fase1.md`
- **Descripción de implementación (TDD):**
  1. Escribir primero `tests/test_rf014_phase1_reporting.py` con marcadores `@pytest.mark.rf("RF-014")` comprobando:
     - `render_phase1_map(phase1_summary, repo_root)` carga la parcela desde `phase1_summary.parcel_geojson_path` y genera `reports/maps/01_afecciones_ambientales.html` válido con capas PNOA, parcela, exclusiones, superficie neta, entorno `2.000 m` y panel resumen Gate 1.
     - `generate_phase1_didactic_report(phase0_summary, phase1_summary, repo_root)` genera `reports/01_informe_fase1.md` verificando secciones didácticas obligatorias (`AGENTS.md` §1) y trazabilidad numérica exacta desde `data/processed/phase1_summary.json` (área libre neta, veredicto Gate 1, sensibilidad MITECO, `Cañada de Benabal`, subparcela `b` `PINAR MADERABLE`, encuadre EIA + DL 14/2020 / Ley 6/2024).
  2. Implementar `src/fv_dani/regulatory/phase1_reporting.py` y generar ambos artefactos reales.
- **Hecho cuando:**
  - Existen `reports/maps/01_afecciones_ambientales.html` y `reports/01_informe_fase1.md` con datos 100 % reales y trazables, y toda la suite de tests del repositorio (Fase 0 + Fase 1) pasa en verde:
    ```bash
    uv run pytest tests/ -v
    ```
