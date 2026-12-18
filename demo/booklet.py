"""Step-by-step booklets and part pictures, drawn with BrickWright's CPU renderer.

No GPU and no extra apps are needed. Steps come from the LDraw `0 STEP` markers when a
design has them; otherwise there is one step per height level, like the layer viewer.
"""
import html
import threading
from collections import Counter
from pathlib import Path

import numpy as np
from brickwright.tools import software_rendering as SR

import bricks as B

AZIMUTH, ELEVATION = 215, 30  # camera in front of the model and to one side, looking down (the renderer's 0 is the back)
_lock = threading.Lock()  # one render at a time; the part library cache is shared
_library = {}


def _lib(path):
    if path not in _library:
        _library[path] = SR.PartLibrary.find(path)
    return _library[path]


def parts(text):
    """(part, colour) of every placed part, in file order."""
    out = []
    for line in text.splitlines():
        t = line.split()
        if len(t) >= 15 and t[0] == "1":
            out.append((t[14].lower().removesuffix(".dat"), int(t[1])))
    return out


def step_groups(text):
    """Indices of the parts added at each step."""
    groups, current, n = [], [], 0
    for line in text.splitlines():
        t = line.split()
        if len(t) >= 15 and t[0] == "1":
            current.append(n)
            n += 1
        elif t[:2] in (["0", "STEP"], ["0", "ROTSTEP"]) and current:
            groups.append(current)
            current = []
    if current:
        groups.append(current)
    if len(groups) > 1:
        return groups
    bricks = B.parse_ldr(text)
    if len(bricks) != n:
        return [list(range(n))]
    levels = sorted({b["level"] for b in bricks})
    return [[i for i, b in enumerate(bricks) if b["level"] == k] for k in levels]


def _white(rgba):
    """Put a drawing on a white background."""
    a = rgba[..., 3:4].astype(np.float32) / 255
    return (rgba[..., :3].astype(np.float32) * a + 255 * (1 - a)).astype(np.uint8)


def _save(rgb, path, box=None):
    if box is not None:
        top, bottom, left, right = box
        rgb = rgb[top:bottom, left:right]
    tmp = path.with_suffix(".tmp.png")
    SR._write_png(tmp, np.ascontiguousarray(rgb))
    tmp.replace(path)


def _box(rgba, margin=8):
    """The area that has something drawn in it, plus a margin."""
    rows, cols = np.nonzero(rgba[..., 3])
    if not len(rows):
        return None
    h, w = rgba.shape[:2]
    return (max(rows.min() - margin, 0), min(rows.max() + margin + 1, h),
            max(cols.min() - margin, 0), min(cols.max() + margin + 1, w))


def _draw(vertices, colors, size):
    return SR._rasterize((vertices, colors), SR.angle_to_view_dir(AZIMUTH, ELEVATION), SR.angle_up(ELEVATION), size)


def render_booklet(ldr_path, groups, out_dir, library, size=560):
    """Write 0.png (the finished model) and one picture per step (1.png, 2.png, ...).

    Every picture is framed on the finished model, so the scale stays the same from step
    to step. Parts from earlier steps are drawn paler, so the new ones stand out.
    """
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    with _lock:
        mesh = SR.load_mesh(ldr_path, _lib(library))
        every = np.concatenate(mesh.part_vertices).reshape(-1, 3)
        frame = np.stack([np.repeat(every.min(0)[None], 3, 0), np.repeat(every.max(0)[None], 3, 0)])
        clear = np.zeros((2, 4))  # two invisible, zero-size triangles that fix the framing
        cover = _draw(*mesh.combined(), size)
        shots = []
        done = []
        for group in groups:
            old = set(done)
            done += group
            colors = []
            for i in done:
                c = mesh.part_colors[i].copy()
                if i in old:
                    c[:, :3] = c[:, :3] * 0.45 + 0.55
                colors.append(c)
            vertices = np.concatenate([mesh.part_vertices[i] for i in done] + [frame])
            shots.append(_draw(vertices, np.concatenate(colors + [clear]), size))
    box = _box(shots[-1])  # the last step shows the whole model, in the shared framing
    for k, shot in enumerate(shots, 1):
        _save(_white(shot), out_dir / f"{k}.png", box)
    # The server treats the cover as the completion marker for the whole booklet.
    _save(_white(cover), out_dir / "0.png", _box(cover))


def render_cover(ldr_path, path, library):
    path.parent.mkdir(parents=True, exist_ok=True)
    with _lock:
        if path.exists():
            return
        drawing = _draw(*SR.load_mesh(ldr_path, _lib(library)).combined(), 480)
        _save(_white(drawing), path, _box(drawing))


def render_part(part, color, path, library, size=320):
    """A picture of one part in one colour."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with _lock:
        if path.exists():
            return
        _render_part(part, color, path, library, size)


def _render_part(part, color, path, library, size):
    ldr = path.with_suffix(".ldr")
    ldr.write_text(f"1 {color} 0 0 0 1 0 0 0 1 0 0 0 1 {part}.dat\n")
    try:
        mesh = SR.load_mesh(ldr, _lib(library))
        if mesh.missing:
            raise FileNotFoundError(part)
        drawing = _draw(*mesh.combined(), size)
        _save(_white(drawing), path, _box(drawing, 4))
    finally:
        ldr.unlink(missing_ok=True)


def page(rid, title, text):
    """The booklet as one printable HTML page. Pictures load from /booklet/<rid>/<n>.png."""
    items, groups = parts(text), step_groups(text)
    e = html.escape

    def chips(counter):
        return "".join(
            f'<li><img src="/part/{e(p)}/{c}.png?v=2" alt=""><b>{n}×</b> '
            f'<span>{e(B.part_name(p))}<br><small>{e(B.COLORS.get(c, (str(c),))[0])}</small></span></li>'
            for (p, c), n in sorted(counter.items(), key=lambda kv: (-kv[1], kv[0][0]))
        )

    steps = "".join(
        f'<section id="step-{k}" class="step"><header><h2>Step {k}</h2>'
        f'<p>Add {len(group)} {"piece" if len(group) == 1 else "pieces"}</p></header>'
        f'<ul class="add">{chips(Counter(items[i] for i in group))}</ul>'
        f'<img class="shot" src="/booklet/{rid}/{k}.png" alt="The model after step {k}"></section>'
        for k, group in enumerate(groups, 1)
    )
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{e(title)} | Brick Bin booklet</title>
<link rel="icon" href="/static/bin.svg">
<link rel="stylesheet" href="/static/base.css">
<link rel="stylesheet" href="/static/booklet.css">
</head><body>
<nav aria-label="Booklet">
 <a href="/" aria-label="Brick Bin"><img src="/static/bin.svg" alt=""><span>Brick Bin</span></a>
 <a href="#parts">Parts</a><a href="#step-1">Steps</a>
 <button class="btn yellow" onclick="print()" disabled>Drawing…</button>
</nav>
<div class="cover">
<h1>{e(title)}</h1>
<p class="cover-line"><span>{len(items)} pieces</span>{len(groups)} steps</p>
<img class="shot" src="/booklet/{rid}/0.png" alt="The finished model"></div>
<section class="list" id="parts"><h2>Gather the pieces</h2><ul>{chips(Counter(items))}</ul></section>
{steps}
<script>
window.addEventListener('load', () => {{
 const button = document.querySelector('nav button');
 if ([...document.images].some(img => !img.naturalWidth)) {{
   button.textContent = 'Reload pictures';
   button.onclick = () => location.reload();
 }} else {{
   button.textContent = 'Print or save PDF';
 }}
 button.disabled = false;
}});
</script>
</body></html>"""
