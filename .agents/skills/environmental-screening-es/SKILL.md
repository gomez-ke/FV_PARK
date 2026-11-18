---
name: environmental-screening-es
description: Cruce espacial con servicios WFS/WMS ambientales y territoriales de España (Red Natura 2000, MITECO sensibilidad renovables, SNCZI inundabilidad/DPH, Vías Pecuarias, Montes y capas autonómicas como IDEV/GVA) y evaluación de matriz Go/No-Go.
---

# Skill: Filtro Ambiental y Urbanístico en España (`environmental-screening-es`)

## Cuándo usar esta Skill
Activar en la **Fase 1 (`SPEC-01`)** para determinar afecciones ambientales, hidrológicas, forestales y urbanísticas sobre la parcela y emitir el dictamen **Go / Condicionado / No-Go**.

## Reglas de Cruce Espacial
1. Reproyectar todas las capas descargadas a `EPSG:25830` antes de calcular intersecciones (`gpd.overlay`) o distancias (`distance`).
2. Para cada capa evaluada, calcular:
   - `intersects`: Booleano indicando solape directo con la parcela.
   - `affected_area_ha` y `affected_pct`: Hectáreas y porcentaje de la parcela afectada.
   - `distance_m`: Distancia mínima en metros desde el borde de la parcela hasta el elemento más cercano (0.0 si intersecta).
   - `status`: `GO`, `CONDICIONADO` o `NO-GO`.
3. Consultar siempre las capas autonómicas de la Comunidad Autónoma verificada en la Fase 0 (ej. IDEV / CartoGVA `terramapas.icv.gva.es` si es Comunitat Valenciana).
