# Didactic Report — Phase 3: Hourly Energy Simulation (`8,760 h` with `pvlib`), Loss Tree, `P50/P90` Probabilistic Analysis & Gate 3

**Project:** Solar Photovoltaic Feasibility Study (`FV_DANI`)  
**Analyzed Cadastral Reference:** `12114A002001050000QP`  
**Verified Location:** **TORAS** (INE `12114`), **CASTELLÓN**, **Valencian Community** (*Comunitat Valenciana*) — Lat `39.945692°`, Lon `-0.68103°`, PVGIS DEM elevation `915.0 m` (IGN MDT05 `917.02 m`)  
**SDD Specification:** `SPEC-03-simulacion-pvlib` (`RF-030` to `RF-035`) · Physics engine **`pvlib 0.16.1`** (100% offline)  
**Simulated Scenarios:** `B2_FIXED`, `B2_TRACKER` | **Discarded Scenarios:** `B1_FIXED`, `B1_TRACKER`  
**Verified Sources:** [`phase3_summary.json`](../data/processed/phase3_summary.json) | [`phase3_inputs_manifest.json`](../data/processed/phase3_inputs_manifest.json) | [`phase3_hourly_b2_fixed.csv`](../data/processed/phase3_hourly_b2_fixed.csv) | [`phase3_hourly_b2_tracker.csv`](../data/processed/phase3_hourly_b2_tracker.csv)

---

## 1. Continuity from Phases 1 & 2, Explicit Discard of `B1` & Dual Verdict

Before analyzing a single kilowatt-hour, this simulation must be framed within the project's **Stage-Gate** decision discipline:

1. **Definitive discard of `B1` (`B1_FIXED`, `B1_TRACKER`):** Scenarios `B1_FIXED` and `B1_TRACKER` have been permanently discarded by express user decision. Phase 3 simulates solely envelope **`B2`** (`B2_FIXED` and `B2_TRACKER`), which respects the `MFE25 ∪ MFE50` woodland patch (`1,458.55 m²`), while keeping the inherited regulatory block from Phases 1 and 2 explicit. Thus, Phase 3 works exclusively on envelope **`B2`** (**3,496.78 m²**, `0.3497 ha`, `51.01%` of gross parcel area).
2. **Mandatory dual verdict (Inherited Regulatory vs. Phase 3 Energy Engineering):**
   * **Can we legally build on this parcel today?** → **Inherited Phase 1 Verdict (`Gate 1`):** 🔴 **NO_GO** (legally unconstrained area: **0.00 m²**) and **Inherited Phase 2 Global Verdict (`Gate 2`):** 🔴 **NO_GO** (Phase 2 technical: 🟡 **CONDITIONAL**). No Phase 3 energy calculation can override an environmental/forestry block.
   * **How does the simulated plant perform hour-by-hour in `B2`?** → **Phase 3 Own Technical Verdict (`Gate 3`):** 🟡 **CONDITIONAL**.
   * **Consolidated Global Verdict (`Gate 3`):** 🔴 **NO_GO** (deterministic priority rule `NO_GO > CONDITIONAL > GO`).

---

## 2. Anatomy of the Meteorological Resource (`8,760 h TMY`), `irradiance_time_offset` & DEM Horizon

### What Is a Typical Meteorological Year (`TMY`) and Why Normalize It to `2019` UTC?
A **`TMY` (*Typical Meteorological Year*)** is not a single historical calendar year, but a synthetic year stitched from **12 representative real months** statistically selected from different years in the `PVGIS-SARAH3` + `ERA5` historical archive. It spans exactly **`8,760` hours** (one non-leap year: `365 × 24 = 8,760 h`).

Because each month originates from a different year in the raw JSON (`data/raw/phase2/pvgis/pvgis_tmy_8760h.json`), we normalize all `YYYYMMDD:HHMM` timestamps to a **continuous non-leap reference calendar year (`2019` UTC)** with a strictly hourly, monotonic index (`2019-01-01T00:00:00+00:00` to `2019-12-31T23:00:00+00:00`) and **zero missing values (`NaN`)**.

### Why Is `irradiance_time_offset` So Important?
In the European `PVGIS-SARAH3` satellite dataset, irradiance tagged at `HH:00 UTC` is not measured at minute `:00` nor at the half-hour `:30`, but at the exact Meteosat satellite scan instant over our latitude, officially documented in the `TMY` file as **`irradiance_time_offset = +0.1699 h`** (`+10.19 min`).

> **Applied physical rationale:** Official `PVGIS-SARAH3` satellite offset (`+0.1699 h = +10.19 min`) applied to `HH:00 UTC` timestamps to align solar geometry `G(h) ≈ Gb(n)·cos(θ_z) + Gd(h)` without airmass artifacts. Arbitrarily shifting by `+30 min` would misalign solar position at sunrise and sunset relative to satellite measurements, introducing severe airmass and `Perez` transposition errors.

### Verified Site Climate Summary (`8,760 h TMY`)

| Meteorological Variable (Official `TMY`) | Verified Value | Didactic Meaning |
| :--- | ---: | :--- |
| Global Horizontal Irradiation (annual `GHI`) | **1,726.99 kWh/m²/yr** | Total solar energy on a flat horizontal surface. |
| Direct Normal Irradiation (annual `DNI`) | **2,027.51 kWh/m²/yr** | Direct beam perpendicular to the Sun (key for 1-axis trackers). |
| Diffuse Horizontal Irradiation (annual `DHI`) | **595.40 kWh/m²/yr** | Radiation scattered by atmosphere and clouds. |
| Mean ambient temperature (min / max) | **14.10 °C** (`-5.32` / `34.57 °C`) | Mid-mountain continental climate (`915.0 m`): boosts PV efficiency. |
| Official wind speed at `10 m` (`WS10m`) | **2.45 m/s** | Standard `ERA5` meteorological wind at 10 m above ground. |
| Adjusted wind speed at `2 m` (module height) | **1.94 m/s** | Scaled via power law (`10 m → 2 m`) for realistic convective cooling. |

