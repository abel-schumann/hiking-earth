from __future__ import annotations

import argparse
import os
import sys

from .kml import write_export
from .model import BBox
from .osm import (
    DEFAULT_NOMINATIM_ENDPOINT,
    DEFAULT_OVERPASS_ENDPOINT,
    NominatimClient,
    OSMRequestError,
    OverpassClient,
)


def _contact(value: str | None) -> str:
    return value or os.environ.get("HIKING_EARTH_CONTACT", "")


def _bbox(values: list[str] | None) -> BBox | None:
    if not values:
        return None
    south, west, north, east = (float(item) for item in values)
    return BBox(south, west, north, east)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="hiking-earth",
        description="Export OSM roads and paths as an Elevate-adapted Google Earth overlay.",
    )
    subparsers = parser.add_subparsers(dest="command")

    export = subparsers.add_parser("export", help="Download an area and write KML/KMZ.")
    area = export.add_mutually_exclusive_group(required=True)
    area.add_argument(
        "--bbox",
        nargs=4,
        metavar=("SOUTH", "WEST", "NORTH", "EAST"),
        help="WGS84 bounding box.",
    )
    area.add_argument("--place", help="Place name; the first Nominatim result is used.")
    export.add_argument("--output", "-o", required=True, help="Output .kmz or .kml path.")
    export.add_argument("--name", default="Hiking Earth export", help="Google Earth folder name.")
    export.add_argument("--contact", help="Contact email sent to public OSM services.")
    export.add_argument("--overpass-endpoint", default=DEFAULT_OVERPASS_ENDPOINT)
    export.add_argument("--nominatim-endpoint", default=DEFAULT_NOMINATIM_ENDPOINT)
    export.add_argument("--max-tile-km2", type=float, default=400)
    export.add_argument("--no-routes", action="store_true", help="Skip hiking route relations.")
    export.add_argument(
        "--no-source-json",
        action="store_true",
        help="Do not include the compact raw OSM extract inside the KMZ.",
    )
    export.add_argument(
        "--optimized",
        action="store_true",
        help="Group and simplify linework for much faster Google Earth navigation.",
    )

    search = subparsers.add_parser("search", help="Look up a place and print bounding boxes.")
    search.add_argument("query")
    search.add_argument("--contact", help="Contact email sent to public OSM services.")
    search.add_argument("--nominatim-endpoint", default=DEFAULT_NOMINATIM_ENDPOINT)

    subparsers.add_parser("gui", help="Open the local browser interface.")
    return parser


def export_command(args: argparse.Namespace) -> int:
    contact = _contact(args.contact)
    bbox = _bbox(args.bbox)
    if args.place:
        print(f"Searching for {args.place!r}…")
        results = NominatimClient(contact, args.nominatim_endpoint).search(args.place)
        if not results:
            raise ValueError(f"No place found for {args.place!r}.")
        selected = results[0]
        bbox = selected["bbox"]
        print(f"Using: {selected['display_name']}")
    assert bbox is not None
    print(f"Area: {bbox.area_km2:,.1f} km²")
    client = OverpassClient(
        contact,
        args.overpass_endpoint,
        max_tile_km2=args.max_tile_km2,
    )
    dataset = client.fetch(
        bbox,
        include_routes=not args.no_routes,
        progress=print,
    )
    if not dataset.ways:
        raise ValueError("No OSM highway ways were found in the selected area.")
    output = write_export(
        dataset,
        args.output,
        name=args.name,
        include_source_json=not args.no_source_json,
        optimized=args.optimized,
    )
    print(
        f"Wrote {output} with {len(dataset.ways):,} ways and "
        f"{dataset.coordinate_count:,} coordinates."
    )
    return 0


def search_command(args: argparse.Namespace) -> int:
    results = NominatimClient(_contact(args.contact), args.nominatim_endpoint).search(args.query)
    if not results:
        print("No results.")
        return 1
    for index, result in enumerate(results, start=1):
        bbox: BBox = result["bbox"]
        print(
            f"{index}. {result['display_name']}\n"
            f"   bbox: {bbox.south:.7f} {bbox.west:.7f} "
            f"{bbox.north:.7f} {bbox.east:.7f} ({bbox.area_km2:,.1f} km²)"
        )
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command in (None, "gui"):
        from .webapp import launch_web_app

        launch_web_app()
        return 0
    try:
        if args.command == "export":
            return export_command(args)
        if args.command == "search":
            return search_command(args)
    except (ValueError, OSMRequestError, OSError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2
    parser.print_help()
    return 1
