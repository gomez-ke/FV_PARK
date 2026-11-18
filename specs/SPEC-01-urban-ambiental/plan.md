# Plan Técnico de Implementación — `SPEC-01-urban-ambiental`

## 1. Arquitectura de Módulos y Trazabilidad de Requisitos (`RF`)

La Fase 1 introduce el subpaquete `src/fv_dani/regulatory/` con módulos desacoplados que permiten la **ejecución paralela real de `T1.2` (Estatal) y `T1.3` (GVA)** tras completar `T1.1`, convergiendo de forma no destructiva en `T1.4` (`gate1_matrix.py`) y `T1.5` (`phase1_reporting.py`). Se preserva el 100 % de los contratos y módulos de Fase 0.

| Módulo / Archivo | Responsabilidad Principal | Requisitos Cubiertos |
| :--- | :--- | :--- |
| `src/fv_dani/schemas.py` | Contratos Pydantic v2 de Fase 1 (conservando intactos los modelos de Fase 0), validadores de balance superficial y unidades explícitas. | `RF-010` a `RF-014` |
| `src/fv_dani/regulatory/__init__.py` | Inicializa el subpaquete exclusivamente con docstring y `__all__: list[str] = []` (sin re-exportar funciones de `T1.2`–`T1.5`, garantizando aislamiento de `T1.1`). | Infraestructura base |
| `src/fv_dani/regulatory/ogc_clients.py` | Clientes HTTP con reintentos, cálculo `SHA-256`, persistencia en `data/raw/phase1/` y parsers puros para GeoJSON (GeoServer MITECO/IEPNB), GML WFS 1.1.0 (ICV `terramapas`), Esri JSON (ICV ArcGIS REST con paginación) y WMS `GetFeatureInfo`. | `RF-010`, `RF-011`, `RF-012` |
| `src/fv_dani/regulatory/state_screening.py` | Cruce espacial estatal en `EPSG:25830` (`2.000 m`): Biodiversidad (`RN2000`, `ENP`, `IBAs`), Montes (`propiedad_montes_2025`, `mfe25:mfe25_uso`), Sensibilidad MITECO (`WMS` + `WFS`), Hidrología (`DPH`, `SNCZI`, `rios_mdt100`) y Vías Pecuarias (`rgvp_2024` + ICV `MapServer/9` + banda legal y comprobación de `Cañada de Benabal`). | `RF-010`, `RF-011` |
| `src/fv_dani/regulatory/gva_screening.py` | Cruce espacial **100 % autónomo** de capas GVA/ICV en `EPSG:25830` (`2.000 m`): Planeamiento (`0702_Planeamiento`), Infraestructura Verde y PATFOR (`0701_InfraestructuraVerde`), REST Forestal (`MapServer/25`, `/49`, `/41`), PATRICOVA (`MapServer/4..10`, `/3`) y verificación autonómica de la subparcela `b` (`PINAR MADERABLE`, `1.402 m²`). | `RF-012` |
| `src/fv_dani/regulatory/gate1_matrix.py` | Lectura no destructiva de los resultados de `T1.2` y `T1.3`, combinación forestal estatal + GVA, evaluación EIA (`Ley 21/2013` + `RD 445/2023`) y valenciana (`DL 14/2020` + `Ley 6/2024` + `PATFOR`), unión geométrica poligonal (`unary_union`) sin doble conteo, `manifest_phase1.json` y `phase1_summary.json`. | `RF-013` |
| `src/fv_dani/regulatory/phase1_reporting.py` | Mapa web interactivo (`reports/maps/01_afecciones_ambientales.html`, leyendo la parcela desde `phase1_summary.parcel_geojson_path` y reproyectando a `EPSG:4326` solo para vista) e informe didáctico obligatorio (`reports/01_informe_fase1.md`). | `RF-014` |

---

## 2. Contratos de Datos Exactos (`src/fv_dani/schemas.py`)

Se conservan sin modificación todos los modelos y funciones de Fase 0 (`GateVerdict`, `HarnessAuditResult`, ..., `Phase0Summary`, `audit_harness`) y se añaden:

