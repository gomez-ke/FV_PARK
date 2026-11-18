"""Clientes HTTP y parsers puros OGC (WFS GeoJSON/GML, WMS GetFeatureInfo) y ArcGIS REST en EPSG:25830."""

from __future__ import annotations

from datetime import datetime, timezone
from functools import lru_cache
import hashlib
import json
import math
import os
from pathlib import Path
import re
import tempfile
import time
from typing import Any, Dict, List, Optional, Sequence, Tuple, Union

import geopandas as gpd
from lxml import etree
import numpy as np
from pyproj import Transformer
import requests
from shapely import make_valid, transform as shapely_transform
from shapely.geometry import (
    GeometryCollection,
    LineString,
    MultiLineString,
    MultiPoint,
    MultiPolygon,
    Point,
    Polygon,
    shape,
)
from shapely.geometry.base import BaseGeometry
from shapely.ops import unary_union

from fv_dani.schemas import RawLayerArtifact


_EPSG_RE = re.compile(r"EPSG[:/]+(\d+)", re.IGNORECASE)
_UNSET = object()

_DEFAULT_HEADERS = {
    "User-Agent": "FV_DANI-SDD-SolarViability/0.1 (Python requests; EPSG:25830)",
    "Accept": "*/*",
}

_GML_GEOMETRY_LOCALNAMES = {
    "Point",
    "MultiPoint",
    "LineString",
    "LinearRing",
    "Curve",
    "MultiLineString",
    "MultiCurve",
    "Polygon",
    "PolygonPatch",
    "Surface",
    "MultiPolygon",
    "MultiSurface",
    "GeometryCollection",
}


def compute_sha256(file_path: Path) -> str:
    """Calcula el digest SHA-256 hexadecimal de un archivo en disco."""
    digest = hashlib.sha256()
    with file_path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _extract_canonical_crs(crs_str: Optional[str], default: str = "EPSG:4326") -> str:
    """Normaliza cadenas CRS/SRS OGC ('urn:ogc:def:crs:EPSG::4326', 'CRS84', etc.) a 'EPSG:XXXX'."""
    if not crs_str:
        return default
    upper = crs_str.strip().upper()
    if "CRS84" in upper or "CRS:84" in upper:
        return "EPSG:4326"
    match = _EPSG_RE.search(upper)
    if match:
        return f"EPSG:{int(match.group(1))}"
    return default


@lru_cache(maxsize=16)
def _get_transformer(source_crs: str, target_crs: str) -> Transformer:
    """Devuelve un Transformer cacheado de pyproj respetando siempre orden (X, Y)."""
    return Transformer.from_crs(source_crs, target_crs, always_xy=True)


def _repair_geometry(geom: BaseGeometry) -> BaseGeometry:
    """Repara geometrías inválidas preservando la dimensión poligonal cuando aplica."""
    if geom is None or geom.is_empty:
        return geom
    if geom.is_valid:
        return geom

    orig_is_poly = geom.geom_type in ("Polygon", "MultiPolygon")
    fixed = make_valid(geom)
    if orig_is_poly and isinstance(fixed, GeometryCollection):
        polys: List[Polygon] = []
        for sub in fixed.geoms:
            if isinstance(sub, Polygon) and not sub.is_empty and sub.area > 0.0:
                polys.append(sub)
            elif isinstance(sub, MultiPolygon) and not sub.is_empty:
                polys.extend(p for p in sub.geoms if not p.is_empty and p.area > 0.0)
        if len(polys) == 1:
            return polys[0]
        if len(polys) > 1:
            return MultiPolygon(polys)
        fixed = geom.buffer(0)
    return fixed


def _raise_if_ogc_or_esri_error(raw_bytes: bytes, context: str = "") -> None:
    """Detecta respuestas vacías, ExceptionReport OGC XML, HTML de error o JSON {'error': ...}."""
    ctx = f" [{context}]" if context else ""
    stripped = raw_bytes.lstrip()
    if not stripped:
        raise RuntimeError(f"Respuesta vacía recibida del servicio{ctx}.")

    if stripped.startswith(b"<"):
        try:
            root = etree.fromstring(raw_bytes)
        except etree.XMLSyntaxError as exc:
            snippet = stripped[:200].decode("utf-8", errors="replace")
            raise RuntimeError(f"Respuesta XML/HTML no válida{ctx}: {snippet}") from exc

        root_local = etree.QName(root).localname.lower()
        if root_local in ("html", "body"):
            snippet = "".join(root.itertext()).strip()[:300]
            raise RuntimeError(f"Respuesta HTML inesperada del servidor{ctx}: {snippet}")

        exception_nodes = root.xpath(
            "//*[local-name()='ExceptionReport' or local-name()='ServiceExceptionReport' "
            "or local-name()='ExceptionText' or local-name()='ServiceException']"
        )
        if root_local in ("exceptionreport", "serviceexceptionreport") or exception_nodes:
            messages = [
                "".join(node.itertext()).strip()
                for node in exception_nodes
                if "".join(node.itertext()).strip()
            ]
            detail = " | ".join(dict.fromkeys(messages)) or "".join(root.itertext()).strip()[:300]
            raise RuntimeError(f"OGC ExceptionReport{ctx}: {detail}")
        return

    if stripped.startswith((b"{", b"[")):
        try:
            payload = json.loads(raw_bytes.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise RuntimeError(f"JSON malformado recibido del servicio{ctx}: {exc}") from exc

        if isinstance(payload, dict) and payload.get("error") is not None:
            raise RuntimeError(f"Error en respuesta JSON{ctx}: {payload['error']}")


def save_raw_payload_with_artifact(
    raw_bytes: bytes,
    output_path: Path,
    layer_key: str,
    layer_name: str,
    source_agency: str,
    service_type: str,
    endpoint_url: str,
    http_status: int = 200,
    feature_count: int = 0,
    repo_root: Optional[Path] = None,
) -> RawLayerArtifact:
    """Valida errores, escribe atómicamente el payload bruto y retorna su RawLayerArtifact con SHA-256."""
    if not (200 <= http_status < 400):
        raise RuntimeError(f"Estado HTTP inválido ({http_status}) para {layer_key}; no se cachea.")

    _raise_if_ogc_or_esri_error(raw_bytes, context=f"{layer_key} ({service_type})")

    output_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path: Optional[Path] = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="wb",
            dir=output_path.parent,
            prefix=f".{output_path.name}.",
            suffix=".tmp",
            delete=False,
        ) as tmp_file:
            tmp_path = Path(tmp_file.name)
            tmp_file.write(raw_bytes)
            tmp_file.flush()
            os.fsync(tmp_file.fileno())
        os.replace(tmp_path, output_path)
    except Exception:
        if tmp_path is not None and tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise

    sha256_hex = compute_sha256(output_path)
    if repo_root is not None:
        try:
            raw_file_path = output_path.resolve().relative_to(repo_root.resolve()).as_posix()
        except ValueError:
            raw_file_path = output_path.as_posix()
    else:
        raw_file_path = output_path.as_posix()

    return RawLayerArtifact(
        layer_key=layer_key,
        layer_name=layer_name,
        source_agency=source_agency,
        service_type=service_type,
        endpoint_url=endpoint_url,
        raw_file_path=raw_file_path,
        sha256=sha256_hex,
        downloaded_at_utc=datetime.now(timezone.utc).isoformat(),
        http_status=http_status,
        feature_count=feature_count,
    )


