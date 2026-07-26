from __future__ import annotations

from collections.abc import Callable
import json
import platform
import time
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from .model import BBox, Dataset, RouteMembership, Way


DEFAULT_OVERPASS_ENDPOINT = "https://overpass-api.de/api/interpreter"
DEFAULT_NOMINATIM_ENDPOINT = "https://nominatim.openstreetmap.org/search"
MAX_RECOMMENDED_AREA_KM2 = 20_000

Progress = Callable[[str], None]


class OSMRequestError(RuntimeError):
    pass


def _user_agent(contact: str) -> str:
    contact = contact.strip()
    if "@" not in contact or any(char.isspace() for char in contact):
        raise ValueError(
            "A contact email is required so public OSM services can identify this client. "
            "Use --contact or HIKING_EARTH_CONTACT."
        )
    return f"HikingEarth/0.1 ({contact}; {platform.system()})"


def build_overpass_query(bbox: BBox, include_routes: bool = True) -> str:
    route_query = ""
    route_output = ""
    if include_routes:
        route_query = (
            'rel(bw.ways)["type"="route"]'
            '["route"~"^(hiking|foot|walking)$"]->.routes;\n'
        )
        route_output = ".routes out body;"
    return (
        "[out:json][timeout:180];\n"
        f'way["highway"]({bbox.overpass()})->.ways;\n'
        f"{route_query}"
        ".ways out body geom;\n"
        f"{route_output}"
    )


def parse_overpass(payload: dict[str, Any], bbox: BBox, endpoint: str = "") -> Dataset:
    ways: dict[int, Way] = {}
    route_elements: list[dict[str, Any]] = []

    for element in payload.get("elements", []):
        element_type = element.get("type")
        if element_type == "way":
            geometry = [
                (float(point["lon"]), float(point["lat"]))
                for point in element.get("geometry", [])
                if "lon" in point and "lat" in point
            ]
            if len(geometry) >= 2:
                ways[int(element["id"])] = Way(
                    osm_id=int(element["id"]),
                    tags={str(key): str(value) for key, value in element.get("tags", {}).items()},
                    geometry=geometry,
                )
        elif element_type == "relation":
            route_elements.append(element)

    memberships: dict[int, list[RouteMembership]] = {}
    for relation in route_elements:
        tags = relation.get("tags", {})
        membership_base = {
            "relation_id": int(relation["id"]),
            "route": str(tags.get("route", "hiking")),
            "network": str(tags.get("network", "")),
            "name": str(tags.get("name", "")),
            "ref": str(tags.get("ref", "")),
            "osmc_symbol": str(tags.get("osmc:symbol", "")),
        }
        for member in relation.get("members", []):
            if member.get("type") == "way" and int(member.get("ref", -1)) in ways:
                way_id = int(member["ref"])
                memberships.setdefault(way_id, []).append(
                    RouteMembership(**membership_base, role=str(member.get("role", "")))
                )

    for way_id, member_list in memberships.items():
        ways[way_id].merge_routes(member_list)

    return Dataset(
        bbox=bbox,
        ways=list(ways.values()),
        source_endpoint=endpoint,
    )


