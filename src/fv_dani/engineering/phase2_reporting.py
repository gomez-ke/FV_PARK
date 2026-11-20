"""Generación del mapa interactivo multicapa (EPSG:4326) e informe didáctico obligatorio de Fase 2 (RF-025)."""

from __future__ import annotations

import html
import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import folium
import geopandas as gpd
from pyproj import Transformer
from shapely.ops import unary_union

from fv_dani.regulatory.phase1_reporting import (
    DEFAULT_PNOA_LAYER,
    _atomic_write_text,
    _clip_to_buffer_25830,
    _fmt_es,
    _load_gdf_as_epsg25830,
    _load_pnoa_wms_url,
    _resolve_path,
    _to_epsg4326_geojson_dict,
    _verdict_badge,
    _verdict_color,
)
from fv_dani.schemas import (
    EvacuationCorridorOption,
    GateVerdict,
    GridCapacityStatus,
    LayoutScenarioResult,
    Phase0Summary,
    Phase1Summary,
    Phase2Summary,
    PvgisPvcalcSummary,
    PvgisVariableStats,
)


_EMPTY_LABEL = "0 elementos / vacío"
_MFE_CLIP_BUFFER_M = 300.0
_PHASE1_REF_CLIP_BUFFER_M = 6000.0


def _empty_gdf_25830() -> gpd.GeoDataFrame:
    return gpd.GeoDataFrame(columns=["geometry"], geometry="geometry", crs="EPSG:25830")


def _format_optional_es(value: Optional[float], decimals: int = 2, suffix: str = "") -> str:
    if value is None:
        return "N/D"
    try:
        num = float(value)
    except (TypeError, ValueError):
        return "N/D"
    if num != num:  # NaN
        return "N/D"
    return f"{_fmt_es(num, decimals)}{suffix}"


def _resolve_phase1_geojson_paths(repo_root: Path) -> Dict[str, Path]:
    """Localiza rutas opcionales de capas Fase 1 desde phase1_summary.json o rutas estándar."""
    defaults = {
        "state": repo_root / "data" / "processed" / "phase1_state_layers_epsg25830.geojson",
        "gva": repo_root / "data" / "processed" / "phase1_gva_layers_epsg25830.geojson",
        "drove_bands": repo_root / "data" / "processed" / "phase1_drove_roads_bands_epsg25830.geojson",
    }
    p1_summary_path = repo_root / "data" / "processed" / "phase1_summary.json"
    if not p1_summary_path.is_file():
        return defaults
    try:
        raw = json.loads(p1_summary_path.read_text(encoding="utf-8"))
        st = raw.get("state_screening") or {}
        gv = raw.get("gva_screening") or {}
        if st.get("state_layers_geojson_path"):
            defaults["state"] = _resolve_path(repo_root, st["state_layers_geojson_path"])
        if st.get("drove_roads_bands_geojson_path"):
            defaults["drove_bands"] = _resolve_path(repo_root, st["drove_roads_bands_geojson_path"])
        if gv.get("gva_layers_geojson_path"):
            defaults["gva"] = _resolve_path(repo_root, gv["gva_layers_geojson_path"])
    except Exception:
        pass
    return defaults


def _combine_gdfs_25830(parts: Sequence[gpd.GeoDataFrame]) -> gpd.GeoDataFrame:
    non_empty = [df for df in parts if len(df) > 0]
    if not non_empty:
        return _empty_gdf_25830()
    rows = [row for df in non_empty for _, row in df.iterrows()]
    return gpd.GeoDataFrame(rows, geometry="geometry", crs="EPSG:25830")


def _add_styled_geojson_layer(
    parent_map: folium.Map,
    *,
    name: str,
    gdf_25830: gpd.GeoDataFrame,
    style_fn: Any,
    tooltip_fields: Sequence[Tuple[str, str]] = (),
    extra_property_columns: Sequence[str] = (),
    show: bool = True,
    empty_suffix: str = _EMPTY_LABEL,
) -> bool:
    """Añade capa EPSG:25830 reproyectada a EPSG:4326 con estilo dinámico; retorna True si vacía."""
    if len(gdf_25830) == 0:
        folium.FeatureGroup(name=f"{name} ({empty_suffix})", show=show).add_to(parent_map)
        return True

    fg = folium.FeatureGroup(name=name, show=show)
    fields = [f for f, _ in tooltip_fields if f in gdf_25830.columns]
    aliases = [a for f, a in tooltip_fields if f in gdf_25830.columns]
    export_cols = list(dict.fromkeys([*fields, *[c for c in extra_property_columns if c in gdf_25830.columns]]))
    geojson_data = _to_epsg4326_geojson_dict(gdf_25830, export_cols)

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
        style_function=style_fn,
        tooltip=tooltip,
    ).add_to(fg)
    fg.add_to(parent_map)
    return False


def _load_optional_phase1_reference_layers(
    repo_root: Path,
    parcel_geom_25830: Any,
    max_corridor_m: float,
) -> Tuple[gpd.GeoDataFrame, gpd.GeoDataFrame, gpd.GeoDataFrame]:
    """Carga y recorta en EPSG:25830 las referencias opcionales MFE, RN2000 y Cañada de Benabal."""
    paths = _resolve_phase1_geojson_paths(repo_root)
    state_gdf = _load_gdf_as_epsg25830(paths["state"], required=False)
    gva_gdf = _load_gdf_as_epsg25830(paths["gva"], required=False)
    drove_gdf = _load_gdf_as_epsg25830(paths["drove_bands"], required=False)

    # 1. Mancha Forestal MFE25 / MFE50 alrededor de la parcela
    mfe_clip = parcel_geom_25830.buffer(_MFE_CLIP_BUFFER_M)
    mfe25 = (
        state_gdf[state_gdf["layer_key"].astype(str) == "mfe25_uso"].copy()
        if len(state_gdf) > 0 and "layer_key" in state_gdf.columns
        else _empty_gdf_25830()
    )
    mfe50 = (
        gva_gdf[gva_gdf["layer_key"].astype(str) == "gva_forestal_mfe50_41"].copy()
        if len(gva_gdf) > 0 and "layer_key" in gva_gdf.columns
        else _empty_gdf_25830()
    )
    mfe_gdf = _clip_to_buffer_25830(_combine_gdfs_25830([mfe25, mfe50]), mfe_clip)
    if len(mfe_gdf) > 0:
        for col, default in (("layer_title", "Mancha MFE"), ("feature_name", "-"), ("source_provider", "-")):
            if col not in mfe_gdf.columns:
                mfe_gdf[col] = default

    # 2. Referencia RN2000 (LIC/ZEC Alt Palància)
    ref_clip = parcel_geom_25830.buffer(max(_PHASE1_REF_CLIP_BUFFER_M, max_corridor_m + 500.0))
    rn_state = (
        state_gdf[state_gdf["layer_key"].astype(str) == "red_natura_2000"].copy()
        if len(state_gdf) > 0 and "layer_key" in state_gdf.columns
        else _empty_gdf_25830()
    )
    rn_gva = (
        gva_gdf[gva_gdf["layer_key"].astype(str) == "gva_ivm_rn2000"].copy()
        if len(rn_state) == 0 and len(gva_gdf) > 0 and "layer_key" in gva_gdf.columns
        else _empty_gdf_25830()
    )
    rn_gdf = _clip_to_buffer_25830(_combine_gdfs_25830([rn_state, rn_gva]), ref_clip)
    if len(rn_gdf) > 0:
        for col, default in (("layer_title", "Red Natura 2000"), ("feature_name", "Alt Palància"), ("source_provider", "IEPNB")):
            if col not in rn_gdf.columns:
                rn_gdf[col] = default

    # 3. Referencia Cañada de Benabal (banda legal + trazado)
    if len(drove_gdf) > 0:
        mask_benabal = pd_mask_benabal(drove_gdf)
        benabal_bands = drove_gdf[mask_benabal].copy() if mask_benabal.any() else _empty_gdf_25830()
    else:
        benabal_bands = _empty_gdf_25830()

    benabal_clipped = _clip_to_buffer_25830(benabal_bands, ref_clip)
    if len(benabal_clipped) > 0:
        if "name" not in benabal_clipped.columns:
            benabal_clipped["name"] = "Cañada de Benabal"
        if "category" not in benabal_clipped.columns:
            benabal_clipped["category"] = "Cañada"
        if "legal_width_m" in benabal_clipped.columns:
            benabal_clipped["width_txt"] = benabal_clipped["legal_width_m"].apply(
                lambda v: f"{_format_optional_es(v, 1)} m"
            )
        else:
            benabal_clipped["width_txt"] = "75,0 m"

    return mfe_gdf, rn_gdf, benabal_clipped


def pd_mask_benabal(drove_gdf: gpd.GeoDataFrame) -> Any:
    """Devuelve máscara booleana para identificar la Cañada de Benabal en bandas de vías pecuarias."""
    has_flag = (
        drove_gdf["is_canada_de_benabal"].fillna(False).astype(bool)
        if "is_canada_de_benabal" in drove_gdf.columns
        else drove_gdf.index.to_series().map(lambda _: False)
    )
    has_name = (
        drove_gdf["name"].fillna("").astype(str).str.lower().str.contains("benabal")
        if "name" in drove_gdf.columns
        else drove_gdf.index.to_series().map(lambda _: False)
    )
    return has_flag | has_name


