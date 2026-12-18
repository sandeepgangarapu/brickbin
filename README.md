# Brick Bin

**The bricks you own, what you can build with them, and booklets to build it.**

A small personal web app:

- **Library:** every part you own, with a picture of each part, grouped by kind. Fix counts, mark pieces you still need to check, and export to Rebrickable.
- **Add from a photo:** the AI reads the photo twice, zooming into sections, and shows where the two reads disagree. You fix those rows, then add them to your library. A read takes a few minutes.
- **Ask:** "What can I build?" or "Can I build a dragon?". Plain code works out which saved designs fit your pieces, and the AI answers in plain words. If nothing fits, it offers to design one.
- **Design:** an AI agent builds a new model only from your pieces with [BrickWright](https://github.com/AvaLovelace1/brickwright). It is checked for floating parts, collisions, connection and your counts, then saved to your builds.
- **Booklets:** step-by-step instructions you can print. They show a picture per step with the new parts highlighted, the parts to add, and a full parts list.

The AI is your own **Codex** (ChatGPT plan) or **Claude Code** (Claude plan), signed in on the computer that runs the app. There are no API keys. Everything else (counting, matching, checking, pictures and booklets) is plain code and runs offline.

Based on [Build What You Have](https://github.com/Gandy-Zinanyuca/build-what-you-have---Waimlap) by Gandy Zinanyuca (MIT), whose README has the original study notes.

## Run it

You need Python 3.12 and [uv](https://docs.astral.sh/uv/). For asking, reading photos and designing, you also need [Codex](https://github.com/openai/codex) (`codex login`) or [Claude Code](https://claude.com/claude-code), signed in.

```bash
git clone https://github.com/sandeepgangarapu/brickbin.git
cd brickbin
uv venv .venv --python 3.12
uv pip install --python .venv/bin/python -r requirements.txt
.venv/bin/python tools/get_ldraw.py   # LDraw parts library, for pictures, booklets and designs
cp .env.example .env
.venv/bin/python demo/server.py       # then open http://127.0.0.1:8765
```

On Windows, use `.venv/Scripts/python.exe` instead of `.venv/bin/python`.

Try a build with the 36 sample pieces or choose **Start with an empty bin** before adding your own. Changes save automatically.

## Using Brick Bin

- **Bin** lets you search by number, size or colour. Tap a coloured stud to filter, then tap it again to clear it. Use **Review** to check uncertain counts or give an unidentified piece a part number.
- **Scan photo** works best with pieces spread out. Compare the suggested counts, adjust colours and quantities, and untick mistakes before adding the photo's pieces.
- **Ask** checks your saved builds. **Design it** starts a new design job. Both use your signed-in agent.
- **Builds** shows what fits now. Tap the die to pick a random build you can make from the current group. Open a model for a top view of each layer and a printable instruction booklet.

## Your data stays out of the repo

Everything personal lives in one folder, set by `BRICKS_HOME` (default: `./local`, which git ignores):

| Path | Contents |
|---|---|
| `inventory.json` | Your library. Each row has `part`, `color` (an LDraw colour code) and `qty`. Optional: `check`; `note`; and `desc` when `part` is `null` (a piece not identified yet). |
| `designs/` | Your saved builds (`records/<id>/` plus `designs.tsv`, one `title<TAB>id` per line) |
| `photos/` | Uploaded photos |
| `jobs/` | One folder per AI run, with its log; safe to delete |
| `cache/` | Part pictures, thumbnails and booklet pictures; safe to delete |
| `.env` | Settings for this copy. They override the repo's `.env`; see `.env.example`. |

## Using it from other devices

It is built for one person: it listens only on `127.0.0.1` and has no accounts. If you make it reachable from elsewhere, put your own login in front of it, because anyone who can open the page can start AI runs on your plan. Set `BRICKS_HOSTNAME` to the name you use; the app accepts requests only for that name and `127.0.0.1`, and it refuses form posts from other sites.

## How it works

| Piece | What it does | From |
|---|---|---|
| `demo/server.py` | Web server, library, jobs and agent runs | The original demo, extended |
| `demo/bricks.py` | Reads LDraw files, counts parts, checks them against your library, writes the brick list for the agent | The original demo; now any part and colour through BrickLayer |
| `demo/booklet.py` | Booklet steps and pictures, part pictures | New; drawn with BrickWright's CPU renderer |
| `demo/bw_cpu.py`, `demo/bin/brickwright` | Runs BrickWright with its CPU renderer, so the agent can render inside Codex's sandbox (no GPU there) | New, a thin wrapper |
| `demo/index.html` and `demo/static/` | Bin, Ask, Builds and print styles | HTML, CSS and JavaScript with no build step |
| `designs/` | 40 example designs and a prototype from the original study | The original demo |

- **Agent runs:** Codex runs with `--sandbox workspace-write` in a fresh folder for designs and photo reads (the reads save zoomed sections there), and `read-only` for answers. It uses `--ephemeral`, so runs stay out of your Codex history. Claude Code runs with only Read, Edit, Write and `brickwright external *` allowed.
- **Booklet steps:** these come from LDraw `0 STEP` markers when a design has them (new designs are asked to add them), or else one step per height level.

## Limits

- Photos of a heap always miss hidden pieces. Spread pieces out, and check the yellow rows before adding.
- Designs are checked for connection, not for physical strength. Tall single-stud towers are wobbly.
- A design takes several minutes and uses your plan's quota. One runs at a time, and a run stops after 15 minutes.

## Tests

Run `uv run --no-project --python .venv/bin/python python -m unittest discover -s tests` after setup. Tests use a temporary bin and never start an AI job.

## License

The app uses the [MIT licence](LICENSE). [Bricolage Grotesque](demo/fonts/OFL.txt) is bundled under the SIL Open Font License. BrickWright, BrickLayer and the [LDraw parts library](https://www.ldraw.org/) keep their own licences.
