# Didactic Report — Phase 4: `30`-Year Spanish Financial Model, Tornado Sensitivity, Monte Carlo, Gate 4 & Integrated Conclusion (`FV_DANI`)

**Project:** Solar Photovoltaic Feasibility Study (`FV_DANI`)  
**Analyzed Cadastral Reference:** `12114A002001050000QP`  
**Verified Location:** **TORAS**, **CASTELLÓN**, **Valencian Community** (*Comunitat Valenciana*) — Cadastral area **`0.6855 ha`** · MV corridor **`3,004.09 m`** (`3.00 km`) to `Línea MT OSM way/362296924`  
**SDD Specification:** `SPEC-04-modelo-financiero` (`RF-040` to `RF-045`) · **100% offline** execution on verified Phase 0–3 artifacts  
**Evaluated Layouts:** `B2_FIXED`, `B2_TRACKER` | **Discarded Layouts:** `B1_FIXED`, `B1_TRACKER`  
**Verified Sources:** [`phase4_summary.json`](../data/processed/phase4_summary.json) | [`phase4_inputs_manifest.json`](../data/processed/phase4_inputs_manifest.json) | [`phase4_montecarlo_samples.csv`](../data/processed/phase4_montecarlo_samples.csv)

---

## 1. Continuity of the `FV_DANI` Study, Discard of `B1` & Dual Verdict vs. Phases 0–3

**Phase 4** concludes the comprehensive technical, territorial, energy, and economic feasibility study of `FV_DANI`. To maintain strict **Stage-Gate** discipline, two invariant rules govern this phase:

1. **Definitive discard of `B1` (`B1_FIXED`, `B1_TRACKER`):** `B1_FIXED` and `B1_TRACKER` remain permanently discarded by user decision. The Phase 4 financial model evaluates solely envelope **`B2`** (`B2_FIXED` and `B2_TRACKER`), respecting the `MFE25 ∪ MFE50` woodland patch (`1,458.55 m²`), while explicitly preserving the inherited regulatory block from Phases 1–3.
2. **Mandatory dual verdict (Inherited Regulatory vs. Phase 4 Financial Profitability):**
   * **Inherited territorial/environmental block (`Gate 1`):** 🔴 **NO_GO** (legally unconstrained area: **0.00 m²**). Phases 2 and 3 already preserved this block in their global verdicts (`Gate 2`: technical 🟡 **CONDITIONAL** / global 🔴 **NO_GO**; `Gate 3`: technical 🟡 **CONDITIONAL** / global 🔴 **NO_GO**).
   * **Phase 4 Own Financial Verdict (Grid-Export Base Case `PPA_10Y_MERCHANT_20Y`, `P50`, `B2_TRACKER`):** 🔴 **NO_GO**.
   * **Informative Commercial Sensitivity (`AUTOCONSUMO_LOCAL`, `P50`, `B2_TRACKER`, removing the `3.00 km` MV line):** 🟢 **GO**.
   * **Consolidated Global Verdict (`Gate 4`):** 🔴 **NO_GO** (deterministic priority `NO_GO > CONDITIONAL > GO`).

---

## 2. `CAPEX` Structure, Decisive Weight of the `3.00 km` MV Line, Inverter Replacement (Year `15`) & Indexed `OPEX`

### What Are `CAPEX` and `OPEX`, and Why Do Scale & Grid Distance Decide a Solar Project?
* **`CAPEX` (*Capital Expenditure*):** Upfront investment outlay in **Year 0** to purchase equipment, build the plant, string the grid evacuation line, pay engineering fees, and settle the municipal construction tax (`ICIO`). It also includes major lifecycle replacements, such as **inverter replacement in Year 15** (typical useful life of `15` years vs. `30` years for PV modules).
* **`OPEX` (*Operational Expenditure*):** Recurring annual costs to operate, monitor, insure, and maintain the plant over `30` years (`O&M`, insurance, market representation/asset management, land lease, and municipal property tax `IBI/BICE`), escalating annually with inflation (`2.00%/yr`).

### The Critical Impact of `3,004.09 m` (`3.00 km`) of Medium-Voltage Line on a `~211 kWp` Plant
In solar PV development, **fixed grid-connection costs** (stringing a Medium-Voltage line at `€55.00/m` and building a utility-mandated Switching & Metering Center **`CSM`**) barely change whether the plant is `200 kWp` or `5,000 kWp`. On a `5 MWp` park, a `€195,224.79` evacuation package adds only `~€39.0/kWp`. Dividing that exact same cost across the **`211.12 kWp`** that fit inside envelope `B2`, however, drives unit investment up to **`€1,989.18/kWp`** (and **`€1,933.19/kWp`** for fixed), consuming **`46.49%`** (`B2_TRACKER`) and **`49.75%`** (`B2_FIXED`) of total Year 0 `CAPEX`.

Removing the `3.00 km` MV line and `CSM` in the alternative **`AUTOCONSUMO_LOCAL`** scenario (replacing them with a short `€12,000.00` local tie-in) cuts total `CAPEX` nearly in half: from **`€419,955.53`** down to **`€222,072.76`** (`€1,051.88/kWp`) for `B2_TRACKER`.

![Year 0 CAPEX breakdown and LCOE comparison in envelope B2](figures/04_desglose_capex_lcoe_b2.png)

### A. Detailed Year 0 `CAPEX` Budget & Inverter Replacement (Year `15`)

| Investment Line Item (`CAPEX`) | `B2_FIXED` Grid Export | `B2_TRACKER` Grid Export | `B2_FIXED` Self-Consumption | `B2_TRACKER` Self-Consumption |
| :--- | ---: | ---: | ---: | ---: |
| Photovoltaic modules | €44,660.00 | €46,446.40 | €44,660.00 | €46,446.40 |
| DC/AC string inverters | €19,285.00 | €20,056.40 | €19,285.00 | €20,056.40 |
| Mounting structure (Fixed vs. 1-Axis Tracker) | €23,345.00 | €43,279.60 | €23,345.00 | €43,279.60 |
| Electrical BOS, civil works & fencing | €39,585.00 | €41,168.40 | €39,585.00 | €41,168.40 |
| LV/MV Transformer Station (`CT`) | €32,000.00 | €32,000.00 | €32,000.00 | €32,000.00 |
| **Direct Plant EPC Subtotal** | **€158,875.00** | **€182,950.80** | **€158,875.00** | **€182,950.80** |
| Engineering, construction supervision & development | €9,532.50 | €10,977.05 | €9,532.50 | €10,977.05 |
| Medium-Voltage evacuation line (`3,004.09 m`) | €165,224.79 | €165,224.79 | €0.00 | €0.00 |
| Switching & Metering Center (`CSM`) | €30,000.00 | €30,000.00 | €0.00 | €0.00 |
| Short local tie-in (Self-Consumption) | €0.00 | €0.00 | €12,000.00 | €12,000.00 |
| Construction contingency | €18,181.61 | €19,457.63 | €9,020.38 | €10,296.39 |
| Municipal `ICIO` tax (`4.00%` on `75%` PEM) | €10,622.99 | €11,345.27 | €5,126.25 | €5,848.52 |
| **TOTAL Year 0 `CAPEX` (€)** | **€392,436.89** | **€419,955.53** | **€194,554.12** | **€222,072.76** |
| **Unit cost (`€/kWp`)** | **€1,933.19/kWp** | **€1,989.18/kWp** | **€958.39/kWp** | **€1,051.88/kWp** |
| **Evacuation / tie-in share (`%` of CAPEX)** | **49.75%** | **46.49%** | 6.17% | 5.40% |
| Year `15` inverter replacement (real / nominal indexed) | €14,210.00 / €18,749.79 | €14,778.40 / €19,499.78 | €14,210.00 / €18,749.79 | €14,778.40 / €19,499.78 |

### B. Annual `OPEX` Breakdown (Year 1 Real Base & `2.00%/yr` Indexation Over `30` Years)

