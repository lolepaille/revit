# Trace centerlines of black contour lines from a B/W topo image.
# Outputs: centerlines.json (editable curves, mm), ribbons.json (buffered union polygons, mm),
#          Topo_Relief_Panel_Contours.svg / .dxf, debug overlay PNG, stats JSON on stdout.
import sys, os, json, math

PYLIBS = r"C:\Users\lawre\AppData\Local\Temp\claude\d--Unreal-Projects-WattleviewGrove\8ae8ae88-41ce-4afb-84bd-b44f503171dd\scratchpad\pylibs"
sys.path.insert(0, PYLIBS)

import numpy as np
import cv2
from skimage.morphology import skeletonize
from shapely.geometry import LineString, LinearRing, Polygon, box
from shapely.ops import unary_union
from shapely.geometry.polygon import orient
import ezdxf

# ---------------- parameters ----------------
IMG_PATH   = r"D:\Downloads\topo lines (1).jpg"
SCRATCH    = r"C:\Users\lawre\AppData\Local\Temp\claude\d--Unreal-Projects-WattleviewGrove\8ae8ae88-41ce-4afb-84bd-b44f503171dd\scratchpad"
DELIV      = r"d:\Unreal-Projects\WattleviewGrove\Design\Topo_Relief_Panel"

PANEL_W_MM = 3000.0     # panel width  (image X)
PANEL_H_MM = 1250.0     # panel height (image Y)
RIB_W_MM   = 8.0        # raised contour width -> buffer radius RIB_W/2

MIN_BLOB_AREA_PX   = 30    # despeckle: raster blobs smaller than this are noise
SPUR_LEN_PX        = 12    # skeleton spurs shorter than this are pruned
MIN_OPEN_LEN_PX    = 20    # open fragments shorter than this are dropped (unless touching border)
MIN_LOOP_PERIM_PX  = 30    # closed loops smaller than this are dropped
RDP_EPS_PX         = 1.2   # simplify skeleton staircase
CHAIKIN_ITERS      = 2     # corner smoothing
FINAL_SIMPLIFY_MM  = 0.5   # final point reduction in mm space
BORDER_SNAP_PX     = 2.5   # endpoints this close to the border get snapped onto it
# --------------------------------------------

os.makedirs(DELIV, exist_ok=True)

img = cv2.imread(IMG_PATH, cv2.IMREAD_GRAYSCALE)
if img is None:
    raise SystemExit("could not read " + IMG_PATH)
H, W = img.shape

_, bw = cv2.threshold(img, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)

# despeckle
n, labels, stats_cc, _ = cv2.connectedComponentsWithStats((bw > 0).astype(np.uint8), 8)
clean = np.zeros_like(bw)
kept_blobs = 0
for i in range(1, n):
    if stats_cc[i, cv2.CC_STAT_AREA] >= MIN_BLOB_AREA_PX:
        clean[labels == i] = 255
        kept_blobs += 1
removed_blobs = (n - 1) - kept_blobs
clean = cv2.morphologyEx(clean, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))

skel = skeletonize(clean > 0).astype(np.uint8)

# pixel graph
K = np.array([[1, 1, 1], [1, 0, 1], [1, 1, 1]], np.uint8)
deg = cv2.filter2D(skel, -1, K, borderType=cv2.BORDER_CONSTANT) * skel
node_mask = ((skel == 1) & (deg != 2)).astype(np.uint8)
ncl, node_lbl = cv2.connectedComponents(node_mask, 8)  # cluster adjacent node pixels

OFFS = [(-1, -1), (-1, 0), (-1, 1), (0, -1), (0, 1), (1, -1), (1, 0), (1, 1)]

def neighbors(y, x):
    out = []
    for dy, dx in OFFS:
        ny, nx = y + dy, x + dx
        if 0 <= ny < H and 0 <= nx < W and skel[ny, nx]:
            out.append((ny, nx))
    return out