### DEM Topographic Horizon Profile & Azimuth Conversion
The surrounding terrain horizon profile (`data/raw/phase2/pvgis/pvgis_printhorizon.json`) contains **`49` points** over `360°`, with a maximum obstruction of **`5.00°`** and a mean of **`2.33°`**. A critical point where silent bugs often occur is **azimuth convention**:
* **PVGIS convention (`A`):** `0° = South`, `-90° = East`, `+90° = West`, `±180° = North`.
* **Compass convention (`pvlib`):** `0° = North`, `90° = East`, `180° = South`, `270° = West`.
* **Conversion applied:** `az_compass = (A + 180) mod 360`, wrapping cleanly at `0°/360°` for continuous interpolation across North.

Applying the DEM horizon mask to the `TMY` yields **`0` h** of residual blocked hours with `DNI > 0` in both `B2_FIXED` and `B2_TRACKER`. This is completely expected: the PVGIS `TMY` already incorporates the local horizon (`use_horizon = true`), so our engine's `horizon_dem` stage guarantees physical consistency without double counting while safeguarding the pipeline if a horizon-free `TMY` is ever supplied.

---

## 3. Hourly Physical Simulation Chain (`pvlib` `8,760 h`)

In Phase 2, we obtained a first estimate by multiplying capacity by an annual PVGIS figure with flat `14%` system losses. In Phase 3, we model the full hour-by-hour physics in **`pvlib 0.16.1`** through a rigorous 6-link chain:

1. **Apparent solar position (`nrel_numpy`):** Computes exact solar elevation, zenith, and azimuth at `timestamp_utc + 0.1699 h` using real hourly elevation (`915.0 m`), pressure, and temperature.
2. **Fixed orientation vs. 1-axis tracking with *backtracking*:**
   * **`B2_FIXED`:** Fixed tables at **`28.0°`** facing South (**`180.0°`** compass, `GCR = 0.4379`).
   * **`B2_TRACKER`:** Horizontal North-South axis (`0.0°`, `180.0°`), mechanical rotation limit **`±55.0°`**, **`GCR = 0.38`**, and ***backtracking* enabled** (`pvlib.tracking.singleaxis`). At dawn and dusk, instead of allowing one row to shade the next, backtracking progressively flattens tracker angles to eliminate direct inter-row shading.
3. **Anisotropic `Perez` transposition (`POA`):** Converts `GHI`, `DNI`, and `DHI` into real Plane-of-Array (`POA`) irradiance accounting for circumsolar sky, horizon brightening, and ground albedo reflection.
4. **Front-glass optics (physical `IAM`) & *soiling*:** At oblique incidence angles, part of the light reflects off the glass. We apply the physical Fresnel model (`pvlib.iam.physical`) with anti-reflective coating (`n_ar`) for the beam component and a parameterized diffuse factor, followed by surface soiling losses.
5. **Wind adjustment `10 m → 2 m` & real cell temperature (`pvsyst_cell`):** Wind at panel height (`2 m`) is slower than at `10 m` due to ground friction (`v_2m = v_10m · (2/10)^0.143`, factor `0.7944`). Using `pvlib.temperature.pvsyst_cell` (`U_c`, `U_v`), we compute hourly cell temperature: heat reduces power (`γ_pdc = -0.30%/°C`), while cold high-altitude winter mornings (`T_cell < 25 °C`) actually produce **thermal gain**. Mean daytime cell temperature is **29.11 °C** (max **59.66 °C**) for `B2_FIXED` and **30.57 °C** (max **59.43 °C**) for `B2_TRACKER`.
6. **Electrical chain DC → AC Inverter (`DC/AC = 1.20`) & AC *clipping*:** After `LID`, mismatch, DC wiring, and inverter efficiency, whenever power exceeds rated inverter capacity (`169.17 kWac` fixed / `175.93 kWac` tracker), the inverter caps the excess (**AC *clipping***). Far from a defect, very low clipping confirms that **`DC/AC = 1.20`** utilizes the inverter effectively across the year: only **0.67%** (**2,434.16 kWh** across **324 h**, peak day `2019-04-09`) is clipped in `B2_FIXED` and **0.34%** (**1,441.43 kWh** across **310 h**, peak day `2019-05-16`) in `B2_TRACKER`. Finally, AC wiring, LV/MV transformer losses, and technical availability are applied.

---

## 4. *Zero-Hallucination* Policy: Verified Official Data vs. Engineering Assumptions (`27` `assumption_not_datasheet` Parameters)

To maintain full transparency and never conflate official site measurements with preliminary engineering hypotheses, we separate verified official inputs from parameterized assumptions (`assumption_not_datasheet`) pending replacement with signed manufacturer datasheets and field campaigns:

### 4.A. Verified Official Data (Read Dynamically from Official Sources / Phase 2)

| Official Data Block | Verified Quantities | Traceable Source / File |
| :--- | :--- | :--- |
| **Site & Parcel** | RC `12114A002001050000QP`, Lat `39.945692°`, Lon `-0.68103°`, elevation `915.0 m` | Catastro INSPIRE/OVC · IGN MDT05 · PVGIS DEM |
| **`B2_FIXED` Layout** | `25` tables, `350` modules, **203.00 kWp** / **169.17 kWac** (`DC/AC = 1.20`), `28.0°` South, `GCR = 0.4379` | `data/processed/phase2_layout_comparison.json` |
| **`B2_TRACKER` Layout** | `26` tables, `364` modules, **211.12 kWp** / **175.93 kWac** (`DC/AC = 1.20`), `0.0°` N-S axis, `±55.0°`, `GCR = 0.38` | `data/processed/phase2_layout_comparison.json` |
| **`TMY` Meteorological Series** | `8,760` hours (`PVGIS-SARAH3` + `ERA5`), `irradiance_time_offset = +0.1699 h`, `WS10m` at `10.0 m` | `data/raw/phase2/pvgis/pvgis_tmy_8760h.json` |
| **DEM Topographic Horizon** | `49` points 360°, max `5.00°`, mean `2.33°` | `data/raw/phase2/pvgis/pvgis_printhorizon.json` |
| **`MRcalc` Interannual Variability (19 yrs)** | `GII_design`: `σ = 3.54%` · `GII_opt`: `σ = 3.68%` · `DNI` ref.: `5.32%` | `data/processed/phase2_pvgis_resource.json` |
| **`PVGIS PVcalc` Cross-Checks** | `fixed_design`: `2,026.72 kWh/m²`, `1,582.93 kWh/kWp` · `tracker_1axis`: `2,429.15 kWh/m²`, `1,919.42 kWh/kWp` | `data/processed/phase2_pvgis_resource.json` |

