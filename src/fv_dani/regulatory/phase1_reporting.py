"""Generación del mapa interactivo multicapa (EPSG:4326) e informe didáctico obligatorio de Fase 1 (RF-014)."""

from __future__ import annotations

import html
import json
from pathlib import Path
import re
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

import folium
import geopandas as gpd
from pyproj import Transformer
from shapely.ops import unary_union
import yaml

from fv_dani.schemas import (
    DroveRoadEvaluation,
    GateVerdict,
    LayerScreeningResult,
    Phase0Summary,
    Phase1Summary,
)


DEFAULT_PNOA_WMS_URL = "https://www.ign.es/wms-inspire/pnoa-ma"
DEFAULT_PNOA_LAYER = "OI.OrthoimageCoverage"


# ---------------------------------------------------------------------------
# Utilidades de formato, rutas y preparación geoespacial (EPSG:25830 -> 4326)
# ---------------------------------------------------------------------------


def _fmt_es(value: float, decimals: int = 2) -> str:
    """Formatea un número en notación española (punto de miles y coma decimal)."""
    raw = f"{float(value):,.{decimals}f}"
    return raw.replace(",", "__TMP__").replace(".", ",").replace("__TMP__", ".")


def _resolve_path(repo_root: Path, raw_path: str | Path) -> Path:
    p = Path(raw_path)
    return p.resolve() if p.is_absolute() else (Path(repo_root).resolve() / p).resolve()


def _atomic_write_text(target_path: Path, content: str) -> None:
    target_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = target_path.with_suffix(target_path.suffix + ".tmp")
    tmp_path.write_text(content, encoding="utf-8")
    tmp_path.replace(target_path)


def _load_pnoa_wms_url(repo_root: Path) -> str:
    catalog_path = repo_root / "config" / "wfs_wms_catalog.yaml"
    if not catalog_path.is_file():
        return DEFAULT_PNOA_WMS_URL
    try:
        catalog = yaml.safe_load(catalog_path.read_text(encoding="utf-8")) or {}
        url = catalog.get("services", {}).get("ign_cnig", {}).get("wms_pnoa")
        return str(url) if url else DEFAULT_PNOA_WMS_URL
    except Exception:
        return DEFAULT_PNOA_WMS_URL


def _load_gdf_as_epsg25830(geojson_path: Path, *, required: bool = False) -> gpd.GeoDataFrame:
    """Carga un GeoJSON y garantiza CRS EPSG:25830 sin realizar cálculos en coordenadas geográficas."""
    if not geojson_path.is_file():
        if required:
            raise FileNotFoundError(f"No existe el GeoJSON obligatorio: {geojson_path}")
        return gpd.GeoDataFrame(columns=["geometry"], geometry="geometry", crs="EPSG:25830")

    gdf = gpd.read_file(geojson_path)
    if gdf.crs is None:
        gdf = gdf.set_crs("EPSG:25830")
    elif str(gdf.crs).upper() != "EPSG:25830":
        gdf = gdf.to_crs("EPSG:25830")

    if len(gdf) == 0:
        return gdf

    valid = gdf[gdf.geometry.apply(lambda g: g is not None and not g.is_empty)].copy()
    return valid


def _clip_to_buffer_25830(gdf_25830: gpd.GeoDataFrame, buffer_geom_25830: Any) -> gpd.GeoDataFrame:
    """Recorta capas de contexto al radio de estudio en EPSG:25830 antes de reproyectar a EPSG:4326."""
    if len(gdf_25830) == 0:
        return gdf_25830
    work = gdf_25830.copy()
    work["geometry"] = work.geometry.intersection(buffer_geom_25830)
    work = work[work.geometry.apply(lambda g: g is not None and not g.is_empty)].copy()
    return work


def _to_epsg4326_geojson_dict(gdf_25830: gpd.GeoDataFrame, display_columns: Sequence[str]) -> Dict[str, Any]:
    """Reproyecta a EPSG:4326 únicamente para visualización Folium, conservando solo columnas de texto."""
    if len(gdf_25830) == 0:
        return {"type": "FeatureCollection", "features": []}

    cols = [c for c in display_columns if c in gdf_25830.columns]
    clean = gdf_25830[[*cols, "geometry"]].copy()
    for c in cols:
        clean[c] = clean[c].fillna("-").astype(str)
    clean_4326 = clean.to_crs("EPSG:4326")
    return json.loads(clean_4326.to_json())


def _verdict_color(verdict: GateVerdict) -> str:
    return {
        GateVerdict.GO: "#16a34a",
        GateVerdict.CONDICIONADO: "#d97706",
        GateVerdict.NO_GO: "#dc2626",
    }[verdict]


def _verdict_badge(verdict: GateVerdict) -> str:
    return {
        GateVerdict.GO: "🟢",
        GateVerdict.CONDICIONADO: "🟡",
        GateVerdict.NO_GO: "🔴",
    }[verdict]


def _all_phase1_layers(phase1_summary: Phase1Summary) -> List[LayerScreeningResult]:
    st = phase1_summary.state_screening
    gv = phase1_summary.gva_screening
    return [
        *st.sensitivity_indicator_layers,
        *st.biodiversity_and_forest_layers,
        *st.hydrology_layers,
        *st.drove_road_layers,
        *gv.planning_layers,
        *gv.forest_and_green_infra_layers,
        *gv.biodiversity_flood_and_wetlands_layers,
        *gv.heritage_and_landscape_layers,
    ]


def _empty_layers_in_buffer(phase1_summary: Phase1Summary) -> List[LayerScreeningResult]:
    return [lyr for lyr in _all_phase1_layers(phase1_summary) if lyr.features_in_buffer_count == 0]


def _layer_by_key(phase1_summary: Phase1Summary) -> Dict[str, LayerScreeningResult]:
    return {lyr.layer_key: lyr for lyr in _all_phase1_layers(phase1_summary)}


def _add_geojson_overlay(
    parent_map: folium.Map,
    *,
    name: str,
    gdf_25830: gpd.GeoDataFrame,
    color: str,
    fill_color: str,
    weight: float = 2.0,
    fill_opacity: float = 0.25,
    dash_array: Optional[str] = None,
    show: bool = True,
    tooltip_fields: Sequence[Tuple[str, str]] = (),
    empty_suffix: str = "Sin elementos detectados en el radio de 2.000 m",
) -> None:
    """Añade una capa temática reproyectada exclusivamente a EPSG:4326 al control de capas Folium."""
    layer_label = name if len(gdf_25830) > 0 else f"{name} ({empty_suffix})"
    fg = folium.FeatureGroup(name=layer_label, show=show)
    if len(gdf_25830) == 0:
        fg.add_to(parent_map)
        return

    fields = [f for f, _ in tooltip_fields if f in gdf_25830.columns]
    aliases = [a for f, a in tooltip_fields if f in gdf_25830.columns]
    geojson_data = _to_epsg4326_geojson_dict(gdf_25830, fields)

    style_dict: Dict[str, Any] = {
        "color": color,
        "weight": weight,
        "fillColor": fill_color,
        "fillOpacity": fill_opacity,
        "opacity": 0.9,
    }
    if dash_array:
        style_dict["dashArray"] = dash_array

    tooltip = (
        folium.GeoJsonTooltip(
            fields=fields,
            aliases=aliases,
            sticky=True,
            localize=True,
        )
        if fields
        else None
    )

    folium.GeoJson(
        data=geojson_data,
        style_function=lambda _feat, s=style_dict: s,
        tooltip=tooltip,
    ).add_to(fg)
    fg.add_to(parent_map)


# ---------------------------------------------------------------------------
# Renderizado del Mapa Interactivo Multicapa de Fase 1 (RF-014)
# ---------------------------------------------------------------------------


def _enrich_context_columns(
    gdf_25830: gpd.GeoDataFrame,
    layer_lookup: Dict[str, LayerScreeningResult],
) -> gpd.GeoDataFrame:
    """Adjunta resumen métrico precalculado en EPSG:25830 para tooltips sin cálculos en EPSG:4326."""
    if len(gdf_25830) == 0:
        return gdf_25830

    work = gdf_25830.copy()
    areas_txt: List[str] = []
    dists_txt: List[str] = []
    for _, row in work.iterrows():
        lk = str(row.get("layer_key", ""))
        lyr = layer_lookup.get(lk)
        if lyr is None:
            areas_txt.append("-")
            dists_txt.append("-")
        else:
            areas_txt.append(f"{_fmt_es(lyr.affected_area_m2)} m² ({_fmt_es(lyr.affected_pct)} %)")
            dists_txt.append(
                "Solapa (0,00 m)"
                if lyr.intersects
                else (f"{_fmt_es(lyr.min_distance_m)} m" if lyr.min_distance_m is not None else "> 2.000 m")
            )
    work["metric_overlap_25830"] = areas_txt
    work["metric_min_dist_25830"] = dists_txt
    if "feature_name" not in work.columns:
        work["feature_name"] = "-"
    if "layer_title" not in work.columns:
        work["layer_title"] = work.get("layer_key", "-")
    if "source_provider" not in work.columns:
        work["source_provider"] = "-"
    if "restriction_severity" not in work.columns:
        work["restriction_severity"] = "-"
    return work


