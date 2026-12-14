"""Planwright fixtures, modelled in Blender and exported as GLB for the 3D view.

Run through scripts/build_blender_assets.mjs, or by hand:

    blender --background --factory-startup --python blender/fixtures.py -- <out_dir> [key ...]

Every fixture is built from scratch here (no imported meshes), so the whole set is original work released as CC0.
Conventions, shared with the Poly Haven models the viewer already uses:
  * metres, real-world size;
  * origin at the bottom centre of the piece (it stands on y = 0 in glTF);
  * the front faces -Y in Blender, which the glTF exporter turns into +Z, the viewer's "front";
  * PBR metal/rough materials only (Principled BSDF), so the glTF exporter writes them without baking;
  * modest triangle counts: bevels of 1-3 segments and 24-32 sided cylinders.
"""

import math
import os
import sys

import bpy

# ---------------------------------------------------------------- scene and materials


def reset():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    for block in (bpy.data.meshes, bpy.data.materials, bpy.data.objects):
        for x in list(block):
            block.remove(x)


_mats: dict[str, bpy.types.Material] = {}


def mat(name, color, rough=0.5, metal=0.0, transmission=0.0, emission=None):
    if name in _mats:
        return _mats[name]
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    p = m.node_tree.nodes["Principled BSDF"]
    p.inputs["Base Color"].default_value = (*color, 1.0)
    p.inputs["Roughness"].default_value = rough
    p.inputs["Metallic"].default_value = metal
    if transmission:
        p.inputs["Transmission Weight"].default_value = transmission
    if emission:
        p.inputs["Emission Color"].default_value = (*emission, 1.0)
        p.inputs["Emission Strength"].default_value = 1.0
    _mats[name] = m
    return m


def ceramic():
    return mat("Ceramic", (0.86, 0.87, 0.86), rough=0.12)


def chrome():
    return mat("Chrome", (0.8, 0.8, 0.8), rough=0.08, metal=1.0)


def steel():
    return mat("BrushedSteel", (0.62, 0.63, 0.64), rough=0.32, metal=1.0)


def black_glass():
    return mat("HobTopBlack", (0.015, 0.015, 0.017), rough=0.05)  # (not "glass": the viewer clears glass-named materials)


def plastic(name="WhitePlastic", color=(0.84, 0.85, 0.85), rough=0.35):
    return mat(name, color, rough=rough)


def dark():
    return mat("DarkMetal", (0.04, 0.04, 0.045), rough=0.45, metal=0.6)


# ---------------------------------------------------------------- shapes


def _finish(obj, material, bevel=0.0, segments=2):
    if bevel > 0:
        mod = obj.modifiers.new("Bevel", "BEVEL")
        mod.width = bevel
        mod.segments = segments
        mod.limit_method = "ANGLE"
    obj.data.materials.append(material)
    bpy.context.view_layer.objects.active = obj
    for mod in list(obj.modifiers):
        bpy.ops.object.modifier_apply(modifier=mod.name)
    # smooth curved faces, keep hard edges (built in since Blender 4.1; no node-group asset needed)
    obj.select_set(True)
    bpy.ops.object.shade_smooth_by_angle(angle=math.radians(35))
    return obj


def box(name, size, at, material, bevel=0.0, segments=2):
    """A box of size (x, y, z) whose bottom centre is at ``at``."""
    sx, sy, sz = size
    bpy.ops.mesh.primitive_cube_add(size=1, location=(at[0], at[1], at[2] + sz / 2))
    o = bpy.context.object
    o.name = name
    o.scale = (sx, sy, sz)
    bpy.ops.object.transform_apply(scale=True)
    return _finish(o, material, bevel, segments)


