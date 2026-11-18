"""Cliente OVC JSON (Consulta_DNPRC) y WFS INSPIRE (GetParcel) del Catastro en EPSG:25830 (RF-001)."""

from __future__ import annotations

import json
from pathlib import Path
import time
from typing import Any, Dict, List, Tuple, Union

import geopandas as gpd
from lxml import etree
from pyproj import Transformer
import requests
from shapely.geometry import MultiPolygon, Polygon

from fv_dani.schemas import CadastralParcelData, SubparcelCrop


OVC_JSON_URL = (
    "https://ovc.catastro.meh.es/OVCServWeb/OVCWcfCallejero/COVCCallejero.svc/json/Consulta_DNPRC"
)
WFS_INSPIRE_URL = "http://ovc.catastro.meh.es/INSPIRE/wfsCP.aspx"

# Mapa oficial de código de provincia INE (2 dígitos) a Comunidad Autónoma
PROVINCE_TO_CCAA: Dict[str, str] = {
    "01": "País Vasco",
    "02": "Castilla-La Mancha",
    "03": "Comunitat Valenciana",
    "04": "Andalucía",
    "05": "Castilla y León",
    "06": "Extremadura",
    "07": "Illes Balears",
    "08": "Cataluña",
    "09": "Castilla y León",
    "10": "Extremadura",
    "11": "Andalucía",
    "12": "Comunitat Valenciana",
    "13": "Castilla-La Mancha",
    "14": "Andalucía",
    "15": "Galicia",
    "16": "Castilla-La Mancha",
    "17": "Cataluña",
    "18": "Andalucía",
    "19": "Castilla-La Mancha",
    "20": "País Vasco",
    "21": "Andalucía",
    "22": "Aragón",
    "23": "Andalucía",
    "24": "Castilla y León",
    "25": "Cataluña",
    "26": "La Rioja",
    "27": "Galicia",
    "28": "Comunidad de Madrid",
    "29": "Andalucía",
    "30": "Región de Murcia",
    "31": "Comunidad Foral de Navarra",
    "32": "Galicia",
    "33": "Principado de Asturias",
    "34": "Castilla y León",
    "35": "Canarias",
    "36": "Galicia",
    "37": "Castilla y León",
    "38": "Canarias",
    "39": "Cantabria",
    "40": "Castilla y León",
    "41": "Andalucía",
    "42": "Castilla y León",
    "43": "Cataluña",
    "44": "Aragón",
    "45": "Castilla-La Mancha",
    "46": "Comunitat Valenciana",
    "47": "Castilla y León",
    "48": "País Vasco",
    "49": "Castilla y León",
    "50": "Aragón",
    "51": "Ceuta",
    "52": "Melilla",
}


def _http_get_with_retries(
    url: str,
    params: Dict[str, str],
    timeout: int = 30,
    max_retries: int = 3,
) -> requests.Response:
    """Realiza una petición HTTP GET con reintentos controlados ante errores transitorios."""
    headers = {
        "User-Agent": "FV_DANI-SDD-SolarViability/0.1 (Python requests; EPSG:25830)",
        "Accept": "*/*",
    }
    last_exc: Exception | None = None
    for attempt in range(1, max_retries + 1):
        try:
            resp = requests.get(url, params=params, headers=headers, timeout=timeout)
            resp.raise_for_status()
            return resp
        except Exception as exc:
            last_exc = exc
            if attempt < max_retries:
                time.sleep(1.5 * attempt)
    raise RuntimeError(f"Error al consultar {url} tras {max_retries} intentos: {last_exc}") from last_exc


def fetch_ovc_alphanumeric(
    rc20: str,
    raw_dir: Path,
    force_refresh: bool = False,
) -> Dict[str, Any]:
    """Descarga (o lee de caché en data/raw/catastro/) el JSON oficial de Consulta_DNPRC."""
    raw_dir.mkdir(parents=True, exist_ok=True)
    out_file = raw_dir / f"ovc_dnprc_{rc20}.json"
    if out_file.is_file() and out_file.stat().st_size > 20 and not force_refresh:
        return json.loads(out_file.read_text(encoding="utf-8"))

    resp = _http_get_with_retries(OVC_JSON_URL, params={"RefCat": rc20})
    payload = resp.json()
    out_file.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return payload