def http_get_with_retries(
    url: str,
    params: Optional[Dict[str, Any]] = None,
    timeout: int = 45,
    max_retries: int = 3,
    retry_backoff_s: float = 1.5,
) -> requests.Response:
    """Realiza HTTP GET con reintentos para errores transitorios (5xx/red) y fallo inmediato en 4xx."""
    last_exc: Optional[Exception] = None
    for attempt in range(1, max_retries + 1):
        try:
            resp = requests.get(url, params=params, headers=_DEFAULT_HEADERS, timeout=timeout)
            if 400 <= resp.status_code < 500 and resp.status_code not in (408, 429):
                raise RuntimeError(
                    f"Error HTTP {resp.status_code} al consultar {url}: {resp.text[:300]}"
                )
            resp.raise_for_status()
            return resp
        except RuntimeError:
            raise
        except Exception as exc:
            last_exc = exc
            if attempt < max_retries and retry_backoff_s > 0.0:
                time.sleep(retry_backoff_s * attempt)
    raise RuntimeError(
        f"Error al consultar {url} tras {max_retries} intentos: {last_exc}"
    ) from last_exc


def normalize_axis_order(geom: Optional[BaseGeometry], declared_crs: str) -> Optional[BaseGeometry]:
    """Detecta y corrige ejes invertidos (Lat, Lon) o (Northing, Easting) y repara geometrías inválidas."""
    if geom is None or geom.is_empty:
        return geom

    canonical = _extract_canonical_crs(declared_crs, default=(declared_crs or "").upper())
    minx, miny, maxx, maxy = geom.bounds
    swap_needed = False

    if canonical in ("EPSG:4326", "EPSG:4258") or "CRS84" in (declared_crs or "").upper():
        if 35.0 <= minx and maxx <= 45.0 and -10.0 <= miny and maxy <= 5.0:
            swap_needed = True
    elif canonical == "EPSG:25830" or "25830" in (declared_crs or ""):
        if minx > 2_000_000.0 and maxy < 1_200_000.0:
            swap_needed = True

    if swap_needed:
        geom = shapely_transform(
            geom,
            lambda coords: coords[:, [1, 0]] if coords.shape[0] > 0 else coords,
        )

    return _repair_geometry(geom)


def _reproject_geometry(
    geom: Optional[BaseGeometry],
    source_crs: str,
    target_crs: str = "EPSG:25830",
) -> Optional[BaseGeometry]:
    """Reproyecta una geometría Shapely entre CRS canónicos usando always_xy=True."""
    if geom is None or geom.is_empty:
        return geom
    src = _extract_canonical_crs(source_crs, default=source_crs)
    dst = _extract_canonical_crs(target_crs, default=target_crs)
    if src == dst:
        return _repair_geometry(geom)
    transformer = _get_transformer(src, dst)
    reprojected = shapely_transform(
        geom,
        lambda coords: (
            np.column_stack(transformer.transform(coords[:, 0], coords[:, 1]))
            if coords.shape[0] > 0
            else coords
        ),
    )
    return _repair_geometry(reprojected)


def _infer_crs_from_bounds(geom: BaseGeometry) -> str:
    """Infiere EPSG:25830 vs EPSG:4326 a partir de rangos de coordenadas en España cuando falta metadata CRS."""
    minx, miny, maxx, maxy = geom.bounds
    if (100_000.0 <= minx <= 1_200_000.0 and 3_500_000.0 <= miny <= 5_000_000.0) or (
        minx > 2_000_000.0 and maxy < 1_200_000.0
    ):
        return "EPSG:25830"
    return "EPSG:4326"


def _build_geodataframe(
    records: List[Dict[str, Any]],
    target_crs: str,
) -> gpd.GeoDataFrame:
    """Construye un GeoDataFrame con CRS garantizado aunque no haya registros o geometrías."""
    if not records:
        return gpd.GeoDataFrame(geometry=[], crs=target_crs)
    gdf = gpd.GeoDataFrame(records, geometry="geometry", crs=target_crs)
    if gdf.crs is None:
        gdf = gdf.set_crs(target_crs)
    return gdf


