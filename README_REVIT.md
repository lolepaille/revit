# Topo Panel → Revit

Panel: 3000 × 1250 mm, 30 mm backing board, 12 mm-tall contour ribbon fins.
All coordinates are millimetres.

## Files

- `Topo_Relief_Panel_Assembly.obj` / `.fbx` — the whole Blender scene as one
  mesh (backing + carved relief + ribbon fins).
  Quick route: Revit 2024+ can import the OBJ directly into a Generic Model
  family (Insert → Import CAD, units = millimetres). Comes in as a mesh —
  looks right, schedules, but isn't native solid geometry.
- `work/topo_contours.json` — the 46 contour polylines (2D points, mm) plus
  panel dimensions. Source data for the native rebuild.
- `scripts/dynamo_build_topo_panel.py` — Dynamo script that rebuilds the
  panel as real Revit solids from the JSON.

Related earlier deliverables in this folder: `Topo_Relief_Panel.ifc`
(enriched IFC4 with property sets — Revit can Link/Open IFC directly),
`Topo_Relief_Panel_3D.dxf` (polyface mesh), and `Topo_Relief_Panel.obj`
(relief-only mesh). See `scripts/revit_prep.py` for how they were generated.

## Native rebuild via Dynamo (recommended)

1. Open your Revit project (use a metric/mm template), then Manage → Dynamo.
2. New graph. Add these nodes:
   - **String** node → paste the full path to `topo_contours.json`
   - **Python Script** node → right-click it and set the engine to **CPython3**,
     then paste in the contents of `dynamo_build_topo_panel.py`.
     Add a second and third input port if you want to override ribbon width (mm)
     or unit scale; otherwise leave them unconnected.
   - Wire String → Python Script `IN[0]`.
   - The Python node outputs `[solids, errors]`. Add a **code block** with
     `out[0];` and `out[1];` (or List.GetItemAtIndex 0 and 1) to split them.
3. Wire the solids list into **DirectShape.ByGeometry**:
   - `category` = Category.ByName → "Generic Models"
   - This places the panel in the project as true solids.
4. Alternative: wire a single unioned solid into **FamilyType.ByGeometry** to
   get a loadable Generic Model family instead of a DirectShape.

### Sanity checks after running

- Measure the backing board: it should be exactly **3000 × 1250 mm**.
  If it comes in at a wildly different size, your Dynamo/Revit unit mapping
  differs — set the script's third input (unit scale) to compensate
  (e.g. 0.001 if it's 1000× too big).
- Ribbon width defaults to **4 mm** (the Blender curves are zero-width fins,
  so a fabrication width is applied). Override via the second input.
- The `errors` output lists any contour that failed to build (usually a
  self-intersecting polyline) — the rest of the panel still builds.
