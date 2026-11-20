# Plan Técnico de Implementación — `SPEC-02-red-recurso-layout`

## 1. Arquitectura de Módulos y Trazabilidad de Requisitos (`RF`)

La Fase 2 introduce el subpaquete `src/fv_dani/engineering/` conservando el **100 % de los módulos, contratos y tests de Fase 0 y Fase 1 intactos**. Tras completar `T2.1` (contratos Pydantic y ampliación retrocompatible de la configuración YAML), las ramas **`T2.2 -> T2.3` (Retranqueos + Layout)**, **`T2.4` (Recurso Solar PVGIS v5.3)** y **`T2.5` (Infraestructura Eléctrica y Evacuación)** están estrictamente desacopladas para permitir ejecución en paralelo, convergiendo de forma no destructiva en `T2.6` (`gate2_matrix.py`) y `T2.7` (`phase2_reporting.py`).

| Módulo / Archivo | Responsabilidad Principal | Requisitos Cubiertos |
| :--- | :--- | :--- |
| `src/fv_dani/schemas.py` | Añade los contratos Pydantic v2 de Fase 2 con sufijos de unidad explícitos (`_m`, `_m2`, `_ha`, `_deg`, `_kwp`, `_mwp`, `_kwac`, `_mwac`, `_kwh_m2`, `_kwh_kwp`, `_mwh`, `_pct`) y validadores geométricos/energéticos, preservando intactos los modelos de Fase 0 y Fase 1. | `RF-020` a `RF-025` |
| `config/project_params.yaml` | Añade el bloque `engineering_phase2` (módulo 580 Wp, configuración 2V/1V, inclinación diseño `28°`, GCR seguidor `0,38`, ratio DC/AC `1,20`, reserva CT, radios OSM/GVA y umbrales Gate 2) preservando al 100 % las claves de Fase 0 y Fase 1. | `RF-020` a `RF-024` |
| `config/wfs_wms_catalog.yaml` | Añade `services.pvgis` (PVGIS v5.3 endpoints) y `services.gva_icv.wfs_fotovoltaicas` (`2601_Fotovoltaicas`) preservando al 100 % los endpoints existentes. | `RF-022`, `RF-023` |
| `src/fv_dani/engineering/__init__.py` | Inicializa el subpaquete exclusivamente con docstring y `__all__: list[str] = []` (sin re-exportar submódulos de `T2.2`–`T2.7`, garantizando aislamiento total de `T2.1`). | Infraestructura base |
| `src/fv_dani/engineering/setbacks.py` | Calcula en `EPSG:25830` las envolventes edificables netas **B1** (retranqueo a linderos `5,0 m` + viario `10,0 m`) y **B2** (`B1` menos mancha forestal `MFE25 ∪ MFE50`), manteniendo trazabilidad al `NO_GO` de Fase 1 y a la edificación catastral `20 m²`. | `RF-020` |
| `src/fv_dani/engineering/layout.py` | Calcula el *pitch* mínimo sin autosombreado el 21 de diciembre (`09:00–15:00` hora solar), el ángulo crítico de *backtracking*, reserva la huella del Centro de Transformación/inversores y posiciona mesas reales (`2V` Fija Sur vs. `1V` Seguidor N-S) dentro de `B1` y `B2` en `EPSG:25830`. | `RF-021` |
| `src/fv_dani/engineering/pvgis_client.py` | Cliente HTTP con caché y `SHA-256` para **PVGIS v5.3** (`PVcalc` óptima/diseño/seguidor, `MRcalc 2005–2023` con media y desviación estándar interanual, `printhorizon` DEM 360° y `tmy` de `8.760` horas para `pvlib`). | `RF-022` |
| `src/fv_dani/engineering/grid_evacuation.py` | Descarga teselada (`<= 0,08°`) de **OSM `map.json`** + respaldo **Overpass** (`15 km`), descubrimiento WFS + descarga **GVA `2601_Fotovoltaicas`** (`20 km`, reutilizando `ogc_clients.py`), ingesta opcional local / estado `CONSULTA_PORTAL_REQUERIDA` (`i-DE`/`REE`), trazado preliminar MT/AT y cruce con capas Fase 1. | `RF-023` |
| `src/fv_dani/engineering/gate2_matrix.py` | Lectura no destructiva de `T2.2`–`T2.5`, estimación energética preliminar (`MWh/año`), matriz Gate 2 (herencia regulatoria Fase 1 vs. 5 criterios técnicos Fase 2), `manifest_phase2.json` (`SHA-256`) y `data/processed/phase2_summary.json`. | `RF-024` |
| `src/fv_dani/engineering/phase2_reporting.py` | Mapa web interactivo (`reports/maps/02_red_recurso_layout.html`, reproyectado a `EPSG:4326` solo para vista) e informe didáctico obligatorio (`reports/02_informe_fase2.md`). | `RF-025` |

---

## 2. Contratos de Datos Exactos (`src/fv_dani/schemas.py`)

Se conservan sin modificación todos los modelos de Fase 0 y Fase 1 (`GateVerdict`, `RawLayerArtifact`, `Phase0Summary`, `Phase1Summary`, etc.) y se añaden los modelos de Fase 2:

