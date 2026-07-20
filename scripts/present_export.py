# Part 2: exports (FBX + OBJ-for-IFC), presentation camera/lights, hide intermediates,
# save .blend, render three-quarter preview.
import bpy, json, math, os
from mathutils import Vector

DELIV   = r"d:\Unreal-Projects\WattleviewGrove\Design\Topo_Relief_Panel"
SCRATCH = r"C:\Users\lawre\AppData\Local\Temp\claude\d--Unreal-Projects-WattleviewGrove\8ae8ae88-41ce-4afb-84bd-b44f503171dd\scratchpad"
FINAL_NAME = "TOPO_RELIEF_PANEL"
os.makedirs(DELIV, exist_ok=True)

out = {}
scn = bpy.context.scene
vl = bpy.context.view_layer
final = bpy.data.objects[FINAL_NAME]

# ---- select only the final object ----
for ob in vl.objects:
    try: ob.select_set(False)
    except Exception: pass
final.select_set(True)
vl.objects.active = final

# ---- FBX ----
fbx_path = os.path.join(DELIV, "Topo_Relief_Panel.fbx")
try:
    bpy.ops.export_scene.fbx(filepath=fbx_path, use_selection=True,
                             object_types={'MESH'}, apply_unit_scale=True,
                             global_scale=1.0, mesh_smooth_type='FACE',
                             use_mesh_modifiers=True, add_leaf_bones=False)
    out["fbx"] = os.path.getsize(fbx_path)
except Exception as e:
    out["fbx_error"] = str(e)

# ---- OBJ (raw axes, triangulated) as IFC source ----
obj_path = os.path.join(SCRATCH, "final_mesh.obj")
try:
    bpy.ops.wm.obj_export(filepath=obj_path, export_selected_objects=True,
                          export_triangulated_mesh=True, forward_axis='Y', up_axis='Z',
                          export_materials=False, global_scale=1.0)
    out["obj"] = os.path.getsize(obj_path)
except Exception as e:
    out["obj_error"] = str(e)

# ---- presentation: camera + sun key/fill ----
pres = bpy.data.collections.get("04_PRESENTATION")
if not pres:
    pres = bpy.data.collections.new("04_PRESENTATION")
    scn.collection.children.link(pres)

cam_data = bpy.data.cameras.new("CAM_preview")
cam_data.lens = 35.0
cam_data.clip_start = 10.0
cam_data.clip_end = 100000.0
cam = bpy.data.objects.new("CAM_preview", cam_data)
pres.objects.link(cam)
target = Vector((1500.0, 30.0, 625.0))
cam.location = Vector((-1250.0, 3900.0, 1750.0))
cam.rotation_euler = (target - cam.location).to_track_quat('-Z', 'Y').to_euler()
scn.camera = cam

key_data = bpy.data.lights.new("SUN_key", 'SUN')
key_data.energy = 4.0
key_data.angle = math.radians(3.0)
key = bpy.data.objects.new("SUN_key", key_data)
pres.objects.link(key)
key.rotation_euler = (math.radians(55), math.radians(-18), math.radians(160))

fill_data = bpy.data.lights.new("SUN_fill", 'SUN')
fill_data.energy = 1.2
fill_data.angle = math.radians(30.0)
fill = bpy.data.objects.new("SUN_fill", fill_data)
pres.objects.link(fill)
fill.rotation_euler = (math.radians(65), math.radians(25), math.radians(210))

world = scn.world or bpy.data.worlds.new("World")
scn.world = world
world.use_nodes = True
bg = world.node_tree.nodes.get("Background")
if bg:
    bg.inputs[0].default_value = (0.82, 0.82, 0.84, 1.0)
    bg.inputs[1].default_value = 0.5

# ---- hide reference + intermediates (viewport and render) ----
for name in ("00_REFERENCE", "01_CURVES", "02_PANEL"):
    c = bpy.data.collections.get(name)
    if c:
        c.hide_viewport = True
        c.hide_render = True

# ---- render settings ----
engine = None
for cand in ('BLENDER_EEVEE_NEXT', 'BLENDER_EEVEE', 'CYCLES'):
    try:
        scn.render.engine = cand
        engine = cand
        break
    except Exception:
        continue
out["engine"] = engine
scn.render.resolution_x = 1600
scn.render.resolution_y = 900
scn.render.film_transparent = False
try:
    scn.eevee.taa_render_samples = 64
except Exception:
    pass

# ---- save .blend ----
blend_path = os.path.join(DELIV, "Topo_Relief_Panel.blend")
bpy.ops.wm.save_as_mainfile(filepath=blend_path)
out["blend"] = os.path.getsize(blend_path)

# ---- render preview ----
prev_path = os.path.join(SCRATCH, "preview_34.png")
scn.render.filepath = prev_path
scn.render.image_settings.file_format = 'PNG'
bpy.ops.render.render(write_still=True)
out["preview"] = os.path.getsize(prev_path)

print(json.dumps(out, indent=1))
