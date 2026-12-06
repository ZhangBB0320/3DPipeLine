# -*- coding: utf-8 -*-
"""Blender 端通用旧化：拍平复杂节点链 + 给纯色材质挂旧化贴图 + 削减金属质感。"""
import bpy, os, re

SKIP_MAT = ('glow', 'emiss', 'lightbox', 'water')


def _norm(s):
    s = os.path.basename(s).lower()
    return re.sub(r'\.\d{3}$', '', s)


def _candidates(img):
    out = []
    raw = [img.name]
    try:
        raw.append(bpy.path.abspath(img.filepath))
    except Exception:
        pass
    for s in raw:
        b = os.path.basename(s).lower()
        out.extend([b, re.sub(r'\.\d{3}$', '', os.path.splitext(b)[0]), _norm(b)])
    return [c for c in out if c and c != 'render result']


def _match(mapping, img):
    cands = _candidates(img)
    k = next((c for c in cands if c in mapping), None)
    if k:
        return mapping[k]
    for c in cands:
        if len(c) < 8:
            continue
        hits = [x for x in mapping if not x.startswith('__') and
                (x.startswith(c) or c.startswith(x))]
        if hits:
            return mapping[max(hits, key=len)]
    return None


def _find_base_image(bsdf):
    sock = bsdf.inputs.get('Base Color')
    for _ in range(8):
        if sock is None or not sock.is_linked:
            return None
        n = sock.links[0].from_node
        if n.type == 'TEX_IMAGE':
            return n
        nxt = next((i for i in n.inputs if i.is_linked), None)
        if nxt is None:
            return None
        sock = nxt
    return None


def _get_constant(bsdf):
    s = bsdf.inputs.get('Base Color')
    if s is None or s.is_linked:
        return (0.8, 0.8, 0.8)
    try:
        return tuple(float(x) for x in s.default_value[:3])
    except Exception:
        return (0.8, 0.8, 0.8)


def _bucket(col):
    r, g, b = col
    lum = .299*r+.587*g+.114*b
    if b > r*1.35 and lum < 0.36:
        return 'blue'          # 深蓝顶棚/玻璃顶：保留蓝调但必须有旧化
    if lum < 0.22:
        return 'dark'
    if b > r*1.15 and b > 0.30:
        return 'cool'
    if r > b*1.25 and lum < 0.78:
        return 'warm'
    return 'light'


def _prepare_uv(textured_names):
    """不含任何带贴图材质的 mesh 重建 0-1 平面 UV；其余世界坐标 UV 原地缩小。"""
    st = {'uv_planar': 0, 'uv_scaled': 0, 'uv_new': 0}
    for o in bpy.context.scene.objects:
        if o.type != 'MESH':
            continue
        me = o.data
        slots = [s.material.name for s in o.material_slots if s.material]
        no_textured = bool(slots) and not any(n in textured_names for n in slots)
        if no_textured:
            # 保留原 UV 岛布局，只把坐标范围归一化到 0-1（弧面不会被压成条纹）
            if len(me.uv_layers) == 0:
                uv = me.uv_layers.new(name='AgingUV')
                for lp in me.loops:
                    v = me.vertices[lp.vertex_index].co
                    uv.data[lp.index].uv = (v.x*0.10, v.z*0.10)
            else:
                uv = me.uv_layers.active
            us = [d.uv[0] for d in uv.data]
            vs_ = [d.uv[1] for d in uv.data]
            minu, maxu, minv, maxv = min(us), max(us), min(vs_), max(vs_)
            su, sv = max(maxu-minu, 1e-5), max(maxv-minv, 1e-5)
            if su > 1.5 or sv > 1.5 or minu < -0.1 or minv < -0.1:
                for d in uv.data:
                    d.uv = ((d.uv[0]-minu)/su, (d.uv[1]-minv)/sv)
                st['uv_planar'] += 1
            continue
        if len(me.uv_layers) == 0:
            uv = me.uv_layers.new(name='AgingUV')
            for lp in me.loops:
                v = me.vertices[lp.vertex_index].co
                uv.data[lp.index].uv = (v.x*0.10, v.z*0.10)
            st['uv_new'] += 1
            continue
        uv = me.uv_layers.active
        mx = 0.0
        for d in uv.data:
            mx = max(mx, abs(d.uv[0]), abs(d.uv[1]))
        if mx > 2.0:
            for d in uv.data:
                d.uv = (d.uv[0]*0.18, d.uv[1]*0.18)
            st['uv_scaled'] += 1
    return st


def apply_aging(mapping, universal, metallic=0.08, roughness=0.72,
                verbose=True):
    loaded = {}
    def load(path):
        if path not in loaded:
            loaded[path] = bpy.data.images.load(path)
        return loaded[path]

    # 找出带贴图的材质；不含这类材质的 mesh 才重建平面 UV
    textured = set()
    for m in bpy.data.materials:
        if not m.use_nodes:
            continue
        bsdf = next((x for x in m.node_tree.nodes if x.type == 'BSDF_PRINCIPLED'), None)
        if bsdf is not None and _find_base_image(bsdf) is not None:
            textured.add(m.name)
    uvst = _prepare_uv(textured)

    stats = {'textured': 0, 'constant': 0, 'skipped': 0, 'flattened': 0}
    stats.update(uvst)
    links = 0
    for m in bpy.data.materials:
        if any(k in m.name.lower() for k in SKIP_MAT):
            stats['skipped'] += 1
            continue
        if not m.use_nodes:
            m.use_nodes = True
        nt = m.node_tree
        bsdf = next((x for x in nt.nodes if x.type == 'BSDF_PRINCIPLED'), None)
        if bsdf is None:
            bsdf = nt.nodes.new('ShaderNodeBsdfPrincipled')
            out = next((x for x in nt.nodes if x.type == 'OUTPUT_MATERIAL'), None)
            if out:
                nt.links.new(bsdf.outputs['BSDF'], out.inputs['Surface'])
        col = _get_constant(bsdf)
        bucket = _bucket(col)
        img_node = _find_base_image(bsdf)
        aged = _match(mapping, img_node.image) if (img_node and img_node.image) else None
        bc = bsdf.inputs.get('Base Color')
        if bc:
            for l in list(bc.links):
                nt.links.remove(l)
            if aged:
                img_node.image = load(aged)
                src = img_node
                stats['textured'] += 1
            elif img_node and img_node.image:
                src = img_node
                stats['textured'] += 1
            else:
                src = nt.nodes.new('ShaderNodeTexImage')
                src.image = load(universal[bucket])
                src.location = (-420, 120)
                # 显式接 UV，保证 FBX 往返后采样正确
                tc = nt.nodes.new('ShaderNodeTexCoord')
                tc.location = (-640, 120)
                nt.links.new(tc.outputs['UV'], src.inputs['Vector'])
                stats['constant'] += 1
            nt.links.new(src.outputs['Color'], bc)
            links += 1
        for name, val in (('Metallic', metallic), ('Roughness', roughness)):
            s = bsdf.inputs.get(name)
            if s is None:
                continue
            for l in list(s.links):
                nt.links.remove(l)
                stats['flattened'] += 1
            s.default_value = val
        if len(col) >= 3:
            m.diffuse_color = (col[0], col[1], col[2], 1.0)
    if verbose:
        print('AGING', stats, '| base_color_links', links)
    return stats