def parse_geoserver_geojson_to_gdf(
    raw_bytes: bytes,
    target_crs: str = "EPSG:25830",
) -> gpd.GeoDataFrame:
    """Parsea GeoJSON de GeoServer (MITECO/IEPNB), normaliza ejes, reproyecta a EPSG:25830 y detecta XML de error."""
    _raise_if_ogc_or_esri_error(raw_bytes, context="GeoServer GeoJSON")
    payload = json.loads(raw_bytes.decode("utf-8"))
    features = payload.get("features") or []
    if not features:
        return gpd.GeoDataFrame(geometry=[], crs=target_crs)

    crs_name = ""
    crs_block = payload.get("crs")
    if isinstance(crs_block, dict):
        crs_name = str((crs_block.get("properties") or {}).get("name") or "")

    records: List[Dict[str, Any]] = []
    for feat in features:
        props = dict(feat.get("properties") or {})
        raw_geom = feat.get("geometry")
        if raw_geom is None:
            props["geometry"] = None
            records.append(props)
            continue

        geom = shape(raw_geom)
        feat_crs = crs_name or _infer_crs_from_bounds(geom)
        source_epsg = _extract_canonical_crs(feat_crs, default="EPSG:4326")
        geom = normalize_axis_order(geom, feat_crs or source_epsg)
        geom = _reproject_geometry(geom, source_epsg, target_crs=target_crs)
        props["geometry"] = geom
        records.append(props)

    return _build_geodataframe(records, target_crs=target_crs)


# ---------------------------------------------------------------------------
# Parser GML WFS 1.1.0 (ICV / MapServer)
# ---------------------------------------------------------------------------


def _parse_coord_tokens(text: str, dim: int = 2) -> List[Tuple[float, float]]:
    """Convierte tokens numéricos separados por espacios en tuplas (x, y)."""
    tokens = text.strip().split()
    if not tokens or len(tokens) < dim:
        return []
    step = max(2, dim)
    floats = [float(tok) for tok in tokens]
    usable = len(floats) - (len(floats) % step)
    return [(floats[i], floats[i + 1]) for i in range(0, usable, step)]


def _parse_gml_coordinates_attr(elem: etree._Element) -> List[Tuple[float, float]]:
    """Parsea elementos <gml:coordinates cs=',' ts=' ' decimal='.'> de GML 2/3."""
    text = (elem.text or "").strip()
    if not text:
        return []
    cs = elem.attrib.get("cs", ",")
    ts = elem.attrib.get("ts", " ")
    decimal = elem.attrib.get("decimal", ".")
    tuples = text.split(ts) if ts != " " else text.split()
    coords: List[Tuple[float, float]] = []
    for item in tuples:
        item = item.strip()
        if not item:
            continue
        parts = item.split(cs)
        if len(parts) < 2:
            continue
        x_str = parts[0].replace(decimal, ".") if decimal != "." else parts[0]
        y_str = parts[1].replace(decimal, ".") if decimal != "." else parts[1]
        coords.append((float(x_str), float(y_str)))
    return coords


def _extract_ring_or_line_coords(elem: etree._Element) -> List[Tuple[float, float]]:
    """Extrae secuencia de coordenadas desde posList, pos múltiples, coordinates o coord."""
    pos_lists = elem.xpath("./*[local-name()='posList']")
    if pos_lists:
        pl = pos_lists[0]
        dim = int(pl.attrib.get("srsDimension") or elem.attrib.get("srsDimension") or 2)
        return _parse_coord_tokens(pl.text or "", dim=dim)

    pos_nodes = elem.xpath("./*[local-name()='pos']")
    if pos_nodes:
        coords: List[Tuple[float, float]] = []
        for pnode in pos_nodes:
            dim = int(pnode.attrib.get("srsDimension") or elem.attrib.get("srsDimension") or 2)
            coords.extend(_parse_coord_tokens(pnode.text or "", dim=dim))
        return coords

    coord_nodes = elem.xpath("./*[local-name()='coordinates']")
    if coord_nodes:
        return _parse_gml_coordinates_attr(coord_nodes[0])

    xy_nodes = elem.xpath("./*[local-name()='coord']")
    if xy_nodes:
        coords = []
        for xy in xy_nodes:
            x_el = xy.xpath("./*[local-name()='X']/text()")
            y_el = xy.xpath("./*[local-name()='Y']/text()")
            if x_el and y_el:
                coords.append((float(x_el[0]), float(y_el[0])))
        return coords

    return []


def _parse_gml_polygon_node(poly_elem: etree._Element) -> Optional[Polygon]:
    """Construye un Shapely Polygon desde gml:Polygon o gml:PolygonPatch."""
    ext_rings = poly_elem.xpath(
        "./*[local-name()='exterior' or local-name()='outerBoundaryIs']//*[local-name()='LinearRing']"
    )
    if not ext_rings:
        return None
    ext_coords = _extract_ring_or_line_coords(ext_rings[0])
    if len(ext_coords) < 4:
        return None

    int_rings = poly_elem.xpath(
        "./*[local-name()='interior' or local-name()='innerBoundaryIs']//*[local-name()='LinearRing']"
    )
    holes: List[List[Tuple[float, float]]] = []
    for ir in int_rings:
        icoords = _extract_ring_or_line_coords(ir)
        if len(icoords) >= 4:
            holes.append(icoords)

    return Polygon(ext_coords, holes)