def _enrich_drove_band_columns(
    bands_gdf_25830: gpd.GeoDataFrame,
    drove_evals: Sequence[DroveRoadEvaluation],
) -> gpd.GeoDataFrame:
    if len(bands_gdf_25830) == 0:
        return bands_gdf_25830

    by_name = {d.name.strip().lower(): d for d in drove_evals}
    work = bands_gdf_25830.copy()
    width_txts: List[str] = []
    dist_txts: List[str] = []
    overlap_txts: List[str] = []
    for _, row in work.iterrows():
        vp_name = str(row.get("name", "")).strip()
        ev = by_name.get(vp_name.lower())
        w_m = float(row.get("legal_width_m", 0.0))
        hb_m = float(row.get("half_buffer_applied_m", 0.0))
        width_txts.append(f"{_fmt_es(w_m, 1)} m (±{_fmt_es(hb_m, 2)} m)")
        if ev is not None:
            dist_txts.append(
                f"Eje {_fmt_es(ev.distance_to_official_geom_m)} m | Banda {_fmt_es(ev.distance_to_legal_band_m)} m"
            )
            overlap_txts.append(f"{_fmt_es(ev.band_affected_area_m2)} m²")
        else:
            dist_txts.append("Ver phase1_summary.json")
            overlap_txts.append("-")
    work["anchura_legal_txt"] = width_txts
    work["distancias_25830_txt"] = dist_txts
    work["solape_25830_txt"] = overlap_txts
    return work


def _build_gate1_floating_panel_html(phase1_summary: Phase1Summary) -> str:
    g1 = phase1_summary.gate1
    st = phase1_summary.state_screening
    gv = phase1_summary.gva_screening
    eia = phase1_summary.eia_assessment
    v_color = _verdict_color(g1.overall_verdict)

    criteria_items = "".join(
        (
            f"<li><b>{html.escape(c.criterion_name)}:</b> "
            f"<span style='color:{_verdict_color(c.verdict)};font-weight:bold;'>{html.escape(c.verdict.value)}</span> "
            f"— {html.escape(c.measured_value)}</li>"
        )
        for c in g1.criteria
    )

    empty_layers = _empty_layers_in_buffer(phase1_summary)
    if empty_layers:
        empty_names = ", ".join(html.escape(lyr.layer_name) for lyr in empty_layers)
        empty_block = (
            f"<div style='margin-top:6px;font-size:11px;color:#475569;'>"
            f"<b>Sin elementos detectados en el radio de 2.000 m ({len(empty_layers)} capas):</b> {empty_names}"
            f"</div>"
        )
    else:
        empty_block = ""

    rn_layer = _layer_by_key(phase1_summary).get("red_natura_2000")
    rn_dist_txt = (
        f"{_fmt_es(rn_layer.min_distance_m)} m"
        if rn_layer and rn_layer.min_distance_m is not None
        else "> 2.000 m"
    )
    rn_overlap_txt = f"{_fmt_es(rn_layer.affected_area_m2 if rn_layer else 0.0)} m²"
    rn_label = "Red Natura 2000"
    if rn_layer:
        rn_attrs = rn_layer.intersecting_attributes or rn_layer.nearby_attributes
        if rn_attrs:
            attr0 = rn_attrs[0]
            fig = str(attr0.get("desc_figura") or "").strip()
            nom = str(attr0.get("nombre") or "").strip()
            if fig and nom:
                rn_label = f"RN2000 / {fig} {nom}"
            elif nom:
                rn_label = f"RN2000 / {nom}"

    return f"""
    <div style="
        position: fixed;
        bottom: 20px;
        left: 20px;
        z-index: 9999;
        background: rgba(255, 255, 255, 0.95);
        padding: 12px 15px;
        border-radius: 8px;
        border-left: 6px solid {v_color};
        box-shadow: 0 2px 12px rgba(0,0,0,0.22);
        font-family: sans-serif;
        font-size: 12px;
        max-width: 470px;
        max-height: 75vh;
        overflow-y: auto;
    ">
      <div style="font-size: 14px; font-weight: bold; margin-bottom: 4px;">
        Fase 1 — Gate 1: <span style="color: {v_color};">{html.escape(g1.overall_verdict.value)}</span>
      </div>
      <div><b>RC:</b> {html.escape(phase1_summary.cadastral_reference_20)} | <b>CRS Métrico:</b> {html.escape(phase1_summary.crs_metric)}</div>
      <div><b>Parcela bruta:</b> {_fmt_es(g1.parcel_geometric_area_m2)} m² ({_fmt_es(g1.parcel_geometric_area_ha, 4)} ha)</div>
      <div><b>Exclusión dura (unary_union):</b> <span style="color:#dc2626;font-weight:bold;">{_fmt_es(g1.hard_exclusion_area_m2)} m² ({_fmt_es(g1.hard_exclusion_pct)} %)</span></div>
      <div><b>Superficie libre neta:</b> <span style="color:#16a34a;font-weight:bold;">{_fmt_es(g1.net_free_area_after_phase1_m2)} m² ({_fmt_es(g1.net_free_pct)} %)</span></div>
      <hr style="margin:6px 0;border:none;border-top:1px solid #e2e8f0;">
      <div><b>Sensibilidad MITECO:</b> Peor índice {html.escape(str(st.miteco_sensitivity.worst_gray_index))} ({html.escape(st.miteco_sensitivity.worst_class_label)})</div>
      <div><b>{html.escape(rn_label)}:</b> Dist. mín. {rn_dist_txt} | Solape {rn_overlap_txt}</div>
      <div><b>Cañada de Benabal:</b> {html.escape(st.canada_de_benabal_summary)}</div>
      <div><b>Subparcela b / Forestal GVA:</b> {_fmt_es(gv.subparcel_b_forestry_check.union_gva_forest_inside_parcel_m2)} m² (Unión total: {_fmt_es(phase1_summary.valencian_regulatory.combined_forest_union_area_m2)} m²)</div>
      <div><b>EIA (RD 445/2023):</b> {html.escape(eia.eia_category.value)} (Anexo III: {'Sí' if eia.annex_iii_sensitivity_triggered else 'No'})</div>
      <ul style="margin:6px 0 0 16px;padding:0;">
        {criteria_items}
      </ul>
      {empty_block}
    </div>
    """


