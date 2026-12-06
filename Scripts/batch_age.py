# -*- coding: utf-8 -*-
"""遍历森林公园/杂项下的模型，生成通用旧化贴图并导出内嵌纹理 FBX。"""
import os, sys, json, re, hashlib, subprocess, argparse, time
import numpy as np
from PIL import Image
from scipy.ndimage import map_coordinates, gaussian_filter
sys.stdout.reconfigure(encoding='utf-8')

ROOT = r'C:\Users\bobinzhang\Desktop\森林公园\杂项'
TMP = r'i:\3DPipeLine\_aged_tmp'
BLENDER = r'C:\Program Files\Blender Foundation\Blender 4.2\blender.exe'
BSCRIPT = r'i:\3DPipeLine\Scripts\batch_age_blender.py'
LOG = r'i:\3DPipeLine\_batch_age_log.json'
MAIN_EXTS = ('.obj', '.fbx', '.gltf', '.glb', '.blend')
PRIO = {'.obj': 0, '.fbx': 1, '.gltf': 2, '.glb': 3, '.blend': 4}
IMG_EXTS = ('.jpg', '.jpeg', '.png', '.tga', '.tif', '.tiff', '.webp', '.bmp')
SKIP_KEYS = ('normal', 'nrm', 'nor_', 'rough', 'metal', 'ao_', '_ao', 'opacity',
             'mask', 'height', 'disp', 'bump', 'spec', 'gloss', 'emissive',
             'emit', 'alpha', 'arm', 'orm', 'light', 'shadow')


def collect_models():
    out = []
    for top in sorted(os.listdir(ROOT)):
        md = os.path.join(ROOT, top, '模型')
        if not os.path.isdir(md):
            continue
        for m in sorted(os.listdir(md)):
            p = os.path.join(md, m)
            if not os.path.isdir(p):
                continue
            mains, imgs = [], []
            for root, dirs, files in os.walk(p):
                for f in files:
                    fp = os.path.join(root, f)
                    e = os.path.splitext(f)[1].lower()
                    if e in MAIN_EXTS and '旧化' not in f:
                        mains.append(fp)
                    if e in IMG_EXTS:
                        imgs.append(fp)
            mains.sort(key=lambda x: (PRIO.get(os.path.splitext(x)[1].lower(), 9), len(x)))
            out.append({'top': top, 'name': m, 'dir': p,
                        'main': mains[0] if mains else None,
                        'images': imgs, 'n_main': len(mains)})
    return out


def is_color(path):
    """只按文件名排除数据贴图；深色/低饱和的 BaseColor 也必须旧化。"""
    n = os.path.basename(path).lower()
    return not any(k in n for k in SKIP_KEYS)


