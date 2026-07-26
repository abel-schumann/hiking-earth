from __future__ import annotations

from collections import defaultdict
import html
import json
import math
from pathlib import Path
import zipfile
import xml.etree.ElementTree as ET

from .model import Dataset, RouteMembership, Way
from .styles import LineStyle, ROUTE_STYLES, dash_pattern, route_style, style_for_way


KML_NS = "http://www.opengis.net/kml/2.2"
GX_NS = "http://www.google.com/kml/ext/2.2"
ET.register_namespace("", KML_NS)
ET.register_namespace("gx", GX_NS)


def _kml(name: str) -> str:
    return f"{{{KML_NS}}}{name}"


def _gx(name: str) -> str:
    return f"{{{GX_NS}}}{name}"


def _kml_color(hex_color: str, alpha: str = "ff") -> str:
    value = hex_color.lstrip("#")
    if len(value) != 6:
        raise ValueError(f"Expected #RRGGBB, got {hex_color!r}")
    red, green, blue = value[0:2], value[2:4], value[4:6]
    return f"{alpha}{blue}{green}{red}".lower()


def _distance_m(a: tuple[float, float], b: tuple[float, float]) -> float:
    lon1, lat1 = a
    lon2, lat2 = b
    mean_lat = math.radians((lat1 + lat2) / 2)
    dx = math.radians(lon2 - lon1) * 6_371_008.8 * math.cos(mean_lat)
    dy = math.radians(lat2 - lat1) * 6_371_008.8
    return math.hypot(dx, dy)


def _interpolate(
    a: tuple[float, float], b: tuple[float, float], fraction: float
) -> tuple[float, float]:
    return (
        a[0] + (b[0] - a[0]) * fraction,
        a[1] + (b[1] - a[1]) * fraction,
    )


def dashed_segments(
    geometry: list[tuple[float, float]], on_m: float, off_m: float
) -> list[list[tuple[float, float]]]:
    """Split a polyline into regular on/off segments while preserving phase."""
    return patterned_segments(geometry, (on_m, off_m))


def patterned_segments(
    geometry: list[tuple[float, float]],
    pattern: tuple[float, ...],
) -> list[list[tuple[float, float]]]:
    """Apply an even-length on/off pattern continuously along a polyline."""
    if len(geometry) < 2:
        return []
    if not pattern or len(pattern) % 2 or any(length <= 0 for length in pattern):
        raise ValueError("Dash patterns require positive alternating on/off lengths.")

    pattern_index = 0
    phase = 0.0
    visible = True
    current: list[tuple[float, float]] = [geometry[0]]
    output: list[list[tuple[float, float]]] = []

    for start, end in zip(geometry, geometry[1:]):
        length = _distance_m(start, end)
        if length <= 0:
            continue
        traversed = 0.0
        while traversed < length - 1e-6:
            remaining_state = pattern[pattern_index] - phase
            step = min(length - traversed, remaining_state)
            next_fraction = (traversed + step) / length
            point = _interpolate(start, end, next_fraction)
            if visible:
                if not current:
                    current = [_interpolate(start, end, traversed / length)]
                current.append(point)
            traversed += step
            phase += step
            if phase >= pattern[pattern_index] - 1e-6:
                if visible and len(current) >= 2:
                    output.append(current)
                    current = []
                pattern_index = (pattern_index + 1) % len(pattern)
                visible = not visible
                phase = 0.0

    if visible and len(current) >= 2:
        output.append(current)
    return output


def simplify_geometry(
    geometry: list[tuple[float, float]], tolerance_m: float
) -> list[tuple[float, float]]:
    """Simplify a WGS84 line with Douglas-Peucker using a local metre projection."""
    if tolerance_m <= 0 or len(geometry) <= 2:
        return list(geometry)

    mean_lat = math.radians(sum(point[1] for point in geometry) / len(geometry))
    metres_per_lon = 111_320.0 * max(0.01, math.cos(mean_lat))
    projected = [(lon * metres_per_lon, lat * 111_320.0) for lon, lat in geometry]
    keep = {0, len(geometry) - 1}
    stack = [(0, len(geometry) - 1)]
    tolerance_sq = tolerance_m * tolerance_m

    while stack:
        start_index, end_index = stack.pop()
        start = projected[start_index]
        end = projected[end_index]
        dx = end[0] - start[0]
        dy = end[1] - start[1]
        length_sq = dx * dx + dy * dy
        furthest_index = -1
        furthest_distance_sq = -1.0

        for index in range(start_index + 1, end_index):
            point = projected[index]
            if length_sq <= 1e-12:
                distance_sq = (point[0] - start[0]) ** 2 + (point[1] - start[1]) ** 2
            else:
                fraction = max(
                    0.0,
                    min(
                        1.0,
                        ((point[0] - start[0]) * dx + (point[1] - start[1]) * dy)
                        / length_sq,
                    ),
                )
                nearest_x = start[0] + fraction * dx
                nearest_y = start[1] + fraction * dy
                distance_sq = (point[0] - nearest_x) ** 2 + (point[1] - nearest_y) ** 2
            if distance_sq > furthest_distance_sq:
                furthest_index = index
                furthest_distance_sq = distance_sq

        if furthest_index >= 0 and furthest_distance_sq > tolerance_sq:
            keep.add(furthest_index)
            stack.append((start_index, furthest_index))
            stack.append((furthest_index, end_index))

    return [geometry[index] for index in sorted(keep)]