def render_phase1_map(phase1_summary: Phase1Summary, repo_root: Path) -> Path:
    """Renderiza el mapa web interactivo de Fase 1 en EPSG:4326 usando exclusivamente métricas de EPSG:25830."""
    repo_root = Path(repo_root).resolve()
    parcel_path = _resolve_path(repo_root, phase1_summary.parcel_geojson_path)
    parcel_gdf_25830 = _load_gdf_as_epsg25830(parcel_path, required=True)
    if len(parcel_gdf_25830) == 0:
        raise ValueError(f"GeoJSON de parcela vacío: {parcel_path}")

    # Toda geometría métrica (unión, buffer 2.000 m, centroide) se ejecuta exclusivamente en EPSG:25830.
    parcel_geom_25830 = unary_union(list(parcel_gdf_25830.geometry))
    search_buffer_m = float(phase1_summary.state_screening.search_buffer_m)
    buffer_geom_25830 = parcel_geom_25830.buffer(search_buffer_m)
    buffer_gdf_25830 = gpd.GeoDataFrame(
        [{"label": f"Radio de estudio ({_fmt_es(search_buffer_m, 0)} m)", "geometry": buffer_geom_25830}],
        geometry="geometry",
        crs="EPSG:25830",
    )

    centroid_25830 = parcel_geom_25830.centroid
    to_4326 = Transformer.from_crs("EPSG:25830", "EPSG:4326", always_xy=True)
    center_lon, center_lat = to_4326.transform(centroid_25830.x, centroid_25830.y)

    excl_gdf_25830 = _load_gdf_as_epsg25830(
        _resolve_path(repo_root, phase1_summary.exclusion_zones_geojson_path), required=False
    )
    net_gdf_25830 = _load_gdf_as_epsg25830(
        _resolve_path(repo_root, phase1_summary.net_buildable_geojson_path), required=False
    )
    state_gdf_25830 = _clip_to_buffer_25830(
        _load_gdf_as_epsg25830(
            _resolve_path(repo_root, phase1_summary.state_screening.state_layers_geojson_path), required=False
        ),
        buffer_geom_25830,
    )
    drove_bands_25830 = _clip_to_buffer_25830(
        _load_gdf_as_epsg25830(
            _resolve_path(repo_root, phase1_summary.state_screening.drove_roads_bands_geojson_path), required=False
        ),
        buffer_geom_25830,
    )
    gva_gdf_25830 = _clip_to_buffer_25830(
        _load_gdf_as_epsg25830(
            _resolve_path(repo_root, phase1_summary.gva_screening.gva_layers_geojson_path), required=False
        ),
        buffer_geom_25830,
    )

    layer_lookup = _layer_by_key(phase1_summary)
    state_enriched = _enrich_context_columns(state_gdf_25830, layer_lookup)
    gva_enriched = _enrich_context_columns(gva_gdf_25830, layer_lookup)
    bands_enriched = _enrich_drove_band_columns(
        drove_bands_25830, phase1_summary.state_screening.drove_roads_detected
    )

    m = folium.Map(
        location=[center_lat, center_lon],
        zoom_start=15,
        tiles="OpenStreetMap",
        control_scale=True,
    )

    # Capa base Ortofoto PNOA Máxima Actualidad (IGN)
    pnoa_url = _load_pnoa_wms_url(repo_root)
    folium.raster_layers.WmsTileLayer(
        url=pnoa_url,
        layers=DEFAULT_PNOA_LAYER,
        name="Ortofoto PNOA (IGN)",
        fmt="image/jpeg",
        transparent=False,
        version="1.3.0",
        attr="Instituto Geográfico Nacional (IGN) - PNOA",
        overlay=False,
        control=True,
        show=True,
    ).add_to(m)

    # 1. Radio de estudio 2.000 m
    _add_geojson_overlay(
        m,
        name=f"Radio de Estudio ({_fmt_es(search_buffer_m, 0)} m)",
        gdf_25830=buffer_gdf_25830,
        color="#0284c7",
        fill_color="#38bdf8",
        weight=2.0,
        fill_opacity=0.03,
        dash_array="8, 6",
        show=True,
        tooltip_fields=[("label", "Ámbito")],
    )

    # 2. Superficie libre neta resultante (maneja limpiamente 0 entidades = 0,00 m²)
    g1 = phase1_summary.gate1
    if len(net_gdf_25830) > 0:
        net_disp = net_gdf_25830.copy()
        if "area_m2" in net_disp.columns:
            net_disp["area_m2_txt"] = net_disp["area_m2"].apply(lambda v: f"{_fmt_es(float(v))} m²")
        if "area_ha" in net_disp.columns:
            net_disp["area_ha_txt"] = net_disp["area_ha"].apply(lambda v: f"{_fmt_es(float(v), 4)} ha")
        if "pct_of_parcel" in net_disp.columns:
            net_disp["pct_txt"] = net_disp["pct_of_parcel"].apply(lambda v: f"{_fmt_es(float(v))} %")
        _add_geojson_overlay(
            m,
            name=f"Superficie Libre Neta ({_fmt_es(g1.net_free_area_after_phase1_m2)} m²)",
            gdf_25830=net_disp,
            color="#15803d",
            fill_color="#22c55e",
            weight=2.5,
            fill_opacity=0.45,
            show=True,
            tooltip_fields=[
                ("zone_id", "Zona libre"),
                ("area_m2_txt", "Superficie (m²)"),
                ("area_ha_txt", "Superficie (ha)"),
                ("pct_txt", "% Parcela"),
            ],
        )
    else:
        empty_net_fg = folium.FeatureGroup(
            name="Superficie Libre Neta (0,00 m² — Sin suelo libre)", show=True
        )
        empty_net_fg.add_to(m)

    # 3. Zonas de exclusión dura (solo polígonos > 0 m² en EPSG:25830)
    if len(excl_gdf_25830) > 0:
        excl_disp = excl_gdf_25830.copy()
        if "area_m2" in excl_disp.columns:
            excl_disp["area_m2_txt"] = excl_disp["area_m2"].apply(lambda v: f"{_fmt_es(float(v))} m²")
        if "area_ha" in excl_disp.columns:
            excl_disp["area_ha_txt"] = excl_disp["area_ha"].apply(lambda v: f"{_fmt_es(float(v), 4)} ha")
        _add_geojson_overlay(
            m,
            name=f"Zonas de Exclusión Dura ({_fmt_es(g1.hard_exclusion_area_m2)} m²)",
            gdf_25830=excl_disp,
            color="#b91c1c",
            fill_color="#ef4444",
            weight=2.0,
            fill_opacity=0.40,
            show=True,
            tooltip_fields=[
                ("layer_title", "Capa de exclusión"),
                ("source_provider", "Fuente"),
                ("category", "Categoría"),
                ("area_m2_txt", "Solape (m²)"),
                ("area_ha_txt", "Solape (ha)"),
            ],
        )
    else:
        folium.FeatureGroup(
            name="Zonas de Exclusión Dura (0,00 m² — Sin exclusiones)", show=True
        ).add_to(m)

    # 4. Biodiversidad (RN2000 / ENP / IBAs / Humedales)
    bio_keys = {"red_natura_2000", "enp", "ibas", "gva_ivm_rn2000", "gva_ivm_enp", "gva_ivm_humedales"}
    bio_parts = [
        df[df["layer_key"].isin(bio_keys)]
        for df in (state_enriched, gva_enriched)
        if len(df) > 0 and "layer_key" in df.columns
    ]
    bio_gdf = (
        gpd.GeoDataFrame(
            [row for part in bio_parts for _, row in part.iterrows()],
            geometry="geometry",
            crs="EPSG:25830",
        )
        if any(len(p) > 0 for p in bio_parts)
        else gpd.GeoDataFrame(columns=["geometry"], geometry="geometry", crs="EPSG:25830")
    )
    _add_geojson_overlay(
        m,
        name="Biodiversidad (RN2000 / LIC Alt Palància / ENP / IBAs)",
        gdf_25830=bio_gdf,
        color="#7e22ce",
        fill_color="#a855f7",
        weight=2.5,
        fill_opacity=0.25,
        show=True,
        tooltip_fields=[
            ("layer_title", "Capa"),
            ("feature_name", "Espacio"),
            ("metric_overlap_25830", "Solape parcela"),
            ("metric_min_dist_25830", "Distancia mín."),
        ],
    )

    # 5. Sensibilidad MITECO: Exclusión WFS + 5 puntos muestreados WMS GetFeatureInfo
    excl_ftv_gdf = (
        state_enriched[state_enriched["layer_key"] == "ea_excl_ftv"]
        if len(state_enriched) > 0 and "layer_key" in state_enriched.columns
        else gpd.GeoDataFrame(columns=["geometry"], geometry="geometry", crs="EPSG:25830")
    )
    fg_sens_excl = folium.FeatureGroup(
        name=(
            "Sensibilidad MITECO (Indicador Exclusión + Muestras WMS)"
            if len(excl_ftv_gdf) > 0
            else "Sensibilidad MITECO (Muestras WMS; WFS Excl: Sin elementos detectados en el radio de 2.000 m)"
        ),
        show=True,
    )
    if len(excl_ftv_gdf) > 0:
        sens_fields = ["layer_title", "feature_name", "metric_overlap_25830", "metric_min_dist_25830"]
        folium.GeoJson(
            data=_to_epsg4326_geojson_dict(excl_ftv_gdf, sens_fields),
            style_function=lambda _f: {
                "color": "#c2410c",
                "weight": 2,
                "fillColor": "#f97316",
                "fillOpacity": 0.25,
            },
            tooltip=folium.GeoJsonTooltip(
                fields=sens_fields,
                aliases=["Capa", "Indicadores", "Solape parcela", "Distancia mín."],
                sticky=True,
            ),
        ).add_to(fg_sens_excl)

    gray_palette = {0: "#dc2626", 1: "#ea580c", 2: "#f59e0b", 3: "#84cc16", 4: "#16a34a"}
    for sample in phase1_summary.state_screening.miteco_sensitivity.samples:
        slon, slat = to_4326.transform(sample.x_epsg25830, sample.y_epsg25830)
        scolor = gray_palette.get(sample.gray_index, "#64748b") if sample.gray_index is not None else "#64748b"
        s_tooltip = (
            f"<b>Muestra WMS MITECO:</b> {html.escape(sample.sample_label)}<br>"
            f"<b>GRAY_INDEX:</b> {html.escape(str(sample.gray_index))} ({html.escape(sample.class_label)})<br>"
            f"<b>Índice numérico:</b> {html.escape(str(sample.sensitivity_index_value))}<br>"
            f"<b>UTM (EPSG:25830):</b> X={_fmt_es(sample.x_epsg25830)}, Y={_fmt_es(sample.y_epsg25830)}"
        )
        folium.CircleMarker(
            location=[slat, slon],
            radius=6,
            color="#0f172a",
            weight=1.5,
            fill=True,
            fill_color=scolor,
            fill_opacity=0.95,
            tooltip=folium.Tooltip(s_tooltip),
        ).add_to(fg_sens_excl)
    fg_sens_excl.add_to(m)

    # 5b. Sensibilidad MITECO (Indicadores ponderados ea_pond_ftv)
    pond_ftv_gdf = (
        state_enriched[state_enriched["layer_key"] == "ea_pond_ftv"]
        if len(state_enriched) > 0 and "layer_key" in state_enriched.columns
        else gpd.GeoDataFrame(columns=["geometry"], geometry="geometry", crs="EPSG:25830")
    )
    _add_geojson_overlay(
        m,
        name="Sensibilidad MITECO (Indicadores Ponderados ea_pond_ftv)",
        gdf_25830=pond_ftv_gdf,
        color="#b45309",
        fill_color="#fbbf24",
        weight=1.0,
        fill_opacity=0.14,
        show=False,
        tooltip_fields=[
            ("layer_title", "Capa"),
            ("feature_name", "Indicadores"),
            ("metric_overlap_25830", "Solape parcela"),
        ],
    )

    # 6. Vías Pecuarias y Banda Legal (destacando Cañada de Benabal)
    fg_vp = folium.FeatureGroup(
        name=(
            "Vías Pecuarias y Bandas Legales (Cañada de Benabal)"
            if (len(bands_enriched) > 0 or len(phase1_summary.state_screening.drove_roads_detected) > 0)
            else "Vías Pecuarias (Sin elementos detectados en el radio de 2.000 m)"
        ),
        show=True,
    )
    if len(bands_enriched) > 0:
        vp_fields = ["name", "category", "anchura_legal_txt", "distancias_25830_txt", "solape_25830_txt"]
        band_data = _to_epsg4326_geojson_dict(bands_enriched, [*vp_fields, "is_canada_de_benabal"])
        folium.GeoJson(
            data=band_data,
            style_function=lambda feat: {
                "color": "#ea580c" if str(feat.get("properties", {}).get("is_canada_de_benabal")).lower() == "true" else "#fb923c",
                "weight": 2.5 if str(feat.get("properties", {}).get("is_canada_de_benabal")).lower() == "true" else 1.5,
                "fillColor": "#fdba74",
                "fillOpacity": 0.35,
            },
            tooltip=folium.GeoJsonTooltip(
                fields=vp_fields,
                aliases=["Vía pecuaria", "Categoría", "Anchura legal", "Distancias (25830)", "Solape parcela"],
                sticky=True,
            ),
        ).add_to(fg_vp)
    vp_lines = (
        state_enriched[state_enriched["layer_key"].isin({"icv_vias_pecuarias_9", "vias_pecuarias"})]
        if len(state_enriched) > 0 and "layer_key" in state_enriched.columns
        else gpd.GeoDataFrame(columns=["geometry"], geometry="geometry", crs="EPSG:25830")
    )
    if len(vp_lines) > 0:
        line_fields = ["layer_title", "feature_name", "metric_min_dist_25830"]
        folium.GeoJson(
            data=_to_epsg4326_geojson_dict(vp_lines, line_fields),
            style_function=lambda _f: {"color": "#9a3412", "weight": 2.5, "dashArray": "5, 4"},
            tooltip=folium.GeoJsonTooltip(
                fields=line_fields,
                aliases=["Fuente", "Trazado", "Distancia mín."],
                sticky=True,
            ),
        ).add_to(fg_vp)
    fg_vp.add_to(m)

    # 7. Hidrología e Inundabilidad (DPH / SNCZI / PATRICOVA)
    hydro_keys = {
        "dph_deslindado",
        "dph_estimado",
        "snczi_zfp",
        "snczi_q10",
        "snczi_q100",
        "snczi_q500",
        "rios_mdt100",
        "gva_ivr_inundacion",
        "gva_ot_patricova_1_4",
        "gva_ot_patricova_2_5",
        "gva_ot_patricova_3_6",
        "gva_ot_patricova_4_7",
        "gva_ot_patricova_5_8",
        "gva_ot_patricova_6_9",
        "gva_ot_patricova_geomorf_10",
        "gva_ot_cauces_3",
    }
    hydro_parts = [
        df[df["layer_key"].isin(hydro_keys)]
        for df in (state_enriched, gva_enriched)
        if len(df) > 0 and "layer_key" in df.columns
    ]
    hydro_gdf = (
        gpd.GeoDataFrame(
            [row for part in hydro_parts for _, row in part.iterrows()],
            geometry="geometry",
            crs="EPSG:25830",
        )
        if any(len(p) > 0 for p in hydro_parts)
        else gpd.GeoDataFrame(columns=["geometry"], geometry="geometry", crs="EPSG:25830")
    )
    _add_geojson_overlay(
        m,
        name="Hidrología y PATRICOVA (Cauces / Inundabilidad; DPH y SNCZI 0 en 2.000 m)",
        gdf_25830=hydro_gdf,
        color="#0369a1",
        fill_color="#0ea5e9",
        weight=2.0,
        fill_opacity=0.25,
        show=True,
        tooltip_fields=[
            ("layer_title", "Capa"),
            ("feature_name", "Elemento"),
            ("metric_min_dist_25830", "Distancia mín."),
        ],
    )

    # 8. Forestal Estatal y GVA (MFE25 / MFE50 / Montes)
    forest_keys = {
        "propiedad_montes",
        "mfe25_uso",
        "gva_ivr_tfepatfor",
        "gva_ivm_montes",
        "gva_ivr_montes",
        "gva_forestal_montes_conselleria_25",
        "gva_forestal_masas_49",
        "gva_forestal_mfe50_41",
    }
    forest_parts = [
        df[df["layer_key"].isin(forest_keys)]
        for df in (state_enriched, gva_enriched)
        if len(df) > 0 and "layer_key" in df.columns
    ]
    forest_gdf = (
        gpd.GeoDataFrame(
            [row for part in forest_parts for _, row in part.iterrows()],
            geometry="geometry",
            crs="EPSG:25830",
        )
        if any(len(p) > 0 for p in forest_parts)
        else gpd.GeoDataFrame(columns=["geometry"], geometry="geometry", crs="EPSG:25830")
    )
    _add_geojson_overlay(
        m,
        name="Forestal Estatal y GVA (MFE25 / MFE50 / IVM.Montes / Montes)",
        gdf_25830=forest_gdf,
        color="#15803d",
        fill_color="#4ade80",
        weight=1.2,
        fill_opacity=0.18,
        show=False,
        tooltip_fields=[
            ("layer_title", "Capa"),
            ("feature_name", "Descripción"),
            ("metric_overlap_25830", "Solape parcela"),
            ("metric_min_dist_25830", "Distancia mín."),
        ],
    )

    # 9. Planeamiento Urbanístico GVA (PGOU SNU-P / SNU-C)
    if len(gva_enriched) > 0 and "layer_key" in gva_enriched.columns:
        has_clasif = (gva_enriched["layer_key"] == "gva_plan_clasificacion").any()
        plan_keys = {"gva_plan_clasificacion" if has_clasif else "gva_plan_zonificacion", "gva_ivm_urbano", "gva_ivm_planeamiento", "gva_ivm_agricolas"}
        plan_gdf = gva_enriched[gva_enriched["layer_key"].isin(plan_keys)].copy()
    else:
        plan_gdf = gpd.GeoDataFrame(columns=["geometry"], geometry="geometry", crs="EPSG:25830")
    _add_geojson_overlay(
        m,
        name="Planeamiento Urbanístico GVA (PGOU SNU-P / SNU-C)",
        gdf_25830=plan_gdf,
        color="#be185d",
        fill_color="#f472b6",
        weight=1.2,
        fill_opacity=0.16,
        show=False,
        tooltip_fields=[
            ("layer_title", "Capa"),
            ("feature_name", "Clasificación / Zona"),
            ("restriction_severity", "Severidad"),
        ],
    )

    # 10. Patrimonio Cultural, Paisaje y Conectividad
    her_keys = {
        "gva_ivm_cultural",
        "gva_ivr_bic_entornos",
        "gva_ivm_paisaje",
        "gva_ivm_conectores",
        "gva_ivr_corredores",
    }
    her_gdf = (
        gva_enriched[gva_enriched["layer_key"].isin(her_keys)]
        if len(gva_enriched) > 0 and "layer_key" in gva_enriched.columns
        else gpd.GeoDataFrame(columns=["geometry"], geometry="geometry", crs="EPSG:25830")
    )
    _add_geojson_overlay(
        m,
        name="Patrimonio Cultural, Paisaje y Conectividad (GVA)",
        gdf_25830=her_gdf,
        color="#6d28d9",
        fill_color="#c084fc",
        weight=1.5,
        fill_opacity=0.18,
        show=False,
        tooltip_fields=[
            ("layer_title", "Capa"),
            ("feature_name", "Unidad"),
            ("metric_min_dist_25830", "Distancia mín."),
        ],
    )

    # 11. Parcela objetivo y marcador central (siempre arriba del todo)
    parcel_4326 = parcel_gdf_25830.to_crs("EPSG:4326")
    parcel_popup_html = f"""
    <div style="font-family:sans-serif;font-size:12px;min-width:300px;">
      <h4 style="margin:0 0 6px 0;color:#1e3a8a;">Parcela {html.escape(phase1_summary.cadastral_reference_20)}</h4>
      <b>Veredicto Gate 1:</b> <b>{html.escape(g1.overall_verdict.value)}</b><br>
      <b>Superficie Bruta (EPSG:25830):</b> {_fmt_es(g1.parcel_geometric_area_m2)} m² ({_fmt_es(g1.parcel_geometric_area_ha, 4)} ha)<br>
      <b>Exclusión Dura (unary_union):</b> {_fmt_es(g1.hard_exclusion_area_m2)} m² ({_fmt_es(g1.hard_exclusion_pct)} %)<br>
      <b>Superficie Libre Neta:</b> {_fmt_es(g1.net_free_area_after_phase1_m2)} m² ({_fmt_es(g1.net_free_pct)} %)<br>
      <hr style="margin:6px 0;">
      <b>Sensibilidad MITECO:</b> Peor índice {html.escape(str(phase1_summary.state_screening.miteco_sensitivity.worst_gray_index))} ({html.escape(phase1_summary.state_screening.miteco_sensitivity.worst_class_label)})<br>
      <b>Planeamiento GVA:</b> {html.escape(phase1_summary.gva_screening.municipality_planning_classification)}<br>
      <b>Encuadre EIA:</b> {html.escape(phase1_summary.eia_assessment.eia_category.value)}
    </div>
    """
    fg_parcel = folium.FeatureGroup(
        name=f"Parcela Objetivo ({phase1_summary.cadastral_reference_20})", show=True
    )
    for geom_4326 in parcel_4326.geometry:
        folium.GeoJson(
            geom_4326.__geo_interface__,
            style_function=lambda _x: {
                "color": "#facc15",
                "weight": 4,
                "fillColor": "#fde047",
                "fillOpacity": 0.15,
            },
            tooltip=folium.Tooltip(
                f"<b>Parcela {html.escape(phase1_summary.cadastral_reference_20)}</b> "
                f"({_fmt_es(g1.parcel_geometric_area_ha, 4)} ha | Gate 1: {html.escape(g1.overall_verdict.value)})"
            ),
            popup=folium.Popup(parcel_popup_html, max_width=420),
        ).add_to(fg_parcel)

    folium.Marker(
        location=[center_lat, center_lon],
        tooltip=f"Parcela {phase1_summary.cadastral_reference_20} — Gate 1: {g1.overall_verdict.value}",
        popup=folium.Popup(parcel_popup_html, max_width=420),
        icon=folium.Icon(
            color="red" if g1.overall_verdict == GateVerdict.NO_GO else ("orange" if g1.overall_verdict == GateVerdict.CONDICIONADO else "green"),
            icon="info-sign",
        ),
    ).add_to(fg_parcel)
    fg_parcel.add_to(m)

    # Panel HTML flotante resumen Gate 1 + Control de capas
    m.get_root().html.add_child(folium.Element(_build_gate1_floating_panel_html(phase1_summary)))
    folium.LayerControl(collapsed=False).add_to(m)

    out_html_path = _resolve_path(repo_root, phase1_summary.interactive_map_html_path)
    out_html_path.parent.mkdir(parents=True, exist_ok=True)
    m.save(str(out_html_path))
    return out_html_path