### 4.B. Complete Table of Parameterized Engineering Assumptions (`27` `assumption_not_datasheet` Parameters)

| # | YAML Key (`parameter_key`) | Engineering Parameter | Value | Unit | Classification | YAML Section | Technical Rationale |
| :---: | :--- | :--- | ---: | :--- | :---: | :--- | :--- |
| 1 | `albedo` | Ground surface albedo | **0.20** | dimensionless | `assumption_not_datasheet` | `simulation_phase3` | Standard Mediterranean agricultural/rural soil value without on-site albedometer campaign. |
| 2 | `iam_physical_n` | Front glass refractive index (physical IAM) | **1.526** | dimensionless | `assumption_not_datasheet` | `simulation_phase3` | Typical low-iron tempered solar glass for utility-scale modules pending signed datasheet. |
| 3 | `iam_physical_k` | Glass extinction coefficient (physical IAM K) | **4.0** | 1/m | `assumption_not_datasheet` | `simulation_phase3` | Standard optical absorption coefficient of solar glass in `pvlib`'s Fresnel model. |
| 4 | `iam_physical_l` | Front glass thickness (physical IAM L) | **0.0020** | m | `assumption_not_datasheet` | `simulation_phase3` | Representative 2 mm thickness typical of modern glass-glass or glass-backsheet modules. |
| 5 | `iam_physical_n_ar` | Anti-reflective coating refractive index (`n_ar`) | **1.29** | dimensionless | `assumption_not_datasheet` | `simulation_phase3` | Standard AR coating on modern high-efficiency monocrystalline modules. |
| 6 | `iam_diffuse_factor` | Optical transmittance factor for diffuse irradiance | **0.97** | dimensionless | `assumption_not_datasheet` | `simulation_phase3` | Average incidence-angle attenuation over the diffuse hemisphere absent specific IAM testing. |
| 7 | `pvsyst_u_c` | Constant thermal loss coefficient `U_c` (PVsyst model) | **25.0** | W/(m²·K) | `assumption_not_datasheet` | `simulation_phase3` | Convective/radiative heat transfer for open-rack ground mount with moderate wind (PVsyst baseline). |
| 8 | `pvsyst_u_v` | Wind-dependent thermal coefficient `U_v` (PVsyst model) | **1.2** | W/(m²·K·(m/s)) | `assumption_not_datasheet` | `simulation_phase3` | Convective cooling sensitivity to wind at module height on open ground-mount racks. |
| 9 | `alpha_absorption` | Effective module optical absorptance (`α`) | **0.90** | dimensionless | `assumption_not_datasheet` | `simulation_phase3` | Standard fraction of incident irradiance absorbed by encapsulant and cell in thermal balance. |
| 10 | `module_efficiency_stc` | Nominal module STC efficiency | **0.2245** | dimensionless | `assumption_not_datasheet` | `simulation_phase3` | Geometrically consistent with reference 580 Wp module (2.278 × 1.134 m = 22.45%) pending datasheet. |
| 11 | `gamma_pdc_per_c` | Maximum-power temperature coefficient (`γ_pdc`) | **-0.0030** | 1/°C | `assumption_not_datasheet` | `simulation_phase3` | Typical N-type TOPCon monocrystalline value (-0.30%/°C) pending final manufacturer datasheet. |
| 12 | `wind_module_height_m` | Effective module plane height for wind adjustment | **2.0** | m | `assumption_not_datasheet` | `simulation_phase3` | Representative mean height above ground for 2V fixed tables / 1V trackers. |
| 13 | `wind_shear_exponent` | Vertical wind shear exponent (power law) | **0.143** | dimensionless | `assumption_not_datasheet` | `simulation_phase3` | Classic 1/7 (0.143) exponent for open agricultural terrain scaling official `WS10m` down to 2 m. |
| 14 | `losses_pct.soiling_pct` | Surface soiling losses | **2.0** | % | `assumption_not_datasheet` | `simulation_phase3.losses_pct` | Conservative annual estimate for inland rural setting without on-site soiling station. |
| 15 | `losses_pct.lid_pct` | Light-induced degradation (`LID`) | **1.0** | % | `assumption_not_datasheet` | `simulation_phase3.losses_pct` | Typical initial commissioning degradation for crystalline modules pending manufacturer warranty. |
| 16 | `losses_pct.mismatch_pct` | Module/string electrical mismatch losses | **1.5** | % | `assumption_not_datasheet` | `simulation_phase3.losses_pct` | Standard electrical dispersion across series/parallel modules at preliminary design stage. |
| 17 | `losses_pct.dc_wiring_pct` | DC wiring ohmic losses | **1.5** | % | `assumption_not_datasheet` | `simulation_phase3.losses_pct` | Standard design voltage drop across string circuits and combiner boxes to inverter input. |
| 18 | `losses_pct.inverter_efficiency_pct` | Weighted DC/AC inverter conversion efficiency | **98.0** | % | `assumption_not_datasheet` | `simulation_phase3.losses_pct` | Representative European efficiency for modern string/central inverters pending commercial selection. |
| 19 | `losses_pct.ac_wiring_pct` | Plant AC wiring ohmic losses | **0.50** | % | `assumption_not_datasheet` | `simulation_phase3.losses_pct` | Design losses in LV circuit between inverters and transformer station. |
| 20 | `losses_pct.transformer_loss_pct` | LV/MV transformer station losses | **1.0** | % | `assumption_not_datasheet` | `simulation_phase3.losses_pct` | Combined no-load and load losses of step-up LV/MV transformer for small-scale plant. |
| 21 | `losses_pct.availability_loss_pct` | Technical unavailability & maintenance downtime | **1.0** | % | `assumption_not_datasheet` | `simulation_phase3.losses_pct` | 99.0% technical availability assumption (1.0% loss) per standard O&M contracts. |
| 22 | `annual_degradation_pct` | Compound annual module degradation rate | **0.45** | %/yr | `assumption_not_datasheet` | `simulation_phase3` | Standard compound degradation for modern N-type modules (87.74% retention at Year 30). |
| 23 | `uncertainty_pct.sigma_satellite_data_pct` | Satellite solar resource uncertainty (`PVGIS-SARAH3`) | **3.0** | % | `assumption_not_datasheet` | `simulation_phase3.uncertainty_pct` | Assumed standard deviation for satellite bias absent calibrated on-site pyranometer. |
| 24 | `uncertainty_pct.sigma_transposition_pct` | Plane-of-array transposition model uncertainty (`Perez`) | **1.5** | % | `assumption_not_datasheet` | `simulation_phase3.uncertainty_pct` | Typical GHI/DNI/DHI-to-POA conversion uncertainty in bankable solar resource studies. |
| 25 | `uncertainty_pct.sigma_pv_model_pct` | PV physics model uncertainty (optical/thermal/electrical) | **2.0** | % | `assumption_not_datasheet` | `simulation_phase3.uncertainty_pct` | Combined IAM, cell temperature, and conversion parameterization error without datasheets. |
| 26 | `uncertainty_pct.sigma_soiling_availability_pct` | Soiling & operational availability uncertainty | **1.5** | % | `assumption_not_datasheet` | `simulation_phase3.uncertainty_pct` | Annual operational variability in soiling and maintenance without local operating history. |
| 27 | `uncertainty_pct.sigma_degradation_pct` | Long-term degradation rate uncertainty | **0.50** | % | `assumption_not_datasheet` | `simulation_phase3.uncertainty_pct` | 30-year cumulative dispersion in actual module degradation versus assumed rate. |

