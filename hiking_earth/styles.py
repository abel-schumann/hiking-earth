"""KML translations of the Elevate 5.6 hiking-theme way styles.

The palette, classifications, route hierarchy, and dash ratios in this module
are adapted from Elevate by Tobias Kühn:
https://www.openandromaps.org/en/legend/elevate-mountain-hike-theme

This module and the resulting visual styling are licensed under CC BY-NC-SA 4.0.
Changes from Elevate: Mapsforge rules are translated to the smaller KML styling
model; widths are scaled for Google Earth; unsupported offsets/patterns are
approximated; and dash lengths are expressed in metres.
"""

from __future__ import annotations

from dataclasses import dataclass

from .model import Way


@dataclass(frozen=True)
class LineStyle:
    key: str
    label: str
    color: str
    width: float
    outer_color: str
    outer_width: float
    draw_order: int
    labels: bool = False
    color_alpha: str = "ff"
    outer_alpha: str = "ff"


def is_paved(tags: dict[str, str]) -> bool:
    surface = tags.get("surface", "").lower()
    if surface:
        return surface in {
            "asphalt",
            "concrete",
            "concrete:lanes",
            "concrete:plates",
            "paved",
            "paving_stones",
            "sett",
            "cobblestone",
            "metal",
            "wood",
        }
    return tags.get("highway") in {"footway", "pedestrian", "steps", "cycleway"}


def style_for_way(way: Way) -> LineStyle:
    """Map OSM way tags to the closest practical Elevate Hiking line style."""
    tags = way.tags
    highway = tags.get("highway", "road")
    sac = tags.get("sac_scale", "")

    # Elevate 5.6: T1 #FFAA00, T2 #3052FF, T3 #FF0000, T4-T6 #000000.
    if highway in {"path", "footway"} and sac:
        if sac == "hiking":
            return LineStyle(
                "path_t1", "Hiking path · SAC T1", "#FFAA00", 3.0,
                "#FFFFFF", 0.22, 70, outer_alpha="80",
            )
        if sac == "mountain_hiking":
            return LineStyle(
                "path_t2", "Mountain path · SAC T2", "#3052FF", 3.0,
                "#FFFFFF", 0.22, 71, outer_alpha="80",
            )
        if sac == "demanding_mountain_hiking":
            return LineStyle(
                "path_t3", "Demanding path · SAC T3", "#FF0000", 3.0,
                "#FFFFFF", 0.22, 72, outer_alpha="80",
            )
        return LineStyle(
            "path_t4_6", "Alpine path · SAC T4–T6", "#000000", 3.0,
            "#FFFFFF", 0.28, 73, outer_alpha="a0",
        )

    # High-zoom Elevate road cores. KML cannot switch by zoom, so the
    # close-range hiking palette is preferred over Elevate's low-zoom cores.
    if highway == "motorway":
        return LineStyle(
            "motorway", "Motorway", "#FFFF88", 5.6, "#FF4D00", 0.22, 55, True
        )
    if highway in {"trunk", "trunk_link"}:
        return LineStyle(
            "trunk", "Trunk road", "#FF7700", 5.2, "#8F4A00", 0.22, 54, True
        )
    if highway in {"primary", "primary_link"}:
        return LineStyle(
            "primary", "Primary road", "#FF9500", 4.9, "#A76000", 0.22, 53, True
        )
    if highway in {"secondary", "secondary_link"}:
        return LineStyle(
            "secondary", "Secondary road", "#FFDF33", 4.5, "#A98D00", 0.22, 52, True
        )
    if highway in {"tertiary", "tertiary_link"}:
        return LineStyle(
            "tertiary", "Tertiary road", "#FFEC8B", 4.1, "#A79A5C", 0.23, 51, True
        )
    if highway == "living_street":
        return LineStyle(
            "living_street", "Living street", "#E0E0E0", 3.4,
            "#888888", 0.28, 50,
        )
    if highway in {"service", "busway"}:
        return LineStyle(
            "service", "Service road", "#FFFFFF", 2.8,
            "#AAAAAA", 0.28, 49,
        )
    if highway in {"residential", "unclassified", "road"}:
        return LineStyle(
            "minor_road", "Minor road", "#FFFFFF", 3.5,
            "#888888", 0.28, 50,
        )
    if highway == "pedestrian":
        return LineStyle(
            "pedestrian", "Pedestrian way", "#FFFFFF", 3.3,
            "#AAAAAA", 0.28, 50,
        )

    # Elevate track grades share a light core; character is carried by dashes.
    if highway == "track":
        grade = tags.get("tracktype", "")
        grade_styles = {
            "grade1": ("#FFFFFF", "#AAAAAA", "Track · paved/grade 1"),
            "grade2": ("#D9D0C7", "#B3ABA4", "Track · grade 2"),
            "grade3": ("#D9D0C7", "#B3ABA4", "Track · grade 3"),
            "grade4": ("#D9D0C7", "#B3ABA4", "Track · grade 4"),
            "grade5": ("#D9D0C7", "#B3ABA4", "Track · grade 5"),
        }
        color, outer, label = grade_styles.get(
            grade, ("#D9D0C7", "#B3ABA4", "Track · grade unknown")
        )
        return LineStyle(
            f"track_{grade or 'unknown'}", label, color, 3.0, outer, 0.26, 61
        )
    if highway == "cycleway":
        # Elevate uses a blue border and white/grey core for paved cycleways.
        return LineStyle(
            "cycleway", "Cycleway", "#FFFFFF", 2.6, "#3366FF", 0.3, 64
        )
    if highway == "bridleway":
        return LineStyle(
            "bridleway", "Bridleway", "#AB7846", 3.0,
            "#FFFFFF", 0.24, 63, outer_alpha="80",
        )
    if highway in {"steps", "ladder"}:
        return LineStyle(
            "steps", "Steps or ladder", "#DDDDDD", 3.0,
            "#888888", 0.25, 69,
        )
    if highway in {"path", "footway"}:
        if is_paved(tags):
            return LineStyle(
                "foot_paved", "Paved footway", "#888888", 3.0,
                "#FFFFFF", 0.28, 67, outer_alpha="90",
            )
        return LineStyle(
            "foot_unpaved", "Unpaved path", "#9C6800", 3.0,
            "#FFFFFF", 0.25, 68, outer_alpha="90",
        )
    if highway in {"construction", "proposed"}:
        return LineStyle(
            "planned", "Planned/construction", "#FFFFFF", 2.8,
            "#888888", 0.25, 45, color_alpha="e5", outer_alpha="60",
        )
    return LineStyle(
        "other", "Other highway", "#AAAAAA", 2.8, "#FFFFFF", 0.25, 48
    )