```python
class ScenarioEnvelopeMetrics(BaseModel):
    """Métricas de superficie edificable neta tras retranqueos en EPSG:25830 (RF-020)."""
    scenario_id: str  # "B1" o "B2"
    scenario_name: str
    crs: str = Field(default="EPSG:25830", pattern=r"^EPSG:25830$")
    parcel_gross_area_m2: float = Field(..., gt=0.0)
    boundary_setback_m: float = Field(..., ge=0.0)
    road_setback_m: float = Field(..., ge=0.0)
    boundary_excluded_area_m2: float = Field(..., ge=0.0)
    road_excluded_area_m2: float = Field(..., ge=0.0)
    mfe_forest_excluded_area_m2: float = Field(default=0.0, ge=0.0)
    net_area_m2: float = Field(..., ge=0.0)
    net_area_ha: float = Field(..., ge=0.0)
    net_area_pct_of_parcel: float = Field(..., ge=0.0, le=100.0)
    polygon_count: int = Field(..., ge=0)
    is_empty: bool
    geojson_path: str


class SetbacksAnalysisResult(BaseModel):
    """Resultado consolidado de retranqueos y envolventes B1/B2 en EPSG:25830 (RF-020)."""
    crs: str = Field(default="EPSG:25830", pattern=r"^EPSG:25830$")
    phase1_gate1_verdict: GateVerdict
    phase1_net_free_area_m2: float = Field(..., ge=0.0)
    didactic_override_note: str
    cadastral_building_area_m2: float = Field(default=0.0, ge=0.0)
    cadastral_building_note: str
    mfe25_overlap_area_m2: float = Field(default=0.0, ge=0.0)
    mfe50_overlap_area_m2: float = Field(default=0.0, ge=0.0)
    mfe_union_area_m2: float = Field(default=0.0, ge=0.0)
    scenario_b1: ScenarioEnvelopeMetrics
    scenario_b2: ScenarioEnvelopeMetrics
    setbacks_geojson_path: str


class SolsticeShadingAnalysis(BaseModel):
    """Cálculo solar de pitch mínimo sin autosombreado el 21 de diciembre (RF-021)."""
    latitude_deg: float = Field(..., ge=-66.5, le=66.5)
    date_label: str = "21 de diciembre (solsticio de invierno)"
    solar_window_start_h: float = Field(..., ge=0.0, lt=24.0)
    solar_window_end_h: float = Field(..., gt=0.0, le=24.0)
    min_solar_altitude_deg: float = Field(..., gt=0.0)
    noon_solar_altitude_deg: float = Field(..., gt=0.0)
    table_chord_m: float = Field(..., gt=0.0)
    tilt_deg: float = Field(..., gt=0.0, lt=90.0)
    min_pitch_m: float = Field(..., gt=0.0)
    max_gcr_no_shading: float = Field(..., gt=0.0, le=1.0)


class LayoutScenarioResult(BaseModel):
    """Dimensionamiento geométrico y eléctrico de un layout sobre B1 o B2 (RF-021)."""
    layout_id: str  # "B1_FIXED", "B1_TRACKER", "B2_FIXED", "B2_TRACKER"
    envelope_scenario: str  # "B1" o "B2"
    structure_type: str  # "FIXED_SOUTH_2V" o "TRACKER_1AX_NS_1V"
    crs: str = Field(default="EPSG:25830", pattern=r"^EPSG:25830$")
    module_model_reference: str
    module_power_wp: float = Field(..., gt=0.0)
    modules_per_table: int = Field(..., gt=0)
    modules_per_string: int = Field(..., gt=0)
    tilt_deg: float = Field(..., ge=0.0, le=90.0)  # Fija: 28.0° | Seguidor: inclinación de eje (0.0°)
    azimuth_deg: float = Field(..., ge=0.0, le=360.0)  # Brújula: 180.0° = Sur / Eje N-S
    tracker_max_tilt_deg: Optional[float] = Field(default=None, ge=0.0, le=90.0)  # 55.0° para seguidor
    pitch_m: float = Field(..., gt=0.0)
    gcr: float = Field(..., gt=0.0, le=1.0)  # GCR geométrico nominal = chord_m / pitch_m
    backtracking_critical_angle_deg: Optional[float] = Field(default=None, ge=0.0, le=90.0)
    ct_pad_placed: bool
    ct_pad_area_m2: float = Field(..., ge=0.0)
    n_tables: int = Field(..., ge=0)
    n_strings: int = Field(..., ge=0)
    n_modules: int = Field(..., ge=0)
    power_kwp: float = Field(..., ge=0.0)
    power_mwp: float = Field(..., ge=0.0)
    power_kwac: float = Field(..., ge=0.0)
    power_mwac: float = Field(..., ge=0.0)
    dc_ac_ratio: float = Field(..., ge=0.0)  # 0.0 si power_kwac == 0.0
    table_footprint_area_m2: float = Field(..., ge=0.0)  # Área horizontal proyectada en planta
    usable_envelope_area_m2: float = Field(..., ge=0.0)  # Área neta tras descontar ct_pad_area_m2
    usable_envelope_area_ha: float = Field(..., ge=0.0)
    power_density_mwp_per_ha: float = Field(..., ge=0.0)
    all_tables_within_envelope: bool
    geojson_path: str

    @model_validator(mode="after")
    def _check_string_and_power_consistency(self) -> "LayoutScenarioResult":
        if self.n_modules != self.n_strings * self.modules_per_string:
            raise ValueError(
                f"Inconsistencia de strings en {self.layout_id}: "
                f"n_modules ({self.n_modules}) != n_strings ({self.n_strings}) * {self.modules_per_string}"
            )
        expected_kwp = (self.n_modules * self.module_power_wp) / 1000.0
        if abs(self.power_kwp - expected_kwp) > 0.05:
            raise ValueError(
                f"Inconsistencia power_kwp en {self.layout_id}: {self.power_kwp} != {expected_kwp}"
            )
        if abs(self.power_mwp - (self.power_kwp / 1000.0)) > 1e-4:
            raise ValueError(
                f"Inconsistencia power_mwp en {self.layout_id}: {self.power_mwp} != {self.power_kwp / 1000.0}"
            )
        if abs(self.power_mwac - (self.power_kwac / 1000.0)) > 1e-4:
            raise ValueError(
                f"Inconsistencia power_mwac en {self.layout_id}: {self.power_mwac} != {self.power_kwac / 1000.0}"
            )
        if self.power_kwac == 0.0:
            if self.dc_ac_ratio != 0.0:
                raise ValueError(f"dc_ac_ratio debe ser 0.0 cuando power_kwac == 0.0 en {self.layout_id}")
        else:
            expected_ratio = self.power_kwp / self.power_kwac
            if abs(self.dc_ac_ratio - expected_ratio) > 0.02:
                raise ValueError(
                    f"Inconsistencia dc_ac_ratio en {self.layout_id}: {self.dc_ac_ratio} != {expected_ratio}"
                )
        return self


class LayoutComparisonResult(BaseModel):
    """Comparativa consolidada de layouts B1/B2 Fija vs. Seguidor 1 Eje (RF-021)."""
    crs: str = Field(default="EPSG:25830", pattern=r"^EPSG:25830$")
    solstice_design_shading: SolsticeShadingAnalysis
    solstice_optimal_shading_ref: Optional[SolsticeShadingAnalysis] = None
    scenarios: List[LayoutScenarioResult] = Field(..., min_length=4, max_length=4)
    recommended_layout_id: str
    recommendation_note: str


class PvgisMonthlyEntry(BaseModel):
    """Registro mensual de PVcalc (12 meses) (RF-022)."""
    month: int = Field(..., ge=1, le=12)
    e_m_kwh_kwp: float = Field(..., ge=0.0)
    h_i_m_kwh_m2: float = Field(..., ge=0.0)
    sd_m_kwh_kwp: Optional[float] = Field(default=None, ge=0.0)


class PvgisPvcalcSummary(BaseModel):
    """Resultados anuales, pérdidas y serie mensual de PVGIS PVcalc (RF-022)."""
    config_id: str  # "fixed_optimal", "fixed_design", "tracker_1axis"
    mounting_type: str  # "fixed" o "inclined_axis"
    radiation_db: str
    slope_deg: float = Field(..., ge=0.0, le=90.0)
    azimuth_deg: Optional[float] = Field(default=None, ge=-180.0, le=360.0)  # Convención PVGIS (0°=Sur); None si "-" en inclined_axis
    e_y_kwh_kwp: float = Field(..., gt=0.0)
    h_i_y_kwh_m2: float = Field(..., gt=0.0)
    sd_y_kwh_kwp: Optional[float] = Field(default=None, ge=0.0)
    loss_aoi_pct: float
    loss_spectral_pct: Optional[float] = None  # l_spec en outputs.totals[key] (puede venir como str o "N/A")
    loss_temp_irrad_pct: float
    loss_total_pct: float
    monthly: List[PvgisMonthlyEntry] = Field(..., min_length=12, max_length=12)


class PvgisVariableStats(BaseModel):
    """Estadísticas interanuales (MRcalc 2005–2023) para P50/P90 en Fase 3 (RF-022)."""
    variable_name: str  # "GHI", "GII_opt", "GII_design", "DNI"
    years_count: int = Field(..., ge=1)
    start_year: int
    end_year: int
    mean_kwh_m2_yr: float = Field(..., ge=0.0)
    std_kwh_m2_yr: float = Field(..., ge=0.0)
    std_pct: float = Field(..., ge=0.0)
    min_kwh_m2_yr: float = Field(..., ge=0.0)
    max_kwh_m2_yr: float = Field(..., ge=0.0)


class PvgisHorizonPoint(BaseModel):
    """Punto de perfil de horizonte DEM 360° (printhorizon) (RF-022)."""
    azimuth_deg: float = Field(..., ge=-180.0, le=360.0)
    horizon_height_deg: float = Field(..., ge=0.0, le=90.0)


class PvgisSolarResourceResult(BaseModel):
    """Consolidado de recurso solar PVGIS v5.3 y TMY 8760 h (RF-022)."""
    latitude_deg: float
    longitude_deg: float
    elevation_pvgis_m: Optional[float] = None
    radiation_db: str
    fixed_optimal: PvgisPvcalcSummary
    fixed_design: PvgisPvcalcSummary
    tracker_1axis: PvgisPvcalcSummary
    mrcalc_ghi: PvgisVariableStats
    mrcalc_gii_opt: PvgisVariableStats
    mrcalc_gii_design: PvgisVariableStats
    mrcalc_dni: PvgisVariableStats
    horizon_points_count: int = Field(..., gt=0)
    horizon_max_deg: float = Field(..., ge=0.0, le=90.0)
    horizon_mean_deg: float = Field(..., ge=0.0, le=90.0)
    horizon_profile: List[PvgisHorizonPoint] = Field(..., min_length=1)
    tmy_hours_count: int = Field(..., ge=8760, le=8760)
    tmy_file_path: str = "data/raw/phase2/pvgis/pvgis_tmy_8760h.json"
    raw_artifacts: List[RawLayerArtifact] = Field(..., min_length=6)


class GridAssetSummary(BaseModel):
    """Elemento eléctrico o expediente PV cercano medido en EPSG:25830 (RF-023)."""
    source: str  # "OSM" o "GVA_2601"
    asset_category: str  # "substation", "line_at", "line_mt", "pv_plant", "switching_center"
    stage_or_tag: str
    name: Optional[str] = None
    voltage_kv: Optional[float] = Field(default=None, ge=0.0)
    power_mw: Optional[float] = Field(default=None, ge=0.0)
    distance_m: float = Field(..., ge=0.0)


class EvacuationCorridorOption(BaseModel):
    """Corredor preliminar de evacuación y cruzamientos territoriales en EPSG:25830 (RF-023)."""
    option_id: str  # "MT_DISTRIBUTION" o "AT_SUBSTATION"
    target_description: str
    target_voltage_kv: Optional[float] = None
    line_length_m: float = Field(..., ge=0.0)
    corridor_buffer_m: float = Field(..., gt=0.0)
    corridor_area_m2: float = Field(..., ge=0.0)
    exceeds_phase1_2km_buffer: bool = False  # True si line_length_m > 2000.0 m (fuera del radio cubierto en Fase 1)
    crossed_phase1_layers: List[str] = Field(default_factory=list)
    crosses_canada_de_benabal_band: bool = False
    crosses_rn2000: bool = False
    crosses_forest_ivm_or_mfe: bool = False
    required_crossing_permits: List[str] = Field(default_factory=list)


class GridCapacityStatus(str, Enum):
    CONSULTA_PORTAL_REQUERIDA = "CONSULTA_PORTAL_REQUERIDA"
    VERIFICADA_ARCHIVO_LOCAL = "VERIFICADA_ARCHIVO_LOCAL"


class GridAndEvacuationResult(BaseModel):
    """Inventario de red eléctrica, expedientes GVA, capacidad Zero-Hallucination y evacuación (RF-023)."""
    crs: str = Field(default="EPSG:25830", pattern=r"^EPSG:25830$")
    osm_search_radius_m: float = Field(..., gt=0.0)
    gva_search_radius_m: float = Field(..., gt=0.0)
    osm_substations_count: int = Field(..., ge=0)
    osm_at_lines_count: int = Field(..., ge=0)
    osm_mt_lines_cables_count: int = Field(..., ge=0)
    gva_fv_counts_by_stage: Dict[str, int] = Field(default_factory=dict)
    nearest_osm_substation: Optional[GridAssetSummary] = None
    nearest_osm_at_line: Optional[GridAssetSummary] = None
    nearest_osm_mt_line: Optional[GridAssetSummary] = None
    nearest_gva_substation: Optional[GridAssetSummary] = None
    nearest_gva_line: Optional[GridAssetSummary] = None
    nearest_gva_expedientes: List[GridAssetSummary] = Field(default_factory=list)
    distribution_operator: str = "i-DE Redes Eléctricas Inteligentes (Iberdrola Distribución)"
    transmission_operator: str = "Red Eléctrica de España (REE)"
    capacity_status: GridCapacityStatus = GridCapacityStatus.CONSULTA_PORTAL_REQUERIDA
    available_capacity_mw: Optional[float] = Field(default=None, ge=0.0)
    capacity_note: str
    evacuation_mt_option: Optional[EvacuationCorridorOption] = None
    evacuation_at_option: Optional[EvacuationCorridorOption] = None
    grid_infra_geojson_path: str
    gva_fv_geojson_path: str
    evacuation_corridor_geojson_path: str
    raw_artifacts: List[RawLayerArtifact] = Field(default_factory=list)

    @model_validator(mode="after")
    def _enforce_zero_hallucination_capacity(self) -> "GridAndEvacuationResult":
        if (
            self.capacity_status == GridCapacityStatus.CONSULTA_PORTAL_REQUERIDA
            and self.available_capacity_mw is not None
        ):
            raise ValueError(
                "Política Zero-Hallucination violada: available_capacity_mw debe ser None "
                "cuando capacity_status == CONSULTA_PORTAL_REQUERIDA."
            )
        if (
            self.capacity_status == GridCapacityStatus.VERIFICADA_ARCHIVO_LOCAL
            and self.available_capacity_mw is None
        ):
            raise ValueError(
                "Inconsistencia en capacidad local: available_capacity_mw es obligatorio "
                "cuando capacity_status == VERIFICADA_ARCHIVO_LOCAL."
            )
        return self


class PreliminaryEnergyEstimate(BaseModel):
    """Estimación energética preliminar (layout x PVGIS) previa a pvlib Fase 3 (RF-024)."""
    layout_id: str
    power_kwp: float = Field(..., ge=0.0)
    power_kwac: float = Field(..., ge=0.0)
    specific_yield_kwh_kwp_yr: float = Field(..., ge=0.0)
    annual_energy_mwh_yr: float = Field(..., ge=0.0)
    capacity_factor_pct: float = Field(..., ge=0.0, le=100.0)
    interannual_sigma_pct: float = Field(..., ge=0.0)


class Gate2CriterionEvaluation(BaseModel):
    """Evaluación individual de criterio técnico en la matriz del Gate 2 (RF-024)."""
    criterion_name: str
    verdict: GateVerdict
    measured_value: str
    threshold_reference: str
    justification: str


class Gate2Assessment(BaseModel):
    """Matriz Gate 2 distinguiendo bloqueo regulatorio Fase 1 vs. viabilidad técnica Fase 2 (RF-024)."""
    inherited_phase1_verdict: GateVerdict
    inherited_phase1_net_free_area_m2: float = Field(..., ge=0.0)
    technical_phase2_verdict: GateVerdict
    overall_verdict: GateVerdict
    criteria: List[Gate2CriterionEvaluation] = Field(..., min_length=5, max_length=5)
    recommended_technical_option: str
    conditions_for_phase3: List[str] = Field(default_factory=list)
    summary_explanation: str


class Phase2Summary(BaseModel):
    """Contrato raíz exportado a data/processed/phase2_summary.json (RF-024, RF-025)."""
    phase: str = "SPEC-02-red-recurso-layout"
    cadastral_reference_20: str = Field(..., min_length=20, max_length=20)
    crs_metric: str = Field(default="EPSG:25830", pattern=r"^EPSG:25830$")
    parcel_geojson_path: str
    setbacks: SetbacksAnalysisResult
    layout_comparison: LayoutComparisonResult
    solar_resource: PvgisSolarResourceResult
    grid_and_evacuation: GridAndEvacuationResult
    preliminary_energy_estimates: List[PreliminaryEnergyEstimate] = Field(..., min_length=4, max_length=4)
    gate2: Gate2Assessment
    raw_manifest_path: str
    interactive_map_html_path: str
    didactic_report_md_path: str
```

