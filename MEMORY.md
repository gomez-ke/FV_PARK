# MEMORY.md — Memoria Activa a Corto Plazo (Máx. 50 líneas)

## 1. Estado Actual del Proyecto
- **Fases completadas:** Fase 0 (`SPEC-00`), Fase 1 (`SPEC-01-urban-ambiental`) y Fase 2 (`SPEC-02-red-recurso-layout`) — `94/94` tests `pytest` en verde.
- **Siguiente paso:** Fase 3 (`SPEC-03` / `SPEC-04`): **`B1` descartado por el usuario**; evaluar únicamente **`B2`** (`B2_FIXED` vs. `B2_TRACKER`) con simulación horaria `8.760 h` `pvlib` (`TMY` + `MRcalc` P50/P75/P90) y modelo financiero (`CAPEX`, `OPEX`, evacuación `3,00 km`, fiscalidad España, `LCOE`, `VAN`, `TIR`, Monte Carlo).

## 2. Ficha Base y Bloqueo Heredado (`12114A002001050000QP`)
- **Ubicación (`EPSG:25830`):** **Torás** (`12114`), **Castellón**, **Comunitat Valenciana** (`X=698112.93`, `Y=4424304.51`; `Lat 39.945692`, `Lon -0.68103`).
- **Físico (Fase 0):** `6.854,64 m²` (`0,6855 ha`; frutales `5.433 m²`, pinar `1.402 m²`, edif. `20 m²`); pendiente media `5,17 %` (`SE` `155,2°`), altitud `917,02 m`; `Carretera de la Estación` a `3,82 m`.
- **Gate 1 (Fase 1):** **`NO_GO`** (`hard_exclusion = 6.854,64 m²` / `100 %`; `net_free = 0,00 m²`) por `IVM.Montes` (`100 %`), `MFE25`/`MFE50` (`1.391,79`/`1.394,32 m²`) y sensibilidad MITECO `GRAY_INDEX=0` (`ind_15_cam_sant`). `RN2000 Alt Palància` a `8,07 m`; `Cañada de Benabal` banda a `32,84 m`.

## 3. Resultados Verificados de Fase 2 (`SPEC-02` — Estudio Didáctico `EPSG:25830`)
- **Retranqueos (`5 m` linderos, `10 m` viario `12114A00209019`):**
  - `B1` (parcela completa): **`4.159,77 m²`** (`0,4160 ha`, `60,69 %`).
  - `B2` (`B1` menos `MFE25 ∪ MFE50` `1.458,55 m²`): **`3.496,78 m²`** (`0,3497 ha`, `51,01 %`).
- **Layout Preliminar (CT `6×4 m`, strings `14×580 Wp`, solsticio 21-dic `pitch 10,45 m` fija vs. `5,99 m` seguidor `GCR 0,38` / *backtracking* `67,67°`):**
  - `B1_FIXED`: `31` mesas (`251,72 kWp`) · `B1_TRACKER`: `31` mesas (`251,72 kWp`).
  - `B2_FIXED`: `25` mesas (`203,00 kWp`) · **`B2_TRACKER` (rec.)**: `26` mesas (`211,12 kWp` / `0,1759 MWac`, `DC/AC 1,20`).
- **PVGIS v5.3 (`PVGIS-SARAH3` + DEM `915 m`):** Fija óptima (`38°`) `1.603,26 kWh/kWp`; Fija diseño (`28°`) `1.582,93 kWh/kWp` (`398,46`/`321,33 MWh/año`); **Seguidor 1 eje** **`1.919,42 kWh/kWp`** (**`483,16`/`405,23 MWh/año`**, `CF 21,91 %`). `MRcalc 2005–2023`: `GII_opt σ = 3,68 %`, `GII_28° σ = 3,54 %`. `TMY 8.760 h` en `data/raw/phase2/pvgis/pvgis_tmy_8760h.json`.
- **Red Eléctrica (`OSM 15 km` + `GVA 2601 20 km`):** `48` activos OSM (`5` subestaciones, `3` líneas AT, `40` MT) y `22` GVA PV (`PFV Viver` `1,0 MW` en explotación a `4,08 km`). Línea MT a **`3.004,09 m`** (corredor `14` cruzamientos, `> 2 km`, sin `RN2000`/`Benabal`); `SE El Campo 220 kV` a **`4.708,86 m`** (cruza `RN2000` + `Benabal`). Capacidad `i-DE`/`REE`: **`CONSULTA_PORTAL_REQUERIDA`** (`available_capacity_mw = None`).
- **Gate 2:** `inherited_phase1 = NO_GO` | **`technical_phase2 = CONDICIONADO`** (`1 GO`, `4 CONDICIONADO`) | `overall = NO_GO`.

## 4. Artefactos Activos de Fase 2
- Resúmenes y manifiesto: `data/processed/phase2_summary.json`, `data/raw/phase2/manifest_phase2.json` (`72` hashes).
- Informe y mapa: `reports/02_informe_fase2.md`, `reports/maps/02_red_recurso_layout.html`.
- GeoJSON `EPSG:25830`: `phase2_setbacks_*`, `phase2_net_b1/b2_*`, `phase2_layout_*`, `phase2_grid_infra_*`, `phase2_gva_fv_*`, `phase2_evacuation_corridor_*`.
