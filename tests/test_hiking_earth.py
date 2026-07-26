from __future__ import annotations

import json
from pathlib import Path
import tempfile
import threading
import unittest
from urllib.request import urlopen
import xml.etree.ElementTree as ET
import zipfile

from hiking_earth.kml import (
    build_kml,
    dashed_segments,
    patterned_segments,
    simplify_geometry,
    write_export,
)
from hiking_earth.model import BBox, Dataset, Way
from hiking_earth.osm import build_overpass_query, parse_overpass
from hiking_earth.styles import dash_pattern, route_style, style_for_way
from hiking_earth.webapp import APP_HTML, create_server


FIXTURE = Path(__file__).parent / "fixtures" / "overpass_sample.json"


class BBoxTests(unittest.TestCase):
    def test_area_and_split(self) -> None:
        bbox = BBox(45.0, 6.0, 45.2, 6.3)
        self.assertGreater(bbox.area_km2, 400)
        tiles = bbox.split(200)
        self.assertGreater(len(tiles), 1)
        self.assertTrue(all(tile.area_km2 <= 200.1 for tile in tiles))

    def test_invalid_order(self) -> None:
        with self.assertRaises(ValueError):
            BBox(46, 6, 45, 7)


class OSMTests(unittest.TestCase):
    def setUp(self) -> None:
        self.bbox = BBox(44.99, 5.99, 45.01, 6.01)
        self.payload = json.loads(FIXTURE.read_text(encoding="utf-8"))
        self.dataset = parse_overpass(self.payload, self.bbox, "fixture")

    def test_query_requests_all_highway_ways_and_routes(self) -> None:
        query = build_overpass_query(self.bbox)
        self.assertIn('way["highway"]', query)
        self.assertIn("hiking|foot|walking", query)
        self.assertIn("out body geom", query)

    def test_parse_preserves_tags_and_route_membership(self) -> None:
        self.assertEqual(len(self.dataset.ways), 2)
        path = next(way for way in self.dataset.ways if way.osm_id == 101)
        self.assertEqual(path.tags["sac_scale"], "demanding_mountain_hiking")
        self.assertEqual(path.routes[0].network, "rwn")
        self.assertEqual(path.routes[0].osmc_symbol, "red:white:red_bar")

    def test_style_maps_sac_scale(self) -> None:
        path = next(way for way in self.dataset.ways if way.osm_id == 101)
        style = style_for_way(path)
        self.assertEqual(style.key, "path_t3")
        self.assertEqual(style.color, "#FF0000")

    def test_style_uses_elevate_palette_and_patterns(self) -> None:
        t1 = style_for_way(
            Way(1, {"highway": "path", "sac_scale": "hiking"}, [(6, 45), (6.1, 45)])
        )
        t2 = style_for_way(
            Way(
                2,
                {"highway": "path", "sac_scale": "mountain_hiking"},
                [(6, 45), (6.1, 45)],
            )
        )
        unpaved = style_for_way(
            Way(3, {"highway": "path"}, [(6, 45), (6.1, 45)])
        )
        grade4 = Way(
            4,
            {"highway": "track", "tracktype": "grade4"},
            [(6, 45), (6.1, 45)],
        )
        self.assertEqual(t1.color, "#FFAA00")
        self.assertEqual(t2.color, "#3052FF")
        self.assertEqual(unpaved.color, "#9C6800")
        self.assertEqual(style_for_way(grade4).color, "#D9D0C7")
        self.assertEqual(dash_pattern(grade4), (84.0, 20.0, 32.0, 20.0))
        self.assertEqual(route_style("iwn").color, "#2060FF")
        self.assertEqual(route_style("iwn").color_alpha, "70")


