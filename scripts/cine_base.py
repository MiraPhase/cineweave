"""Local files, inventories and reproducible frame coordinates for Cineweave."""
from __future__ import annotations
import hashlib
import json
import math
import os
from pathlib import Path
import re
import subprocess as sp
from functools import lru_cache

import cv2 as cv
import numpy as np
from PIL import Image, ImageOps, ImageDraw

from cine_analyze import probe, number, thread_limit

PICTURES = {'.png', '.jpeg', '.jpg', '.bmp', '.tiff', '.tif', '.webp', '.avif', '.pic'}
MOVIES = {'.mov', '.mp4', '.m4v', '.webm', '.avi', '.mkv', '.mpg', '.mts', '.mxf', '.gif'}
DECODER = ['ffmpeg', '-hide_banner', '-v', 'error', '-nostdin', '-xerror', '-filter_threads', '1',
           '-protocol_whitelist', 'file,pipe', '-threads', str(thread_limit(2))]
cv.setNumThreads(thread_limit(2))


def ensure(cond, what):
    if not cond:
        raise ValueError(what)


def read_json(file):
    return json.loads(Path(file).read_text(encoding='utf-8-sig'))


def save_json(file, value):
    p = Path(file)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(value, ensure_ascii=False, allow_nan=False, indent=2) + '\n', encoding='utf-8')


def digest(path):
    with open(path, 'rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def full(base, src):
    path = Path(src).expanduser()
    if not path.is_absolute():
        path = Path(base) / path
    return path.resolve(strict=True)


def rel(file, base):
    try:
        return Path(os.path.relpath(Path(file).resolve(), Path(base).resolve())).as_posix()
    except ValueError:  # Different Windows drive
        return Path(file).resolve().as_posix()


def numeric(x, lo, hi, name):
    ensure(isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)
           and lo <= x <= hi, f'{name} requires a number in [{lo}, {hi}], got {x!r}')
    return x


def as_color(s):
    ensure(isinstance(s, str) and re.fullmatch(r'#[0-9a-fA-F]{6}', s), f'Invalid hex color: {s!r}')
    return tuple(bytes.fromhex(s[1:]))


def check_keys(data, allowed, name):
    ensure(isinstance(data, dict), f'{name} must be a JSON object')
    extra = set(data) - set(allowed.split())
    ensure(not extra, f'{name}: unexpected field(s) {sorted(extra)}')


def open_photo(p, matte=(240, 236, 227), bound=5000):
    with Image.open(p) as im:
        ensure(im.width * im.height <= 90_000_000, f'Please proxy large still {p} first')
        im.draft('RGB', (bound, bound))
        im.thumbnail((bound, bound), Image.Resampling.LANCZOS)
        im = ImageOps.exif_transpose(im)
        if 'A' in im.getbands() or 'transparency' in im.info:
            im = im.convert('RGBA')
            canvas = Image.new('RGB', im.size, matte)
            canvas.paste(im, mask=im.getchannel('A'))
            im = canvas
        return np.asarray(im.convert('RGB')).copy()


@lru_cache(maxsize=256)
def media_info(p):
    if p.suffix.lower() in PICTURES:
        with Image.open(p) as im:
            if not getattr(im, 'is_animated', False):
                w, h = im.size
                if im.getexif().get(274) in (5, 6, 7, 8):
                    w, h = h, w
                return dict(kind='image', width=w, height=h, audio=False)
            raise ValueError(f'Convert animated {p.suffix} to MP4 first: {p.name}')
    ensure(p.suffix.lower() in MOVIES, f'Unsupported media {p}')
    v, a, fmt = probe(p)
    w, h = int(v['width']), int(v['height'])
    sar = number(str(v.get('sample_aspect_ratio', '1:1')).replace(':','/'), 1)
    w = max(1, round(w * (sar if sar > 0 else 1)))
    rot = next((number(s['rotation']) for s in v.get('side_data_list', []) if 'rotation' in s),
               number(v.get('tags', {}).get('rotate')))
    if round(rot / 90) % 2:
        w, h = h, w
    duration = number(v.get('duration')) or number(fmt.get('duration'))
    ensure(duration > 0, f'Video duration unknown for {p}. Make a CFR proxy.')
    fps = number(v.get('avg_frame_rate')) or number(v.get('r_frame_rate'))
    return dict(kind='video', width=w, height=h, audio=bool(a), duration=duration, fps=fps,
                stream=v['index'], hdr=v.get('color_transfer') in ('smpte2084','arib-std-b67'))