def cylinder(name, radius, depth, at, material, axis="Z", vertices=32, bevel=0.0):
    """A cylinder; ``at`` is the centre of its bottom (Z) or of its middle (X / Y)."""
    rot = {"Z": (0, 0, 0), "X": (0, math.pi / 2, 0), "Y": (math.pi / 2, 0, 0)}[axis]
    loc = (at[0], at[1], at[2] + depth / 2) if axis == "Z" else tuple(at)
    bpy.ops.mesh.primitive_cylinder_add(vertices=vertices, radius=radius, depth=depth, location=loc, rotation=rot)
    o = bpy.context.object
    o.name = name
    bpy.ops.object.transform_apply(rotation=True)
    return _finish(o, material, bevel)


def ellipsoid(name, radii, at, material, segments=32, rings=16, cut_below=None):
    """An ellipsoid centred at ``at``; with ``cut_below`` the part under that height is removed (a bowl's base)."""
    bpy.ops.mesh.primitive_uv_sphere_add(segments=segments, ring_count=rings, radius=1, location=at)
    o = bpy.context.object
    o.name = name
    o.scale = radii
    bpy.ops.object.transform_apply(scale=True)
    if cut_below is not None:
        mod = o.modifiers.new("Cut", "BOOLEAN")
        bpy.ops.mesh.primitive_cube_add(size=1, location=(at[0], at[1], cut_below - 1))
        cutter = bpy.context.object
        cutter.scale = (4, 4, 2)
        mod.object = cutter
        mod.operation = "DIFFERENCE"
        bpy.context.view_layer.objects.active = o
        bpy.ops.object.modifier_apply(modifier="Cut")
        bpy.data.objects.remove(cutter)
    return _finish(o, material)


def torus(name, major, minor, at, material, axis="Z", scale=(1, 1, 1)):
    rot = {"Z": (0, 0, 0), "X": (0, math.pi / 2, 0), "Y": (math.pi / 2, 0, 0)}[axis]
    bpy.ops.mesh.primitive_torus_add(major_radius=major, minor_radius=minor, major_segments=32, minor_segments=10, location=at, rotation=rot)
    o = bpy.context.object
    o.name = name
    o.scale = scale
    bpy.ops.object.transform_apply(rotation=True, scale=True)
    return _finish(o, material)


def bent_pipe(name, points, radius, material):
    """A round pipe through ``points`` (a tap's spout), as a curve with a bevel, converted to a mesh."""
    curve = bpy.data.curves.new(name, "CURVE")
    curve.dimensions = "3D"
    curve.bevel_depth = radius
    curve.bevel_resolution = 3
    curve.resolution_u = 8
    spline = curve.splines.new("BEZIER")
    spline.bezier_points.add(len(points) - 1)
    for bp, p in zip(spline.bezier_points, points):
        bp.co = p
        bp.handle_left_type = bp.handle_right_type = "AUTO"
    curve.use_fill_caps = True
    o = bpy.data.objects.new(name, curve)
    bpy.context.collection.objects.link(o)
    bpy.context.view_layer.objects.active = o
    o.select_set(True)
    bpy.ops.object.convert(target="MESH")
    return _finish(bpy.context.object, material)


# ---------------------------------------------------------------- the fixtures (front: -Y, back against +Y)


def wc():
    """A close-coupled floor-mounted WC: pedestal, bowl, seat and lid, cistern with a flush button."""
    d = 0.66
    back = d / 2
    box("Pedestal", (0.22, 0.34, 0.24), (0, 0.06, 0), ceramic(), bevel=0.06, segments=3)
    ellipsoid("Bowl", (0.185, 0.27, 0.16), (0, -0.04, 0.27), ceramic(), cut_below=0.2)
    torus("Seat", 0.135, 0.022, (0, -0.06, 0.405), plastic(), scale=(1.15, 1.4, 1))
    ellipsoid("Lid", (0.18, 0.25, 0.022), (0, -0.05, 0.43), plastic(), segments=24, rings=8, cut_below=0.418)
    box("Cistern", (0.36, 0.16, 0.38), (0, back - 0.08, 0.4), ceramic(), bevel=0.025, segments=3)
    box("CisternLid", (0.38, 0.18, 0.03), (0, back - 0.08, 0.78), ceramic(), bevel=0.01)
    cylinder("Flush", 0.022, 0.012, (0, back - 0.08, 0.81), chrome())