def _parse_gml_geometry_node(geom_elem: etree._Element) -> Optional[BaseGeometry]:
    """Parsea recursivamente cualquier geometría vectorial GML (2.x / 3.1 / 3.2)."""
    local = etree.QName(geom_elem).localname

    if local == "Point":
        coords = _extract_ring_or_line_coords(geom_elem)
        return Point(coords[0]) if coords else None

    if local == "MultiPoint":
        pts: List[Point] = []
        for pnode in geom_elem.xpath(".//*[local-name()='Point']"):
            pt = _parse_gml_geometry_node(pnode)
            if isinstance(pt, Point):
                pts.append(pt)
        return MultiPoint(pts) if pts else None

    if local in ("LineString", "LinearRing"):
        coords = _extract_ring_or_line_coords(geom_elem)
        return LineString(coords) if len(coords) >= 2 else None

    if local == "Curve":
        segments = geom_elem.xpath(".//*[local-name()='LineStringSegment']")
        all_coords: List[Tuple[float, float]] = []
        for seg in segments:
            seg_coords = _extract_ring_or_line_coords(seg)
            if all_coords and seg_coords and all_coords[-1] == seg_coords[0]:
                all_coords.extend(seg_coords[1:])
            else:
                all_coords.extend(seg_coords)
        return LineString(all_coords) if len(all_coords) >= 2 else None

    if local in ("MultiLineString", "MultiCurve"):
        lines: List[LineString] = []
        for lnode in geom_elem.xpath(
            "./*[local-name()='lineStringMember' or local-name()='curveMember' "
            "or local-name()='lineStringMembers' or local-name()='curveMembers']"
            "/*[local-name()='LineString' or local-name()='Curve']"
        ):
            line = _parse_gml_geometry_node(lnode)
            if isinstance(line, LineString):
                lines.append(line)
        if not lines:
            for lnode in geom_elem.xpath(".//*[local-name()='LineString' or local-name()='Curve']"):
                line = _parse_gml_geometry_node(lnode)
                if isinstance(line, LineString):
                    lines.append(line)
        if not lines:
            return None
        return MultiLineString(lines) if len(lines) > 1 else lines[0]

    if local in ("Polygon", "PolygonPatch"):
        return _parse_gml_polygon_node(geom_elem)

    if local == "Surface":
        patches = geom_elem.xpath(".//*[local-name()='PolygonPatch']")
        polys = [p for p in (_parse_gml_polygon_node(pt) for pt in patches) if p is not None]
        if not polys:
            return None
        return MultiPolygon(polys) if len(polys) > 1 else polys[0]

    if local in ("MultiPolygon", "MultiSurface"):
        polys: List[Polygon] = []
        poly_nodes = geom_elem.xpath(".//*[local-name()='Polygon' or local-name()='Surface']")
        for pnode in poly_nodes:
            # Evitar doble parseo de PolygonPatch dentro de Surface
            if etree.QName(pnode).localname == "Surface":
                surf = _parse_gml_geometry_node(pnode)
                if isinstance(surf, Polygon):
                    polys.append(surf)
                elif isinstance(surf, MultiPolygon):
                    polys.extend(surf.geoms)
            else:
                poly = _parse_gml_polygon_node(pnode)
                if poly is not None:
                    polys.append(poly)
        if not polys:
            return None
        return MultiPolygon(polys) if len(polys) > 1 else polys[0]

    if local == "GeometryCollection":
        geoms: List[BaseGeometry] = []
        for member in geom_elem.xpath("./*[local-name()='geometryMember' or local-name()='geometryMembers']/*"):
            parsed = _parse_gml_geometry_node(member)
            if parsed is not None:
                geoms.append(parsed)
        return GeometryCollection(geoms) if geoms else None

    return None


def _find_srs_name(elem: etree._Element, root: etree._Element) -> str:
    """Busca el srsName aplicable en el elemento geométrico, sus descendientes, boundedBy o raíz."""
    for candidate in [elem, *elem.xpath(".//*[@srsName]")]:
        srs = candidate.attrib.get("srsName")
        if srs:
            return srs
    for ancestor in elem.iterancestors():
        srs = ancestor.attrib.get("srsName")
        if srs:
            return srs
        bounded_srs = ancestor.xpath("./*[local-name()='boundedBy']/*[@srsName]/@srsName")
        if bounded_srs:
            return str(bounded_srs[0])
    root_srs = root.xpath("//@srsName")
    return str(root_srs[0]) if root_srs else ""


def parse_mapserver_gml_to_gdf(
    gml_bytes: bytes,
    target_crs: str = "EPSG:25830",
) -> gpd.GeoDataFrame:
    """Parsea GML WFS 1.1.0/2.0 (MapServer ICV), corrige ejes invertidos y reproyecta a EPSG:25830."""
    _raise_if_ogc_or_esri_error(gml_bytes, context="MapServer GML")

    root = etree.fromstring(gml_bytes)
    feature_elements: List[etree._Element] = []
    for container in root.xpath(
        "//*[local-name()='featureMember' or local-name()='member' or local-name()='featureMembers']"
    ):
        for child in container:
            if etree.QName(child).localname not in ("boundedBy", "null"):
                feature_elements.append(child)

    if not feature_elements:
        return gpd.GeoDataFrame(geometry=[], crs=target_crs)

    records: List[Dict[str, Any]] = []
    for feat_elem in feature_elements:
        attrs: Dict[str, Any] = {}
        geom_node: Optional[etree._Element] = None

        for prop in feat_elem:
            prop_local = etree.QName(prop).localname
            if prop_local == "boundedBy":
                continue

            child_geoms = [
                c for c in prop if etree.QName(c).localname in _GML_GEOMETRY_LOCALNAMES
            ]
            if child_geoms:
                geom_node = child_geoms[0]
            elif prop_local in _GML_GEOMETRY_LOCALNAMES:
                geom_node = prop
            else:
                text_val = (prop.text or "").strip()
                attrs[prop_local] = text_val if text_val != "" else None

        if geom_node is None:
            attrs["geometry"] = None
            records.append(attrs)
            continue

        geom = _parse_gml_geometry_node(geom_node)
        if geom is None:
            attrs["geometry"] = None
            records.append(attrs)
            continue

        declared_srs = _find_srs_name(geom_node, root) or _infer_crs_from_bounds(geom)
        source_epsg = _extract_canonical_crs(declared_srs, default="EPSG:4326")
        geom = normalize_axis_order(geom, declared_srs)
        geom = _reproject_geometry(geom, source_epsg, target_crs=target_crs)
        attrs["geometry"] = geom
        records.append(attrs)

    return _build_geodataframe(records, target_crs=target_crs)


