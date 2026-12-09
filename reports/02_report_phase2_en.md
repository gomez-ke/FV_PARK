# Didactic Report — Phase 2: Setbacks, Layout, Solar Resource (PVGIS) & Grid Evacuation (Gate 2)

**Project:** Solar Photovoltaic Feasibility Study (`FV_DANI`)  
**Analyzed Cadastral Reference:** `12114A002001050000QP`  
**Verified Location:** **TORAS** (INE `12114`), **CASTELLÓN**, **Valencian Community** (*Comunitat Valenciana*)  
**SDD Specification:** `SPEC-02-red-recurso-layout` (`RF-020` to `RF-025`)  
**Official Metric CRS:** `EPSG:25830` (web display in `EPSG:4326` with zero metric calculations)  
**Verified Data Sources:** [`phase2_summary.json`](../data/processed/phase2_summary.json) | [`manifest_phase2.json`](../data/raw/phase2/manifest_phase2.json) | [`02_red_recurso_layout.html`](maps/02_red_recurso_layout.html)

---

## 1. Continuity from Phase 1: Why Proceed If Gate 1 Was `NO_GO`?

In **Phase 1** (`SPEC-01-urban-ambiental`), the regulatory **Gate 1** verdict was 🔴 **`NO_GO`** with **0.00 m² unconstrained** due to complete overlap with forestry classification (`ms:IVM.Montes` at 100% and subparcel `b` `PINAR MADERABLE`), plus maximum MITECO environmental sensitivity (`GRAY_INDEX = 0`, `ind_15_cam_sant`).

In professional solar development, it is critical **not to conflate** two distinct questions:
1. **Does current regulation allow building on this parcel today?** → Inherited Phase 1 answer: 🔴 **`NO_GO`**.
2. **From a pure engineering standpoint (usable space after setbacks, solar resource, and grid proximity), how would the plant be designed and what technical verdict would it earn?** → Phase 2 own answer: 🟡 **`CONDITIONAL`** (`CONDICIONADO`).

> **Phase 2 methodological note:** The binding Phase 1 regulatory verdict (Gate 1) remains `NO_GO` with 0.00 m² free due to forestry classification (`IVM.Montes` 100% and subparcel `'b'` `PINAR MADERABLE`) and maximum MITECO sensitivity (`GRAY_INDEX=0`). By express instruction of this technical-didactic study, physical envelopes `B1` (5.0 m boundary setback + 10.0 m road setback along `12114A00209019` and `Carretera de la Estación`) and `B2` (additional deduction of the `MFE25 ∪ MFE50` forest patch) are computed in `EPSG:25830`.

---

## 2. Physical Setbacks & Net Buildable Area (`Scenarios B1 & B2` in `EPSG:25830`)

### What Are Setbacks and Why Do They Reduce Usable Area?
Even with an entire rural property, panels can never be driven right onto the perimeter fence or flush against a road shoulder. A **setback** (*retranqueo*) is a mandatory perimeter safety strip designed to:
* Allow **maintenance vehicles and firefighters** to circulate around trackers or fixed tables.
* Avoid **fence shading** and comply with minimum distances to neighboring properties (**`5.0 m` from boundaries**).
* Respect public road easements and safety zones (**`10.0 m` from adjacent public road domain**).

To prevent **double counting** at corners where the 5.0 m boundary strip and the 10.0 m road strip intersect, the geometric calculation in `EPSG:25830` subtracts the boundary setback first and then only the net additional road-setback area.

| Scenario (`EPSG:25830`) | Gross Area | Boundary Setback (5.0 m) | Add. Road Setback (10.0 m) | `MFE` Forestry Deduction | Resulting Net Area |
| :--- | ---: | ---: | ---: | ---: | :--- |
| **Scenario B1** (Physical setbacks only) | 6,854.64 m² | -2,569.38 m² | -125.49 m² | 0.00 m² | **4,159.77 m²** (0.4160 ha · 60.69%) |
| **Scenario B2** (`B1` minus `MFE25 ∪ MFE50` patch) | 6,854.64 m² | -2,569.38 m² | -125.49 m² | -662.99 m² | **3,496.78 m²** (0.3497 ha · 51.01%) |