def _add_style(document: ET.Element, style: LineStyle) -> None:
    style_node = ET.SubElement(document, _kml("Style"), id=style.key)
    line_style = ET.SubElement(style_node, _kml("LineStyle"))
    ET.SubElement(line_style, _kml("color")).text = _kml_color(
        style.color, style.color_alpha
    )
    ET.SubElement(line_style, _kml("width")).text = str(style.width)
    ET.SubElement(line_style, _gx("labelVisibility")).text = "1" if style.labels else "0"

    casing = ET.SubElement(document, _kml("Style"), id=f"{style.key}_casing")
    casing_line = ET.SubElement(casing, _kml("LineStyle"))
    ET.SubElement(casing_line, _kml("color")).text = _kml_color(
        style.outer_color, style.outer_alpha
    )
    ET.SubElement(casing_line, _kml("width")).text = str(style.width + 2.2)
    ET.SubElement(casing_line, _gx("labelVisibility")).text = "0"

    fast = ET.SubElement(document, _kml("Style"), id=f"{style.key}_fast")
    fast_line = ET.SubElement(fast, _kml("LineStyle"))
    ET.SubElement(fast_line, _kml("color")).text = _kml_color(
        style.color, style.color_alpha
    )
    ET.SubElement(fast_line, _kml("width")).text = str(style.width)
    ET.SubElement(fast_line, _gx("labelVisibility")).text = "0"

    highlight = ET.SubElement(document, _kml("Style"), id=f"{style.key}_highlight")
    highlight_line = ET.SubElement(highlight, _kml("LineStyle"))
    ET.SubElement(highlight_line, _kml("color")).text = _kml_color(
        style.color, style.color_alpha
    )
    ET.SubElement(highlight_line, _kml("width")).text = str(style.width + 2.0)
    ET.SubElement(highlight_line, _gx("outerColor")).text = "ffffffff"
    ET.SubElement(highlight_line, _gx("outerWidth")).text = "0.22"
    ET.SubElement(highlight_line, _gx("labelVisibility")).text = "1"

    style_map = ET.SubElement(document, _kml("StyleMap"), id=f"{style.key}_map")
    for key, suffix in (("normal", ""), ("highlight", "_highlight")):
        pair = ET.SubElement(style_map, _kml("Pair"))
        ET.SubElement(pair, _kml("key")).text = key
        ET.SubElement(pair, _kml("styleUrl")).text = f"#{style.key}{suffix}"


def _display_name(way: Way) -> str:
    return (
        way.tags.get("name")
        or way.tags.get("ref")
        or f"{way.tags.get('highway', 'way').replace('_', ' ').title()} · OSM {way.osm_id}"
    )


def _route_label(route: RouteMembership) -> str:
    return route.name or route.ref or f"OSM route {route.relation_id}"


def _description(way: Way, style: LineStyle) -> str:
    rows = [
        ("Map class", style.label),
        ("OSM way", f"https://www.openstreetmap.org/way/{way.osm_id}"),
    ]
    if way.routes:
        rows.append(("Hiking routes", ", ".join(_route_label(route) for route in way.routes)))
    rows.extend(sorted(way.tags.items()))
    body = "".join(
        "<tr><th style='text-align:left;padding-right:12px'>"
        f"{html.escape(str(key))}</th><td>{html.escape(str(value))}</td></tr>"
        for key, value in rows
    )
    return (
        "<div style='font-family:sans-serif'>"
        f"<h3>{html.escape(_display_name(way))}</h3>"
        f"<table>{body}</table>"
        "<p>Map data © OpenStreetMap contributors, available under ODbL.</p>"
        "</div>"
    )


