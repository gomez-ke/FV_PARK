# Plan Técnico de Implementación — `SPEC-00-bootstrap-catastro`

## 1. Arquitectura de Módulos y Trazabilidad de Requisitos (`RF`)

El paquete principal vive en `src/fv_dani/` y se organiza en módulos desacoplados con fronteras limpias para permitir desarrollo e integración TDD sin colisiones de ficheros:

| Módulo / Archivo | Responsabilidad Principal | Requisitos Cubiertos |
| :--- | :--- | :--- |
| `src/fv_dani/schemas.py` | Contratos de datos inmutables en Pydantic v2 y validador de gobernanza del Harness (`RF-000`). | `RF-000`, `RF-001`, `RF-002`, `RF-003`, `RF-004` |
| `src/fv_dani/gis/catastro.py` | Cliente OVC JSON (`Consulta_DNPRC`) y cliente WFS INSPIRE (`GetParcel`), parseo GML en `EPSG:25830`, cálculo de discrepancia geométrica vs. catastral y exportación GeoJSON. | `RF-001` |
| `src/fv_dani/gis/topography.py` | Descarga de recorte MDT05 vía WCS INSPIRE del IGN (`Elevacion25830_5`), enmascarado sobre el polígono de la parcela y cálculo matricial (`numpy`) de cotas, pendientes (`%` y `°`), histogramas por tramos y *aspect* circular. | `RF-002` |
| `src/fv_dani/gis/access_and_gate0.py` | Consulta de parcelas colindantes (WFS INSPIRE BBOX) y red viaria cercana (OSM Overpass / IGN WFS / huecos de dominio público catastral), evaluación de reglas del Gate 0, serialización de `data/processed/phase0_summary.json` y renderizado Folium `reports/maps/00_catastro_topografia.html`. | `RF-003`, `RF-004` |

---

## 2. Contratos de Datos Exactos (`src/fv_dani/schemas.py`)

Todos los modelos utilizarán **Pydantic v2** (`BaseModel`, `Field`, `ConfigDict`) con nombres de campo con sufijo de unidad explícito:

```python
from enum import Enum
from pathlib import Path
from typing import List, Optional
from pydantic import BaseModel, Field


class GateVerdict(str, Enum):
    GO = "GO"
    CONDICIONADO = "CONDICIONADO"
    NO_GO = "NO_GO"


class HarnessAuditResult(BaseModel):
    """Resultado de la auditoría del Harness SDD (RF-000)."""
    agents_md_exists: bool
    memory_md_exists: bool
    memory_md_line_count: int = Field(..., le=50)
    cadastral_reference: str
    crs_metric: str = Field(..., pattern=r"^EPSG:25830$")
    crs_web: str = Field(..., pattern=r"^EPSG:4326$")
    required_dirs_exist: bool


class SubparcelCrop(BaseModel):
    """Subparcela rústica / cultivo oficial según OVC Catastro (RF-001)."""
    subparcel_code: str
    crop_code: str
    crop_description: str
    productive_intensity: int = Field(..., ge=0)
    area_m2: float = Field(..., gt=0.0)
    area_ha: float = Field(..., gt=0.0)


class CadastralParcelData(BaseModel):
    """Caracterización alfanumérica y geométrica de la parcela (RF-001)."""
    cadastral_reference_20: str = Field(..., min_length=20, max_length=20)
    cadastral_reference_14: str = Field(..., min_length=14, max_length=14)
    autonomous_community: str
    province_name: str
    province_code: str
    municipality_name: str
    municipality_catastro_code: str
    municipality_ine_code: str
    polygon_number: str
    parcel_number: str
    paraje_name: str
    land_class: str  # Ej. "Rústico"
    main_use: str    # Ej. "Agrario"
    cadastral_area_m2: float = Field(..., gt=0.0)
    cadastral_area_ha: float = Field(..., gt=0.0)
    geometric_area_m2: float = Field(..., gt=0.0)
    geometric_area_ha: float = Field(..., gt=0.0)
    area_discrepancy_pct: float
    perimeter_m: float = Field(..., gt=0.0)
    centroid_epsg25830_x: float
    centroid_epsg25830_y: float
    centroid_epsg4326_lon: float
    centroid_epsg4326_lat: float
    bbox_epsg25830: List[float] = Field(..., min_length=4, max_length=4)
    subparcels: List[SubparcelCrop] = Field(default_factory=list)
    raw_ovc_json_path: str
    raw_wfs_gml_path: str
    processed_geojson_path: str


class TopographyMetrics(BaseModel):
    """Estadísticas topográficas calculadas en EPSG:25830 sobre MDT IGN (RF-002)."""
    crs: str = Field(default="EPSG:25830", pattern=r"^EPSG:25830$")
    mdt_source: str
    mdt_resolution_m: float = Field(..., gt=0.0)
    pixel_count_inside_parcel: int = Field(..., gt=0)
    elevation_min_m: float
    elevation_max_m: float
    elevation_mean_m: float
    elevation_range_m: float = Field(..., ge=0.0)
    slope_mean_pct: float = Field(..., ge=0.0)
    slope_median_pct: float = Field(..., ge=0.0)
    slope_p90_pct: float = Field(..., ge=0.0)
    slope_max_pct: float = Field(..., ge=0.0)
    slope_mean_deg: float = Field(..., ge=0.0, le=90.0)
    area_pct_slope_lt_12: float = Field(..., ge=0.0, le=100.0)
    area_pct_slope_12_to_15: float = Field(..., ge=0.0, le=100.0)
    area_pct_slope_15_to_20: float = Field(..., ge=0.0, le=100.0)
    area_pct_slope_gt_20: float = Field(..., ge=0.0, le=100.0)
    usable_area_slope_le_20_ha: float = Field(..., ge=0.0)
    dominant_aspect_deg: float = Field(..., ge=0.0, le=360.0)
    dominant_aspect_cardinal: str
    raw_mdt_tif_path: str


class AccessAndAdjacencyMetrics(BaseModel):
    """Métricas de colindancia catastral y accesos viarios en EPSG:25830 (RF-003)."""
    crs: str = Field(default="EPSG:25830", pattern=r"^EPSG:25830$")
    search_buffer_neighbors_m: float = Field(..., gt=0.0)
    search_buffer_roads_m: float = Field(..., gt=0.0)
    adjacent_parcels_touching_count: int = Field(..., ge=0)
    nearby_parcels_100m_count: int = Field(..., ge=0)
    adjacent_parcel_references: List[str]
    roads_found_count: int = Field(..., ge=0)
    min_access_distance_m: float = Field(..., ge=0.0)
    direct_road_access: bool
    nearest_road_type: str
    nearest_road_name: Optional[str] = None
    nearest_point_on_parcel_epsg25830: List[float] = Field(..., min_length=2, max_length=2)
    nearest_point_on_road_epsg25830: List[float] = Field(..., min_length=2, max_length=2)
    neighbors_geojson_path: str
    roads_geojson_path: str


class Gate0CriterionEvaluation(BaseModel):
    """Evaluación individual de un criterio del Gate 0 (RF-004)."""
    criterion_name: str
    verdict: GateVerdict
    measured_value: str
    threshold_reference: str
    justification: str


class Gate0Assessment(BaseModel):
    """Resultado consolidado de la matriz Gate 0 (RF-004)."""
    overall_verdict: GateVerdict
    criteria: List[Gate0CriterionEvaluation]
    recommended_structure_preliminary: str
    summary_explanation: str


class Phase0Summary(BaseModel):
    """Contrato raíz exportado a data/processed/phase0_summary.json (RF-004)."""
    phase: str = "SPEC-00-bootstrap-catastro"
    harness_audit: HarnessAuditResult
    parcel: CadastralParcelData
    topography: TopographyMetrics
    access_and_adjacency: AccessAndAdjacencyMetrics
    gate0: Gate0Assessment
    interactive_map_html_path: str
```

---

## 3. Funciones Puras y Diseño de Módulos

### 3.1 `src/fv_dani/schemas.py` (`RF-000`)
- `audit_harness(repo_root: Path) -> HarnessAuditResult`:
  - Función pura de inspección del sistema de archivos que lee `AGENTS.md`, cuenta las líneas de `MEMORY.md` ($\le 50$), valida `config/project_params.yaml` y `config/wfs_wms_catalog.yaml` y comprueba/crea los directorios `data/raw/`, `data/processed/` y `reports/maps/`.