* **`MFE` forest patch inside gross parcel:** `MFE25` (**1,391.79 m²**) and `MFE50` (**1,394.32 m²**), forming a non-overlapping union of **1,458.55 m²**. Subtracted from `B1`, it removes an additional **662.99 m²** net (the remainder already lay inside the setback strips).
* **Cadastral agricultural building (`20.0 m²`):** Catastro OVC DNPRC declares a 20.0 m² agricultural structure (use `AGRARIO / INDUSTRIA NO FABRIL`, year 1999). However, the INSPIRE WFS `cp:CadastralParcel` service only delivers the outer parcel boundary with no separate building footprint polygon; under the Zero-Hallucination policy, no invented geometry is subtracted from B1/B2, and its exact position must be staked out via topographic survey.

---

## 3. Geometric Sizing & Layout Comparison (`Fixed South 2V` vs. `1-Axis N-S Tracker 1V`)

### Key PV Plant Layout Concepts
1. **Worst-case shading day (`December 21 (winter solstice)`, `09:00–15:00` solar time):** On **December 21**, the Sun reaches its lowest annual elevation. At the parcel's real latitude (**39.945692°**), solar altitude drops to **14.00°** at 09:00/15:00 (and **26.61°** at solar noon).
2. **Row *Pitch*:** Center-to-center distance between consecutive rows of panels. With a table chord of **4.576 m** tilted at **28.0°**, the theoretical minimum pitch so the front row casts zero shadow on the back row on December 21 is **10.45 m** (equivalent to `max_gcr_no_shading = 0.4380`). Design pitch applied: **10.45 m**.
3. **GCR (*Ground Coverage Ratio*):** Ratio of module chord to row pitch (`table_chord_m / pitch_m`).
   * For **Fixed Structure `2V`**, GCR is **0.4379** (compact N-S, requiring 10.45 m pitch to avoid winter shading).
   * For **1-Axis N-S Horizontal Tracker `1V`**, the axis runs horizontal (`0.0°`) North-South and modules track East-West up to **±55°**, with a nominal GCR of **0.3800** (pitch **5.99 m**).
4. ***Backtracking*:** At sunrise and sunset, if parallel tracker rows kept pointing steeply at the Sun, they would shade each other. The ***backtracking*** algorithm gradually flattens the trackers once the transverse solar angle exceeds the **critical angle $\arccos(\text{GCR}) = 67.67°$**, eliminating direct row-to-row shading.
5. **Strings, Transformer Station (`CT`) reservation & `DC/AC` Ratio:**
   * **Utility 580 Wp (144 half-cell, 2.278 × 1.134 m)** modules are wired in series into complete **14-module strings**.
   * Before placing tables, a **Transformer Station / inverter pad (`6.0 × 4.0 m = 24.00 m²`)** is reserved inside the net polygon as close as possible to road access (`Carretera de la Estación`).
   * The **`DC/AC` Ratio (`1.20`)** indicates how many peak DC watts (`kWp`) of panels are installed per nominal AC watt (`kWac`) of inverter capacity. Oversizing the DC field by 20% better captures shoulder-hour irradiance without overspending on inverters.

| Layout ID | Env. | Technology | Tilt / Rotation | *Pitch* | GCR | Critical *Backtracking* Angle | Tables | Modules (Strings) | Peak / AC Power | DC/AC | Plant Footprint | Usable Area after CT | Density (MWp/ha) |
| :--- | :---: | :--- | :---: | ---: | ---: | :---: | ---: | :---: | :--- | ---: | ---: | ---: | ---: |
| **B1_FIXED** | B1 | Fixed South (`2V`) | 28.0° | 10.45 m | 0.4379 | — | 31 | 434 (31×14) | **251.72 kWp** (0.2098 MWac) | 1.20 | 1,009.28 m² | 4,135.77 m² | 0.6086 |
| **B1_TRACKER** | B1 | 1-Axis N-S Tracker (`1V`) | 0.0° (max 55°) | 5.99 m | 0.3800 | 67.67° | 31 | 434 (31×14) | **251.72 kWp** (0.2098 MWac) | 1.20 | 1,139.49 m² | 4,135.77 m² | 0.6086 |
| **B2_FIXED** | B2 | Fixed South (`2V`) | 28.0° | 10.45 m | 0.4379 | — | 25 | 350 (25×14) | **203.00 kWp** (0.1692 MWac) | 1.20 | 813.93 m² | 3,472.78 m² | 0.5845 |
| **B2_TRACKER** ⭐ | B2 | 1-Axis N-S Tracker (`1V`) | 0.0° (max 55°) | 5.99 m | 0.3800 | 67.67° | 26 | 364 (26×14) | **211.12 kWp** (0.1759 MWac) | 1.20 | 955.70 m² | 3,472.78 m² | 0.6079 |