# ---------------------------------------------------------------------------
# Parser ArcGIS REST Esri JSON y cliente paginado
# ---------------------------------------------------------------------------


def _build_polygon_from_esri_rings(rings: Sequence[Sequence[Sequence[float]]]) -> Optional[BaseGeometry]:
    """Reconstruye topológicamente Polygon/MultiPolygon desde Esri rings (exteriores, huecos e islas)."""
    ring_polys: List[Polygon] = []
    for raw_ring in rings:
        coords_2d = [(float(pt[0]), float(pt[1])) for pt in raw_ring if len(pt) >= 2]
        if len(coords_2d) < 3:
            continue
        if coords_2d[0] != coords_2d[-1]:
            coords_2d.append(coords_2d[0])
        if len(coords_2d) < 4:
            continue
        poly = Polygon(coords_2d)
        repaired = _repair_geometry(poly)
        if isinstance(repaired, Polygon) and repaired.area > 0.0:
            ring_polys.append(repaired)
        elif isinstance(repaired, MultiPolygon):
            ring_polys.extend(p for p in repaired.geoms if p.area > 0.0)

    if not ring_polys:
        return None
    if len(ring_polys) == 1:
        return ring_polys[0]

    sorted_rings = sorted(ring_polys, key=lambda p: p.area, reverse=True)
    n = len(sorted_rings)
    parent_idx: List[Optional[int]] = [None] * n
    depth: List[int] = [0] * n

    for i in range(n):
        rep_pt = sorted_rings[i].representative_point()
        immediate_parent: Optional[int] = None
        for j in range(i):
            if sorted_rings[j].area > sorted_rings[i].area and sorted_rings[j].contains(rep_pt):
                immediate_parent = j
        if immediate_parent is not None:
            parent_idx[i] = immediate_parent
            depth[i] = depth[immediate_parent] + 1

    shells: Dict[int, Tuple[Polygon, List[List[Tuple[float, float]]]]] = {}
    for i in range(n):
        if depth[i] % 2 == 0:
            shells[i] = (sorted_rings[i], [])
        else:
            p_idx = parent_idx[i]
            if p_idx is not None and p_idx in shells:
                shells[p_idx][1].append(list(sorted_rings[i].exterior.coords))

    built_polys: List[Polygon] = []
    for shell_poly, holes in shells.values():
        candidate = Polygon(shell_poly.exterior.coords, holes) if holes else shell_poly
        fixed = _repair_geometry(candidate)
        if isinstance(fixed, Polygon) and not fixed.is_empty and fixed.area > 0.0:
            built_polys.append(fixed)
        elif isinstance(fixed, MultiPolygon):
            built_polys.extend(p for p in fixed.geoms if not p.is_empty and p.area > 0.0)
        elif holes:
            # Fallback booleano seguro si un hueco toca de forma compleja el contorno
            diff = _repair_geometry(shell_poly.difference(unary_union([Polygon(h) for h in holes])))
            if isinstance(diff, Polygon) and diff.area > 0.0:
                built_polys.append(diff)
            elif isinstance(diff, MultiPolygon):
                built_polys.extend(p for p in diff.geoms if p.area > 0.0)

    if not built_polys:
        return None
    return built_polys[0] if len(built_polys) == 1 else MultiPolygon(built_polys)


def _esri_wkid_to_crs(sr: Optional[Dict[str, Any]], fallback: str) -> str:
    """Convierte spatialReference Esri (wkid/latestWkid) a string 'EPSG:XXXX'."""
    if not isinstance(sr, dict):
        return fallback
    wkid = sr.get("latestWkid") or sr.get("wkid")
    if wkid is None:
        return fallback
    wkid_int = int(wkid)
    if wkid_int in (102100, 102113):
        return "EPSG:3857"
    return f"EPSG:{wkid_int}"