---

## 3. Configuración YAML, Archivos Brutos, Contratos GeoJSON y Funciones Puras

### 3.0 Configuración YAML Literal (`T2.1`, 100 % Retrocompatible)

1. **Bloque añadido a `config/project_params.yaml`** (conservando intactos `project`, `technical_thresholds` y `financial_defaults`):
```yaml
engineering_phase2:
  module_model_reference: "Utility 580 Wp (144 half-cell, 2.278 x 1.134 m)"
  module_power_wp: 580.0
  module_length_m: 2.278
  module_width_m: 1.134
  module_gap_m: 0.02
  modules_per_string: 14
  fixed_structure_type: "FIXED_SOUTH_2V"
  fixed_modules_per_table: 14
  fixed_rows_per_table: 2
  fixed_cols_per_table: 7
  fixed_tilt_design_deg: 28.0
  fixed_azimuth_deg: 180.0
  solstice_window_start_h: 9.0
  solstice_window_end_h: 15.0
  tracker_structure_type: "TRACKER_1AX_NS_1V"
  tracker_modules_per_table: 14
  tracker_gcr: 0.38
  tracker_max_tilt_deg: 55.0
  tracker_axis_tilt_deg: 0.0
  tracker_axis_azimuth_deg: 180.0
  dc_ac_ratio_target: 1.20
  ct_pad_width_m: 6.0
  ct_pad_height_m: 4.0
  inter_table_aisle_m: 1.0
  pvgis_system_loss_pct: 14.0
  pvgis_raddatabase: "PVGIS-SARAH3"
  pvgis_start_year: 2005
  pvgis_end_year: 2023
  osm_search_radius_m: 15000.0
  osm_max_tile_deg: 0.08
  osm_min_tile_deg: 0.01
  gva_fv_search_radius_m: 20000.0
  corridor_buffer_m: 5.0
  max_evacuation_corridor_m: 15000.0
  optimal_power_kwp: 500.0
  gate2_thresholds:
    optimal_power_kwp: 500.0
    optimal_specific_yield_kwh_kwp: 1500.0
    min_acceptable_specific_yield_kwh_kwp: 1300.0
    optimal_mt_distance_m: 1000.0
    max_acceptable_mt_distance_m: 5000.0
    max_acceptable_substation_distance_m: 15000.0
    max_evacuation_corridor_m: 15000.0
```