def basin():
    """A countertop basin with a tall pillar mixer behind it (it stands on the vanity top)."""
    ellipsoid("BasinOuter", (0.24, 0.18, 0.14), (0, -0.03, 0.0), ceramic(), cut_below=0.0)
    # the inside is a darker, shinier shell a little smaller, so the bowl reads as hollow
    ellipsoid("BasinInner", (0.215, 0.155, 0.122), (0, -0.03, 0.022), mat("BasinInside", (0.78, 0.79, 0.79), rough=0.05), cut_below=0.0)
    cylinder("MixerBody", 0.022, 0.28, (0, 0.17, 0), chrome(), vertices=24)
    bent_pipe("Spout", [(0, 0.17, 0.27), (0, 0.12, 0.3), (0, 0.05, 0.27)], 0.012, chrome())
    box("Lever", (0.012, 0.08, 0.012), (0, 0.2, 0.28), chrome(), bevel=0.004)


def hob():
    """A 4-burner gas hob, black toughened glass with brass burners, cast-iron pan supports and front knobs."""
    w, d = 0.6, 0.52
    box("HobGlass", (w, d, 0.012), (0, 0, 0), black_glass(), bevel=0.006)
    brass = mat("Brass", (0.72, 0.53, 0.25), rough=0.35, metal=1.0)
    for x, y, r in [(-0.16, -0.06, 0.045), (0.16, -0.06, 0.035), (-0.16, 0.14, 0.035), (0.16, 0.14, 0.05)]:
        cylinder("BurnerBase", r + 0.012, 0.012, (x, y, 0.012), dark())
        cylinder("BurnerCap", r, 0.014, (x, y, 0.024), brass)
        for k in range(4):
            a = k * math.pi / 2 + math.pi / 4
            box("PanSupport", (0.012, 0.075, 0.03), (x + math.cos(a) * (r + 0.04), y + math.sin(a) * (r + 0.04), 0.012), dark())
    for i in range(4):
        cylinder("Knob", 0.018, 0.022, (-0.18 + i * 0.12, -d / 2 + 0.045, 0.012), steel())


def kitchen_sink():
    """A top-mounted single-bowl steel sink with a drainer, set into the counter, and a gooseneck tap."""
    w, d = 0.8, 0.46
    rim = 0.006
    box("SinkRimLeft", (0.04, d, rim), (-w / 2 + 0.02, 0, 0), steel())
    box("SinkRimRight", (0.04, d, rim), (w / 2 - 0.02, 0, 0), steel())
    box("SinkRimFront", (w, 0.04, rim), (0, -d / 2 + 0.02, 0), steel())
    box("SinkRimBack", (w, 0.08, rim), (0, d / 2 - 0.04, 0), steel())
    # the drainer: a steel plate with ribs
    box("Drainer", (0.3, d - 0.12, rim), (0.21, -0.02, 0), steel())
    for k in range(6):
        box("Rib", (0.008, d - 0.18, 0.004), (0.1 + k * 0.045, -0.02, rim), steel())
    # the bowl, seen from above: a dark recess just under the rim
    box("Bowl", (0.4, d - 0.12, 0.002), (-0.15, -0.02, 0.0), mat("SinkBowl", (0.18, 0.18, 0.19), rough=0.3, metal=1.0))
    cylinder("Drain", 0.03, 0.003, (-0.15, -0.02, 0.001), chrome())
    cylinder("TapBase", 0.025, 0.05, (-0.15, d / 2 - 0.04, 0), chrome())
    bent_pipe("Gooseneck", [(-0.15, d / 2 - 0.04, 0.04), (-0.15, d / 2 - 0.04, 0.3), (-0.15, d / 2 - 0.15, 0.36), (-0.15, d / 2 - 0.24, 0.26)], 0.012, chrome())


