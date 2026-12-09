# Didactic Report — Phase 0: Cadastral & Physical Characterization

**Project:** Solar Photovoltaic Feasibility Study (`FV_DANI`)  
**Analyzed Cadastral Reference:** `12114A002001050000QP`  
**SDD Specification:** `SPEC-00-bootstrap-catastro` (`RF-000` to `RF-004`)  
**Verified Data Sources:** [`phase0_summary.json`](../data/processed/phase0_summary.json) | [`roads_12114A00200105_epsg25830.geojson`](../data/processed/roads_12114A00200105_epsg25830.geojson) | [`00_catastro_topografia.html`](maps/00_catastro_topografia.html)

---

## 1. What Did We Do in Phase 0 and Why?

Before calculating how many solar panels fit on a site or how much revenue a solar park can generate, an engineer must answer three fundamental questions about the real-world terrain:
1. **Where exactly is the parcel located and how large is it?** (Querying the **Spanish Cadastre**).
2. **Is the land flat or a steep hillside? Which direction does it face?** (Querying the official 3D terrain elevation model from the **National Geographic Institute — IGN**).
3. **Can trucks reach the site? Who are the neighbors?** (Analyzing surrounding roads and adjoining parcels).

All of this was executed **automatically and reproducibly in Python**, without inventing a single data point, working exclusively in peninsular Spain's official metric coordinate reference system (**`EPSG:25830` — ETRS89 / UTM zone 30N**) so that area and distance measurements are exact.

---

## 2. Parcel Identity & Area (Official Cadastre)

Data downloaded directly from the **Directorate-General for Cadastre** (OVC and INSPIRE WFS services) confirms the following parcel characteristics:

| Item | Verified Official Data | What It Means for the Project |
| :--- | :--- | :--- |
| **Municipality & Province** | **Torás** (INE Code `12114`), **Castellón** | Enables activating the exact regional legislation in Phase 1. |
| **Autonomous Community** | **Valencian Community** (*Comunitat Valenciana*) | Valencian renewable energy regulations apply (e.g., Decree-Law 14/2020). |
| **Cadastral Location** | Polygon `002`, Parcel `00105`, Site **Llano** | Borders the neighboring municipality of **Barracas (`12140`)** to the north/west. |
| **Land Class & Current Use** | **Rural** (*Rústico*) land, **Agricultural** (*Agrario*) use | Not urban land; in Phase 1 we will verify whether it is "common rural" or "protected rural". |
| **Cadastral Area** | **$6,855.00\text{ m}^2$** ($0.6855\text{ hectares}$) | Roughly the size of a standard football pitch. |
| **Actual Geometric Area** | **$6,854.64\text{ m}^2$** ($0.685464\text{ ha}$) | The discrepancy with the official drawing is only **$-0.0053\%$** ($-0.36\text{ m}^2$): highly reliable geometry. |
| **Perimeter** | **$536.13\text{ meters}$** | Total fence length if the entire parcel were enclosed. |
| **Coordinates (Centroid)** | UTM: `X=698,112.93 m`, `Y=4,424,304.51 m` (`EPSG:25830`)<br>GPS: `Lat 39.945692°`, `Lon -0.681030°` (`EPSG:4326`) | Exact location for downloading solar irradiation data in later phases. |

### What Is Currently Planted or Built on the Parcel?
The Cadastre divides the property into the following subparcels:
* **Subparcel `a` — Rainfed fruit trees (`F-`):** **$5,433\text{ m}^2$** ($0.5433\text{ ha}$, $79.26\%$ of the property). Clear agricultural land.
* **Subparcel `b` — Timber pine forest (`MM`):** **$1,402\text{ m}^2$** ($0.1402\text{ ha}$, $20.45\%$ of the property). An area with pine tree cover. *In Phase 1 we will check whether Valencian forestry law (PATFOR) prohibits touching this corner.*
* **Agricultural building:** **$20\text{ m}^2$** built on the ground floor.

---

## 3. Relief & Topography (IGN MDT05)

Using the **5-meter resolution Digital Terrain Model (`Elevacion25830_5`)** from IGN/CNIG, **272 interior pixels** of the parcel were analyzed:

| Topographic Parameter | Measured Value | Plain-Language Explanation |
| :--- | :--- | :--- |
| **Mean Elevation** | **$917.02\text{ m}$** above sea level (min. `915.78 m`, max. `918.34 m`) | A cool high plateau. At ~917 m altitude, panels run cooler in summer and suffer lower thermal losses than on the coast. |
| **Total Elevation Change** | **$2.56\text{ meters}$** | Minimal height difference between the highest and lowest points of the site. |
| **Mean Slope** | **$5.17\%$** ($2.96^\circ$ inclination) | **Practically flat** terrain (in solar construction, slopes below $12\%$ are considered optimal). |
| **Maximum & P90 Slope** | P90: **$9.71\%$** \| Max: **$14.50\%$** | Even along the steepest edges, the slope remains very gentle. |
| **Slope Bracket Distribution** | • $< 12\%$: **$98.16\%$** of area<br>• $12\%\text{--}15\%$: **$1.84\%$** of area<br>• $> 15\%$: **$0.00\%$** of area | **$100\%$ of the parcel** has suitable slope ($\le 15\%$); no major earthworks are required. |
| **Dominant Orientation (*Aspect*)** | **$155.20^\circ$ — South-Southeast (`SE`)** | The gentle terrain tilt faces the Sun (Northern Hemisphere). This is an **excellent** orientation that avoids hillside self-shading. |