---

## 5. Hourly Results, Seasonality, Loss Tree (`12` Stages), IEC 61724 `PR` & `B2_FIXED` vs. `B2_TRACKER` Comparison

### What Is the *Performance Ratio* (`PR`) Under IEC 61724-1?
The ***Performance Ratio* (`PR`)** measures what percentage of solar energy incident on the modules is actually converted into net AC electricity delivered to the grid after accounting for all optical, thermal, electrical, and availability losses:

$$\text{PR} = \frac{E_{\text{AC,net}}}{P_{\text{DC,nom}} \cdot H_{\text{POA}}} \times 100$$

Modern utility-scale plants typically achieve `PR` between **`78%` and `88%`**; in cool mid-mountain climates like this site (moderate ambient temperatures + efficient N-type technology), values around **`84%–85%`** are expected.

### A. Main Comparison Table (`B2_FIXED` vs. `B2_TRACKER`)

| Technical Indicator (Year 1 `P50` & `30` Years) | `B2_FIXED` (Fixed 28° South) | `B2_TRACKER` (1-Axis Tracker) | Difference (`TRACKER - FIXED`) |
| :--- | ---: | ---: | ---: |
| Installed DC capacity (`kWp`) | 203.00 kWp | **211.12 kWp** | +8.12 kWp (+4.00%) |
| Nominal AC inverter capacity (`kWac`) | 169.17 kWac | **175.93 kWac** | +6.77 kWac |
| In-plane `POA` irradiation (`H(i)_y`) | 2,056.40 kWh/m² | **2,297.43 kWh/m²** | +241.02 kWh/m² (+11.72%) |
| **Annual Net AC Energy `P50` (Year 1)** | **352.49 MWh/yr** | **412.03 MWh/yr** | **+59.55 MWh/yr (+16.89%)** |
| **Bankable AC Energy `P90` (Year 1)** | **327.72 MWh/yr** | **382.60 MWh/yr** | **+54.88 MWh/yr (+16.75%)** |
| Specific Yield `P50` (`kWh/kWp/yr`) | 1,736.39 | **1,951.65** | +215.26 (+12.40%) |
| ***Performance Ratio* (`PR` IEC 61724-1)** | **84.44%** | **84.95%** | +0.51 pp |
| Equivalent DC / AC hours (`h/yr`) | 1,736.4 / 2,083.7 h | 1,951.6 / 2,342.0 h | — |
| DC / AC capacity factor (`%`) | 19.82% / 23.79% | 22.28% / 26.73% | — |
| AC *clipping* loss (`%` / `kWh` / `h`) | 0.67% (2,434.2 kWh · 324 h) | 0.34% (1,441.4 kWh · 310 h) | -0.33 pp |
| Cumulative `30`-Year Energy (`P50` / `P90`) | 9,912.72 / 9,371.23 MWh | **11,587.26 / 10,953.72 MWh** | +1,674.55 / +1,582.49 MWh |

> **Deterministic technical selection (highest Year 1 bankable `P90` energy):** `B2_TRACKER` is technically recommended for higher Year 1 bankable `P90` annual energy (**382.60 MWh/yr** vs. **327.72 MWh/yr** in `B2_FIXED`; **+54.88 MWh/yr**, **+16.75%**), while preserving envelope `B2` respecting the `MFE` woodland patch.

### B. Monthly Seasonality (`12` Months) & Daily Profiles

![Monthly Production B2_FIXED vs B2_TRACKER](figures/03_produccion_mensual_b2.png)

| Month | Fixed `POA` (`kWh/m²`) | Fixed `E_net` (`MWh`) | Fixed `E_spec` (`kWh/kWp`) | Fixed `PR` | Tracker `POA` (`kWh/m²`) | Tracker `E_net` (`MWh`) | Tracker `E_spec` (`kWh/kWp`) | Tracker `PR` | `Δ E_net` (`MWh`) |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| January (01) | 116.87 | **20.88** | 102.88 | 88.03% | 98.28 | **18.25** | 86.43 | 87.94% | -2.64 |
| February (02) | 138.48 | **24.46** | 120.51 | 87.02% | 130.49 | **24.23** | 114.77 | 87.95% | -0.23 |
| March (03) | 175.12 | **30.29** | 149.23 | 85.21% | 185.77 | **34.11** | 161.57 | 86.97% | +3.82 |
| April (04) | 181.24 | **30.99** | 152.67 | 84.24% | 214.31 | **38.94** | 184.46 | 86.07% | +7.95 |
| May (05) | 183.72 | **31.12** | 153.29 | 83.44% | 236.10 | **41.95** | 198.69 | 84.16% | +10.83 |
| June (06) | 218.37 | **36.55** | 180.04 | 82.45% | 292.98 | **51.29** | 242.95 | 82.92% | +14.74 |
| July (07) | 226.85 | **37.75** | 185.94 | 81.97% | 302.70 | **52.76** | 249.90 | 82.56% | +15.01 |
| August (08) | 197.61 | **33.16** | 163.37 | 82.68% | 245.15 | **43.29** | 205.07 | 83.65% | +10.13 |
| September (09) | 167.10 | **28.16** | 138.73 | 83.02% | 188.48 | **33.61** | 159.19 | 84.46% | +5.45 |
| October (10) | 174.83 | **30.08** | 148.19 | 84.77% | 173.08 | **31.24** | 147.99 | 85.50% | +1.16 |
| November (11) | 143.48 | **25.22** | 124.26 | 86.60% | 123.97 | **22.70** | 107.51 | 86.72% | -2.53 |
| December (12) | 132.74 | **23.81** | 117.28 | 88.35% | 106.10 | **19.66** | 93.11 | 87.76% | -4.15 |
| **ANNUAL TOTAL** | **2,056.40** | **352.49** | **1,736.39** | **84.44%** | **2,297.43** | **412.03** | **1,951.65** | **84.95%** | **+59.55** |