* **Geometric validation (`within`):** Every generated table strictly satisfies `within(usable_envelope)` in `EPSG:25830` without encroaching on setbacks, the `MFE` patch in `B2`, or the Transformer Station pad.
* **Recommended technical selection:** `B2_TRACKER` (211.12 kWp / 26 tables / 364 modules) is recommended: it prioritizes envelope `B2` respecting the `MFE` forest patch while maximizing installable peak capacity inside `B2`.

---

## 4. Official Solar Resource (`PVGIS v5.3` JRC), Interannual Uncertainty & `8,760 h TMY`

### What Do `GHI`, `DNI`, and `GII` Mean?
* **`GHI` (*Global Horizontal Irradiance*):** Total solar energy arriving per square meter on a flat horizontal surface (useful for comparing climates across regions).
* **`DNI` (*Direct Normal Irradiance*):** Direct solar beam energy arriving perpendicular to the solar disk (crucial for 1-axis trackers and clear-sky sites).
* **`GII` (*Global In-plane Irradiance*, `H(i)_y`):** Actual irradiation hitting **the tilted plane of our panels** after accounting for tilt, azimuth, and topographic horizon shading.

> **PVGIS vs. compass azimuth convention:** Layout engineering uses compass bearings (`180° = South`), whereas the European **PVGIS** API defines `aspect = 0°` as **South** (`-90° = East`, `+90° = West`). For horizontal single-axis trackers (`inclined_axis`), PVGIS returns azimuth `"-"` (`None`).

