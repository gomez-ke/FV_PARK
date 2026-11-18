# Informe Didáctico — Fase 0: Caracterización Catastral y Física

**Proyecto:** Estudio de Viabilidad Solar Fotovoltaica (`FV_DANI`)  
**Referencia Catastral analizada:** `12114A002001050000QP`  
**Especificación SDD:** `SPEC-00-bootstrap-catastro` (`RF-000` a `RF-004`)  
**Fuentes de datos verificadas:** [`phase0_summary.json`](../data/processed/phase0_summary.json) | [`roads_12114A00200105_epsg25830.geojson`](../data/processed/roads_12114A00200105_epsg25830.geojson) | [`00_catastro_topografia.html`](maps/00_catastro_topografia.html)

---

## 1. ¿Qué hemos hecho en esta Fase 0 y por qué?

Antes de calcular cuántos paneles solares caben o cuánto dinero puede ganar un parque solar, un ingeniero debe responder a tres preguntas básicas sobre el terreno real:
1. **¿Dónde está exactamente la parcela y cuánto mide?** (Consultando al **Catastro**).
2. **¿El suelo es llano o es una ladera empinada? ¿Hacia dónde mira?** (Consultando el relieve en 3D oficial del **Instituto Geográfico Nacional — IGN**).
3. **¿Pueden llegar camiones hasta la finca? ¿Quiénes son los vecinos?** (Analizando caminos y parcelas colindantes).

Todo esto se ha ejecutado de forma **automática y reproducible en Python**, sin inventar ni un solo dato, y trabajando en el sistema de coordenadas oficial en metros de España peninsular (**`EPSG:25830` — ETRS89 / UTM huso 30N**) para que las medidas de áreas y distancias sean exactas.

---

## 2. Identidad y Superficie de la Parcela (Catastro Oficial)

Los datos descargados directamente de la **Dirección General del Catastro** (servicios OVC e INSPIRE WFS) confirman que la parcela tiene las siguientes características:

| Concepto | Dato oficial verificado | Qué significa para el proyecto |
| :--- | :--- | :--- |
| **Municipio y Provincia** | **Torás** (Código INE `12114`), **Castellón** | Permite activar la normativa autonómica exacta en la Fase 1. |
| **Comunidad Autónoma** | **Comunitat Valenciana** | Aplicará la legislación valenciana de energías renovables (p. ej., DL 14/2020). |
| **Localización catastral** | Polígono `002`, Parcela `00105`, Paraje **Llano** | Colinda al norte/oeste con el término municipal vecino de **Barracas (`12140`)**. |
| **Clase y uso actual** | Suelo **Rústico** de uso **Agrario** | No es suelo urbano; en Fase 1 comprobaremos si es "rústico común" o "protegido". |
| **Superficie catastral** | **$6.855,00\text{ m}^2$** ($0,6855\text{ hectáreas}$) | Tamaño aproximado de un campo de fútbol estándar. |
| **Superficie geométrica real** | **$6.854,64\text{ m}^2$** ($0,685464\text{ ha}$) | La diferencia con el dibujo oficial es de solo **$-0,0053\%$** ($-0,36\text{ m}^2$): geometría muy fiable. |
| **Perímetro** | **$536,13\text{ metros}$** | Longitud total de la valla si se cerrase toda la parcela. |
| **Coordenadas (Centroide)** | UTM: `X=698.112,93 m`, `Y=4.424.304,51 m` (`EPSG:25830`)<br>GPS: `Lat 39,945692°`, `Lon -0,681030°` (`EPSG:4326`) | Ubicación exacta para descargar datos de sol y radiación en fases posteriores. |

### ¿Qué hay plantado o construido ahora mismo dentro de la parcela?
El Catastro divide la finca en las siguientes subparcelas:
* **Subparcela `a` — Frutales de secano (`F-`):** **$5.433\text{ m}^2$** ($0,5433\text{ ha}$, el $79,26\%$ de la finca). Es terreno agrícola despejado.
* **Subparcela `b` — Pinar maderable (`MM`):** **$1.402\text{ m}^2$** ($0,1402\text{ ha}$, el $20,45\%$ de la finca). Es una zona con masa de pinos. *En la Fase 1 comprobaremos si la ley forestal valenciana (PATFOR) prohíbe tocar esta esquina.*
* **Construcción agraria:** **$20\text{ m}^2$** construidos en planta baja.

---

## 3. Relieve y Topografía (MDT05 del IGN)

Utilizando el **Modelo Digital del Terreno de 5 metros de resolución (`Elevacion25830_5`)** del IGN/CNIG, se analizaron los **272 píxeles** interiores de la parcela:

| Parámetro topográfico | Valor medido | Explicación sencilla |
| :--- | :--- | :--- |
| **Altitud media** | **$917,02\text{ m}$** sobre el nivel del mar (mín. `915,78 m`, máx. `918,34 m`) | Es un altiplano fresco. Al estar a ~917 m, los paneles se calientan menos en verano y pierden menos rendimiento que en la costa. |
| **Desnivel total dentro de la finca** | **$2,56\text{ metros}$** | Diferencia de altura mínima entre la parte más alta y la más baja. |
| **Pendiente media** | **$5,17\%$** ($2,96^\circ$ de inclinación) | Terreno **prácticamente llano** (en construcción solar, por debajo del $12\%$ se considera óptimo). |
| **Pendiente máxima y P90** | P90: **$9,71\%$** \| Máxima: **$14,50\%$** | Incluso en las zonas más inclinadas del borde, la pendiente es muy suave. |
| **Distribución por tramos de pendiente** | • $< 12\%$: **$98,16\%$** del área<br>• $12\%\text{--}15\%$: **$1,84\%$** del área<br>• $> 15\%$: **$0,00\%$** del área | El **$100\%$ de la parcela** tiene pendiente apta ($\le 15\%$); no requiere grandes excavaciones. |
| **Orientación dominante (*Aspect*)** | **$155,20^\circ$ — Sur-Sureste (`SE`)** | La ligera caída del terreno mira hacia el Sol (hemisferio norte). Es una orientación **excelente** que evita autosombreados de ladera. |

