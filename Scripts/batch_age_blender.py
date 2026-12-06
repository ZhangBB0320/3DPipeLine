# -*- coding: utf-8 -*-
"""Blender 端：导入模型 -> 全材质旧化 v2 -> 导出内嵌纹理 FBX。"""
import bpy, sys, os, json

argv = sys.argv[sys.argv.index('--')+1:]
model_path, mapping_json, out_fbx = argv[0], argv[1], argv[2]
with open(mapping_json, encoding='utf-8') as f:
    mapping = json.load(f)
universal = mapping.pop('__universal__', {})
sys.path.insert(0, r'i:\3DPipeLine\Scripts')

bpy.ops.object.select_all(action='SELECT')
bpy.ops.object.delete(use_global=False)

ext = os.path.splitext(model_path)[1].lower()
if ext in ('.obj', '.fbx'):
    from import_fbx import safe_import
    names = safe_import(model_path, verbose=False)
elif ext in ('.gltf', '.glb'):
    bpy.ops.import_scene.gltf(filepath=model_path)
    names = [o.name for o in bpy.context.scene.objects if o.type == 'MESH']
elif ext == '.blend':
    bpy.ops.wm.open_mainfile(filepath=model_path)
    names = [o.name for o in bpy.context.scene.objects if o.type == 'MESH']
else:
    raise RuntimeError('unsupported format: '+ext)

from aging_lib import apply_aging
stats = apply_aging(mapping, universal, metallic=0.08, roughness=0.72)
print('AGING_STATS', json.dumps(stats, ensure_ascii=False))

from export_model import export_model
res = export_model(names, out_fbx, fmt='fbx', target='blender',
                   apply_transforms=False, verbose=False)
print('RESULT_JSON', json.dumps(res, ensure_ascii=False))