def thumb(file, at, bound=384, *, strict=False):
    meta = media_info(file)
    if meta['kind'] == 'image':
        return open_photo(file, bound=bound)
    w, h = meta['width'], meta['height']
    k = min(1, bound / max(w, h))
    cmd = DECODER + ['-ss', str(at), '-i', str(file), '-map', '0:'+str(meta['stream']), '-frames:v','1',
                     '-vf',f'scale={max(1,round(w*k))}:{max(1,round(h*k))}:flags=area,setsar=1',
                     '-threads','1','-vcodec','png','-f','image2pipe','-']
    r = sp.run(cmd, capture_output=True, timeout=75)
    if not r.stdout and at > 0 and not strict:
        return thumb(file, 0., bound)
    if not r.stdout or r.returncode:
        raise ValueError(f'Cannot read {file}: {r.stderr.decode("utf8","replace")[:400]}')
    frame = cv.imdecode(np.frombuffer(r.stdout, np.uint8), cv.IMREAD_COLOR)
    return cv.cvtColor(frame, cv.COLOR_BGR2RGB)


def sheet(items, dest, cols=4, size=(284, 166)):
    """items yields (RGB image, ascii caption), using a bounded sheet per page."""
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    w, h = size
    page = []
    names = []
    def flush():
        rows = math.ceil(len(page) / cols)
        board = Image.new('RGB', (w*cols, (h+28)*rows), '#151517')
        d = ImageDraw.Draw(board)
        for j, (im, label) in enumerate(page):
            x, y = (j%cols)*w, (j//cols)*(h+28)
            board.paste(im,(x+(w-im.width)//2, y+(h-im.height)//2))
            d.text((x+7, y+h+5), label, fill='#ebdfc1')
        p = dest if not names else dest.with_name(f'{dest.stem}-{len(names)+1:02}.jpg')
        board.save(p, quality=92)
        names.append(p.name)
        page.clear()
    for a, label in items:
        im = Image.fromarray(a)
        im.thumbnail((w-4, h-4), Image.Resampling.LANCZOS)
        page.append((im.copy(), label))
        if len(page) == cols*6:
            flush()
    if page:
        flush()
    return names


def paths_from(inputs):
    def key(p):
        return [int(x) if x.isdigit() else x.casefold() for x in re.split('([0-9]+)', p.name)]
    seen = set()
    for item in inputs:
        p = Path(item).resolve(strict=True)
        candidates = sorted((e for e in p.iterdir() if e.is_file() and e.suffix.lower() in PICTURES|MOVIES),
                            key=key) if p.is_dir() else [p]
        for f in candidates:
            if f.resolve() not in seen:
                seen.add(f.resolve())
                yield f.resolve()


def catalog(inputs, out):
    """First/center/last samples guide the director. No automatic face/subject claim."""
    out = Path(out)
    data = {'format': 'cineweave.catalog.1', 'items': []}
    def rows():
        for j, p in enumerate(paths_from(inputs)):
            m = media_info(p)
            ident = f'm{j+1:03}'
            times = [0.] if m['kind']=='image' else [round(t*m['duration'],4) for t in (.12,.5,.85)]
            stats = []
            for t in times:
                a = thumb(p, t)
                v = cv.cvtColor(a, cv.COLOR_RGB2GRAY)
                stats.append(dict(time=t, luma=round(v.mean(),1), detail=round(cv.Laplacian(v,cv.CV_32F).var().item(),1),
                                  rgb=np.uint8(a.mean(axis=(0,1))).tolist()))
                yield a, f"{ident}    {m['width']}x{m['height']}     {t:.2f}s"
            data['items'].append(dict(id=ident, file=rel(p,out), sha256=digest(p), **m, samples=stats,
                                      origin='', rights='review', role='', note=''))
    data['sheets'] = sheet(rows(), out/'selects.jpg')
    ensure(data['items'], 'No supported files. Directories are scanned one level deep.')
    save_json(out/'catalog.json', data)
    return dict(count=len(data['items']), sheets=data['sheets'], catalog=str(out/'catalog.json'))