```python
from enum import Enum
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field, model_validator


class EiaCategory(str, Enum):
    ORDINARIA_ANEXO_I = "EIA_ORDINARIA_ANEXO_I"
    SIMPLIFICADA_ANEXO_II = "EIA_SIMPLIFICADA_ANEXO_II"
    EXENTA_UMBRAL_ESTATAL = "EXENTA_UMBRAL_ESTATAL"


class RestrictionSeverity(str, Enum):
    HARD_EXCLUSION = "HARD_EXCLUSION"
    CONDITIONAL = "CONDITIONAL"
    NONE = "NONE"


class RawLayerArtifact(BaseModel):
    """Registro de trazabilidad Zero-Hallucination de cada descarga bruta en data/raw/phase1/."""
    layer_key: str
    layer_name: str
    source_agency: str  # "MITECO", "IEPNB", "GVA_ICV"
    service_type: str   # "WFS_GEOJSON", "WFS_GML", "ARCGIS_REST", "WMS_GETFEATUREINFO"
    endpoint_url: str
    raw_file_path: str
    sha256: str = Field(..., min_length=64, max_length=64)
    downloaded_at_utc: str
    http_status: int = Field(..., ge=200, lt=400)
    feature_count: int = Field(..., ge=0)


class WmsSensitivitySample(BaseModel):
    """Muestra puntual WMS GetFeatureInfo sobre la parcela en EPSG:25830 (RF-010)."""
    sample_label: str
    x_epsg25830: float
    y_epsg25830: float
    status: str = Field(default="OK", pattern=r"^(OK|NODATA)$")
    gray_index: Optional[int] = Field(default=None, ge=0, le=4)
    class_label: str
    sensitivity_index_value: Optional[float] = None


class MitecoSensitivityResult(BaseModel):
    """Evaluación consolidada de Sensibilidad Ambiental Fotovoltaica MITECO (RF-010)."""
    worst_gray_index: Optional[int] = Field(default=None, ge=0, le=4)
    worst_class_label: str
    sensitivity_index_max: Optional[float] = None
    samples: List[WmsSensitivitySample] = Field(..., min_length=1)
    exclusion_indicators_intersecting: List[str] = Field(default_factory=list)
    weighted_indicators_intersecting: List[str] = Field(default_factory=list)
    verdict: GateVerdict
    note: str


class LayerScreeningResult(BaseModel):
    """Resultado métrico del cruce espacial de una capa oficial en EPSG:25830 (RF-010/011/012)."""
    layer_key: str
    layer_name: str
    source_agency: str
    category: str
    crs: str = Field(default="EPSG:25830", pattern=r"^EPSG:25830$")
    search_buffer_m: float = Field(..., gt=0.0)
    features_in_buffer_count: int = Field(..., ge=0)
    intersects: bool
    affected_area_m2: float = Field(..., ge=0.0)
    affected_area_ha: float = Field(..., ge=0.0)
    affected_pct: float = Field(..., ge=0.0, le=100.0)
    min_distance_m: Optional[float] = Field(default=None, ge=0.0)
    restriction_severity: RestrictionSeverity
    verdict: GateVerdict
    intersecting_attributes: List[Dict[str, Any]] = Field(default_factory=list)
    nearby_attributes: List[Dict[str, Any]] = Field(default_factory=list)
    raw_artifact_paths: List[str] = Field(default_factory=list)


class DroveRoadEvaluation(BaseModel):
    """Análisis detallado de una vía pecuaria y su banda de protección legal en EPSG:25830 (RF-011)."""
    name: str
    source_layer: str
    category: str  # "Cañada", "Cordel", "Vereda", "Colada", "Otros"
    legal_width_m: float = Field(..., ge=0.0)
    half_buffer_applied_m: float = Field(..., ge=0.0)
    geometry_type_official: str
    distance_to_official_geom_m: float = Field(..., ge=0.0)
    distance_to_legal_band_m: float = Field(..., ge=0.0)
    official_geom_intersects_parcel: bool
    legal_band_intersects_parcel: bool
    band_affected_area_m2: float = Field(..., ge=0.0)
    band_affected_area_ha: float = Field(..., ge=0.0)
    is_canada_de_benabal: bool = False
    legal_status_note: str


class StateScreeningResult(BaseModel):
    """Consolidado de cruces estatales MITECO/IEPNB y Vías Pecuarias CV (RF-010, RF-011)."""
    crs: str = Field(default="EPSG:25830", pattern=r"^EPSG:25830$")
    search_buffer_m: float = Field(default=2000.0, gt=0.0)
    miteco_sensitivity: MitecoSensitivityResult
    sensitivity_indicator_layers: List[LayerScreeningResult]  # ea_indicador_excl_ftv, ea_indicador_pond_ftv
    biodiversity_and_forest_layers: List[LayerScreeningResult]  # RN2000, ENP, IBAs, propiedad_montes, mfe25_uso
    hydrology_layers: List[LayerScreeningResult]  # DPH_Deslindado, DPH_Estimado, ZFP, q10, q100, q500, rios_mdt100
    drove_road_layers: List[LayerScreeningResult]  # rgvp_2024, icv_vias_pecuarias_9
    drove_roads_detected: List[DroveRoadEvaluation] = Field(default_factory=list)
    canada_de_benabal_verified: bool
    benabal_band_overlap_m2: float = Field(default=0.0, ge=0.0)
    canada_de_benabal_summary: str
    raw_artifacts: List[RawLayerArtifact]
    state_layers_geojson_path: str
    drove_roads_bands_geojson_path: str


class SubparcelForestryCheck(BaseModel):
    """Verificación autonómica GVA de la subparcela catastral 'b' (PINAR MADERABLE) (RF-012)."""
    subparcel_code: str = "b"
    cadastral_crop_code: str = "MM"
    cadastral_crop_description: str = "PINAR MADERABLE"
    cadastral_area_m2: float = Field(..., gt=0.0)
    cadastral_area_ha: float = Field(..., gt=0.0)
    tfepatfor_affected_area_m2: float = Field(..., ge=0.0)
    ivm_montes_affected_area_m2: float = Field(..., ge=0.0)
    ivr_montes_affected_area_m2: float = Field(..., ge=0.0)
    montes_conselleria_affected_area_m2: float = Field(..., ge=0.0)
    masas_forestales_affected_area_m2: float = Field(..., ge=0.0)
    mfe50_forest_affected_area_m2: float = Field(..., ge=0.0)
    union_gva_forest_inside_parcel_m2: float = Field(..., ge=0.0)
    union_gva_forest_inside_parcel_ha: float = Field(..., ge=0.0)
    official_forestry_classification: str
    forestry_species_or_type: Optional[str] = None
    scale_discrepancy_warning: bool
    legal_implication_summary: str


class GvaScreeningResult(BaseModel):
    """Consolidado de cruces autonómicos ICV/GVA Comunitat Valenciana (RF-012, 100% desacoplado de T1.2)."""
    crs: str = Field(default="EPSG:25830", pattern=r"^EPSG:25830$")
    search_buffer_m: float = Field(default=2000.0, gt=0.0)
    municipality_planning_classification: str
    municipality_planning_zonification: str
    planning_layers: List[LayerScreeningResult]  # Clasificacion, Zonificacion, IVM.Planeamiento, IVM.Agricolas, IVM.Urbano
    forest_and_green_infra_layers: List[LayerScreeningResult]  # IVR.TFEPATFOR, IVM.Montes, IVR.Montes, REST 25, 49, 41
    biodiversity_flood_and_wetlands_layers: List[LayerScreeningResult]  # IVM.RN2000, IVM.ENP, IVM.Humedales, IVR.Inundacion, PATRICOVA 4..10, Cauces 3
    heritage_and_landscape_layers: List[LayerScreeningResult]  # IVM.CulturalPol, BIC.Entornos, IVM.PaisajePol, IVM.ConectoresPol, IVR.CorredoresTerritoriales
    subparcel_b_forestry_check: SubparcelForestryCheck
    raw_artifacts: List[RawLayerArtifact]
    gva_layers_geojson_path: str


class EiaAssessment(BaseModel):
    """Encuadre de Evaluación de Impacto Ambiental (Ley 21/2013 + RD 445/2023) (RF-013)."""
    applicable_law: str = "Ley 21/2013 modificada por RD 445/2023"
    gross_parcel_area_ha: float = Field(..., gt=0.0)
    net_free_area_ha: float = Field(..., ge=0.0)
    eia_category: EiaCategory
    rn2000_or_enp_direct_overlap: bool
    annex_iii_sensitivity_triggered: bool
    justification: str


class ValencianRegulatoryAssessment(BaseModel):
    """Evaluación normativa combinada (estatal montes + CV) en Gate 1 (RF-013)."""
    applicable_framework: str = (
        "Decreto-ley 14/2020 modificado por Ley 6/2024, PATFOR (D 58/2013), "
        "Ley 3/1993 Forestal CV, Ley 3/2014 Vías Pecuarias y PATRICOVA"
    )
    state_montes_publicos_affected_area_m2: float = Field(default=0.0, ge=0.0)
    state_mfe25_forest_affected_area_m2: float = Field(default=0.0, ge=0.0)
    combined_forest_union_area_m2: float = Field(default=0.0, ge=0.0)
    snu_municipal_10pct_rule_note: str
    urban_compatibility_verdict: GateVerdict
    forestry_patfor_verdict: GateVerdict
    sector_authorizations_required: List[str] = Field(default_factory=list)
    justification: str


class Gate1CriterionEvaluation(BaseModel):
    """Evaluación individual de un criterio en la matriz del Gate 1 (RF-013)."""
    criterion_name: str
    verdict: GateVerdict
    measured_value: str
    threshold_or_legal_reference: str
    justification: str


class Gate1Assessment(BaseModel):
    """Matriz final Gate 1 y balance de superficie libre tras exclusiones (RF-013)."""
    overall_verdict: GateVerdict
    criteria: List[Gate1CriterionEvaluation] = Field(..., min_length=8, max_length=8)
    parcel_geometric_area_m2: float = Field(..., gt=0.0)
    parcel_geometric_area_ha: float = Field(..., gt=0.0)
    hard_exclusion_area_m2: float = Field(..., ge=0.0)
    hard_exclusion_area_ha: float = Field(..., ge=0.0)
    hard_exclusion_pct: float = Field(..., ge=0.0, le=100.0)
    net_free_area_after_phase1_m2: float = Field(..., ge=0.0)
    net_free_area_after_phase1_ha: float = Field(..., ge=0.0)
    net_free_pct: float = Field(..., ge=0.0, le=100.0)
    cautionary_subparcel_b_area_m2: float = Field(default=0.0, ge=0.0)
    conditions_for_phase2: List[str] = Field(default_factory=list)
    summary_explanation: str

    @model_validator(mode="after")
    def _validate_area_balance(self) -> "Gate1Assessment":
        balance_diff = abs(
            (self.hard_exclusion_area_m2 + self.net_free_area_after_phase1_m2)
            - self.parcel_geometric_area_m2
        )
        if balance_diff > 0.5:
            raise ValueError(
                f"Descuadre geométrico en Gate1Assessment: exclusión ({self.hard_exclusion_area_m2}) + "
                f"libre ({self.net_free_area_after_phase1_m2}) != parcela ({self.parcel_geometric_area_m2})"
            )
        return self


class Phase1Summary(BaseModel):
    """Contrato raíz exportado a data/processed/phase1_summary.json (RF-013, RF-014)."""
    phase: str = "SPEC-01-urban-ambiental"
    cadastral_reference_20: str = Field(..., min_length=20, max_length=20)
    crs_metric: str = Field(default="EPSG:25830", pattern=r"^EPSG:25830$")
    parcel_geojson_path: str
    state_screening: StateScreeningResult
    gva_screening: GvaScreeningResult
    eia_assessment: EiaAssessment
    valencian_regulatory: ValencianRegulatoryAssessment
    gate1: Gate1Assessment
    raw_manifest_path: str
    exclusion_zones_geojson_path: str
    net_buildable_geojson_path: str
    interactive_map_html_path: str
    didactic_report_md_path: str
```