def parse_esri_json_to_gdf(
    payload: Dict[str, Any],
    target_crs: str = "EPSG:25830",
) -> gpd.GeoDataFrame:
    """Parsea Esri JSON de ArcGIS REST reconstruyendo rings (huecos/islas), paths y puntos en EPSG:25830."""
    if isinstance(payload, dict) and payload.get("error") is not None:
        raise RuntimeError(f"Error en respuesta ArcGIS REST: {payload['error']}")

    features = payload.get("features") or []
    if not features:
        return gpd.GeoDataFrame(geometry=[], crs=target_crs)

    top_crs = _esri_wkid_to_crs(payload.get("spatialReference"), fallback=target_crs)

    records: List[Dict[str, Any]] = []
    for feat in features:
        attrs = dict(feat.get("attributes") or {})
        raw_geom = feat.get("geometry")
        if not isinstance(raw_geom, dict):
            attrs["geometry"] = None
            records.append(attrs)
            continue

        geom: Optional[BaseGeometry] = None
        if "rings" in raw_geom and raw_geom["rings"]:
            geom = _build_polygon_from_esri_rings(raw_geom["rings"])
        elif "paths" in raw_geom and raw_geom["paths"]:
            lines = [
                LineString([(float(pt[0]), float(pt[1])) for pt in path if len(pt) >= 2])
                for path in raw_geom["paths"]
                if len(path) >= 2
            ]
            if len(lines) == 1:
                geom = lines[0]
            elif len(lines) > 1:
                geom = MultiLineString(lines)
        elif "x" in raw_geom and "y" in raw_geom and raw_geom["x"] is not None and raw_geom["y"] is not None:
            geom = Point(float(raw_geom["x"]), float(raw_geom["y"]))
        elif "points" in raw_geom and raw_geom["points"]:
            pts = [Point(float(pt[0]), float(pt[1])) for pt in raw_geom["points"] if len(pt) >= 2]
            if len(pts) == 1:
                geom = pts[0]
            elif len(pts) > 1:
                geom = MultiPoint(pts)

        if geom is None:
            attrs["geometry"] = None
            records.append(attrs)
            continue

        feat_crs = _esri_wkid_to_crs(raw_geom.get("spatialReference"), fallback=top_crs)
        geom = normalize_axis_order(geom, feat_crs)
        geom = _reproject_geometry(geom, feat_crs, target_crs=target_crs)
        attrs["geometry"] = geom
        records.append(attrs)

    return _build_geodataframe(records, target_crs=target_crs)


def fetch_arcgis_rest_layer(
    service_url: str,
    layer_id: Optional[int],
    bbox_25830: Sequence[float],
    output_path: Path,
    layer_key: str = "",
    layer_name: str = "",
    source_agency: str = "GVA_ICV",
    where: str = "1=1",
    out_fields: str = "*",
    in_sr: int = 25830,
    out_sr: int = 25830,
    page_size: int = 1000,
    force_refresh: bool = False,
    repo_root: Optional[Path] = None,
    timeout: int = 45,
    max_retries: int = 3,
) -> Tuple[Dict[str, Any], RawLayerArtifact]:
    """Consulta un sublayer ArcGIS REST con paginación automática (exceededTransferLimit) y persistencia atómica."""
    if layer_id is not None:
        query_url = f"{service_url.rstrip('/')}/{layer_id}/query"
    elif service_url.rstrip("/").endswith("/query"):
        query_url = service_url.rstrip("/")
    else:
        query_url = f"{service_url.rstrip('/')}/query"

    eff_key = layer_key or f"rest_{layer_id if layer_id is not None else 'layer'}"
    eff_name = layer_name or query_url

    if output_path.is_file() and output_path.stat().st_size > 2 and not force_refresh:
        cached_bytes = output_path.read_bytes()
        _raise_if_ogc_or_esri_error(cached_bytes, context=eff_key)
        cached_json = json.loads(cached_bytes.decode("utf-8"))
        raw_file_path = (
            output_path.resolve().relative_to(repo_root.resolve()).as_posix()
            if repo_root is not None and output_path.resolve().is_relative_to(repo_root.resolve())
            else output_path.as_posix()
        )
        artifact = RawLayerArtifact(
            layer_key=eff_key,
            layer_name=eff_name,
            source_agency=source_agency,
            service_type="ARCGIS_REST",
            endpoint_url=query_url,
            raw_file_path=raw_file_path,
            sha256=compute_sha256(output_path),
            downloaded_at_utc=datetime.fromtimestamp(output_path.stat().st_mtime, tz=timezone.utc).isoformat(),
            http_status=200,
            feature_count=len(cached_json.get("features") or []),
        )
        return cached_json, artifact

    xmin, ymin, xmax, ymax = [float(v) for v in bbox_25830[:4]]
    all_features: List[Dict[str, Any]] = []
    base_payload: Optional[Dict[str, Any]] = None
    result_offset = 0
    last_status = 200

    while True:
        params = {
            "where": where,
            "geometry": f"{xmin},{ymin},{xmax},{ymax}",
            "geometryType": "esriGeometryEnvelope",
            "inSR": str(in_sr),
            "spatialRel": "esriSpatialRelIntersects",
            "outFields": out_fields,
            "returnGeometry": "true",
            "outSR": str(out_sr),
            "resultOffset": str(result_offset),
            "resultRecordCount": str(page_size),
            "f": "json",
        }
        resp = http_get_with_retries(
            query_url,
            params=params,
            timeout=timeout,
            max_retries=max_retries,
        )
        last_status = int(resp.status_code)
        _raise_if_ogc_or_esri_error(resp.content, context=eff_key)
        page_json = resp.json()
        if base_payload is None:
            base_payload = dict(page_json)

        page_features = page_json.get("features") or []
        all_features.extend(page_features)

        if not bool(page_json.get("exceededTransferLimit", False)):
            break
        if len(page_features) == 0:
            raise RuntimeError(
                f"ArcGIS REST {query_url} devolvió exceededTransferLimit=True con 0 entidades en offset {result_offset}."
            )
        result_offset += len(page_features)

    consolidated = dict(base_payload or {})
    consolidated["features"] = all_features
    consolidated["exceededTransferLimit"] = False
    consolidated.setdefault("spatialReference", {"wkid": out_sr})

    raw_bytes = json.dumps(consolidated, ensure_ascii=False, indent=2).encode("utf-8")
    artifact = save_raw_payload_with_artifact(
        raw_bytes=raw_bytes,
        output_path=output_path,
        layer_key=eff_key,
        layer_name=eff_name,
        source_agency=source_agency,
        service_type="ARCGIS_REST",
        endpoint_url=query_url,
        http_status=last_status,
        feature_count=len(all_features),
        repo_root=repo_root,
    )
    return consolidated, artifact