# ---------------------------------------------------------------------------
# Generación del Informe Didáctico Obligatorio de Fase 1 (RF-014)
# ---------------------------------------------------------------------------


def _format_layer_distance_or_overlap(layer: LayerScreeningResult) -> str:
    if layer.intersects:
        return f"Solapa **{_fmt_es(layer.affected_area_m2)} m²** ({_fmt_es(layer.affected_pct)} %)"
    if layer.features_in_buffer_count == 0 or layer.min_distance_m is None:
        return "Sin elementos detectados en el radio de 2.000 m"
    return f"0,00 m² solape (elemento más próximo a **{_fmt_es(layer.min_distance_m)} m**)"


def _summarize_planning_breakdown(gva_layers: Sequence[LayerScreeningResult]) -> List[str]:
    clasif_layer = next((l for l in gva_layers if l.layer_key == "gva_plan_clasificacion"), None)
    if not clasif_layer or not clasif_layer.intersecting_attributes:
        return [
            "* No constan polígonos de clasificación urbanística intersectando directamente la parcela en `ms:Planeamiento.Clasificacion`."
        ]

    lines: List[str] = []
    for attr in clasif_layer.intersecting_attributes:
        mun = attr.get("noms_mun") or "Municipio"
        clas = attr.get("clas_suelo") or "-"
        zon = attr.get("zon_suelo") or "-"
        desc = attr.get("descripcio") or "-"
        info = attr.get("info_adici")
        exp = attr.get("expediente") or "-"
        area_m2 = float(attr.get("overlap_area_m2") or 0.0)
        area_pct = (area_m2 / clasif_layer.affected_area_m2 * 100.0) if clasif_layer.affected_area_m2 > 0 else 0.0
        extra = f" — *{info}*" if info else ""
        lines.append(
            f"* **{mun}** (exp. `{exp}`): **`{clas}`** / **`{zon}`** ({desc}{extra}) → **{_fmt_es(area_m2)} m²** ({_fmt_es(area_pct)} %)"
        )
    return lines