2. **Claves añadidas a `config/wfs_wms_catalog.yaml`** (conservando intactas todas las claves de Fase 0 y Fase 1):
```yaml
services:
  # ... (catastro, ign_cnig, osm, miteco, iepnb_miteco existentes sin cambios) ...
  pvgis:
    base_url: "https://re.jrc.ec.europa.eu/api/v5_3/"
    pvcalc: "https://re.jrc.ec.europa.eu/api/v5_3/PVcalc"
    mrcalc: "https://re.jrc.ec.europa.eu/api/v5_3/MRcalc"
    printhorizon: "https://re.jrc.ec.europa.eu/api/v5_3/printhorizon"
    tmy: "https://re.jrc.ec.europa.eu/api/v5_3/tmy"
  gva_icv:
    # ... (wfs_infraestructura_verde, wfs_planeamiento, rest_*, layers_* existentes sin cambios) ...
    wfs_fotovoltaicas: "https://terramapas.icv.gva.es/2601_Fotovoltaicas"
```

### 3.1 Convención de Archivos Brutos (`data/raw/phase2/`), JSON Intermedios y GeoJSON (`EPSG:25830`)
- **Archivos brutos (`data/raw/phase2/`):**
  - PVGIS (`T2.4`):
    - `data/raw/phase2/pvgis/pvgis_pvcalc_fixed_optimal.json`
    - `data/raw/phase2/pvgis/pvgis_pvcalc_fixed_design.json`
    - `data/raw/phase2/pvgis/pvgis_pvcalc_tracker_1axis.json`
    - `data/raw/phase2/pvgis/pvgis_mrcalc_2005_2023.json`
    - `data/raw/phase2/pvgis/pvgis_printhorizon.json`
    - `data/raw/phase2/pvgis/pvgis_tmy_8760h.json`
  - OSM (`T2.5`):
    - `data/raw/phase2/osm/osm_tile_r{row}_c{col}[_sub{path}].json` (teselas `<= 0,08°`, subdivididas hasta `0,01°` ante `HTTP 400`)
    - `data/raw/phase2/osm/overpass_power_15km.json` (caché Overpass si se activa respaldo o en relectura)
  - GVA `2601_Fotovoltaicas` (`T2.5`):
    - `data/raw/phase2/gva_fv/wfs_2601_capabilities.xml`
    - `data/raw/phase2/gva_fv/wfs_<layer_key>.gml` (donde `<layer_key>` normaliza `:` y `.` a `_`, p. ej. `ms_Explotacion_Subestaciones`)
  - Capacidad local opcional (`T2.5`): `data/raw/phase2/capacity/` (CSV/JSON/XLSX si lo aporta el usuario)
  - Manifiesto unificado (`T2.6`): `data/raw/phase2/manifest_phase2.json`