def _add_extended_data(placemark: ET.Element, way: Way, style: LineStyle) -> None:
    extended = ET.SubElement(placemark, _kml("ExtendedData"))
    values = {
        "osm_id": str(way.osm_id),
        "osm_url": f"https://www.openstreetmap.org/way/{way.osm_id}",
        "map_class": style.label,
    }
    for key, value in way.tags.items():
        values[f"osm_tag:{key}"] = value
    for index, route in enumerate(way.routes, start=1):
        prefix = f"hiking_route:{index}"
        values[f"{prefix}:relation_id"] = str(route.relation_id)
        values[f"{prefix}:network"] = route.network
        values[f"{prefix}:name"] = route.name
        values[f"{prefix}:ref"] = route.ref
        values[f"{prefix}:osmc_symbol"] = route.osmc_symbol
        values[f"{prefix}:role"] = route.role
    for key, value in values.items():
        data = ET.SubElement(extended, _kml("Data"), name=key)
        ET.SubElement(data, _kml("value")).text = str(value)


def _append_line_geometries(
    parent: ET.Element,
    geometry: list[tuple[float, float]],
    draw_order: int,
    pattern: tuple[float, ...] | None = None,
) -> None:
    segments = (
        patterned_segments(geometry, pattern)
        if pattern
        else [geometry]
    )
    for segment in segments:
        if len(segment) < 2:
            continue
        line = ET.SubElement(parent, _kml("LineString"))
        ET.SubElement(line, _kml("tessellate")).text = "1"
        ET.SubElement(line, _kml("altitudeMode")).text = "clampToGround"
        ET.SubElement(line, _gx("drawOrder")).text = str(draw_order)
        ET.SubElement(line, _kml("coordinates")).text = " ".join(
            f"{lon:.7f},{lat:.7f},0" for lon, lat in segment
        )


def _add_geometry(
    placemark: ET.Element,
    geometry: list[tuple[float, float]],
    draw_order: int,
    pattern: tuple[float, ...] | None = None,
) -> None:
    segments = (
        patterned_segments(geometry, pattern)
        if pattern
        else [geometry]
    )
    parent = placemark
    if len(segments) > 1:
        parent = ET.SubElement(placemark, _kml("MultiGeometry"))
    for segment in segments:
        _append_line_geometries(parent, segment, draw_order)


def _add_group_casing(
    folder: ET.Element,
    items: list[tuple[Way, LineStyle]],
) -> None:
    if not items:
        return
    style = items[0][1]
    placemark = ET.SubElement(folder, _kml("Placemark"))
    ET.SubElement(placemark, _kml("name")).text = "Cartographic casing"
    ET.SubElement(placemark, _kml("styleUrl")).text = f"#{style.key}_casing"
    geometry_parent = ET.SubElement(placemark, _kml("MultiGeometry"))
    for way, _item_style in items:
        _append_line_geometries(
            geometry_parent,
            way.geometry,
            style.draw_order,
            dash_pattern(way),
        )


def _add_way_placemark(folder: ET.Element, way: Way, style: LineStyle) -> None:
    placemark = ET.SubElement(folder, _kml("Placemark"), id=f"osm-way-{way.osm_id}")
    ET.SubElement(placemark, _kml("name")).text = _display_name(way)
    ET.SubElement(placemark, _kml("styleUrl")).text = f"#{style.key}_map"
    ET.SubElement(placemark, _kml("description")).text = _description(way, style)
    _add_extended_data(placemark, way, style)
    _add_geometry(placemark, way.geometry, style.draw_order + 1, dash_pattern(way))


def _add_route_placemark(
    folder: ET.Element,
    way: Way,
    membership: RouteMembership,
) -> None:
    style = route_style(membership.network)
    placemark = ET.SubElement(
        folder,
        _kml("Placemark"),
        id=f"route-{membership.relation_id}-way-{way.osm_id}",
    )
    ET.SubElement(placemark, _kml("name")).text = _route_label(membership)
    ET.SubElement(placemark, _kml("styleUrl")).text = f"#{style.key}_map"
    description = (
        f"<b>{html.escape(_route_label(membership))}</b><br>"
        f"Network: {html.escape(membership.network or 'unspecified')}<br>"
        f"OSM relation: https://www.openstreetmap.org/relation/{membership.relation_id}"
    )
    ET.SubElement(placemark, _kml("description")).text = description
    _add_geometry(placemark, way.geometry, style.draw_order)


