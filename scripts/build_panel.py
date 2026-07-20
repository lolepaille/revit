# Topo relief panel builder — runs inside Blender 5.0 via MCP.
# Working units: 1 Blender unit = 1 mm (scene display set to millimetres).
# Modeling happens flat in XY (front face up +Z); the FINAL object is rotated so its
# front faces +Y and its origin sits at the bottom-left-BACK corner.
import bpy, bmesh, json, math, os
from mathutils import Vector

# ============================ PARAMETERS (edit here) ============================
PANEL_W_MM   = 3000.0   # panel width  (X)
PANEL_H_MM   = 1250.0   # panel height (vertical after final orientation)
PANEL_T_MM   = 30.0     # backing panel thickness
RELIEF_H_MM  = 10.0     # how far contours project past the front face
RIB_W_MM     = 8.0      # physical width of each raised contour
EMBED_MM     = 2.0      # ribs sink this far into the panel before boolean (robustness)
MERGE_DIST   = 0.01     # remove-doubles threshold (mm)
FINAL_NAME   = "TOPO_RELIEF_PANEL"
IMG_PATH     = r"D:\Downloads\topo lines (1).jpg"
SCRATCH      = r"C:\Users\lawre\AppData\Local\Temp\claude\d--Unreal-Projects-WattleviewGrove\8ae8ae88-41ce-4afb-84bd-b44f503171dd\scratchpad"
# ===============================================================================

report = {}

# ---- fresh scene: drop default startup objects ----
for name in ("Cube", "Light", "Camera"):
    ob = bpy.data.objects.get(name)
    if ob:
        bpy.data.objects.remove(ob, do_unlink=True)

scn = bpy.context.scene
scn.unit_settings.system = 'METRIC'
scn.unit_settings.scale_length = 0.001          # 1 BU = 1 mm
scn.unit_settings.length_unit = 'MILLIMETERS'

# generous viewport clipping for mm-scale scenes
try:
    for wm_win in bpy.context.window_manager.windows:
        for area in wm_win.screen.areas:
            if area.type == 'VIEW_3D':
                for space in area.spaces:
                    if space.type == 'VIEW_3D':
                        space.clip_start = 1.0
                        space.clip_end = 200000.0
except Exception:
    pass

# ---- collections ----
def get_coll(name):
    c = bpy.data.collections.get(name)
    if not c:
        c = bpy.data.collections.new(name)
        scn.collection.children.link(c)
    return c

C_REF, C_CRV, C_PNL, C_FIN = (get_coll(n) for n in
    ("00_REFERENCE", "01_CURVES", "02_PANEL", "03_FINAL"))

def link_to(ob, coll):
    for c in list(ob.users_collection):
        c.objects.unlink(ob)
    coll.objects.link(ob)

# ---- 00_REFERENCE: image empty, orthographic (no perspective) ----
img = bpy.data.images.load(IMG_PATH, check_existing=True)
ref = bpy.data.objects.new("REF_topo_image", None)
ref.empty_display_type = 'IMAGE'
ref.data = img
ref.empty_display_size = PANEL_W_MM          # size maps to the larger dimension (width)
ref.empty_image_offset = (0.0, 0.0)          # lower-left corner at object origin
ref.location = (0.0, 0.0, 0.0)
link_to(ref, C_REF)

# ---- 01_CURVES: editable centerline curves with bevel width ----
with open(os.path.join(SCRATCH, "centerlines.json")) as f:
    CL = json.load(f)

crv = bpy.data.curves.new("TOPO_CONTOURS_EDIT", 'CURVE')
crv.dimensions = '3D'
crv.bevel_mode = 'ROUND'
crv.bevel_depth = RIB_W_MM / 2.0             # consistent 8 mm physical width
crv.bevel_resolution = 2
crv.use_fill_caps = True
for c in CL["curves"]:
    sp = crv.splines.new('POLY')
    pts = c["pts"]
    sp.points.add(len(pts) - 1)
    for i, (x, y) in enumerate(pts):
        sp.points[i].co = (x, y, 0.0, 1.0)
    sp.use_cyclic_u = bool(c["closed"])
crv_ob = bpy.data.objects.new("TOPO_CONTOURS_EDIT", crv)
crv_ob.location = (0.0, 0.0, PANEL_T_MM)     # sitting on the front face
link_to(crv_ob, C_CRV)
report["editable_curves"] = len(CL["curves"])

# ---- ribbon solid from buffered outlines (rectangular section, flat top) ----
with open(os.path.join(SCRATCH, "ribbons.json")) as f:
    RB = json.load(f)

rib_crv = bpy.data.curves.new("TOPO_RIBBONS_2D", 'CURVE')
rib_crv.dimensions = '2D'
rib_crv.fill_mode = 'BOTH'
rib_thickness = RELIEF_H_MM + EMBED_MM
rib_crv.extrude = rib_thickness / 2.0        # curve extrude is symmetric about the plane
ring_count = 0
for poly in RB["polys"]:
    for ring in [poly["exterior"]] + poly["holes"]:
        sp = rib_crv.splines.new('POLY')
        sp.points.add(len(ring) - 1)
        for i, (x, y) in enumerate(ring):
            sp.points[i].co = (x, y, 0.0, 1.0)
        sp.use_cyclic_u = True
        ring_count += 1
rib_ob = bpy.data.objects.new("TOPO_RIBBONS_2D", rib_crv)
link_to(rib_ob, C_CRV)
report["ribbon_rings"] = ring_count