def ekey(a, b):
    return (a, b) if a <= b else (b, a)

visited = set()
raw_paths = []   # dict: pts [(y,x)...], c0, c1 (cluster ids or None), closed
node_pixels = list(zip(*np.nonzero(node_mask)))

for (y, x) in node_pixels:
    for nb in neighbors(y, x):
        if ekey((y, x), nb) in visited:
            continue
        path = [(y, x), nb]
        visited.add(ekey((y, x), nb))
        prev, cur = (y, x), nb
        while not node_mask[cur[0], cur[1]]:
            nxt = None
            for c in neighbors(*cur):
                if c != prev and ekey(cur, c) not in visited:
                    nxt = c
                    break
            if nxt is None:
                break
            visited.add(ekey(cur, nxt))
            path.append(nxt)
            prev, cur = cur, nxt
        c0 = int(node_lbl[path[0][0], path[0][1]])
        c1 = int(node_lbl[path[-1][0], path[-1][1]]) if node_mask[path[-1][0], path[-1][1]] else None
        raw_paths.append({"pts": path, "c0": c0, "c1": c1, "closed": False})

# pure cycles (no node pixel anywhere on the loop)
on_path = np.zeros_like(skel)
for p in raw_paths:
    for (y, x) in p["pts"]:
        on_path[y, x] = 1
cycle_seed = (skel == 1) & (on_path == 0) & (node_mask == 0)
seeds = list(zip(*np.nonzero(cycle_seed)))
seen = set()
for s in seeds:
    if s in seen:
        continue
    loop = [s]
    seen.add(s)
    prev, cur = None, s
    while True:
        nxt = None
        for c in neighbors(*cur):
            if c != prev and c not in seen:
                nxt = c
                break
        if nxt is None:
            break
        loop.append(nxt)
        seen.add(nxt)
        prev, cur = cur, nxt
    if len(loop) >= 8:
        raw_paths.append({"pts": loop, "c0": None, "c1": None, "closed": True})

def plen(pts):
    a = np.array(pts, float)
    return float(np.sum(np.hypot(*(np.diff(a, axis=0).T)))) if len(a) > 1 else 0.0

# spur pruning: short open path with one free end (c1 None) hanging off a junction cluster
pruned = []
for p in raw_paths:
    if not p["closed"] and p["c1"] is None and plen(p["pts"]) < SPUR_LEN_PX:
        continue
    pruned.append(p)
spurs_removed = len(raw_paths) - len(pruned)

# stitch chains through clusters that join exactly two path ends
def stitch(paths):
    while True:
        ends = {}
        for i, p in enumerate(paths):
            if p["closed"]:
                continue
            for side, c in (("c0", p["c0"]), ("c1", p["c1"])):
                if c is not None:
                    ends.setdefault(c, []).append((i, side))
        target = None
        for c, lst in ends.items():
            if len(lst) == 2 and lst[0][0] != lst[1][0]:
                target = (c, lst)
                break
        if target is None:
            return paths
        c, ((i, si), (j, sj)) = target
        A, B = paths[i], paths[j]
        ap = A["pts"] if si == "c1" else A["pts"][::-1]
        a_far = A["c0"] if si == "c1" else A["c1"]
        bp = B["pts"] if sj == "c0" else B["pts"][::-1]
        b_far = B["c1"] if sj == "c0" else B["c0"]
        merged = {"pts": ap + bp[1:], "c0": a_far, "c1": b_far, "closed": False}
        if a_far is not None and a_far == b_far is not None and a_far == c:
            merged["closed"] = True
        paths = [p for k, p in enumerate(paths) if k not in (i, j)] + [merged]

stitched = stitch(pruned)

# if a stitched open path returns to its own start cluster, close it
for p in stitched:
    if not p["closed"] and p["c0"] is not None and p["c0"] == p["c1"]:
        p["closed"] = True

