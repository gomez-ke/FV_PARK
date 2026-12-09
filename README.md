# FV_PARK — End-to-End Solar PV Feasibility Study (`FV_DANI`)

An open-source, fully reproducible **solar photovoltaic (PV) feasibility study** built in Python under **Spec-Driven Development (SDD)** and **Zero-Hallucination** data traceability principles.

The study evaluates the technical, environmental, regulatory, energy-yield, and financial viability of developing a ground-mounted solar PV plant on cadastral parcel **`12114A002001050000QP`** in **Torás (Castellón, Valencian Community, Spain)**.

---

## Executive Reports

- **[Executive Feasibility Report (English, PDF)](reports/Executive_Feasibility_Report_FV_DANI_EN.pdf)**
- **[Informe Ejecutivo de Viabilidad (Español, PDF)](reports/Informe_Ejecutivo_Viabilidad_FV_DANI.pdf)**

Detailed phase-by-phase technical reports are available in both **English** and **Spanish** in [`reports/`](reports/):

| Phase | Scope | English Report | Spanish Report |
| :--- | :--- | :--- | :--- |
| **Phase 0** | Cadastral & Topographic Screening | [00_report_phase0_en.md](reports/00_report_phase0_en.md) | [00_informe_fase0.md](reports/00_informe_fase0.md) |
| **Phase 1** | Urban Planning & Environmental Screening | [01_report_phase1_en.md](reports/01_report_phase1_en.md) | [01_informe_fase1.md](reports/01_informe_fase1.md) |
| **Phase 2** | Grid Evacuation, Solar Resource & Layout | [02_report_phase2_en.md](reports/02_report_phase2_en.md) | [02_informe_fase2.md](reports/02_informe_fase2.md) |
| **Phase 3** | Hourly PV Simulation (`pvlib`) & Uncertainty | [03_report_phase3_en.md](reports/03_report_phase3_en.md) | [03_informe_fase3.md](reports/03_informe_fase3.md) |
| **Phase 4** | 30-Year Financial Model & Monte Carlo Risk Analysis | [04_report_phase4_en.md](reports/04_report_phase4_en.md) | [04_informe_fase4.md](reports/04_informe_fase4.md) |

---

## Stage-Gate Summary (Phases 0–4)

| Phase | Scope | Key Verified Findings | Gate Verdict |
| :--- | :--- | :--- | :--- |
| **Phase 0** | Cadastre, Topography & Access | Area: **0.6855 ha** · Mean slope: **5.17%** (SE) · Road access: **3.82 m** (*Carretera de la Estación*) | **NO_GO** *(parcel size)* |
| **Phase 1** | Environmental & Urban Screening | **0.00 m²** unconstrained area: 100% overlap with `IVM.Montes` (forest land), `MFE25`/`MFE50` subparcel `b`, MITECO sensitivity `GRAY_INDEX=0`; Natura 2000 at **8.07 m**; droveway (*Cañada de Benabal*) buffer at **32.84 m** | **NO_GO** *(binding environmental block)* |
| **Phase 2** | Setbacks, Layout, Resource & Grid | Scenario `B2` net usable area: **3,496.78 m²** · Nearest MV line: **3,004.09 m** · Grid capacity (`i-DE`/`REE`): portal query required | **NO_GO** *(technical: CONDITIONAL)* |
| **Phase 3** | Hourly Energy Yield (`pvlib`) | 8,760 h simulation (`pvlib 0.16.1`):<br>• **`B2_FIXED`** (203.00 kWp): **352.49 MWh/yr** (P50) / **327.72 MWh/yr** (P90), PR **84.44%**<br>• **`B2_TRACKER`** (211.12 kWp): **412.03 MWh/yr** (P50) / **382.60 MWh/yr** (P90), PR **84.95%** (30-yr P50: **11,587.26 MWh**) | **NO_GO** *(technical: CONDITIONAL)* |
| **Phase 4** | Financial Model & Risk (30 yrs, WACC 7.5%, 0 €/yr family land lease) | • **Grid-sale PPA (`B2_TRACKER`, incl. 3.00 km MV line = 46.5–49.7% of CAPEX):** CAPEX **€419,956**, LCOE **€123.03/MWh**, NPV **−€338,183**, IRR **−4.83%**, Monte Carlo `P(NPV > 0) = 0.00%` → **NO_GO**<br>• **Local Self-Consumption sensitivity (`B2_TRACKER`, no 3.00 km MV line):** CAPEX **€222,073**, LCOE **€92.51/MWh**, NPV **+€150,419** (+€126,633 at P90), IRR **+13.52%**, Payback **7.46 / 11.09 yrs**, Monte Carlo `P(NPV > 0) = 98.14%` → **GO** | **NO_GO** *(Consolidated Global Verdict)* |