---

## 4. Accesos por Carretera, Vías Cercanas y Vecinos

### A. Acceso para obra y mantenimiento
* **Carretera principal colindante:** El límite oeste de la parcela **colinda directamente con el dominio público viario (`12114A00209019`)** correspondiente a la **`Carretera de la Estación`**.
* La distancia mínima medida desde el borde de la parcela hasta el eje asfaltado de la carretera en OpenStreetMap es de solo **$3,82\text{ metros}$**.
* **Ventaja técnica:** Los camiones con los paneles, estructuras y el centro de transformación llegan por carretera hasta la puerta misma de la parcela, sin necesidad de construir pistas de acceso nuevas.

### B. Aviso cercano: Vías Pecuarias y Vías Verdes
Al analizar los **45 tramos de caminos y carreteras** en un radio de $1.000\text{ metros}$ alrededor de la finca, detectamos dos elementos importantes para la Fase 1 y Fase 2:
1. **`Cañada de Benabal`** (a **$69,07\text{ metros}$** al este/noreste): En España, las vías pecuarias (cañadas, cordeles, veredas) son dominio público protegido para el paso de ganado. Una cañada puede tener hasta **$75\text{ m}$ de anchura legal** ($37,5\text{ m}$ a cada lado desde el centro). Aunque por distancia ($69,07\text{ m} > 37,5\text{ m}$) no parece invadir la parcela, en la **Fase 1** descargaremos la capa oficial deslindada para confirmarlo al $100\%$. Además, si hubiera que cruzarla con un cable eléctrico subterráneo en Fase 2, habría que pedir permiso de ocupación temporal.
2. **`Vía Verde Ojos Negros`** (a **$283,20\text{ metros}$**): Es un corredor cicloturista/senderista que pasa por la zona (sin solape físico con la parcela, aunque relevante a nivel paisajístico si aplica).

### C. Parcelas colindantes
Existen **8 parcelas que tocan directamente** el borde de `12114A00200105` (y 26 parcelas en un entorno de $100\text{ m}$):
* **En Torás (`12114`):** `12114A00200104`, `12114A00200106`, `12114A00200409`, `12114A00200411` y el vial `12114A00209019`.
* **En Barracas (`12140`):** `12140A03200085`, `12140A03200086`, `12140A03200087`.

---

## 5. Veredicto del Gate 0 (Primer Filtro de Viabilidad)

El sistema evaluó automáticamente los tres criterios físicos configurados en [`project_params.yaml`](../config/project_params.yaml):

| Criterio Gate 0 | Valor medido | Umbral configurado | Veredicto |
| :--- | :--- | :--- | :--- |
| **1. Topografía y Pendiente** | Media $5,17\%$, $100\% < 15\%$, Orientación `SE` | Óptimo $\le 12\%$ y $\ge 70\%$ bajo $15\%$ | 🟢 **GO** |
| **2. Acceso Viario** | $3,82\text{ m}$ al eje de `Carretera de la Estación` | Óptimo $\le 100\text{ m}$ | 🟢 **GO** |
| **3. Superficie Útil ($\le 20\%$ pend.)** | **$0,6855\text{ ha}$** ($6.854,64\text{ m}^2$) | Óptimo $\ge 1,50\text{ ha}$ \| Cond. $0,80\text{--}1,50\text{ ha}$ \| No-Go $< 0,80\text{ ha}$ | 🔴 **NO-GO** *(por tamaño individual)* |

### ¿Por qué el tamaño marca `NO-GO` y por qué seguimos adelante?
* **El motivo económico (Economías de Escala):** Todo parque solar tiene **costes fijos** importantes (centro de transformación, línea eléctrica hasta la red, vallado, estudios ambientales y licencias). Con $0,6855\text{ ha}$ brutas (que tras descontar retranqueos obligatorios y el pinar se reducirán aún más), solo cabrá una **pequeña planta solar (~$250\text{--}350\text{ kWp}$ aprox.)**. Para un proyecto comercial puro de venta a red (*utility-scale*), los promotores suelen buscar parcelas más grandes ($\ge 0,8\text{--}1,5\text{ ha}$) para repartir esos costes fijos.
* **Cómo se interpreta en nuestro estudio:** A diferencia de un obstáculo insalvable (como un Parque Natural), el tamaño tiene solución real mediante **agrupación con parcelas vecinas** (ya hemos identificado las 8 colindantes) o enfocando la planta a **autoconsumo industrial / comunidad energética local**. Por tanto, continuamos hacia la **Fase 1** manteniendo este aviso presente para comprobar su impacto real en la Fase 3.

---

## 6. Control de Calidad SDD (`pytest`) y Archivos Generados

* **Suite de pruebas ejecutada (`uv run pytest -v`):** **14/14 tests en verde** cubriendo los requisitos `RF-000` a `RF-004`.
* **Mapa interactivo para explorar en navegador:** [`reports/maps/00_catastro_topografia.html`](maps/00_catastro_topografia.html)
* **Datos estructurados:** [`data/processed/phase0_summary.json`](../data/processed/phase0_summary.json)
* **Memoria activa del proyecto:** [`MEMORY.md`](../MEMORY.md) (28 líneas $\le 50$ líneas).