---

## 3. Convención de Archivos Brutos, Contratos GeoJSON y Funciones Puras

### 3.1 Convención de Nombres en `data/raw/phase1/` y Contratos GeoJSON Procesados
- **Archivos brutos (`data/raw/phase1/`):**
  - MITECO WFS: `data/raw/phase1/miteco/<layer_key>.json`
  - MITECO WMS `GetFeatureInfo`: `data/raw/phase1/miteco/wms_<layer_key>_<sample_label>.json`
  - IEPNB WFS: `data/raw/phase1/iepnb/<layer_key>.json`
  - ICV Vías Pecuarias REST (`T1.2`): `data/raw/phase1/icv_vias_pecuarias_rest.json`
  - GVA WFS GML (`T1.3`): `data/raw/phase1/gva/wfs_<layer_key>.gml`
  - GVA ArcGIS REST (`T1.3`): `data/raw/phase1/gva/rest_<service_short>_<layer_id>.json` (p. ej. `rest_forestal_25.json`, `rest_ot_4.json`)
  - Manifiesto unificado (`T1.4`): `data/raw/phase1/manifest_phase1.json`
- **Contrato mínimo de columnas GeoJSON en `EPSG:25830`:**
  - `phase1_state_layers_epsg25830.geojson` y `phase1_gva_layers_epsg25830.geojson`:
    `["layer_key", "layer_title", "source_provider", "category", "feature_name", "restriction_severity", "geometry"]`
  - `phase1_drove_roads_bands_epsg25830.geojson`:
    `["name", "source_layer", "category", "legal_width_m", "half_buffer_applied_m", "is_canada_de_benabal", "geometry"]`
  - `phase1_exclusion_zones_epsg25830.geojson` (solo geometrías poligonales `Polygon`/`MultiPolygon` con `area > 0.0`):
    `["layer_key", "layer_title", "source_provider", "category", "area_m2", "area_ha", "geometry"]`
  - `phase1_net_buildable_epsg25830.geojson`:
    `["zone_id", "area_m2", "area_ha", "pct_of_parcel", "geometry"]`