- **Cuatro JSON intermedios procesados (producidos por `T2.2`–`T2.5` y consumidos de forma no destructiva por `T2.6`):**
  1. `data/processed/phase2_setbacks_summary.json` (`SetbacksAnalysisResult`, producido por `T2.2`)
  2. `data/processed/phase2_layout_comparison.json` (`LayoutComparisonResult`, producido por `T2.3`)
  3. `data/processed/phase2_pvgis_resource.json` (`PvgisSolarResourceResult`, producido por `T2.4`)
  4. `data/processed/phase2_grid_evacuation.json` (`GridAndEvacuationResult`, producido por `T2.5`)
- **Columnas mínimas en los GeoJSON procesados (`EPSG:25830`):**
  - `phase2_setbacks_epsg25830.geojson`: `["zone_type", "description", "area_m2", "area_ha", "geometry"]`
  - `phase2_net_b1_epsg25830.geojson` y `phase2_net_b2_epsg25830.geojson`: `["scenario_id", "part_id", "area_m2", "area_ha", "pct_of_parcel", "geometry"]`
  - `phase2_layout_*_epsg25830.geojson`: `["layout_id", "feature_role", "table_id", "row_index", "string_id", "n_modules", "power_kwp", "tilt_deg", "azimuth_deg", "geometry"]` (donde `feature_role` distingue `"SOLAR_TABLE"` y `"CT_INVERTER_PAD"`)
  - `phase2_grid_infra_epsg25830.geojson`: `["osm_id", "asset_category", "power_tag", "name", "voltage_kv", "distance_m", "geometry"]`
  - `phase2_gva_fv_epsg25830.geojson`: `["layer_name", "stage", "asset_category", "feature_name", "power_mw", "voltage_kv", "distance_m", "geometry"]`
  - `phase2_evacuation_corridor_epsg25830.geojson`: `["option_id", "feature_role", "target_description", "length_m", "corridor_area_m2", "crossed_layers", "geometry"]` (`feature_role` = `"LINE"` o `"CORRIDOR_BUFFER"`)

### 3.2 `src/fv_dani/engineering/setbacks.py` (`RF-020`)
- **Detección de dominio público viario en vecinos:** Selecciona automáticamente las parcelas vecinas cuya `cadastral_reference_14` contenga el subcódigo catastral de vial/camino `090xx` (patrón `r"090\d{2}$"`, p. ej. `12114A00209019`, o atributo explícito de vial), combinándolas con las geometrías viarias de `roads_12114A00200105_epsg25830.geojson` dentro de `default_setback_roads_m` (`Carretera de la Estación` a `3,82 m`).
- **`compute_net_envelopes_25830(...)` (función pura en `EPSG:25830`):**
  - Valida que todas las entradas tienen `CRS == EPSG:25830` (reproyecta o lanza `ValueError` si falta CRS).
  - Calcula `inner_after_boundary = _extract_polygonal(parcel_geom.buffer(-setback_boundaries_m))`, definiendo exactamente `boundary_excluded_area_m2 = area(parcel_geom) - area(inner_after_boundary)`.
  - Calcula `net_b1_geom = _extract_polygonal(inner_after_boundary.difference(road_exclusion))`, definiendo exactamente `road_excluded_area_m2 = area(inner_after_boundary) - area(net_b1_geom)` (exclusión adicional neta fuera de la banda perimetral de `5,0 m`, evitando doble conteo de forma que `parcel_gross_area_m2 - boundary_excluded_area_m2 - road_excluded_area_m2 == net_b1.net_area_m2`).
  - Extrae de `phase1_state_layers_epsg25830.geojson` (`mfe25_uso`) y `phase1_gva_layers_epsg25830.geojson` (`gva_forestal_mfe50_41`) la unión forestal `MFE25 ∪ MFE50` recortada a la parcela (`SetbacksAnalysisResult.mfe_union_area_m2` = solape bruto total dentro de la parcela; `mfe25_overlap_area_m2` y `mfe50_overlap_area_m2` individuales), y obtiene `net_b2_geom = _extract_polygonal(net_b1_geom.difference(mfe_union))`, donde `scenario_b2.mfe_forest_excluded_area_m2 = area(net_b1_geom) - area(net_b2_geom)`.
  - Si `net_b1_geom` o `net_b2_geom` queda vacío (`None` / `is_empty` / `area <= 0.0`), retorna `is_empty = True`, `net_area_m2 = 0.0` y exporta un GeoJSON válido con `0` entidades en `EPSG:25830`.
- **`run_setbacks_analysis(repo_root: Path) -> SetbacksAnalysisResult`** (persiste `data/processed/phase2_setbacks_summary.json` y los 3 GeoJSON).

### 3.3 `src/fv_dani/engineering/layout.py` (`RF-021`)
- **`compute_min_no_shading_pitch_m(latitude_deg: float, table_chord_m: float, tilt_deg: float, azimuth_deg: float = 180.0, start_hour: float = 9.0, end_hour: float = 15.0, step_hours: float = 0.25) -> SolsticeShadingAnalysis` (función matemática pura):**
  - Declinación del 21 de diciembre ($\delta = -23,44^\circ$); evalúa elevación solar $\alpha_s$ y azimut solar $\gamma_s$ en pasos de `15 min` en `[09:00, 15:00]` hora solar.
  - Exige estrictamente `min_solar_altitude_deg > 0.0` en toda la ventana (lanza `ValueError` si `alpha_s <= 0°` o `tilt_deg` fuera de `(0°, 90°)`).
  - Calcula $p(t) = L_{\text{chord}} \cdot \left(\cos\beta + \frac{\sin\beta}{\tan\alpha_s(t)} \cdot \max\left(0, \cos(\gamma_s(t) - \gamma_p)\right)\right)$ y toma el máximo en la ventana (`max_gcr_no_shading = table_chord_m / min_pitch_m`).
- **`compute_backtracking_critical_angle_deg(gcr: float) -> float` (función pura):**
  - Valida `0.0 < gcr <= 1.0` y devuelve $\arccos(\text{GCR})$ en grados (ángulo transversal solar a partir del cual los seguidores 1 eje activan *backtracking* para evitar sombreado mutuo).
- **`place_tables_in_envelope_25830(...)` (función pura en `EPSG:25830`):**
  - Ubica la reserva de Centro de Transformación / inversores (`6,0 × 4,0 m`) dentro del polígono neto lo más cerca posible del punto de acceso viario de Fase 0 y la descuenta (`usable_geom = net_geom.difference(ct_pad_geom)`; `usable_envelope_area_m2 = area(usable_geom)`). Si no cabe el CT, `ct_pad_placed = False`, `ct_pad_area_m2 = 0.0` y `usable_envelope_area_m2 = area(net_geom)`.
  - Fija `gcr = table_chord_m / pitch_m` (GCR geométrico nominal de diseño, válido incluso si `n_tables == 0`).
  - Exporta polígonos de mesa correspondientes a su **proyección horizontal en planta** (`table_width_ew_m × (table_chord_m * cos(tilt_deg))` en Fija `28°`; `module_length_m × table_length_ns_m` en Seguidor horizontal `0°`), definiendo `table_footprint_area_m2` como la suma de áreas de esa proyección horizontal en planta.
  - Barre filas E-W (Fija `2V`, probando desplazamientos de fase en `Y` cada `0,5 m`) o columnas N-S (Seguidor `1V`, probando desplazamientos de fase en `X` cada `0,5 m`), verificando `table.within(usable_geom)` y respetando `inter_table_aisle_m = 1,0 m`. Para `TRACKER_1AX_NS_1V`, registra `tilt_deg = 0.0` (eje horizontal), `azimuth_deg = 180.0` (eje N-S) y `tracker_max_tilt_deg = 55.0`.
  - Ajusta a número entero de strings completos (`n_modules == n_strings * modules_per_string`), calcula `power_kwp`, `power_mwp`, `power_kwac = power_kwp / dc_ac_ratio_target`, `power_mwac`, `dc_ac_ratio` (`0.0` si `power_kwac == 0.0`) y `power_density_mwp_per_ha`.