# ---------------------------------------------------------------------------
# Cliente WMS GetFeatureInfo (MITECO Sensibilidad) y clientes WFS auxiliares
# ---------------------------------------------------------------------------


def _extract_wms_value_and_status(
    payload: Dict[str, Any],
    layer_name: str,
    valid_gray_range: Union[Tuple[float, float], None, object] = _UNSET,
) -> Dict[str, Any]:
    """Interpreta la respuesta JSON de WMS GetFeatureInfo gestionando NODATA y rangos válidos."""
    features = payload.get("features") or []
    if not features:
        return {
            "status": "NODATA",
            "gray_index": None,
            "properties": {},
            "raw_payload": payload,
        }

    props = dict(features[0].get("properties") or {})
    raw_val = None
    for key in ("GRAY_INDEX", "gray_index", "PALETTE_INDEX", "Value", "value", "BAND1"):
        if key in props:
            raw_val = props[key]
            break
    if raw_val is None and props:
        raw_val = next(iter(props.values()))

    if raw_val is None:
        return {
            "status": "NODATA",
            "gray_index": None,
            "properties": props,
            "raw_payload": payload,
        }

    try:
        num_val = float(raw_val)
    except (TypeError, ValueError):
        return {
            "status": "NODATA",
            "gray_index": None,
            "properties": props,
            "raw_payload": payload,
        }

    if not math.isfinite(num_val):
        return {
            "status": "NODATA",
            "gray_index": None,
            "properties": props,
            "raw_payload": payload,
        }

    if valid_gray_range is _UNSET:
        eff_range: Optional[Tuple[float, float]] = (
            None if layer_name == "ea_energia_fotovoltaica" else (0.0, 4.0)
        )
    else:
        eff_range = valid_gray_range  # type: ignore[assignment]

    if eff_range is not None:
        low, high = eff_range
        if num_val < low or num_val > high:
            return {
                "status": "NODATA",
                "gray_index": None,
                "properties": props,
                "raw_payload": payload,
            }
    elif num_val <= -999.0:
        return {
            "status": "NODATA",
            "gray_index": None,
            "properties": props,
            "raw_payload": payload,
        }

    parsed_val: Union[int, float] = (
        int(round(num_val)) if abs(num_val - round(num_val)) < 1e-6 else num_val
    )
    return {
        "status": "OK",
        "gray_index": parsed_val,
        "properties": props,
        "raw_payload": payload,
    }


def fetch_wms_getfeatureinfo_json(
    wms_url: str,
    layer_name: str,
    x_epsg25830: float,
    y_epsg25830: float,
    output_path: Path,
    layer_key: str = "",
    source_agency: str = "MITECO",
    half_box_m: float = 50.0,
    valid_gray_range: Union[Tuple[float, float], None, object] = _UNSET,
    force_refresh: bool = False,
    repo_root: Optional[Path] = None,
    timeout: int = 45,
    max_retries: int = 3,
) -> Tuple[Dict[str, Any], RawLayerArtifact]:
    """Ejecuta WMS 1.1.1 GetFeatureInfo en EPSG:25830 detectando errores HTTP/XML y NODATA."""
    eff_key = layer_key or f"wms_{layer_name}"

    if output_path.is_file() and output_path.stat().st_size > 2 and not force_refresh:
        cached_bytes = output_path.read_bytes()
        _raise_if_ogc_or_esri_error(cached_bytes, context=eff_key)
        cached_json = json.loads(cached_bytes.decode("utf-8"))
        info = _extract_wms_value_and_status(cached_json, layer_name, valid_gray_range=valid_gray_range)
        raw_file_path = (
            output_path.resolve().relative_to(repo_root.resolve()).as_posix()
            if repo_root is not None and output_path.resolve().is_relative_to(repo_root.resolve())
            else output_path.as_posix()
        )
        artifact = RawLayerArtifact(
            layer_key=eff_key,
            layer_name=layer_name,
            source_agency=source_agency,
            service_type="WMS_GETFEATUREINFO",
            endpoint_url=wms_url,
            raw_file_path=raw_file_path,
            sha256=compute_sha256(output_path),
            downloaded_at_utc=datetime.fromtimestamp(output_path.stat().st_mtime, tz=timezone.utc).isoformat(),
            http_status=200,
            feature_count=len(cached_json.get("features") or []),
        )
        return info, artifact

    params = {
        "SERVICE": "WMS",
        "VERSION": "1.1.1",
        "REQUEST": "GetFeatureInfo",
        "LAYERS": layer_name,
        "QUERY_LAYERS": layer_name,
        "STYLES": "",
        "SRS": "EPSG:25830",
        "BBOX": f"{x_epsg25830 - half_box_m},{y_epsg25830 - half_box_m},{x_epsg25830 + half_box_m},{y_epsg25830 + half_box_m}",
        "WIDTH": "101",
        "HEIGHT": "101",
        "X": "50",
        "Y": "50",
        "FORMAT": "image/png",
        "INFO_FORMAT": "application/json",
        "FEATURE_COUNT": "5",
    }
    resp = http_get_with_retries(wms_url, params=params, timeout=timeout, max_retries=max_retries)
    _raise_if_ogc_or_esri_error(resp.content, context=eff_key)
    payload = resp.json()

    artifact = save_raw_payload_with_artifact(
        raw_bytes=resp.content,
        output_path=output_path,
        layer_key=eff_key,
        layer_name=layer_name,
        source_agency=source_agency,
        service_type="WMS_GETFEATUREINFO",
        endpoint_url=wms_url,
        http_status=int(resp.status_code),
        feature_count=len(payload.get("features") or []),
        repo_root=repo_root,
    )
    info = _extract_wms_value_and_status(payload, layer_name, valid_gray_range=valid_gray_range)
    return info, artifact


