from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
import math


@dataclass(frozen=True)
class BBox:
    """A WGS84 bounding box in Overpass order."""

    south: float
    west: float
    north: float
    east: float

    def __post_init__(self) -> None:
        if not (-90 <= self.south < self.north <= 90):
            raise ValueError("Latitude bounds must satisfy -90 <= south < north <= 90.")
        if not (-180 <= self.west < self.east <= 180):
            raise ValueError("Longitude bounds must satisfy -180 <= west < east <= 180.")

    @property
    def center_lat(self) -> float:
        return (self.south + self.north) / 2

    @property
    def area_km2(self) -> float:
        height = (self.north - self.south) * 111.32
        width = (self.east - self.west) * 111.32 * math.cos(math.radians(self.center_lat))
        return max(0.0, height * width)

    def overpass(self) -> str:
        return f"{self.south:.7f},{self.west:.7f},{self.north:.7f},{self.east:.7f}"

    def split(self, max_area_km2: float) -> list["BBox"]:
        """Split into a regular grid whose cells are approximately below max_area_km2."""
        if max_area_km2 <= 0:
            raise ValueError("Maximum tile area must be positive.")
        if self.area_km2 <= max_area_km2:
            return [self]

        ratio = max(1.0, self.area_km2 / max_area_km2)
        lon_km = (self.east - self.west) * 111.32 * math.cos(math.radians(self.center_lat))
        lat_km = (self.north - self.south) * 111.32
        aspect = max(0.01, lon_km / max(lat_km, 0.01))
        cols = max(1, math.ceil(math.sqrt(ratio * aspect)))
        rows = max(1, math.ceil(ratio / cols))

        while self.area_km2 / (rows * cols) > max_area_km2:
            if (lon_km / cols) >= (lat_km / rows):
                cols += 1
            else:
                rows += 1

        lat_step = (self.north - self.south) / rows
        lon_step = (self.east - self.west) / cols
        return [
            BBox(
                self.south + row * lat_step,
                self.west + col * lon_step,
                self.north if row == rows - 1 else self.south + (row + 1) * lat_step,
                self.east if col == cols - 1 else self.west + (col + 1) * lon_step,
            )
            for row in range(rows)
            for col in range(cols)
        ]


@dataclass(frozen=True)
class RouteMembership:
    relation_id: int
    route: str = "hiking"
    network: str = ""
    name: str = ""
    ref: str = ""
    osmc_symbol: str = ""
    role: str = ""

    @property
    def identity(self) -> tuple[int, str]:
        return self.relation_id, self.role


@dataclass
class Way:
    osm_id: int
    tags: dict[str, str]
    geometry: list[tuple[float, float]]
    routes: list[RouteMembership] = field(default_factory=list)

    def merge_routes(self, memberships: list[RouteMembership]) -> None:
        known = {route.identity for route in self.routes}
        for membership in memberships:
            if membership.identity not in known:
                self.routes.append(membership)
                known.add(membership.identity)


@dataclass
class Dataset:
    bbox: BBox
    ways: list[Way]
    fetched_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    )
    source_endpoint: str = ""

    @property
    def coordinate_count(self) -> int:
        return sum(len(way.geometry) for way in self.ways)