def parse_ovc_dnprc_payload(payload: Dict[str, Any], rc20: str) -> Dict[str, Any]:
    """Función pura que extrae los datos alfanuméricos y subparcelas de Consulta_DNPRC."""
    root = payload.get("consulta_dnprcResult", payload)
    bico = root.get("bico", {})
    bi = bico.get("bi", {})
    if not bi:
        raise ValueError(f"Respuesta OVC sin bloque 'bico.bi' para {rc20}: {payload}")

    idbi = bi.get("idbi", {})
    rc_dict = idbi.get("rc", {})
    pc1 = str(rc_dict.get("pc1", rc20[:7])).strip()
    pc2 = str(rc_dict.get("pc2", rc20[7:14])).strip()
    car = str(rc_dict.get("car", rc20[14:18])).strip()
    cc1 = str(rc_dict.get("cc1", rc20[18:19])).strip()
    cc2 = str(rc_dict.get("cc2", rc20[19:20])).strip()

    rc14 = f"{pc1}{pc2}"
    rc20_built = f"{rc14}{car}{cc1}{cc2}"

    dt = bi.get("dt", {})
    province_code = str(dt.get("loine", {}).get("cp", pc1[:2])).zfill(2)
    municipality_ine_suffix = str(dt.get("loine", {}).get("cm", "")).zfill(3)
    municipality_ine_code = f"{province_code}{municipality_ine_suffix}"
    municipality_catastro_code = str(dt.get("cmc", pc1[2:5])).zfill(3)
    province_name = str(dt.get("np", "")).strip()
    municipality_name = str(dt.get("nm", "")).strip()
    autonomous_community = PROVINCE_TO_CCAA.get(province_code, "Desconocida")

    locs = dt.get("locs", {})
    lors = locs.get("lors", locs.get("lous", {}))
    lorus = lors.get("lorus", {})

    polygon_number = str(lorus.get("cpp", {}).get("cpo", rc14[6:9])).strip().zfill(3)
    parcel_number = str(lorus.get("cpp", {}).get("cpa", rc14[9:14])).strip().zfill(5)
    paraje_name = str(lorus.get("npa", "")).strip()

    debi = bi.get("debi", {})
    land_class_raw = str(idbi.get("cn", bi.get("cn", "RU"))).strip().upper()
    land_class_map = {"RU": "Rústico", "UR": "Urbano", "BI": "Características Especiales"}
    land_class = land_class_map.get(land_class_raw, land_class_raw or "Rústico")
    main_use = str(debi.get("luso", "Agrario")).strip()

    # Superficie de subparcelas y total catastral de la finca/parcela
    lspr_raw = bico.get("lspr", [])
    if isinstance(lspr_raw, dict):
        spr_list = lspr_raw.get("spr", [])
        if isinstance(spr_list, dict):
            spr_list = [spr_list]
    elif isinstance(lspr_raw, list):
        spr_list = lspr_raw
    else:
        spr_list = []

    subparcels: List[SubparcelCrop] = []
    subparcels_sum_m2 = 0.0
    for spr in spr_list:
        cspr = str(spr.get("cspr", "")).strip() or "0"
        dspr = spr.get("dspr", {})
        crop_code = str(dspr.get("ccc", "")).strip()
        crop_desc = str(dspr.get("dcc", "")).strip()
        ip_val = int(dspr.get("ip", 0) or 0)
        ssp_m2 = float(dspr.get("ssp", 0.0) or 0.0)
        subparcels_sum_m2 += ssp_m2
        subparcels.append(
            SubparcelCrop(
                subparcel_code=cspr,
                crop_code=crop_code,
                crop_description=crop_desc,
                productive_intensity=ip_val,
                area_m2=ssp_m2,
                area_ha=round(ssp_m2 / 10000.0, 6),
            )
        )

    finca_ss = bico.get("finca", {}).get("dff", {}).get("ss")
    sfc_built = float(debi.get("sfc", 0.0) or 0.0)
    if finca_ss is not None and float(finca_ss) > 0:
        cadastral_area_m2 = float(finca_ss)
    elif subparcels_sum_m2 > 0:
        cadastral_area_m2 = subparcels_sum_m2 + sfc_built
    else:
        cadastral_area_m2 = sfc_built

    return {
        "cadastral_reference_20": rc20_built if len(rc20_built) == 20 else rc20,
        "cadastral_reference_14": rc14,
        "autonomous_community": autonomous_community,
        "province_name": province_name,
        "province_code": province_code,
        "municipality_name": municipality_name,
        "municipality_catastro_code": municipality_catastro_code,
        "municipality_ine_code": municipality_ine_code,
        "polygon_number": polygon_number,
        "parcel_number": parcel_number,
        "paraje_name": paraje_name,
        "land_class": land_class,
        "main_use": main_use,
        "cadastral_area_m2": cadastral_area_m2,
        "cadastral_area_ha": round(cadastral_area_m2 / 10000.0, 6),
        "subparcels": subparcels,
    }


