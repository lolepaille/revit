# Revit prep: regenerate enriched IFC (psets, material, style, placements),
# round-trip validate it, and build 3D DXF polyface + copy OBJ fallback.
import sys, os, json

PYLIBS  = r"C:\Users\lawre\AppData\Local\Temp\claude\d--Unreal-Projects-WattleviewGrove\8ae8ae88-41ce-4afb-84bd-b44f503171dd\scratchpad\pylibs"
SCRATCH = r"C:\Users\lawre\AppData\Local\Temp\claude\d--Unreal-Projects-WattleviewGrove\8ae8ae88-41ce-4afb-84bd-b44f503171dd\scratchpad"
DELIV   = r"d:\Unreal-Projects\WattleviewGrove\Design\Topo_Relief_Panel"
sys.path.insert(0, PYLIBS)

import ifcopenshell
import ifcopenshell.api as api
import ezdxf

out = {"warnings": []}

# ---- read triangulated OBJ (mm, X width / Y depth(front +Y) / Z height) ----
verts, faces = [], []
with open(os.path.join(SCRATCH, "final_mesh.obj")) as f:
    for line in f:
        if line.startswith("v "):
            _, x, y, z = line.split()[:4]
            verts.append((float(x), float(y), float(z)))
        elif line.startswith("f "):
            idx = [int(t.split("/")[0]) - 1 for t in line.split()[1:]]
            for i in range(1, len(idx) - 1):
                faces.append((idx[0], idx[i], idx[i + 1]))

# ================= enriched IFC =================
model = api.run("project.create_file", version="IFC4")
project = api.run("root.create_entity", model, ifc_class="IfcProject", name="Topo Relief Panel")
try:
    mm = api.run("unit.add_si_unit", model, unit_type="LENGTHUNIT", prefix="MILLI")
    api.run("unit.assign_unit", model, units=[mm])
except Exception as e:
    out["warnings"].append("unit api fallback: " + str(e))
    api.run("unit.assign_unit", model, length={"is_metric": True, "raw": "MILLIMETERS"})

ctx = api.run("context.add_context", model, context_type="Model")
body = api.run("context.add_context", model, context_type="Model",
               context_identifier="Body", target_view="MODEL_VIEW", parent=ctx)

site = api.run("root.create_entity", model, ifc_class="IfcSite", name="Site")
building = api.run("root.create_entity", model, ifc_class="IfcBuilding", name="Building")
storey = api.run("root.create_entity", model, ifc_class="IfcBuildingStorey", name="Level 1")
api.run("aggregate.assign_object", model, products=[site], relating_object=project)
api.run("aggregate.assign_object", model, products=[building], relating_object=site)
api.run("aggregate.assign_object", model, products=[storey], relating_object=building)
for sp in (site, building, storey):
    try:
        api.run("geometry.edit_object_placement", model, product=sp)
    except Exception as e:
        out["warnings"].append("placement %s: %s" % (sp.is_a(), e))

panel = api.run("root.create_entity", model, ifc_class="IfcBuildingElementProxy",
                name="TOPO_RELIEF_PANEL")
panel.ObjectType = "Topographic relief feature panel 3000x1250x30, contours +10mm"
panel.Description = "Decorative relief panel traced from topographic line artwork; front faces +Y, origin bottom-left-back."
api.run("geometry.edit_object_placement", model, product=panel)
rep = api.run("geometry.add_mesh_representation", model, context=body,
              vertices=[verts], faces=[faces])
api.run("geometry.assign_representation", model, product=panel, representation=rep)
api.run("spatial.assign_container", model, products=[panel], relating_structure=storey)

# material
try:
    mat = api.run("material.add_material", model, name="Panel - Relief Composite", category="other")
    api.run("material.assign_material", model, products=[panel], type="IfcMaterial", material=mat)
    out["material"] = True
except Exception as e:
    out["warnings"].append("material: " + str(e))

