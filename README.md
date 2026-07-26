# Hiking Earth

Hiking Earth turns OpenStreetMap roads and paths in a trip-sized area into a
styled Google Earth KML/KMZ overlay. It preserves every OSM way tag, adds hiking
route memberships, and adapts the Elevate 5.6 hiking theme's road/path palette,
SAC classes, track grades, dash ratios, and hiking-route hierarchy to KML.

## What the export contains

- Every OSM **way with a `highway=*` tag** intersecting the selected bounding box.
- The full geometry and every OSM tag for each way.
- Membership in `route=hiking`, `route=foot`, and `route=walking` relations.
- SAC hiking difficulty colors: yellow (T1), blue (T2), red (T3), black (T4–T6).
- Trail-visibility dashing, track-grade colors, route-network underlays, and
  distinct road classes.
- Visible OSM attribution plus a compact `osm-data.json` source extract inside
  KMZ files.

Google Earth does not support Mapsforge themes and does not let an imported file
restyle the Google basemap. Hiking Earth styles the imported OSM linework as an
overlay on Google Earth's terrain or imagery.

## Requirements

- Python 3.10 or newer.
- Internet access while searching/downloading.
- A contact email. Public OSM services require an identifying User-Agent; the
  email is sent only as request identification and is not stored by this tool.

The app itself has no third-party Python dependencies.

## Run the local app

On Windows, double-click **Start Hiking Earth.cmd**. You can also right-click
**Start Hiking Earth.ps1** and choose **Run with PowerShell**. The launcher starts
a private local server and opens the interface in your default browser. Keep the
PowerShell window open while using the app.

Alternatively, from this folder:

```powershell
python -m hiking_earth
```

1. Enter your contact email.
2. Pan and zoom the map to your trip area.
3. Click **Draw rectangle**, then click two opposite corners on the map.
4. Leave **Fast navigation** selected for normal use.
5. Click **Create and download KMZ**, then open it in Google Earth.

Place search remains available as a quick way to move the map. You can also enter
the four bounding-box coordinates directly and click **Show selection**.

### Google Earth performance

The default **Fast navigation** mode:

- groups all ways of the same visual class into a small number of KML features;
- simplifies geometry by no more than 5 metres;
- draws trail-visibility classes as solid lines instead of generating hundreds
  of tiny dash segments;
- groups hiking route underlays by network level.

This substantially reduces Google Earth's feature-management overhead. Keep
**Embed compact source data** enabled if you want every original OSM tag and
coordinate retained as `osm-data.json` inside the KMZ. Google Earth ignores that
JSON while navigating.

Choose **Detailed clickable ways** only for small areas where you need to click
individual OSM ways and inspect their tags inside Google Earth.

## Command line

Export a bounding box:

```powershell
python -m hiking_earth export `
  --bbox 45.42 6.78 45.55 7.02 `
  --contact you@example.com `
  --name "Vanoise trip" `
  --optimized `
  --output vanoise.kmz
```

Export the first place-search result:

```powershell
python -m hiking_earth export `
  --place "Vanoise National Park, France" `
  --contact you@example.com `
  --output vanoise.kmz
```

List place-search results and bounding boxes:

```powershell
python -m hiking_earth search "Chamonix, France" --contact you@example.com
```

Instead of repeating the email, set it for the current PowerShell session:

```powershell
$env:HIKING_EARTH_CONTACT = "you@example.com"
```

Then omit `--contact`.

## Area size and data services

The default exporter splits the selection into roughly 400 km² Overpass tiles,
downloads them sequentially, retries temporary server errors, and de-duplicates
ways along tile boundaries. It refuses areas above 20,000 km² when using this
workflow. Public Overpass servers are community infrastructure and are suitable
for occasional trip-sized extracts, not countries or continents.

For repeated large-region use, point `--overpass-endpoint` at a private/hosted
Overpass instance or add a Geofabrik/PBF backend.

Place search is a single user-triggered Nominatim request; there is no
autocomplete or bulk geocoding. This is intentional and follows the public
Nominatim usage policy.

## Elevate-derived styling

The styling closely adapts **Elevate 5.6 by Tobias Kühn**, including its road and
path colors, SAC difficulty colors, trail-visibility and track-grade dash
ratios, and hiking-route network colors:
https://www.openandromaps.org/en/legend/elevate-mountain-hike-theme

Elevate is licensed under
[CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/).
The adapted style in `hiking_earth/styles.py`, related rendering code, and the
resulting visual styling are distributed under the same license. This means the
style is for noncommercial use, attribution must be retained, and adaptations
must use the same license. See [STYLE_LICENSE.md](STYLE_LICENSE.md) for the
precise scope, attribution, and changes made.

KML has fewer cartographic controls than Mapsforge. Hiking Earth simulates dashed
paths by splitting line geometry into visible segments. Mapsforge offsets,
zoom-dependent styles, area fills, and compound symbols are approximated or
omitted. Detailed dashing can increase file size in dense or large areas.

## Data attribution and license

Map data © OpenStreetMap contributors. OpenStreetMap data is available under the
Open Database License (ODbL): https://www.openstreetmap.org/copyright

The generated KMZ includes attribution in the document, per-feature balloons,
and `ATTRIBUTION.txt`. If you redistribute an export, keep that attribution and
follow the ODbL requirements.

The application code is licensed under the MIT License, except for the
Elevate-derived style components identified in
[STYLE_LICENSE.md](STYLE_LICENSE.md), which are licensed CC BY-NC-SA 4.0.

## Tests

```powershell
python -m unittest discover -s tests -v
```