![Daily profiles at solstices and peak AC clipping day](figures/03_perfil_diario_solsticios_clipping.png)

* **Physical reading of solstices:** In winter (`December 21`), the Sun traces a low southern arc so the `28°` fixed table captures radiation better than the horizontal tracker axis; in spring and summer (`June 21`), the tracker follows the Sun East-to-West, dramatically widening the power curve across morning and afternoon shoulders.
* **Physical reading of AC *clipping*:** With `DC/AC = 1.20`, clipping concentrates in clear, cool midday spring hours (peak day `2019-04-09` for fixed and `2019-05-16` for tracker), when irradiance is high yet ambient temperatures remain moderate.

### C. Full Loss Tree (`12` Telescoping Stages — *Waterfall*)

![Loss tree waterfall B2_FIXED and B2_TRACKER](figures/03_waterfall_perdidas_b2.png)

#### Loss Tree `B2_FIXED` (`203.00 kWp` · `PR = 84.44%`)

| # | Stage (`stage_id`) | Physical Description | Input Energy (`kWh`) | Loss / Gain (`kWh`) | `%` of Prev. Stage | `%` of Nominal POA | Output Energy (`kWh`) |
| :---: | :--- | :--- | ---: | ---: | ---: | ---: | ---: |
| 1 | `horizon_dem` | DEM topographic horizon shading | 417,449.58 | 0.00 | 0.00% | 0.00% | 417,449.58 |
| 2 | `iam_optical` | Incidence Angle Modifier optical losses (IAM) | 417,449.58 | -8,745.24 | -2.09% | -2.09% | 408,704.34 |
| 3 | `soiling` | Surface soiling losses | 408,704.34 | -8,174.09 | -2.00% | -1.96% | 400,530.26 |
| 4 | `temperature` | Cell temperature thermal effect (`γ_pdc`) | 400,530.26 | -13,958.63 | -3.49% | -3.34% | 386,571.62 |
| 5 | `lid` | Initial Light-Induced Degradation (LID) | 386,571.62 | -3,865.72 | -1.00% | -0.93% | 382,705.91 |
| 6 | `mismatch` | Module/string electrical mismatch | 382,705.91 | -5,740.59 | -1.50% | -1.38% | 376,965.32 |
| 7 | `dc_wiring` | DC wiring ohmic losses | 376,965.32 | -5,654.48 | -1.50% | -1.35% | 371,310.84 |
| 8 | `inverter_efficiency` | DC/AC inverter conversion efficiency | 371,310.84 | -7,426.22 | -2.00% | -1.78% | 363,884.62 |
| 9 | `inverter_clipping` | Inverter saturation power clipping (AC clipping) | 363,884.62 | -2,434.16 | -0.67% | -0.58% | 361,450.46 |
| 10 | `ac_wiring` | AC wiring ohmic losses | 361,450.46 | -1,807.25 | -0.50% | -0.43% | 359,643.21 |
| 11 | `transformer` | LV/MV transformer station losses | 359,643.21 | -3,596.43 | -1.00% | -0.86% | 356,046.78 |
| 12 | `availability` | Technical unavailability & maintenance | 356,046.78 | -3,560.47 | -1.00% | -0.85% | 352,486.31 |
| **Σ** | **TOTAL** | **Telescoping conservation (`POA → net AC`)** | **417,449.58** | **-64,963.27** | — | **-15.56%** | **352,486.31** |

#### Loss Tree `B2_TRACKER` (`211.12 kWp` · `PR = 84.95%`)

| # | Stage (`stage_id`) | Physical Description | Input Energy (`kWh`) | Loss / Gain (`kWh`) | `%` of Prev. Stage | `%` of Nominal POA | Output Energy (`kWh`) |
| :---: | :--- | :--- | ---: | ---: | ---: | ---: | ---: |
| 1 | `horizon_dem` | DEM topographic horizon shading | 485,032.38 | 0.00 | 0.00% | 0.00% | 485,032.38 |
| 2 | `iam_optical` | Incidence Angle Modifier optical losses (IAM) | 485,032.38 | -7,413.86 | -1.53% | -1.53% | 477,618.51 |
| 3 | `soiling` | Surface soiling losses | 477,618.51 | -9,552.37 | -2.00% | -1.97% | 468,066.14 |
| 4 | `temperature` | Cell temperature thermal effect (`γ_pdc`) | 468,066.14 | -17,682.72 | -3.78% | -3.65% | 450,383.42 |
| 5 | `lid` | Initial Light-Induced Degradation (LID) | 450,383.42 | -4,503.83 | -1.00% | -0.93% | 445,879.59 |
| 6 | `mismatch` | Module/string electrical mismatch | 445,879.59 | -6,688.19 | -1.50% | -1.38% | 439,191.39 |
| 7 | `dc_wiring` | DC wiring ohmic losses | 439,191.39 | -6,587.87 | -1.50% | -1.36% | 432,603.52 |
| 8 | `inverter_efficiency` | DC/AC inverter conversion efficiency | 432,603.52 | -8,652.07 | -2.00% | -1.78% | 423,951.45 |
| 9 | `inverter_clipping` | Inverter saturation power clipping (AC clipping) | 423,951.45 | -1,441.43 | -0.34% | -0.30% | 422,510.02 |
| 10 | `ac_wiring` | AC wiring ohmic losses | 422,510.02 | -2,112.55 | -0.50% | -0.44% | 420,397.47 |
| 11 | `transformer` | LV/MV transformer station losses | 420,397.47 | -4,203.97 | -1.00% | -0.87% | 416,193.49 |
| 12 | `availability` | Technical unavailability & maintenance | 416,193.49 | -4,161.93 | -1.00% | -0.86% | 412,031.56 |
| **Σ** | **TOTAL** | **Telescoping conservation (`POA → net AC`)** | **485,032.38** | **-73,000.82** | — | **-15.05%** | **412,031.56** |

