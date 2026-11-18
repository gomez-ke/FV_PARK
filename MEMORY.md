# MEMORY.md — Memoria Activa a Corto Plazo (Máx. 50 líneas)

## 1. Estado Actual del Proyecto
- **Fase completada:** Fase 0 (`SPEC-00-bootstrap-catastro`) — 14/14 tests `pytest` en verde.
- **Siguiente paso:** Fase 1 (`SPEC-01-urban-ambiental`) — Filtro urbanístico y ambiental en Comunitat Valenciana (IDEV/GVA + MITECO).

## 2. Ficha Verificada de la Parcela (`12114A002001050000QP`)
- **Ubicación oficial:** Municipio **TORÁS** (INE `12114`), Provincia **CASTELLÓN**, **Comunitat Valenciana**.
- **Polígono / Parcela / Paraje:** Polígono `002`, Parcela `00105`, Paraje `LLANO` (colinda al norte/oeste con TM de Barracas `12140`).
- **Centroide:** `EPSG:25830` (`X=698112.93`, `Y=4424304.51`) | `EPSG:4326` (`Lon=-0.681030°`, `Lat=39.945692°`).
- **Superficie verificada:** Catastral `6.855,00 m²` (`0,6855 ha`) vs. Geométrica `6.854,64 m²` (`0,6855 ha`, discrepancia `-0,005 %`).
- **Usos/Subparcelas OVC:** Rústico Agrario — Subparcela `a`: Frutales secano (`5.433 m²`), Subparcela `b`: Pinar maderable (`1.402 m²`), Construcción agraria (`20 m²`).

## 3. Topografía (MDT05 IGN) y Accesos Viarios (`EPSG:25830`)
- **Altitud:** Media `917,02 m` (rango `915,78 m` a `918,34 m`, desnivel total `2,56 m`).
- **Pendiente:** Media `5,17 %` (`2,96°`), P90 `9,71 %`, Máxima `14,50 %` (`98,16 %` del área `< 12 %`, `100 %` `< 15 %`).
- **Orientación dominante (Aspect):** `155,20°` (**Sur-Sureste — SE**, óptima).
- **Acceso viario:** Colindancia directa (`3,82 m` al eje) por el oeste con la **Carretera de la Estación (`CV-2395`)**; `Cañada de Benabal` a `69,07 m`.
- **Colindantes:** 8 parcelas tocan linde (`12114A00200104`, `106`, `409`, `411`, vía `9019` en Torás; `12140A03200085`, `86`, `87` en Barracas).

## 4. Dictamen Gate 0 y Hallazgos Clave para Fase 1
- **Topografía y Acceso:** `GO` sobresaliente (llana, orientada al SE y pegada a carretera asfaltada).
- **Superficie individual:** `0,6855 ha` (`< 0,80 ha` umbral utility-scale estándar -> planta pequeña `~300-400 kWp` o agrupación con vecinas).
- **Puntos críticos para Fase 1:** Vigilar subparcela `b` (`Pinar maderable` -> posible PATFOR forestal en GVA) y cercanía a `Cañada de Benabal` (Vía Pecuaria).

## 5. Artefactos Activos Verificados
- Resumen JSON: `data/processed/phase0_summary.json` | Mapa web: `reports/maps/00_catastro_topografia.html`.
- Capas GeoJSON (`EPSG:25830`): `data/processed/parcel_12114A002001050000QP_epsg25830.geojson`, `neighbors_...`, `roads_...`.