- **Regla determinista de `recommended_layout_id`:** Prioriza la envolvente `"B2"` (respetuosa con el pinar MFE) si al menos una alternativa `B2_*` tiene `n_tables > 0`; en caso contrario evalúa `"B1"`. Dentro de la envolvente seleccionada elige la de mayor `power_kwp`, resolviendo empates a favor de `"FIXED"` sobre `"TRACKER"`.
- **`run_layout_sizing(repo_root: Path) -> LayoutComparisonResult`** (persiste `data/processed/phase2_layout_comparison.json` y los 4 GeoJSON).

### 3.4 `src/fv_dani/engineering/pvgis_client.py` (`RF-022`)
- **Parámetros exactos de consulta PVGIS v5.3 (`PVGIS-SARAH3`, `usehorizon=1`, `outputformat=json`) y convención de azimut:**
  - *Convención:* En PVGIS `aspect=0°` equivale al **Sur** (`-90°` Este, `+90°` Oeste), mientras que en `layout.py` el rumbo brújula usa **`180°` = Sur** (`0°` Norte). En `inclined_axis`, `inputs.mounting_system.inclined_axis.azimuth.value` puede venir como `"-"` (se normaliza a `azimuth_deg = None`).
  - `fixed_optimal`: `PVcalc` con `lat, lon, peakpower=1, loss=14, pvtechchoice=crystSi, mountingplace=free, raddatabase=PVGIS-SARAH3, usehorizon=1, optimalangles=1, outputformat=json`.
  - `fixed_design`: `PVcalc` con `lat, lon, peakpower=1, loss=14, pvtechchoice=crystSi, mountingplace=free, raddatabase=PVGIS-SARAH3, usehorizon=1, angle=28, aspect=0, outputformat=json`.
  - `tracker_1axis`: `PVcalc` con `lat, lon, peakpower=1, loss=14, pvtechchoice=crystSi, mountingplace=free, raddatabase=PVGIS-SARAH3, usehorizon=1, inclined_axis=1, inclined_axisangle=0, outputformat=json`.
  - `mrcalc`: `MRcalc` con `lat, lon, horirrad=1, optrad=1, selectrad=1, angle=28, aspect=0, mr_dni=1, startyear=2005, endyear=2023, raddatabase=PVGIS-SARAH3, usehorizon=1, outputformat=json`.
  - `printhorizon`: `printhorizon` con `lat, lon, outputformat=json`.
  - `tmy`: `tmy` con `lat, lon, usehorizon=1, outputformat=json` (almacenado en `data/raw/phase2/pvgis/pvgis_tmy_8760h.json`).
- **Parsers puros (100 % offline testeables):**
  - `parse_pvgis_pvcalc_json(payload: dict, config_id: str, mounting_key: str) -> PvgisPvcalcSummary`: lee `outputs.totals[mounting_key]` (`mounting_key = "fixed"` o `"inclined_axis"`) y `outputs.monthly[mounting_key]` (exigiendo `12` meses). Extrae `E_y`, `H(i)_y`, `SD_y` y las pérdidas `l_aoi`, `l_spec`, `l_tg`, `l_total` directamente desde `outputs.totals[mounting_key]`, parseando de forma segura cadenas numéricas o `"N/A"`/`None` (`loss_spectral_pct = None` si `"N/A"`).
  - `parse_pvgis_mrcalc_json(payload: dict) -> tuple[PvgisVariableStats, PvgisVariableStats, PvgisVariableStats, PvgisVariableStats]`: agrupa los 12 meses de cada año (`2005–2023`) en totales anuales de `H(h)_m` (`GHI`), `H(i_opt)_m` (`GII_opt`), `H(i)_m` (`GII_design`) y `Hb(n)_m` (`DNI`), calculando media, desviación estándar muestral (`ddof=1`), `std_pct`, mínimo y máximo.
  - `parse_pvgis_horizon_json(payload: dict) -> list[PvgisHorizonPoint]`
  - `parse_pvgis_tmy_json(payload: dict) -> list[dict]`: valida exactamente `8.760` horas en `outputs.tmy_hourly`.
- **Cliente con caché atómica + `SHA-256`:**
  - `run_pvgis_resource_assessment(repo_root: Path, force_refresh: bool = False) -> PvgisSolarResourceResult`: si existen los 6 ficheros JSON en `data/raw/phase2/pvgis/` y `force_refresh=False`, lee desde disco sin red, fija `tmy_file_path = "data/raw/phase2/pvgis/pvgis_tmy_8760h.json"`, recalcula sus `SHA-256` y persiste `data/processed/phase2_pvgis_resource.json`.

