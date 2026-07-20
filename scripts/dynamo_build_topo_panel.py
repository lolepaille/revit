# Dynamo "Python Script" node — set the node's engine to CPython3.
#
# Rebuilds the Blender topo ribbon panel as native Revit solids.
#
# Inputs:
#   IN[0] = full path to topo_contours.json (String node)
#   IN[1] = ribbon width in mm (Number node, optional — pass null/nothing to use the default 4.0)
#   IN[2] = unit scale factor (optional, default 1.0 — see README if the panel imports at the wrong size)
#
# Outputs:
#   OUT[0] = list of solids (backing board first, then one solid per contour ribbon)
#   OUT[1] = list of [contour_id, error message] for any contour that failed
#
# Wire OUT[0] into DirectShape.ByGeometry (category: Generic Models),
# or into FamilyType.ByGeometry if you want a loadable family instead.

import clr
import json

clr.AddReference('ProtoGeometry')
from Autodesk.DesignScript.Geometry import Point, Vector, PolyCurve, Cuboid

json_path = IN[0]
ribbon_width_in = IN[1] if len(IN) > 1 else None
scale_in = IN[2] if len(IN) > 2 else None

with open(json_path) as f:
    data = json.load(f)

scale = float(scale_in) if scale_in else 1.0
panel = data["panel"]
ribbon = data["ribbon"]
backing_t = panel["backing_thickness"]
ribbon_h = ribbon["height"]
width = float(ribbon_width_in) if ribbon_width_in else ribbon["suggested_width"]

# Panel centre from the bounding box of all contour points
xs = [p[0] for c in data["contours"] for p in c["points"]]
ys = [p[1] for c in data["contours"] for p in c["points"]]
cx = (min(xs) + max(xs)) / 2.0
cy = (min(ys) + max(ys)) / 2.0

# Backing board: Cuboid.ByLengths centres the box on the given point
backing = Cuboid.ByLengths(
    Point.ByCoordinates(cx * scale, cy * scale, backing_t / 2.0 * scale),
    panel["width"] * scale,
    panel["height"] * scale,
    backing_t * scale,
)

# Ribbons: start 2 mm inside the backing so the solids overlap cleanly,
# rise to backing_t + ribbon_h (matches the Blender model's 12 mm fins)
z0 = backing_t - 2.0
extrude_h = ribbon_h + 2.0

solids = [backing]
errors = []
for c in data["contours"]:
    pts = [Point.ByCoordinates(x * scale, y * scale, z0 * scale) for x, y in c["points"]]
    if len(pts) < 2:
        continue
    try:
        pc = PolyCurve.ByPoints(pts, c["closed"])
        surf = pc.Extrude(Vector.ZAxis(), extrude_h * scale)
        # Extrude can return a surface or a list of surfaces depending on the curve
        surfs = surf if isinstance(surf, list) else [surf]
        for s in surfs:
            solids.append(s.Thicken(width * scale, True))
    except Exception as e:
        errors.append([c["id"], str(e)])

OUT = solids, errors