class KMLTests(unittest.TestCase):
    def setUp(self) -> None:
        bbox = BBox(44.99, 5.99, 45.01, 6.01)
        payload = json.loads(FIXTURE.read_text(encoding="utf-8"))
        self.dataset = parse_overpass(payload, bbox, "fixture")

    def test_dashing_returns_multiple_segments(self) -> None:
        segments = dashed_segments([(6.0, 45.0), (6.01, 45.0)], 40, 40)
        self.assertGreater(len(segments), 2)
        self.assertTrue(all(len(segment) >= 2 for segment in segments))

    def test_multi_dash_pattern_returns_multiple_segments(self) -> None:
        segments = patterned_segments(
            [(6.0, 45.0), (6.02, 45.0)],
            (55.0, 10.0, 10.0, 10.0),
        )
        self.assertGreater(len(segments), 10)
        self.assertTrue(all(len(segment) >= 2 for segment in segments))

    def test_geometry_simplification_preserves_endpoints(self) -> None:
        geometry = [
            (6.0000, 45.0000),
            (6.0001, 45.00001),
            (6.0002, 45.0000),
            (6.0003, 45.00001),
            (6.0004, 45.0000),
        ]
        simplified = simplify_geometry(geometry, 3.0)
        self.assertEqual(simplified[0], geometry[0])
        self.assertEqual(simplified[-1], geometry[-1])
        self.assertLess(len(simplified), len(geometry))

    def test_kml_is_valid_and_contains_metadata(self) -> None:
        kml = build_kml(self.dataset, "Test Trip")
        root = ET.fromstring(kml)
        self.assertTrue(root.tag.endswith("kml"))
        text = kml.decode("utf-8")
        self.assertIn("OpenStreetMap contributors", text)
        self.assertIn("osm_tag:sac_scale", text)
        self.assertIn("Tour du Test", text)
        self.assertIn("path_t3_map", text)
        self.assertIn("path_t3_casing", text)
        self.assertIn("Cartographic casing", text)
        self.assertIn("Elevate 5.6", text)
        self.assertIn("Tobias Kühn", text)
        self.assertIn("CC BY-NC-SA 4.0", text)

    def test_kmz_contains_kml_attribution_and_source(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            output = write_export(self.dataset, Path(directory) / "test.kmz")
            with zipfile.ZipFile(output) as archive:
                self.assertEqual(
                    set(archive.namelist()),
                    {"doc.kml", "ATTRIBUTION.txt", "osm-data.json"},
                )
                ET.fromstring(archive.read("doc.kml"))
                source = json.loads(archive.read("osm-data.json"))
                self.assertEqual(len(source["ways"]), 2)
                attribution = archive.read("ATTRIBUTION.txt").decode("utf-8")
                self.assertIn("Tobias Kühn", attribution)
                self.assertIn("Attribution-NonCommercial-ShareAlike", attribution)

    def test_optimized_kml_has_far_fewer_features_and_keeps_source_data(self) -> None:
        ways = [
            Way(
                osm_id=10_000 + index,
                tags={
                    "highway": "path",
                    "sac_scale": "mountain_hiking",
                    "trail_visibility": "bad",
                    "name": f"Path {index}",
                },
                geometry=[
                    (6.0 + index * 0.00001 + step * 0.0001, 45.0 + (step % 2) * 0.00001)
                    for step in range(12)
                ],
            )
            for index in range(80)
        ]
        dataset = Dataset(self.dataset.bbox, ways, source_endpoint="fixture")
        detailed = build_kml(dataset, "Detailed")
        optimized = build_kml(dataset, "Fast", optimized=True)
        kml_ns = {"k": "http://www.opengis.net/kml/2.2"}
        detailed_count = len(ET.fromstring(detailed).findall(".//k:Placemark", kml_ns))
        optimized_count = len(ET.fromstring(optimized).findall(".//k:Placemark", kml_ns))
        self.assertLess(optimized_count, detailed_count / 10)
        self.assertLess(len(optimized), len(detailed) / 4)

        with tempfile.TemporaryDirectory() as directory:
            output = write_export(
                dataset,
                Path(directory) / "fast.kmz",
                optimized=True,
                include_source_json=True,
            )
            with zipfile.ZipFile(output) as archive:
                source = json.loads(archive.read("osm-data.json"))
                self.assertEqual(len(source["ways"]), 80)


class WebAppTests(unittest.TestCase):
    def test_local_app_serves_interface_and_health(self) -> None:
        server = create_server()
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            host, port = server.server_address
            with urlopen(f"http://{host}:{port}/", timeout=5) as response:
                page = response.read().decode("utf-8")
            with urlopen(f"http://{host}:{port}/api/health", timeout=5) as response:
                health = json.load(response)
            self.assertIn("Hiking Earth", page)
            self.assertIn("Create and download KMZ", page)
            self.assertIn('id="map"', page)
            self.assertIn("Draw rectangle", page)
            self.assertIn("leaflet@1.9.4", page)
            self.assertIn('id="performance"', page)
            self.assertIn("Elevate 5.6 by Tobias Kühn", page)
            self.assertIn("CC BY-NC-SA 4.0", page)
            self.assertEqual(health, {"status": "ok"})
            self.assertIn("Stop local app", APP_HTML)
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=5)


if __name__ == "__main__":
    unittest.main()