def fetch_inspire_parcel_gml(
    rc14: str,
    raw_dir: Path,
    force_refresh: bool = False,
) -> Path:
    """Descarga el GML vectorial de la parcela desde el WFS INSPIRE del Catastro en EPSG:25830."""
    raw_dir.mkdir(parents=True, exist_ok=True)
    out_file = raw_dir / f"wfs_parcel_{rc14}.gml"
    if out_file.is_file() and out_file.stat().st_size > 100 and not force_refresh:
        return out_file

    params = {
        "service": "wfs",
        "version": "2.0.0",
        "request": "GetFeature",
        "StoredQuery_ID": "GetParcel",
        "refcat": rc14,
        "srsname": "EPSG::25830",
    }
    resp = _http_get_with_retries(WFS_INSPIRE_URL, params=params)
    out_file.write_bytes(resp.content)
    return out_file


def _poslist_to_coords(poslist_text: str) -> List[Tuple[float, float]]:
    """Convierte una cadena gml:posList 'x1 y1 x2 y2 ...' en lista de tuplas (x, y)."""
    tokens = poslist_text.strip().split()
    if len(tokens) < 6 or len(tokens) % 2 != 0:
        raise ValueError(f"gml:posList inválido con {len(tokens)} coordenadas.")
    floats = [float(t) for t in tokens]
    return [(floats[i], floats[i + 1]) for i in range(0, len(floats), 2)]


def parse_inspire_gml_to_polygon_25830(gml_path: Path) -> Union[Polygon, MultiPolygon]:
    """Parsea los anillos exteriores e interiores de un GML INSPIRE de Catastro en EPSG:25830."""
    tree = etree.parse(str(gml_path))
    root = tree.getroot()
    ns = {"gml": "http://www.opengis.net/gml/3.2"}

    # Verificar que el srsName declarado corresponde a EPSG:25830
    srs_nodes = root.xpath("//*[@srsName]")
    for node in srs_nodes:
        srs_val = node.attrib.get("srsName", "")
        if "25830" not in srs_val:
            raise ValueError(f"Se esperaba srsName con EPSG:25830, pero se encontró: {srs_val}")

    patches = root.xpath("//gml:PolygonPatch | //gml:Polygon", namespaces=ns)
    if not patches:
        raise ValueError(f"No se encontraron nodos gml:PolygonPatch ni gml:Polygon en {gml_path}")

    polygons: List[Polygon] = []
    for patch in patches:
        ext_poslists = patch.xpath("./gml:exterior//gml:posList/text()", namespaces=ns)
        if not ext_poslists:
            continue
        exterior_coords = _poslist_to_coords(ext_poslists[0])

        int_poslists = patch.xpath("./gml:interior//gml:posList/text()", namespaces=ns)
        interior_rings = [_poslist_to_coords(ipl) for ipl in int_poslists]

        poly = Polygon(exterior_coords, interior_rings)
        if not poly.is_valid:
            poly = poly.buffer(0)
        polygons.append(poly)

    if not polygons:
        raise ValueError(f"No se pudo construir ningún polígono válido desde {gml_path}")

    if len(polygons) == 1:
        return polygons[0]
    return MultiPolygon(polygons)


