# Topo Relief Panel — agent build instructions

Decorative topographic relief wall panel, traced from `source_topo_lines.jpg`.
Overall: **3000 mm wide × 1250 mm high × 42 mm deep** (30 mm backing board +
12 mm raised contour ribbon fins). All source data is in **millimetres**.

## Goal for a Revit MCP session

Build this panel in the open Revit document as native solids (DirectShape,
category **Generic Models**), using `work/topo_contours.json` as the source
of truth. Do not model it from the images.

## Source data

`work/topo_contours.json`:

```json
{
  "units": "mm",
  "panel":  {"width": 3000.0, "height": 1250.0, "backing_thickness": 30.0},
  "ribbon": {"height": 12.0, "suggested_width": 4.0},
  "contours": [ {"id": 0, "closed": false, "points": [[x, y], ...]}, ... ]
}
```

- 46 contours, plain 2D polylines (straight segments, no arcs/splines).
- `closed: true` means connect last point back to first. Closed contours are
  ribbon *outlines* — extrude the ring, do NOT fill them as slabs.
- XY coordinates are roughly centred on the origin.

## Geometry recipe

1. **Backing board**: rectangular solid, `panel.width × panel.height ×
   backing_thickness`, centred on the XY bounding box of all contour points,
   spanning Z = 0 → 30 mm.
2. **Ribbons** (one solid per contour): the polyline is a zero-width
   centreline. Give it a width of **4 mm** (2 mm offset each side), extrude
   vertically from **Z = 28 mm to Z = 42 mm** (the 2 mm embed into the
   backing makes unions robust). Equivalent recipe: extrude the polyline as
   a vertical surface, thicken symmetrically by 4 mm.
3. Combine into one DirectShape (or one per solid — either is acceptable).

## Revit API notes

- Revit's internal length unit is **feet**: divide every mm value by 304.8.
- Suggested approach in C#: offset each polyline both ways to form a closed
  `CurveLoop`, then `GeometryCreationUtilities.CreateExtrusionGeometry`
  (direction `XYZ.BasisZ`, height 14 mm / 304.8), then
  `DirectShape.CreateElement` with the Generic Models category.
- Some contours may fail to offset (self-intersection at tight corners).
  Skip and report them; do not abort the whole build.

## Acceptance checks

- Backing measures exactly 3000 × 1250 × 30 mm.
- Up to 46 ribbon solids, tops at Z = 42 mm.
- Element(s) are in category Generic Models and schedule normally.

## Fallback routes (if no code-execution tool is available)

- Link/import `Topo_Relief_Panel.ifc` (IFC4, mm units, psets included).
- Revit 2024+: Insert → Import CAD → `Topo_Relief_Panel_Assembly.obj`
  (units = millimetres) inside a Generic Model family.
- Dynamo: run `scripts/dynamo_build_topo_panel.py` in a Python Script node
  (**CPython3 engine**) — wiring instructions in `README_REVIT.md`.

## Repo map

- `Topo_Relief_Panel.blend` — Blender source (backing, relief mesh, ribbons)
- `Topo_Relief_Panel*.{ifc,obj,fbx,dxf,svg}` — exported deliverables
- `scripts/` — tracing → build → export pipeline (Blender/Python) + Dynamo script
- `work/` — intermediate data; `topo_contours.json` is the build input