def _add_optimized_route_groups(folder: ET.Element, dataset: Dataset) -> None:
    grouped: dict[str, tuple[LineStyle, list[list[tuple[float, float]]]]] = {}
    for way in dataset.ways:
        for membership in way.routes:
            style = route_style(membership.network)
            if style.key not in grouped:
                grouped[style.key] = (style, [])
            grouped[style.key][1].append(simplify_geometry(way.geometry, 5.0))

    for style, geometries in grouped.values():
        placemark = ET.SubElement(folder, _kml("Placemark"))
        ET.SubElement(placemark, _kml("name")).text = f"{style.label} ({len(geometries):,})"
        ET.SubElement(placemark, _kml("styleUrl")).text = f"#{style.key}_fast"
        parent = ET.SubElement(placemark, _kml("MultiGeometry"))
        for geometry in geometries:
            _append_line_geometries(parent, geometry, style.draw_order)


def _add_optimized_way_group(
    folder: ET.Element,
    label: str,
    items: list[tuple[Way, LineStyle]],
) -> None:
    style = items[0][1]
    simplified = [simplify_geometry(way.geometry, 5.0) for way, _style in items]

    casing = ET.SubElement(folder, _kml("Placemark"))
    ET.SubElement(casing, _kml("name")).text = f"{label} casing"
    ET.SubElement(casing, _kml("styleUrl")).text = f"#{style.key}_casing"
    casing_geometry = ET.SubElement(casing, _kml("MultiGeometry"))
    for geometry in simplified:
        _append_line_geometries(casing_geometry, geometry, style.draw_order)

    lines = ET.SubElement(folder, _kml("Placemark"))
    ET.SubElement(lines, _kml("name")).text = f"{label} ({len(items):,})"
    ET.SubElement(lines, _kml("styleUrl")).text = f"#{style.key}_fast"
    ET.SubElement(lines, _kml("description")).text = (
        f"Optimized group containing {len(items):,} OSM ways. "
        "Choose the detailed export when individual clickable ways are required."
    )
    line_geometry = ET.SubElement(lines, _kml("MultiGeometry"))
    for geometry in simplified:
        _append_line_geometries(line_geometry, geometry, style.draw_order + 1)