def split_ac():
    """The indoor unit of a split air conditioner, high on a wall: rounded body, louvre and a display."""
    w, d, h = 0.9, 0.23, 0.3
    box("AcBody", (w, d, h), (0, 0, 0), plastic(), bevel=0.04, segments=4)
    box("AcFront", (w - 0.02, 0.01, h - 0.08), (0, -d / 2, 0.08), plastic("AcFrontPanel", (0.9, 0.9, 0.9), 0.25), bevel=0.004)
    box("Louvre", (w - 0.1, 0.06, 0.012), (0, -d / 2 + 0.03, 0.02), plastic("Louvre", (0.7, 0.71, 0.72), 0.4), bevel=0.004)
    box("Display", (0.06, 0.004, 0.018), (w / 2 - 0.12, -d / 2 - 0.006, 0.12), mat("Display", (0.02, 0.06, 0.08), rough=0.1, emission=(0.1, 0.5, 0.7)))


def geyser():
    """A vertical electric water heater with its inlet / outlet pipes and a dial on the front."""
    r, h = 0.18, 0.48
    cylinder("Tank", r, h, (0, 0, 0.06), plastic("GeyserBody", (0.9, 0.9, 0.88), 0.3), bevel=0.04)
    cylinder("Cap", r * 0.96, 0.04, (0, 0, 0.53), plastic("GeyserCap", (0.75, 0.76, 0.77), 0.3), bevel=0.015)
    for x in (-0.06, 0.06):
        cylinder("Pipe", 0.011, 0.08, (x, 0.02, 0), chrome(), vertices=16)
    cylinder("Dial", 0.03, 0.02, (0, -r - 0.005, 0.3), chrome(), axis="Y")
    box("Light", (0.012, 0.006, 0.012), (0, -r - 0.002, 0.24), mat("GeyserLight", (0.6, 0.05, 0.03), rough=0.2, emission=(0.9, 0.1, 0.05)))


def fridge():
    """A double-door refrigerator in brushed steel: body, two doors with a fine gap, bar handles, kick plate."""
    w, d, h = 0.66, 0.68, 1.8
    box("FridgeBody", (w, d - 0.04, h), (0, 0.02, 0), steel(), bevel=0.015)
    box("Freezer", (w - 0.004, 0.04, 0.55), (0, -d / 2 + 0.02, h - 0.56), steel(), bevel=0.01)
    box("Door", (w - 0.004, 0.04, h - 0.66), (0, -d / 2 + 0.02, 0.09), steel(), bevel=0.01)
    box("Kick", (w - 0.04, 0.02, 0.08), (0, -d / 2 + 0.03, 0.0), dark())
    for z0, z1 in ((0.4, 1.05), (1.32, 1.65)):
        box("Handle", (0.022, 0.03, z1 - z0), (w / 2 - 0.06, -d / 2 - 0.02, z0), dark(), bevel=0.006)


FIXTURES = {
    "wc": wc,
    "basin": basin,
    "hob": hob,
    "kitchen_sink": kitchen_sink,
    "split_ac": split_ac,
    "geyser": geyser,
    "fridge": fridge,
}


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    if not argv:
        raise SystemExit("usage: blender --background --python fixtures.py -- <out_dir> [key ...]")
    out = argv[0]
    keys = argv[1:] or list(FIXTURES)
    os.makedirs(out, exist_ok=True)
    for key in keys:
        reset()
        _mats.clear()
        FIXTURES[key]()
        path = os.path.join(out, f"{key}.glb")
        bpy.ops.export_scene.gltf(filepath=path, export_format="GLB", export_yup=True, export_apply=True,
                                  export_materials="EXPORT", export_texcoords=True, export_normals=True)
        tris = 0
        for o in bpy.data.objects:
            if o.type == "MESH":
                o.data.calc_loop_triangles()
                tris += len(o.data.loop_triangles)
        print(f"FIXTURE {key} {path} triangles={tris}")


if __name__ == "__main__":
    main()