def age_image(src, dst, seed, freq_mul=1.0, dark_soft=False):
    """freq_mul > 1 生成更细碎的斑块；dark_soft 降低深色底上的斑块对比。"""
    im = Image.open(src)
    ext = os.path.splitext(src)[1].lower()
    rgba = np.asarray(im.convert('RGBA')).astype(np.float32)/255.
    rgb, alpha = rgba[:, :, :3].copy(), rgba[:, :, 3:4]
    h, w = rgb.shape[:2]

    def pn(cells, s):
        cells = max(2, int(cells*freq_mul))
        r = np.random.default_rng(s)
        g = r.random((cells, cells)).astype(np.float32)
        yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
        return map_coordinates(g, [yy*cells/h, xx*cells/w],
                               order=3, mode='wrap').astype(np.float32)

    f = 0.45*pn(13, seed)+0.35*pn(41, seed+1)+0.20*pn(127, seed+2)
    f = (f-f.min())/max(1e-6, f.max()-f.min())
    thr = np.quantile(f, 0.80)
    sharp = np.clip((pn(7, seed+20)-0.48)*4.0, 0, 1)
    wmap = (0.014+0.075*pn(11, seed+21))*(1-0.86*sharp)
    t = np.clip((f-(thr-wmap))/(2*np.maximum(wmap, 1e-4)), 0, 1)
    t = t*t*(3-2*t)
    am = t*(0.60+0.40*pn(17, seed+22))
    tan = np.array([0.78, 0.63, 0.45])[None, None, :]
    if dark_soft:
        lum = .299*rgb[:, :, 0]+.587*rgb[:, :, 1]+.114*rgb[:, :, 2]
        soft = 0.28+0.72*np.clip(lum/0.45, 0, 1)   # 深色区只留柔和斑驳
        am = am*soft
    aged = rgb*np.array([0.92, 0.885, 0.83])[None, None, :]
    aged = aged*(1-0.60*am[:, :, None])+tan*(0.60*am[:, :, None])
    # 亮色剥落碎片：让深色金属/蓝色表面也能明显看到旧化
    cream = np.clip((pn(23, seed+40)-0.61)*5.0, 0, 1)*am
    aged = aged*(1-0.42*cream[:, :, None])+np.array([0.89, 0.855, 0.78])[None, None, :]*(0.42*cream[:, :, None])
    # 全局细碎斑驳：保证大面积 UV 区域也不会整片漏斑
    grain = np.clip((pn(97, seed+50)-0.55)*3.0, 0, 1)
    grain_w = grain*(0.40+0.60*np.clip(
        (.299*rgb[:, :, 0]+.587*rgb[:, :, 1]+.114*rgb[:, :, 2])/0.45, 0, 1)) if dark_soft else grain
    aged = aged*(1-0.22*grain_w[:, :, None])+tan*(0.22*grain_w[:, :, None])
    streak = gaussian_filter(pn(31, seed+30), (12, 2), mode='wrap')
    aged = aged*(1-0.10*np.clip((streak-0.5)*2.0, 0, 1))[:, :, None]
    detail = rgb-gaussian_filter(rgb, (2, 2, 0))
    aged = np.clip(aged+0.30*detail, 0, 1)
    out = np.dstack([aged, alpha])
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    if ext in ('.png', '.tga', '.tif', '.tiff', '.webp', '.bmp'):
        Image.fromarray((out*255).astype(np.uint8)).save(dst, 'PNG')
    else:
        Image.fromarray((out[:, :, :3]*255).astype(np.uint8)).save(dst, 'JPEG', quality=91)


def make_universal(dst, base, seed):
    """通用旧化贴图（给纯色/金属材质用）：暖色底 + 明显浅赭剥落 + 亮色碎片 + 污渍。"""
    S = 1024
    rgb = np.broadcast_to(np.array(base, np.float32)[None, None, :], (S, S, 3)).copy()

    def pn(cells, s):
        r = np.random.default_rng(s)
        g = r.random((cells, cells)).astype(np.float32)
        yy, xx = np.mgrid[0:S, 0:S].astype(np.float32)
        return map_coordinates(g, [yy*cells/S, xx*cells/S],
                               order=3, mode='wrap').astype(np.float32)

    f = 0.45*pn(9, seed)+0.35*pn(29, seed+1)+0.20*pn(89, seed+2)
    f = (f-f.min())/max(1e-6, f.max()-f.min())
    thr = np.quantile(f, 0.76)
    sharp = np.clip((pn(7, seed+10)-0.45)*4.0, 0, 1)
    w = (0.012+0.070*pn(11, seed+11))*(1-0.85*sharp)
    t = np.clip((f-(thr-w))/(2*np.maximum(w, 1e-4)), 0, 1)
    t = t*t*(3-2*t)
    flake = t*(0.65+0.35*pn(17, seed+12))
    # 亮色碎片（墙皮剥落露出的浅色底）
    f2 = 0.55*pn(19, seed+20)+0.45*pn(67, seed+21)
    cream = np.clip((f2-0.63)*6.0, 0, 1)*np.clip((f-0.35)*2.5, 0, 1)
    tan = np.array([0.74, 0.575, 0.405], np.float32)[None, None, :]
    light = np.array([0.90, 0.865, 0.79], np.float32)[None, None, :]
    out = rgb*np.array([0.94, 0.91, 0.86])[None, None, :]
    out = out*(1-0.78*flake[:, :, None])+tan*(0.78*flake[:, :, None])
    out = out*(1-0.52*cream[:, :, None])+light*(0.52*cream[:, :, None])
    streak = gaussian_filter(pn(31, seed+30), (14, 2), mode='wrap')
    out = out*(1-0.13*np.clip((streak-0.5)*2.0, 0, 1))[:, :, None]
    out = np.clip(out+(pn(211, seed+31)-0.5)[:, :, None]*0.035, 0, 1)
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    Image.fromarray((out*255).astype(np.uint8)).save(dst, 'PNG')


def norm_key(s):
    s = os.path.basename(s).lower()
    return re.sub(r'\.\d{3}$', '', s)


