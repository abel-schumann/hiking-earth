# Elevate-derived styling license

Hiking Earth's visual styling closely adapts **Elevate 5.6 by Tobias Kühn**.

- Original theme and documentation:
  https://www.openandromaps.org/en/legend/elevate-mountain-hike-theme
- License:
  [Creative Commons Attribution-NonCommercial-ShareAlike 4.0 International](https://creativecommons.org/licenses/by-nc-sa/4.0/)
- Attribution:
  “Uses and adapts Elevate map theme by Tobias Kühn.”

## Scope

The CC BY-NC-SA 4.0 license applies to:

- `hiking_earth/styles.py`;
- the Elevate-specific rendering logic and attribution in
  `hiking_earth/kml.py`;
- visual styling generated from those components in KML and KMZ exports; and
- documentation that reproduces or describes the adapted style values.

All other original Hiking Earth application code is licensed under the MIT
License in `LICENSE`.

## Changes from Elevate 5.6

Elevate's Mapsforge road/path classifications, colors, widths, hiking-route
hierarchy, and dash ratios were translated to KML and adapted for Google Earth.
Line widths and dash lengths were scaled for practical viewing. KML cannot
represent every Mapsforge feature, so offsets, zoom-dependent rules, fill
patterns, area styling, and compound symbols are approximated or omitted.

Hiking Earth is not endorsed by Tobias Kühn or OpenAndroMaps.

Because this is an adaptation, the Elevate-derived styling is
**noncommercial** and must remain under **CC BY-NC-SA 4.0** when shared or
modified. Keep this notice and the attribution included in generated exports.
