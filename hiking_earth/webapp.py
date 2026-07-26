from __future__ import annotations

import json
from pathlib import Path
import re
import tempfile
import threading
from typing import Any
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse
import webbrowser

from .kml import write_export
from .model import BBox
from .osm import NominatimClient, OverpassClient


APP_HTML = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width,initial-scale=1">
  <title>Hiking Earth</title>
  <link rel="stylesheet"
        href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css"
        integrity="sha256-p4NxAoJBhIIN+hmNHrzRCf9tD/miZyoHS5obTRR9BMY="
        crossorigin="">
  <style>
    :root {
      color-scheme: light;
      --ink: #263229;
      --muted: #67736a;
      --paper: #fbfaf4;
      --panel: #ffffff;
      --line: #d9ded7;
      --forest: #2f6847;
      --forest-dark: #245139;
      --trail: #b86e38;
      --error: #a93636;
    }
    * { box-sizing: border-box; }
    body {
      margin: 0;
      color: var(--ink);
      background:
        radial-gradient(circle at 8% 0%, #e5eee1 0, transparent 28rem),
        linear-gradient(160deg, #f5f3e8, var(--paper));
      font: 15px/1.5 "Segoe UI", system-ui, sans-serif;
      min-height: 100vh;
    }
    main { width: min(900px, calc(100% - 32px)); margin: 42px auto; }
    header { margin-bottom: 24px; }
    .eyebrow {
      color: var(--trail);
      font-size: 12px;
      font-weight: 800;
      letter-spacing: .14em;
      text-transform: uppercase;
    }
    h1 { margin: 4px 0 6px; font: 700 42px/1.1 Georgia, serif; }
    header p { color: var(--muted); max-width: 700px; margin: 0; }
    .card {
      background: color-mix(in srgb, var(--panel) 95%, transparent);
      border: 1px solid var(--line);
      border-radius: 16px;
      box-shadow: 0 10px 32px rgba(35, 55, 41, .08);
      margin: 14px 0;
      padding: 22px;
    }
    h2 { font-size: 17px; margin: 0 0 16px; }
    .row { display: grid; grid-template-columns: 1fr auto; gap: 10px; }
    .grid { display: grid; grid-template-columns: repeat(4, 1fr); gap: 12px; }
    .settings { display: grid; grid-template-columns: 1fr 1fr; gap: 14px; }
    .map-toolbar {
      align-items: center;
      display: flex;
      flex-wrap: wrap;
      gap: 9px;
      justify-content: space-between;
      margin-bottom: 10px;
    }
    .map-buttons { display: flex; gap: 8px; }
    .secondary {
      background: #edf2ec;
      border: 1px solid #cad5cb;
      color: var(--forest-dark);
    }
    .secondary:hover { background: #e1ebe2; }
    #map {
      background: #e8ece6;
      border: 1px solid #c7d0c8;
      border-radius: 11px;
      height: 430px;
      margin-bottom: 16px;
      overflow: hidden;
      z-index: 0;
    }
    #map.draw-mode { cursor: crosshair; }
    #area-summary { color: var(--muted); font-size: 13px; }
    label { color: var(--muted); display: block; font-size: 12px; font-weight: 700; }
    input, select {
      background: #fff;
      border: 1px solid #c9d0c9;
      border-radius: 8px;
      color: var(--ink);
      font: inherit;
      margin-top: 5px;
      min-height: 42px;
      padding: 8px 10px;
      width: 100%;
    }
    input:focus, select:focus { border-color: var(--forest); outline: 3px solid #dceadf; }
    button {
      align-self: end;
      background: var(--forest);
      border: 0;
      border-radius: 9px;
      color: white;
      cursor: pointer;
      font: 700 14px "Segoe UI", sans-serif;
      min-height: 42px;
      padding: 9px 18px;
    }
    button:hover { background: var(--forest-dark); }
    button:disabled { cursor: wait; opacity: .6; }
    .checks { display: flex; flex-wrap: wrap; gap: 18px; margin-top: 16px; }
    .checks label { color: var(--ink); font-size: 14px; font-weight: 500; }
    .checks input { min-height: 0; margin: 0 7px 0 0; width: auto; }
    .actions { align-items: center; display: flex; gap: 16px; justify-content: space-between; }
    #export { background: var(--trail); min-width: 170px; }
    #status { color: var(--muted); margin: 0; }
    #status.error { color: var(--error); font-weight: 600; }
    .busy::before {
      animation: spin .8s linear infinite;
      border: 3px solid #d6ddd6;
      border-top-color: var(--forest);
      border-radius: 50%;
      content: "";
      display: inline-block;
      height: 17px;
      margin-right: 8px;
      vertical-align: -3px;
      width: 17px;
    }
    .note { color: var(--muted); font-size: 12px; margin: 8px 0 0; }
    footer { color: var(--muted); font-size: 12px; margin: 22px 2px; }
    @keyframes spin { to { transform: rotate(360deg); } }
    @media (max-width: 700px) {
      main { margin-top: 24px; }
      .grid, .settings { grid-template-columns: 1fr 1fr; }
      .row { grid-template-columns: 1fr; }
      .actions { align-items: stretch; flex-direction: column; }
      #export { width: 100%; }
    }
  </style>
</head>
<body>
<main>
  <header>
    <div class="eyebrow">OpenStreetMap → Google Earth</div>
    <h1>Hiking Earth</h1>
    <p>Create an Elevate-derived road and trail overlay for a trip-sized area. Complete OSM source data can be retained inside the KMZ.</p>
  </header>

  <section class="card">
    <h2>1 · Choose an area</h2>
    <div class="map-toolbar">
      <span id="area-summary">Move and zoom the map, then draw an export rectangle.</span>
      <div class="map-buttons">
        <button id="draw" class="secondary" type="button">Draw rectangle</button>
        <button id="fit-selection" class="secondary" type="button">Show selection</button>
      </div>
    </div>
    <div id="map" role="application" aria-label="Map for choosing the export bounding box"></div>
    <div class="row">
      <label>Place
        <input id="place" placeholder="e.g. Vanoise National Park, France">
      </label>
      <button id="search" type="button">Search area</button>
    </div>
    <label id="result-wrap" hidden style="margin-top:12px">Search result
      <select id="results"></select>
    </label>
    <div class="grid" style="margin-top:16px">
      <label>South<input id="south" type="number" step="any"></label>
      <label>West<input id="west" type="number" step="any"></label>
      <label>North<input id="north" type="number" step="any"></label>
      <label>East<input id="east" type="number" step="any"></label>
    </div>
  </section>

  <section class="card">
    <h2>2 · Export settings</h2>
    <div class="settings">
      <label>Map name<input id="name" value="My hiking trip"></label>
      <label>Contact email<input id="contact" type="email" placeholder="you@example.com"></label>
      <label>Google Earth detail
        <select id="performance">
          <option value="fast" selected>Fast navigation (recommended)</option>
          <option value="detailed">Detailed clickable ways (slower)</option>
        </select>
      </label>
    </div>
    <p class="note">Required by public OSM services for request identification. Hiking Earth does not store it.</p>
    <p class="note"><strong>Fast navigation</strong> groups ways by map style and simplifies geometry by up to 5 m. Keep source data enabled to retain every original tag and coordinate inside the KMZ.</p>
    <div class="checks">
      <label><input id="routes" type="checkbox" checked>Hiking route underlays</label>
      <label><input id="source" type="checkbox" checked>Embed compact source data</label>
    </div>
  </section>

  <section class="card actions">
    <p id="status">Ready. Search for a place or enter coordinates directly.</p>
    <button id="export" type="button">Create and download KMZ</button>
  </section>

  <footer>
    Map data © OpenStreetMap contributors, available under ODbL.
    Style adapted from <a href="https://www.openandromaps.org/en/legend/elevate-mountain-hike-theme" target="_blank" rel="noopener">Elevate 5.6 by Tobias Kühn</a>,
    licensed <a href="https://creativecommons.org/licenses/by-nc-sa/4.0/" target="_blank" rel="noopener">CC BY-NC-SA 4.0</a>.
    Public Overpass is intended for bounded, occasional extracts—not whole countries.
    <button id="stop" type="button" style="background:transparent;color:var(--muted);min-height:0;padding:0 0 0 8px;text-decoration:underline">Stop local app</button>
  </footer>
</main>
<script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"
        integrity="sha256-20nQCchB9co0qIjJZRGuk2/Z9VM+kNiyxNV1lvTlZBo="
        crossorigin=""></script>
<script>
  const $ = id => document.getElementById(id);
  let found = [];
  let map;
  let selection;
  let firstCorner;
  let drawing = false;

  function areaKm2(south, west, north, east) {
    const height = (north - south) * 111.32;
    const width = (east - west) * 111.32 * Math.cos(((south + north) / 2) * Math.PI / 180);
    return Math.max(0, height * width);
  }

  function setSelection(bounds, fit=false) {
    const south = bounds.getSouth();
    const west = bounds.getWest();
    const north = bounds.getNorth();
    const east = bounds.getEast();
    for (const [key, value] of Object.entries({south, west, north, east})) {
      $(key).value = value.toFixed(7);
    }
    const finalStyle = {
      color: "#b86e38", weight: 3, dashArray: null, fillColor: "#d89a64", fillOpacity: .14
    };
    if (selection) {
      selection.setBounds(bounds);
      selection.setStyle(finalStyle);
    } else selection = L.rectangle(bounds, finalStyle).addTo(map);
    if (fit) map.fitBounds(bounds.pad(.12));
    const size = areaKm2(south, west, north, east);
    const formatted = size.toLocaleString(undefined, {maximumFractionDigits: 1});
    if (size > 20000) {
      $("area-summary").textContent = `Selected ${formatted} km² · too large`;
      status(`This rectangle is approximately ${formatted} km². Zoom in and select less than 20,000 km².`, false, true);
    } else {
      $("area-summary").textContent = `Selected ${formatted} km²`;
      status(`Bounding box selected: approximately ${formatted} km².`);
    }
  }

  function boundsFromInputs() {
    const values = Object.fromEntries(["south", "west", "north", "east"].map(key => [key, Number($(key).value)]));
    if (!Object.values(values).every(Number.isFinite) || values.south >= values.north || values.west >= values.east) return null;
    return L.latLngBounds([values.south, values.west], [values.north, values.east]);
  }

  function stopDrawing() {
    drawing = false;
    firstCorner = null;
    $("draw").textContent = "Draw rectangle";
    $("map").classList.remove("draw-mode");
    map.dragging.enable();
  }

  function initializeMap() {
    if (!window.L) {
      status("The map library could not load. Check your internet connection; coordinates can still be entered manually.", false, true);
      return;
    }
    map = L.map("map", {boxZoom: false}).setView([46.2, 7.2], 7);
    L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
      maxZoom: 19,
      attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap contributors</a>'
    }).addTo(map);
    map.on("click", event => {
      if (!drawing) return;
      if (!firstCorner) {
        firstCorner = event.latlng;
        $("draw").textContent = "Click opposite corner…";
        status("Now click the opposite corner of the export rectangle.");
        return;
      }
      setSelection(L.latLngBounds(firstCorner, event.latlng));
      stopDrawing();
    });
    map.on("mousemove", event => {
      if (!drawing || !firstCorner) return;
      const preview = L.latLngBounds(firstCorner, event.latlng);
      if (selection) {
        selection.setBounds(preview);
        selection.setStyle({
          color: "#b86e38", weight: 3, dashArray: "7 5", fillColor: "#d89a64", fillOpacity: .1
        });
      }
      else selection = L.rectangle(preview, {
        color: "#b86e38", weight: 3, dashArray: "7 5", fillOpacity: .1
      }).addTo(map);
    });
  }

  function status(message, busy=false, error=false) {
    $("status").textContent = message;
    $("status").className = `${busy ? "busy" : ""} ${error ? "error" : ""}`;
    $("search").disabled = busy;
    $("export").disabled = busy;
  }

  async function api(path, body) {
    const response = await fetch(path, {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify(body)
    });
    if (!response.ok) {
      let message = `Request failed (${response.status})`;
      try { message = (await response.json()).error || message; } catch (_) {}
      throw new Error(message);
    }
    return response;
  }

  function selectResult() {
    const item = found[$("results").selectedIndex];
    if (!item) return;
    if (map) {
      setSelection(
        L.latLngBounds([item.bbox.south, item.bbox.west], [item.bbox.north, item.bbox.east]),
        true
      );
    } else {
      for (const key of ["south", "west", "north", "east"]) $(key).value = item.bbox[key];
      status(`Selected approximately ${item.area_km2.toLocaleString(undefined, {maximumFractionDigits: 1})} km².`);
    }
  }

  $("draw").addEventListener("click", () => {
    if (!map) return status("The map is not available; enter coordinates manually.", false, true);
    if (drawing) return stopDrawing();
    drawing = true;
    firstCorner = null;
    $("draw").textContent = "Click first corner…";
    $("map").classList.add("draw-mode");
    map.dragging.disable();
    status("Click the first corner of the export rectangle on the map.");
  });
  $("fit-selection").addEventListener("click", () => {
    const bounds = boundsFromInputs();
    if (!map || !bounds) return status("Enter or draw a valid bounding box first.", false, true);
    setSelection(bounds, true);
  });
  for (const key of ["south", "west", "north", "east"]) {
    $(key).addEventListener("change", () => {
      const bounds = boundsFromInputs();
      if (map && bounds) setSelection(bounds);
    });
  }

  $("search").addEventListener("click", async () => {
    try {
      status("Searching OpenStreetMap places…", true);
      const response = await api("/api/search", {
        query: $("place").value,
        contact: $("contact").value
      });
      found = await response.json();
      if (!found.length) throw new Error("No matching places found.");
      $("results").replaceChildren(...found.map(item => {
        const option = document.createElement("option");
        option.textContent = item.display_name;
        return option;
      }));
      $("result-wrap").hidden = false;
      selectResult();
    } catch (error) { status(error.message, false, true); }
  });
  $("results").addEventListener("change", selectResult);

  $("export").addEventListener("click", async () => {
    try {
      status("Downloading OSM roads and paths, then building the KMZ. This can take a few minutes…", true);
      const response = await api("/api/export", {
        bbox: Object.fromEntries(["south", "west", "north", "east"].map(key => [key, Number($(key).value)])),
        contact: $("contact").value,
        name: $("name").value,
        optimized: $("performance").value === "fast",
        include_routes: $("routes").checked,
        include_source: $("source").checked
      });
      const blob = await response.blob();
      const disposition = response.headers.get("Content-Disposition") || "";
      const match = disposition.match(/filename="([^"]+)"/);
      const filename = match ? match[1] : "hiking-earth-export.kmz";
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url; link.download = filename; link.click();
      setTimeout(() => URL.revokeObjectURL(url), 5000);
      status("KMZ created. Check your browser downloads, then open it in Google Earth.");
    } catch (error) { status(error.message, false, true); }
  });

  $("stop").addEventListener("click", async () => {
    status("Stopping Hiking Earth…", true);
    await fetch("/api/shutdown", {method: "POST", body: ""});
    document.body.innerHTML = "<main><section class='card'><h2>Hiking Earth has stopped.</h2><p>You can close this tab.</p></section></main>";
  });
  initializeMap();