def build_cadastral_parcel_data(
    rc20: str,
    repo_root: Path,
    force_refresh: bool = False,
) -> Tuple[CadastralParcelData, gpd.GeoDataFrame]:
    """Orquesta la descarga OVC y WFS INSPIRE, calcula métricas en EPSG:25830 y exporta GeoJSON."""
    rc14 = rc20[:14]
    raw_catastro_dir = repo_root / "data" / "raw" / "catastro"
    processed_dir = repo_root / "data" / "processed"
    raw_catastro_dir.mkdir(parents=True, exist_ok=True)
    processed_dir.mkdir(parents=True, exist_ok=True)

    ovc_payload = fetch_ovc_alphanumeric(rc20, raw_catastro_dir, force_refresh=force_refresh)
    parsed_ovc = parse_ovc_dnprc_payload(ovc_payload, rc20)

    gml_path = fetch_inspire_parcel_gml(rc14, raw_catastro_dir, force_refresh=force_refresh)
    geom_25830 = parse_inspire_gml_to_polygon_25830(gml_path)

    geometric_area_m2 = float(geom_25830.area)
    geometric_area_ha = geometric_area_m2 / 10000.0
    perimeter_m = float(geom_25830.length)

    cadastral_area_m2 = float(parsed_ovc["cadastral_area_m2"])
    cadastral_area_ha = cadastral_area_m2 / 10000.0
    area_discrepancy_pct = (
        (geometric_area_m2 - cadastral_area_m2) / cadastral_area_m2 * 100.0
    )

    centroid_25830 = geom_25830.centroid
    cx_25830 = float(centroid_25830.x)
    cy_25830 = float(centroid_25830.y)

    transformer_to_4326 = Transformer.from_crs("EPSG:25830", "EPSG:4326", always_xy=True)
    lon_4326, lat_4326 = transformer_to_4326.transform(cx_25830, cy_25830)

    minx, miny, maxx, maxy = geom_25830.bounds
    bbox_25830 = [float(minx), float(miny), float(maxx), float(maxy)]

    rel_ovc_path = f"data/raw/catastro/ovc_dnprc_{rc20}.json"
    rel_gml_path = f"data/raw/catastro/wfs_parcel_{rc14}.gml"
    rel_geojson_path = f"data/processed/parcel_{rc20}_epsg25830.geojson"

    parcel_data = CadastralParcelData(
        cadastral_reference_20=parsed_ovc["cadastral_reference_20"],
        cadastral_reference_14=parsed_ovc["cadastral_reference_14"],
        autonomous_community=parsed_ovc["autonomous_community"],
        province_name=parsed_ovc["province_name"],
        province_code=parsed_ovc["province_code"],
        municipality_name=parsed_ovc["municipality_name"],
        municipality_catastro_code=parsed_ovc["municipality_catastro_code"],
        municipality_ine_code=parsed_ovc["municipality_ine_code"],
        polygon_number=parsed_ovc["polygon_number"],
        parcel_number=parsed_ovc["parcel_number"],
        paraje_name=parsed_ovc["paraje_name"],
        land_class=parsed_ovc["land_class"],
        main_use=parsed_ovc["main_use"],
        cadastral_area_m2=round(cadastral_area_m2, 2),
        cadastral_area_ha=round(cadastral_area_ha, 6),
        geometric_area_m2=round(geometric_area_m2, 2),
        geometric_area_ha=round(geometric_area_ha, 6),
        area_discrepancy_pct=round(area_discrepancy_pct, 4),
        perimeter_m=round(perimeter_m, 2),
        centroid_epsg25830_x=round(cx_25830, 3),
        centroid_epsg25830_y=round(cy_25830, 3),
        centroid_epsg4326_lon=round(float(lon_4326), 6),
        centroid_epsg4326_lat=round(float(lat_4326), 6),
        bbox_epsg25830=[round(v, 3) for v in bbox_25830],
        subparcels=parsed_ovc["subparcels"],
        raw_ovc_json_path=rel_ovc_path,
        raw_wfs_gml_path=rel_gml_path,
        processed_geojson_path=rel_geojson_path,
    )

    gdf = gpd.GeoDataFrame(
        [
            {
                "cadastral_reference_20": parcel_data.cadastral_reference_20,
                "cadastral_reference_14": parcel_data.cadastral_reference_14,
                "autonomous_community": parcel_data.autonomous_community,
                "province_name": parcel_data.province_name,
                "municipality_name": parcel_data.municipality_name,
                "municipality_ine_code": parcel_data.municipality_ine_code,
                "paraje_name": parcel_data.paraje_name,
                "cadastral_area_m2": parcel_data.cadastral_area_m2,
                "geometric_area_m2": parcel_data.geometric_area_m2,
                "geometric_area_ha": parcel_data.geometric_area_ha,
                "area_discrepancy_pct": parcel_data.area_discrepancy_pct,
                "perimeter_m": parcel_data.perimeter_m,
                "geometry": geom_25830,
            }
        ],
        crs="EPSG:25830",
    )

    geojson_out = repo_root / rel_geojson_path
    gdf.to_file(geojson_out, driver="GeoJSON")

    return parcel_data, gdf
