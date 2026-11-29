# Build What You Have

**Discover what you can build with the bricks you own.**

Demo for poster GEN-02 at WAIMLAp 2026: *Build What You Have: Applying an LLM Agent to Design with the Bricks You Own*.
It uses [BrickWright](https://github.com/AvaLovelace1/brickwright), unmodified, plus an inventory check and a local web interface.

[![The demo: a 36-brick inventory and a gallery of designs that fit it](docs/app.png)](docs/demo.mp4)

▶️ **[Watch the demo video](docs/demo.mp4)** (about 1 minute, no audio). It uses the sample photo. The dog shown at the end was generated earlier with Claude Sonnet (about 8 minutes); it is not part of the gallery or of the study results.

> **En español:** explora qué puedes armar con tus piezas de ladrillos. La galería, las instrucciones y la lectura por foto no necesitan cuenta ni claves. Generar diseños nuevos es **experimental**.

## Explore it (no account or API key needed)

You need [Git](https://git-scm.com/), [Python 3.12](https://www.python.org/downloads/) and [uv](https://docs.astral.sh/uv/getting-started/installation/).

```bash
git clone https://github.com/Gandy-Zinanyuca/build-what-you-have---Waimlap.git
cd build-what-you-have---Waimlap
uv venv .venv --python 3.12
```

Windows:

```powershell
uv pip install --python .venv/Scripts/python.exe -r requirements.txt
.venv/Scripts/python.exe demo/server.py
```

macOS / Linux (not tested yet):

```bash
uv pip install --python .venv/bin/python -r requirements.txt
.venv/bin/python demo/server.py
```

Then open <http://127.0.0.1:8765>:

1. **Gallery ("Designs").** 41 designs: 40 from the pilot and one early prototype ("Hand-built robot"). "I can build" shows the ones that fit your bricks. Open one to see the brick count and **layer-by-layer instructions**.

   **Which model made what:** the 40 pilot designs were generated with Claude Haiku 5.5. Claude Sonnet was the blind judge for recognition in the study, and it also generated the dog shown at the end of the video. The early prototype is not part of the pilot; it was designed in a Claude Opus 5.5 session.
2. **Your bricks ("My bricks").** Change quantities with + and −; the gallery filter updates. "Restore the 36 sample bricks" restores the sample collection and discards your current list.
3. **Read from a photo.** Upload `samples/fotos_piezas.jpg`, then click "Use this list". It detects 37 bricks: the 36 real ones plus one false positive (a fold in the cloth) that you remove with −. For your own photo, separate the bricks and shoot from above on a plain background.

## Generate new designs (experimental)

**Expect it to fail sometimes.** An LLM agent writes the position of every brick as code, then validates and repairs it. Attempts can take several minutes, and a run is stopped after 10 minutes.

You need [Claude Code](https://claude.com/claude-code) signed in (it uses your own plan and quota; no API key) and the LDraw parts library:

```bash
.venv/Scripts/python.exe tools/get_ldraw.py   # downloads ~147 MB into ./ldraw (macOS/Linux: .venv/bin/python)
cp .env.example .env                          # already points to ./ldraw
```

Restart the server, type a request ("a dog") and click "Design", or click "Surprise me" for three ideas.

Tips:

- Start with the 36-brick sample collection.
- Leave **"Use most of my bricks"** unchecked. It requires using at least 80% of your bricks. In our saved attempts with 132 and 262 bricks and this box checked, none finished.
- A larger inventory did not mean a bigger or better design.
- A design marked as valid passed structural and inventory checks. It may still not look like what you asked for, and physical stability is not checked.
- The default model is `haiku`. You can choose another with the `DEMO_MODEL` environment variable (for example `sonnet`). We have not evaluated this systematically, and it may use more of your quota.
- At most two requests run at the same time.

## Status

| Feature | Status |
|---|---|
| Editable brick list and independent recount (used ≤ owned) | Works |
| Gallery and layer-by-layer instructions | Works; runs offline once installed |
| Reading bricks from a photo | Works on the sample photo; calibrated on that single photo, not validated on others |
| "Take photo" button (webcam) | Not tested with a real camera |
| Generating a new design | Experimental: slow, and does not always finish |
| "Surprise me" (ideas) | Experimental: needs Claude Code |

## Study results and limitations

Pilot with one real collection of 36 bricks, Claude Haiku 5.5 and 10 requests per condition:

- Without the brick list, 0 of 10 designs fit the inventory. With the list, 40 of 40 did.
- Asking the agent to use more bricks raised usage but did not improve recognition (a model judge recognised 7 of 10 with the list only, and 6 of 10 in the conditions asking for more bricks).

Limitations: one collection, one model, 10 requests in English per condition; recognition was judged by a model, not by people; physical stability was not measured; the photo reader was calibrated on a single image. The live demo is not the same setup as the pilot, so these numbers do not describe how often it succeeds.

## Open questions

- Do **people** recognise the objects?
- Do the designs **hold together** when built?
- Do the results hold for other collections, requests and models?
- How do time, cost and quality change as the inventory grows?
- What works better: an agent repairing code, a fine-tuned brick model, or separating shape design from brick placement?
- Does photo reading work with other backgrounds and lighting?
- How can part of the build be left for children to finish?

Ideas and contributions are welcome: open an issue.

## Repository layout

| Path | Contents |
|---|---|
| `demo/server.py` | Local server |
| `demo/vision.py` | Reads bricks from a photo (OpenCV, no training) |
| `demo/bricks.py` | Brick count and layer instructions from LDraw files |
| `demo/index.html` | Interface |
| `designs/` | The 40 pilot designs and the early prototype |
| `samples/` | Sample photo with 36 bricks |
| `tools/` | LDraw download and demo recording (the recorder is Windows-only, needs Node.js 22+, Edge and ffmpeg, and **resets your brick list**) |
| `docs/` | Screenshot and demo video |

## Security

When you generate a design, an AI agent edits files and runs code **on your computer, without a sandbox**. Your request and brick list are sent to Anthropic through Claude Code. The server listens only on `127.0.0.1` and rejects requests coming from other websites. Do not expose it to a network; that would need, at least, authentication and an isolated container for each run.

## License and credits

The code in this repository is released under the [MIT License](LICENSE). Third-party components keep their own licenses: [BrickWright](https://github.com/AvaLovelace1/brickwright) and the [LDraw parts library](https://www.ldraw.org/) (used to render the design images; see its license terms).

LEGO® is a trademark of the LEGO Group, which does not sponsor or endorse this project.