### 3.5 `src/fv_dani/engineering/grid_evacuation.py` (`RF-023`)
- **`generate_bbox_tiles_4326(bbox_4326: Sequence[float], max_tile_deg: float = 0.08) -> List[Tuple[float, float, float, float]]`:** calcula el BBOX desde `parcel_bounds ± 15.000 m` en `EPSG:25830` convertido a `EPSG:4326` y genera la rejilla de teselas `<= 0,08°`.
- **Resiliencia OSM `map.json` + Overpass + Caché offline:** Si `map.json` devuelve **`HTTP 400` (>50.000 nodos en la tesela)**, subdivide recursivamente la tesela en 4 cuadrantes hasta un tamaño mínimo de `0,01°`; ante error persistente, `HTTP 429` o timeout activa el respaldo **Overpass API** (`[out:json][timeout:25];(nwr["power"="substation"](s,w,n,e);way["power"~"^(line|minor_line|cable)$"](s,w,n,e););out body geom;`) persistiendo `data/raw/phase2/osm/overpass_power_15km.json`. Con `force_refresh=False`, si existen teselas completas cacheadas o `overpass_power_15km.json` válido en disco, lee desde caché sin realizar llamadas de red.
- **`parse_voltage_kv(raw_voltage: Any) -> Optional[float]` y clasificación MT/AT:** Soporta formatos `"20000"`, `"132000;66000"`, `"20 kV"`, extrayendo la tensión máxima en `kV`. Clasifica `line_mt` si `power in ("minor_line", "cable")` o (`voltage_kv is not None and voltage_kv < 66.0`), y `line_at` en caso contrario.
- **`parse_osm_power_elements(elements: Sequence[Dict[str, Any]], parcel_geom_25830: BaseGeometry, radius_m: float = 15000.0) -> gpd.GeoDataFrame`:** reproyecta a `EPSG:25830`, deduplica por `(type, id)`, calcula `distance_m` euclídea y filtra estrictamente `distance_m <= 15.000 m`.
- **`discover_gva_fotovoltaicas_layers(capabilities_xml: bytes) -> List[str]`:** extrae **todos** los `<FeatureType><Name>` del `GetCapabilities` cacheado en `wfs_2601_capabilities.xml` (respetando `force_refresh`), normaliza el fichero local `wfs_<layer_key>.gml` (`:` y `.` -> `_`), descarga vía `fetch_wfs_gml_layer` / `parse_mapserver_gml_to_gdf` (`ogc_clients.py`) y filtra en `EPSG:25830` con `distance_m <= 20.000 m`.
- **`evaluate_evacuation_corridors_25830(...)`:** genera segmento rectilíneo y corredor buffer (`5 m`) en `EPSG:25830` hacia el entronque MT más próximo (`MT_DISTRIBUTION`) y hacia la subestación más próxima (`AT_SUBSTATION`), cruzando contra las capas de Fase 1 (`2.000 m` de radio cubierto en `phase1_state_layers` y `phase1_gva_layers`, y `1.000 m` en `roads_*`). Marca **`exceeds_phase1_2km_buffer = (line_length_m > 2000.0)`** para evitar falsas certezas fuera de `2 km` (*Zero-Hallucination*).
- **`ingest_local_capacity_file_if_present(capacity_dir: Path) -> ...`:** sin archivo local retorna `CONSULTA_PORTAL_REQUERIDA` + `available_capacity_mw=None`; si existe archivo oficial CSV/JSON/XLSX válido retorna `VERIFICADA_ARCHIVO_LOCAL` + `available_capacity_mw >= 0.0` y su `RawLayerArtifact`.
- **`run_grid_and_evacuation_analysis(repo_root: Path, force_refresh: bool = False) -> GridAndEvacuationResult`** (persiste `data/processed/phase2_grid_evacuation.json` y los 3 GeoJSON).

### 3.6 `src/fv_dani/engineering/gate2_matrix.py` (`RF-024`)
- **`compute_preliminary_energy_estimates(layout_comparison: LayoutComparisonResult, solar_resource: PvgisSolarResourceResult) -> List[PreliminaryEnergyEstimate]`:**
  - Escenarios `FIXED`: usan `solar_resource.fixed_design.e_y_kwh_kwp` y `solar_resource.mrcalc_gii_design.std_pct`.
  - Escenarios `TRACKER`: usan `solar_resource.tracker_1axis.e_y_kwh_kwp` y `solar_resource.mrcalc_gii_opt.std_pct`.
  - `annual_energy_mwh_yr = (power_kwp * specific_yield_kwh_kwp_yr) / 1000.0`.
  - `capacity_factor_pct = ((annual_energy_mwh_yr * 1000.0) / (power_kwp * 8760.0)) * 100.0` calculado sobre la potencia DC pico `power_kwp` (`0.0` si `power_kwp == 0.0`).
- **`evaluate_gate2_matrix(...) -> Gate2Assessment`:**
  - *Criterio 1 (Capacidad tras Retranqueos):* evalúa `max(power_kwp)` de los 4 layouts (reportando también el `recommended_layout`). `NO_GO` si `<= 0.0`; `CONDICIONADO` si `< 500.0 kWp`; `GO` si `>= 500.0 kWp`.
  - *Criterio 2 (Recurso Solar PVGIS):* evalúa `E_y` de la tecnología del `recommended_layout` (`>= 1500 -> GO`, `1300..1500 -> CONDICIONADO`, `< 1300 -> NO_GO`).
  - *Criterio 3 (Proximidad a Red):* `GO` si línea MT o subestación `<= 1000 m`; `CONDICIONADO` si línea MT `<= 5000 m`, subestación `<= 15000 m` o únicamente línea AT `<= 5000 m` (requiere subestación/transformación); `NO_GO` si no hay infraestructura en `15000 m`.
  - *Criterio 4 (Impacto Corredor Evacuación):* evalúa el corredor principal (`evacuation_mt_option` si existe, si no `evacuation_at_option`) frente a `max_evacuation_corridor_m = 15000.0`. `NO_GO` si es `None` o `line_length_m > 15000.0`; `CONDICIONADO` si hay cruzamientos o `exceeds_phase1_2km_buffer == True`; `GO` si `0` cruzamientos y `<= 2000.0 m`.
  - *Criterio 5 (Capacidad Acceso `i-DE` / `REE`):* usa `required_mwac = recommended_layout.power_mwac`. `CONDICIONADO` si `CONSULTA_PORTAL_REQUERIDA`; `GO` si `VERIFICADA_ARCHIVO_LOCAL` y `available_capacity_mw >= required_mwac`; `NO_GO` en caso contrario.
- **`run_gate2_evaluation(repo_root: Path, force_refresh: bool = False) -> Phase2Summary`:** lee de forma no destructiva `phase0_summary.json`, `phase1_summary.json` y los 4 JSON intermedios (`phase2_setbacks_summary.json`, `phase2_layout_comparison.json`, `phase2_pvgis_resource.json`, `phase2_grid_evacuation.json`), consolida `manifest_phase2.json` (`SHA-256` únicos) y exporta `data/processed/phase2_summary.json`.

### 3.7 `src/fv_dani/engineering/phase2_reporting.py` (`RF-025`)
- **`render_phase2_map(phase2_summary: Phase2Summary, repo_root: Path) -> Path`:** carga geometrías procesadas de Fase 2 en `EPSG:25830` y carga adicionalmente `MFE` (`phase1_state_layers_epsg25830.geojson` / `phase1_gva_layers_epsg25830.geojson`), `Cañada de Benabal` (`phase1_drove_roads_bands_epsg25830.geojson`) y `RN2000` (`phase1_state_layers_epsg25830.geojson`) como **referencias opcionales** (`required=False`, tolerando su ausencia en tests unitarios sobre `tmp_path`), reproyectando a `EPSG:4326` únicamente al entregar a Folium (sin cálculos métricos en 4326) para generar `reports/maps/02_red_recurso_layout.html`.
- **`generate_phase2_didactic_report(phase0_summary: Phase0Summary, phase1_summary: Phase1Summary, phase2_summary: Phase2Summary, repo_root: Path) -> Path`:** genera `reports/02_informe_fase2.md` con trazabilidad numérica 100 % a `phase2_summary.json`.

---

## 4. Decisiones Técnicas y Alternativas Descartadas

1. **Desacoplamiento paralelo de `T2.2->T2.3`, `T2.4` y `T2.5` con convergencia en `T2.6`:**
   - *Decisión:* `layout.py` usa la inclinación de diseño (`28°` de `project_params.yaml`) en lugar de esperar a la respuesta HTTP de `PVGIS` (`~38°`), mientras `pvgis_client.py` simula tanto la inclinación óptima como la de diseño (`28°`) y `gate2_matrix.py` cruza ambos resultados.
   - *Alternativa descartada:* Hacer que `layout.py` llame o lea directamente a `pvgis_client.py`, lo cual serializaría innecesariamente el desarrollo de layout y recurso solar e impediría el paralelismo de implementación.