---

## 6. Probabilistic Analysis (`P50 / P75 / P90 / P99`) & `30`-Year Degradation Projection

### What Do `P50`, `P75`, `P90`, and `P99` Mean, and Why Do Banks Size Debt on `P90`?
Actual solar plant output varies year-to-year due to weather variability and modeling uncertainty. Exceedance levels **`PXX`** indicate the minimum energy the plant will **exceed with `XX%` probability**:
* **`P50` (expected median):** 50% probability of exceedance (base case for equity return expectations).
* **`P75` (moderately conservative):** 75% probability of exceedance.
* **`P90` (bankable *project finance* case):** 90% probability of exceedance (only 1 in 10 years falls below). **Lenders size debt on `P90`** (requiring an adequate Debt Service Coverage Ratio `DSCR` even in a poor year) because their priority is timely loan repayment rather than upside capture.
* **`P99` (extreme stress):** Severe downside tail scenario (99% probability of exceedance).

### A. Combined Uncertainty Budget in Quadrature (`RSS`)
Independent uncertainty sources combine in quadrature (*Root Sum of Squares*, `RSS`: $\sigma_{\text{total}} = \sqrt{\sum \sigma_i^2}$). Over the long term (`N = 30` years), random year-to-year weather noise averages down by **`1 / sqrt(N)`** (`1 / √30`), while systematic uncertainties (satellite bias, transposition, PV model, soiling/availability, and degradation) persist:

| Uncertainty Component (`σ`, %) | `B2_FIXED` | `B2_TRACKER` | Source / Classification |
| :--- | ---: | ---: | :--- |
| Interannual climate variability (`MRcalc 2005–2023`) | 3.54% (`GII_design`) | 3.68% (`GII_opt` proxy) | Official PVGIS `MRcalc` (`DNI` ref.: `5.32%`) |
| Satellite data bias (`PVGIS-SARAH3`) | 3.00% | 3.00% | `assumption_not_datasheet` |
| `Perez` transposition model | 1.50% | 1.50% | `assumption_not_datasheet` |
| PV physics model (optical/thermal/electrical) | 2.00% | 2.00% | `assumption_not_datasheet` |
| Surface soiling & availability | 1.50% | 1.50% | `assumption_not_datasheet` |
| Long-term degradation uncertainty | 0.50% | 0.50% | `assumption_not_datasheet` |
| **Combined Year 1 Uncertainty (`σ_total,1yr`)** | **5.48%** | **5.57%** | Year 1 `RSS` |
| **Combined `30`-Year Lifetime Uncertainty (`σ_lifetime`)** | **4.26%** | **4.27%** | `RSS` with `1/√30` reduction |

> **Note on tracker interannual proxy:** Documented proxy: PVGIS `MRcalc` (2005–2023, 19 yrs) does not publish a multi-year series for 1-axis trackers, so optimal-tilt plane interannual variability (`GII_opt`: `σ = 3.68%`) is adopted, recording `DNI` (`5.32%`) as an informative upper bound (diffuse irradiance dampens variability relative to pure DNI).

### B. Year 1 Exceedance Levels & Bankable `30`-Year Cumulative Energy

| Scenario | Year 1 `P50` (`MWh`) | Year 1 `P75` (`MWh`) | Year 1 `P90` (`MWh`) | Year 1 `P99` (`MWh`) | `P90/P50` Ratio | `30-yr` `P50` (`MWh`) | `30-yr` `P75` (`MWh`) | `30-yr` `P90` (`MWh`) | `30-yr` `P99` (`MWh`) |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **`B2_FIXED`** | 352.49 | 339.45 | **327.72** | 307.53 | 0.9297 | 9,912.72 | 9,627.73 | **9,371.23** | 8,929.78 |
| **`B2_TRACKER`** | 412.03 | 396.54 | **382.60** | 358.61 | 0.9286 | 11,587.26 | 11,253.83 | **10,953.72** | 10,437.22 |

### C. Compound Degradation Projection (`0.45%/yr`, Year `30` Retention = `87.74%`)

![P50/P90 exceedance curve and 30-year degradation](figures/03_curva_excedencia_p50_p90.png)

| Milestone | Module Retention | `B2_FIXED` `P50` (`MWh`) | `B2_FIXED` `P90` (`MWh`) | `B2_TRACKER` `P50` (`MWh`) | `B2_TRACKER` `P90` (`MWh`) | `P90` Advantage (`MWh`) |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| Year 01 | 100.00% | 352.49 | 327.72 | **412.03** | **382.60** | +54.88 |
| Year 05 | 98.21% | 346.18 | 321.86 | **404.66** | **375.76** | +53.90 |
| Year 10 | 96.02% | 338.46 | 314.68 | **395.64** | **367.37** | +52.70 |
| Year 15 | 93.88% | 330.92 | 307.65 | **386.82** | **359.17** | +51.52 |
| Year 20 | 91.79% | 323.54 | 300.77 | **378.19** | **351.14** | +50.37 |
| Year 25 | 89.74% | 316.32 | 294.04 | **369.76** | **343.28** | +49.24 |
| Year 30 | 87.74% | 309.27 | 287.45 | **361.52** | **335.59** | +48.14 |

---

## 7. Independent Cross-Validation: `pvlib` vs. `PVGIS v5.3`

Benchmarking our detailed hourly model against the official European **JRC PVGIS** tool is a core engineering quality check: it prevents silent sign, unit, or geometry errors and accounts for every percentage point of difference.

| Scenario | PVGIS Config | `pvlib` `POA` (`kWh/m²`) | `PVGIS` `POA` (`kWh/m²`) | `Δ POA` (`%`) | `pvlib` `E_y` (`kWh/kWp`) | `PVGIS` `E_y` (`kWh/kWp`) | `Δ E_y` (`%`) | `pvlib` Losses | `PVGIS` Losses |
| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **`B2_FIXED`** | `fixed_design` | 2,056.40 | 2,026.72 | **+1.46%** | 1,736.39 | 1,582.93 | **+9.69%** | -15.56% | -21.90% |
| **`B2_TRACKER`** | `tracker_1axis` | 2,297.43 | 2,429.15 | **-5.42%** | 1,951.65 | 1,919.42 | **+1.68%** | -15.05% | -20.98% |