### 3.2 `src/fv_dani/regulatory/__init__.py`
Contiene exclusivamente el docstring del subpaquete y `__all__: list[str] = []`, sin importar ni re-exportar funciones de `state_screening`, `gva_screening`, `gate1_matrix` ni `phase1_reporting`.

### 3.3 `src/fv_dani/regulatory/ogc_clients.py`
1. **`compute_sha256(file_path: Path) -> str`** y **`save_raw_payload_with_artifact(...) -> RawLayerArtifact`**: Escritura atómica, verificación de errores antes de cachear y hash `SHA-256`.
2. **`normalize_axis_order(geom, declared_crs: str)`** (función pura):
   - Si `declared_crs` corresponde a `EPSG:4326` (WFS `1.1.0` `urn:ogc:def:crs:EPSG::4326` con coordenadas `(Lat, Lon)` donde `35.0 <= x <= 45.0` y `-10.0 <= y <= 5.0`), permuta `(lat, lon) -> (lon, lat)` **antes** de reproyectar a `EPSG:25830`.
   - Si `declared_crs` corresponde a `EPSG:25830` y las coordenadas vienen en `(Northing, Easting)` (`x > 2_000_000` y `y < 1_200_000`), permuta `(y, x) -> (x, y)`.
   - Repara geometrías inválidas con `shapely.make_valid` / `buffer(0)`.