# Elevate 5.6 high-zoom hiking route overlay colors. Alpha values are retained
# from its #AARRGGBB Mapsforge definitions.
ROUTE_STYLES: dict[str, LineStyle] = {
    "iwn": LineStyle(
        "route_iwn", "International hiking route", "#2060FF", 4.4,
        "#FFFFFF", 0.15, 20, color_alpha="70", outer_alpha="30",
    ),
    "nwn": LineStyle(
        "route_nwn", "National hiking route", "#FF4080", 4.4,
        "#FFFFFF", 0.15, 21, color_alpha="90", outer_alpha="30",
    ),
    "rwn": LineStyle(
        "route_rwn", "Regional hiking route", "#00FF50", 4.4,
        "#FFFFFF", 0.15, 22, color_alpha="a0", outer_alpha="30",
    ),
    "lwn": LineStyle(
        "route_lwn", "Local hiking route", "#F0FF00", 4.4,
        "#FFFFFF", 0.15, 23, color_alpha="e0", outer_alpha="30",
    ),
    "default": LineStyle(
        "route_default", "Other hiking route", "#F0FF00", 4.4,
        "#FFFFFF", 0.15, 23, color_alpha="e0", outer_alpha="30",
    ),
}


def route_style(network: str) -> LineStyle:
    return ROUTE_STYLES.get(network.lower(), ROUTE_STYLES["default"])


def dash_pattern(way: Way) -> tuple[float, ...] | None:
    """Return an Elevate-derived on/off pattern in metres.

    Elevate's Mapsforge dash units are scaled to practical Google Earth metre
    lengths while retaining the original ratios and multi-dash character.
    """
    tags = way.tags
    highway = tags.get("highway", "")
    visibility = tags.get("trail_visibility", "")

    if highway in {"path", "footway"}:
        if visibility in {"excellent", "good"}:
            return 85.0, 5.0  # Elevate 17,1
        if visibility == "intermediate":
            return 45.0, 35.0  # Elevate 9,7
        if visibility in {"bad", "horrible", "no"}:
            return 20.0, 30.0  # Elevate 4,6
        if tags.get("sac_scale"):
            return 55.0, 10.0, 10.0, 10.0  # Elevate 11,2,2,2
        return 85.0, 5.0

    if highway == "track":
        grade = tags.get("tracktype", "")
        if grade in {"grade1", "grade2"}:
            return None
        if grade == "grade3":
            return 84.0, 20.0  # Elevate 21,5
        if grade == "grade4":
            return 84.0, 20.0, 32.0, 20.0  # Elevate 21,5,8,5
        if grade == "grade5":
            return 32.0, 20.0  # Elevate 8,5
        return 16.0, 4.0, 44.0, 4.0, 16.0, 20.0  # Elevate 4,1,11,1,4,5

    if highway == "bridleway":
        return 3.0, 30.0
    if highway in {"steps", "ladder"}:
        return 15.0, 15.0
    if highway in {"construction", "proposed"}:
        return 75.0, 10.0  # Elevate 15,2
    if highway == "cycleway" and not is_paved(tags):
        return 84.0, 18.0  # Elevate 28,6
    return None