### Physical Explanation of Observed Differences
* **In `B2_TRACKER` (`ΔPOA = -5.42%`, `ΔE_y = +1.68%`):** The `pvlib` tracker models the real **`±55°`** mechanical stop and ***backtracking*** (`GCR = 0.38`) to prevent dawn/dusk self-shading, reducing captured POA compared to PVGIS's ideal horizontal tracker (`tracker_1axis`) with no mechanical limit or inter-row shading. The differences (`-5.42%` in `H(i)_y` and `+1.68%` in `E_y`) stem from physical model differences: (1) `pvlib`'s TMY stitches 12 representative months vs. PVGIS's 19-year (2005–2023) mean; (2) anisotropic `Perez` transposition in `pvlib` vs. PVGIS's internal transposition; (3) detailed 12-stage loss tree with N-type module (`γ_pdc = -0.30%/°C`, total loss `-15.05%`) vs. PVGIS's generic `crystSi` with flat `14%` system losses (`-20.98%`); and (4) explicit hourly AC clipping (`DC/AC = 1.20`, `0.34%`).
* **In `B2_FIXED` (`ΔPOA = +1.46%`, `ΔE_y = +9.69%`):** Plane geometry matches `fixed_design` (28° South) exactly, and the lower thermal/system losses of the detailed N-type loss tree (`-15.56%` vs. `-21.90%` in PVGIS) lift specific yield accordingly.

> **Cross-validation conclusion:** The negative tracker `POA` delta (`-5.42%`) **is not a model bug**, but the expected physical signature of introducing real ground-mounted constraints (`±55°` mechanical limit and `backtracking` at `GCR = 0.38`) versus PVGIS's unconstrained ideal tracker.

---

## 8. Final Gate 3 Matrix (`Dual Verdict`) & Inputs Prepared for Phase 4 (Financial Model)

### A. Gate 3 Dual Verdict Summary

| Gate 3 Verdict Dimension | Verdict | Practical Interpretation |
| :--- | :---: | :--- |
| **Inherited Phase 1 Verdict (`Gate 1` Regulatory)** | 🔴 **NO_GO** | Active environmental/forestry block (**0.00 m²** legally free). |
| **Inherited Phase 2 Verdict (`Gate 2` Technical / Global)** | 🟡 **CONDITIONAL** / 🔴 **NO_GO** | Optimal solar resource (`GO`), small scale and MV evacuation conditioned. |
| **Phase 3 Own Technical Simulation Verdict** | 🟡 **CONDITIONAL** | Evaluates solely the `5` physical, probabilistic, and cross-validation `pvlib` criteria. |
| **Consolidated Global Verdict (`Gate 3`)** | 🔴 **NO_GO** | Deterministic priority `NO_GO > CONDITIONAL > GO` preserving Phase 1 regulatory block. |

### B. Detailed Evaluation of the `5` Gate 3 Technical Criteria

| Gate 3 Technical Criterion | Measured Value (`pvlib`) | Threshold / Reference | Verdict | Technical Justification |
| :--- | :--- | :--- | :---: | :--- |
| 1. **`pvlib` Specific Yield (`P50`, Year 1 — Recommended)** | 1,951.65 kWh/kWp/yr (`B2_TRACKER`) \| P50: 412.03 MWh/yr \| P90: 382.60 MWh/yr | GO >= 1,500 kWh/kWp/yr \| CONDITIONAL [1,300, 1,500) \| NO_GO < 1,300 | 🟢 **GO** | Recommended option (`B2_TRACKER`) achieves 1,951.65 kWh/kWp/yr (Year 1 P50), well above the 1,500 kWh/kWp/yr optimal threshold. |
| 2. **Performance Ratio (IEC 61724 `PR` — Physical Coherence B2)** | `B2_FIXED`: 84.44% \| `B2_TRACKER`: 84.95% | GO [78.0%, 90.0%] \| CONDITIONAL [72.0%, 78.0%) or (90.0%, 92.0%] \| NO_GO < 72.0% or > 92.0% | 🟢 **GO** | Both scenarios exhibit physically coherent, optimal IEC 61724 `PR` (`B2_FIXED`: 84.44%, `B2_TRACKER`: 84.95%), well inside `[78.0%, 90.0%]`. |
| 3. **Cross-Validation `pvlib` vs. `PVGIS` (`H(i)_y` & `E_y`)** | `B2_FIXED`: ΔPOA +1.46%, ΔE_y +9.69% \| `B2_TRACKER`: ΔPOA -5.42%, ΔE_y +1.68% | GO: \|ΔPOA\| <= 5.0% & \|ΔE_y\| <= 10.0% \| CONDITIONAL: <= 10.0% & <= 15.0% \| NO_GO: > 10.0% or > 15.0% | 🟡 **CONDITIONAL** | Moderate, physically explained deviation vs. PVGIS: `max(|ΔPOA|) = 5.42%` (`B2_TRACKER`, due to ±55° stop & backtracking vs. PVGIS ideal tracker) and `max(|ΔE_y|) = 9.69%` (`B2_FIXED`); both within conditional band. |
| 4. **AC Clipping Loss (`DC/AC = 1.20`)** | `B2_FIXED`: 0.67% (324 h) \| `B2_TRACKER`: 0.34% (310 h) | GO <= 3.0% \| CONDITIONAL (3.0%, 6.0%] \| NO_GO > 6.0% | 🟢 **GO** | Very low inverter saturation clipping at `DC/AC = 1.20`: max 0.67% (`B2_FIXED`), far below the 3.0% optimal threshold. |
| 5. **Year 1 Probabilistic Uncertainty (`σ_total` & `P90/P50` Ratio)** | `B2_FIXED`: σ=5.48% (`P90/P50`=0.9297) \| `B2_TRACKER`: σ=5.57% (`P90/P50`=0.9286) | GO <= 7.0% \| CONDITIONAL (7.0%, 10.0%] \| NO_GO > 10.0% | 🟢 **GO** | Controlled Year 1 combined RSS uncertainty in both scenarios (max 5.57% in `B2_TRACKER` <= 7.0%), with bankable `P90/P50` ratios of 0.9297 (fixed) and 0.9286 (tracker). |