3. **`parse_geoserver_geojson_to_gdf(raw_bytes: bytes, target_crs: str = "EPSG:25830") -> gpd.GeoDataFrame`**: Detecta `ows:ExceptionReport` / `ServiceExceptionReport`, normaliza ejes `(Lat, Lon)` o `(Northing, Easting)` y reproyecta a `EPSG:25830`; ante `features: []` devuelve `GeoDataFrame` vacío con `crs="EPSG:25830"`.
4. **`parse_mapserver_gml_to_gdf(gml_bytes: bytes, target_crs: str = "EPSG:25830") -> gpd.GeoDataFrame`**: Verifica ausencia de excepciones XML, soporta `0` miembros, parsea `Polygon`, `MultiPolygon`, `MultiSurface`, `LineString`, `MultiLineString` y `Point` (`posList`/`pos`/`coordinates`), detecta `srsName` (`EPSG:4326` o `EPSG:25830`), corrige ejes invertidos antes de reproyectar y convierte a `EPSG:25830`.
5. **`parse_esri_json_to_gdf(payload: Dict[str, Any], target_crs: str = "EPSG:25830") -> gpd.GeoDataFrame`**: Lanza `RuntimeError` ante `"error"` en JSON; construye topológicamente `rings` (anillos exteriores e islas/huecos), `paths` y puntos; reproyecta si `wkid != 25830`.
6. **`fetch_arcgis_rest_layer(...)`**: Consulta `.../query` en `EPSG:25830` y pagina automáticamente si `exceededTransferLimit == True` mediante `resultOffset`, consolidando todas las entidades en disco.
7. **`fetch_wms_getfeatureinfo_json(...)`**: Consulta WMS `1.1.1` con `LAYERS` y `QUERY_LAYERS` exactos de `wfs_wms_catalog.yaml` (`ea_clasificacion_energia_fotovoltaica` y `ea_energia_fotovoltaica`), `INFO_FORMAT=application/json`, `SRS=EPSG:25830`; detecta `ServiceExceptionReport` y HTTP `>= 400`, y gestiona `features: []` / valores fuera de `0..4` como `status="NODATA"`.

