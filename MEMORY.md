# MEMORY.md — Memoria Activa a Corto Plazo (Máx. 50 líneas)

## 1. Estado Actual del Proyecto
- **Fases completadas:** Fase 0 (`SPEC-00`) y Fase 1 (`SPEC-01-urban-ambiental`) — 49/49 tests `pytest` en verde.
- **Siguiente paso:** Decisión del usuario sobre Fase 2 (`SPEC-02`): analizar escenario didáctico hipotético / agrupación con colindantes (`SNU-C` / terrenos agrarios) dado el `NO_GO` legal de Fase 1.

## 2. Ficha Base Verificada de la Parcela (`12114A002001050000QP`)
- **Ubicación:** **Torás** (INE `12114`), **Castellón**, **Comunitat Valenciana** (`EPSG:25830`: `X=698112.93`, `Y=4424304.51`).
- **Superficie / Relieve / Acceso (Fase 0):** `6.854,64 m²` (`0,6855 ha`; frutales `5.433 m²`, pinar `1.402 m²`); pendiente media `5,17 %` (`SE` `155,2°`); `Carretera de la Estación` a `3,82 m`.

## 3. Veredicto Gate 1 y Hallazgos Verificados (Fase 1 — `EPSG:25830`)
- **Veredicto Global Gate 1:** **`NO_GO`** (`hard_exclusion_area_m2 = 6.854,64 m²` / `100 %`; `net_free_area_m2 = 0,00 m²`).
- **Urbanismo (`0702_Planeamiento`):** Torás (`71,29 %`, `4.886,73 m²`) clasifica **`SNU-P`** (`ZRP-NA-MU` protección forestal + `ZRP-CR`); ajuste de borde con PGOU Viver (`28,71 %` `SNU-C` `ZRC-FO`).
- **Forestal (Estatal + GVA):** `ms:IVM.Montes` (PGOU Torás) cubre **`100 %` (`6.854,64 m²`)**; `MFE25` (`1.391,79 m²`, *superficies arboladas quemadas*) y `MFE50` (`1.394,32 m²`, *Pinus halepensis*) coinciden con subparcela `b`.
- **Sensibilidad MITECO:** Peor `GRAY_INDEX = 0` (*Máxima*) en cuadrante NE por `ind_15_cam_sant` (`35,69 %`, `2.446,72 m²`) + `ind_4_zpa` (`100 %`).
- **Biodiversidad / Agua / Vías Pecuarias:** `RN2000` **LIC/ZEC `Alt Palància`** a **`8,07 m`** (`0,0 m²` solape); SNCZI y PATRICOVA **`0,0 m²`**; **`Cañada de Benabal`** verificada (eje `70,33 m`, banda `32,84 m`, `0,0 m²` solape).
- **EIA (Ley 21/2013 + RD 445/2023):** `EXENTA_UMBRAL_ESTATAL` (`< 5 ha`), con `annex_iii_sensitivity_triggered = True`.

## 4. Artefactos Activos de Fase 1
- Resúmenes JSON: `data/processed/phase1_summary.json` (y `phase0_summary.json`), manifiesto `data/raw/phase1/manifest_phase1.json` (54 hashes).
- Informes y Mapas: `reports/01_informe_fase1.md` (`00_informe_fase0.md`), `reports/maps/01_afecciones_ambientales.html`.
- GeoJSON (`EPSG:25830`): `phase1_exclusion_zones_epsg25830.geojson`, `phase1_net_buildable_epsg25830.geojson`.
