# Didactic Report — Phase 1: Urban Planning, Environmental & Regulatory Screening (Gate 1)

**Project:** Solar Photovoltaic Feasibility Study (`FV_DANI`)  
**Analyzed Cadastral Reference:** `12114A002001050000QP`  
**Verified Location:** **TORAS** (INE `12114`), **CASTELLÓN**, **Valencian Community** (*Comunitat Valenciana*)  
**SDD Specification:** `SPEC-01-urban-ambiental` (`RF-010` to `RF-014`)  
**Verified Data Sources:** [`phase1_summary.json`](../data/processed/phase1_summary.json) | [`phase1_exclusion_zones_epsg25830.geojson`](../data/processed/phase1_exclusion_zones_epsg25830.geojson) | [`phase1_net_buildable_epsg25830.geojson`](../data/processed/phase1_net_buildable_epsg25830.geojson) | [`manifest_phase1.json`](../data/raw/phase1/manifest_phase1.json) | [`01_afecciones_ambientales.html`](maps/01_afecciones_ambientales.html)

---

## 1. What Did We Do in Phase 1 and Why Is It Decisive?

In **Phase 0**, we analyzed the physical attributes of parcel `12114A002001050000QP`: we confirmed gentle terrain (mean slope **5.17%**), good orientation (`SE`), and immediate road access at **3.82 m**, albeit with a small individual footprint (**0.6855 ha**). We also flagged two key items to verify in this phase: **subparcel `b` (`MM — PINAR MADERABLE`, 1,402 m²)** and the nearby **`Cañada de Benabal`**.

In **Phase 1**, we answer the core legal and environmental question before designing panel layouts or requesting a grid connection point: **does the law allow building a solar PV plant on this land?**

To guarantee full traceability (*Zero-Hallucination*), a total of **54 official raw artifacts** (from MITECO, IEPNB, and Generalitat Valenciana / ICV) were downloaded and spatially intersected **within a 2,000-meter radius**, strictly in the official metric CRS **`EPSG:25830`**, each sealed with its `SHA-256` cryptographic hash.

---

## 2. Area Balance Without Double Counting (`unary_union`) & Global Gate 1 Verdict

When multiple legal restrictions overlap on the same square meter (for instance, protected rural zoning and forest land), a common beginner mistake is to sum both areas and report 170% parcel impact. To avoid **double counting**, GIS engineering applies the geometric **`unary_union`** operation (merging all hard-exclusion polygons) before subtracting the excluded area from the parcel boundary:

| Area Metric (`EPSG:25830`) | Exact Value | % of Parcel | Meaning |
| :--- | ---: | ---: | :--- |
| **Gross geometric area** | **6,854.64 m²** (0.6855 ha) | 100.00% | Actual cadastral polygon area in `EPSG:25830`. |
| **Combined hard exclusions (`unary_union`)** | **6,854.64 m²** (0.6855 ha) | **100.00%** | Non-overlapping union of all binding incompatible layers inside the parcel. |
| **Net unconstrained area after Phase 1** | **0.00 m²** (0.0000 ha) | **0.00%** | Legally clear land available to install solar panels. |
| **Global Gate 1 Verdict** | 🔴 **NO_GO** | — | Consolidated verdict of the 8-criterion matrix. |

---

## 3. MITECO Photovoltaic Environmental Sensitivity (`WMS` + `ind_15_cam_sant` / `ind_4_zpa`)

Spain's Ministry for the Ecological Transition (**MITECO**) publishes an **Indicative Environmental Zoning for Photovoltaic Energy** classifying territory into 5 levels (`GRAY_INDEX` from **`0 = Maximum (not recommended)`** to **`4 = Low`**). It is not an automatic prohibition on its own, but it warns of significant environmental conflicts and conditions environmental permitting.

### A. WMS Raster Point Sampling (`ea_clasificacion_energia_fotovoltaica`)
**5 interior points** inside the parcel were sampled in `EPSG:25830`:

