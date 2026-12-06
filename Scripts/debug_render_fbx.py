# -*- coding: utf-8 -*-
"""导入导出的 FBX 并渲染预览，用于反复 debug 旧化效果。"""
import bpy, sys, os, math
from mathutils import Vector

argv = sys.argv[sys.argv.index('--')+1:]
fbx, out_png = argv[0], argv[1]
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.fbx(filepath=fbx)
meshes = [o for o in bpy.context.scene.objects if o.type == 'MESH']
pts = [o.matrix_world @ Vector(c) for o in meshes for c in o.bound_box]
lo = Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts)))
hi = Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts)))
center, size = (lo+hi)/2, hi-lo
span = max(size.x, size.y, size.z, 0.001)

sc = bpy.context.scene
world = bpy.data.worlds.new('DebugWorld')
sc.world = world
world.use_nodes = True
world.node_tree.nodes.get('Background').inputs[0].default_value = (0.18, 0.18, 0.18, 1)
world.node_tree.nodes.get('Background').inputs[1].default_value = 0.85

cd = bpy.data.cameras.new('Cam')
cam = bpy.data.objects.new('Cam', cd)
sc.collection.objects.link(cam)
sc.camera = cam
cd.type = 'ORTHO'
cd.ortho_scale = span*1.45
cam.location = center + Vector((span*0.95, -span*1.25, span*0.75))
cam.rotation_euler = (center-cam.location).to_track_quat('-Z', 'Y').to_euler()
for nm, en, rot in [('Sun', 2.3, (32, 18, 28)), ('Fill', 1.1, (65, -25, -35))]:
    ld = bpy.data.lights.new(nm, 'SUN')
    ld.energy = en
    o = bpy.data.objects.new(nm, ld)
    sc.collection.objects.link(o)
    o.rotation_euler = tuple(math.radians(v) for v in rot)
try:
    sc.render.engine = 'BLENDER_EEVEE_NEXT'
except Exception:
    pass
sc.render.resolution_x, sc.render.resolution_y = 1000, 800
sc.render.image_settings.file_format = 'PNG'
sc.render.filepath = out_png
bpy.ops.render.render(write_still=True)
print('DEBUG_RENDERED', out_png, os.path.getsize(out_png))
