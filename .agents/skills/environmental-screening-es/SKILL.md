---
name: environmental-screening-es
description: Cruce espacial con servicios WFS/WMS/REST ambientales y territoriales de España (Red Natura 2000, MITECO sensibilidad renovables, SNCZI inundabilidad/DPH, Vías Pecuarias, Montes y capas autonómicas de Comunitat Valenciana ICV/GVA) y evaluación de matriz Go/No-Go.
---

# Skill: Filtro Ambiental y Urbanístico en España (`environmental-screening-es`)

## Cuándo usar esta Skill
Activar en la **Fase 1 (`SPEC-01`)** para determinar afecciones ambientales, hidrológicas, forestales, culturales y urbanísticas sobre la parcela y emitir el dictamen **Go / Condicionado / No-Go**.

## 1. Reglas Geoespaciales Obligatorias
1. Reproyectar todas las capas descargadas a `EPSG:25830` antes de calcular intersecciones (`gpd.overlay`), buffers o distancias (`distance`).
2. Consultar en un entorno mínimo de **2.000 m** alrededor del bounding box de la parcela (`EPSG:25830`) para detectar elementos cercanos aunque no intersecten.
3. Para cada capa evaluada, calcular:
   - `intersects`: Booleano indicando solape directo con la parcela.
   - `affected_area_m2`, `affected_area_ha` y `affected_pct`: Superficie afectada dentro de la parcela.
   - `min_distance_m`: Distancia mínima en metros desde el borde de la parcela hasta el elemento más cercano (`0.0` si intersecta; `None` si no hay elementos en el radio de 2 km).
   - `verdict`: `GO`, `CONDICIONADO` o `NO_GO`.

## 2. Mapeo Verificado de Sensibilidad Ambiental MITECO (Fotovoltaica)
- WMS `ea_clasificacion_energia_fotovoltaica` (`GetFeatureInfo` con `INFO_FORMAT=application/json`, campo `GRAY_INDEX`):
  - `0`: **Máxima (no recomendado)**
  - `1`: **Muy alta**
  - `2`: **Alta**
  - `3`: **Moderada**
  - `4`: **Baja**
- Complementar siempre con consulta WFS a `evaluacionambiental:ea_indicador_excl_ftv` y `evaluacionambiental:ea_indicador_pond_ftv` en `https://gis.miteco.gob.es/geoserver/wfs` para identificar los indicadores exactos que justifican la clasificación.

## 3. Capas Estatales Verificadas (MITECO & IEPNB)
- **MITECO GeoServer WFS** (`https://gis.miteco.gob.es/geoserver/wfs`):
  - `agua:DPH_Estimado`, `agua:DPH_Deslindado`, `agua:Zi_laminas_q10`, `agua:Zi_laminas_q100`, `agua:Zi_laminas_q500`, `agua:ZI_Laminas_ZFP`.
  - `evaluacionambiental:ea_indicador_excl_ftv`, `evaluacionambiental:ea_indicador_pond_ftv`.
- **IEPNB GeoServer WFS** (`https://iepnb.gob.es/geoserver/wfs`):
  - `RN2000:rn2000_2024` (Red Natura 2000: LIC/ZEC/ZEPA).
  - `ENP:enp_2024` (Espacios Naturales Protegidos).
  - `vias_pecuarias:rgvp_2024` (Red General de Vías Pecuarias).
  - `propiedad_montes:propiedad_montes_2025` (Montes Públicos / Catalogados).
  - `espacios_protegidos:ibas` (Áreas Importantes para las Aves).

## 4. Capas Autonómicas Verificadas (Comunitat Valenciana — ICV / GVA)
- **WFS Planeamiento Urbanístico** (`https://terramapas.icv.gva.es/0702_Planeamiento`, WFS `1.1.0`):
  - `ms:Planeamiento.Clasificacion`, `ms:Planeamiento.Zonificacion`.
- **WFS Infraestructura Verde** (`https://terramapas.icv.gva.es/0701_InfraestructuraVerde`, WFS `1.1.0`):
  - `ms:IVR.TFEPATFOR` (Terreno forestal estratégico - PATFOR), `ms:IVM.Montes`, `ms:IVR.Montes`.
  - `ms:IVM.Agricolas`, `ms:IVM.Urbano`, `ms:IVM.Planeamiento`.
  - `ms:IVR.Inundacion` (PATRICOVA), `ms:IVM.RN2000`, `ms:IVM.ENP`, `ms:IVM.Humedales`.
  - `ms:IVM.CulturalPol`, `ms:IVR.Cultura.BIC.Entornos`, `ms:IVM.PaisajePol`, `ms:IVM.ConectoresPol`.
- **ArcGIS REST ICV** (`https://carto.icv.gva.es/arcgis/rest/services/...`, formato `f=json` con geometría Esri):
  - `tm_medio_ambiente/forestal/MapServer/9` (Vías Pecuarias CV: campos `nomb_vp`, `tipo_leyen`, `legal_1`/`legal_2`, `deslinde`), `/25` (Montes gestionados por Conselleria: `cup`, `num_up`, `tipo`), `/49` (Masas forestales: `pino`, `nom_monte`), `/41` (Mapa Forestal MFE50: `usos_general`, `usos_suelo`, `tipo_bosque`, `especie`).
  - `tm_infraestructuras/ordenacion_territorial/MapServer/4` a `/9` (PATRICOVA Peligrosidad 1 a 6: campos `n_pelig`, `d_pelig`, `retorno`, `calado`, `corriente`), `/10` (Peligrosidad Geomorfológica) y `/3` (Red de Cauces). *(Nota: el ID `2` es un Group Layer sin geometrías consultables directamente).*

## 5. Marco Legal Aplicable (Comunitat Valenciana + España)
- **Evaluación de Impacto Ambiental Estatal (Ley 21/2013 modificada por RD 445/2023):**
  - Anexo I (EIA Ordinaria): $> 100\text{ ha}$ en suelo.
  - Anexo II (EIA Simplificada): $> 5\text{ ha}$ en suelo (o proyectos menores bajo criterios de sensibilidad del Anexo III si afectan a zonas protegidas).
- **Normativa Valenciana (Decreto-ley 14/2020 modificado por Ley 6/2024 de Simplificación Administrativa, y Ley 3/2014 de Vías Pecuarias / PATFOR):**
  - La Ley 6/2024 flexibilizó las prohibiciones sobre capacidad agrológica y estableció un límite máximo general de ocupación municipal del $10\%$ del SNU.
  - Se mantienen las restricciones sectoriales vinculantes en **Terreno Forestal (PATFOR / Ley 3/1993 Forestal CV)** —clave en la subparcela `b` (`PINAR MADERABLE`, $1.402\text{ m}^2$)—, **Vías Pecuarias** (dominio público inalienable), **Cauces/PATRICOVA** y **Red Natura 2000 / ENP**.