### A. Specific Yield Comparison `PVcalc` (`PVGIS-SARAH3`, DEM horizon enabled, system losses `14%`)
The DEM elevation registered by PVGIS is **915.0 m** (consistent with IGN MDT05's 917.02 m), with a 360° horizon profile (`printhorizon`) of **49 points** (maximum obstruction **5.0°**, mean **2.33°**).

| PVGIS Configuration | Tilt | PVGIS Azimuth | Specific Yield (`E_y`) | In-Plane Irradiation (`H(i)_y`) | Std. Dev. (`SD_y`) | AOI Loss | Spectral Loss | Temp/Irrad Loss | Total Losses |
| :--- | ---: | :---: | ---: | ---: | :---: | ---: | ---: | ---: | ---: |
| **PVGIS Optimal Fixed** (`fixed_optimal`) | 38.0° | -4.0° (PVGIS) | **1,603.26 kWh/kWp** | 2,049.77 kWh/m² | ±58.00 kWh/kWp | -2.62% | 0.65% | -7.21% | **-21.78%** |
| **Design Fixed** (`fixed_design`) | 28.0° | 0.0° (PVGIS) | **1,582.93 kWh/kWp** | 2,026.72 kWh/m² | ±55.36 kWh/kWp | -2.73% | 0.62% | -7.20% | **-21.90%** |
| **1-Axis Horiz. Tracker** (`tracker_1axis`) | 0.0° | N-S Axis (`-` in PVGIS) | **1,919.42 kWh/kWp** | 2,429.15 kWh/m² | ±68.90 kWh/kWp | -1.71% | 0.53% | -7.02% | **-20.98%** |

* **1-axis tracker gain vs. 28° fixed:** The tracker generates **1,919.42 kWh/kWp/yr** versus **1,582.93 kWh/kWp/yr** for design fixed (**+21.26%** per unit of installed capacity).

### B. Monthly Distribution (`12` months — Design Fixed vs. 1-Axis Tracker)

| Month | Design Fixed `H(i)_m` (kWh/m²) | Design Fixed `E_m` (kWh/kWp) | Tracker `H(i)_m` (kWh/m²) | Tracker `E_m` (kWh/kWp) |
| :--- | ---: | ---: | ---: | ---: |
| January (01) | 132.52 | **110.44** | 125.35 | **106.06** |
| February (02) | 135.80 | **111.55** | 141.05 | **118.10** |
| March (03) | 167.10 | **134.26** | 191.84 | **157.25** |
| April (04) | 174.88 | **137.41** | 219.87 | **175.75** |
| May (05) | 198.73 | **152.99** | 268.00 | **209.53** |
| June (06) | 208.92 | **156.71** | 290.04 | **220.81** |
| July (07) | 225.36 | **166.59** | 311.52 | **233.62** |
| August (08) | 208.14 | **155.39** | 274.20 | **208.06** |
| September (09) | 171.24 | **130.83** | 204.45 | **159.23** |
| October (10) | 154.48 | **121.40** | 166.05 | **133.16** |
| November (11) | 126.07 | **102.99** | 123.21 | **102.45** |
| December (12) | 123.48 | **102.37** | 113.56 | **95.40** |

### C. Multi-Year Series `MRcalc` (`2005–2023`) & Interannual Uncertainty for `P50 / P90`
A single year can be unusually sunny or cloudy. For bankability analysis, we examine the **19-year** historical series in PVGIS `MRcalc` to compute the **interannual standard deviation** ($\sigma$ in `kWh/m²` and `%`), which feeds Phase 3 median **`P50`** and conservative **`P75 / P90`** yield estimates:

| Solar Variable | Period | Annual Mean | Std. Dev. (`ddof=1`) | Interannual Uncertainty ($\sigma$ %) | Annual Min | Annual Max |
| :--- | :---: | ---: | ---: | ---: | ---: | ---: |
| **GHI** (Global Horizontal Irradiation) | 2005–2023 (19 yrs) | **1,723.67 kWh/m²** | ±51.62 kWh/m² | **2.99%** | 1,634.47 | 1,822.44 |
| **GII_opt** (Optimal Plane Irradiation) | 2005–2023 (19 yrs) | **2,047.74 kWh/m²** | ±75.40 kWh/m² | **3.68%** | 1,941.76 | 2,185.09 |
| **GII_design** (Design Plane Irradiation (28°)) | 2005–2023 (19 yrs) | **2,026.72 kWh/m²** | ±71.81 kWh/m² | **3.54%** | 1,921.09 | 2,159.52 |
| **DNI** (Direct Normal Irradiation) | 2005–2023 (19 yrs) | **2,026.61 kWh/m²** | ±107.81 kWh/m² | **5.32%** | 1,855.93 | 2,240.99 |

* **Typical Meteorological Year (`TMY`):** Downloaded and validated with exactly **8,760 hours** in [`data/raw/phase2/pvgis/pvgis_tmy_8760h.json`](../data/raw/phase2/pvgis/pvgis_tmy_8760h.json), ready for Phase 3 hourly `pvlib` simulation.

### D. Preliminary Energy Balance (`Layout × PVGIS`)

| Layout ID | DC Capacity | AC Capacity | Specific Yield | Preliminary Annual Energy (`P50`) | Capacity Factor (DC) | Uncertainty $\sigma$ |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| **B1_FIXED** | 251.72 kWp | 209.77 kWac | 1,582.93 kWh/kWp | **398.46 MWh/yr** | 18.07% | ±3.54% |
| **B1_TRACKER** | 251.72 kWp | 209.77 kWac | 1,919.42 kWh/kWp | **483.16 MWh/yr** | 21.91% | ±3.68% |
| **B2_FIXED** | 203.00 kWp | 169.17 kWac | 1,582.93 kWh/kWp | **321.33 MWh/yr** | 18.07% | ±3.54% |
| **B2_TRACKER** | 211.12 kWp | 175.93 kWac | 1,919.42 kWh/kWp | **405.23 MWh/yr** | 21.91% | ±3.68% |

---

## 5. Electrical Grid (`OSM` + `GVA 2601_Fotovoltaicas`), Capacity & Evacuation

### Distribution Grid (`i-DE`) vs. Transmission Grid (`REE`) & Regulation (`RD 1183/2020`)
Spain's power grid operates at two main voltage tiers:
* **Distribution Grid (`i-DE Redes Eléctricas Inteligentes (Iberdrola Distribución)` in Castellón):** Operates **Medium Voltage (`~20–30 kV`)** lines and distribution substations. This is the logical connection tier for small-to-medium plants like ours (**0.1759 MWac**), using a Transformer Station stepping up from low voltage (~`800 V`) to `20 kV`.
* **Transmission Grid (`Red Eléctrica de España (REE)`):** Operates **High Voltage (`>= 220 kV`, e.g., `400 kV`)** transmission corridors. Building a `220 kV` step-up substation for a sub-`1 MW` plant is economically unfeasible, so HV infrastructure is analyzed solely as territorial context.

### A. Nearby Grid Infrastructure Inventory (`OSM` within 15 km + `GVA 2601` within 20 km)
In OpenStreetMap (`<= 15 km`), **5 substations**, **3 High-Voltage lines**, and **40 Medium-Voltage lines/cables** were inventoried:

| Nearest Element | Source | Name / ID | Category / Tag | Voltage / Power | Minimum Distance (`EPSG:25830`) |
| :--- | :---: | :--- | :---: | :---: | ---: |
| **Medium-Voltage Line (OSM)** | OSM | Unnamed | `power=minor_line` | N/A / N/A | **3,004.09 m** |
| **Substation (OSM)** | OSM | Subestación El Campo | `power=substation` | 220 kV / N/A | **4,708.86 m** |
| **High-Voltage Line (OSM)** | OSM | Unnamed | `power=line` | 220 kV / N/A | **4,758.76 m** |
| **Evacuation Line (GVA 2601)** | GVA_2601 | VALENTIA EDETANOTUM FV3 | `Tramitacion` | 30 kV / N/A | **10,219.02 m** |
| **Substation (GVA 2601)** | GVA_2601 | SET MUELA | `Tramitacion` | N/A / N/A | **12,706.07 m** |

### B. Competing PV Projects & Filings (`GVA 2601_Fotovoltaicas`, `20 km` radius)
Querying the official Generalitat Valenciana WFS reveals whether other developers already operate plants or have pending filings competing for local grid capacity:

| Administrative Status (`GVA 2601_Fotovoltaicas`) | Features Detected (`<= 20 km`) |
| :--- | ---: |
| `Tramitacion` (In permitting) | 12 |
| `LocalizacionExpedientes` (Project locations) | 6 |
| `Desestimadas` (Rejected/Dismissed) | 2 |
| `Explotacion` (Operational) | 2 |

| Nearby PV Filing / Plant | Status | Declared Capacity | Distance (`EPSG:25830`) |
| :--- | :---: | ---: | ---: |
| PARQUE SOLAR LA LAGUNA | `LocalizacionExpedientes` | N/A | **3,345.22 m** |
| PARQUE SOLAR LA LAGUNA | `Desestimadas` | 16.000 MW | **3,445.22 m** |
| PFV Viver | `LocalizacionExpedientes` | N/A | **3,979.45 m** |
| PFV Viver | `Explotacion` | 1.000 MW | **4,078.96 m** |
| PFV MARBRUMAU | `LocalizacionExpedientes` | N/A | **5,300.24 m** |
| PFV MARBRUMAU | `Desestimadas` | 47.500 MW | **5,399.92 m** |
| VALENTIA EDETANOTUM FV3 | `LocalizacionExpedientes` | N/A | **10,119.05 m** |
| VALENTIA EDETANOTUM FV3 | `Tramitacion` | N/A | **12,022.94 m** |
| VALENTIA EDETANOTUM FV3 | `Tramitacion` | 200.000 MW | **12,083.86 m** |
| PFV ALTURA III | `LocalizacionExpedientes` | N/A | **14,952.44 m** |
| PFV ALTURA III | `Tramitacion` | N/A | **15,036.02 m** |
| PF ALTURA III | `Tramitacion` | 0.990 MW | **15,052.06 m** |
| PFV Alcublas | `LocalizacionExpedientes` | N/A | **15,381.64 m** |
| PFV Alcublas | `Explotacion` | 2.076 MW | **15,481.37 m** |

### C. Nodal Access Capacity (*Zero-Hallucination Policy*)
* **Current status:** **`CONSULTA_PORTAL_REQUERIDA`** (Official portal query required)
* **Verified available capacity (`available_capacity_mw`):** **`None` (unknown without official portal access)**
* **Regulatory justification (`RD 1183/2020` & `CNMC Circular 1/2021`):** No local official capacity file exists in `data/raw/phase2/capacity/`. Zero-Hallucination policy: `available_capacity_mw=None`. Requires querying the official portal of `i-DE Redes Eléctricas Inteligentes` (MV distribution) or `Red Eléctrica de España - REE` (HV transmission) pursuant to RD 1183/2020 and CNMC Circular 1/2021.

### D. Preliminary Evacuation Corridors & Territorial Crossings

#### Option A — Medium-Voltage Connection (`MT_DISTRIBUTION`)
* **Tie-in target:** OSM MV Line `way/362296924` (Medium Voltage, voltage untagged in OSM)
* **Preliminary straight-line length (`EPSG:25830`):** **3,004.09 m** (±5.0 m easement strip → **30,119.29 m²**)
* **Exceeds Phase 1 2,000 m radius:** **Yes** — The corridor (3,004.09 m) **exceeds the 2,000 m cartographic radius** downloaded in Phase 1 (`exceeds_phase1_2km_buffer = True`). Under the *Zero-Hallucination* policy, exact crossings are verified for the first 2,000 m and the remaining segment requires extending the territorial inventory.
* **Critical territorial alerts:** `Cañada de Benabal`: **No** | Natura 2000: **No** | Forestry (`IVM/MFE`): **Yes**
* **Intersected Phase 1 layers (14):** `Montes Públicos y Catalogados`, `Mapa Forestal de España MFE25 (Usos Forestales)`, `ms:Planeamiento.Clasificacion`, `ms:Planeamiento.Zonificacion`, `ms:IVM.Montes`, `ms:IVR.Montes`, `forestal/MapServer/25 (Montes Conselleria)`, `forestal/MapServer/41 (MFE50 Forestal)`, `ordenacion_territorial/MapServer/3 (Red de Cauces PATRICOVA)`, `ms:IVM.PaisajePol`, `Vial (track)`, `Vial: Camino de Monleón (unclassified)`, `Vial: Pista Aguamala (track)`, `Vial: grade3 (track)`
* **Required crossing permits & authorizations:**
  1. Forestry authorization / woodland occupation (Valencian Forestry Law 3/1993 / PATFOR)
  2. Urban planning compatibility on Protected Non-Developable Land (LOTUP / Municipality)
  3. Watercourse crossing authorization / PATRICOVA compatibility
  4. Landscape integration / heritage or territorial connectivity report
  5. Road / public road domain crossing authorization (road authority)
  6. Extension of environmental/territorial inventory beyond the 2,000 m Phase 1 radius (Zero-Hallucination)

#### Option B — HV Substation Connection (`AT_SUBSTATION`)
* **Tie-in target:** OSM Substation `Subestación El Campo` (220 kV)
* **Preliminary straight-line length (`EPSG:25830`):** **4,708.86 m** (±5.0 m easement strip → **47,166.99 m²**)
* **Exceeds Phase 1 2,000 m radius:** **Yes** — The corridor (4,708.86 m) **exceeds the 2,000 m cartographic radius** downloaded in Phase 1 (`exceeds_phase1_2km_buffer = True`). Under the *Zero-Hallucination* policy, exact crossings are verified for the first 2,000 m and the remaining segment requires extending the territorial inventory.
* **Critical territorial alerts:** `Cañada de Benabal`: **Yes** | Natura 2000: **Yes** | Forestry (`IVM/MFE`): **Yes**
* **Intersected Phase 1 layers (18):** `Vía Pecuaria: Colada de Monleon`, `Cañada de Benabal`, `Indicador Exclusión Fotovoltaica MITECO`, `Red Natura 2000 (LIC/ZEC/ZEPA)`, `Montes Públicos y Catalogados`, `Mapa Forestal de España MFE25 (Usos Forestales)`, `Red General de Vías Pecuarias (IEPNB)`, `Vías Pecuarias Comunitat Valenciana (ICV MapServer/9)`, `ms:Planeamiento.Clasificacion`, `ms:Planeamiento.Zonificacion`, `ms:IVM.Montes`, `ms:IVR.Montes`, `forestal/MapServer/25 (Montes Conselleria)`, `forestal/MapServer/41 (MFE50 Forestal)`, `ms:IVM.RN2000`, `Vial: Cañada de Benabal (track)`, `Vial: Vía Verde Ojos Negros (path)`, `Vial: grade3 (track)`
* **Required crossing permits & authorizations:**
  1. Livestock droveway crossing authorization (Law 3/2014 CV)
  2. Livestock droveway occupation/crossing authorization (`Cañada de Benabal`, Law 3/2014 CV)
  3. Environmental assessment / compatibility with MITECO site or indicator
  4. Natura 2000 Impact Assessment (Art. 46 Law 42/2007)
  5. Forestry authorization / woodland occupation (Valencian Forestry Law 3/1993 / PATFOR)
  6. Urban planning compatibility on Protected Non-Developable Land (LOTUP / Municipality)
  7. Road / public road domain crossing authorization (road authority)
  8. Extension of environmental/territorial inventory beyond the 2,000 m Phase 1 radius (Zero-Hallucination)

---

## 6. Final Gate 2 Matrix (`Dual Verdict: Inherited Phase 1 vs. Technical Phase 2`)

| Gate 2 Verdict Dimension | Verdict | Practical Interpretation |
| :--- | :---: | :--- |
| **Inherited Phase 1 Verdict (`Gate 1`)** | 🔴 **NO_GO** | Maintains the active territorial block (**0.00 m²** free in Phase 1). |
| **Phase 2 Own Technical Verdict** | 🟡 **CONDITIONAL** | Evaluates pure engineering only: land after setbacks, PVGIS, grid, corridor, and capacity. |
| **Consolidated Global Verdict (`Gate 2`)** | 🔴 **NO_GO** | Combines the Phase 1 block with the Phase 2 technical verdict. |

| Gate 2 Technical Criterion | Measured Value (`EPSG:25830`) | Threshold / Reference | Verdict | Technical Justification |
| :--- | :--- | :--- | :---: | :--- |
| 1. **Installable Capacity After Setbacks (B1/B2)** | Max: 251.72 kWp (B1_FIXED) · Recommended (B2_TRACKER): 211.12 kWp (0.1759 MWac) | GO >= 500 kWp · CONDITIONAL (0, 500) kWp · NO_GO <= 0 kWp | 🟡 **CONDITIONAL** | Maximum fitted capacity after setbacks is 251.72 kWp (`B1_FIXED`) and the recommended option (`B2_TRACKER`) reaches 211.12 kWp (0.1759 MWac), below the optimal 500 kWp utility-scale threshold (small scale / self-consumption / aggregation with neighboring parcels). |
| 2. **Official Solar Resource (PVGIS v5.3)** | 1,919.42 kWh/kWp/yr (`tracker_1axis`) · `H(i)_y`: 2,429.15 kWh/m²/yr | GO >= 1,500 kWh/kWp/yr · CONDITIONAL 1,300–1,500 · NO_GO < 1,300 | 🟢 **GO** | Official PVGIS (`PVGIS-SARAH3`) solar resource is optimal for a 1-axis tracker (`tracker_1axis`): 1,919.42 kWh/kWp/yr (>= 1,500 kWh/kWp/yr), with in-plane irradiation of 2,429.15 kWh/m²/yr. |
| 3. **Grid Proximity (MV/HV)** | MV: 3,004.09 m · Substation: 4,708.86 m · HV: 4,758.76 m | GO <= 1,000 m (MV/Substation) · CONDITIONAL MV <= 5,000 m, Substation <= 15,000 m or HV alone <= 5,000 m · NO_GO > 15,000 m | 🟡 **CONDITIONAL** | Electrical infrastructure lies at intermediate distance (MV: 3,004.09 m <= 5,000 m; Substation: 4,708.86 m <= 15,000 m), creating an evacuation line cost penalty. |
| 4. **Evacuation Corridor Environmental/Territorial Impact** | `MT_DISTRIBUTION`: 3,004.09 m · Crossings: 14 · >2 km Phase 1: Yes | GO: 0 crossings within <= 2,000 m · CONDITIONAL: crossings or > 2,000 m · NO_GO: no corridor or > 15,000 m | 🟡 **CONDITIONAL** | Primary corridor `MT_DISTRIBUTION` (3,004.09 m) intersects 14 Phase 1 territorial/environmental layers and exceeds the 2,000 m Phase 1 cartographic radius (requires extending inventory beyond 2 km). |
| 5. **Grid Access Capacity (`i-DE` / `REE`)** | Status: `CONSULTA_PORTAL_REQUERIDA` · Avail. capacity: `None` · Required (`B2_TRACKER`): 0.1759 MWac | GO: `VERIFICADA_ARCHIVO_LOCAL >= MWac` · CONDITIONAL: `CONSULTA_PORTAL_REQUERIDA` · NO_GO: `< MWac` | 🟡 **CONDITIONAL** | Under the Zero-Hallucination policy, available MW are never assumed without a local official document. Formal capacity query for 0.1759 MWac is required on the `i-DE` or `REE` portal (RD 1183/2020 and CNMC Circular 1/2021). |

### Conditions & Next Steps Toward Phase 3 (`pvlib` + Financial Model)
1. Inherited Phase 1 block (`Gate 1 = NO_GO`, 0.00 m² free): any real deployment requires lifting forestry/MITECO incompatibility or relocating.
2. Criterion 1 (Scale 211.12 kWp < 500 kWp): evaluate aggregation with neighboring parcels or self-consumption / small-scale generation fit.
3. Criterion 3 (MV grid proximity 3,004.09 m / Substation 4,708.86 m): confirm MV tie-in point and evacuation line budget in Phase 3/4.
4. Criterion 4 (`MT_DISTRIBUTION` corridor 3,004 m): process sectoral crossing permits and extend inventory beyond 2,000 m.
5. Criterion 5 (`i-DE`/`REE` capacity): verify real availability for 0.1759 MWac on the official DSO/TSO portal (RD 1183/2020).
6. Topographic stakeout of the cadastral agricultural building (20.0 m²) lacking a vector footprint in INSPIRE WFS.
7. Phase 3: run hourly simulation (8,760 h) with `pvlib` using the official TMY, plus P50/P75/P90 uncertainty and financial modeling.

> **Didactic closing takeaway for Phase 2:** Global Gate 2 Verdict: `NO_GO` | Inherited Phase 1 (`Gate 1`): `NO_GO` (0.00 m² free) | Technical Phase 2 Verdict: `CONDITIONAL`. Recommended technical option: `B2_TRACKER` (211.12 kWp / 0.1759 MWac, preliminary estimate 405.23 MWh/yr). Technical `NO_GO` criteria (0): None. Technical `CONDITIONAL` criteria (4): Installable Capacity After Setbacks, Grid Proximity, Evacuation Corridor Impact, Grid Access Capacity. From a pure engineering perspective, the site enjoys an **excellent solar resource** (**1,919.42 kWh/kWp/yr** on tracker, **`GO`**), but the **small individual parcel scale** (**211.12 kWp** in `B2_TRACKER` after setbacks and respecting the `MFE` pine stand) and the **3,004.09 m distance to the MV line** heavily condition economies of scale—quantified precisely in Phases 3 and 4.

---

## 7. SDD Quality Control, `SHA-256` Manifest & Artifact Traceability

* **Raw download manifest (`SHA-256`):** [`data/raw/phase2/manifest_phase2.json`](../data/raw/phase2/manifest_phase2.json) (**72 verified official artifacts**: 6 PVGIS v5.3 + 66 OSM/GVA `2601_Fotovoltaicas`).
* **Setbacks & envelopes `EPSG:25830`:** [`data/processed/phase2_setbacks_epsg25830.geojson`](../data/processed/phase2_setbacks_epsg25830.geojson), [`data/processed/phase2_net_b1_epsg25830.geojson`](../data/processed/phase2_net_b1_epsg25830.geojson), [`data/processed/phase2_net_b2_epsg25830.geojson`](../data/processed/phase2_net_b2_epsg25830.geojson).
* **Actual layouts `EPSG:25830`:** [`data/processed/phase2_layout_b1_fixed_epsg25830.geojson`](../data/processed/phase2_layout_b1_fixed_epsg25830.geojson), [`data/processed/phase2_layout_b1_tracker_epsg25830.geojson`](../data/processed/phase2_layout_b1_tracker_epsg25830.geojson), [`data/processed/phase2_layout_b2_fixed_epsg25830.geojson`](../data/processed/phase2_layout_b2_fixed_epsg25830.geojson), [`data/processed/phase2_layout_b2_tracker_epsg25830.geojson`](../data/processed/phase2_layout_b2_tracker_epsg25830.geojson).
* **Grid, PV filings & evacuation corridor `EPSG:25830`:** [`data/processed/phase2_grid_infra_epsg25830.geojson`](../data/processed/phase2_grid_infra_epsg25830.geojson), [`data/processed/phase2_gva_fv_epsg25830.geojson`](../data/processed/phase2_gva_fv_epsg25830.geojson), [`data/processed/phase2_evacuation_corridor_epsg25830.geojson`](../data/processed/phase2_evacuation_corridor_epsg25830.geojson).
* **Interactive multi-layer map (`EPSG:4326`):** [`reports/maps/02_red_recurso_layout.html`](maps/02_red_recurso_layout.html).
* **Consolidated JSON contract:** [`data/processed/phase2_summary.json`](../data/processed/phase2_summary.json).