def build_kml(
    dataset: Dataset,
    name: str = "Hiking Earth export",
    *,
    optimized: bool = False,
) -> bytes:
    root = ET.Element(_kml("kml"))
    document = ET.SubElement(root, _kml("Document"))
    ET.SubElement(document, _kml("name")).text = name
    ET.SubElement(document, _kml("open")).text = "1"
    description = (
        "Hiking overlay generated by Hiking Earth using an adapted Elevate 5.6 "
        "visual style by Tobias Kühn. "
        "Map data © OpenStreetMap contributors; available under the Open Database "
        "License (ODbL): https://www.openstreetmap.org/copyright. "
        "Elevate-derived styling is licensed CC BY-NC-SA 4.0: "
        "https://creativecommons.org/licenses/by-nc-sa/4.0/. "
        "Changes: Mapsforge road/path rules, colors, widths and dash patterns were "
        "translated and adapted for KML. This export is not endorsed by Tobias Kühn "
        "or OpenAndroMaps."
    )
    if optimized:
        description += (
            " This file uses the Google Earth optimized layout: ways are grouped by "
            "map style and geometry is simplified by up to 5 metres for faster navigation."
        )
    ET.SubElement(document, _kml("description")).text = description

    all_styles: dict[str, LineStyle] = {}
    for way in dataset.ways:
        style = style_for_way(way)
        all_styles[style.key] = style
    for style in ROUTE_STYLES.values():
        all_styles[style.key] = style
    for style in sorted(all_styles.values(), key=lambda item: item.key):
        _add_style(document, style)

    route_folder = ET.SubElement(document, _kml("Folder"))
    ET.SubElement(route_folder, _kml("name")).text = "Hiking route underlays"
    ET.SubElement(route_folder, _kml("visibility")).text = "1"
    if optimized:
        _add_optimized_route_groups(route_folder, dataset)
    else:
        for way in dataset.ways:
            for membership in way.routes:
                _add_route_placemark(route_folder, way, membership)

    grouped: dict[str, list[tuple[Way, LineStyle]]] = defaultdict(list)
    for way in dataset.ways:
        style = style_for_way(way)
        grouped[style.label].append((way, style))

    roads_folder = ET.SubElement(document, _kml("Folder"))
    ET.SubElement(roads_folder, _kml("name")).text = "Roads and paths"
    ET.SubElement(roads_folder, _kml("open")).text = "1"
    for label in sorted(grouped):
        category = ET.SubElement(roads_folder, _kml("Folder"))
        ET.SubElement(category, _kml("name")).text = f"{label} ({len(grouped[label]):,})"
        if optimized:
            _add_optimized_way_group(category, label, grouped[label])
        else:
            _add_group_casing(category, grouped[label])
            for way, style in grouped[label]:
                _add_way_placemark(category, way, style)

    license_folder = ET.SubElement(document, _kml("Folder"))
    ET.SubElement(license_folder, _kml("name")).text = "About & attribution"
    about = ET.SubElement(license_folder, _kml("Placemark"))
    ET.SubElement(about, _kml("name")).text = (
        "OpenStreetMap data + Elevate style attribution"
    )
    ET.SubElement(about, _kml("description")).text = (
        "<p>This overlay contains OpenStreetMap data.</p>"
        "<p>© OpenStreetMap contributors. Data is available under the Open Database "
        "License (ODbL): https://www.openstreetmap.org/copyright</p>"
        "<p>Uses and adapts Elevate 5.6 map theme by Tobias Kühn: "
        "https://www.openandromaps.org/en/legend/elevate-mountain-hike-theme</p>"
        "<p>Adapted styling is licensed CC BY-NC-SA 4.0: "
        "https://creativecommons.org/licenses/by-nc-sa/4.0/. Changes were made "
        "to translate Mapsforge rendering rules to KML.</p>"
        f"<p>Fetched {html.escape(dataset.fetched_at)} from "
        f"{html.escape(dataset.source_endpoint or 'an Overpass API endpoint')}.</p>"
    )
    point = ET.SubElement(about, _kml("Point"))
    ET.SubElement(point, _kml("coordinates")).text = (
        f"{dataset.bbox.west:.7f},{dataset.bbox.south:.7f},0"
    )

    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def dataset_json(dataset: Dataset) -> bytes:
    payload = {
        "generator": "Hiking Earth 0.1",
        "fetched_at": dataset.fetched_at,
        "source_endpoint": dataset.source_endpoint,
        "bbox": {
            "south": dataset.bbox.south,
            "west": dataset.bbox.west,
            "north": dataset.bbox.north,
            "east": dataset.bbox.east,
        },
        "ways": [
            {
                "type": "way",
                "id": way.osm_id,
                "tags": way.tags,
                "geometry": [
                    {"lon": lon, "lat": lat} for lon, lat in way.geometry
                ],
                "hiking_routes": [
                    {
                        "relation_id": route.relation_id,
                        "route": route.route,
                        "network": route.network,
                        "name": route.name,
                        "ref": route.ref,
                        "osmc_symbol": route.osmc_symbol,
                        "role": route.role,
                    }
                    for route in way.routes
                ],
            }
            for way in dataset.ways
        ],
    }
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


LICENSE_TEXT = """Hiking Earth export — attribution

Map data © OpenStreetMap contributors.
OpenStreetMap data is available under the Open Database License (ODbL):
https://www.openstreetmap.org/copyright

Uses and adapts Elevate 5.6 map theme by Tobias Kühn:
https://www.openandromaps.org/en/legend/elevate-mountain-hike-theme

Elevate-derived styling is licensed under Creative Commons
Attribution-NonCommercial-ShareAlike 4.0 International:
https://creativecommons.org/licenses/by-nc-sa/4.0/

Changes: Elevate's Mapsforge road/path classifications, colors, widths, route
hierarchy, and dash patterns were translated and adapted for KML/Google Earth.
Unsupported offsets, fill patterns, zoom-dependent styles, and compound symbols
are approximated or omitted. This project is not endorsed by Tobias Kühn or
OpenAndroMaps.
"""


def write_export(
    dataset: Dataset,
    output: str | Path,
    *,
    name: str = "Hiking Earth export",
    include_source_json: bool = True,
    optimized: bool = False,
) -> Path:
    output_path = Path(output).expanduser().resolve()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    kml_data = build_kml(dataset, name, optimized=optimized)
    if output_path.suffix.lower() == ".kml":
        output_path.write_bytes(kml_data)
        return output_path
    if output_path.suffix.lower() != ".kmz":
        output_path = output_path.with_suffix(".kmz")
    with zipfile.ZipFile(output_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("doc.kml", kml_data)
        archive.writestr("ATTRIBUTION.txt", LICENSE_TEXT)
        if include_source_json:
            archive.writestr("osm-data.json", dataset_json(dataset))
    return output_path
