---
name: catastro-inspire-gis
description: Descarga y validación de parcelas catastrales de España vía WFS INSPIRE y OVC de la Dirección General del Catastro, obtención de MDT oficial del IGN/CNIG vía WCS y análisis topográfico (pendientes, orientación y accesos) en EPSG:25830.
---

# Skill: Catastro INSPIRE & Análisis Topográfico IGN (`catastro-inspire-gis`)

## Cuándo usar esta Skill
Activar en la **Fase 0 (`SPEC-00`)** o siempre que un agente necesite obtener datos oficiales de una referencia catastral española, su geometría exacta, su relieve (MDT) o sus accesos viarios.

## 1. Consulta Alfanumérica y Geométrica en Catastro
1. **Datos alfanuméricos (Municipio, Provincia, Uso, Cultivos, Superficie Catastral):**
   - Endpoint JSON OVC: `https://ovc.catastro.meh.es/OVCServWeb/OVCWcfCallejero/COVCCallejero.svc/json/Consulta_DNPRC?RefCat={rc_14_o_20}`
   - Nota importante: El servicio `Consulta_DNPRC` acepta tanto los primeros 14 caracteres (identificador de finca/parcela: `12114A00200105`) como los 20 caracteres completos (`12114A002001050000QP`).
2. **Geometría vectorial oficial (WFS INSPIRE):**
   - Endpoint WFS: `http://ovc.catastro.meh.es/INSPIRE/wfsCP.aspx`
   - StoredQuery recomendada para obtener la parcela por los 14 caracteres de parcela catastral (`nationalCadastralReference`):
     `?service=wfs&version=2.0.0&request=GetFeature&StoredQuery_ID=GetParcel&refcat={rc14}&srsname=EPSG::25830`
   - Parsear el GML resultante extrayendo los anillos exteriores/interiores (`gml:posList`) en `EPSG:25830`.
3. **Parcelas colindantes:**
   - Usar `request=GetFeature&typenames=cp:CadastralParcel&bbox={xmin},{ymin},{xmax},{ymax},EPSG:25830` con un buffer de 100 m alrededor de la parcela objetivo.

## 2. Modelo Digital del Terreno (MDT) del IGN/CNIG
1. **Servicio WCS INSPIRE de Elevaciones (IGN):**
   - Endpoint: `https://servicios.idee.es/wcs-inspire/mdt`
   - CoverageId habitual: `Elevacion25830_5` (MDT05 en EPSG:25830) o `Elevacion4258_5`.
   - Descargar un recorte GeoTIFF que cubra la caja envolvente (`bbox`) de la parcela + al menos 250 m de margen.
2. **Cálculo de Pendiente y Orientación (Aspect):**
   - Con el ráster proyectado en `EPSG:25830` (unidades en metros), calcular gradientes parciales $\frac{\partial z}{\partial x}, \frac{\partial z}{\partial y}$ mediante `numpy.gradient(elevation, res_y, res_x)`:
     - $\text{Pendiente (\%)} = 100 \times \sqrt{\left(\frac{\partial z}{\partial x}\right)^2 + \left(\frac{\partial z}{\partial y}\right)^2}$
     - $\text{Pendiente (grados)} = \arctan\left(\frac{\text{Pendiente (\%)}}{100}\right) \times \frac{180}{\pi}$
     - $\text{Orientación (Aspect en grados desde el Norte, sentido horario } 0\text{--}360^\circ\text{)}$.
   - Recortar los píxeles dentro del polígono de la parcela (`rasterio.mask.mask`) para obtener estadísticas exactas: cota mín/máx/media, pendiente media, mediana, P90 y porcentaje de superficie con pendiente $<12\%$, $12\text{--}15\%$, $15\text{--}20\%$ y $>20\%$.