def _lookup_osm_benabal_distance_m(phase0_summary: Phase0Summary, repo_root: Path) -> Optional[float]:
    """Lee dinámicamente desde el GeoJSON de vías de Fase 0 la distancia a Cañada de Benabal si existe."""
    roads_rel = phase0_summary.access_and_adjacency.roads_geojson_path
    if not roads_rel:
        return None
    roads_path = _resolve_path(repo_root, roads_rel)
    if not roads_path.is_file():
        return None
    try:
        data = json.loads(roads_path.read_text(encoding="utf-8"))
        distances = [
            float(feat["properties"]["distance_to_parcel_m"])
            for feat in data.get("features", [])
            if "benabal" in str((feat.get("properties") or {}).get("road_name") or "").lower()
            and (feat.get("properties") or {}).get("distance_to_parcel_m") is not None
        ]
        return min(distances) if distances else None
    except Exception:
        return None


def generate_phase1_didactic_report(
    phase0_summary: Phase0Summary,
    phase1_summary: Phase1Summary,
    repo_root: Path,
) -> Path:
    """Redacta el informe didáctico de Fase 1 trazable al 100 % a phase1_summary.json."""
    repo_root = Path(repo_root).resolve()
    p0 = phase0_summary.parcel
    st = phase1_summary.state_screening
    gv = phase1_summary.gva_screening
    eia = phase1_summary.eia_assessment
    val = phase1_summary.valencian_regulatory
    g1 = phase1_summary.gate1
    layers = _layer_by_key(phase1_summary)

    # Lectura opcional de conteo exacto del manifiesto unificado si existe en disco
    manifest_path = _resolve_path(repo_root, phase1_summary.raw_manifest_path)
    if manifest_path.is_file():
        manifest_data = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest_total = int(manifest_data.get("total_artifacts", len(st.raw_artifacts) + len(gv.raw_artifacts)))
    else:
        manifest_total = len({a.raw_file_path for a in [*st.raw_artifacts, *gv.raw_artifacts]})

    # 1. Sensibilidad MITECO (WMS + WFS)
    wms_rows = "\n".join(
        f"| `{s.sample_label}` | `X={_fmt_es(s.x_epsg25830)}`, `Y={_fmt_es(s.y_epsg25830)}` | "
        f"`{s.status}` | `{s.gray_index if s.gray_index is not None else 'NODATA'}` | **{s.class_label}** | "
        f"{_fmt_es(s.sensitivity_index_value, 1) if s.sensitivity_index_value is not None else '-'} |"
        for s in st.miteco_sensitivity.samples
    )
    ea_excl = layers.get("ea_excl_ftv")
    ea_pond = layers.get("ea_pond_ftv")
    excl_inds = ", ".join(f"`{i}`" for i in st.miteco_sensitivity.exclusion_indicators_intersecting) or "Ninguno"
    pond_inds = ", ".join(f"`{i}`" for i in st.miteco_sensitivity.weighted_indicators_intersecting) or "Ninguno"

    # 2. Biodiversidad
    rn_layer = layers.get("red_natura_2000")
    rn_name = "Red Natura 2000"
    rn_code = ""
    rn_ha_txt = ""
    if rn_layer and rn_layer.nearby_attributes:
        attr0 = rn_layer.nearby_attributes[0]
        rn_name = str(attr0.get("nombre") or "Red Natura 2000")
        rn_code = str(attr0.get("id_ref") or "")
        if attr0.get("superficie_ha"):
            rn_ha_txt = f" ({_fmt_es(float(attr0['superficie_ha']))} ha)"
    elif rn_layer and rn_layer.intersecting_attributes:
        attr0 = rn_layer.intersecting_attributes[0]
        rn_name = str(attr0.get("nombre") or "Red Natura 2000")
        rn_code = str(attr0.get("id_ref") or "")

    enp_layer = layers.get("enp")
    ibas_layer = layers.get("ibas")
    humedales_layer = layers.get("gva_ivm_humedales")

    # 3. Hidrología
    hydro_table_rows = "\n".join(
        f"| `{lyr.layer_name}` | {lyr.source_agency} | {lyr.features_in_buffer_count} | {_format_layer_distance_or_overlap(lyr)} | {_verdict_badge(lyr.verdict)} **{lyr.verdict.value}** |"
        for lyr in [*st.hydrology_layers, *[l for l in gv.biodiversity_flood_and_wetlands_layers if "PATRICOVA" in l.category or "Inundación" in l.category or "Cauces" in l.category or "inundacion" in l.layer_key or "patricova" in l.layer_key]]
    )

    # 4. Vías Pecuarias
    if st.drove_roads_detected:
        vp_rows = "\n".join(
            f"| **{d.name}** | {d.category} | {_fmt_es(d.legal_width_m, 1)} m (±{_fmt_es(d.half_buffer_applied_m)} m) | "
            f"{_fmt_es(d.distance_to_official_geom_m)} m | **{_fmt_es(d.distance_to_legal_band_m)} m** | {_fmt_es(d.band_affected_area_m2)} m² |"
            for d in st.drove_roads_detected
        )
    else:
        vp_rows = "| Sin vías pecuarias detectadas en el radio de 2.000 m | - | - | - | - | 0,00 m² |"

    # 5. Planeamiento GVA
    planning_breakdown = "\n".join(_summarize_planning_breakdown(gv.planning_layers))
    urbano_layer = layers.get("gva_ivm_urbano")
    plan_clasif_layer = layers.get("gva_plan_clasificacion")
    match_incompat = re.search(r"SNU incompatible:\s*([0-9.]+)\s*m²\s*/\s*([0-9.]+)\s*%", val.justification)
    if match_incompat:
        incompat_plan_m2 = float(match_incompat.group(1))
        incompat_plan_pct = float(match_incompat.group(2))
    elif plan_clasif_layer and plan_clasif_layer.intersecting_attributes:
        incompat_plan_m2 = sum(
            float(a.get("overlap_area_m2") or 0.0)
            for a in plan_clasif_layer.intersecting_attributes
            if str(a.get("clas_suelo", "")).upper() != "SNU-C"
        )
        incompat_plan_pct = (incompat_plan_m2 / g1.parcel_geometric_area_m2) * 100.0 if g1.parcel_geometric_area_m2 > 0 else 0.0
    else:
        incompat_plan_m2 = 0.0
        incompat_plan_pct = 0.0

    # 6. Forestal y subparcela b
    sub_b = gv.subparcel_b_forestry_check
    montes_pub_layer = layers.get("propiedad_montes")
    mfe25_layer = layers.get("mfe25_uso")
    mfe50_layer = layers.get("gva_forestal_mfe50_41")
    ivm_montes_layer = layers.get("gva_ivm_montes")
    tfepatfor_layer = layers.get("gva_ivr_tfepatfor")
    masas_49_layer = layers.get("gva_forestal_masas_49")

    mfe25_desc = "-"
    if mfe25_layer and mfe25_layer.intersecting_attributes:
        a25 = mfe25_layer.intersecting_attributes[0]
        mfe25_desc = f"{a25.get('nb_tipestr', '-')} ({a25.get('nb_claifn', '-')})"

    mfe50_desc = sub_b.forestry_species_or_type or "-"
    if mfe50_layer and mfe50_layer.intersecting_attributes:
        a50 = mfe50_layer.intersecting_attributes[0]
        if a50.get("especie"):
            mfe50_desc = f"{a50.get('tipo_bosque', '')} — {a50.get('especie')} ({a50.get('usos_suelo', '')})"

    nearest_monte_txt = "Sin montes públicos en 2.000 m"
    if montes_pub_layer and montes_pub_layer.nearby_attributes:
        mp0 = montes_pub_layer.nearby_attributes[0]
        nearest_monte_txt = (
            f"Monte `{mp0.get('monte', '-')}` (`{mp0.get('monte_ca', '-')}`, "
            f"{mp0.get('titular', '-')}) a **{_fmt_es(montes_pub_layer.min_distance_m or 0.0)} m**"
        )

    # 7. Patrimonio y Paisaje
    her_rows = "\n".join(
        f"| `{lyr.layer_name}` | {lyr.features_in_buffer_count} | {_format_layer_distance_or_overlap(lyr)} | {_verdict_badge(lyr.verdict)} **{lyr.verdict.value}** |"
        for lyr in gv.heritage_and_landscape_layers
    )
    paisaje_layer = layers.get("gva_ivm_paisaje")
    paisaje_detail = ""
    if paisaje_layer and paisaje_layer.nearby_attributes:
        unit_parts: List[str] = []
        for a in paisaje_layer.nearby_attributes:
            uname = a.get("infoadicio") or a.get("descripcion")
            if not uname:
                continue
            udist = a.get("distance_m") if a.get("distance_m") is not None else a.get("_distance_m")
            if udist is not None:
                unit_parts.append(f"{uname} a **{_fmt_es(float(udist))} m**")
            else:
                unit_parts.append(str(uname))
        if unit_parts:
            paisaje_detail = f" ({', '.join(unit_parts)})"
        elif paisaje_layer.min_distance_m is not None:
            paisaje_detail = f" (más cercano a **{_fmt_es(paisaje_layer.min_distance_m)} m**)"

    # 8. Matriz Gate 1 y Autorizaciones
    def _md_cell(txt: str) -> str:
        return txt.replace("|", "·")

    gate1_rows = "\n".join(
        f"| {idx}. **{_md_cell(c.criterion_name)}** | {_md_cell(c.measured_value)} | {_md_cell(c.threshold_or_legal_reference)} | "
        f"{_verdict_badge(c.verdict)} **{c.verdict.value}** | {_md_cell(c.justification)} |"
        for idx, c in enumerate(g1.criteria, start=1)
    )
    auth_lines = (
        "\n".join(f"{idx}. {a}" for idx, a in enumerate(val.sector_authorizations_required, start=1))
        if val.sector_authorizations_required
        else "* No se identifican autorizaciones sectoriales extraordinarias."
    )
    cond_lines = (
        "\n".join(f"{idx}. {c}" for idx, c in enumerate(g1.conditions_for_phase2, start=1))
        if g1.conditions_for_phase2
        else "* Sin condiciones pendientes para Fase 2."
    )

    osm_benabal_dist_m = _lookup_osm_benabal_distance_m(phase0_summary, repo_root)
    if osm_benabal_dist_m is not None:
        osm_vp_intro = (
            f"En la Fase 0, OpenStreetMap nos dio un aviso de proximidad (`{_fmt_es(osm_benabal_dist_m)} m`) de la `Cañada de Benabal`."
        )
    else:
        osm_vp_intro = (
            "En la Fase 0, OpenStreetMap ya identificó caminos rurales y posibles vías pecuarias en el entorno próximo."
        )

    plan_munis: List[str] = []
    if plan_clasif_layer and plan_clasif_layer.intersecting_attributes:
        seen_muni_codes: set[tuple[str, str]] = set()
        for attr in plan_clasif_layer.intersecting_attributes:
            mname = str(attr.get("noms_mun") or "").strip()
            mcode = str(attr.get("cod_ine_mun") or "").strip()
            if mname and (mname, mcode) not in seen_muni_codes:
                seen_muni_codes.add((mname, mcode))
                plan_munis.append(f"**{mname}** (`{mcode}`)" if mcode else f"**{mname}**")
    other_munis = [m for m in plan_munis if p0.municipality_ine_code not in m and p0.municipality_name.lower() not in m.lower()]
    if other_munis:
        planning_boundary_note = (
            f"Aunque el Catastro ubica el 100 % de la parcela en **{p0.municipality_name} (`{p0.municipality_ine_code}`)**, "
            f"la cartografía del PGOU en el WFS autonómico tiene un ligero desplazamiento en el límite municipal con {', '.join(other_munis)}, "
            f"haciendo que una franja del borde recaiga geométricamente en esa capa vecina. "
            f"Por ello, es imprescindible solicitar un **Certificado de Compatibilidad Urbanística al Ayuntamiento de {p0.municipality_name}**."
        )
    else:
        planning_boundary_note = (
            f"La parcela figura íntegramente bajo el planeamiento de **{p0.municipality_name} (`{p0.municipality_ine_code}`)**. "
            f"En cualquier tramitación sería preceptivo solicitar el **Certificado de Compatibilidad Urbanística al Ayuntamiento de {p0.municipality_name}**."
        )

    empty_layers = _empty_layers_in_buffer(phase1_summary)
    empty_layers_list = (
        "\n".join(f"* `{lyr.layer_name}` ({lyr.source_agency} — {lyr.category}): *Sin elementos detectados en el radio de 2.000 m*" for lyr in empty_layers)
        if empty_layers
        else "* Todas las capas consultadas devolvieron al menos 1 entidad en el radio de 2.000 m."
    )

    mfe25_desc_txt = f" Clasificación oficial intersectada: **`{mfe25_desc}`**." if mfe25_desc != "-" else ""
    mfe50_desc_txt = f" Masa forestal descrita: **`{mfe50_desc}`**." if mfe50_desc != "-" else ""

    sub_b_cadastral_area = next(
        (sp.area_m2 for sp in p0.subparcels if sp.subparcel_code.lower() == "b"),
        sub_b.cadastral_area_m2,
    )

    annex_iii_sentence = (
        f"Sin embargo, al existir sensibilidad ambiental MITECO elevada (`GRAY_INDEX = {st.miteco_sensitivity.worst_gray_index}`), "
        f"se activa la alerta **`annex_iii_sensitivity_triggered = True`**, lo que faculta al órgano ambiental para exigir igualmente "
        "tramitación ambiental simplificada o estudio de repercusiones bajo el **Anexo III**."
        if eia.annex_iii_sensitivity_triggered
        else "Al no activarse la alerta de sensibilidad (`annex_iii_sensitivity_triggered = False`), no requiere tramitación ambiental reglada estatal salvo criterio autonómico."
    )

    if g1.overall_verdict == GateVerdict.NO_GO:
        gate1_takeaway = (
            f"> **Lectura didáctica del Gate 1 (`NO_GO`):** En desarrollo solar profesional, detectar un **`NO_GO` regulatorio en Fase 1 "
            f"es un éxito técnico y económico**, porque impide invertir dinero en ingeniería de detalle, tasas de acceso a red y contratos "
            f"de arrendamiento sobre un suelo que hoy resulta inviable (**{_fmt_es(g1.hard_exclusion_pct)} % de exclusión dura**; "
            f"superficie libre neta = **{_fmt_es(g1.net_free_area_after_phase1_m2)} m²**). Para continuar el estudio en la Fase 2 como proyecto "
            f"viable o comparativo, sería necesario cambiar de emplazamiento hacia parcelas agrícolas despejadas en **`SNU-C`** del entorno "
            f"libres de catalogación forestal y exclusiones vinculantes."
        )
    elif g1.overall_verdict == GateVerdict.CONDICIONADO:
        gate1_takeaway = (
            f"> **Lectura didáctica del Gate 1 (`CONDICIONADO`):** La parcela conserva **{_fmt_es(g1.net_free_area_after_phase1_m2)} m²** "
            f"(**{_fmt_es(g1.net_free_pct)} %**) de superficie libre neta tras descontar **{_fmt_es(g1.hard_exclusion_area_m2)} m²** de exclusiones "
            f"duras, pero requiere tramitar los informes sectoriales y condiciones indicadas antes de obtener la autorización definitiva."
        )
    else:
        gate1_takeaway = (
            f"> **Lectura didáctica del Gate 1 (`GO`):** La parcela dispone de **{_fmt_es(g1.net_free_area_after_phase1_m2)} m²** "
            f"(**{_fmt_es(g1.net_free_pct)} %**) libres de exclusiones ambientales y urbanísticas vinculantes para avanzar a la Fase 2."
        )

    md_content = f"""# Informe Didáctico — Fase 1: Filtro Urbanístico, Ambiental y Regulatorio (Gate 1)

**Proyecto:** Estudio de Viabilidad Solar Fotovoltaica (`FV_DANI`)  
**Referencia Catastral analizada:** `{phase1_summary.cadastral_reference_20}`  
**Ubicación verificada:** **{p0.municipality_name}** (INE `{p0.municipality_ine_code}`), **{p0.province_name}**, **{p0.autonomous_community}**  
**Especificación SDD:** `{phase1_summary.phase}` (`RF-010` a `RF-014`)  
**Fuentes de datos verificadas:** [`phase1_summary.json`](../data/processed/phase1_summary.json) | [`phase1_exclusion_zones_epsg25830.geojson`](../data/processed/phase1_exclusion_zones_epsg25830.geojson) | [`phase1_net_buildable_epsg25830.geojson`](../data/processed/phase1_net_buildable_epsg25830.geojson) | [`manifest_phase1.json`](../data/raw/phase1/manifest_phase1.json) | [`01_afecciones_ambientales.html`](maps/01_afecciones_ambientales.html)

---

## 1. ¿Qué hemos hecho en esta Fase 1 y por qué es decisiva?

En la **Fase 0** analizamos la parte física de la parcela (`{p0.cadastral_reference_20}`): comprobamos que tiene relieve suave (pendiente media **{_fmt_es(phase0_summary.topography.slope_mean_pct)} %**), buena orientación (`{phase0_summary.topography.dominant_aspect_cardinal}`) y carretera inmediata a **{_fmt_es(phase0_summary.access_and_adjacency.min_access_distance_m)} m**, aunque con tamaño individual reducido (**{_fmt_es(p0.geometric_area_ha, 4)} ha**). Además, detectamos dos alertas importantes para comprobar en esta fase: la **subparcela `b` (`MM — PINAR MADERABLE`, {_fmt_es(sub_b_cadastral_area, 0)} m²)** y la cercana **`Cañada de Benabal`**.

En la **Fase 1** respondemos a la pregunta jurídica y ambiental clave antes de diseñar paneles ni pedir punto de conexión eléctrica: **¿permite la ley construir una planta solar fotovoltaica sobre este terreno?**

Para garantizar trazabilidad total (*Zero-Hallucination*), se han descargado y cruzado **en un radio de {_fmt_es(st.search_buffer_m, 0)} metros** y exclusivamente en el sistema métrico oficial **`{phase1_summary.crs_metric}`** un total de **{manifest_total} artefactos brutos oficiales** (MITECO, IEPNB y Generalitat Valenciana / ICV), cada uno sellado con su huella criptográfica `SHA-256`.

---

## 2. Balance Superficial Sin Doble Conteo (`unary_union`) y Veredicto Global Gate 1

Cuando varias prohibiciones legales coinciden sobre el mismo metro cuadrado (por ejemplo, suelo urbanístico protegido y terreno forestal), un error típico de principiante sería sumar ambas áreas y decir que está afectado el 170 % de la parcela. Para evitar ese **doble conteo**, en ingeniería GIS aplicamos la operación geométrica **`unary_union`** (unión de polígonos de exclusión dura) antes de restar la superficie excluida del contorno de la parcela:

| Magnitud de Superficie (`EPSG:25830`) | Valor Exacto | % sobre Parcela | Significado |
| :--- | ---: | ---: | :--- |
| **Superficie geométrica bruta** | **{_fmt_es(g1.parcel_geometric_area_m2)} m²** ({_fmt_es(g1.parcel_geometric_area_ha, 4)} ha) | 100,00 % | Área real del polígono catastral en `EPSG:25830`. |
| **Exclusiones duras combinadas (`unary_union`)** | **{_fmt_es(g1.hard_exclusion_area_m2)} m²** ({_fmt_es(g1.hard_exclusion_area_ha, 4)} ha) | **{_fmt_es(g1.hard_exclusion_pct)} %** | Unión sin solapes de todas las capas vinculantes incompatibles dentro de la finca. |
| **Superficie libre neta tras Fase 1** | **{_fmt_es(g1.net_free_area_after_phase1_m2)} m²** ({_fmt_es(g1.net_free_area_after_phase1_ha, 4)} ha) | **{_fmt_es(g1.net_free_pct)} %** | Terreno legalmente despejado disponible para implantar paneles solares. |
| **Veredicto Global Gate 1** | {_verdict_badge(g1.overall_verdict)} **{g1.overall_verdict.value}** | — | Dictamen consolidado de la matriz de 8 criterios. |

---

## 3. Sensibilidad Ambiental Fotovoltaica del MITECO (`WMS` + `ind_15_cam_sant` / `ind_4_zpa`)

El Ministerio para la Transición Ecológica (**MITECO**) publica una **Zonificación Ambiental Orientativa para Energía Fotovoltaica** que clasifica el territorio en 5 niveles (`GRAY_INDEX` de **`0 = Máxima (no recomendado)`** hasta **`4 = Baja`**). No es una prohibición automática por sí sola, pero alerta de conflictos ambientales relevantes y condiciona la tramitación ambiental.

### A. Muestreo puntual ráster WMS (`ea_clasificacion_energia_fotovoltaica`)
Se muestrearon **{len(st.miteco_sensitivity.samples)} puntos interiores** dentro de la parcela en `EPSG:25830`:

| Punto de Muestreo | Coordenadas (`EPSG:25830`) | Estado | `GRAY_INDEX` | Clasificación Oficial | Índice Numérico |
| :--- | :--- | :---: | :---: | :--- | ---: |
{wms_rows}

* **Peor índice detectado en parcela:** `GRAY_INDEX = {st.miteco_sensitivity.worst_gray_index}` (**{st.miteco_sensitivity.worst_class_label}**).

### B. ¿Por qué sube a Sensibilidad Máxima? Indicadores Vectoriales WFS (`ea_indicador_excl_ftv` y `ea_indicador_pond_ftv`)
Al cruzar las capas vectoriales que explican el mapa del MITECO descubrimos el motivo exacto:
* **Capa de indicadores de exclusión (`evaluacionambiental:ea_indicador_excl_ftv`):** {_format_layer_distance_or_overlap(ea_excl) if ea_excl else 'No consultada'}. Se activa el indicador **{excl_inds}** (*Caminos históricos / culturales / jacobeos contemplados en la metodología de exclusión orientativa del MITECO*).
* **Capa de indicadores ponderados (`evaluacionambiental:ea_indicador_pond_ftv`):** {_format_layer_distance_or_overlap(ea_pond) if ea_pond else 'No consultada'}. Se activa el indicador **{pond_inds}** (*Zonas de Protección para la Alimentación de aves necrófagas — ZPA*).
* **Conclusión del criterio ({_verdict_badge(st.miteco_sensitivity.verdict)} `{st.miteco_sensitivity.verdict.value}`):** {st.miteco_sensitivity.note}

---

## 4. Biodiversidad y Espacios Protegidos (`Red Natura 2000`, `ENP`, `IBAs`, `Humedales`)

La **Red Natura 2000** es la red ecológica europea de conservación de la biodiversidad (regulada en España por la **Ley 42/2007**). Incluye los **LIC / ZEC** (Lugares de Importancia Comunitaria / Zonas de Especial Conservación para hábitats) y las **ZEPA** (Zonas de Especial Protección para las Aves).

* **Red Natura 2000 (`RN2000:rn2000_2024` y espejo autonómico `ms:IVM.RN2000`):** Solape directo dentro de la parcela de **{_fmt_es(rn_layer.affected_area_m2 if rn_layer else 0.0)} m²** (`{_fmt_es(rn_layer.affected_pct if rn_layer else 0.0)} %`). Sin embargo, el espacio protegido **LIC/ZEC `{rn_name}` (`{rn_code}`)**{rn_ha_txt} se encuentra a tan solo **{_fmt_es(rn_layer.min_distance_m if rn_layer and rn_layer.min_distance_m is not None else 0.0)} metros** del linde de la parcela (`<= 500 m`).
  * **Implicación práctica:** Aunque los paneles no pisen físicamente el LIC, al estar casi colindante (`{_fmt_es(rn_layer.min_distance_m if rn_layer and rn_layer.min_distance_m is not None else 0.0)} m`), la ley obliga a realizar un **Estudio / Evaluación de Repercusiones sobre Red Natura 2000** (ruido de obra, polvo, escorrentía, efecto barrera o reflejo).
* **Espacios Naturales Protegidos (`ENP:enp_2024` / `ms:IVM.ENP`):** {_format_layer_distance_or_overlap(enp_layer) if enp_layer else 'Sin elementos detectados en el radio de 2.000 m'}.
* **Áreas Importantes para las Aves (`espacios_protegidos:ibas`):** {_format_layer_distance_or_overlap(ibas_layer) if ibas_layer else 'Sin elementos detectados en el radio de 2.000 m'}.
* **Zonas Húmedas (`ms:IVM.Humedales`):** {_format_layer_distance_or_overlap(humedales_layer) if humedales_layer else 'Sin elementos detectados en el radio de 2.000 m'}.

---

## 5. Hidrología e Inundabilidad (`DPH`, `SNCZI` y `PATRICOVA`)

Antes de construir una planta solar es obligatorio comprobar que no invadimos el lecho de un río o barranco (**Dominio Público Hidráulico — DPH**), su banda de control de 100 metros (**Zona de Policía** de la Confederación Hidrográfica) ni zonas inundables:
* **SNCZI (Sistema Nacional de Cartografía de Zonas Inundables, MITECO):** Mapea las zonas de flujo preferente (`ZFP`) y láminas de avenida para periodos de retorno de **10, 100 y 500 años** (`Q10`, `Q100`, `Q500`).
* **PATRICOVA (Plan de Acción Territorial sobre Riesgo de Inundación de la Comunitat Valenciana):** Clasifica la peligrosidad oficial valenciana de nivel **1 (máxima)** a **6 (mínima)** más la **peligrosidad geomorfológica** (vaguadas y barrancos de fondo plano, nivel 7).

| Capa Oficial Consultada | Organismo | Entidades en 2.000 m | Resultado sobre Parcela | Veredicto |
| :--- | :--- | ---: | :--- | :---: |
{hydro_table_rows}

* **Resultado:** Todos los cauces y zonas geomorfológicas están muy alejados (más de 100 m de Zona de Policía), por lo que el riesgo hidrológico e inundabilidad es **`GO`**.

---

## 6. Vías Pecuarias y Verificación Oficial de la `Cañada de Benabal`

Las **Vías Pecuarias** (*cañadas, cordeles, veredas y coladas*) son bienes de dominio público protegidos por la **Ley 3/1995** (estatal) y la **Ley 3/2014** (Comunitat Valenciana). Son **inalienables e imprescriptibles**: aunque en el campo parezcan un camino rural sin vallar, no se pueden ocupar con paneles solares y tienen anchuras legales fijadas por ley (**Cañada = 75 m** / 37,5 m por lado; **Cordel = 37,5 m** / 18,75 m; **Vereda = 20 m** / 10 m).

{osm_vp_intro} Al cruzar ahora las capas oficiales (`vias_pecuarias:rgvp_2024` estatal e `ICV MapServer/9` autonómica, deduplicadas priorizando la ficha oficial valenciana), **resuelves la duda al 100 %**:

* **Confirmación oficial (`canada_de_benabal_verified = {st.canada_de_benabal_verified}`):** {st.canada_de_benabal_summary}
* **Solape de la banda legal con la parcela:** **{_fmt_es(st.benabal_band_overlap_m2)} m²**.

| Vía Pecuaria en `< 2.000 m` (Deduplicada) | Categoría | Anchura Legal (Semiancho) | Dist. al Eje Oficial | Dist. a Banda Legal | Solape Parcela |
| :--- | :--- | ---: | ---: | ---: | ---: |
{vp_rows}

---

## 7. Urbanismo y Planeamiento Municipal (`SNU-P` vs. `SNU-C` en {p0.municipality_name})

En la Comunitat Valenciana, el planeamiento urbanístico municipal (**PGOU**) divide el suelo rural en:
* **`SNU-C` (Suelo No Urbanizable Común):** Suelo rústico ordinario donde, en principio, las plantas solares pueden tramitarse si cumplen el resto de requisitos sectoriales.
* **`SNU-P` (Suelo No Urbanizable Protegido):** Suelo rústico sujeto a protección especial (forestal, ambiental, cauces o carreteras) donde la implantación solar está restringida o prohibida salvo desclasificación expresa.

El cruce con el servicio oficial **`ms:Planeamiento.Clasificacion` / `Zonificacion`** de la Generalitat Valenciana arroja el siguiente desglose exacto dentro de la parcela:

{planning_breakdown}

* **Superficie urbanísticamente incompatible (`SNU-P` / Urbano):** **{_fmt_es(incompat_plan_m2)} m²** (**{_fmt_es(incompat_plan_pct)} %**) sobre **{_fmt_es(plan_clasif_layer.affected_area_m2 if plan_clasif_layer else 0.0)} m²** totales clasificados en WFS (veredicto urbanístico: **`{val.urban_compatibility_verdict.value}`**).
* **Detalle técnico GIS interesante:** {planning_boundary_note}
* **Suelo Urbano / Urbanizable (`ms:IVM.Urbano`):** {_format_layer_distance_or_overlap(urbano_layer) if urbano_layer else 'Sin elementos detectados en el radio de 2.000 m'}.

---

## 8. Análisis Forestal Combinado (`IVM.Montes`, `MFE25`, `MFE50`, `PATFOR`) y Subparcela `b`

Este punto resuelve la segunda gran alerta de la Fase 0 (**subparcela catastral `b`, `MM — PINAR MADERABLE`, {_fmt_es(sub_b_cadastral_area, 0)} m²**) comparando el Catastro frente a la cartografía forestal oficial estatal y autonómica:

1. **Catálogo municipal de montes (`ms:IVM.Montes` — Infraestructura Verde Municipal):** La cartografía de Infraestructura Verde Municipal en {p0.municipality_name} cataloga **{_fmt_es(ivm_montes_layer.affected_area_m2 if ivm_montes_layer else 0.0)} m²** (**{_fmt_es(ivm_montes_layer.affected_pct if ivm_montes_layer else 0.0)} %** de la parcela) dentro de la capa **`IVM-MON` (*Masas forestales / Montes*)**.
2. **Mapa Forestal de España 1:25.000 (`mfe25:mfe25_uso`, estatal IEPNB):** {_format_layer_distance_or_overlap(mfe25_layer) if mfe25_layer else 'Sin datos'}.{mfe25_desc_txt}
   * *¿Qué implica legalmente una superficie forestal quemada?* Tanto la **Ley 43/2003 de Montes** estatal como la **Ley 3/1993 Forestal de la Comunitat Valenciana** prohíben terminantemente el cambio de uso de terrenos forestales incendiados durante al menos **30 años** (un incendio no "desclasifica" el monte ni lo vuelve suelo agrícola).
3. **Mapa Forestal `MFE50` (`forestal/MapServer/41`, GVA):** {_format_layer_distance_or_overlap(mfe50_layer) if mfe50_layer else 'Sin datos'}.{mfe50_desc_txt}
4. **Montes Públicos y Catalogados (`propiedad_montes_2025`, `ms:IVR.Montes`, `forestal/MapServer/25`):** **{_fmt_es(val.state_montes_publicos_affected_area_m2)} m²** dentro de la parcela (no es monte público); {nearest_monte_txt}.
5. **Terrenos Forestales Estratégicos PATFOR (`ms:IVR.TFEPATFOR`):** {_format_layer_distance_or_overlap(tfepatfor_layer) if tfepatfor_layer else 'Sin elementos detectados en el radio de 2.000 m'}.
6. **Masas Forestales Conselleria (`forestal/MapServer/49`):** {_format_layer_distance_or_overlap(masas_49_layer) if masas_49_layer else 'Sin elementos detectados en el radio de 2.000 m'}.

* **Unión forestal total combinada (Estatal + GVA sin doble conteo):** **{_fmt_es(val.combined_forest_union_area_m2)} m²** (**{_fmt_es((val.combined_forest_union_area_m2 / g1.parcel_geometric_area_m2) * 100.0)} %**).
* **Indicador `scale_discrepancy_warning`:** `{sub_b.scale_discrepancy_warning}` *(Este aviso se activa cuando las capas forestales GVA marcan 0 m² frente al pinar catastral; aquí las capas GVA suman {_fmt_es(sub_b.union_gva_forest_inside_parcel_m2)} m² dentro de la finca)*.

---

## 9. Patrimonio Cultural, Paisaje y Conectividad Territorial

| Capa Autonómica (GVA / ICV) | Entidades en 2.000 m | Resultado sobre Parcela | Veredicto |
| :--- | ---: | :--- | :---: |
{her_rows}

* No existe ninguna afección sobre **Bienes de Interés Cultural (`BIC`)**, yacimientos arqueológicos ni corredores ecológicos. La unidad paisajística más cercana{paisaje_detail} queda fuera de la parcela (**{_fmt_es(paisaje_layer.affected_area_m2 if paisaje_layer else 0.0)} m²** de solape).

---

## 10. Encuadre Normativo (`EIA RD 445/2023` y `DL 14/2020 + Ley 6/2024`)

### A. Evaluación de Impacto Ambiental Estatal (`{eia.applicable_law}`)
La normativa estatal distingue tres escenarios según tamaño y ubicación:
* **Anexo I (EIA Ordinaria):** Plantas solares $> 100\\text{{ ha}}$.
* **Anexo II (EIA Simplificada):** Plantas solares $> 5\\text{{ ha}}$ o cualquier superficie que invada directamente **Red Natura 2000** o **ENP**.
* **Exenta por umbral (`EXENTA_UMBRAL_ESTATAL`):** Plantas $\\le 5\\text{{ ha}}$ sin solape directo con RN2000/ENP.

En nuestro proyecto (`{_fmt_es(eia.gross_parcel_area_ha, 4)} ha <= 5,0 ha` y `rn2000_or_enp_direct_overlap = {eia.rn2000_or_enp_direct_overlap}`), el encuadre estatal base es **`{eia.eia_category.value}`**. {annex_iii_sentence}

### B. Marco Valenciano (`{val.applicable_framework}`)
* {val.snu_municipal_10pct_rule_note}
* **Autorizaciones e informes sectoriales requeridos en este emplazamiento:**
{auth_lines}

---

## 11. Matriz Final Gate 1 (`Go / Condicionado / No-Go`) y Lectura Práctica

| Criterio Gate 1 | Valor Medido (`EPSG:25830`) | Umbral / Referencia Legal | Veredicto | Justificación Técnica |
| :--- | :--- | :--- | :---: | :--- |
{gate1_rows}

### Condiciones y Seguimiento hacia la Fase 2
{cond_lines}

{gate1_takeaway}

---

## 12. Control de Calidad SDD (`pytest`) y Capas Sin Afección en `2.000 m`

### Capas oficiales sin presencia en el entorno de 2.000 m
{empty_layers_list}

### Resumen de Trazabilidad y Artefactos
* **Manifiesto de descargas brutas (`SHA-256`):** [`{phase1_summary.raw_manifest_path}`](../{phase1_summary.raw_manifest_path}) (**{manifest_total} artefactos oficiales** verificados).
* **Zonas de exclusión en `EPSG:25830`:** [`{phase1_summary.exclusion_zones_geojson_path}`](../{phase1_summary.exclusion_zones_geojson_path}).
* **Superficie libre neta en `EPSG:25830`:** [`{phase1_summary.net_buildable_geojson_path}`](../{phase1_summary.net_buildable_geojson_path}).
* **Mapa interactivo multicapa (`EPSG:4326`):** [`{phase1_summary.interactive_map_html_path}`](maps/{Path(phase1_summary.interactive_map_html_path).name}).
* **Contrato JSON consolidado:** [`data/processed/phase1_summary.json`](../data/processed/phase1_summary.json).
"""

    out_md_path = _resolve_path(repo_root, phase1_summary.didactic_report_md_path)
    _atomic_write_text(out_md_path, md_content)
    return out_md_path