def _prepare_setbacks_display_gdf(setbacks_gdf: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    if len(setbacks_gdf) == 0:
        return setbacks_gdf
    work = setbacks_gdf.copy()
    work["area_m2_txt"] = (
        work["area_m2"].apply(lambda v: f"{_format_optional_es(v)} m²")
        if "area_m2" in work.columns
        else "-"
    )
    work["area_ha_txt"] = (
        work["area_ha"].apply(lambda v: f"{_format_optional_es(v, 4)} ha")
        if "area_ha" in work.columns
        else "-"
    )
    for col in ("zone_type", "description"):
        if col not in work.columns:
            work[col] = "-"
    return work


def _prepare_envelope_display_gdf(env_gdf: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    if len(env_gdf) == 0:
        return env_gdf
    work = env_gdf.copy()
    work["area_m2_txt"] = (
        work["area_m2"].apply(lambda v: f"{_format_optional_es(v)} m²")
        if "area_m2" in work.columns
        else "-"
    )
    work["area_ha_txt"] = (
        work["area_ha"].apply(lambda v: f"{_format_optional_es(v, 4)} ha")
        if "area_ha" in work.columns
        else "-"
    )
    work["pct_txt"] = (
        work["pct_of_parcel"].apply(lambda v: f"{_format_optional_es(v)} %")
        if "pct_of_parcel" in work.columns
        else "-"
    )
    for col in ("scenario_id", "part_id"):
        if col not in work.columns:
            work[col] = "-"
    return work


def _prepare_grid_display_gdf(grid_gdf: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    if len(grid_gdf) == 0:
        return grid_gdf
    work = grid_gdf.copy()
    work["name_txt"] = work["name"].fillna("Sin nombre").astype(str) if "name" in work.columns else "Sin nombre"
    work["voltage_txt"] = (
        work["voltage_kv"].apply(lambda v: f"{_format_optional_es(v, 1)} kV")
        if "voltage_kv" in work.columns
        else "N/D"
    )
    work["distance_m_txt"] = (
        work["distance_m"].apply(lambda v: f"{_format_optional_es(v)} m")
        if "distance_m" in work.columns
        else "-"
    )
    for col in ("osm_id", "asset_category", "power_tag"):
        if col not in work.columns:
            work[col] = "-"
    return work


def _prepare_gva_fv_display_gdf(gva_fv_gdf: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    if len(gva_fv_gdf) == 0:
        return gva_fv_gdf
    work = gva_fv_gdf.copy()
    work["power_mw_txt"] = (
        work["power_mw"].apply(lambda v: f"{_format_optional_es(v, 2)} MW")
        if "power_mw" in work.columns
        else "N/D"
    )
    work["voltage_kv_txt"] = (
        work["voltage_kv"].apply(lambda v: f"{_format_optional_es(v, 1)} kV")
        if "voltage_kv" in work.columns
        else "N/D"
    )
    work["distance_m_txt"] = (
        work["distance_m"].apply(lambda v: f"{_format_optional_es(v)} m")
        if "distance_m" in work.columns
        else "-"
    )
    for col in ("stage", "layer_name", "asset_category", "feature_name"):
        if col not in work.columns:
            work[col] = "-"
    return work


def _prepare_corridor_display_gdf(corridor_gdf: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    if len(corridor_gdf) == 0:
        return corridor_gdf
    work = corridor_gdf.copy()
    work["length_m_txt"] = (
        work["length_m"].apply(lambda v: f"{_format_optional_es(v)} m")
        if "length_m" in work.columns
        else "-"
    )
    work["corridor_area_m2_txt"] = (
        work["corridor_area_m2"].apply(lambda v: f"{_format_optional_es(v)} m²")
        if "corridor_area_m2" in work.columns
        else "-"
    )
    for col in ("option_id", "feature_role", "target_description", "crossed_layers"):
        if col not in work.columns:
            work[col] = "-"
    return work


def _build_gate2_floating_panel_html(
    phase2_summary: Phase2Summary,
    empty_layers: Sequence[str],
) -> str:
    g2 = phase2_summary.gate2
    sb = phase2_summary.setbacks
    lc = phase2_summary.layout_comparison
    sr = phase2_summary.solar_resource
    gr = phase2_summary.grid_and_evacuation

    overall_color = _verdict_color(g2.overall_verdict)
    inh_color = _verdict_color(g2.inherited_phase1_verdict)
    tech_color = _verdict_color(g2.technical_phase2_verdict)

    rec_layout = next(
        (s for s in lc.scenarios if s.layout_id == lc.recommended_layout_id),
        lc.scenarios[0],
    )
    rec_est = next(
        (e for e in phase2_summary.preliminary_energy_estimates if e.layout_id == rec_layout.layout_id),
        None,
    )
    rec_mwh = rec_est.annual_energy_mwh_yr if rec_est is not None else 0.0

    mt_dist_txt = (
        f"{_fmt_es(gr.nearest_osm_mt_line.distance_m)} m"
        if gr.nearest_osm_mt_line is not None
        else "N/D"
    )
    sub_dist_txt = (
        f"{_fmt_es(gr.nearest_osm_substation.distance_m)} m"
        if gr.nearest_osm_substation is not None
        else "N/D"
    )
    cap_txt = (
        f"{_fmt_es(gr.available_capacity_mw, 3)} MW ({gr.capacity_status.value})"
        if gr.available_capacity_mw is not None
        else f"None — {gr.capacity_status.value}"
    )

    criteria_items = "".join(
        (
            f"<li><b>{html.escape(c.criterion_name)}:</b> "
            f"<span style='color:{_verdict_color(c.verdict)};font-weight:bold;'>{html.escape(c.verdict.value)}</span> "
            f"— {html.escape(c.measured_value)}</li>"
        )
        for c in g2.criteria
    )

    empty_block = ""
    if empty_layers:
        joined = ", ".join(html.escape(lbl) for lbl in empty_layers)
        empty_block = (
            "<div style='margin-top:6px;font-size:11px;color:#475569;'>"
            f"<b>Capas sin entidades ({len(empty_layers)}):</b> {joined}"
            "</div>"
        )

    return f"""
    <div style="
        position: fixed;
        bottom: 20px;
        left: 20px;
        z-index: 9999;
        background: rgba(255, 255, 255, 0.96);
        padding: 12px 15px;
        border-radius: 8px;
        border-left: 6px solid {overall_color};
        box-shadow: 0 2px 12px rgba(0,0,0,0.22);
        font-family: sans-serif;
        font-size: 12px;
        max-width: 490px;
        max-height: 76vh;
        overflow-y: auto;
    ">
      <div style="font-size: 14px; font-weight: bold; margin-bottom: 4px;">
        Fase 2 — Gate 2 Global: <span style="color: {overall_color};">{html.escape(g2.overall_verdict.value)}</span>
      </div>
      <div>
        <b>Heredado Fase 1 (Gate 1):</b> <span style="color:{inh_color};font-weight:bold;">{html.escape(g2.inherited_phase1_verdict.value)}</span>
        ({_fmt_es(g2.inherited_phase1_net_free_area_m2)} m² libres)
        | <b>Técnico Fase 2:</b> <span style="color:{tech_color};font-weight:bold;">{html.escape(g2.technical_phase2_verdict.value)}</span>
      </div>
      <div><b>RC:</b> {html.escape(phase2_summary.cadastral_reference_20)} | <b>CRS Métrico:</b> {html.escape(phase2_summary.crs_metric)}</div>
      <div>
        <b>Envolventes Retranqueos:</b> B1 {_fmt_es(sb.scenario_b1.net_area_m2)} m² ({_fmt_es(sb.scenario_b1.net_area_pct_of_parcel)} %)
        | B2 {_fmt_es(sb.scenario_b2.net_area_m2)} m² ({_fmt_es(sb.scenario_b2.net_area_pct_of_parcel)} %)
      </div>
      <div>
        <b>Layout Recomendado ({html.escape(rec_layout.layout_id)}):</b>
        {rec_layout.n_tables} mesas ({rec_layout.n_modules} mód.) · {_fmt_es(rec_layout.power_kwp)} kWp / {_fmt_es(rec_layout.power_mwac, 4)} MWac · {_fmt_es(rec_mwh)} MWh/año
      </div>
      <div>
        <b>PVGIS ({html.escape(sr.radiation_db)}):</b>
        Fija {sr.fixed_design.slope_deg:.0f}° {_fmt_es(sr.fixed_design.e_y_kwh_kwp)} | Seguidor {_fmt_es(sr.tracker_1axis.e_y_kwh_kwp)} kWh/kWp/año | TMY {sr.tmy_hours_count} h
      </div>
      <div>
        <b>Red OSM:</b> MT {mt_dist_txt} | Subestación {sub_dist_txt} | <b>Capacidad:</b> {html.escape(cap_txt)}
      </div>
      <hr style="margin:6px 0;border:none;border-top:1px solid #e2e8f0;">
      <ul style="margin:4px 0 0 16px;padding:0;">
        {criteria_items}
      </ul>
      {empty_block}
    </div>
    """


def render_phase2_map(phase2_summary: Phase2Summary, repo_root: Path) -> Path:
    """Renderiza el mapa interactivo multicapa de Fase 2 en EPSG:4326 usando únicamente métricas EPSG:25830."""
    repo_root = Path(repo_root).resolve()
    parcel_path = _resolve_path(repo_root, phase2_summary.parcel_geojson_path)
    parcel_gdf_25830 = _load_gdf_as_epsg25830(parcel_path, required=True)
    if len(parcel_gdf_25830) == 0:
        raise ValueError(f"GeoJSON de parcela vacío: {parcel_path}")

    # Centroide y clipping exclusivamente en EPSG:25830 (prohibido operar métricamente en EPSG:4326)
    parcel_geom_25830 = unary_union(list(parcel_gdf_25830.geometry))
    centroid_25830 = parcel_geom_25830.centroid
    to_4326 = Transformer.from_crs("EPSG:25830", "EPSG:4326", always_xy=True)
    center_lon, center_lat = to_4326.transform(centroid_25830.x, centroid_25830.y)

    sb = phase2_summary.setbacks
    lc = phase2_summary.layout_comparison
    gr = phase2_summary.grid_and_evacuation

    setbacks_gdf = _prepare_setbacks_display_gdf(
        _load_gdf_as_epsg25830(_resolve_path(repo_root, sb.setbacks_geojson_path), required=False)
    )
    b1_gdf = _prepare_envelope_display_gdf(
        _load_gdf_as_epsg25830(_resolve_path(repo_root, sb.scenario_b1.geojson_path), required=False)
    )
    b2_gdf = _prepare_envelope_display_gdf(
        _load_gdf_as_epsg25830(_resolve_path(repo_root, sb.scenario_b2.geojson_path), required=False)
    )
    grid_gdf = _prepare_grid_display_gdf(
        _load_gdf_as_epsg25830(_resolve_path(repo_root, gr.grid_infra_geojson_path), required=False)
    )
    gva_fv_gdf = _prepare_gva_fv_display_gdf(
        _load_gdf_as_epsg25830(_resolve_path(repo_root, gr.gva_fv_geojson_path), required=False)
    )
    corridor_gdf = _prepare_corridor_display_gdf(
        _load_gdf_as_epsg25830(_resolve_path(repo_root, gr.evacuation_corridor_geojson_path), required=False)
    )

    max_corr_m = max(
        [
            opt.line_length_m
            for opt in (gr.evacuation_mt_option, gr.evacuation_at_option)
            if opt is not None
        ]
        or [0.0]
    )
    mfe_gdf, rn_gdf, benabal_gdf = _load_optional_phase1_reference_layers(
        repo_root,
        parcel_geom_25830,
        max_corridor_m=max_corr_m,
    )

    m = folium.Map(
        location=[center_lat, center_lon],
        zoom_start=17,
        tiles="OpenStreetMap",
        control_scale=True,
    )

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

    empty_layers: List[str] = []

    # 1. Referencias territoriales opcionales de Fase 1
    if _add_styled_geojson_layer(
        m,
        name="Referencia Fase 1 — RN2000 (LIC/ZEC Alt Palància)",
        gdf_25830=rn_gdf,
        style_fn=lambda _f: {
            "color": "#7e22ce",
            "weight": 2.0,
            "fillColor": "#a855f7",
            "fillOpacity": 0.14,
            "dashArray": "6, 4",
        },
        tooltip_fields=[("layer_title", "Capa"), ("feature_name", "Espacio"), ("source_provider", "Fuente")],
        show=True,
    ):
        empty_layers.append("RN2000")

    if _add_styled_geojson_layer(
        m,
        name="Referencia Fase 1 — Vía Pecuaria (Cañada de Benabal)",
        gdf_25830=benabal_gdf,
        style_fn=lambda _f: {
            "color": "#ea580c",
            "weight": 2.2,
            "fillColor": "#fdba74",
            "fillOpacity": 0.28,
        },
        tooltip_fields=[("name", "Vía Pecuaria"), ("category", "Categoría"), ("width_txt", "Anchura legal")],
        show=True,
    ):
        empty_layers.append("Cañada de Benabal")

    if _add_styled_geojson_layer(
        m,
        name="Mancha Forestal MFE (MFE25 / MFE50)",
        gdf_25830=mfe_gdf,
        style_fn=lambda _f: {
            "color": "#15803d",
            "weight": 1.8,
            "fillColor": "#4ade80",
            "fillOpacity": 0.24,
        },
        tooltip_fields=[("layer_title", "Capa MFE"), ("feature_name", "Formación"), ("source_provider", "Fuente")],
        show=True,
    ):
        empty_layers.append("Mancha MFE")

    # 2. Retranqueos físicos y envolventes B1 / B2
    setback_colors = {
        "BOUNDARY_SETBACK": ("#ea580c", "#fb923c"),
        "ROAD_SETBACK": ("#b91c1c", "#ef4444"),
        "MFE_FOREST_EXCLUSION": ("#15803d", "#22c55e"),
    }
    if _add_styled_geojson_layer(
        m,
        name="Retranqueos Físicos (Linderos 5 m / Viario 10 m / MFE)",
        gdf_25830=setbacks_gdf,
        style_fn=lambda feat: {
            "color": setback_colors.get(str((feat.get("properties") or {}).get("zone_type", "")), ("#d97706", "#fbbf24"))[0],
            "weight": 1.8,
            "fillColor": setback_colors.get(str((feat.get("properties") or {}).get("zone_type", "")), ("#d97706", "#fbbf24"))[1],
            "fillOpacity": 0.30,
        },
        tooltip_fields=[
            ("zone_type", "Tipo de zona"),
            ("description", "Descripción"),
            ("area_m2_txt", "Superficie (m²)"),
            ("area_ha_txt", "Superficie (ha)"),
        ],
        show=True,
    ):
        empty_layers.append("Retranqueos")

    if _add_styled_geojson_layer(
        m,
        name=f"Envolvente Neta B1 ({_fmt_es(sb.scenario_b1.net_area_m2)} m² · {_fmt_es(sb.scenario_b1.net_area_pct_of_parcel)} %)",
        gdf_25830=b1_gdf,
        style_fn=lambda _f: {
            "color": "#0284c7",
            "weight": 2.5,
            "fillColor": "#38bdf8",
            "fillOpacity": 0.14,
            "dashArray": "5, 4",
        },
        tooltip_fields=[
            ("scenario_id", "Escenario"),
            ("part_id", "Polígono"),
            ("area_m2_txt", "Superficie neta"),
            ("pct_txt", "% Parcela"),
        ],
        show=True,
    ):
        empty_layers.append("Envolvente B1")

    if _add_styled_geojson_layer(
        m,
        name=f"Envolvente Neta B2 sin MFE ({_fmt_es(sb.scenario_b2.net_area_m2)} m² · {_fmt_es(sb.scenario_b2.net_area_pct_of_parcel)} %)",
        gdf_25830=b2_gdf,
        style_fn=lambda _f: {
            "color": "#16a34a",
            "weight": 2.5,
            "fillColor": "#22c55e",
            "fillOpacity": 0.22,
        },
        tooltip_fields=[
            ("scenario_id", "Escenario"),
            ("part_id", "Polígono"),
            ("area_m2_txt", "Superficie neta"),
            ("pct_txt", "% Parcela"),
        ],
        show=True,
    ):
        empty_layers.append("Envolvente B2")

    # 3. Layouts Fija vs. Seguidor 1 Eje y recolección de huellas CT
    ct_parts: List[gpd.GeoDataFrame] = []
    for scenario in lc.scenarios:
        raw_layout_gdf = _load_gdf_as_epsg25830(_resolve_path(repo_root, scenario.geojson_path), required=False)
        if len(raw_layout_gdf) > 0 and "feature_role" in raw_layout_gdf.columns:
            tables_gdf = raw_layout_gdf[raw_layout_gdf["feature_role"].astype(str) == "SOLAR_TABLE"].copy()
            ct_sub = raw_layout_gdf[raw_layout_gdf["feature_role"].astype(str) == "CT_INVERTER_PAD"].copy()
            if len(ct_sub) > 0:
                ct_sub["ct_area_txt"] = f"{_fmt_es(scenario.ct_pad_area_m2)} m² (6,0 × 4,0 m)"
                ct_parts.append(ct_sub)
        else:
            tables_gdf = raw_layout_gdf

        is_tracker = "TRACKER" in scenario.structure_type.upper()
        tech_label = "Seguidor 1 Eje N-S" if is_tracker else "Estructura Fija Sur 2V"
        is_rec = scenario.layout_id == lc.recommended_layout_id
        rec_tag = " [RECOMENDADO]" if is_rec else ""

        if len(tables_gdf) > 0:
            tables_gdf["power_kwp_txt"] = tables_gdf["power_kwp"].apply(lambda v: f"{_format_optional_es(v)} kWp")
            tables_gdf["tilt_txt"] = tables_gdf["tilt_deg"].apply(lambda v: f"{_format_optional_es(v, 1)}°")
            tables_gdf["azimuth_txt"] = tables_gdf["azimuth_deg"].apply(lambda v: f"{_format_optional_es(v, 1)}°")
            layer_name = (
                f"Layout {scenario.layout_id} — {tech_label} "
                f"({scenario.n_tables} mesas · {_fmt_es(scenario.power_kwp)} kWp){rec_tag}"
            )
        else:
            layer_name = f"Layout {scenario.layout_id} — {tech_label}{rec_tag}"

        color_line = "#0f766e" if is_tracker else "#1d4ed8"
        color_fill = "#14b8a6" if is_tracker else "#3b82f6"
        if _add_styled_geojson_layer(
            m,
            name=layer_name,
            gdf_25830=tables_gdf,
            style_fn=lambda _f, cl=color_line, cf=color_fill: {
                "color": cl,
                "weight": 1.6,
                "fillColor": cf,
                "fillOpacity": 0.65,
            },
            tooltip_fields=[
                ("layout_id", "Layout"),
                ("table_id", "Mesa"),
                ("string_id", "String"),
                ("n_modules", "Módulos"),
                ("power_kwp_txt", "Potencia"),
                ("tilt_txt", "Inclinación"),
                ("azimuth_txt", "Azimut"),
            ],
            show=is_rec,
        ):
            empty_layers.append(f"Layout {scenario.layout_id}")

    ct_all_gdf = _combine_gdfs_25830(ct_parts)
    if len(ct_all_gdf) > 0:
        for col in ("layout_id", "table_id", "ct_area_txt"):
            if col not in ct_all_gdf.columns:
                ct_all_gdf[col] = "-"
    if _add_styled_geojson_layer(
        m,
        name="Huella Centro de Transformación (CT / Inversores)",
        gdf_25830=ct_all_gdf,
        style_fn=lambda _f: {
            "color": "#6d28d9",
            "weight": 2.2,
            "fillColor": "#8b5cf6",
            "fillOpacity": 0.72,
        },
        tooltip_fields=[
            ("layout_id", "Escenario"),
            ("table_id", "Reserva CT"),
            ("ct_area_txt", "Superficie reservada"),
        ],
        show=True,
    ):
        empty_layers.append("Huella CT")

    # 4. Corredor de evacuación MT / AT, Red OSM y Expedientes GVA 2601_Fotovoltaicas
    def _corridor_style(feat: Dict[str, Any]) -> Dict[str, Any]:
        props = feat.get("properties") or {}
        opt = str(props.get("option_id", ""))
        role = str(props.get("feature_role", ""))
        is_mt = opt == "MT_DISTRIBUTION"
        if role == "LINE":
            return {
                "color": "#0284c7" if is_mt else "#dc2626",
                "weight": 4.0 if is_mt else 3.0,
                "opacity": 0.95,
                "dashArray": None if is_mt else "8, 6",
            }
        return {
            "color": "#0284c7" if is_mt else "#dc2626",
            "weight": 1.2,
            "fillColor": "#38bdf8" if is_mt else "#f87171",
            "fillOpacity": 0.18 if is_mt else 0.12,
        }

    if _add_styled_geojson_layer(
        m,
        name="Corredor Preliminar de Evacuación (MT / AT)",
        gdf_25830=corridor_gdf,
        style_fn=_corridor_style,
        tooltip_fields=[
            ("option_id", "Opción"),
            ("feature_role", "Elemento"),
            ("target_description", "Destino"),
            ("length_m_txt", "Longitud"),
            ("corridor_area_m2_txt", "Área banda"),
            ("crossed_layers", "Capas cruzadas"),
        ],
        show=True,
    ):
        empty_layers.append("Corredor de Evacuación")

    def _grid_style(feat: Dict[str, Any]) -> Dict[str, Any]:
        cat = str((feat.get("properties") or {}).get("asset_category", ""))
        if cat == "substation":
            return {"color": "#b91c1c", "weight": 2.5, "fillColor": "#ef4444", "fillOpacity": 0.55}
        if cat == "line_at":
            return {"color": "#ea580c", "weight": 3.2, "opacity": 0.9}
        return {"color": "#0369a1", "weight": 2.2, "opacity": 0.85}

    if _add_styled_geojson_layer(
        m,
        name=f"Red Eléctrica OSM (Subestaciones: {gr.osm_substations_count}, AT: {gr.osm_at_lines_count}, MT: {gr.osm_mt_lines_cables_count})",
        gdf_25830=grid_gdf,
        style_fn=_grid_style,
        tooltip_fields=[
            ("osm_id", "OSM ID"),
            ("asset_category", "Categoría"),
            ("power_tag", "Etiqueta"),
            ("name_txt", "Nombre"),
            ("voltage_txt", "Tensión"),
            ("distance_m_txt", "Distancia parcela"),
        ],
        show=True,
    ):
        empty_layers.append("Red Eléctrica OSM")

    stage_colors = {
        "Explotacion": ("#15803d", "#22c55e"),
        "Tramitacion": ("#d97706", "#fbbf24"),
        "Desestimadas": ("#475569", "#94a3b8"),
        "LocalizacionExpedientes": ("#4338ca", "#818cf8"),
    }
    if _add_styled_geojson_layer(
        m,
        name="Expedientes e Infraestructura PV (GVA 2601_Fotovoltaicas)",
        gdf_25830=gva_fv_gdf,
        style_fn=lambda feat: {
            "color": stage_colors.get(str((feat.get("properties") or {}).get("stage", "")), ("#6366f1", "#a5b4fc"))[0],
            "weight": 2.0,
            "fillColor": stage_colors.get(str((feat.get("properties") or {}).get("stage", "")), ("#6366f1", "#a5b4fc"))[1],
            "fillOpacity": 0.30,
        },
        tooltip_fields=[
            ("stage", "Estado"),
            ("layer_name", "Capa GVA"),
            ("asset_category", "Categoría"),
            ("feature_name", "Expediente / Elemento"),
            ("power_mw_txt", "Potencia"),
            ("voltage_kv_txt", "Tensión"),
            ("distance_m_txt", "Distancia parcela"),
        ],
        show=True,
    ):
        empty_layers.append("GVA 2601_Fotovoltaicas")

    # 5. Parcela objetivo y marcador central (siempre arriba)
    g2 = phase2_summary.gate2
    rec_layout = next((s for s in lc.scenarios if s.layout_id == lc.recommended_layout_id), lc.scenarios[0])
    parcel_popup_html = f"""
    <div style="font-family:sans-serif;font-size:12px;min-width:300px;">
      <h4 style="margin:0 0 6px 0;color:#1e3a8a;">Parcela {html.escape(phase2_summary.cadastral_reference_20)}</h4>
      <b>Gate 2 Global:</b> <b>{html.escape(g2.overall_verdict.value)}</b>
      (Fase 1: {html.escape(g2.inherited_phase1_verdict.value)} | Técnico Fase 2: {html.escape(g2.technical_phase2_verdict.value)})<br>
      <b>Superficie Bruta (EPSG:25830):</b> {_fmt_es(sb.scenario_b1.parcel_gross_area_m2)} m²<br>
      <b>Envolvente B1:</b> {_fmt_es(sb.scenario_b1.net_area_m2)} m² ({_fmt_es(sb.scenario_b1.net_area_pct_of_parcel)} %)<br>
      <b>Envolvente B2 (sin MFE):</b> {_fmt_es(sb.scenario_b2.net_area_m2)} m² ({_fmt_es(sb.scenario_b2.net_area_pct_of_parcel)} %)<br>
      <b>Layout Recomendado:</b> {html.escape(rec_layout.layout_id)} — {_fmt_es(rec_layout.power_kwp)} kWp ({rec_layout.n_tables} mesas)
    </div>
    """
    fg_parcel = folium.FeatureGroup(
        name=f"Parcela Objetivo ({phase2_summary.cadastral_reference_20})",
        show=True,
    )
    parcel_geojson = _to_epsg4326_geojson_dict(parcel_gdf_25830, ["cadastral_reference_20"])
    folium.GeoJson(
        data=parcel_geojson,
        style_function=lambda _x: {
            "color": "#facc15",
            "weight": 3.5,
            "fillColor": "#fde047",
            "fillOpacity": 0.08,
        },
        tooltip=folium.Tooltip(
            f"<b>Parcela {html.escape(phase2_summary.cadastral_reference_20)}</b> "
            f"(B1: {_fmt_es(sb.scenario_b1.net_area_m2)} m² | B2: {_fmt_es(sb.scenario_b2.net_area_m2)} m²)"
        ),
        popup=folium.Popup(parcel_popup_html, max_width=420),
    ).add_to(fg_parcel)

    marker_color = (
        "red"
        if g2.overall_verdict == GateVerdict.NO_GO
        else ("orange" if g2.overall_verdict == GateVerdict.CONDICIONADO else "green")
    )
    folium.Marker(
        location=[center_lat, center_lon],
        tooltip=f"Parcela {phase2_summary.cadastral_reference_20} — Gate 2: {g2.overall_verdict.value} (Técnico: {g2.technical_phase2_verdict.value})",
        popup=folium.Popup(parcel_popup_html, max_width=420),
        icon=folium.Icon(color=marker_color, icon="info-sign"),
    ).add_to(fg_parcel)
    fg_parcel.add_to(m)

    m.get_root().html.add_child(folium.Element(_build_gate2_floating_panel_html(phase2_summary, empty_layers)))
    folium.LayerControl(collapsed=False).add_to(m)

    out_html_path = _resolve_path(repo_root, phase2_summary.interactive_map_html_path)
    out_html_path.parent.mkdir(parents=True, exist_ok=True)
    m.save(str(out_html_path))
    return out_html_path


# ---------------------------------------------------------------------------
# Generación del Informe Didáctico Obligatorio de Fase 2 (RF-025)
# ---------------------------------------------------------------------------


def _md_cell(txt: str) -> str:
    return txt.replace("|", "·")


def _format_layout_row(sc: LayoutScenarioResult, recommended_id: str) -> str:
    rec_mark = " ⭐" if sc.layout_id == recommended_id else ""
    tech = "Seguidor 1 Eje N-S (`1V`)" if "TRACKER" in sc.structure_type.upper() else "Fija Sur (`2V`)"
    bt_txt = (
        f"{_fmt_es(sc.backtracking_critical_angle_deg)}°"
        if sc.backtracking_critical_angle_deg is not None
        else "—"
    )
    if sc.n_tables == 0:
        tables_txt = _EMPTY_LABEL
        mods_txt = "0 (0 strings)"
        power_txt = "0,00 kWp / 0,0000 MWac"
    else:
        tables_txt = str(sc.n_tables)
        mods_txt = f"{sc.n_modules} ({sc.n_strings}×{sc.modules_per_string})"
        power_txt = f"**{_fmt_es(sc.power_kwp)} kWp** ({_fmt_es(sc.power_mwac, 4)} MWac)"

    return (
        f"| **{sc.layout_id}**{rec_mark} | {sc.envelope_scenario} | {tech} | "
        f"{_fmt_es(sc.tilt_deg, 1)}° (máx. {_fmt_es(sc.tracker_max_tilt_deg, 0)}°)"
        if sc.tracker_max_tilt_deg is not None
        else f"| **{sc.layout_id}**{rec_mark} | {sc.envelope_scenario} | {tech} | {_fmt_es(sc.tilt_deg, 1)}°"
    ) + (
        f" | {_fmt_es(sc.pitch_m)} m | {_fmt_es(sc.gcr, 4)} | {bt_txt} | "
        f"{tables_txt} | {mods_txt} | {power_txt} | "
        f"{_fmt_es(sc.dc_ac_ratio)} | {_fmt_es(sc.table_footprint_area_m2)} m² | "
        f"{_fmt_es(sc.usable_envelope_area_m2)} m² | {_fmt_es(sc.power_density_mwp_per_ha, 4)} |"
    )


def _format_pvcalc_row(label: str, pv: PvgisPvcalcSummary) -> str:
    az_txt = "Eje N-S (`-` en PVGIS)" if pv.azimuth_deg is None else f"{_fmt_es(pv.azimuth_deg, 1)}° (PVGIS)"
    spec_txt = f"{_fmt_es(pv.loss_spectral_pct)} %" if pv.loss_spectral_pct is not None else "N/A"
    sd_txt = f"±{_fmt_es(pv.sd_y_kwh_kwp)} kWh/kWp" if pv.sd_y_kwh_kwp is not None else "N/D"
    return (
        f"| **{label}** (`{pv.config_id}`) | {_fmt_es(pv.slope_deg, 1)}° | {az_txt} | "
        f"**{_fmt_es(pv.e_y_kwh_kwp)} kWh/kWp** | {_fmt_es(pv.h_i_y_kwh_m2)} kWh/m² | "
        f"{sd_txt} | {_fmt_es(pv.loss_aoi_pct)} % | {spec_txt} | "
        f"{_fmt_es(pv.loss_temp_irrad_pct)} % | **{_fmt_es(pv.loss_total_pct)} %** |"
    )


def _format_mrcalc_row(desc: str, st: PvgisVariableStats) -> str:
    return (
        f"| **{st.variable_name}** ({desc}) | {st.start_year}–{st.end_year} ({st.years_count} años) | "
        f"**{_fmt_es(st.mean_kwh_m2_yr)} kWh/m²** | ±{_fmt_es(st.std_kwh_m2_yr)} kWh/m² | "
        f"**{_fmt_es(st.std_pct)} %** | {_fmt_es(st.min_kwh_m2_yr)} | {_fmt_es(st.max_kwh_m2_yr)} |"
    )


def _format_corridor_block(opt: Optional[EvacuationCorridorOption], title: str) -> str:
    if opt is None:
        return f"#### {title}\n* **Estado:** {_EMPTY_LABEL} (no existe infraestructura candidata trazable en el radio analizado).\n"

    buf_note = (
        f"**Sí** — El corredor ({_fmt_es(opt.line_length_m)} m) **supera el radio cartográfico de 2.000 m** "
        "descargado en Fase 1 (`exceeds_phase1_2km_buffer = True`). Bajo política *Zero-Hallucination*, los cruzamientos "
        "exactos están verificados en los primeros 2.000 m y el tramo restante exige ampliar el inventario territorial."
        if opt.exceeds_phase1_2km_buffer
        else f"**No** — Todo el trazado ({_fmt_es(opt.line_length_m)} m) queda cubierto dentro del radio de 2.000 m de Fase 1."
    )
    crossed_txt = (
        ", ".join(f"`{layer}`" for layer in opt.crossed_phase1_layers)
        if opt.crossed_phase1_layers
        else _EMPTY_LABEL
    )
    permits_txt = (
        "\n".join(f"  {idx}. {p}" for idx, p in enumerate(opt.required_crossing_permits, start=1))
        if opt.required_crossing_permits
        else f"  * {_EMPTY_LABEL}"
    )
    kv_txt = f"{_fmt_es(opt.target_voltage_kv, 0)} kV" if opt.target_voltage_kv is not None else "Media Tensión (tensión OSM no etiquetada)"
    target_txt = opt.target_description if kv_txt in opt.target_description else f"{opt.target_description} ({kv_txt})"
    return (
        f"#### {title} (`{opt.option_id}`)\n"
        f"* **Destino de entronque:** {target_txt}\n"
        f"* **Longitud rectilínea preliminar (`EPSG:25830`):** **{_fmt_es(opt.line_length_m)} m** "
        f"(banda de servidumbre ±{_fmt_es(opt.corridor_buffer_m, 1)} m → **{_fmt_es(opt.corridor_area_m2)} m²**)\n"
        f"* **Alcance 2.000 m de Fase 1:** {buf_note}\n"
        f"* **Alertas territoriales críticas:** Cañada de Benabal: **{'Sí' if opt.crosses_canada_de_benabal_band else 'No'}** | "
        f"Red Natura 2000: **{'Sí' if opt.crosses_rn2000 else 'No'}** | "
        f"Forestal (`IVM/MFE`): **{'Sí' if opt.crosses_forest_ivm_or_mfe else 'No'}**\n"
        f"* **Capas de Fase 1 intersectadas ({len(opt.crossed_phase1_layers)}):** {crossed_txt}\n"
        f"* **Permisos y autorizaciones de cruzamiento requeridos:**\n{permits_txt}\n"
    )


def generate_phase2_didactic_report(
    phase0_summary: Phase0Summary,
    phase1_summary: Phase1Summary,
    phase2_summary: Phase2Summary,
    repo_root: Path,
) -> Path:
    """Redacta el informe didáctico obligatorio de Fase 2 con trazabilidad 100 % a phase2_summary.json."""
    repo_root = Path(repo_root).resolve()
    p0 = phase0_summary.parcel
    sb = phase2_summary.setbacks
    lc = phase2_summary.layout_comparison
    sol = lc.solstice_design_shading
    sr = phase2_summary.solar_resource
    gr = phase2_summary.grid_and_evacuation
    g2 = phase2_summary.gate2

    # Conteo de artefactos brutos desde manifest_phase2.json si existe en disco
    manifest_path = _resolve_path(repo_root, phase2_summary.raw_manifest_path)
    if manifest_path.is_file():
        manifest_data = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest_total = int(manifest_data.get("total_artifacts", len(sr.raw_artifacts) + len(gr.raw_artifacts)))
        pvgis_art_count = int(manifest_data.get("pvgis_artifacts_count", len(sr.raw_artifacts)))
        grid_art_count = int(manifest_data.get("grid_artifacts_count", len(gr.raw_artifacts)))
    else:
        manifest_total = len({a.raw_file_path for a in [*sr.raw_artifacts, *gr.raw_artifacts]})
        pvgis_art_count = len(sr.raw_artifacts)
        grid_art_count = len(gr.raw_artifacts)

    # 1. Envolventes B1 y B2
    b1 = sb.scenario_b1
    b2 = sb.scenario_b2
    b1_status_txt = _EMPTY_LABEL if b1.is_empty else f"**{_fmt_es(b1.net_area_m2)} m²** ({_fmt_es(b1.net_area_ha, 4)} ha · {_fmt_es(b1.net_area_pct_of_parcel)} %)"
    b2_status_txt = _EMPTY_LABEL if b2.is_empty else f"**{_fmt_es(b2.net_area_m2)} m²** ({_fmt_es(b2.net_area_ha, 4)} ha · {_fmt_es(b2.net_area_pct_of_parcel)} %)"

    # 2. Tabla comparativa de layouts
    layout_rows = "\n".join(_format_layout_row(sc, lc.recommended_layout_id) for sc in lc.scenarios)
    tracker_example = next((s for s in lc.scenarios if "TRACKER" in s.structure_type.upper()), lc.scenarios[0])
    fixed_example = next((s for s in lc.scenarios if "FIXED" in s.structure_type.upper()), lc.scenarios[0])
    bt_angle_txt = (
        f"{_fmt_es(tracker_example.backtracking_critical_angle_deg)}°"
        if tracker_example.backtracking_critical_angle_deg is not None
        else "N/D"
    )

    # 3. Recurso solar PVGIS (PVcalc, mensual 12m, MRcalc, balance preliminar)
    pvcalc_rows = "\n".join(
        [
            _format_pvcalc_row("Fija Óptima PVGIS", sr.fixed_optimal),
            _format_pvcalc_row("Fija Diseño", sr.fixed_design),
            _format_pvcalc_row("Seguidor 1 Eje Horiz.", sr.tracker_1axis),
        ]
    )

    month_names = {
        1: "Enero", 2: "Febrero", 3: "Marzo", 4: "Abril", 5: "Mayo", 6: "Junio",
        7: "Julio", 8: "Agosto", 9: "Septiembre", 10: "Octubre", 11: "Noviembre", 12: "Diciembre",
    }
    fd_by_m = {m.month: m for m in sr.fixed_design.monthly}
    tr_by_m = {m.month: m for m in sr.tracker_1axis.monthly}
    monthly_rows = "\n".join(
        f"| {month_names[m]} ({m:02d}) | {_fmt_es(fd_by_m[m].h_i_m_kwh_m2)} | **{_fmt_es(fd_by_m[m].e_m_kwh_kwp)}** | "
        f"{_fmt_es(tr_by_m[m].h_i_m_kwh_m2)} | **{_fmt_es(tr_by_m[m].e_m_kwh_kwp)}** |"
        for m in range(1, 13)
    )

    mrcalc_rows = "\n".join(
        [
            _format_mrcalc_row("Irradiación Horizontal Global", sr.mrcalc_ghi),
            _format_mrcalc_row("Irradiación en Plano Óptimo", sr.mrcalc_gii_opt),
            _format_mrcalc_row(f"Irradiación en Plano Diseño ({_fmt_es(sr.fixed_design.slope_deg, 0)}°)", sr.mrcalc_gii_design),
            _format_mrcalc_row("Irradiación Directa Normal", sr.mrcalc_dni),
        ]
    )

    energy_rows = "\n".join(
        (
            f"| **{e.layout_id}** | {_fmt_es(e.power_kwp)} kWp | {_fmt_es(e.power_kwac)} kWac | "
            f"{_fmt_es(e.specific_yield_kwh_kwp_yr)} kWh/kWp | "
            f"{'0,00 MWh/año (' + _EMPTY_LABEL + ')' if e.power_kwp == 0.0 else '**' + _fmt_es(e.annual_energy_mwh_yr) + ' MWh/año**'} | "
            f"{_fmt_es(e.capacity_factor_pct)} % | ±{_fmt_es(e.interannual_sigma_pct)} % |"
        )
        for e in phase2_summary.preliminary_energy_estimates
    )

    # 4. Red eléctrica OSM + GVA 2601_Fotovoltaicas + Capacidad + Corredores
    def _nearest_row(label: str, item: Any) -> str:
        if item is None:
            return f"| **{label}** | — | {_EMPTY_LABEL} | — | — | — |"
        kv = f"{_fmt_es(item.voltage_kv, 0)} kV" if item.voltage_kv is not None else "N/D"
        mw = f"{_fmt_es(item.power_mw, 2)} MW" if item.power_mw is not None else "N/D"
        return (
            f"| **{label}** | {item.source} | {item.name or 'Sin nombre'} | "
            f"`{item.stage_or_tag}` | {kv} / {mw} | **{_fmt_es(item.distance_m)} m** |"
        )

    nearest_grid_rows = "\n".join(
        [
            _nearest_row("Línea Media Tensión (OSM)", gr.nearest_osm_mt_line),
            _nearest_row("Subestación (OSM)", gr.nearest_osm_substation),
            _nearest_row("Línea Alta Tensión (OSM)", gr.nearest_osm_at_line),
            _nearest_row("Línea Evacuación (GVA 2601)", gr.nearest_gva_line),
            _nearest_row("Subestación (GVA 2601)", gr.nearest_gva_substation),
        ]
    )

    if gr.gva_fv_counts_by_stage:
        gva_stage_rows = "\n".join(
            f"| `{stage}` | {count if count > 0 else _EMPTY_LABEL} |"
            for stage, count in gr.gva_fv_counts_by_stage.items()
        )
    else:
        gva_stage_rows = f"| Sin etapas con elementos | {_EMPTY_LABEL} |"

    if gr.nearest_gva_expedientes:
        gva_exp_rows = "\n".join(
            f"| {exp.name or 'Sin nombre'} | `{exp.stage_or_tag}` | "
            f"{f'{_fmt_es(exp.power_mw, 3)} MW' if exp.power_mw is not None else 'N/D'} | "
            f"**{_fmt_es(exp.distance_m)} m** |"
            for exp in gr.nearest_gva_expedientes
        )
    else:
        gva_exp_rows = f"| {_EMPTY_LABEL} | — | — | — |"

    cap_avail_txt = (
        f"**{_fmt_es(gr.available_capacity_mw, 3)} MW** (verificada en archivo oficial local)"
        if gr.capacity_status == GridCapacityStatus.VERIFICADA_ARCHIVO_LOCAL and gr.available_capacity_mw is not None
        else "**`None` (desconocida sin acceso oficial al portal)**"
    )

    corridor_mt_md = _format_corridor_block(gr.evacuation_mt_option, "Opción A — Conexión en Media Tensión")
    corridor_at_md = _format_corridor_block(gr.evacuation_at_option, "Opción B — Conexión en Subestación AT")

    # 5. Matriz Gate 2
    gate2_rows = "\n".join(
        f"| {idx}. **{_md_cell(c.criterion_name)}** | {_md_cell(c.measured_value)} | "
        f"{_md_cell(c.threshold_reference)} | {_verdict_badge(c.verdict)} **{c.verdict.value}** | "
        f"{_md_cell(c.justification)} |"
        for idx, c in enumerate(g2.criteria, start=1)
    )
    cond_lines = (
        "\n".join(f"{idx}. {cond}" for idx, cond in enumerate(g2.conditions_for_phase3, start=1))
        if g2.conditions_for_phase3
        else "* Sin condiciones pendientes para Fase 3."
    )

    rec_est = next(
        (e for e in phase2_summary.preliminary_energy_estimates if e.layout_id == g2.recommended_technical_option),
        phase2_summary.preliminary_energy_estimates[0],
    )
    rec_layout = next(
        (s for s in lc.scenarios if s.layout_id == g2.recommended_technical_option),
        lc.scenarios[0],
    )

    gain_tracker_pct = (
        ((sr.tracker_1axis.e_y_kwh_kwp - sr.fixed_design.e_y_kwh_kwp) / sr.fixed_design.e_y_kwh_kwp) * 100.0
        if sr.fixed_design.e_y_kwh_kwp > 0.0
        else 0.0
    )
    nearest_road_label = phase0_summary.access_and_adjacency.nearest_road_name or "vial de acceso"
    dc_oversizing_pct = max(0.0, (rec_layout.dc_ac_ratio - 1.0) * 100.0) if rec_layout.dc_ac_ratio > 0.0 else 0.0
    tmy_hours_es = _fmt_es(sr.tmy_hours_count, 0)

    md_content = f"""# Informe Didáctico — Fase 2: Retranqueos, Layout, Recurso Solar (PVGIS) y Evacuación Eléctrica (Gate 2)

**Proyecto:** Estudio de Viabilidad Solar Fotovoltaica (`FV_DANI`)  
**Referencia Catastral analizada:** `{phase2_summary.cadastral_reference_20}`  
**Ubicación verificada:** **{p0.municipality_name}** (INE `{p0.municipality_ine_code}`), **{p0.province_name}**, **{p0.autonomous_community}**  
**Especificación SDD:** `{phase2_summary.phase}` (`RF-020` a `RF-025`)  
**Sistema métrico oficial:** `{phase2_summary.crs_metric}` (visualización web en `EPSG:4326` sin cálculos métricos)  
**Fuentes de datos verificadas:** [`phase2_summary.json`](../data/processed/phase2_summary.json) | [`manifest_phase2.json`](../{phase2_summary.raw_manifest_path}) | [`02_red_recurso_layout.html`](maps/{Path(phase2_summary.interactive_map_html_path).name})

---

## 1. Continuidad desde Fase 1: ¿Por qué seguimos si el Gate 1 fue `{phase1_summary.gate1.overall_verdict.value}`?

En la **Fase 1** (`SPEC-01-urban-ambiental`), el dictamen regulatorio del **Gate 1** fue {_verdict_badge(g2.inherited_phase1_verdict)} **`{g2.inherited_phase1_verdict.value}`** con **{_fmt_es(g2.inherited_phase1_net_free_area_m2)} m² libres** debido al solape completo de la parcela con catalogación forestal (`ms:IVM.Montes` al 100 % y subparcela `b` `PINAR MADERABLE`), además de la sensibilidad ambiental MITECO máxima (`GRAY_INDEX = 0`, `ind_15_cam_sant`).

En desarrollo solar profesional es fundamental **no mezclar** dos preguntas distintas:
1. **¿Permite la regulación actual construir en esta parcela hoy?** → Respuesta heredada de Fase 1: {_verdict_badge(g2.inherited_phase1_verdict)} **`{g2.inherited_phase1_verdict.value}`**.
2. **Desde el punto de vista de la ingeniería pura (espacio tras retranqueos, radiación solar y proximidad a red), ¿cómo se diseñaría la planta y qué dictamen técnico obtendría?** → Respuesta propia de Fase 2: {_verdict_badge(g2.technical_phase2_verdict)} **`{g2.technical_phase2_verdict.value}`**.

> **Nota metodológica de Fase 2:** {sb.didactic_override_note}

---

## 2. Retranqueos Físicos y Superficie Edificable Neta (`Escenarios B1 y B2` en `EPSG:25830`)

### ¿Qué son los retranqueos y por qué reducen la superficie útil?
Aunque dispongamos de una finca rústica completa, nunca se pueden clavar paneles justo encima de la valla ni pegados al arcén de una carretera. Un **retranqueo** (*setback*) es una franja de seguridad perimetral obligatoria para:
* Permitir el **paso de vehículos de mantenimiento y bomberos** alrededor de los seguidores o mesas.
* Evitar **sombras de vallado** y cumplir las distancias mínimas a propiedades colindantes (**`{_fmt_es(b1.boundary_setback_m, 1)} m` a linderos**).
* Respetar las zonas de servidumbre y seguridad de carreteras públicas (**`{_fmt_es(b1.road_setback_m, 1)} m` al dominio público viario** colindante).

Además, para evitar el error de **doble conteo** en las esquinas donde se cruzan la banda perimetral de {_fmt_es(b1.boundary_setback_m, 1)} m y la banda viaria de {_fmt_es(b1.road_setback_m, 1)} m, el cálculo geométrico en `{sb.crs}` resta primero el retranqueo a linderos y después únicamente la fracción adicional neta del retranqueo viario.

| Escenario (`EPSG:25830`) | Superficie Bruta | Exclusión Linderos ({_fmt_es(b1.boundary_setback_m, 1)} m) | Exclusión Viaria Adic. ({_fmt_es(b1.road_setback_m, 1)} m) | Exclusión Forestal `MFE` | Superficie Neta Resultante |
| :--- | ---: | ---: | ---: | ---: | :--- |
| **Escenario B1** (Solo retranqueos físicos) | {_fmt_es(b1.parcel_gross_area_m2)} m² | -{_fmt_es(b1.boundary_excluded_area_m2)} m² | -{_fmt_es(b1.road_excluded_area_m2)} m² | 0,00 m² | {b1_status_txt} |
| **Escenario B2** (`B1` menos mancha `MFE25 ∪ MFE50`) | {_fmt_es(b2.parcel_gross_area_m2)} m² | -{_fmt_es(b2.boundary_excluded_area_m2)} m² | -{_fmt_es(b2.road_excluded_area_m2)} m² | -{_fmt_es(b2.mfe_forest_excluded_area_m2)} m² | {b2_status_txt} |

* **Mancha forestal `MFE` dentro de la parcela bruta:** `MFE25` (**{_fmt_es(sb.mfe25_overlap_area_m2)} m²**) y `MFE50` (**{_fmt_es(sb.mfe50_overlap_area_m2)} m²**), formando una unión sin solapes de **{_fmt_es(sb.mfe_union_area_m2)} m²**. Al restarla sobre `B1`, descuenta **{_fmt_es(b2.mfe_forest_excluded_area_m2)} m²** netos adicionales (la parte restante ya quedaba dentro de las franjas de retranqueo).
* **Construcción agraria catastral (`{_fmt_es(sb.cadastral_building_area_m2, 1)} m²`):** {sb.cadastral_building_note}

---

## 3. Dimensionamiento Geométrico y Comparativa de Layout (`Fija Sur 2V` vs. `Seguidor 1 Eje N-S 1V`)

### Conceptos clave de diseño fotovoltaico en planta
1. **Peor día de sombreado (`{sol.date_label}`, `{_fmt_es(sol.solar_window_start_h, 0)}:00–{_fmt_es(sol.solar_window_end_h, 0)}:00` hora solar):** El **21 de diciembre** el Sol alcanza su altura más baja del año. A la latitud real de la parcela (**{_fmt_es(sol.latitude_deg, 6)}°**), la elevación solar cae hasta **{_fmt_es(sol.min_solar_altitude_deg)}°** a las 09:00/15:00 h (y **{_fmt_es(sol.noon_solar_altitude_deg)}°** al mediodía solar).
2. ***Pitch* entre filas:** Es la distancia centro a centro entre dos filas consecutivas de paneles. Si las mesas tienen una cuerda inclinada de **{_fmt_es(sol.table_chord_m, 3)} m** a **{_fmt_es(sol.tilt_deg, 1)}°**, el *pitch* mínimo teórico para que la fila delantera no arroje sombra sobre la trasera el 21 de diciembre es **{_fmt_es(sol.min_pitch_m)} m** (equivalente a un `max_gcr_no_shading = {_fmt_es(sol.max_gcr_no_shading, 4)}`). En diseño aplicamos **{_fmt_es(fixed_example.pitch_m)} m**.
3. **GCR (*Ground Coverage Ratio*):** Es la relación entre la superficie de módulos (cuerda) y la superficie total ocupada entre filas (`table_chord_m / pitch_m`).
   * En **Estructura Fija `2V`**, el GCR es **{_fmt_es(fixed_example.gcr, 4)}** (más compacto en dirección N-S, pero requiere 10,45 m de *pitch* para evitar sombras de invierno).
   * En **Seguidor Solar 1 Eje N-S `1V`**, el eje va horizontal (`0,0°`) orientado Norte-Sur y los módulos giran Este-Oeste hasta **±{_fmt_es(tracker_example.tracker_max_tilt_deg or 55.0, 0)}°**, con un GCR nominal de **{_fmt_es(tracker_example.gcr, 4)}** (*pitch* **{_fmt_es(tracker_example.pitch_m)} m**).
4. ***Backtracking*:** Al amanecer y al atardecer, si dos filas paralelas de seguidores siguieran apuntando al Sol con ángulo muy inclinado, se harían sombra entre ellas. El algoritmo de ***backtracking*** empieza a aplanar gradualmente los seguidores en cuanto el ángulo solar transversal supera el **ángulo crítico $\\arccos(\\text{{GCR}}) = {bt_angle_txt}$**, eliminando el sombreado directo entre filas.
5. **Strings, reserva de Centro de Transformación (`CT`) y Ratio `DC/AC`:**
   * Los paneles de **{fixed_example.module_model_reference}** se conectan en serie formando **cadenas (*strings*) completas de {fixed_example.modules_per_string} módulos**.
   * Antes de colocar mesas se reserva dentro del polígono neto la losa del **Centro de Transformación / inversores (`6,0 × 4,0 m = 24,00 m²`)** lo más cerca posible del acceso viario (`{nearest_road_label}`).
   * El **Ratio `DC/AC` (`{_fmt_es(rec_layout.dc_ac_ratio)}`)** expresa cuántos vatios pico de paneles (`kWp` en corriente continua) se instalan por cada vatio nominal del inversor (`kWac` en corriente alterna). Sobredimensionar un {_fmt_es(dc_oversizing_pct, 0)} % el campo DC aprovecha mejor las horas de radiación media sin encarecer innecesariamente los inversores.

| Layout ID | Env. | Tecnología | Inclinación / Giro | *Pitch* | GCR | Áng. Crítico *Backtracking* | Mesas | Módulos (Strings) | Potencia Pico / AC | DC/AC | Huella Planta | Área Útil tras CT | Densidad (MWp/ha) |
| :--- | :---: | :--- | :---: | ---: | ---: | :---: | ---: | :---: | :--- | ---: | ---: | ---: | ---: |
{layout_rows}

* **Validación geométrica (`within`):** Todas las mesas generadas cumplen estrictamente `within(usable_envelope)` en `EPSG:25830` sin invadir retranqueos, mancha MFE en `B2` ni la huella del Centro de Transformación.
* **Selección técnica recomendada:** {lc.recommendation_note}

---

## 4. Recurso Solar Oficial (`PVGIS v5.3` JRC), Incerteza Interanual y `TMY 8.760 h`

### ¿Qué significan `GHI`, `DNI` y `GII`?
* **`GHI` (*Global Horizontal Irradiance*):** Energía solar total que llega por metro cuadrado sobre una superficie plana horizontal (útil para comparar climas entre regiones).
* **`DNI` (*Direct Normal Irradiance*):** Energía del haz solar directo que llega perpendicular al disco solar (crucial para seguidores a 1 eje y zonas de cielo despejado).
* **`GII` (*Global In-plane Irradiance*, `H(i)_y`):** Irradiación real que incide **sobre el plano inclinado de nuestros paneles** tras considerar inclinación, orientación y sombras del horizonte topográfico.

> **Convención de azimut PVGIS vs. brújula:** En ingeniería de layout usamos el rumbo brújula (`180° = Sur`), mientras que la API europea **PVGIS** define `aspect = 0°` como **Sur** (`-90° = Este`, `+90° = Oeste`). Para seguidores horizontales `inclined_axis`, PVGIS devuelve azimut `"-"` (`None`).

### A. Comparativa de Producción Específica `PVcalc` (`{sr.radiation_db}`, horizonte DEM activado, pérdidas sistema `14 %`)
La altitud registrada por PVGIS en la celda DEM es **{_fmt_es(sr.elevation_pvgis_m or 0.0, 1)} m** (coherente con los {_fmt_es(phase0_summary.topography.elevation_mean_m)} m del MDT05 IGN), con un perfil de horizonte 360° (`printhorizon`) de **{sr.horizon_points_count} puntos** (obstrucción máxima **{_fmt_es(sr.horizon_max_deg, 1)}°**, media **{_fmt_es(sr.horizon_mean_deg)}°**).

| Configuración PVGIS | Inclinación | Azimut PVGIS | Producción Específica (`E_y`) | Irradiación Plano (`H(i)_y`) | Desv. Est. (`SD_y`) | Pérd. AOI | Pérd. Espectral | Pérd. Temp/Irrad | Pérd. Totales |
| :--- | ---: | :---: | ---: | ---: | :---: | ---: | ---: | ---: | ---: |
{pvcalc_rows}

* **Ganancia del seguidor 1 eje frente a fija `28°`:** El seguidor genera **{_fmt_es(sr.tracker_1axis.e_y_kwh_kwp)} kWh/kWp/año** frente a **{_fmt_es(sr.fixed_design.e_y_kwh_kwp)} kWh/kWp/año** en fija de diseño (**+{_fmt_es(gain_tracker_pct)} %** por unidad de potencia instalada).

### B. Distribución Mensual (`12` meses — Fija Diseño vs. Seguidor 1 Eje)

| Mes | Fija Diseño `H(i)_m` (kWh/m²) | Fija Diseño `E_m` (kWh/kWp) | Seguidor `H(i)_m` (kWh/m²) | Seguidor `E_m` (kWh/kWp) |
| :--- | ---: | ---: | ---: | ---: |
{monthly_rows}

### C. Serie Multianual `MRcalc` (`{sr.mrcalc_ghi.start_year}–{sr.mrcalc_ghi.end_year}`) e Incerteza Interanual para `P50 / P90`
Un único año puede ser excepcionalmente soleado o nublado. Para financiar una planta solar (*bankability*) analizamos la serie histórica de **{sr.mrcalc_ghi.years_count} años** en PVGIS `MRcalc` calculando la **desviación estándar interanual** ($\\sigma$ en `kWh/m²` y `%`), que en la Fase 3 permitirá calcular la producción mediana **`P50`** y conservadora **`P75 / P90`**:

| Variable Solar | Periodo | Media Anual | Desv. Est. (`ddof=1`) | Incerteza Interanual ($\\sigma$ %) | Mínimo Anual | Máximo Anual |
| :--- | :---: | ---: | ---: | ---: | ---: | ---: |
{mrcalc_rows}

* **Año Meteorológico Típico (`TMY`):** Descargado y validado con exactamente **{tmy_hours_es} horas** en [`{sr.tmy_file_path}`](../{sr.tmy_file_path}) listo para la simulación horaria `pvlib` en la Fase 3.

### D. Balance Energético Preliminar (`Layout × PVGIS`)

| Layout ID | Potencia DC | Potencia AC | Prod. Específica | Energía Anual Preliminar (`P50`) | Factor de Capacidad (DC) | Incerteza $\\sigma$ |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: |
{energy_rows}

---

## 5. Red Eléctrica (`OSM` + `GVA 2601_Fotovoltaicas`), Capacidad y Evacuación

### Red de Distribución (`i-DE`) vs. Red de Transporte (`REE`) y Regulación (`RD 1183/2020`)
En España, el sistema eléctrico se divide en dos niveles principales:
* **Red de Distribución (`{gr.distribution_operator}` en Castellón):** Opera líneas de **Media Tensión (`~20–30 kV`)** y subestaciones de reparto. Es el punto lógico de conexión para plantas pequeñas y medianas como la nuestra (**{_fmt_es(rec_layout.power_mwac, 4)} MWac**), usando un Centro de Transformación que eleva de baja tensión (~`800 V`) a `20 kV`.
* **Red de Transporte (`{gr.transmission_operator}`):** Opera las grandes autopistas eléctricas de **Alta Tensión (`>= 220 kV`, p. ej. `400 kV`)**. Construir una subestación elevadora de `220 kV` para una planta menor de `1 MW` es económicamente inviable, por lo que la referencia AT se analiza únicamente como contexto territorial.

### A. Inventario de Infraestructura Eléctrica Próxima (`OSM` en 15 km + `GVA 2601` en 20 km)
En OpenStreetMap (`<= {_fmt_es(gr.osm_search_radius_m / 1000.0, 0)} km`) se inventariaron **{gr.osm_substations_count} subestaciones**, **{gr.osm_at_lines_count} líneas de Alta Tensión** y **{gr.osm_mt_lines_cables_count} líneas/cables de Media Tensión**:

| Elemento más próximo | Fuente | Nombre / Identificador | Categoría / Etiqueta | Tensión / Potencia | Distancia Mínima (`EPSG:25830`) |
| :--- | :---: | :--- | :---: | :---: | ---: |
{nearest_grid_rows}

### B. Competencia y Expedientes Fotovoltaicos (`GVA 2601_Fotovoltaicas`, radio `{_fmt_es(gr.gva_search_radius_m / 1000.0, 0)} km`)
La consulta al WFS oficial de la Generalitat Valenciana permite conocer si otros promotores ya explotan plantas o tramitan expedientes que puedan saturar la capacidad de evacuación comarcal:

| Estado Administrativo (`GVA 2601_Fotovoltaicas`) | Entidades Detectadas (`<= 20 km`) |
| :--- | ---: |
{gva_stage_rows}

| Expediente / Planta PV Cercana | Estado | Potencia Declarada | Distancia (`EPSG:25830`) |
| :--- | :---: | ---: | ---: |
{gva_exp_rows}

### C. Capacidad de Acceso en Nudo (*Política Zero-Hallucination*)
* **Estado actual:** **`{gr.capacity_status.value}`**
* **Capacidad disponible verificada (`available_capacity_mw`):** {cap_avail_txt}
* **Justificación regulatoria (`RD 1183/2020` y `Circular 1/2021 CNMC`):** {gr.capacity_note}

### D. Corredores Preliminares de Evacuación y Cruzamientos Territoriales

{corridor_mt_md}
{corridor_at_md}

---

## 6. Matriz Final Gate 2 (`Doble Veredicto: Heredado Fase 1 vs. Técnico Fase 2`)

| Dimensión del Dictamen Gate 2 | Veredicto | Lectura Práctica |
| :--- | :---: | :--- |
| **Dictamen Heredado de Fase 1 (`Gate 1`)** | {_verdict_badge(g2.inherited_phase1_verdict)} **{g2.inherited_phase1_verdict.value}** | Mantiene el bloqueo territorial vigente (**{_fmt_es(g2.inherited_phase1_net_free_area_m2)} m²** libres en Fase 1). |
| **Dictamen Técnico Propio de Fase 2** | {_verdict_badge(g2.technical_phase2_verdict)} **{g2.technical_phase2_verdict.value}** | Evalúa exclusivamente ingeniería: suelo tras retranqueos, PVGIS, red, corredor y capacidad. |
| **Veredicto Global Consolidado (`Gate 2`)** | {_verdict_badge(g2.overall_verdict)} **{g2.overall_verdict.value}** | Combina el bloqueo de Fase 1 con el dictamen técnico de Fase 2. |

| Criterio Técnico Gate 2 | Valor Medido (`EPSG:25830`) | Umbral / Referencia | Veredicto | Justificación Técnica |
| :--- | :--- | :--- | :---: | :--- |
{gate2_rows}

### Condiciones y Próximos Pasos hacia la Fase 3 (`pvlib` + Modelo Financiero)
{cond_lines}

> **Lectura didáctica de cierre de Fase 2:** {g2.summary_explanation} En términos de ingeniería pura, la ubicación posee un **recurso solar excelente** (**{_fmt_es(sr.tracker_1axis.e_y_kwh_kwp)} kWh/kWp/año** en seguidor, criterio **`GO`**), pero la **escala individual de la parcela** (**{_fmt_es(rec_layout.power_kwp)} kWp** en `{rec_layout.layout_id}` tras retranqueos y respeto al pinar MFE) y los **{_fmt_es(gr.evacuation_mt_option.line_length_m if gr.evacuation_mt_option else 0.0)} m hasta la línea MT** condicionan la economía de escala (aspecto que cuantificaremos con precisión financiera en la **Fase 3** junto con la simulación horaria de 8.760 h en `pvlib`).

---

## 7. Control de Calidad SDD, Manifiesto `SHA-256` y Trazabilidad de Artefactos

* **Manifiesto de descargas brutas (`SHA-256`):** [`{phase2_summary.raw_manifest_path}`](../{phase2_summary.raw_manifest_path}) (**{manifest_total} artefactos oficiales** verificados: {pvgis_art_count} PVGIS v5.3 + {grid_art_count} OSM/GVA `2601_Fotovoltaicas`).
* **Retranqueos y envolventes `EPSG:25830`:** [`{sb.setbacks_geojson_path}`](../{sb.setbacks_geojson_path}), [`{b1.geojson_path}`](../{b1.geojson_path}), [`{b2.geojson_path}`](../{b2.geojson_path}).
* **Layouts reales `EPSG:25830`:** [`{lc.scenarios[0].geojson_path}`](../{lc.scenarios[0].geojson_path}), [`{lc.scenarios[1].geojson_path}`](../{lc.scenarios[1].geojson_path}), [`{lc.scenarios[2].geojson_path}`](../{lc.scenarios[2].geojson_path}), [`{lc.scenarios[3].geojson_path}`](../{lc.scenarios[3].geojson_path}).
* **Red eléctrica, expedientes PV y corredor `EPSG:25830`:** [`{gr.grid_infra_geojson_path}`](../{gr.grid_infra_geojson_path}), [`{gr.gva_fv_geojson_path}`](../{gr.gva_fv_geojson_path}), [`{gr.evacuation_corridor_geojson_path}`](../{gr.evacuation_corridor_geojson_path}).
* **Mapa interactivo multicapa (`EPSG:4326`):** [`{phase2_summary.interactive_map_html_path}`](maps/{Path(phase2_summary.interactive_map_html_path).name}).
* **Contrato JSON consolidado:** [`data/processed/phase2_summary.json`](../data/processed/phase2_summary.json).
"""

    out_md_path = _resolve_path(repo_root, phase2_summary.didactic_report_md_path)
    _atomic_write_text(out_md_path, md_content)
    return out_md_path