> **Official Gate 3 Summary:** Global Gate 3 Verdict: `NO_GO` | Inherited Phase 1 (`Gate 1`): `NO_GO` (0.00 m² free) | Inherited Phase 2 (`Gate 2`): technical `CONDITIONAL` / global `NO_GO` | Phase 3 Simulation Technical Verdict: `CONDITIONAL`. Recommended technical option (highest Year 1 `P90`): `B2_TRACKER` (211.12 kWp / 175.93 kWac, `P50` = 412.03 MWh/yr, `P90` = 382.60 MWh/yr, `PR` = 84.95%). Technical `NO_GO` criteria (0): None. Technical `CONDITIONAL` criteria (1): Cross-Validation `pvlib` vs. `PVGIS`.

### C. Conditions & Handoff to Phase 4 (Financial Model)

1. Inherited binding regulatory block (`Gate 1 = NO_GO`, 0.00 m² free; global `Gate 2 = NO_GO`): any real investment requires lifting forestry/MITECO incompatibility or relocating.
2. Criterion 3 (PVGIS cross-validation: `|ΔPOA|=5.42%` in `B2_TRACKER`, `|ΔE_y|=9.69%` in `B2_FIXED`): document loss and backtracking assumptions vs. PVGIS in Phase 4 financial modeling.
3. Parameterized engineering assumptions (27 parameters tagged `assumption_not_datasheet`): replace with signed module/inverter datasheets and on-site soiling/wind campaigns prior to Final Investment Decision (FID).
4. Phase 4 (Financial Model): ingest 30-year `P50/P75/P90` series for `B2_TRACKER` (and `B2_FIXED` comparison) together with plant CAPEX/OPEX and the 3.00 km MV evacuation line.

| Energy-Technical Input for Phase 4 | Recommended Base Case (`B2_TRACKER`) | Sensitivity Case (`B2_FIXED`) | Traceable Source |
| :--- | ---: | ---: | :--- |
| DC / AC capacity for CAPEX & OPEX sizing | **211.12 kWp** / 175.93 kWac | 203.00 kWp / 169.17 kWac | `phase3_summary.json` |
| Year 1 `P50` production (base-case revenue) | **412.03 MWh/yr** | 352.49 MWh/yr | `phase3_summary.json` |
| Year 1 `P75` / `P90` production (*project finance* debt) | **396.54** / **382.60 MWh/yr** | 339.45 / 327.72 MWh/yr | `phase3_summary.json` |
| `30`-Year Cumulative Energy (`P50` / `P90`) | **11,587.26** / **10,953.72 MWh** | 9,912.72 / 9,371.23 MWh | Annual series 1..30 in `phase3_summary.json` |
| `8,760 h` hourly series for OMIE/PPA capture pricing | `data/processed/phase3_hourly_b2_tracker.csv` | `data/processed/phase3_hourly_b2_fixed.csv` | Hourly CSVs `RF-031` |
| Inherited MV evacuation corridor (line CAPEX) | **3,004.09 m** to `Línea MT OSM way/362296924` (`14` layers crossed within `2,000 m`) | **3,004.09 m** to `Línea MT OSM way/362296924` (`14` layers crossed within `2,000 m`) | `phase2_summary.json` |

---

## 9. SDD Quality Control, Generated Artifacts & `SHA-256` Manifest

* **Consolidated Phase 3 contract:** [`data/processed/phase3_summary.json`](../data/processed/phase3_summary.json)
* **Auditable hourly series (`8,760 h`, `34` columns, `0 NaN`):** [`data/processed/phase3_hourly_b2_fixed.csv`](../data/processed/phase3_hourly_b2_fixed.csv) and [`data/processed/phase3_hourly_b2_tracker.csv`](../data/processed/phase3_hourly_b2_tracker.csv)
* **High-resolution analytical figures (`matplotlib` `Agg` backend):**
  1. [`figures/03_produccion_mensual_b2.png`](figures/03_produccion_mensual_b2.png) — Monthly production & specific yield `B2_FIXED` vs. `B2_TRACKER`.
  2. [`figures/03_perfil_diario_solsticios_clipping.png`](figures/03_perfil_diario_solsticios_clipping.png) — Solstice daily profiles & peak AC clipping day.
  3. [`figures/03_waterfall_perdidas_b2.png`](figures/03_waterfall_perdidas_b2.png) — Full 12-stage loss waterfall & IEC 61724 `PR`.
  4. [`figures/03_curva_excedencia_p50_p90.png`](figures/03_curva_excedencia_p50_p90.png) — Probabilistic `P1..P99` exceedance curve & 30-year degradation.

### Cryptographic Integrity Manifest (`SHA-256`)

| Key | Role | File Path | Size | `SHA-256` Hash (prefix) |
| :--- | :--- | :--- | ---: | :--- |
| `pvgis_tmy_8760h` | `INPUT_PHASE2_RAW` | `data/raw/phase2/pvgis/pvgis_tmy_8760h.json` | 1,265,912 B | `9380ca4e10545d7c...` |
| `pvgis_printhorizon` | `INPUT_PHASE2_RAW` | `data/raw/phase2/pvgis/pvgis_printhorizon.json` | 5,835 B | `7abdc8e9ffb7b00a...` |
| `phase2_layout_comparison` | `INPUT_PHASE2_PROCESSED` | `data/processed/phase2_layout_comparison.json` | 5,095 B | `06c675c297c1f1ae...` |
| `phase2_pvgis_resource` | `INPUT_PHASE2_PROCESSED` | `data/processed/phase2_pvgis_resource.json` | 14,168 B | `218c0488779c8d29...` |
| `phase2_summary` | `INPUT_PHASE2_PROCESSED` | `data/processed/phase2_summary.json` | 76,775 B | `6f89c913f38ba311...` |
| `project_params_yaml` | `INPUT_CONFIG` | `config/project_params.yaml` | 5,736 B | `03707e7127cb1cf8...` |
| `phase3_hourly_b2_fixed` | `OUTPUT_HOURLY_CSV` | `data/processed/phase3_hourly_b2_fixed.csv` | 2,960,954 B | `6afebfda67331818...` |
| `phase3_hourly_b2_tracker` | `OUTPUT_HOURLY_CSV` | `data/processed/phase3_hourly_b2_tracker.csv` | 3,074,557 B | `e57dac2a7dcc5a65...` |