### 3.2 `src/fv_dani/gis/catastro.py` (`RF-001`)
- `fetch_ovc_alphanumeric(rc20: str, raw_dir: Path) -> dict`:
  - Descarga (o reutiliza si ya existe en disco y `force_refresh=False`) el JSON oficial del endpoint `Consulta_DNPRC` de OVC Catastro.
- `parse_ovc_dnprc_payload(payload: dict, rc20: str) -> dict`:
  - **Función pura** que extrae provincia, municipio, código INE, paraje, superficie catastral total y lista de `SubparcelCrop`, e infiere la Comunidad Autónoma a partir del código de provincia INE.
- `fetch_inspire_parcel_gml(rc14: str, raw_dir: Path) -> Path`:
  - Descarga el GML vectorial mediante `StoredQuery_ID=GetParcel&refcat={rc14}&srsname=EPSG::25830`.
- `parse_inspire_gml_to_polygon_25830(gml_path: Path) -> Polygon | MultiPolygon`:
  - **Función pura** que parsea `gml:posList` de anillos exteriores (`gml:exterior`) e interiores (`gml:interior`) construyendo un polígono `shapely` validado en `EPSG:25830`.
- `build_cadastral_parcel_data(rc20: str, repo_root: Path) -> tuple[CadastralParcelData, gpd.GeoDataFrame]`:
  - Orquesta la descarga, el cálculo de área geométrica, perímetro, centroide en `EPSG:25830` y `EPSG:4326`, discrepancia porcentual y guarda `data/processed/parcel_12114A002001050000QP_epsg25830.geojson`.

### 3.3 `src/fv_dani/gis/topography.py` (`RF-002`)
- `download_ign_mdt_wcs(bbox_25830: tuple[float, float, float, float], output_tif: Path, buffer_m: float = 250.0) -> Path`:
  - Descarga el recorte GeoTIFF del WCS INSPIRE del IGN (`Elevacion25830_5`, versión `2.0.1` o `1.0.0`) en `EPSG:25830` con margen de `250 m`.
- `compute_slope_and_aspect_arrays(elevation: np.ndarray, res_x: float, res_y: float) -> tuple[np.ndarray, np.ndarray, np.ndarray]`:
  - **Función matemática pura** que recibe una matriz 2D de elevaciones y tamaño de celda en metros (`res_x`, `res_y`) y devuelve `(slope_pct, slope_deg, aspect_deg)` usando `np.gradient` y media circular trigonométrica ($\text{atan2}$).
- `analyze_parcel_topography(parcel_gdf_25830: gpd.GeoDataFrame, mdt_tif_path: Path) -> TopographyMetrics`:
  - Enmascara el ráster con el polígono de la parcela en `EPSG:25830` (`rasterio.mask.mask`) y calcula las métricas exactas de cota, pendiente, bandas porcentuales ($<12\%$, $12\text{--}15\%$, $15\text{--}20\%$, $>20\%$) y orientación dominante.

### 3.4 `src/fv_dani/gis/access_and_gate0.py` (`RF-003`, `RF-004`)
- `fetch_neighbor_parcels_wfs(parcel_gdf_25830: gpd.GeoDataFrame, raw_dir: Path, buffer_m: float = 100.0) -> gpd.GeoDataFrame`:
  - Descarga del WFS INSPIRE de Catastro (`typenames=cp:CadastralParcel`) las parcelas en la caja envolvente ampliada `100 m` en `EPSG:25830`, excluyendo la propia parcela `12114A00200105`.
- `fetch_nearby_roads(parcel_gdf_25830: gpd.GeoDataFrame, raw_dir: Path, buffer_m: float = 1000.0) -> gpd.GeoDataFrame`:
  - Consulta la red viaria (caminos, pistas y carreteras) vía Overpass API (OpenStreetMap `highway=*`) y/o WFS de Redes de Transporte del IGN, reproyectando inmediatamente las geometrías lineales a `EPSG:25830`.