| Operating Line Item (Year 1 `OPEX`) | `B2_FIXED` Grid Export | `B2_TRACKER` Grid Export | `B2_FIXED` Self-Consumption | `B2_TRACKER` Self-Consumption |
| :--- | ---: | ---: | ---: | ---: |
| Operations & Maintenance (`O&M`) | €3,654.00 | €5,066.88 | €3,654.00 | €5,066.88 |
| All-risk & liability insurance | €1,218.00 | €1,266.72 | €1,218.00 | €1,266.72 |
| Asset management & market representation | €1,800.00 | €1,800.00 | €600.00 | €600.00 |
| Land lease (`0.6855 ha`, min. `€0/yr`) | €0.00 | €0.00 | €0.00 | €0.00 |
| Municipal `IBI / BICE` property tax | €913.50 | €950.04 | €913.50 | €950.04 |
| **TOTAL Year 1 `OPEX` (€/yr)** | **€7,585.50** | **€9,083.64** | **€6,385.50** | **€7,883.64** |
| **Year 1 unit cost (`€/kWp/yr`)** | 37.37 | 43.03 | 31.46 | 37.34 |
| **Cumulative `30`-yr indexed (`€`)** | €307,729.16 | €368,505.83 | €259,047.47 | €319,824.13 |

> **Note on land lease (official developer = family landowner):** Because the project sponsor is the family owner of the parcel (`0.6855 ha`), there is no land lease contract or cash outflow (`€0.00/yr`). All other operating costs (`O&M`, insurance, management, and `IBI/BICE`) remain intact, and the implicit land opportunity cost is documented separately.

---

## 3. Didactic Guide to Spanish Solar Taxation

In a Spanish renewable project, subtracting `OPEX` from revenue is not enough: local and national taxes materially reshape free cash flow. Our model captures six core tax components (excluding VAT, which is cash-neutral/recoverable for commercial entities):