# drop tiny fragments
def touches_border(pts):
    for (y, x) in (pts[0], pts[-1]):
        if x <= BORDER_SNAP_PX or y <= BORDER_SNAP_PX or x >= W - 1 - BORDER_SNAP_PX or y >= H - 1 - BORDER_SNAP_PX:
            return True
    return False

final_raw = []
dropped_fragments = 0
for p in stitched:
    L = plen(p["pts"])
    if p["closed"]:
        if L < MIN_LOOP_PERIM_PX:
            dropped_fragments += 1
            continue
    else:
        if L < MIN_OPEN_LEN_PX and not touches_border(p["pts"]):
            dropped_fragments += 1
            continue
    final_raw.append(p)

# ---- simplify + smooth (pixel space, x/y order) ----
def rdp(pts_xy, closed, eps):
    arr = np.array(pts_xy, np.float32).reshape(-1, 1, 2)
    out = cv2.approxPolyDP(arr, eps, closed)
    return out.reshape(-1, 2).astype(float)

def chaikin(pts, closed, iters):
    pts = np.array(pts, float)
    for _ in range(iters):
        n = len(pts)
        new = []
        if closed:
            for i in range(n):
                p, q = pts[i], pts[(i + 1) % n]
                new.append(0.75 * p + 0.25 * q)
                new.append(0.25 * p + 0.75 * q)
        else:
            new.append(pts[0])
            for i in range(n - 1):
                p, q = pts[i], pts[i + 1]
                new.append(0.75 * p + 0.25 * q)
                new.append(0.25 * p + 0.75 * q)
            new.append(pts[-1])
        pts = np.array(new)
    return pts

sx = PANEL_W_MM / W
sy = PANEL_H_MM / H

curves = []      # mm space, y-up
raw_pt_total = 0
final_pt_total = 0
for p in final_raw:
    pts = [(float(x), float(y)) for (y, x) in p["pts"]]
    raw_pt_total += len(pts)
    closed = p["closed"]
    simp = rdp(pts, closed, RDP_EPS_PX)
    if len(simp) < (3 if closed else 2):
        continue
    smooth = chaikin(simp, closed, CHAIKIN_ITERS)
    # snap endpoints to border
    if not closed:
        for idx in (0, -1):
            x, y = smooth[idx]
            if x <= BORDER_SNAP_PX: smooth[idx][0] = 0.0
            if y <= BORDER_SNAP_PX: smooth[idx][1] = 0.0
            if x >= W - 1 - BORDER_SNAP_PX: smooth[idx][0] = W - 1
            if y >= H - 1 - BORDER_SNAP_PX: smooth[idx][1] = H - 1
    mm = np.column_stack((smooth[:, 0] * sx, (H - 1 - smooth[:, 1]) * sy))
    # final point reduction in mm space
    if closed:
        ring = LinearRing(mm)
        g = Polygon(ring).simplify(FINAL_SIMPLIFY_MM, preserve_topology=True)
        if g.is_empty or g.geom_type != "Polygon":
            continue
        mm = np.array(g.exterior.coords)[:-1]
    else:
        g = LineString(mm).simplify(FINAL_SIMPLIFY_MM, preserve_topology=False)
        mm = np.array(g.coords)
    if len(mm) < (3 if closed else 2):
        continue
    final_pt_total += len(mm)
    curves.append({"closed": bool(closed), "pts": [[round(float(a), 3), round(float(b), 3)] for a, b in mm]})

# ---- buffered ribbons: union of 8mm-wide strips, clipped to panel ----
r = RIB_W_MM / 2.0
geoms = []
for c in curves:
    pts = c["pts"]
    if c["closed"]:
        ls = LineString(pts + [pts[0]])
    else:
        ls = LineString(pts)
    geoms.append(ls.buffer(r, quad_segs=6, cap_style="round", join_style="round"))
union = unary_union(geoms)
panel_rect = box(0.0, 0.0, PANEL_W_MM, PANEL_H_MM)
union = union.intersection(panel_rect)
polys = [union] if union.geom_type == "Polygon" else list(union.geoms)