### Consolidated Conclusion
Developing a grid-connected solar PV plant on parcel `12114A002001050000QP` is **not viable (`NO_GO`)** due to:
1. A **binding environmental block** (100% forest land classification under `IVM.Montes` / `MFE`), and
2. **Severe economic infeasibility** for grid export caused by the **~3.00 km medium-voltage evacuation line** relative to the small installed capacity (~211 kWp).

However, the financial sensitivity demonstrates that a similarly sized installation (**~211 kWp single-axis tracker**) becomes **strongly profitable (`IRR 13.52%`, `98.14%` probability of positive NPV)** under a **local self-consumption** model without a long MV line—provided it is relocated to an unconstrained agricultural parcel (`SNU-C`).

---

## Key Visuals

### Energy Yield & Losses (Phase 3)
![Monthly Production B2](reports/figures/03_produccion_mensual_b2.png)

### Financial Analysis & Monte Carlo Risk (Phase 4)
![Monte Carlo NPV Distribution](reports/figures/04_montecarlo_van_distribucion.png)

Interactive HTML maps (generated with Folium) are available in [`reports/maps/`](reports/maps/):
- `00_catastro_topografia.html` — Cadastral parcel & topography
- `01_afecciones_ambientales.html` — Environmental & urban constraints
- `02_red_recurso_layout.html` — Grid evacuation, solar resource & plant layout
- `benchmark_eolico_12020A007000040000QE.html` — Nearby wind farm benchmark

---

## Methodology & Engineering Standards

- **100% Open-Source Python Stack:** Built with `geopandas`, `shapely`, `rasterio`, `pyproj`, `owslib`, `folium`, `pvlib`, `pydantic`, `numpy-financial`, `scipy`, `pandas`, and `matplotlib`.
- **Zero-Hallucination & Full Traceability:** Every physical, geographic, and regulatory figure is programmatically queried from official Spanish/EU data sources (Spanish Cadastre INSPIRE/OVC, IGN/CNIG, MITECO, GVA IDEV, PVGIS) and persisted in verifiable manifests (`data/processed/*.json` with SHA-256 checksums).
- **GIS Projection Standard:** All metric calculations (areas, distances, buffers, slopes) are performed strictly in **`EPSG:25830` (ETRS89 / UTM zone 30N)**; `EPSG:4326` is used exclusively for web map rendering.
- **Spec-Driven Development (SDD) & TDD:** Each phase is governed by formal specifications (`spec.md`, `plan.md`, `tasks.md`) under [`specs/`](specs/) and verified with **279 automated `pytest` tests** mapped directly to functional requirements (`RF-XX`).

---

## Repository Structure

```text
.
├── config/                  # Project parameters & OGC WFS/WMS service catalog (YAML)
├── data/
│   ├── raw/                 # Official raw downloads (heavy geospatial rasters/vectors gitignored)
│   └── processed/           # Structured JSON summaries, SHA-256 manifests & cashflow CSVs
├── reports/
│   ├── figures/             # Phase 3 & Phase 4 engineering and financial charts (PNG)
│   ├── maps/                # Interactive Folium maps (HTML)
│   ├── 00..04_report_*_en.md # Phase-by-phase technical reports (English)
│   ├── 00..04_informe_*.md   # Phase-by-phase technical reports (Spanish)
│   └── *.pdf                # Executive Feasibility Reports (EN & ES)
├── specs/                   # SDD specifications (SPEC-00 through SPEC-04)
├── src/fv_dani/
│   ├── gis/                 # Phase 0: Cadastre, DEM topography, road access & Gate 0
│   ├── regulatory/          # Phase 1: OGC clients, MITECO/GVA environmental screening & Gate 1
│   ├── engineering/         # Phase 2: Setbacks, PV layout, PVGIS client, MV grid & Gate 2
│   ├── simulation/          # Phase 3: pvlib hourly engine, loss waterfall, P50/P90 & Gate 3
│   ├── finance/             # Phase 4: CAPEX/OPEX/tax, 30-yr cashflows, Monte Carlo & Gate 4
│   └── schemas.py           # Pydantic data contracts
└── tests/                   # 279 pytest tests covering RF-000 through RF-045
```

---

## Getting Started

### Prerequisites
- Python **3.11+**
- [`uv`](https://docs.astral.sh/uv/) package manager

### Installation

```bash
git clone https://github.com/gomez-ke/FV_PARK.git
cd FV_PARK
uv sync
```

### Running the Test Suite

```bash
uv run pytest
```

All **279 tests** validate the data contracts, GIS calculations, regulatory screening logic, `pvlib` simulation outputs, and financial/Monte Carlo models across Phases 0–4.