### 3.4 `src/fv_dani/regulatory/state_screening.py` (`RF-010`, `RF-011`)
- **Regla de contacto tangencial (`compute_layer_intersection_metrics`):**
  - Capas poligonales: extrae solo componentes de dimensión `2` (`Polygon`/`MultiPolygon`); `intersects = True` **solo si `inter_area > 0.0`**. Si `touches` o `inter_area == 0.0`, `intersects = False`, `affected_area_m2 = 0.0` y `min_distance_m = 0.0`.
  - Capas lineales: `intersects = True` si `inter.length > 0.0` (con `affected_area_m2 = 0.0`).
- **Muestreo WMS MITECO (`generate_parcel_sample_points_25830`):** Centroide (o `representative_point`) + 4 puntos en cuadrantes interiores. Si todas las muestras válidas devuelven `NODATA` -> `worst_gray_index=None`, `verdict=CONDICIONADO`; si hay muestras válidas `0..4`, se toma el mínimo (`worst_gray_index`): `3..4 -> GO`, `1..2 -> CONDICIONADO`, `0` sin `ea_indicador_excl_ftv` -> `CONDICIONADO`, `0` con solape `ea_indicador_excl_ftv` -> `NO_GO`.
- **Vías Pecuarias (`evaluate_drove_roads_and_benabal`):**
  - Deduplicación entre `rgvp_2024` e `ICV MapServer/9`: prioriza `ICV MapServer/9` (`nomb_vp`, `tipo_leyen`, `legal_1`, `legal_2`, `deslinde`) cuando coincide nombre normalizado o proximidad $\le 25\text{ m}$ con categoría compatible, conservando tramos exclusivos de `rgvp_2024`.
  - Banda legal: si geometría es lineal, buffer simétrico `half_buffer_applied_m` (`Cañada`=37,5 m, `Cordel`=18,75 m, `Vereda`=10,0 m, `Colada`=atributo `legal_1/2` o `5,0 m`); si ya es poligonal, `half_buffer_applied_m = 0.0`.
  - Si no existe `"BENABAL"` en ninguna fuente oficial: `canada_de_benabal_verified = False`, `benabal_band_overlap_m2 = 0.0` y observación documentada frente a OSM Fase 0.
- **Firma exacta:**
  ```python
  def run_state_screening(
      parcel_gdf_25830: gpd.GeoDataFrame,
      catalog_cfg: Dict[str, Any],
      raw_dir: Path,
      processed_dir: Path,
      force_refresh: bool = False,
  ) -> StateScreeningResult: ...
  ```

### 3.5 `src/fv_dani/regulatory/gva_screening.py` (`RF-012`, 100% independiente de `T1.2`)
- **Capas consultadas exclusivamente en servicios ICV/GVA:**
  - `0702_Planeamiento`: `ms:Planeamiento.Clasificacion`, `ms:Planeamiento.Zonificacion`. (Si devuelven 0 polígonos sobre la parcela -> `"NO_DISPONIBLE_EN_WFS_GVA"` respaldado con `ms:IVM.Planeamiento`, `ms:IVM.Urbano`, `ms:IVM.Agricolas` y uso catastral de Fase 0).
  - `0701_InfraestructuraVerde`: `ms:IVR.TFEPATFOR`, `ms:IVM.Montes`, `ms:IVR.Montes`, `ms:IVM.Agricolas`, `ms:IVM.Urbano`, `ms:IVM.Planeamiento`, `ms:IVM.RN2000`, `ms:IVM.ENP`, `ms:IVR.Inundacion`, `ms:IVM.Humedales`, `ms:IVM.PaisajePol`, `ms:IVM.CulturalPol`, `ms:IVR.Cultura.BIC.Entornos`, `ms:IVM.ConectoresPol`, `ms:IVR.CorredoresTerritoriales`.
  - REST `forestal/MapServer`: `/25` (`Montes Conselleria`), `/49` (`Masas forestales`), `/41` (`MFE50` filtrado por usos forestales/arbolado/matorral en `usos_general`/`usos_suelo`/`tipo_bosque`, excluyendo `Agrícola`/`Artificial`).
  - REST `ordenacion_territorial/MapServer`: `/4`, `/5`, `/6`, `/7`, `/8`, `/9` (PATRICOVA Peligrosidad 1–6), `/10` (Geomorfológica) y `/3` (Red de Cauces). *(El ID `2` es un Group Layer sin geometrías y NO se consulta directamente).*
