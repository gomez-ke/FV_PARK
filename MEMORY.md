# MEMORY.md — Memoria Activa a Corto Plazo (Máx. 50 líneas)

## 1. Estado Actual del Proyecto (`FV_DANI`)
- **Estudio integral completado (Fases 0–4):** `SPEC-00`, `SPEC-01`, `SPEC-02`, `SPEC-03` y `SPEC-04-modelo-financiero` — **`279/279` tests `pytest` en verde**.
- **Decisiones vigentes:** `B1` descartado; evaluación técnico-económica sobre **`B2`** (`B2_FIXED` vs. `B2_TRACKER`) conservando trazabilidad al bloqueo heredado `Gate 1 = NO_GO`.
- **Siguiente paso opcional:** Revisión de informes/gráficas o re-enfoque real hacia parcela agraria `SNU-C` sin catalogación forestal (y/o agrupación o autoconsumo local sin línea MT `3 km`).

## 2. Síntesis de Gates Fases 0–3 (`12114A002001050000QP` — Torás, Castellón)
- **Fase 0 (`Gate 0 = NO_GO` por tamaño):** `0,6855 ha`, pend. `5,17 %` (`SE`), acceso `3,82 m` (`Carretera de la Estación`).
- **Fase 1 (`Gate 1 = NO_GO` vinculante):** `0,00 m²` libres (`IVM.Montes` `100 %`, `MFE25`/`MFE50` subparcela `b`, MITECO `GRAY_INDEX=0`; `RN2000` a `8,07 m`; `Cañada de Benabal` banda a `32,84 m`).
- **Fase 2 (`Gate 2`: técnico `CONDICIONADO`, global `NO_GO`):** `B2` neto `3.496,78 m²`; línea MT a **`3.004,09 m`**; capacidad `i-DE`/`REE` `CONSULTA_PORTAL_REQUERIDA`.
- **Fase 3 (`Gate 3`: técnico `CONDICIONADO`, global `NO_GO`):** `pvlib 0.16.1` (`8.760 h`, `27` supuestos `assumption_not_datasheet`): `B2_FIXED` (`203,00 kWp`, `P50 = 352,49` / `P90 = 327,72 MWh`, `PR 84,44 %`), **`B2_TRACKER`** (`211,12 kWp`, `P50 = 412,03` / `P90 = 382,60 MWh`, `PR 84,95 %`, `30` años `P50 = 11.587,26` / `P90 = 10.953,72 MWh`).

## 3. Resultados Verificados de Fase 4 (`SPEC-04` — `30` años, `WACC 7,5 %`, promotor familiar: alquiler `0 €/año`)
- **Venta a red `PPA` (`P50`, línea MT `3,00 km` = `46,5 %–49,7 %` del CAPEX):**
  - `B2_FIXED` (`392.437 €`, OPEX1 `7.586 €`): `LCOE = 130,85 €/MWh`, `VAN = -320.507 €`, `TIR = -5,07 %` (`Payback = N/A`).
  - `B2_TRACKER` (`419.956 €`, OPEX1 `9.084 €`): `LCOE = 123,03 €/MWh`, `VAN = -338.183 €`, `TIR = -4,83 %`; Monte Carlo (`N=5.000`, `seed=42`): `VAN P50 = -354.195 €`, **`P(VAN > 0) = 0,00 %`** → **`financial_phase4_verdict = NO_GO`** (`5/5 NO_GO`).
- **Sensibilidad `AUTOCONSUMO_LOCAL` (`P50`, sin línea MT `3,00 km`, `0 %` IVPEE autoconsumido):**
  - `B2_FIXED` (`194.554 €`, OPEX1 `6.386 €`): `LCOE = 92,68 €/MWh`, `VAN = +127.978 €`, `TIR = +13,36 %`.
  - **`B2_TRACKER` (`222.073 €`, OPEX1 `7.884 €`):** `LCOE = 92,51 €/MWh`, **`VAN = +150.419 €`** (`+126.633 €` en `P90`), **`TIR = +13,52 %`**, *Payback* `7,46 / 11,09` años; Monte Carlo: **`P(VAN > 0) = 98,14 %`** → **`self_consumption_sensitivity_verdict = GO`** (`5/5 GO`).
- **Veredicto Global Consolidado (`Gate 4`):** **`NO_GO`** (bloqueo ambiental Fase 1 + inviabilidad venta a red con línea MT `3 km`).

## 4. Artefactos Activos de Fase 4
- Resúmenes y manifiesto: `data/processed/phase4_summary.json`, `phase4_inputs_manifest.json` (`17` `SHA-256`), `12` CSV `phase4_cashflows_*.csv`, `phase4_montecarlo_samples.csv`.
- Informe y figuras: `reports/04_informe_fase4.md` y `reports/figures/04_{desglose_capex_lcoe_b2,flujos_caja_acumulados_30a,sensibilidad_tornado_van,montecarlo_van_distribucion}.png`.