---

## 4. Road Access, Nearby Corridors & Neighbors

### A. Construction & Maintenance Access
* **Adjacent main road:** The western boundary of the parcel **directly abuts the public road right-of-way (`12114A00209019`)** corresponding to **`Carretera de la Estación`**.
* The minimum measured distance from the parcel boundary to the paved road centerline in OpenStreetMap is only **$3.82\text{ meters}$**.
* **Technical advantage:** Trucks carrying panels, mounting structures, and the transformer station can drive right up to the parcel gate without building new access tracks.

### B. Nearby Alert: Livestock Droveways (*Vías Pecuarias*) & Greenways
When analyzing the **45 road and track segments** within a $1,000\text{ meter}$ radius of the property, we detected two important features for Phase 1 and Phase 2:
1. **`Cañada de Benabal`** (at **$69.07\text{ meters}$** east/northeast): In Spain, livestock droveways (*cañadas, cordeles, veredas*) are protected public domain corridors for livestock transit. A *cañada* can have up to **$75\text{ m}$ legal width** ($37.5\text{ m}$ on each side from the centerline). Although by distance ($69.07\text{ m} > 37.5\text{ m}$) it does not appear to encroach on the parcel, in **Phase 1** we will download the official demarcated layer to confirm this 100%. Additionally, if an underground electrical cable had to cross it in Phase 2, a temporary occupation permit would be required.
2. **`Vía Verde Ojos Negros`** (at **$283.20\text{ meters}$**): A cycling/hiking greenway running through the area (no physical overlap with the parcel, though relevant from a landscape perspective if applicable).

### C. Adjoining Parcels
There are **8 parcels directly touching** the boundary of `12114A00200105` (and 26 parcels within a $100\text{ m}$ radius):
* **In Torás (`12114`):** `12114A00200104`, `12114A00200106`, `12114A00200409`, `12114A00200411`, and road `12114A00209019`.
* **In Barracas (`12140`):** `12140A03200085`, `12140A03200086`, `12140A03200087`.

---

## 5. Gate 0 Verdict (First Feasibility Filter)

The system automatically evaluated the three physical criteria configured in [`project_params.yaml`](../config/project_params.yaml):

| Gate 0 Criterion | Measured Value | Configured Threshold | Verdict |
| :--- | :--- | :--- | :---: |
| **1. Topography & Slope** | Mean $5.17\%$, $100\% < 15\%$, Aspect `SE` | Optimal $\le 12\%$ and $\ge 70\%$ under $15\%$ | 🟢 **GO** |
| **2. Road Access** | $3.82\text{ m}$ to `Carretera de la Estación` centerline | Optimal $\le 100\text{ m}$ | 🟢 **GO** |
| **3. Usable Area ($\le 20\%$ slope)** | **$0.6855\text{ ha}$** ($6,854.64\text{ m}^2$) | Optimal $\ge 1.50\text{ ha}$ \| Cond. $0.80\text{--}1.50\text{ ha}$ \| No-Go $< 0.80\text{ ha}$ | 🔴 **NO-GO** *(due to individual size)* |

### Why Does Parcel Size Flag `NO-GO`, and Why Do We Continue?
* **The economic reason (Economies of Scale):** Every solar park incurs significant **fixed costs** (transformer station, grid connection line, fencing, environmental studies, and permitting). With $0.6855\text{ ha}$ gross (which will shrink further after deducting mandatory setbacks and the pine stand), only a **small solar plant (~$250\text{--}350\text{ kWp}$ approx.)** will fit. For a pure commercial utility-scale grid-export project, developers typically look for larger parcels ($\ge 0.8\text{--}1.5\text{ ha}$) to amortize those fixed costs.
* **How it is interpreted in our study:** Unlike an insurmountable obstacle (such as a Natural Park), parcel size has practical solutions—either **aggregating neighboring parcels** (we have already identified the 8 adjoining ones) or orienting the plant toward **industrial self-consumption / a local energy community**. Therefore, we proceed to **Phase 1** while keeping this flag in mind to quantify its actual impact in Phase 3 and Phase 4.

---

## 6. SDD Quality Control (`pytest`) & Generated Artifacts

* **Test suite executed (`uv run pytest -v`):** **14/14 tests passing**, covering requirements `RF-000` through `RF-004`.
* **Interactive browser map:** [`reports/maps/00_catastro_topografia.html`](maps/00_catastro_topografia.html)
* **Structured data:** [`data/processed/phase0_summary.json`](../data/processed/phase0_summary.json)
* **Active project memory:** [`MEMORY.md`](../MEMORY.md) (28 lines $\le 50$ lines).