</script>
</body>
</html>
"""


def _read_json(handler: BaseHTTPRequestHandler) -> dict[str, Any]:
    try:
        length = int(handler.headers.get("Content-Length", "0"))
        if length <= 0 or length > 1_000_000:
            raise ValueError("Invalid request size.")
        return json.loads(handler.rfile.read(length))
    except (ValueError, json.JSONDecodeError) as exc:
        raise ValueError("The app sent an invalid request.") from exc


def _safe_filename(name: str) -> str:
    value = re.sub(r"[^A-Za-z0-9._ -]+", "", name).strip(" .")
    return f"{value or 'hiking-earth-export'}.kmz"


class HikingEarthHandler(BaseHTTPRequestHandler):
    server_version = "HikingEarth/0.1"

    def log_message(self, format: str, *args: object) -> None:
        # Keep the launcher quiet except for explicit startup/errors.
        return

    def _headers(self, status: int, content_type: str, length: int) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(length))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()

    def _json(self, status: int, payload: Any) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self._headers(status, "application/json; charset=utf-8", len(body))
        self.wfile.write(body)

    def do_GET(self) -> None:
        path = urlparse(self.path).path
        if path == "/":
            body = APP_HTML.encode("utf-8")
            self._headers(200, "text/html; charset=utf-8", len(body))
            self.wfile.write(body)
        elif path == "/api/health":
            self._json(200, {"status": "ok"})
        else:
            self._json(404, {"error": "Not found."})

    def do_POST(self) -> None:
        path = urlparse(self.path).path
        try:
            if path == "/api/search":
                self._search()
            elif path == "/api/export":
                self._export()
            elif path == "/api/shutdown":
                self._json(200, {"status": "closing"})
                threading.Thread(target=self.server.shutdown, daemon=True).start()
            else:
                self._json(404, {"error": "Not found."})
        except Exception as exc:
            self._json(400, {"error": str(exc)})

    def _search(self) -> None:
        request = _read_json(self)
        results = NominatimClient(str(request.get("contact", ""))).search(
            str(request.get("query", ""))
        )
        response = [
            {
                "display_name": result["display_name"],
                "type": result["type"],
                "area_km2": result["bbox"].area_km2,
                "bbox": {
                    "south": result["bbox"].south,
                    "west": result["bbox"].west,
                    "north": result["bbox"].north,
                    "east": result["bbox"].east,
                },
            }
            for result in results
        ]
        self._json(200, response)

    def _export(self) -> None:
        request = _read_json(self)
        raw_bbox = request.get("bbox", {})
        bbox = BBox(
            south=float(raw_bbox["south"]),
            west=float(raw_bbox["west"]),
            north=float(raw_bbox["north"]),
            east=float(raw_bbox["east"]),
        )
        name = str(request.get("name", "")).strip() or "Hiking Earth export"
        dataset = OverpassClient(str(request.get("contact", ""))).fetch(
            bbox,
            include_routes=bool(request.get("include_routes", True)),
        )
        if not dataset.ways:
            raise ValueError("No OSM roads or paths were found in this area.")

        with tempfile.TemporaryDirectory(prefix="hiking-earth-") as directory:
            output = write_export(
                dataset,
                Path(directory) / "export.kmz",
                name=name,
                include_source_json=bool(request.get("include_source", True)),
                optimized=bool(request.get("optimized", True)),
            )
            body = output.read_bytes()

        filename = _safe_filename(name)
        self.send_response(200)
        self.send_header("Content-Type", "application/vnd.google-earth.kmz")
        self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Hiking-Earth-Ways", str(len(dataset.ways)))
        self.end_headers()
        self.wfile.write(body)


def create_server() -> ThreadingHTTPServer:
    return ThreadingHTTPServer(("127.0.0.1", 0), HikingEarthHandler)


def launch_web_app() -> None:
    server = create_server()
    host, port = server.server_address
    url = f"http://{host}:{port}/"
    print(f"Hiking Earth is running at {url}")
    print("Keep this window open while using the app.")
    opened = webbrowser.open(url, new=1)
    if not opened:
        print(f"Your browser did not open automatically. Open this address: {url}")
    try:
        server.serve_forever(poll_interval=0.2)
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