ribbons = []
for pg in polys:
    pg = orient(pg.simplify(0.05, preserve_topology=True), sign=1.0)
    if pg.is_empty or pg.area < 1.0:
        continue
    ribbons.append({
        "exterior": [[round(x, 3), round(y, 3)] for x, y in list(pg.exterior.coords)[:-1]],
        "holes": [[[round(x, 3), round(y, 3)] for x, y in list(h.coords)[:-1]] for h in pg.interiors],
    })

with open(os.path.join(SCRATCH, "centerlines.json"), "w") as f:
    json.dump({"panel_w": PANEL_W_MM, "panel_h": PANEL_H_MM, "curves": curves}, f)
with open(os.path.join(SCRATCH, "ribbons.json"), "w") as f:
    json.dump({"panel_w": PANEL_W_MM, "panel_h": PANEL_H_MM, "polys": ribbons}, f)

# ---- SVG (y down) ----
svg = []
svg.append('<svg xmlns="http://www.w3.org/2000/svg" width="%dmm" height="%dmm" viewBox="0 0 %d %d">'
           % (int(PANEL_W_MM), int(PANEL_H_MM), int(PANEL_W_MM), int(PANEL_H_MM)))
svg.append('<rect x="0" y="0" width="%d" height="%d" fill="none" stroke="#999" stroke-width="1"/>'
           % (int(PANEL_W_MM), int(PANEL_H_MM)))
svg.append('<g fill="none" stroke="#000" stroke-width="%.1f" stroke-linecap="round" stroke-linejoin="round">' % RIB_W_MM)
for c in curves:
    d = " ".join("%.2f,%.2f" % (x, PANEL_H_MM - y) for x, y in c["pts"])
    tag = "polygon" if c["closed"] else "polyline"
    svg.append('<%s points="%s"/>' % (tag, d))
svg.append("</g></svg>")
with open(os.path.join(DELIV, "Topo_Relief_Panel_Contours.svg"), "w") as f:
    f.write("\n".join(svg))

# ---- DXF (mm, y up) ----
doc = ezdxf.new("R2010", setup=True)
doc.header["$INSUNITS"] = 4  # millimetres
msp = doc.modelspace()
doc.layers.add("TOPO_CONTOURS")
doc.layers.add("PANEL_OUTLINE")
msp.add_lwpolyline([(0, 0), (PANEL_W_MM, 0), (PANEL_W_MM, PANEL_H_MM), (0, PANEL_H_MM)],
                   close=True, dxfattribs={"layer": "PANEL_OUTLINE"})
for c in curves:
    msp.add_lwpolyline(c["pts"], close=c["closed"], dxfattribs={"layer": "TOPO_CONTOURS"})
doc.saveas(os.path.join(DELIV, "Topo_Relief_Panel_Contours.dxf"))

# ---- debug overlay ----
dbg = cv2.cvtColor(img, cv2.COLOR_GRAY2BGR)
for c in curves:
    px = np.array([[x / sx, (H - 1) - y / sy] for x, y in c["pts"]], np.int32)
    cv2.polylines(dbg, [px], c["closed"], (0, 0, 255), 1)
cv2.imwrite(os.path.join(SCRATCH, "trace_overlay.png"), dbg)

print(json.dumps({
    "image": [W, H],
    "blobs_removed": int(removed_blobs),
    "raw_paths": len(raw_paths),
    "spurs_removed": int(spurs_removed),
    "fragments_dropped": int(dropped_fragments),
    "curves": len(curves),
    "closed_curves": sum(1 for c in curves if c["closed"]),
    "open_curves": sum(1 for c in curves if not c["closed"]),
    "raw_points": int(raw_pt_total),
    "final_points": int(final_pt_total),
    "ribbon_polys": len(ribbons),
    "ribbon_pts": sum(len(p["exterior"]) + sum(len(h) for h in p["holes"]) for p in ribbons),
}, indent=1))