# curve -> mesh via evaluated depsgraph
deps = bpy.context.evaluated_depsgraph_get()
rib_mesh = bpy.data.meshes.new_from_object(rib_ob.evaluated_get(deps))
rib_mesh_ob = bpy.data.objects.new("TOPO_RIBBONS_MESH", rib_mesh)
link_to(rib_mesh_ob, C_PNL)
# place so ribs span [PANEL_T - EMBED, PANEL_T + RELIEF]
zs = [v.co.z for v in rib_mesh.vertices]
rib_mesh_ob.location.z = (PANEL_T_MM - EMBED_MM) - min(zs)

# clean the ribbon mesh before boolean
bm = bmesh.new()
bm.from_mesh(rib_mesh)
bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=MERGE_DIST)
bmesh.ops.dissolve_degenerate(bm, edges=bm.edges, dist=0.001)
bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
bm.to_mesh(rib_mesh)
bm.free()

# ---- 02_PANEL: backing slab ----
pnl_mesh = bpy.data.meshes.new("PANEL_BACKING")
bm = bmesh.new()
bmesh.ops.create_cube(bm, size=1.0)
for v in bm.verts:
    v.co.x = (v.co.x + 0.5) * PANEL_W_MM
    v.co.y = (v.co.y + 0.5) * PANEL_H_MM
    v.co.z = (v.co.z + 0.5) * PANEL_T_MM
bm.to_mesh(pnl_mesh)
bm.free()
pnl_ob = bpy.data.objects.new("PANEL_BACKING", pnl_mesh)
link_to(pnl_ob, C_PNL)

# ---- boolean union (exact solver) via evaluated copy ----
final_src = bpy.data.objects.new(FINAL_NAME, pnl_mesh.copy())
link_to(final_src, C_FIN)
mod = final_src.modifiers.new("union_ribs", 'BOOLEAN')
mod.operation = 'UNION'
mod.solver = 'EXACT'
mod.object = rib_mesh_ob
deps = bpy.context.evaluated_depsgraph_get()
final_mesh = bpy.data.meshes.new_from_object(final_src.evaluated_get(deps))
final_src.modifiers.remove(mod)
old = final_src.data
final_src.data = final_mesh
bpy.data.meshes.remove(old)
final_mesh.name = FINAL_NAME

# ---- cleanup ----
bm = bmesh.new()
bm.from_mesh(final_mesh)
before_v = len(bm.verts)
bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=MERGE_DIST)
bmesh.ops.dissolve_degenerate(bm, edges=bm.edges, dist=0.001)
loose_v = [v for v in bm.verts if not v.link_faces]
if loose_v:
    bmesh.ops.delete(bm, geom=loose_v, context='VERTS')
bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
bm.to_mesh(final_mesh)
report["verts_merged"] = before_v - len(bm.verts)
bm.free()

# ---- final orientation: rotate -90 deg about X so front faces +Y, then shift ----
# (x, y, z) -> (x, z, -y); afterwards translate +PANEL_H in Z
rot = math.radians(-90.0)
import mathutils
M = mathutils.Matrix.Rotation(rot, 4, 'X')
final_mesh.transform(M)
final_mesh.transform(mathutils.Matrix.Translation((0.0, 0.0, PANEL_H_MM)))
final_src.location = (0, 0, 0)
final_src.rotation_euler = (0, 0, 0)
final_src.scale = (1, 1, 1)

# ---- validation ----
bm = bmesh.new()
bm.from_mesh(final_mesh)
bm.verts.ensure_lookup_table()
non_manifold = sum(1 for e in bm.edges if not e.is_manifold)
non_contig = sum(1 for e in bm.edges if e.is_manifold and not e.is_contiguous)
zero_faces = sum(1 for f in bm.faces if f.calc_area() < 1e-6)
# island count via union-find
parent = list(range(len(bm.verts)))
def find(a):
    while parent[a] != a:
        parent[a] = parent[parent[a]]
        a = parent[a]
    return a
for e in bm.edges:
    a, b = find(e.verts[0].index), find(e.verts[1].index)
    if a != b:
        parent[a] = b
islands = len({find(i) for i in range(len(bm.verts))})
# signed volume to confirm outward normals
vol = bm.calc_volume(signed=True)
xs = [v.co.x for v in bm.verts]; ys = [v.co.y for v in bm.verts]; zs2 = [v.co.z for v in bm.verts]
report.update({
    "final_verts": len(bm.verts), "final_edges": len(bm.edges), "final_faces": len(bm.faces),
    "non_manifold_edges": non_manifold, "inconsistent_winding_edges": non_contig,
    "zero_area_faces": zero_faces, "islands": islands,
    "signed_volume_mm3": round(vol, 1),
    "bbox_mm": [round(max(xs)-min(xs),3), round(max(ys)-min(ys),3), round(max(zs2)-min(zs2),3)],
    "bbox_min": [round(min(xs),3), round(min(ys),3), round(min(zs2),3)],
    "bbox_max": [round(max(xs),3), round(max(ys),3), round(max(zs2),3)],
    "scale": tuple(round(s,6) for s in final_src.scale),
})
bm.free()

# ---- neutral material ----
mat = bpy.data.materials.get("M_TopoPanel_Neutral") or bpy.data.materials.new("M_TopoPanel_Neutral")
mat.use_nodes = True
bsdf = mat.node_tree.nodes.get("Principled BSDF")
if bsdf:
    bsdf.inputs["Base Color"].default_value = (0.72, 0.70, 0.67, 1.0)
    bsdf.inputs["Roughness"].default_value = 0.55
final_src.data.materials.clear()
final_src.data.materials.append(mat)

print(json.dumps(report, indent=1))
