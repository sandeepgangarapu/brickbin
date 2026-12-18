"""The BrickWright command line, drawing pictures with BrickWright's own CPU renderer.

BrickWright normally renders with the GPU. Inside an agent sandbox (Codex) the GPU is not
available, so `render`, `render-angle` and `finalize` would fail. This wrapper swaps in
the CPU renderer that ships with BrickWright; everything else is unchanged.

BrickWright renders in a child process started with "spawn", which re-imports this file
as `__mp_main__`, so the patch below also applies there.
"""
from pathlib import Path

from brickwright.cli import main
from brickwright.tools import rendering as R
from brickwright.tools import software_rendering as SR


def _build_mesh(record, build=None):
    R.build_ldraw(record, build)  # writes out/build.ldr next to where build.glb would go
    return record.mesh_path


def _mesh2png(glb, png):
    SR.render_views(Path(glb).with_suffix(".ldr"), png)


def _render_angle(record, azimuth, elevation, out_path):
    R.build_ldraw(record)
    return SR.render_angle(record.ldr_path, azimuth, elevation, out_path)


R.build_mesh = _build_mesh
R.mesh2png = _mesh2png
R._render_angle = _render_angle

if __name__ == "__main__":
    main()
