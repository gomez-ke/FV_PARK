# AGENTS.md — Constitución del Repositorio y Flujo SDD (`FV_DANI`)

Este repositorio implementa un estudio de viabilidad integral para un parque solar fotovoltaico sobre la parcela con referencia catastral `12114A002001050000QP` en España, utilizando un stack **100 % Open-Source en Python** y metodología **SDD (Spec-Driven Development)**.

## 1. Propósito Didáctico y Tono de Comunicación
- **Objetivo formativo:** El usuario utiliza este proyecto para aprender ingeniería de desarrollo solar fotovoltaico y desarrollo asistido por IA.
- **Explicaciones claras:** Todo documento, informe o respuesta al usuario debe explicar los conceptos técnicos (GIS, normativa, energía, finanzas, SDD) en lenguaje sencillo, evitando jerga sin explicar.
- **Informe didáctico obligatorio por fase:** Al finalizar y validar cada fase (`Fase 0`, `Fase 1`, `Fase 2`, `Fase 3`, etc.), es obligatorio redactar un informe resumen legible para humanos en `reports/` (`00_informe_fase0.md`, `01_informe_fase1.md`, `02_informe_fase2.md`, `03_informe_fase3.md`...) que recopile todos los resultados verificados de esa fase, explique los conceptos técnicos aplicados y resuma el veredicto del *Gate* correspondiente. Toda `SPEC-XX` futura deberá incluir este entregable como requisito funcional explícito.

## 2. Política de Cero Invención (Zero-Hallucination)
- **Prohibido inventar datos físicos o legales:** Ningún agente puede asumir municipio, provincia, comunidad autónoma, superficie, pendiente, distancia a subestaciones o clasificación del suelo sin haber ejecutado antes una consulta programática a la fuente oficial correspondiente (Catastro INSPIRE/OVC, IGN/CNIG, MITECO, IDEs autonómicas, PVGIS).
- **Trazabilidad:** Todo dato reportado debe provenir de un archivo verificable en `data/raw/` o `data/processed/`.

## 3. Regla de Oro de `MEMORY.md` (Memoria de Corto Plazo <= 50 líneas)
- **Límite estricto:** `MEMORY.md` **NUNCA debe superar las 50 líneas de texto**.
- **Ventana deslizante (Rolling Window):** Solo contiene información relevante a corto plazo según el progreso actual del proyecto (estado activo, últimos hallazgos clave y decisiones vigentes).
- **Poda obligatoria:** Al añadir información reciente de una fase o tarea, se debe resumir o eliminar la información antigua menos relevante (que ya queda persistida en `data/processed/*.json` y en `specs/`).
- **Escritura centralizada:** Los subagentes (`implementer`, `planner`, `reviewer`) leen `MEMORY.md`, pero solo el agente Orquestador Principal actualiza `MEMORY.md` al cerrar una tarea o fase.

## 4. Estándares Geoespaciales (GIS)
- **CRS Oficial de Trabajo:** Todo cálculo de superficie (`m²`, `ha`), distancia (`m`), buffer o pendiente debe realizarse en **`EPSG:25830` (ETRS89 / UTM zone 30N)**.
- **Visualización Web:** Solo para mapas interactivos (`Folium` / GeoJSON web) se reproyectará a `EPSG:4326` (WGS84).
- **Prohibición expresa:** Queda prohibido usar `.area`, `.length` o `.buffer()` sobre geometrías en coordenadas geográficas (grados).

## 5. Flujo SDD (Spec-Driven Development) y Multi-Agente
El trabajo se divide en fases gobernadas por especificaciones en `specs/SPEC-XX-nombre/`:
1. **Planificación (`planner`):** Redacta `spec.md` (requisitos funcionales `RF-XX` y criterios de aceptación), `plan.md` (arquitectura técnica) y `tasks.md` (tareas atómicas con archivos aislados).
2. **Revisión de Spec (`reviewer`):** Audita la especificación antes de escribir código para detectar ambigüedades.
3. **Implementación TDD (`implementer`):** Para cada tarea de `tasks.md`, escribe primero los tests en `tests/` y luego la implementación en `src/fv_dani/` respetando estrictamente los archivos asignados.
4. **Validación Final (`reviewer`):** Ejecuta `uv run pytest` y verifica el cumplimiento `RF` por `RF` con datos reales.

## 6. Convenciones de Código y Entorno Python
- **Gestor de entorno:** Usar siempre `uv` (`uv run pytest`, `uv run python ...`).
- **Estructura de código:** Paquete principal en `src/fv_dani/`, contratos de datos validados con `pydantic` en `src/fv_dani/schemas.py`.
- **Unidades explícitas:** Nombres de variables y campos con sufijo de unidad cuando aplique (`area_ha`, `area_m2`, `slope_pct`, `slope_deg`, `power_mwp`, `power_mwac`, `capex_eur`).