- **`check_subparcel_b_forestry`:** Cuantifica exclusivamente la unión de capas forestales GVA dentro de la parcela; si suman `0,0 m²` pese al cultivo catastral `MM — PINAR MADERABLE` (`1.402 m²`), activa `scale_discrepancy_warning = True`.
- **Firma exacta:**
  ```python
  def run_gva_screening(
      parcel_gdf_25830: gpd.GeoDataFrame,
      parcel_data: CadastralParcelData,
      catalog_cfg: Dict[str, Any],
      raw_dir: Path,
      processed_dir: Path,
      force_refresh: bool = False,
  ) -> GvaScreeningResult: ...
  ```

### 3.6 `src/fv_dani/regulatory/gate1_matrix.py` (`RF-013`)
- **Lectura no destructiva (`run_gate1_evaluation(repo_root: Path, force_refresh: bool = False) -> Phase1Summary`):**
  - Lee `data/processed/phase0_summary.json`, `phase1_state_screening.json`, `phase1_state_layers_epsg25830.geojson`, `phase1_drove_roads_bands_epsg25830.geojson`, `phase1_gva_screening.json` y `phase1_gva_layers_epsg25830.geojson` **sin sobrescribir los ficheros de `T1.2` ni `T1.3`** cuando `force_refresh=False`.
- **Unión de exclusiones poligonales (`compute_exclusion_union_and_net_area`):**
  - Recorta a `parcel_geom_25830` únicamente polígonos (`Polygon`/`MultiPolygon` con `area > 0.0`) procedentes de figuras con `RestrictionSeverity.HARD_EXCLUSION`: `RN2000`, `ENP`, `Humedales`, `DPH_Deslindado`, `DPH_Estimado`, `ZI_Laminas_ZFP`, `Zi_laminas_q10`, PATRICOVA `1–2` (`/4`, `/5`, o `IVR.Inundacion` `n_pelig in {1, 2}`), banda legal de Vía Pecuaria solapada, `IVM.Urbano`/SNUP incompatible, `propiedad_montes_2025`, `mfe25_uso` forestal, `IVR.TFEPATFOR`, `IVR.Montes`, `IVM.Montes`, `MapServer/25`, `MapServer/49`, `MFE50 /41` forestal y `BIC`/`IVR.Cultura.BIC.Entornos`.
  - Ejecuta `unary_union` -> `difference` garantizando cero doble conteo.
- **Matriz determinista de 8 criterios:** Implementa exactamente las reglas definidas en `spec.md` §2 (`RF-013`) combinando las capas estatales y autonómicas de montes/forestal, biodiversidad, hidrología y vías pecuarias.

### 3.7 `src/fv_dani/regulatory/phase1_reporting.py` (`RF-014`)
- `render_phase1_map(phase1_summary: Phase1Summary, repo_root: Path) -> Path`: Carga el polígono de la parcela desde `phase1_summary.parcel_geojson_path`, reproyecta únicamente al pasar geometrías a Folium (`EPSG:4326`) y genera `reports/maps/01_afecciones_ambientales.html`.
- `generate_phase1_didactic_report(phase0_summary: Phase0Summary, phase1_summary: Phase1Summary, repo_root: Path) -> Path`: Genera `reports/01_informe_fase1.md` con trazabilidad al 100 % a `phase1_summary.json`.

---

## 4. Decisiones Técnicas y Alternativas Descartadas

1. **Desacoplamiento estricto `T1.2` (Estatal) vs. `T1.3` (GVA) y lectura no destructiva en `T1.4`:**
   - *Decisión:* `T1.3` consulta únicamente servicios GVA/ICV sin leer ficheros de `T1.2`, y `T1.4` lee los JSON/GeoJSON generados por ambos sin reescribirlos.
   - *Alternativa descartada:* Calcular dentro de `gva_screening.py` el cruce conjunto con `propiedad_montes_2025`. Impediría la ejecución paralela de `T1.2` y `T1.3` y generaría acoplamiento innecesario.
2. **Consultas directas a PATRICOVA `/4..10` y `/3` y no duplicación de `0506_PATFOR` / `espacios_protegidos/MapServer`:**
   - *Decisión:* Consultar los sublayers reales de PATRICOVA (`/4..10` y `/3`) evitando el Group Layer `/2` (sin geometrías), y utilizar `ms:IVR.TFEPATFOR`, `ms:IVM.RN2000` y `ms:IVM.ENP` de `0701_InfraestructuraVerde` junto con `RN2000:rn2000_2024` / `ENP:enp_2024` del IEPNB.
   - *Alternativa descartada:* Consultar el servicio completo `0506_PATFOR` o `espacios_protegidos/MapServer` en paralelo, lo que duplicaría exactamente la misma información geométrica oficial aumentando tiempos y riesgo de timeout sin aportar atributos nuevos.