1. **`ICIO` (Municipal Construction, Installations & Works Tax):** One-off Year 0 municipal tax on civil works and installation (`4.00%` on `75%` of eligible PEM). Per Spanish GAAP (NRV 2ª), as a non-recoverable indirect tax inherent to construction, it is **capitalized** into depreciable fixed assets (**`€11,345.27`** in `B2_TRACKER` grid export).
2. **`IBI / BICE` (Real Estate / Special-Characteristics Property Tax):** Recurring annual local tax included in `OPEX` (`€950.04/yr` in Year 1 for `B2_TRACKER`), escalating with inflation.
3. **`IVPEE` (`7%`, Law 15/2012) vs. `0%` Self-Consumption Exemption:** The Electricity Generation Value Tax levies **`7%` on gross revenue** from electricity fed into the grid (`PPA` and *Merchant*, regardless of whether the project makes a profit). Conversely, energy consumed directly on site under **`AUTOCONSUMO_LOCAL` (`85%` of generation) is taxed at `0%`** (`IVPEE = €0`), with `7%` applying only to the small exported surplus. In `B2_TRACKER` (`P50`), this difference equals **`€43,282.39`** cumulative `IVPEE` under `PPA` versus just **`€5,301.71`** under `AUTOCONSUMO_LOCAL` (a **`€37,980.68`** tax saving).
4. **Straight-line tax depreciation (`20` years):** Spanish tax law allows deducting `5.00%` of initial `CAPEX` annually over `20` years (and depreciating Year `15` inverter replacement linearly over the remaining `16` years through Year `30`). Depreciation is **non-cash**, acting as a tax shield by lowering taxable `EBIT`.
5. **Tax Loss Carryforwards (`BINs`, Art. 26 Law 27/2014 LIS):** Whenever `EBIT` is negative, Corporate Income Tax is exactly **`€0.00`** and the loss accrues in a tax-loss carryforward pool (`BINs`). In subsequent profitable years (`EBIT > 0`), `BINs` offset taxable income (subject to the `70%` cap with a `€1,000,000` minimum allowance, which at this plant's scale enables up to `100%` offset until the balance is exhausted).
6. **Corporate Income Tax (`IS = 25%`, Law 27/2014):** Taxes remaining positive taxable income after `BINs`. For `B2_TRACKER` (`P50`), 30-year cumulative `IS` is **`€0.00`** under `PPA` (due to sustained accounting losses from heavy MV-line depreciation) and **`€257,630.81`** under `AUTOCONSUMO_LOCAL` (reflecting strong net profitability after payback).

---

## 4. Financial Indicators (`WACC`, `LCOE`, `NPV`, `IRR`, *Payback*, `PI`), `12`-Scenario Table (`P50`/`P90`) & `B2_FIXED` vs. `B2_TRACKER`

### Plain-Language Definitions
* **`WACC` (`7.50%` nominal *unlevered*):** Weighted Average Cost of Capital—the minimum annual return an investor requires to lock capital into this 30-year project rather than an alternative of comparable risk. Used to discount future euros to *today's euros*.
* **`LCOE` (*Levelized Cost of Energy*, `€/MWh`):** Lifetime average "production cost" per megawatt-hour, discounted at `WACC`. We report two complementary metrics:
  * **Pre-tax `LCOE`:** Covers `CAPEX`, inverter replacement, and `OPEX` only (pure technical-operational efficiency).
  * **Post-tax total `LCOE`:** Adds discounted `IVPEE` and `IS`. Satisfies exact breakeven: **if average realized price equals post-tax `LCOE`, `NPV` is exactly `€0`**.
* **`NPV` (`VAN`, Net Present Value, `€`):** Sum of all 30-year unlevered free cash flows (`FCFF`) discounted at `WACC`, minus Year 0 `CAPEX`. **`NPV > 0`** creates value above `WACC`; **`NPV < 0`** destroys capital.
* **`IRR` (`TIR`, Internal Rate of Return, `%`):** Effective compound annual return of the investment. Attractive only if **`IRR > WACC`**. Where cash flows never turn positive or lack a unique real root, it is reported cleanly as **`N/A (no real IRR)`**.
* **Simple & Discounted *Payback* (`years`):** Time required to recover Year 0 `CAPEX`. Simple payback sums undiscounted euros; **discounted payback** accounts for the time value of money (`WACC`). If unrecovered within `30` years, reported as **`N/A (not recoverable)`**.
* **Profitability Index (`PI`):** Equals `1 + NPV / CAPEX_0`. Measures present-value euros returned per euro invested (`PI > 1.0×` profitable; `PI < 1.0×` value-destroying).

### A. Complete Summary of the `12` Evaluated Scenarios (`B2_FIXED` & `B2_TRACKER` × `3` Revenue Models × `P50`/`P90`)

| Layout | Commercial Scenario | Level | `30-yr` Energy (`MWh`) | Year 0 `CAPEX` | Year 1 `OPEX` | Pre-Tax `LCOE` | Total `LCOE` | `NPV` (`VAN`) | `IRR` (`TIR`) | Simple *Payback* | Disc. *Payback* | `PI` |
| :--- | :--- | :---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `B2_FIXED` | `PPA_10Y_MERCHANT_20Y` | **P50** | 9,912.72 | €392,436.89 | €7,585.50 | €127.31/MWh | **€130.85/MWh** | **-€320,506.75** | -5.07% | N/A (not recov.) | N/A (not recov.) | 0.18× |
| `B2_FIXED` | `PPA_10Y_MERCHANT_20Y` | **P90** | 9,371.23 | €392,436.89 | €7,585.50 | €134.67/MWh | **€138.21/MWh** | **-€330,757.26** | -6.03% | N/A (not recov.) | N/A (not recov.) | 0.16× |
| `B2_FIXED` | `MERCHANT_100` | **P50** | 9,912.72 | €392,436.89 | €7,585.50 | €127.31/MWh | **€130.71/MWh** | **-€328,173.82** | -5.23% | N/A (not recov.) | N/A (not recov.) | 0.16× |
| `B2_FIXED` | `MERCHANT_100` | **P90** | 9,371.23 | €392,436.89 | €7,585.50 | €134.67/MWh | **€138.06/MWh** | **-€338,005.51** | -6.18% | N/A (not recov.) | N/A (not recov.) | 0.14× |
| `B2_FIXED` | `AUTOCONSUMO_LOCAL` | **P50** | 9,912.72 | €194,554.12 | €6,385.50 | €73.40/MWh | **€92.68/MWh** | **+€127,978.24** | 13.36% | 7.53 yrs | 11.25 yrs | 1.66× |
| `B2_FIXED` | `AUTOCONSUMO_LOCAL` | **P90** | 9,371.23 | €194,554.12 | €6,385.50 | €77.64/MWh | **€96.22/MWh** | **+€107,648.61** | 12.49% | 7.99 yrs | 12.32 yrs | 1.55× |
| `B2_TRACKER` | `PPA_10Y_MERCHANT_20Y` | **P50** | 11,587.26 | €419,955.53 | €9,083.64 | €119.50/MWh | **€123.03/MWh** | **-€338,182.51** | -4.83% | N/A (not recov.) | N/A (not recov.) | 0.19× |
| `B2_TRACKER` | `PPA_10Y_MERCHANT_20Y` | **P90** | 10,953.72 | €419,955.53 | €9,083.64 | €126.41/MWh | **€129.95/MWh** | **-€350,175.63** | -5.85% | N/A (not recov.) | N/A (not recov.) | 0.17× |
| `B2_TRACKER` | `MERCHANT_100` | **P50** | 11,587.26 | €419,955.53 | €9,083.64 | €119.50/MWh | **€122.89/MWh** | **-€347,144.77** | -5.00% | N/A (not recov.) | N/A (not recov.) | 0.17× |
| `B2_TRACKER` | `MERCHANT_100` | **P90** | 10,953.72 | €419,955.53 | €9,083.64 | €126.41/MWh | **€129.80/MWh** | **-€358,647.88** | -6.01% | N/A (not recov.) | N/A (not recov.) | 0.15× |
| `B2_TRACKER` | `AUTOCONSUMO_LOCAL` | **P50** | 11,587.26 | €222,072.76 | €7,883.64 | €73.37/MWh | **€92.51/MWh** | **+€150,418.61** | 13.52% | 7.46 yrs | 11.09 yrs | 1.68× |
| `B2_TRACKER` | `AUTOCONSUMO_LOCAL` | **P90** | 10,953.72 | €222,072.76 | €7,883.64 | €77.62/MWh | **€96.03/MWh** | **+€126,632.88** | 12.63% | 7.92 yrs | 12.15 yrs | 1.57× |

### B. Direct Comparison `B2_FIXED` vs. `B2_TRACKER`: Does the Tracker Pay Off?

| Commercial Scenario | Level | `Δ CAPEX` (`TRK - FIX`) | `Δ Post-Tax LCOE` | `B2_FIXED` `NPV` | `B2_TRACKER` `NPV` | `Δ NPV` (`TRK - FIX`) | Better `NPV` |
| :--- | :---: | ---: | ---: | ---: | ---: | ---: | :---: |
| `PPA_10Y_MERCHANT_20Y` | **P50** | +€27,518.64 | -€7.82/MWh | -€320,506.75 | -€338,182.51 | **-€17,675.76** | `B2_FIXED` |
| `PPA_10Y_MERCHANT_20Y` | **P90** | +€27,518.64 | -€8.26/MWh | -€330,757.26 | -€350,175.63 | **-€19,418.37** | `B2_FIXED` |
| `MERCHANT_100` | **P50** | +€27,518.64 | -€7.82/MWh | -€328,173.82 | -€347,144.77 | **-€18,970.95** | `B2_FIXED` |
| `MERCHANT_100` | **P90** | +€27,518.64 | -€8.26/MWh | -€338,005.51 | -€358,647.88 | **-€20,642.36** | `B2_FIXED` |
| `AUTOCONSUMO_LOCAL` | **P50** | +€27,518.64 | -€0.18/MWh | +€127,978.24 | +€150,418.61 | **+€22,440.37** | `B2_TRACKER` |
| `AUTOCONSUMO_LOCAL` | **P90** | +€27,518.64 | -€0.18/MWh | +€107,648.61 | +€126,632.88 | **+€18,984.27** | `B2_TRACKER` |

> **Key economic insight:** Although `B2_TRACKER` produces more energy (`+16.89%`) and achieves a **lower `LCOE`** in all six pairs, which technology maximizes `NPV` depends on the revenue model: under **grid export (`PPA` and *Merchant*)**, realized prices (`€48.00` / `€42.00/MWh`) sit so far below cost that spending an extra `€27,518.64` on trackers worsens `NPV` (both lose heavily, and `B2_FIXED` loses slightly less). Under **`AUTOCONSUMO_LOCAL`** (`€103.00/MWh` effective Year 1), however, the tracker's extra generation easily pays back its higher `CAPEX` and `O&M`, putting **`B2_TRACKER`** ahead in `NPV` (`+€22,440.37` at `P50`) and `IRR` (`13.52%` vs. `13.36%`).

### C. `30`-Year Cumulative & Annual Cash Flow Evolution

![Discounted cumulative cash flows and annual FCFF over 30 years](figures/04_flujos_caja_acumulados_30a.png)

---

## 5. *Zero-Hallucination* Policy: Verified Data, National Tax Law vs. `40` Market Benchmarks (`assumption_market_benchmark`)

In strict compliance with `AGENTS.md` §2, we separate three parameter categories so no reader confuses official physical measurements with non-binding market benchmarks:

### 5.A. Verified Site Data (Read Dynamically from Phases 0–3)

| Verified Data Block | Measured / Simulated Value | Traceable Source |
| :--- | :--- | :--- |
| **Cadastral Parcel & Location** | RC `12114A002001050000QP` · **TORAS** (`CASTELLÓN`, `Comunitat Valenciana`) · Area **`0.6855 ha`** | `data/processed/phase0_summary.json` |
| **MV Evacuation Corridor** | Length **`3,004.09 m`** (`3.00 km`) to `Línea MT OSM way/362296924` (`14` territorial/environmental layers crossed) | `data/processed/phase2_summary.json` |
| **`B2_FIXED` (`30`-yr Energy & Uncertainty)** | `203.00 kWp` / `169.17 kWac` · Yr 1 `P50 = 352.49 MWh`, `P90 = 327.72 MWh` · `30`-yr `P50 = 9,912.72 MWh`, `P90 = 9,371.23 MWh` · `σ_30yr = 4.26%` | `data/processed/phase3_summary.json` |
| **`B2_TRACKER` (`30`-yr Energy & Uncertainty)** | `211.12 kWp` / `175.93 kWac` · Yr 1 `P50 = 412.03 MWh`, `P90 = 382.60 MWh` · `30`-yr `P50 = 11,587.26 MWh`, `P90 = 10,953.72 MWh` · `σ_30yr = 4.27%` | `data/processed/phase3_summary.json` |

### 5.B. Statutory Spanish Tax Rates & Numerical Control Parameters

| Legal / Control Parameter | Applied Value | Statutory or Methodological Basis |
| :--- | ---: | :--- |
| National `IVPEE` rate on grid-exported electricity | **7.00%** (`0.00%` self-consumed) | Law 15/2012 on fiscal measures for energy sustainability (`financial_defaults.ivpee_tax_rate`). |
| Standard Corporate Income Tax (`IS`) rate | **25.00%** | Law 27/2014 on Corporate Income Tax (`financial_defaults.corporate_tax_rate`). |
| `BINs` tax-loss carryforward offset limit | **70.0%** (min. **€1,000,000**) | Art. 26 Law 27/2014 LIS (`financial_phase4.tax.bin_offset_limit_pct` / `bin_min_offset_eur`). |
| Economic horizon & `PPA` term | **30 years** / **10 years** | Structural evaluation parameters (`financial_defaults`). |
| Tornado sensitivity & Monte Carlo controls | **±20%** · **`N = 5,000`** · `seed = 42` | Convergence and deterministic reproducibility controls (`financial_phase4`). |

### 5.C. Complete Table of `40` Market Benchmark Assumptions (`assumption_market_benchmark`)

All EPC unit prices, evacuation costs, operating expenses, estimated municipal tax rates (`ICIO`/`IBI` without downloaded municipal ordinances), electricity tariffs, and volatility ranges are **non-binding market references** explicitly tagged **`assumption_market_benchmark`**:

| # | YAML Key (`parameter_key`) | Financial Parameter | Value | Unit | Classification | YAML Section | Rationale |
| :---: | :--- | :--- | ---: | :--- | :---: | :--- | :--- |
| 1 | `financial_defaults.wacc_nominal` | Nominal project discount rate (unlevered WACC) | **0.075** | annual ratio | `assumption_market_benchmark` | `financial_defaults` | Benchmark WACC for small solar assets in Spain without signed debt financing. |
| 2 | `financial_phase4.capex.modules_eur_per_kwp` | PV module supply (580 Wp) | **220.0** | €/kWp | `assumption_market_benchmark` | `financial_phase4.capex` | European market benchmark for small-batch (~200 kWp) monocrystalline module supply, non-binding. |
| 3 | `financial_phase4.capex.inverters_eur_per_kwp` | DC/AC string inverters & protections | **95.0** | €/kWp | `assumption_market_benchmark` | `financial_phase4.capex` | Indicative unit cost for commercial string inverters with monitoring in Spain, pending vendor quote. |
| 4 | `financial_phase4.capex.structure_fixed_eur_per_kwp` | Fixed driven-pile steel structure (2V South 28°) | **115.0** | €/kWp | `assumption_market_benchmark` | `financial_phase4.capex` | EPC market benchmark for supply & piling of fixed structure on ~200 kWp rural project. |
| 5 | `financial_phase4.capex.structure_tracker_eur_per_kwp` | 1-axis horizontal solar tracker with backtracking (1V) | **205.0** | €/kWp | `assumption_market_benchmark` | `financial_phase4.capex` | EPC market benchmark for single-row motorized trackers at small scale, non-binding. |
| 6 | `financial_phase4.capex.bos_civil_fencing_eur_per_kwp` | Electrical BOS, civil works, trenches, fencing & erection | **195.0** | €/kWp | `assumption_market_benchmark` | `financial_phase4.capex` | Spanish market benchmark for light civil works, DC/LV cabling, fencing, and installation on 0.69 ha. |
| 7 | `financial_phase4.capex.ct_transformer_fixed_eur` | LV/MV step-up Transformer Station (prefab + switchgear) | **32,000.0** | € | `assumption_market_benchmark` | `financial_phase4.capex` | Benchmark fixed cost for compact ~250 kVA transformer station with MV switchgear, non-binding. |
| 8 | `financial_phase4.capex.engineering_dev_pct_of_epc` | Detailed engineering, site supervision & permitting | **6.0** | % of direct EPC | `assumption_market_benchmark` | `financial_phase4.capex` | Market benchmark percentage for stamped design, permitting, and H&S on sub-1 MW plants. |
| 9 | `financial_phase4.capex.contingency_pct_of_capex` | Construction contingency reserve | **5.0** | % of base CAPEX | `assumption_market_benchmark` | `financial_phase4.capex` | Standard pre-EPC tender technical and execution contingency margin. |
| 10 | `financial_phase4.capex.mt_line_eur_per_m` | Medium-Voltage (20–30 kV) evacuation line unit cost | **55.0** | €/m | `assumption_market_benchmark` | `financial_phase4.capex` | Average Spanish market benchmark for overhead/mixed rural MV line with crossings, pending design. |
| 11 | `financial_phase4.capex.csm_metering_center_eur` | Switching, Metering & Protection Center (CSM) at tie-in | **30,000.0** | € | `assumption_market_benchmark` | `financial_phase4.capex` | Market benchmark for prefab shelter, MV cells, and fiscal metering required by DSO (`i-DE`). |
| 12 | `financial_phase4.capex.self_consumption_connection_eur` | Short electrical tie-in for local self-consumption | **12,000.0** | € | `assumption_market_benchmark` | `financial_phase4.capex` | Indicative LV/MV interconnection cost near load center in alternative scenario without 3 km MV line. |
| 13 | `financial_phase4.capex.icio_tax_rate` | Estimated municipal ICIO tax rate | **0.04** | ratio (0-1) | `assumption_market_benchmark` | `financial_phase4.capex` | Conservative statutory cap of 4% (TRLRHL) adopted absent downloaded Torás municipal tax ordinance. |
| 14 | `financial_phase4.capex.icio_pem_eligible_share` | Share of CAPEX eligible as ICIO PEM tax base | **0.75** | ratio (0-1) | `assumption_market_benchmark` | `financial_phase4.capex` | Market estimate of Material Execution Budget subject to ICIO (excluding non-integrated equipment per case law). |
| 15 | `financial_phase4.capex.inverter_replacement_year` | Operating year of full inverter replacement | **15.0** | year | `assumption_market_benchmark` | `financial_phase4.capex` | Standard string inverter market service life (15 years) within a 30-year project horizon. |
| 16 | `financial_phase4.capex.inverter_replacement_eur_per_kwp` | Inverter replacement unit cost (Year 1 real base) | **70.0** | €/kWp | `assumption_market_benchmark` | `financial_phase4.capex` | Market benchmark for Year 15 inverter hardware & labor replacement in real terms, then inflation-indexed. |
| 17 | `financial_phase4.opex.inflation_pct` | General annual inflation (CPI) applied to OPEX & replacement | **2.0** | %/yr | `assumption_market_benchmark` | `financial_phase4.opex` | ECB long-term inflation target (2.0%/yr) adopted as macroeconomic reference. |
| 18 | `financial_phase4.opex.om_fixed_eur_per_kwp_yr` | Operations & Maintenance (O&M) for fixed structure | **18.0** | €/kWp/yr | `assumption_market_benchmark` | `financial_phase4.opex` | Market benchmark for preventive/corrective O&M on small (< 1 MW) plants without utility economies of scale. |
| 19 | `financial_phase4.opex.om_tracker_eur_per_kwp_yr` | Operations & Maintenance (O&M) for 1-axis tracker | **24.0** | €/kWp/yr | `assumption_market_benchmark` | `financial_phase4.opex` | Market benchmark incorporating electromechanical maintenance of tracker motors, actuators, and sensors. |
| 20 | `financial_phase4.opex.insurance_eur_per_kwp_yr` | All-risk property damage & civil liability insurance | **6.0** | €/kWp/yr | `assumption_market_benchmark` | `financial_phase4.opex` | Indicative Spanish insurance market annual premium for small ground-mounted PV assets. |
| 21 | `financial_phase4.opex.asset_mgmt_market_rep_eur_yr` | Asset management, telemetry & market representation | **1,800.0** | €/yr | `assumption_market_benchmark` | `financial_phase4.opex` | Fixed annual benchmark for OMIE/REE market agent, accounting, and technical oversight in grid export. |
| 22 | `financial_phase4.opex.self_consumption_mgmt_eur_yr` | Technical management & monitoring in self-consumption | **600.0** | €/yr | `assumption_market_benchmark` | `financial_phase4.opex` | Reduced annual admin & telemetry cost when not operating as an independent wholesale generator. |
| 23 | `financial_phase4.opex.land_lease_eur_per_ha_yr` | Annual rural land lease rate per hectare | **0.00** | €/ha/yr | `assumption_market_benchmark` | `financial_phase4.opex` | Official sponsor = family landowner: zero cash land lease (`€0.00/ha/yr`; opportunity cost documented separately). |
| 24 | `financial_phase4.opex.land_lease_min_eur_yr` | Minimum annual contractual land rent | **0.00** | €/yr | `assumption_market_benchmark` | `financial_phase4.opex` | Official sponsor = family landowner: no minimum contractual land rent (`€0.00/yr`). |
| 25 | `financial_phase4.opex.ibi_bice_eur_per_kwp_yr` | Estimated IBI / BICE municipal property tax | **4.5** | €/kWp/yr | `assumption_market_benchmark` | `financial_phase4.opex` | Spanish market estimate for solar park IBI/BICE absent cadastral valuation or Torás ordinance. |
| 26 | `financial_phase4.tax.depreciation_years` | Straight-line tax depreciation period | **20.0** | years | `assumption_market_benchmark` | `financial_phase4.tax` | Standard 20-year straight-line period (5%/yr) under official Spanish tax tables (Art. 12 Law 27/2014 LIS). |
| 27 | `financial_phase4.prices.ppa_price_eur_per_mwh` | 10-year solar PPA base price (grid export) | **48.0** | €/MWh | `assumption_market_benchmark` | `financial_phase4.prices` | Indicative Spanish solar PPA market benchmark (Pexapark/OMIP) adjusted for solar profile & cannibalization. |
| 28 | `financial_phase4.prices.ppa_escalation_pct` | Nominal annual price escalation during PPA term | **0.00** | %/yr | `assumption_market_benchmark` | `financial_phase4.prices` | Standard fixed-price unindexed PPA assumption for the initial 10-year period. |
| 29 | `financial_phase4.prices.merchant_price_eur_per_mwh` | Captured wholesale solar price (Merchant, Year 1) | **42.0** | €/MWh | `assumption_market_benchmark` | `financial_phase4.prices` | Conservative OMIE solar capture price benchmark (after solar cannibalization) without bankable price curve. |
| 30 | `financial_phase4.prices.merchant_escalation_pct` | Nominal annual Merchant capture price escalation | **1.5** | %/yr | `assumption_market_benchmark` | `financial_phase4.prices` | Moderate long-term nominal growth (below CPI due to renewable penetration) for preliminary modeling. |
| 31 | `financial_phase4.prices.self_consumption_tariff_eur_per_mwh` | Avoided retail electricity tariff in self-consumption | **115.0** | €/MWh | `assumption_market_benchmark` | `financial_phase4.prices` | Benchmark total avoided cost (energy + grid charges) for a Spanish SME/industrial consumer, no linked bill. |
| 32 | `financial_phase4.prices.self_consumption_surplus_eur_per_mwh` | Surplus export compensation price in self-consumption | **35.0** | €/MWh | `assumption_market_benchmark` | `financial_phase4.prices` | Indicative net-billing compensation benchmark for exported self-consumption surplus in Spain. |
| 33 | `financial_phase4.prices.self_consumption_ratio` | Share of generation directly self-consumed on site | **0.85** | ratio (0-1) | `assumption_market_benchmark` | `financial_phase4.prices` | Representative 85% daytime industrial load-matching ratio coupled to the solar generation curve. |
| 34 | `financial_phase4.monte_carlo.price_sigma_pct` | Relative electricity price volatility in Monte Carlo (1σ) | **15.0** | % | `assumption_market_benchmark` | `financial_phase4.monte_carlo` | Long-term standard deviation on average Spanish electricity prices absent 30-year full hedging. |
| 35 | `financial_phase4.monte_carlo.capex_min_mult` | Minimum CAPEX multiplier (Monte Carlo triangular) | **0.90** | multiplier | `assumption_market_benchmark` | `financial_phase4.monte_carlo` | Optimistic (-10% CAPEX) case from EPC competition or falling equipment prices vs. base budget. |
| 36 | `financial_phase4.monte_carlo.capex_mode_mult` | Modal CAPEX multiplier (Monte Carlo triangular) | **1.0** | multiplier | `assumption_market_benchmark` | `financial_phase4.monte_carlo` | Most likely value (1.00×) matching the deterministic Phase 4 baseline budget. |
| 37 | `financial_phase4.monte_carlo.capex_max_mult` | Maximum CAPEX multiplier (Monte Carlo triangular) | **1.2** | multiplier | `assumption_market_benchmark` | `financial_phase4.monte_carlo` | Pessimistic (+20% CAPEX) case capturing typical upside asymmetry in civil works and MV line overruns. |
| 38 | `financial_phase4.monte_carlo.opex_min_mult` | Minimum OPEX multiplier (Monte Carlo triangular) | **0.90** | multiplier | `assumption_market_benchmark` | `financial_phase4.monte_carlo` | Optimistic (-10% OPEX) case via maintenance optimization and service contract renegotiation. |
| 39 | `financial_phase4.monte_carlo.opex_mode_mult` | Modal OPEX multiplier (Monte Carlo triangular) | **1.0** | multiplier | `assumption_market_benchmark` | `financial_phase4.monte_carlo` | Most likely value (1.00×) matching the deterministic Year 1 operating budget. |
| 40 | `financial_phase4.monte_carlo.opex_max_mult` | Maximum OPEX multiplier (Monte Carlo triangular) | **1.15** | multiplier | `assumption_market_benchmark` | `financial_phase4.monte_carlo` | Pessimistic (+15% OPEX) case capturing upward drift in insurance, corrective maintenance, or local taxes. |

---

## 6. Risk Analysis: Univariate Tornado Sensitivity (`±20%`) & Monte Carlo Simulation (`N = 5,000`)

### 6.A. Univariate Sensitivity (`±20%` Tornado Diagram on `NPV`)

The Tornado diagram perturbs **one variable at a time** (`-20%` and `+20%`) holding all others constant, ranking the strongest `NPV` drivers at the top:

![Tornado sensitivity analysis on NPV](figures/04_sensibilidad_tornado_van.png)

#### Grid-Export Base Case (`PPA_10Y_MERCHANT_20Y`, `B2_TRACKER`, Base `NPV` = `-€338,182.51`)

| Rank | Key (`variable_key`) | Perturbed Driver (`±20%`) | Low Input `NPV` (`-20%`) | High Input `NPV` (`+20%`) | Total Swing |
| :---: | :--- | :--- | ---: | ---: | ---: |
| 1 | `electricity_price` | Electricity price (PPA / Merchant / Tariff) | -€382,052.53 | -€294,312.48 | **€87,740.04** |
| 2 | `annual_energy` | Annual energy generation (30 years) | -€382,052.53 | -€294,312.48 | **€87,740.04** |
| 3 | `plant_capex` | Plant EPC & engineering CAPEX | -€295,041.90 | -€381,323.11 | **€86,281.21** |
| 4 | `evacuation_capex` | MV evacuation / tie-in CAPEX | -€296,013.95 | -€380,351.06 | **€84,337.11** |
| 5 | `opex` | Annual operating OPEX | -€311,985.14 | -€364,379.87 | **€52,394.73** |
| 6 | `wacc` | Discount rate WACC | -€326,661.05 | -€347,343.49 | **€20,682.45** |

#### Sensitivity Scenario (`AUTOCONSUMO_LOCAL`, `B2_TRACKER`, Base `NPV` = `+€150,418.61`)

| Rank | Key (`variable_key`) | Perturbed Driver (`±20%`) | Low Input `NPV` (`-20%`) | High Input `NPV` (`+20%`) | Total Swing |
| :---: | :--- | :--- | ---: | ---: | ---: |
| 1 | `electricity_price` | Electricity price (PPA / Merchant / Tariff) | +€63,412.05 | +€237,425.16 | **€174,013.11** |
| 2 | `annual_energy` | Annual energy generation (30 years) | +€63,412.05 | +€237,425.16 | **€174,013.11** |
| 3 | `wacc` | Discount rate WACC | +€215,824.84 | +€99,429.97 | **€116,394.86** |
| 4 | `plant_capex` | Plant EPC & engineering CAPEX | +€188,027.33 | +€112,809.88 | **€75,217.45** |
| 5 | `opex` | Annual operating OPEX | +€167,471.02 | +€133,366.20 | **€34,104.82** |
| 6 | `evacuation_capex` | MV evacuation / tie-in CAPEX | +€152,680.31 | +€148,156.91 | **€4,523.40** |

> **Didactic note on the exact bilinear tie (`electricity_price` & `annual_energy`):** In both Tornado diagrams, `electricity_price` and `annual_energy` have identical swings (`€87,740.04` in PPA; `€174,013.11` in Self-Consumption). This reflects an exact algebraic identity: annual gross revenue is the **bilinear product** `Revenue(y) = Energy(y) × Price(y)`. Scaling either factor alone by `0.80` (`-20%`) or `1.20` (`+20%`) yields the exact same stream of revenues, `IVPEE`, `EBITDA`, `BINs`, `IS`, and `FCFF`. Table order deterministically places `electricity_price` ahead of `annual_energy`.

* **Key structural contrast:** Under grid export (`PPA`), **`evacuation_capex`** is a top-tier risk driver (`swing = €84,337.11`), nearly matching the entire plant `CAPEX`. Under `AUTOCONSUMO_LOCAL`, `evacuation_capex` drops to dead last (`€4,523.40`) and value becomes governed by avoided tariff/generation and `WACC`.

### 6.B. Probabilistic Monte Carlo Simulation (`N = 5,000` Deterministic Draws, `seed = 42`)

While Tornado shifts one driver at a time, **Monte Carlo** simulates **`5,000` simultaneous possible futures** combining: (1) real Phase 3 energy uncertainty (`Normal`, `σ_30yr = 4.27%`), (2) electricity price volatility (`Normal`, `σ = 15.0%`), (3) asymmetric `CAPEX` overruns (`Triangular` `-10% / 0% / +20%`, capturing typical construction & MV-line overruns), and (4) `OPEX` variation (`Triangular` `-10% / 0% / +15%`).

![Monte Carlo probabilistic NPV distribution](figures/04_montecarlo_van_distribucion.png)

| Monte Carlo Metric (`B2_TRACKER`) | Mean | Std. Dev. (`σ`) | `P10` (Pessimistic) | `P50` (Median) | `P90` (Optimistic) | Notes / Coverage |
| :--- | ---: | ---: | ---: | ---: | ---: | :--- |
| **`NPV` — `PPA_10Y_MERCHANT_20Y`** | **-€355,148.54** | €44,330.43 | -€412,139.60 | **-€354,194.83** | -€299,738.73 | **`P(NPV > 0) = 0.00%`** · `P(IRR > WACC) = 0.00%` |
| **Post-Tax `LCOE` — `PPA_10Y_MERCHANT_20Y`** | €126.95/MWh | €7.96/MWh | €116.78/MWh | **€126.46/MWh** | €137.42/MWh | Range `[104.20, 157.65] €/MWh` |
| **`IRR` — `PPA_10Y_MERCHANT_20Y`** | **-5.44%** | 2.82% | -9.27% | **-5.06%** | -2.20% | 4,676 / 5,000 valid (324 excluded) |
| **`NPV` — `AUTOCONSUMO_LOCAL`** | **+€141,684.61** | €69,662.78 | +€52,586.58 | **+€140,532.85** | +€231,365.19 | **`P(NPV > 0) = 98.14%`** · `P(IRR > WACC) = 98.14%` |
| **Post-Tax `LCOE` — `AUTOCONSUMO_LOCAL`** | €94.44/MWh | €6.21/MWh | €86.66/MWh | **€94.39/MWh** | €102.37/MWh | Range `[72.56, 123.05] €/MWh` |
| **`IRR` — `AUTOCONSUMO_LOCAL`** | **13.00%** | 2.64% | 9.64% | **13.00%** | 16.35% | 5,000 / 5,000 valid (0 excluded) |

---

## 7. Gate 4 Decision Matrix (`Dual Verdict` + Self-Consumption Sensitivity Comparison)

### A. Gate 4 Dual Verdict Summary

| Gate 4 Verdict Dimension | Verdict | Practical Interpretation |
| :--- | :---: | :--- |
| **Inherited Phase 1 Verdict (`Gate 1` Regulatory)** | 🔴 **NO_GO** | Binding environmental/forestry block (**0.00 m²** legally free). |
| **Inherited Phase 2 Verdict (`Gate 2` Technical / Global)** | 🟡 **CONDITIONAL** / 🔴 **NO_GO** | Optimal solar resource; small scale and long MV evacuation conditioned. |
| **Inherited Phase 3 Verdict (`Gate 3` Technical / Global)** | 🟡 **CONDITIONAL** / 🔴 **NO_GO** | Validated hourly `pvlib` yield (`B2_TRACKER` technically recommended). |
| **Phase 4 Own Financial Verdict (Grid Export `PPA` `P50`)** | 🔴 **NO_GO** | Evaluates `5` financial criteria on `B2_TRACKER` under `PPA_10Y_MERCHANT_20Y` (`NPV P50 = -€338,182.51`, `P(NPV > 0) = 0.00%`). |
| **Informative Sensitivity `AUTOCONSUMO_LOCAL` (`P50`, no MV line)** | 🟢 **GO** | Demonstrates the dramatic turnaround upon removing the `3.00 km` MV line (`NPV P50 = +€150,418.61`, `P(NPV > 0) = 98.14%`). |
| **Consolidated Global Verdict (`Gate 4`)** | 🔴 **NO_GO** | Deterministic `NO_GO > CONDITIONAL > GO` over inherited block + base economics. |

### B. Detailed Evaluation of the `5` Gate 4 Criteria — Grid-Export Base Case (`B2_TRACKER` · `PPA_10Y_MERCHANT_20Y`)

| # | Financial Criterion | Measured Value | Threshold / Reference | Verdict | Justification |
| :---: | :--- | :--- | :--- | :---: | :--- |
| 1 | **`NPV` Profitability (`P50` — `PPA_10Y_MERCHANT_20Y`)** | P50 NPV: -€338,182.51 (-80.5% of CAPEX_0) \| P90 NPV: -€350,175.63 | GO: NPV > €0.00 \| CONDITIONAL: [-15.0%·CAPEX_0 (-€62,993.33), €0.00] \| NO_GO: < -€62,993.33 | 🔴 **NO_GO** | P50 NPV (-€338,182.51, -80.53% of Year 0 CAPEX) falls far below the conditional floor (-€62,993.33), destroying net value at 7.50% WACC. Bankable P90 NPV: -€350,175.63 \| `AUTOCONSUMO_LOCAL` P50 reference: +€150,418.61. |
| 2 | **`IRR` vs. `WACC` (`7.50%`)** | IRR: -4.83% vs. WACC: 7.50% (spread: -12.33 pp) | GO: IRR >= 9.00% (WACC + 1.5 pp) \| CONDITIONAL: [7.50%, 9.00%) \| NO_GO: no real IRR or < 7.50% | 🔴 **NO_GO** | Project IRR (-4.83%) lies well below WACC (7.50%, spread -12.33 pp), failing to remunerate invested capital. |
| 3 | **Post-Tax `LCOE` Competitiveness vs. Reference Price** | Post-tax LCOE: €123.03/MWh vs. P_ref: €48.00/MWh (ratio: 2.56×) \| Pre-tax LCOE: €119.50/MWh | GO: LCOE <= 1.00×P_ref (€48.00/MWh) \| CONDITIONAL: (48.00, 60.00] €/MWh \| NO_GO: > €60.00/MWh or N/A | 🔴 **NO_GO** | Post-tax total LCOE (€123.03/MWh) vastly exceeds the reference price (€48.00/MWh, ratio 2.56× > 1.25×), making grid sale structurally uneconomic. |
| 4 | **Capital Recovery (Discounted *Payback*)** | Discounted: N/A (not recoverable in 30 yrs) \| Simple: N/A (not recoverable) | GO <= 15.0 yrs \| CONDITIONAL (15.0, 22.0] yrs \| NO_GO: > 22.0 yrs or not recoverable | 🔴 **NO_GO** | Initial investment (€419,955.53) is never recovered in discounted terms at 7.50% WACC over the 30-year lifetime. |
| 5 | **Risk Robustness (Monte Carlo `P(NPV > 0)`)** | `P(NPV > 0)`: 0.00% \| `P(IRR > WACC)`: 0.00% (N=5,000, seed=42) | GO >= 75.0% \| CONDITIONAL [40.0%, 75.0%) \| NO_GO < 40.0% | 🔴 **NO_GO** | Unacceptable profitability probability: 0.00% of 5,000 Monte Carlo draws achieve NPV > €0 (< 40.0%; P50 NPV = -€354,194.83, P90 NPV = -€299,738.73). |

### C. Comparative Evaluation of the Same `5` Criteria — `AUTOCONSUMO_LOCAL` Sensitivity (`B2_TRACKER`, No MV Line)

| # | Financial Criterion | Measured Value | Threshold / Reference | Verdict | Justification |
| :---: | :--- | :--- | :--- | :---: | :--- |
| 1 | **`NPV` Profitability (`P50` — `AUTOCONSUMO_LOCAL`)** | P50 NPV: +€150,418.61 (+67.7% of CAPEX_0) \| P90 NPV: +€126,632.88 | GO: NPV > €0.00 \| CONDITIONAL: [-15.0%·CAPEX_0 (-€33,310.91), €0.00] \| NO_GO: < -€33,310.91 | 🟢 **GO** | `B2_TRACKER` (`AUTOCONSUMO_LOCAL`) P50 NPV is strongly positive (+€150,418.61, +67.73% of Year 0 CAPEX), creating net value above WACC. Bankable P90 NPV: +€126,632.88. |
| 2 | **`IRR` vs. `WACC` (`7.50%`)** | IRR: 13.52% vs. WACC: 7.50% (spread: +6.02 pp) | GO: IRR >= 9.00% (WACC + 1.5 pp) \| CONDITIONAL: [7.50%, 9.00%) \| NO_GO: no real IRR or < 7.50% | 🟢 **GO** | Project IRR (13.52%) comfortably beats the hurdle rate (WACC 7.50% + 1.5 pp = 9.00%), delivering a +6.02 pp spread. |
| 3 | **Post-Tax `LCOE` Competitiveness vs. Reference Price** | Post-tax LCOE: €92.51/MWh vs. P_ref: €103.00/MWh (ratio: 0.90×) \| Pre-tax LCOE: €73.37/MWh | GO: LCOE <= 1.00×P_ref (€103.00/MWh) \| CONDITIONAL: (103.00, 128.75] €/MWh \| NO_GO: > €128.75/MWh or N/A | 🟢 **GO** | Post-tax total LCOE (€92.51/MWh) is below the effective reference price (€103.00/MWh, ratio 0.90× <= 1.00×), confirming after-tax economic competitiveness. |
| 4 | **Capital Recovery (Discounted *Payback*)** | Discounted: 11.09 yrs \| Simple: 7.46 yrs | GO <= 15.0 yrs \| CONDITIONAL (15.0, 22.0] yrs \| NO_GO: > 22.0 yrs or not recoverable | 🟢 **GO** | Discounted payback (11.09 yrs) sits well below the 15.0-year optimal threshold (simple payback: 7.46 yrs), ensuring agile capital recovery. |
| 5 | **Risk Robustness (Monte Carlo `P(NPV > 0)`)** | `P(NPV > 0)`: 98.14% \| `P(IRR > WACC)`: 98.14% (N=5,000, seed=42) | GO >= 75.0% \| CONDITIONAL [40.0%, 75.0%) \| NO_GO < 40.0% | 🟢 **GO** | High probabilistic robustness across 5,000 deterministic draws (`seed=42`): 98.14% of outcomes achieve NPV > €0 (>= 75.0%; P10 NPV = +€52,586.58, P50 NPV = +€140,532.85). |

> **Official Gate 4 Summary:** Global Gate 4 Verdict: `NO_GO` | Inherited Phase 1 (`Gate 1`): `NO_GO` (0.00 m² free) | Inherited Phase 2 (`Gate 2`): technical `CONDITIONAL` / global `NO_GO` | Inherited Phase 3 (`Gate 3`): technical `CONDITIONAL` / global `NO_GO` | Phase 4 Financial Verdict (`B2_TRACKER`, `PPA_10Y_MERCHANT_20Y` `P50`): `NO_GO` (`NPV = -€338,182.51`, `P(NPV > 0) = 0.00%`) | `AUTOCONSUMO_LOCAL` Sensitivity (`B2_TRACKER`, `P50`, no 3 km MV line): `GO` (`NPV = +€150,418.61`, `P(NPV > 0) = 98.14%`). Base financial `NO_GO` criteria (5/5); `CONDITIONAL` criteria (0).

---

## 8. Final Integrated Conclusion of the `FV_DANI` Feasibility Study (Phases 0–4) & Actionable Repositioning Paths

Upon completing Phase 4, we hold a complete, quantitative, 100% traceable picture from cadastral parcel geometry through 30-year probabilistic cash flows:

| Phase | Analysis Scope | Key Verified Findings | Technical / Sectoral Verdict | Global Verdict |
| :---: | :--- | :--- | :---: | :---: |
| **Phase 0** | Bootstrap, INSPIRE/OVC Cadastre & IGN MDT05 | Cadastral parcel `12114A002001050000QP` verified in **TORAS** (`CASTELLÓN`): `6,855.0 m²` (`0.6855 ha`, min. threshold `0.80 ha`), mean slope `5.17%`, `SE` aspect, road access at `3.82 m`. | Usable Area: 🔴 `NO_GO` · Topography: 🟢 `GO` · Road Access: 🟢 `GO` | 🔴 **NO_GO** |
| **Phase 1** | Environmental & Territorial Screening (MITECO, ICV/GVA, Natura 2000, SNCZI, Forestry) | `100%` overlap with forestry classification (`IVM.Montes`), `MFE25`/`MFE50` wooded stand, and maximum MITECO sensitivity (`GRAY_INDEX = 0`). Legally free area: **`0.00 m²`**. | 🔴 **NO_GO** | 🔴 **NO_GO** |
| **Phase 2** | Preliminary Engineering, `B2` Setbacks, PVGIS Resource & MV Evacuation | Net `B2` envelope (`3,496.78 m²`), layouts `203.00 kWp` fixed / `211.12 kWp` tracker, optimal solar resource, and `3,004.09 m` MV evacuation corridor (`14` layers crossed). | 🟡 **CONDITIONAL** | 🔴 **NO_GO** |
| **Phase 3** | `8,760 h` Hourly Simulation (`pvlib`), Loss Tree & `P50/P90` | `8,760 h` simulation in `pvlib 0.16.1` (`B1` discarded): `B2_TRACKER` yields `412.03 MWh/yr` `P50` (`382.60 MWh/yr` `P90`, `30`-yr: `11,587.26 MWh`, `σ_30yr = 4.27%`). | 🟡 **CONDITIONAL** | 🔴 **NO_GO** |
| **Phase 4** | `30`-Year Financial Model, Spanish Taxes, Tornado & Monte Carlo | Grid export (`PPA` `P50`): `NPV = -€338,182.51`, `LCOE = €123.03/MWh`, `P(NPV > 0) = 0.00%`. `AUTOCONSUMO_LOCAL` sensitivity (`P50`): `NPV = +€150,418.61`, `IRR = 13.52%`, `P(NPV > 0) = 98.14%` (🟢 **GO**). | 🔴 **NO_GO** | 🔴 **NO_GO** |

### Core Solar Engineering & Development Lessons Learned
1. **A great solar resource is never enough on its own:** The site enjoys excellent irradiation and a technically healthy PV plant (IEC 61724 `PR` of `84.44%`–`84.95%`), yet the **dual regulatory (forest land) and economic (grid distance) filter** governs real-world viability.
2. **Grid evacuation dominates small-scale economics:** For a `~211 kWp` plant, building `3.00 km` of MV line + `CSM` (`€195,224.79`) destroys grid-export economics (`P90 NPV = -€350,175.63` in `PPA`; `P50 NPV = -€347,144.77` in *Merchant*). The exact same solar hardware, sited next to a local load in self-consumption, becomes a highly profitable asset (`P90 NPV = +€126,632.88`).
3. **The value of *Stage-Gate* & *Zero-Hallucination* discipline:** Identifying a robust **`NO_GO`** at desktop study stage—backed by official verified datasets, `pvlib` physics, and probabilistic modeling—saves tens of thousands of euros in stamped designs, grid deposits, and doomed permitting fees.

### Actionable Repositioning Paths & Recommended Next Steps
1. **Binding inherited environmental/territorial block (`Gate 1 = NO_GO`, `0.00 m²` free due to `IVM/MFE` forestry & MITECO sensitivity):** Do not invest in parcel `12114A002001050000QP`; relocate to common non-developable agricultural land (`SNU-C`) free of forestry classification and environmental exclusions.
2. **Rule out standalone grid export at this scale (`~211.1 kWp`) with a `3.00 km` MV line:** Evacuation costs `€195,224.79` (`46.5%` of Year 0 CAPEX), pushing post-tax `LCOE` to `€123.03/MWh` versus a `€48.00/MWh` PPA.
3. **Explore an equivalent `~211.1 kWp` project under industrial self-consumption or a local energy community near an existing load (eliminating the 3 km MV line):** In that sensitivity, `P50 NPV` swings to `+€150,418.61`, `IRR = 13.52%`, and `P(NPV > 0) = 98.14%`.
4. **If targeting grid-export generation (`PPA`/`Merchant`):** Aggregate forestry-free agricultural parcels to reach `>= 1–2 MWp` within `< 500–1,000 m` of an MV line or substation with verified `i-DE` access capacity.
5. **Before any Final Investment Decision (FID):** Replace all `40` market benchmark assumptions (`assumption_market_benchmark`) with binding EPC/evacuation quotes, actual municipal `ICIO`/`IBI` ordinances, and a bankable hourly electricity price curve.

---

## 9. SDD Quality Control, Generated Artifacts & `SHA-256` Manifest (`17` Artifacts)

* **Consolidated Phase 4 contract:** [`data/processed/phase4_summary.json`](../data/processed/phase4_summary.json)
* **Cryptographic `SHA-256` manifest:** [`data/processed/phase4_inputs_manifest.json`](../data/processed/phase4_inputs_manifest.json)
* **Monte Carlo samples (`N = 5,000`):** [`data/processed/phase4_montecarlo_samples.csv`](../data/processed/phase4_montecarlo_samples.csv)
* **High-resolution analytical figures (`matplotlib` `Agg` backend):**
  1. [`figures/04_desglose_capex_lcoe_b2.png`](figures/04_desglose_capex_lcoe_b2.png) — Year 0 `CAPEX` breakdown (MV line impact) & pre/post-tax `LCOE` comparison.
  2. [`figures/04_flujos_caja_acumulados_30a.png`](figures/04_flujos_caja_acumulados_30a.png) — Discounted cumulative cash flows (`P50`/`P90`) & annual `FCFF` over `30` years.
  3. [`figures/04_sensibilidad_tornado_van.png`](figures/04_sensibilidad_tornado_van.png) — Tornado sensitivity analysis (`±20%`) on `NPV` (`PPA` vs. Self-Consumption).
  4. [`figures/04_montecarlo_van_distribucion.png`](figures/04_montecarlo_van_distribucion.png) — Probabilistic Monte Carlo `NPV` distribution (`PPA` vs. Self-Consumption).

### Cryptographic Integrity Manifest (`SHA-256`)

| Key | Role | File Path | Size | `SHA-256` Hash (prefix) |
| :--- | :--- | :--- | ---: | :--- |
| `phase0_summary` | `INPUT_PHASE0_PROCESSED` | `data/processed/phase0_summary.json` | 6,238 B | `51a802b1d814df84...` |
| `phase2_summary` | `INPUT_PHASE2_PROCESSED` | `data/processed/phase2_summary.json` | 76,775 B | `6f89c913f38ba311...` |
| `phase3_summary` | `INPUT_PHASE3_PROCESSED` | `data/processed/phase3_summary.json` | 66,278 B | `42f82a37297a9d85...` |
| `project_params_yaml` | `INPUT_CONFIG` | `config/project_params.yaml` | 5,736 B | `03707e7127cb1cf8...` |
| `phase4_cashflows_b2_fixed_ppa_p50` | `OUTPUT_CASHFLOW_CSV` | `data/processed/phase4_cashflows_b2_fixed_ppa_p50.csv` | 12,058 B | `130f30e6f29a1d37...` |
| `phase4_cashflows_b2_fixed_ppa_p90` | `OUTPUT_CASHFLOW_CSV` | `data/processed/phase4_cashflows_b2_fixed_ppa_p90.csv` | 12,047 B | `23de9ee011524b9d...` |
| `phase4_cashflows_b2_fixed_merchant_p50` | `OUTPUT_CASHFLOW_CSV` | `data/processed/phase4_cashflows_b2_fixed_merchant_p50.csv` | 12,170 B | `aec45062f948a9bb...` |
| `phase4_cashflows_b2_fixed_merchant_p90` | `OUTPUT_CASHFLOW_CSV` | `data/processed/phase4_cashflows_b2_fixed_merchant_p90.csv` | 12,135 B | `bccd3a42bf122a5d...` |
| `phase4_cashflows_b2_fixed_autoconsumo_p50` | `OUTPUT_CASHFLOW_CSV` | `data/processed/phase4_cashflows_b2_fixed_autoconsumo_p50.csv` | 12,671 B | `6d5efb98a1f8f796...` |
| `phase4_cashflows_b2_fixed_autoconsumo_p90` | `OUTPUT_CASHFLOW_CSV` | `data/processed/phase4_cashflows_b2_fixed_autoconsumo_p90.csv` | 12,657 B | `68958bc0f47e1793...` |
| `phase4_cashflows_b2_tracker_ppa_p50` | `OUTPUT_CASHFLOW_CSV` | `data/processed/phase4_cashflows_b2_tracker_ppa_p50.csv` | 11,953 B | `520a858c2b238184...` |
| `phase4_cashflows_b2_tracker_ppa_p90` | `OUTPUT_CASHFLOW_CSV` | `data/processed/phase4_cashflows_b2_tracker_ppa_p90.csv` | 11,959 B | `abd3a293e15ed1c3...` |
| `phase4_cashflows_b2_tracker_merchant_p50` | `OUTPUT_CASHFLOW_CSV` | `data/processed/phase4_cashflows_b2_tracker_merchant_p50.csv` | 12,069 B | `eca1f015e438c293...` |
| `phase4_cashflows_b2_tracker_merchant_p90` | `OUTPUT_CASHFLOW_CSV` | `data/processed/phase4_cashflows_b2_tracker_merchant_p90.csv` | 12,092 B | `3aaf30481484e43f...` |
| `phase4_cashflows_b2_tracker_autoconsumo_p50` | `OUTPUT_CASHFLOW_CSV` | `data/processed/phase4_cashflows_b2_tracker_autoconsumo_p50.csv` | 12,770 B | `95776a4c6af3f1db...` |
| `phase4_cashflows_b2_tracker_autoconsumo_p90` | `OUTPUT_CASHFLOW_CSV` | `data/processed/phase4_cashflows_b2_tracker_autoconsumo_p90.csv` | 12,762 B | `30b72315bf3fbe02...` |
| `phase4_montecarlo_samples` | `OUTPUT_MONTECARLO_CSV` | `data/processed/phase4_montecarlo_samples.csv` | 586,247 B | `8e7c8140e5b989c1...` |