2. **Inclinación de diseño `28°` (`25°–30°`) + bloques modulares de `14` módulos (`1.000/1.100 V`) para parcela estrecha:**
   - *Decisión:* Configurar mesas compactas de `14` módulos (`2×7` en Fija `2V` y `1×14` en Seguidor `1V`, `1` string completo de ~`714 V Voc`) con inclinación fija `28°`, evaluando también geométricamente la inclinación óptima PVGIS (`~38°`) como referencia comparativa.
   - *Alternativa descartada:* Forzar seguidores de `28` módulos (`> 32 m` de longitud N-S), que físicamente no cabrían en el ancho útil NW-SE de esta parcela diagonal (`~21–27 m` tras retranqueos), arrojando `0` seguidores y ocultando la comparativa didáctica Fija vs. Seguidor.
3. **Descubrimiento dinámico (`GetCapabilities` cacheado) para `GVA 2601_Fotovoltaicas` + reutilización de `ogc_clients.py`:**
   - *Decisión:* Cachear `GetCapabilities` en `data/raw/phase2/gva_fv/wfs_2601_capabilities.xml`, extraer los nombres exactos de capas `ms:LocalizacionExpedientes`, `Explotacion.*`, `AAConstruccion.*`, `AAPrevia.*` y `Tramitacion.*` y descargarlas mediante `fetch_wfs_gml_layer` / `parse_mapserver_gml_to_gdf` sin modificar `ogc_clients.py`.
   - *Alternativa descartada:* Hardcodear sufijos de capas GVA no verificados o duplicar el parser GML dentro de `engineering/`, lo que rompería *Zero-Hallucination* o duplicaría lógica ya probada.
4. **Teselado OSM `map.json` (`<= 0,08°`) con subdivisión recursiva ante `HTTP 400`, respaldo Overpass API y caché offline:**
   - *Decisión:* Dividir la caja de `15 km` en teselas de `<= 0,08°` contra `api/0.6/map.json` (subdividiendo recursivamente en 4 cuadrantes hasta `0,01°` si `HTTP 400` supera 50.000 nodos) cacheando cada tesela con `SHA-256`, con conmutación automática a Overpass API ante fallo/`429`/timeout.
   - *Alternativa descartada:* Una sola petición gigante a `map.json` (rechazada por el límite de área `0,25 deg²` o >50.000 nodos) o depender únicamente de Overpass (propenso a *rate-limits* en consultas de radio amplio).
5. **Doble veredicto explícito en `Gate2Assessment` + Política Zero-Hallucination de capacidad:**
   - *Decisión:* Separar `inherited_phase1_verdict` (`NO_GO`) de `technical_phase2_verdict` (`GO`/`CONDICIONADO`/`NO_GO`), manteniendo `available_capacity_mw = None` bajo `CONSULTA_PORTAL_REQUERIDA` salvo archivo oficial local.
   - *Alternativa descartada:* Mezclar el bloqueo regulatorio de Fase 1 dentro de los criterios técnicos de Fase 2 (ocultaría si el recurso solar y la red son buenos) o estimar MW libres heurísticamente a partir de líneas cercanas.

---

## 5. Estrategia de Tests (`pytest` + `@pytest.mark.rf`)

- **Tests unitarios deterministas (100 % sin red):**
  - `T2.1`: Compatibilidad retroactiva de `audit_harness` y claves Fase 0/1 en ambos YAML; validación de todos los contratos Fase 2 en `schemas.py` (validador simétrico en `GridAndEvacuationResult`: rechazo de `available_capacity_mw != None` cuando `CONSULTA_PORTAL_REQUERIDA` y de `available_capacity_mw is None` cuando `VERIFICADA_ARCHIVO_LOCAL`; consistencia de `power_kwp`, `power_mwp`, `power_mwac` y `dc_ac_ratio`; `tmy_hours_count == 8760`).
  - `T2.2` (`RF-020`): Retranqueo B1 (`boundary_excluded_area_m2` + `road_excluded_area_m2` sin doble conteo), detección de viales `090xx` y resta MFE B2 sobre parcela sintética; **caso límite de polígono neto vacío** cuando los retranqueos superan el ancho de la parcela; detección de entrada en `EPSG:4326`.
  - `T2.3` (`RF-021`): Fórmula exacta de *pitch* el 21 de diciembre (`09:00–15:00` hora solar), rechazo explícito si **ángulo solar mínimo `<= 0°`** (latitud polar), cálculo de *backtracking* crítico, huella horizontal proyectada en planta, `gcr > 0` y `ct_pad` (`6 × 4 m`), regla determinista de `recommended_layout_id`, y caso límite de `0` mesas en envolvente vacía.
  - `T2.4` (`RF-022`): Parsers puros de `PVcalc` (`outputs.totals.fixed` vs. `outputs.totals.inclined_axis`, `l_spec` como string o `"N/A"`, `azimuth="-"` en `inclined_axis`), `MRcalc` (`std` interanual), `printhorizon` y `TMY` (`8.760` horas vs. truncado); caché `SHA-256` offline y fallo explícito ante HTTP `>= 400`/HTML/error JSON.
  - `T2.5` (`RF-023`): Generador de teselas `<= 0,08°`, subdivisión recursiva ante `HTTP 400` hasta `0,01°`, `parse_voltage_kv` (`"132000;66000"`, `"20 kV"`) y clasificación MT/AT, parser OSM en `EPSG:25830` con caché offline y respaldo Overpass, `discover_gva_fotovoltaicas_layers` sobre XML mock, cruce de corredor con `Cañada de Benabal` y `exceeds_phase1_2km_buffer`, e ingesta/rechazo de capacidad local.
  - `T2.6` (`RF-024`): Fórmulas de `PreliminaryEnergyEstimate` (`fixed_design` vs. `tracker_1axis`, `capacity_factor_pct` sobre `power_kwp`), matriz Gate 2 en `GO`, `CONDICIONADO` y `NO_GO` (incluyendo layout `0 kWp` y `max_evacuation_corridor_m = 15000 m`), más lectura no destructiva.
  - `T2.7` (`RF-025`): Renderizado HTML sin cálculos métricos en `4326` tolerando ausencia opcional de GeoJSON Fase 1 en `tmp_path` y generación de `02_informe_fase2.md` con capas vacías toleradas.
- **Tests de integración con datos reales en `data/raw/phase2/` y `data/processed/`:**
  - Validan `phase2_summary.json` contra `Phase2Summary`, `manifest_phase2.json` (`SHA-256`), `TMY` de `8.760` horas, CRS `EPSG:25830` en todos los GeoJSON de salida, `reports/maps/02_red_recurso_layout.html` y `reports/02_informe_fase2.md`, además de la suite completa Fase 0 + Fase 1 + Fase 2 sin regresiones.