def process(item):
    if not item['main']:
        return {'status': 'skip', 'reason': 'no main model file'}
    key = hashlib.md5(item['dir'].encode('utf-8')).hexdigest()[:10]
    tdir = os.path.join(TMP, key)
    colors = [p for p in item['images'] if is_color(p)]
    mapping = {}
    for i, p in enumerate(colors):
        n = os.path.basename(p)
        dst = os.path.join(tdir, n)
        try:
            age_image(p, dst, 7000+i*37)
            stem = re.sub(r'\.\d{3}$', '', os.path.splitext(n)[0].lower())
            for k in {norm_key(n), stem}:
                mapping[k] = dst
        except Exception as e:
            print('  [WARN] age failed', n, str(e)[:80])
    universal = {}
    bases = {'light': (0.90, 0.87, 0.80), 'cool': (0.60, 0.69, 0.75),
             'warm': (0.72, 0.56, 0.40), 'dark': (0.17, 0.16, 0.14),
             'blue': (0.17, 0.30, 0.44)}
    for k, (j, b) in enumerate(bases.items()):
        up = os.path.join(tdir, 'universal_%s.png' % j)
        make_universal(up, b, 9100+k*97)
        universal[j] = up
    mapping['__universal__'] = universal
    mj = os.path.join(tdir, 'mapping.json')
    with open(mj, 'w', encoding='utf-8') as f:
        json.dump(mapping, f, ensure_ascii=False)
    stem = os.path.splitext(os.path.basename(item['main']))[0]
    out_fbx = os.path.join(item['dir'], stem+'_旧化.fbx')
    cmd = [BLENDER, '--background', '--disable-autoexec', '--python', BSCRIPT,
           '--', item['main'], mj, out_fbx]
    env = dict(os.environ, PYTHONIOENCODING='utf-8')
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, encoding='utf-8',
                           errors='replace', timeout=420, env=env)
    except subprocess.TimeoutExpired:
        return {'status': 'fail', 'reason': 'blender timeout'}
    txt = (r.stdout or '')+(r.stderr or '')
    m = re.search(r'RESULT_JSON\s+(\{.*\})', txt)
    if not m:
        tail = [l for l in txt.splitlines() if 'Error' in l or 'Traceback' in l or 'REPLACED' in l][-6:]
        return {'status': 'fail', 'reason': 'no RESULT_JSON', 'tail': tail}
    res = json.loads(m.group(1))
    ma = re.search(r'AGING_STATS\s+(\{.*\})', txt)
    st = json.loads(ma.group(1)) if ma else {}
    return {'status': 'ok', 'fbx': res['path'], 'faces': res['n_faces'],
            'colored_textures': len(mapping)-1,
            'replaced': st.get('textured', 0)+st.get('constant', 0),
            'aging': st}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--only', action='append', default=[])
    ap.add_argument('--limit', type=int, default=0)
    args = ap.parse_args()
    items = collect_models()
    if args.only:
        items = [x for x in items if any(k.lower() in (x['top']+x['name']).lower() for k in args.only)]
    if args.limit:
        items = items[:args.limit]
    print('MODELS', len(items))
    results = []
    for i, item in enumerate(items, 1):
        print('[%d/%d] %s / %s | main=%s' %
              (i, len(items), item['top'], item['name'],
               os.path.basename(item['main']) if item['main'] else '-'), flush=True)
        r = process(item)
        r.update({'top': item['top'], 'name': item['name'], 'dir': item['dir']})
        results.append(r)
        print('   ->', r['status'], r.get('reason', ''), r.get('faces', ''),
              'replaced=', r.get('replaced', ''), flush=True)
    if args.only and os.path.isfile(LOG):
        try:
            old = json.load(open(LOG, encoding='utf-8'))
            by = {(r['top'], r['name']): r for r in old}
            for r in results:
                by[(r['top'], r['name'])] = r
            results = [by[k] for k in sorted(by)]
        except Exception:
            pass
    with open(LOG, 'w', encoding='utf-8') as f:
        json.dump(results, f, ensure_ascii=False, indent=2)
    print('LOG', LOG)
    print('SUMMARY ok=%d skip=%d fail=%d' %
          (sum(1 for r in results if r['status'] == 'ok'),
           sum(1 for r in results if r['status'] == 'skip'),
           sum(1 for r in results if r['status'] == 'fail')))


if __name__ == '__main__':
    main()