# surface colour so viewers show neutral grey
try:
    style = api.run("style.add_style", model, name="TopoPanel_NeutralGrey")
    api.run("style.add_surface_style", model, style=style,
            ifc_class="IfcSurfaceStyleShading",
            attributes={"SurfaceColour": {"Name": None, "Red": 0.72, "Green": 0.70, "Blue": 0.67}})
    api.run("style.assign_representation_styles", model, shape_representation=rep, styles=[style])
    out["style"] = True
except Exception as e:
    out["warnings"].append("style: " + str(e))

# property sets
try:
    pset = api.run("pset.add_pset", model, product=panel, name="Pset_BuildingElementProxyCommon")
    api.run("pset.edit_pset", model, pset=pset,
            properties={"Reference": "TOPO_RELIEF_PANEL", "IsExternal": False})
    pset2 = api.run("pset.add_pset", model, product=panel, name="RMIT_TopoReliefPanel")
    api.run("pset.edit_pset", model, pset=pset2, properties={
        "PanelWidth_mm": 3000.0, "PanelHeight_mm": 1250.0, "PanelThickness_mm": 30.0,
        "ReliefHeight_mm": 10.0, "ContourWidth_mm": 8.0,
        "SourceArtwork": "topo lines (1).jpg (1920x800)",
        "Generator": "Blender 5.0 + OpenCV trace, 2026-07-20"})
    out["psets"] = True
except Exception as e:
    out["warnings"].append("pset: " + str(e))

ifc_path = os.path.join(DELIV, "Topo_Relief_Panel.ifc")
model.write(ifc_path)
out["ifc_bytes"] = os.path.getsize(ifc_path)

# ================= round-trip validation =================
try:
    import ifcopenshell.geom as geom
    m2 = ifcopenshell.open(ifc_path)
    prod = m2.by_type("IfcBuildingElementProxy")[0]
    s = geom.settings()
    try:
        s.set("use-world-coords", True)
    except Exception:
        s.set(s.USE_WORLD_COORDS, True)
    shape = geom.create_shape(s, prod)
    gv = shape.geometry.verts  # flat xyz, metres by default
    gf = shape.geometry.faces
    xs = gv[0::3]; ys = gv[1::3]; zs = gv[2::3]
    out["roundtrip"] = {
        "product": prod.Name,
        "tris": len(gf) // 3,
        "bbox_mm": [round((max(a) - min(a)) * 1000.0, 2) for a in (xs, ys, zs)],
        "length_unit": next((u.Prefix or "") + u.Name for u in m2.by_type("IfcSIUnit")
                            if u.UnitType == "LENGTHUNIT"),
        "psets": [r.RelatingPropertyDefinition.Name for r in m2.by_type("IfcRelDefinesByProperties")],
    }
except Exception as e:
    out["roundtrip_error"] = str(e)

# ================= 3D DXF polyface mesh =================
doc = ezdxf.new("R2010")
doc.header["$INSUNITS"] = 4  # millimetres
msp = doc.modelspace()
doc.layers.add("TOPO_RELIEF_PANEL")
CHUNK = 9000  # keep every polyface well under the 16-bit vertex index limit
for start in range(0, len(faces), CHUNK):
    chunk = faces[start:start + CHUNK]
    pf = msp.add_polyface(dxfattribs={"layer": "TOPO_RELIEF_PANEL"})
    pf.append_faces([[verts[i] for i in tri] for tri in chunk])
dxf3d_path = os.path.join(DELIV, "Topo_Relief_Panel_3D.dxf")
doc.saveas(dxf3d_path)
out["dxf3d_bytes"] = os.path.getsize(dxf3d_path)
out["dxf3d_polyfaces"] = (len(faces) + CHUNK - 1) // CHUNK

# ================= OBJ fallback copy =================
import shutil
obj_path = os.path.join(DELIV, "Topo_Relief_Panel.obj")
shutil.copyfile(os.path.join(SCRATCH, "final_mesh.obj"), obj_path)
out["obj_bytes"] = os.path.getsize(obj_path)

print(json.dumps(out, indent=1))
