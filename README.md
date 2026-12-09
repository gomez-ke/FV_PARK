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