def fetch_wfs_geojson_layer(
    wfs_url: str,
    type_name: str,
    bbox_25830: Sequence[float],
    output_path: Path,
    layer_key: str,
    source_agency: str,
    wfs_version: str = "2.0.0",
    force_refresh: bool = False,
    repo_root: Optional[Path] = None,
    timeout: int = 60,
    max_retries: int = 3,
) -> Tuple[gpd.GeoDataFrame, RawLayerArtifact]:
    """Descarga y parsea una capa WFS GeoServer en formato GeoJSON sobre un BBOX en EPSG:25830."""
    if output_path.is_file() and output_path.stat().st_size > 2 and not force_refresh:
        raw_bytes = output_path.read_bytes()
        gdf = parse_geoserver_geojson_to_gdf(raw_bytes, target_crs="EPSG:25830")
        raw_file_path = (
            output_path.resolve().relative_to(repo_root.resolve()).as_posix()
            if repo_root is not None and output_path.resolve().is_relative_to(repo_root.resolve())
            else output_path.as_posix()
        )
        artifact = RawLayerArtifact(
            layer_key=layer_key,
            layer_name=type_name,
            source_agency=source_agency,
            service_type="WFS_GEOJSON",
            endpoint_url=wfs_url,
            raw_file_path=raw_file_path,
            sha256=compute_sha256(output_path),
            downloaded_at_utc=datetime.fromtimestamp(output_path.stat().st_mtime, tz=timezone.utc).isoformat(),
            http_status=200,
            feature_count=len(gdf),
        )
        return gdf, artifact

    xmin, ymin, xmax, ymax = [float(v) for v in bbox_25830[:4]]
    type_param = "typeNames" if wfs_version.startswith("2") else "typeName"
    params = {
        "service": "WFS",
        "version": wfs_version,
        "request": "GetFeature",
        type_param: type_name,
        "outputFormat": "application/json",
        "srsName": "EPSG:25830",
        "bbox": f"{xmin},{ymin},{xmax},{ymax},EPSG:25830",
    }
    resp = http_get_with_retries(wfs_url, params=params, timeout=timeout, max_retries=max_retries)
    gdf = parse_geoserver_geojson_to_gdf(resp.content, target_crs="EPSG:25830")
    artifact = save_raw_payload_with_artifact(
        raw_bytes=resp.content,
        output_path=output_path,
        layer_key=layer_key,
        layer_name=type_name,
        source_agency=source_agency,
        service_type="WFS_GEOJSON",
        endpoint_url=wfs_url,
        http_status=int(resp.status_code),
        feature_count=len(gdf),
        repo_root=repo_root,
    )
    return gdf, artifact


def fetch_wfs_gml_layer(
    wfs_url: str,
    type_name: str,
    bbox_25830: Sequence[float],
    output_path: Path,
    layer_key: str,
    source_agency: str = "GVA_ICV",
    wfs_version: str = "1.1.0",
    force_refresh: bool = False,
    repo_root: Optional[Path] = None,
    timeout: int = 60,
    max_retries: int = 3,
) -> Tuple[gpd.GeoDataFrame, RawLayerArtifact]:
    """Descarga y parsea una capa WFS GML (p. ej. MapServer ICV WFS 1.1.0) sobre BBOX en EPSG:25830."""
    if output_path.is_file() and output_path.stat().st_size > 2 and not force_refresh:
        raw_bytes = output_path.read_bytes()
        gdf = parse_mapserver_gml_to_gdf(raw_bytes, target_crs="EPSG:25830")
        raw_file_path = (
            output_path.resolve().relative_to(repo_root.resolve()).as_posix()
            if repo_root is not None and output_path.resolve().is_relative_to(repo_root.resolve())
            else output_path.as_posix()
        )
        artifact = RawLayerArtifact(
            layer_key=layer_key,
            layer_name=type_name,
            source_agency=source_agency,
            service_type="WFS_GML",
            endpoint_url=wfs_url,
            raw_file_path=raw_file_path,
            sha256=compute_sha256(output_path),
            downloaded_at_utc=datetime.fromtimestamp(output_path.stat().st_mtime, tz=timezone.utc).isoformat(),
            http_status=200,
            feature_count=len(gdf),
        )
        return gdf, artifact

    xmin, ymin, xmax, ymax = [float(v) for v in bbox_25830[:4]]
    type_param = "typeNames" if wfs_version.startswith("2") else "typeName"
    params = {
        "SERVICE": "WFS",
        "VERSION": wfs_version,
        "REQUEST": "GetFeature",
        type_param: type_name,
        "SRSNAME": "EPSG:25830",
        "BBOX": f"{xmin},{ymin},{xmax},{ymax},EPSG:25830",
    }
    resp = http_get_with_retries(wfs_url, params=params, timeout=timeout, max_retries=max_retries)
    gdf = parse_mapserver_gml_to_gdf(resp.content, target_crs="EPSG:25830")
    artifact = save_raw_payload_with_artifact(
        raw_bytes=resp.content,
        output_path=output_path,
        layer_key=layer_key,
        layer_name=type_name,
        source_agency=source_agency,
        service_type="WFS_GML",
        endpoint_url=wfs_url,
        http_status=int(resp.status_code),
        feature_count=len(gdf),
        repo_root=repo_root,
    )
    return gdf, artifact
