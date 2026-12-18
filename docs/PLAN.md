# Plan and status

The goal: one person, one brick library, one private web page. Anyone can clone the repo and run their own copy, and nothing personal lives in the repo.

## Done

- **Code and data are separate.** Everything personal is in `BRICKS_HOME`; the repo ships only code and examples.
- **Library.** Part pictures, groups by kind, "check" flags, pieces not yet identified, and a Rebrickable CSV export.
- **Booklets.** One picture per step, with new parts highlighted and the same framing on every step, plus the parts to add at each step and a full parts list. Pictures use BrickWright's CPU renderer, so no GPU or extra app is needed.
- **Codex as the agent,** with a sandbox per run. `demo/bw_cpu.py` swaps BrickWright's GPU renderer for its CPU renderer, because Codex's sandbox has no GPU. Claude Code still works.
- **Ask box.** Plain code works out which saved designs fit now and which are a few pieces short; the AI writes the answer and can suggest new designs.
- **Add from photos.** Two independent reads (one by grid, one by colour) are compared, and the user reviews the rows where they disagree.

## Ideas for later

- Send single loose pieces to Brickognize for a part number.
- Match against official sets with Rebrickable's downloadable data.
- A physical stability check. BrickGPT's needs Gurobi and handles only plain bricks.
- LPub3D for fancier booklets.

## Known limits

- **Photos of a heap.** Even zoomed-in reads miss hidden pieces and confuse similar parts, so the review step is required.
- **Usage.** A design uses your plan's quota; one runs at a time.