3. **Normalización de ejes `(Lat, Lon)` y `(Northing, Easting)` previa a la reproyección:**
   - *Decisión:* Detectar inversión de ejes tanto en `EPSG:4326` (`Lat, Lon`) como en `EPSG:25830` (`Northing, Easting`) antes de reproyectar a `EPSG:25830`.
   - *Alternativa descartada:* Asumir siempre `(Lon, Lat)` o `(X, Y)` en WFS `1.1.0`, que provoca errores silenciosos desplazando polígonos de Castellón fuera de Europa o sobre África.
4. **Parsers dedicados (`GeoJSON`, `WFS 1.1.0 GML`, `Esri JSON`) + unión `unary_union` poligonal:**
   - *Decisión:* Validar excepciones OGC/Esri y construir `phase1_exclusion_zones_epsg25830.geojson` exclusivamente con polígonos `area > 0` unidos mediante `unary_union`.
   - *Alternativa descartada:* Usar `geopandas.read_file(url)` y sumar áreas individuales por capa, lo que rompe trazabilidad `data/raw/`, ignora errores HTTP 200 con `"error"` Esri y produce doble conteo ante solapamientos.
5. **Muestreo multipunto WMS `GetFeatureInfo` (1.1.1) con tolerancia controlada a `NODATA`:**
   - *Decisión:* Consultar 5 puntos interiores en `EPSG:25830` (`GRAY_INDEX`), aceptando muestras puntuales `NODATA` si existen muestras válidas y cayendo a `CONDICIONADO` si el 100 % del ráster devolviera `NODATA` (y error explícito ante fallo HTTP/XML).
   - *Alternativa descartada:* Abortar todo el pipeline ante un píxel de borde `NODATA` o consultar solo el centroide.

---

## 5. Estrategia de Tests (`pytest` + `@pytest.mark.rf`)

- **Tests unitarios deterministas (sin red):**
  - `T1.1`: Contratos Pydantic Fase 1 (incluyendo balance de `Gate1Assessment` y `WmsSensitivitySample` `NODATA`); `parse_geoserver_geojson_to_gdf` (vacío, `4326` con ejes `(Lat, Lon)` invertidos, `25830` invertido, `ows:ExceptionReport`); `parse_mapserver_gml_to_gdf` (`0` miembros, multi-polígonos, `ServiceExceptionReport`); `parse_esri_json_to_gdf` (`rings` con islas/huecos, `paths`, `{"error": ...}`); paginación `exceededTransferLimit: true` de ArcGIS REST (mock HTTP) y errores HTTP/XML en WMS `GetFeatureInfo`.
  - `T1.2`: `compute_layer_intersection_metrics` (incluyendo contacto tangencial `touches` con `area == 0.0 -> intersects=False, min_distance_m=0.0`); WMS `GRAY_INDEX` (`0..4` + `NODATA`); deduplicación `rgvp_2024` vs `ICV MapServer/9` y bandas legales de vías pecuarias (`37,5 m` / `18,75 m` / `10,0 m` / poligonal `0,0 m`) + ausencia o presencia de `"BENABAL"`.
  - `T1.3`: Filtro forestal `MFE50` (`MapServer/41`) excluyendo usos agrícolas; `check_subparcel_b_forestry` con solape oficial GVA y con `scale_discrepancy_warning = True`.
  - `T1.4`: `evaluate_eia_thresholds` (`Anexo I`, `Anexo II`, `EXENTA_UMBRAL_ESTATAL` + `annex_iii_sensitivity_triggered`), `compute_exclusion_union_and_net_area` sin doble conteo y excluyendo líneas/puntos de `exclusion_zones`, y los 8 criterios del Gate 1 en escenarios `GO`, `CONDICIONADO` y `NO_GO`.
- **Tests de integración con artefactos reales:** Validación completa contra `Phase1Summary`, `manifest_phase1.json` (`SHA-256`), columnas obligatorias en los GeoJSON en `EPSG:25830`, mapa HTML y `reports/01_informe_fase1.md`.