- `compute_access_and_adjacency_metrics(parcel_gdf_25830: gpd.GeoDataFrame, neighbors_gdf_25830: gpd.GeoDataFrame, roads_gdf_25830: gpd.GeoDataFrame, processed_dir: Path) -> AccessAndAdjacencyMetrics`:
  - **Función pura** en `EPSG:25830` que calcula colindancias (`distance <= 1.0 m`), distancia mínima a camino (`shapely.ops.nearest_points`) y exporta los GeoJSON procesados.
- `evaluate_gate0(parcel: CadastralParcelData, topography: TopographyMetrics, access: AccessAndAdjacencyMetrics, thresholds: dict) -> Gate0Assessment`:
  - **Función pura** que aplica las reglas de decisión del Gate 0 sobre superficie útil, pendiente y distancia a acceso.
- `render_phase0_map(...) -> Path` y `run_phase0_pipeline(repo_root: Path) -> Phase0Summary`:
  - Genera el mapa interactivo `reports/maps/00_catastro_topografia.html` (reproyectando capas a `EPSG:4326` solo al volcar en Folium) y persiste `data/processed/phase0_summary.json`.

---

## 4. Decisiones Técnicas y Alternativas Descartadas

1. **Parseo explícito de `gml:posList` (WFS INSPIRE Catastro) con `lxml` + `shapely` vs. `geopandas.read_file` directo sobre URL WFS:**
   - *Decisión:* Descargar el archivo `.gml` bruto a `data/raw/catastro/` y parsear explícitamente los nodos `gml:PolygonPatch` / `gml:posList` verificando el atributo `srsName`.
   - *Alternativa descartada:* Llamar a `gpd.read_file(url)` directamente sin guardar el GML bruto. Se descarta porque infringe la regla de trazabilidad en `data/raw/` y porque GDAL a veces invierte el orden de ejes `(X, Y)` vs `(Norte, Este)` en GML 3.2 con `urn:ogc:def:crs:EPSG::25830`.
2. **Obtención de MDT oficial vía WCS INSPIRE del IGN (`Elevacion25830_5`) vs. APIs globales (SRTM 30m / OpenTopoData):**
   - *Decisión:* Usar el WCS oficial del IGN/CNIG en `EPSG:25830` con paso de malla de 5 metros (`MDT05`).
   - *Alternativa descartada:* Modelos globales SRTM (30 m o 90 m de resolución). Se descartan porque en una parcela rústica de pocas hectáreas un píxel de 30 m oculta barrancos, bancales y taludes críticos para el diseño de seguidores solares.
3. **Cálculo vectorial de orientación media (*aspect*) mediante media circular ($\text{atan2}(\overline{\sin\theta}, \overline{\cos\theta})$) vs. media aritmética simple:**
   - *Decisión:* Usar media trigonométrica circular ponderada sobre píxeles con pendiente $> 0.1\%$.
   - *Alternativa descartada:* Media aritmética de ángulos en $0\text{--}360^\circ$. Se descarta porque promediar $355^\circ$ (Norte) y $5^\circ$ (Norte) aritméticamente daría $180^\circ$ (Sur), un error grave en ingeniería solar.

---

## 5. Estrategia de Tests (`pytest` + Marcadores `@pytest.mark.rf`)

Cada requisito funcional tendrá su archivo o bloque de test dedicado en `tests/` decorado con `@pytest.mark.rf("RF-XXX")`:
- **Tests de funciones puras (unitarios deterministas):** Verifican que ante un gradiente conocido (ej. plano inclinado sintético del $10\%$ orientado al Sur) `compute_slope_and_aspect_arrays` devuelve exactamente `slope_pct = 10.0` y `aspect_deg = 180.0`, y que `evaluate_gate0` clasifica correctamente casos `GO`, `CONDICIONADO` y `NO_GO`.
- **Tests de integración con datos reales verificados:** Comprueban que los artefactos descargados para `12114A002001050000QP` existen en `data/raw/` y `data/processed/`, que el CRS es `EPSG:25830` y que `data/processed/phase0_summary.json` valida al 100 % contra `Phase0Summary`.