| Sample Point | Coordinates (`EPSG:25830`) | Status | `GRAY_INDEX` | Official Classification | Numeric Index |
| :--- | :--- | :---: | :---: | :--- | ---: |
| `centroide` | `X=698,112.93`, `Y=4,424,304.50` | `OK` | `4` | **Low** (*Baja*) | 9,470.0 |
| `cuadrante_ne` | `X=698,168.55`, `Y=4,424,334.67` | `OK` | `0` | **Maximum (not recommended)** | 0.0 |
| `cuadrante_nw` | `X=698,102.85`, `Y=4,424,309.92` | `OK` | `4` | **Low** (*Baja*) | 9,470.0 |
| `cuadrante_sw` | `X=698,057.38`, `Y=4,424,274.38` | `OK` | `4` | **Low** (*Baja*) | 9,470.0 |
| `cuadrante_se` | `X=698,123.34`, `Y=4,424,299.25` | `OK` | `4` | **Low** (*Baja*) | 9,470.0 |

* **Worst index detected on parcel:** `GRAY_INDEX = 0` (**Maximum (not recommended)**).

### B. Why Does Sensitivity Spike to Maximum? WFS Vector Indicators (`ea_indicador_excl_ftv` and `ea_indicador_pond_ftv`)
Intersecting the underlying MITECO vector indicator layers reveals the exact cause:
* **Exclusion indicator layer (`evaluacionambiental:ea_indicador_excl_ftv`):** Overlaps **2,446.72 m²** (35.69%). Triggers indicator **`ind_15_cam_sant`** (*Historic / cultural / Way of St. James trails included in MITECO's indicative exclusion methodology*).
* **Weighted indicator layer (`evaluacionambiental:ea_indicador_pond_ftv`):** Overlaps **6,854.64 m²** (100.00%). Triggers indicator **`ind_4_zpa`** (*Protection Zones for Necrophagous Bird Feeding — ZPA*).
* **Criterion conclusion (🔴 `NO_GO`):** Maximum Sensitivity (`GRAY_INDEX=0`) coinciding with WFS exclusion indicator (`ind_15_cam_sant`).

---

## 4. Biodiversity & Protected Areas (`Natura 2000`, `ENP`, `IBAs`, `Wetlands`)

The **Natura 2000 Network** (*Red Natura 2000*) is the European ecological network for biodiversity conservation (regulated in Spain by **Law 42/2007**). It includes **SCIs / SACs** (*LIC / ZEC* for habitats) and **SPAs** (*ZEPA* for birds).

* **Natura 2000 (`RN2000:rn2000_2024` and regional mirror `ms:IVM.RN2000`):** Direct overlap inside the parcel is **0.00 m²** (`0.00%`). However, the protected site **SCI/SAC `Alt Palància` (`ES5223005`)** (26,281.87 ha) lies just **8.07 meters** from the parcel boundary (`<= 500 m`).
  * **Practical implication:** Although panels do not physically encroach on the SCI, being nearly adjacent (`8.07 m`) legally triggers a **Natura 2000 Impact Assessment** (*Estudio de Repercusiones sobre Red Natura 2000* covering construction noise, dust, runoff, barrier effect, or glare).
* **Protected Natural Spaces (`ENP:enp_2024` / `ms:IVM.ENP`):** No features detected within 2,000 m.
* **Important Bird Areas (`espacios_protegidos:ibas`):** No features detected within 2,000 m.
* **Wetlands (`ms:IVM.Humedales`):** No features detected within 2,000 m.

---

## 5. Hydrology & Flood Risk (`DPH`, `SNCZI`, and `PATRICOVA`)

Before building a solar plant, it is mandatory to verify that the site does not encroach on a river/ravine bed (**Public Hydraulic Domain — DPH**), its 100-meter regulatory buffer (**Police Zone** of the River Basin Authority), or flood-prone areas:
* **SNCZI (National Flood Zone Mapping System, MITECO):** Maps preferential flow zones (`ZFP`) and floodplains for **10-, 100-, and 500-year** return periods (`Q10`, `Q100`, `Q500`).
* **PATRICOVA (Valencian Regional Flood Risk Territorial Action Plan):** Classifies official regional flood hazard from level **1 (highest)** to **6 (lowest)** plus **geomorphological hazard** (valleys and flat-bottomed ravines, level 7).

| Official Layer Queried | Agency | Features in 2,000 m | Result on Parcel | Verdict |
| :--- | :--- | ---: | :--- | :---: |
| `agua:DPH_Deslindado` | MITECO | 0 | No features detected within 2,000 m | 🟢 **GO** |
| `agua:DPH_Estimado` | MITECO | 0 | No features detected within 2,000 m | 🟢 **GO** |
| `agua:ZI_Laminas_ZFP` | MITECO | 0 | No features detected within 2,000 m | 🟢 **GO** |
| `agua:Zi_laminas_q10` | MITECO | 0 | No features detected within 2,000 m | 🟢 **GO** |
| `agua:Zi_laminas_q100` | MITECO | 0 | No features detected within 2,000 m | 🟢 **GO** |
| `agua:Zi_laminas_q500` | MITECO | 0 | No features detected within 2,000 m | 🟢 **GO** |
| `agua:rios_mdt100` | MITECO | 0 | No features detected within 2,000 m | 🟢 **GO** |
| `ms:IVR.Inundacion` | GVA_ICV | 5 | 0.00 m² overlap (nearest feature at **1,065.06 m**) | 🟢 **GO** |
| `ordenacion_territorial/MapServer/4 (PATRICOVA Peligrosidad 1)` | GVA_ICV | 0 | No features detected within 2,000 m | 🟢 **GO** |
| `ordenacion_territorial/MapServer/5 (PATRICOVA Peligrosidad 2)` | GVA_ICV | 0 | No features detected within 2,000 m | 🟢 **GO** |
| `ordenacion_territorial/MapServer/6 (PATRICOVA Peligrosidad 3)` | GVA_ICV | 0 | No features detected within 2,000 m | 🟢 **GO** |
| `ordenacion_territorial/MapServer/7 (PATRICOVA Peligrosidad 4)` | GVA_ICV | 0 | No features detected within 2,000 m | 🟢 **GO** |
| `ordenacion_territorial/MapServer/8 (PATRICOVA Peligrosidad 5)` | GVA_ICV | 0 | No features detected within 2,000 m | 🟢 **GO** |
| `ordenacion_territorial/MapServer/9 (PATRICOVA Peligrosidad 6)` | GVA_ICV | 0 | No features detected within 2,000 m | 🟢 **GO** |
| `ordenacion_territorial/MapServer/10 (PATRICOVA Peligrosidad Geomorfológica)` | GVA_ICV | 5 | 0.00 m² overlap (nearest feature at **1,065.06 m**) | 🟢 **GO** |
| `ordenacion_territorial/MapServer/3 (Red de Cauces PATRICOVA)` | GVA_ICV | 41 | 0.00 m² overlap (nearest feature at **696.84 m**) | 🟢 **GO** |

* **Result:** All watercourses and geomorphological zones are far away (well beyond the 100 m Police Zone), so hydrology and flood risk are **`GO`**.

---

## 6. Livestock Droveways (*Vías Pecuarias*) & Official Verification of `Cañada de Benabal`

**Livestock droveways** (*cañadas, cordeles, veredas, coladas*) are public domain assets protected by **National Law 3/1995** and **Valencian Law 3/2014**. They are **inalienable and imprescriptible**: even if they look like unfenced rural tracks on site, they cannot be occupied by solar panels and carry statutory legal widths (**Cañada = 75 m** / 37.5 m per side; **Cordel = 37.5 m** / 18.75 m; **Vereda = 20 m** / 10 m).

In Phase 0, OpenStreetMap gave a proximity warning (`69.07 m`) for `Cañada de Benabal`. Intersecting the official layers (national `vias_pecuarias:rgvp_2024` and regional `ICV MapServer/9`, deduplicated prioritizing the official Valencian record) **resolves the question 100%**:

* **Official confirmation (`canada_de_benabal_verified = True`):** Verified in `ICV MapServer/9` as `'Cañada de Benabal'` (Cañada, legal width 75.0 m / half-width 37.50 m). Distance to official centerline: 70.33 m (distance to legal corridor edge: 32.84 m). Does not overlap the parcel (0.00 m² impact).
* **Legal corridor overlap with parcel:** **0.00 m²**.

| Droveway within `< 2,000 m` (Deduplicated) | Category | Legal Width (Half-Width) | Dist. to Official Centerline | Dist. to Legal Edge | Parcel Overlap |
| :--- | :--- | ---: | ---: | ---: | ---: |
| **Cañada de Benabal** | Cañada | 75.0 m (±37.50 m) | 70.33 m | **32.84 m** | 0.00 m² |
| **Colada de Monleon** | Colada | 8.0 m (±4.00 m) | 409.69 m | **405.69 m** | 0.00 m² |
| **Paso de la Losa** | Colada | 10.0 m (±5.00 m) | 973.03 m | **968.04 m** | 0.00 m² |
| **Cordel de Aragón** | Cordel | 37.5 m (±18.75 m) | 1,009.41 m | **990.67 m** | 0.00 m² |
| **Colada del Corral del Calvo** | Colada | 7.0 m (±3.50 m) | 1,314.78 m | **1,311.28 m** | 0.00 m² |
| **Cañada Real de Benabal** | Cañada | 75.0 m (±37.50 m) | 1,372.52 m | **1,335.04 m** | 0.00 m² |
| **Paso de los Balsares** | Cordel | 37.5 m (±18.75 m) | 1,475.85 m | **1,457.12 m** | 0.00 m² |

---

## 7. Urban Planning & Municipal Zoning (`SNU-P` vs. `SNU-C` in TORAS)

In the Valencian Community, municipal urban planning (**PGOU**) divides rural land into:
* **`SNU-C` (Common Non-Developable Land):** Ordinary rural land where solar plants can generally be permitted if sectoral requirements are met.
* **`SNU-P` (Protected Non-Developable Land):** Rural land subject to special protection (forestry, environmental, watercourses, or roads) where solar deployment is restricted or prohibited without explicit reclassification.

Intersecting the official **`ms:Planeamiento.Clasificacion` / `Zonificacion`** service of the Generalitat Valenciana yields the exact breakdown inside the parcel:

* **Torás** (file `20180054`): **`SNU-P`** / **`ZRP-NA-MU`** (Municipal protected rural zone: forestry, landscape, environmental — *Protección forestal*) → **4,857.37 m²** (70.86%)
* **Viver** (file `20170231`): **`SNU-C`** / **`ZRC-FO`** (Common forestry rural zone) → **1,967.91 m²** (28.71%)
* **Torás** (file `20180054`): **`SNU-P`** / **`ZRP-CR`** (Protected rural road zone — *CV-236; Toras circular*) → **29.35 m²** (0.43%)

* **Urbanistically incompatible area (`SNU-P` / Urban):** **4,886.73 m²** (**71.29%**) out of **6,854.64 m²** classified in WFS (urban planning verdict: **`CONDICIONADO`**).
* **Notable GIS detail:** Although the Cadastre places 100% of the parcel in **TORAS (`12114`)**, the regional WFS PGOU cartography has a slight municipal boundary shift with **Viver** (`12140`), causing a strip along the edge to fall geometrically into the neighboring layer. Therefore, requesting an official **Municipal Urban Compatibility Certificate from Torás Town Hall** is essential.
* **Urban / Developable Land (`ms:IVM.Urbano`):** No features detected within 2,000 m.

---

## 8. Combined Forestry Analysis (`IVM.Montes`, `MFE25`, `MFE50`, `PATFOR`) & Subparcel `b`

This section resolves the second major Phase 0 alert (**cadastral subparcel `b`, `MM — PINAR MADERABLE`, 1,402 m²**) by comparing the Cadastre against official national and regional forestry cartography:

1. **Municipal Forest Catalog (`ms:IVM.Montes` — Municipal Green Infrastructure):** The Municipal Green Infrastructure cartography in TORAS classifies **6,854.64 m²** (**100.00%** of the parcel) inside layer **`IVM-MON` (*Forest stands / Woodlands*)**.
2. **National Forest Map 1:25,000 (`mfe25:mfe25_uso`, national IEPNB):** Overlaps **1,391.79 m²** (20.30%). Official intersected classification: **`Burned wooded areas (Temporarily unstocked forest land. Wildfires)`**.
   * *What are the legal implications of burned forest land?* Both Spain's **National Forestry Law 43/2003** and **Valencian Forestry Law 3/1993** strictly prohibit changing the land use of burned forest land for at least **30 years** (a wildfire does not "declassify" forest land or turn it into agricultural land).
3. **Regional Forest Map `MFE50` (`forestal/MapServer/41`, GVA):** Overlaps **1,394.32 m²** (20.34%). Described stand: **`Conifers — Aleppo pine forests (Pinus halepensis) (Wooded forest. Plantation woodland)`**.
4. **Public & Cataloged Forests (`propiedad_montes_2025`, `ms:IVR.Montes`, `forestal/MapServer/25`):** **0.00 m²** inside the parcel (not public forest); Public Forest `LAS CAMBRAS` (`CS3039`, Municipal) lies at **35.33 m**.
5. **PATFOR Strategic Forest Land (`ms:IVR.TFEPATFOR`):** No features detected within 2,000 m.
6. **Conselleria Forest Stands (`forestal/MapServer/49`):** 0.00 m² overlap (nearest feature at **1,361.79 m**).

* **Combined total forestry union (National + GVA, no double counting):** **6,854.64 m²** (**100.00%**).
* **`scale_discrepancy_warning` flag:** `False` *(Triggered when GVA forest layers report 0 m² despite a cadastral pine stand; here GVA layers total 6,854.64 m² inside the parcel)*.

---

## 9. Cultural Heritage, Landscape & Territorial Connectivity

| Regional Layer (GVA / ICV) | Features in 2,000 m | Result on Parcel | Verdict |
| :--- | ---: | :--- | :---: |
| `ms:IVM.CulturalPol` | 0 | No features detected within 2,000 m | 🟢 **GO** |
| `ms:IVR.Cultura.BIC.Entornos` | 0 | No features detected within 2,000 m | 🟢 **GO** |
| `ms:IVM.PaisajePol` | 2 | 0.00 m² overlap (nearest feature at **313.29 m**) | 🟢 **GO** |
| `ms:IVM.ConectoresPol` | 0 | No features detected within 2,000 m | 🟢 **GO** |
| `ms:IVR.CorredoresTerritoriales` | 0 | No features detected within 2,000 m | 🟢 **GO** |

* There is zero impact on **Sites of Cultural Interest (`BIC`)**, archaeological sites, or ecological corridors. The nearest landscape unit (*La Rocha y Aguamala* at **313.29 m**, *El Cerro y la Losa / La Atalaya* at **411.81 m**) lies outside the parcel (**0.00 m²** overlap).

---

## 10. Regulatory Framework (`EIA RD 445/2023` & `DL 14/2020 + Law 6/2024`)

### A. National Environmental Impact Assessment (`Law 21/2013 amended by RD 445/2023`)
National legislation distinguishes three scenarios by size and location:
* **Annex I (Ordinary EIA):** Solar plants $> 100\text{ ha}$.
* **Annex II (Simplified EIA):** Solar plants $> 5\text{ ha}$ or any footprint directly encroaching on **Natura 2000** or **ENP**.
* **Exempt by threshold (`EXENTA_UMBRAL_ESTATAL`):** Plants $\le 5\text{ ha}$ with no direct RN2000/ENP overlap.

For our project (`0.6855 ha <= 5.0 ha` and `rn2000_or_enp_direct_overlap = False`), the baseline national classification is **`EXENTA_UMBRAL_ESTATAL`**. However, due to maximum MITECO environmental sensitivity (`GRAY_INDEX = 0`), the flag **`annex_iii_sensitivity_triggered = True`** is raised, empowering the environmental authority to still require a simplified EIA or impact study under **Annex III**.

### B. Valencian Framework (`Decree-Law 14/2020 amended by Law 6/2024, PATFOR (D 58/2013), Valencian Forestry Law 3/1993, Droveways Law 3/2014 & PATRICOVA`)
* **10% municipal SNU occupancy cap** (DL 14/2020 amended by Law 6/2024): The parcel's footprint (0.6855 ha) counts toward the maximum 10% occupancy cap of Non-Developable Land in TORAS (verified during municipal/GVA permitting). Although Law 6/2024 relaxed agrological capacity limits, it keeps binding sectoral exclusions fully intact (forestry/PATFOR, droveways, watercourses/PATRICOVA, and RN2000).
* **Sectoral permits and reports required at this site:**
1. Natura 2000 / Protected Area Impact Assessment (Law 42/2007 and GVA environmental authority).
2. Municipal Urban Compatibility Report (TORAS) and DL 14/2020 / Law 6/2024 territorial permitting.
3. Exceptional forestry land-use change authorization / binding report from Conselleria (Valencian Forestry Law 3/1993 and PATFOR).
4. Landscape Integration Study (EIP) and environmental document for Annex III screening (Law 21/2013 and DL 14/2020).

---

## 11. Final Gate 1 Matrix (`Go / Conditional / No-Go`) & Practical Takeaway

| Gate 1 Criterion | Measured Value (`EPSG:25830`) | Threshold / Legal Reference | Verdict | Technical Justification |
| :--- | :--- | :--- | :---: | :--- |
| 1. **Biodiversity & Protected Areas** | Binding overlap: 0.00 m² (0.00%) · Min. dist.: 8.07 m | Law 42/2007 & Natura 2000 · NO_GO >= 80% · CONDITIONAL < 80% or <= 500 m / IBAs | 🟡 **CONDITIONAL** | Conditional in Biodiversity due to proximity of binding protected site at 8.07 m (<= 500 m). Requires indirect impact assessment on Natura 2000 / habitats. |
| 2. **MITECO Environmental Sensitivity (Indicative)** | Worst GRAY_INDEX: 0 (Maximum (not recommended)) · ea_excl_ftv: 2,446.72 m² | MITECO Environmental Zoning · GO: 3-4 no ea_excl · CONDITIONAL: 1-2/NODATA/0 alone · NO_GO: 0 + ea_excl | 🔴 **NO_GO** | Maximum MITECO environmental sensitivity (`GRAY_INDEX=0`) coinciding with WFS exclusion indicator `ea_indicador_excl_ftv` (`ind_15_cam_sant`). |
| 3. **Hydrology & Flood Risk** | Hard overlap: 0.00 m² (0.00%) · Dist. watercourse/DPH: 696.84 m | TRLA (DPH & Police Zone <= 100 m), SNCZI & PATRICOVA · NO_GO >= 80% hard | 🟢 **GO** | No overlap with DPH, SNCZI floodplains (ZFP/Q10/Q100/Q500), or PATRICOVA 1-6/Geomorphological; nearest watercourse/DPH at 696.84 m (> 100 m). |
| 4. **Livestock Droveways (*Vías Pecuarias*)** | Legal band overlap: 0.00 m² · Min. band dist.: 32.84 m | Law 3/1995 & Law 3/2014 CV · GO: 0 m² & >= 5.0 m · CONDITIONAL: > 0 m² or < 5.0 m · NO_GO >= 80% | 🟢 **GO** | No overlap with legal droveway corridors (0.00 m²; minimum distance 32.84 m >= 5.0 m). `Cañada de Benabal` officially verified (legal edge at 32.84 m >= 5.0 m). Phase 2 note: account for the 7 droveways within < 2,000 m for logistics and grid evacuation. |
| 5. **Urban Planning & Zoning (Torás)** | Incompatible area (SNU-P/Urban): 4,886.73 m² (71.29%) | LOTUP / PGOU Torás & DL 14/2020 + Law 6/2024 · GO: SNU-C · CONDITIONAL < 80% or N/A · NO_GO >= 80% | 🟡 **CONDITIONAL** | Partial incompatible overlap with zoning (4,886.73 m² / 71.29% < 80%, protected forestry/road SNU-P in Torás vs. remaining SNU-C from municipal boundary shift). Requires municipal urban compatibility certificate and PGOU verification. |
| 6. **Forestry, PATFOR & Subparcel b** | National+GVA forestry union: 6,854.64 m² (100.00%) · MFE25: 1,391.79 m² · GVA: 6,854.64 m² | Law 43/2003, Forestry Law 3/1993 CV & PATFOR (D 58/2013) · NO_GO >= 80% | 🔴 **NO_GO** | Combined official forestry cartography (National MFE25/Public Forests + GVA IVM.Montes/MFE50/PATFOR) covers 6,854.64 m² (100.00% >= 80%) of the parcel [Public Forests: 0.00 m²; MFE25: 1,391.79 m²; GVA Union: 6,854.64 m²], encompassing cadastral subparcel `'b'` (`PINAR MADERABLE`, 1,402 m²). Severe forestry incompatibility under Law 3/1993 CV and PATFOR (Decree 58/2013). |
| 7. **Cultural Heritage, Landscape & Connectivity** | BIC overlap: 0.00 m² (0.00%) · Other layers: 0 overlap(s) | Cultural Heritage Law 4/1998 CV & Territorial Strategy CV · NO_GO >= 80% BIC | 🟢 **GO** | No overlap with BIC, cultural heritage, protected landscape, or ecological corridors (nearest feature at 313.29 m). |
| 8. **EIA Fit & Valencian Regulations** | EIA: EXENTA_UMBRAL_ESTATAL · Net free area: 0.00 m² (0.00%) | Law 21/2013 + RD 445/2023 & DL 14/2020 + Law 6/2024 | 🔴 **NO_GO** | Absolute territorial incompatibility in current status: net unconstrained area = 0.00 m² and forestry/PATFOR verdict = NO_GO (national EIA status: `EXENTA_UMBRAL_ESTATAL`). Deploying panels is not viable without prior reclassification/sectoral authorization or site relocation. |

### Conditions & Follow-Up for Phase 2
1. Biodiversity criterion: verify indirect impact on RN2000 (distance 8.07 m).
2. Phase 2 follow-up (Droveways): maintain fencing/trench setbacks from `Cañada de Benabal` (legal band at 32.84 m).
3. Urban Planning criterion: obtain municipal urban compatibility certificate in TORAS for SNU-P/SNU-C.

> **Didactic takeaway on Gate 1 (`NO_GO`):** In professional solar development, catching a **regulatory `NO_GO` in Phase 1 is a technical and financial success**, because it prevents spending capital on detailed engineering, grid-access fees, and lease agreements for land that is currently unbuildable (**100.00% hard exclusion**; net unconstrained area = **0.00 m²**). To pursue a real buildable project in Phase 2, relocation to clear agricultural **`SNU-C`** parcels free of forestry classification and binding exclusions would be required.

---

## 12. SDD Quality Control (`pytest`) & Unaffected Layers Within `2,000 m`

### Official Layers With Zero Presence Within 2,000 m
* `ENP:enp_2024` (IEPNB — Biodiversity): *No features detected within 2,000 m*
* `espacios_protegidos:ibas` (IEPNB — Biodiversity): *No features detected within 2,000 m*
* `agua:DPH_Deslindado` (MITECO — Hydrology): *No features detected within 2,000 m*
* `agua:DPH_Estimado` (MITECO — Hydrology): *No features detected within 2,000 m*
* `agua:ZI_Laminas_ZFP` (MITECO — Hydrology): *No features detected within 2,000 m*
* `agua:Zi_laminas_q10` (MITECO — Hydrology): *No features detected within 2,000 m*
* `agua:Zi_laminas_q100` (MITECO — Hydrology): *No features detected within 2,000 m*
* `agua:Zi_laminas_q500` (MITECO — Hydrology): *No features detected within 2,000 m*
* `agua:rios_mdt100` (MITECO — Hydrology): *No features detected within 2,000 m*
* `ms:IVM.Urbano` (GVA_ICV — Urban Planning & Land Use): *No features detected within 2,000 m*
* `ms:IVR.TFEPATFOR` (GVA_ICV — Forestry & PATFOR): *No features detected within 2,000 m*
* `ms:IVM.ENP` (GVA_ICV — Biodiversity & Wetlands GVA): *No features detected within 2,000 m*
* `ms:IVM.Humedales` (GVA_ICV — Biodiversity & Wetlands GVA): *No features detected within 2,000 m*
* `ordenacion_territorial/MapServer/4 (PATRICOVA Peligrosidad 1)` (GVA_ICV — PATRICOVA Flood Risk & Watercourses): *No features detected within 2,000 m*
* `ordenacion_territorial/MapServer/5 (PATRICOVA Peligrosidad 2)` (GVA_ICV — PATRICOVA Flood Risk & Watercourses): *No features detected within 2,000 m*
* `ordenacion_territorial/MapServer/6 (PATRICOVA Peligrosidad 3)` (GVA_ICV — PATRICOVA Flood Risk & Watercourses): *No features detected within 2,000 m*
* `ordenacion_territorial/MapServer/7 (PATRICOVA Peligrosidad 4)` (GVA_ICV — PATRICOVA Flood Risk & Watercourses): *No features detected within 2,000 m*
* `ordenacion_territorial/MapServer/8 (PATRICOVA Peligrosidad 5)` (GVA_ICV — PATRICOVA Flood Risk & Watercourses): *No features detected within 2,000 m*
* `ordenacion_territorial/MapServer/9 (PATRICOVA Peligrosidad 6)` (GVA_ICV — PATRICOVA Flood Risk & Watercourses): *No features detected within 2,000 m*
* `ms:IVM.CulturalPol` (GVA_ICV — Heritage, Landscape & Connectivity): *No features detected within 2,000 m*
* `ms:IVR.Cultura.BIC.Entornos` (GVA_ICV — Heritage, Landscape & Connectivity): *No features detected within 2,000 m*
* `ms:IVM.ConectoresPol` (GVA_ICV — Heritage, Landscape & Connectivity): *No features detected within 2,000 m*
* `ms:IVR.CorredoresTerritoriales` (GVA_ICV — Heritage, Landscape & Connectivity): *No features detected within 2,000 m*

### Traceability & Artifacts Summary
* **Raw download manifest (`SHA-256`):** [`data/raw/phase1/manifest_phase1.json`](../data/raw/phase1/manifest_phase1.json) (**54 verified official artifacts**).
* **Exclusion zones in `EPSG:25830`:** [`data/processed/phase1_exclusion_zones_epsg25830.geojson`](../data/processed/phase1_exclusion_zones_epsg25830.geojson).
* **Net buildable area in `EPSG:25830`:** [`data/processed/phase1_net_buildable_epsg25830.geojson`](../data/processed/phase1_net_buildable_epsg25830.geojson).
* **Interactive multi-layer map (`EPSG:4326`):** [`reports/maps/01_afecciones_ambientales.html`](maps/01_afecciones_ambientales.html).
* **Consolidated JSON contract:** [`data/processed/phase1_summary.json`](../data/processed/phase1_summary.json).