class OverpassClient:
    def __init__(
        self,
        contact: str,
        endpoint: str = DEFAULT_OVERPASS_ENDPOINT,
        *,
        max_tile_km2: float = 400,
        retries: int = 3,
        request_pause: float = 1.0,
    ) -> None:
        self.endpoint = endpoint
        self.user_agent = _user_agent(contact)
        self.max_tile_km2 = max_tile_km2
        self.retries = retries
        self.request_pause = request_pause

    def fetch(
        self,
        bbox: BBox,
        *,
        include_routes: bool = True,
        progress: Progress | None = None,
    ) -> Dataset:
        if bbox.area_km2 > MAX_RECOMMENDED_AREA_KM2:
            raise ValueError(
                f"The selected area is about {bbox.area_km2:,.0f} km². "
                f"Public Overpass is intended for bounded extracts; keep it below "
                f"{MAX_RECOMMENDED_AREA_KM2:,} km² or use a local/hosted Overpass endpoint."
            )

        notify = progress or (lambda _message: None)
        tiles = bbox.split(self.max_tile_km2)
        merged: dict[int, Way] = {}

        for index, tile in enumerate(tiles, start=1):
            notify(
                f"Downloading tile {index}/{len(tiles)} "
                f"({tile.area_km2:,.0f} km²)…"
            )
            payload = self._request(build_overpass_query(tile, include_routes))
            dataset = parse_overpass(payload, tile, self.endpoint)
            for way in dataset.ways:
                if way.osm_id in merged:
                    merged[way.osm_id].merge_routes(way.routes)
                else:
                    merged[way.osm_id] = way
            notify(f"Found {len(merged):,} unique roads and paths so far.")
            if index < len(tiles):
                time.sleep(self.request_pause)

        return Dataset(
            bbox=bbox,
            ways=sorted(merged.values(), key=lambda way: way.osm_id),
            source_endpoint=self.endpoint,
        )

    def _request(self, query: str) -> dict[str, Any]:
        body = urlencode({"data": query}).encode("utf-8")
        request = Request(
            self.endpoint,
            data=body,
            headers={
                "User-Agent": self.user_agent,
                "Accept": "application/json",
                "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
            },
            method="POST",
        )
        last_error: Exception | None = None
        for attempt in range(self.retries):
            try:
                with urlopen(request, timeout=210) as response:
                    return json.load(response)
            except HTTPError as exc:
                last_error = exc
                if exc.code not in (429, 502, 503, 504) or attempt == self.retries - 1:
                    detail = exc.read(500).decode("utf-8", errors="replace")
                    raise OSMRequestError(
                        f"Overpass returned HTTP {exc.code}: {detail or exc.reason}"
                    ) from exc
            except (URLError, TimeoutError, json.JSONDecodeError) as exc:
                last_error = exc
                if attempt == self.retries - 1:
                    break
            time.sleep(2 ** attempt * 2)
        raise OSMRequestError(f"Could not reach Overpass after {self.retries} attempts: {last_error}")


class NominatimClient:
    def __init__(
        self,
        contact: str,
        endpoint: str = DEFAULT_NOMINATIM_ENDPOINT,
    ) -> None:
        self.endpoint = endpoint
        self.contact = contact.strip()
        self.user_agent = _user_agent(contact)

    def search(self, query: str, limit: int = 5) -> list[dict[str, Any]]:
        query = query.strip()
        if not query:
            raise ValueError("Enter a place name.")
        params = urlencode(
            {
                "q": query,
                "format": "jsonv2",
                "addressdetails": 1,
                "limit": max(1, min(limit, 10)),
                "email": self.contact,
            }
        )
        request = Request(
            f"{self.endpoint}?{params}",
            headers={"User-Agent": self.user_agent, "Accept": "application/json"},
        )
        try:
            with urlopen(request, timeout=30) as response:
                results = json.load(response)
        except (HTTPError, URLError, TimeoutError, json.JSONDecodeError) as exc:
            raise OSMRequestError(f"Place search failed: {exc}") from exc

        parsed: list[dict[str, Any]] = []
        for result in results:
            raw_bbox = result.get("boundingbox", [])
            if len(raw_bbox) != 4:
                continue
            try:
                bbox = BBox(
                    south=float(raw_bbox[0]),
                    north=float(raw_bbox[1]),
                    west=float(raw_bbox[2]),
                    east=float(raw_bbox[3]),
                )
            except ValueError:
                continue
            parsed.append(
                {
                    "display_name": str(result.get("display_name", query)),
                    "type": str(result.get("type", "")),
                    "bbox": bbox,
                }
            )
        return parsed
