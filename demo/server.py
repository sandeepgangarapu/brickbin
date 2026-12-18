"""Brick Bin: your brick library, what you can build with it, and step-by-step booklets.

Listens on 127.0.0.1 only. Your data lives in BRICKS_HOME (default ./local), never in the repo.
To use it from other devices, put your own login in front of it and set BRICKS_HOSTNAME.
"""
import csv, io, json, os, re, shutil, subprocess, sys, threading, time, uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from PIL import Image, ImageOps

import bricks as B
import booklet as K

DEMO = Path(__file__).resolve().parent
ROOT = DEMO.parent
DESIGNS = ROOT / "designs"  # example designs that ship with the repo


def read_env(path):
    """KEY=value lines of a .env file (values are never logged)."""
    values = {}
    if path.exists():
        for line in path.read_text(encoding="utf8").splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                name, value = line.split("=", 1)
                values[name.strip()] = value.strip().strip('"')
    return values


CONF = read_env(ROOT / ".env")
HOME = Path(os.environ.get("BRICKS_HOME") or CONF.get("BRICKS_HOME") or ROOT / "local").expanduser()
CONF.update(read_env(HOME / ".env"))
CONF.update({k: v for k, v in os.environ.items() if k.startswith(("BRICKS_", "LDRAW_", "DEMO_"))})

INV_FILE = HOME / "inventory.json"
MINE = HOME / "designs"  # your saved builds: records/<id>/ and designs.tsv (title<TAB>id)
JOBS = HOME / "jobs"
PHOTOS = HOME / "photos"
CACHE = HOME / "cache"
LDRAW = ROOT / CONF.get("LDRAW_LIBRARY_PATH", "ldraw")
PORT = int(CONF.get("BRICKS_PORT") or CONF.get("DEMO_PORT") or 8765)
HOSTNAME = CONF.get("BRICKS_HOSTNAME", "")  # public name when served behind a login proxy

EXE = shutil.which("brickwright", path=str(Path(sys.executable).parent)) or "brickwright"
CODEX, CLAUDE = shutil.which("codex"), shutil.which("claude")
AGENT = CONF.get("BRICKS_AGENT") or ("codex" if CODEX else "claude" if CLAUDE else "")
MODEL = CONF.get("BRICKS_MODEL") or CONF.get("DEMO_MODEL") or ""
FAST_MODEL = CONF.get("BRICKS_FAST_MODEL") or MODEL
EFFORT = CONF.get("BRICKS_EFFORT", "medium")
TIMEOUT = int(CONF.get("BRICKS_TIMEOUT", 900))
GRACE = 20  # seconds to wait for the agent after the design is finalized
ID_RE = re.compile(r"^[\w-]{5,120}$")
PART_RE = re.compile(r"^[a-z0-9][\w.-]{0,39}$")
REBRICKABLE_COLOR = {353: 1050, 57: 182}  # LDraw code -> Rebrickable id where they differ

EXAMPLES = ["pedidos.tsv", "pedidos_b.tsv", "pedidos_c.tsv", "pedidos_d.tsv"]
NAMES = {"a small robot": "Robot", "a bench": "Bench", "a dog": "Dog", "a house": "House", "a tree": "Tree",
         "a bridge": "Bridge", "a boat": "Boat", "a flower": "Flower", "a tower": "Tower", "a table": "Table"}

designs, records, jobs = {}, {}, {}
lock = threading.Lock()
design_slots = threading.Semaphore(1)  # one design at a time: they are long and use your plan
quick_slots = threading.Semaphore(3)
booklet_locks = {}


# ---------- designs ----------

def add_design(rid, path, title, group):
    ldr = path / "out" / "build.ldr"
    if not ldr.exists():
        return None
    pieces = B.parse_ldr(ldr.read_text(encoding="utf8"))
    designs[rid] = {"id": rid, "title": title, "group": group, "bricks": pieces, "count": B.count(pieces)}
    records[rid] = path
    return designs[rid]


def load_designs():
    for tsv in EXAMPLES:
        for line in (DESIGNS / tsv).read_text(encoding="utf8").splitlines():
            prompt, rid = line.split("\t")[:2]
            add_design(rid, DESIGNS / "records" / rid, NAMES.get(prompt, prompt), "Examples")
    proto = "20261108-175051-a-small-robot-with-51e27d2c"
    add_design(proto, DESIGNS / "records" / proto, "Hand-built robot", "Examples")
    tsv = MINE / "designs.tsv"
    for line in tsv.read_text(encoding="utf8").splitlines() if tsv.exists() else []:
        if "\t" in line:
            title, rid = line.split("\t")[:2]
            add_design(rid, MINE / "records" / rid, title, "My builds")


def save_design(record, title):
    """Keep a finished design in BRICKS_HOME/designs."""
    rid = record.name
    target = MINE / "records" / rid
    if not target.exists():
        shutil.copytree(record, target, ignore=shutil.ignore_patterns("diagnostics", "connectivity", "snapshots", "*.glb"))
    with open(MINE / "designs.tsv", "a", encoding="utf8") as f:
        f.write(f"{title}\t{rid}\n")
    return add_design(rid, target, title, "My builds")


# ---------- library ----------

def sample_inventory():
    return [{"part": p, "color": c, "qty": q} for p, c, q in B.DEFAULT_INVENTORY]


def load_inventory():
    if INV_FILE.exists():
        return json.loads(INV_FILE.read_text(encoding="utf8"))
    return sample_inventory()


def save_inventory(rows):
    HOME.mkdir(parents=True, exist_ok=True)
    tmp = INV_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(rows, indent=1, ensure_ascii=False), encoding="utf8")
    tmp.replace(INV_FILE)


def inv_map(rows):
    out = {}
    for r in rows:
        if r["qty"] > 0 and r.get("part"):
            out[(r["part"], r["color"])] = out.get((r["part"], r["color"]), 0) + r["qty"]
    return out


def validate_rows(rows):
    """Rows are {part, color, qty} plus optional note, check (needs a second look) and desc.
    part may be null for a piece that is not identified yet; then desc says what it looks like."""
    clean = []
    for r in rows:
        part = str(r["part"]).strip().lower() if r.get("part") else None
        color, qty = int(r["color"]), int(r["qty"])
        if part and not B.known_part(part):
            raise ValueError(f"unknown part number {part}")
        if color not in B.COLORS or not 0 <= qty <= 5000:
            raise ValueError("bad colour or quantity")
        row = {"part": part, "color": color, "qty": qty}
        for key, size in (("desc", 120), ("note", 300)):
            if r.get(key):
                row[key] = str(r[key])[:size]
        if not part and not row.get("desc"):
            raise ValueError("a piece without a part number needs a description")
        if r.get("check"):
            row["check"] = True
        clean.append(row)
    return clean


def merge_rows(rows, new):
    """Add new pieces to the library: same part and colour adds up, the rest is appended."""
    rows = [dict(r) for r in rows]
    for n in new:
        same = next((r for r in rows if n["part"] and r.get("part") == n["part"] and r["color"] == n["color"]), None)
        if same:
            same["qty"] += n["qty"]
            same["check"] = same.get("check") or n.get("check") or None
            if not same["check"]:
                same.pop("check")
        else:
            rows.append(n)
    return rows


def rebrickable_csv(rows):
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["Part", "Color", "Quantity"])
    for (part, color), qty in sorted(inv_map(rows).items()):
        w.writerow([part, REBRICKABLE_COLOR.get(color, color), qty])
    return buf.getvalue().encode("utf8")


# ---------- the AI agent (Codex or Claude Code, signed in with your own plan) ----------

def child_env():
    """Environment for the agent: your plan's sign-in, never an API key; our brickwright first on PATH."""
    env = {k: v for k, v in os.environ.items()
           if not k.startswith(("CLAUDE", "ANTHROPIC")) and k not in ("OPENAI_API_KEY", "CODEX_API_KEY")}
    path = [str(DEMO / "bin"), str(Path(sys.executable).parent), env.get("PATH", "")]
    env.update(PATH=os.pathsep.join(path), BRICKS_PYTHON=sys.executable, LDRAW_LIBRARY_PATH=str(LDRAW),
               PYTHONUTF8="1", PYTHONIOENCODING="utf8")
    return env


def agent_cmd(folder, *, write=False, images=(), fast=False, schema=None, effort=None):
    """Command line for one agent run. The task goes in on stdin; the reply lands in folder/answer.txt."""
    model = FAST_MODEL if fast else MODEL
    if AGENT == "codex":
        cmd = [CODEX, "exec", "--skip-git-repo-check", "--ephemeral", "-C", str(folder),
               "-s", "workspace-write" if write else "read-only",
               "-c", f"model_reasoning_effort={effort or ('low' if fast else EFFORT)}", "-o", str(folder / "answer.txt")]
        if model:
            cmd += ["-m", model]
        if schema:
            (folder / "schema.json").write_text(json.dumps(schema), encoding="utf8")
            cmd += ["--output-schema", str(folder / "schema.json")]
        for image in images:
            cmd += ["-i", str(image)]
        return cmd + ["-"]
    cmd = [CLAUDE, "-p", "--no-session-persistence", "--strict-mcp-config", "--output-format", "text"]
    if model:
        cmd += ["--model", model]
    tools = ["Read"] + (["Edit", "Write", "Bash(brickwright external *)"] if write else [])
    return cmd + ["--allowedTools", *tools]


def friendly(text):
    """Turn a technical error into a readable one."""
    low = " ".join(text.lower().split())
    if "hit your" in low or "usage limit" in low or "limit reached" in low:
        return "You reached your plan's usage limit. Try again after it resets."
    if "not logged in" in low or "/login" in low or "codex login" in low or "authentication" in low:
        return f"{AGENT or 'The AI'} is not signed in on this computer."
    if "rate limit" in low or "overloaded" in low:
        return "The service is busy. Try again in a moment."
    return None


def is_finalized(record):
    try:
        return json.loads((record / "meta.json").read_text(encoding="utf8")).get("finalized") is True
    except (OSError, ValueError):
        return False


def stop_tree(proc):
    if os.name == "nt":
        subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True)
    else:
        proc.kill()


def run_agent(cmd, folder, task, env, timeout=TIMEOUT, record=None):
    """Run the agent; stop it if it hangs, or once the design is finalized and it does not exit."""
    limit = time.time() + timeout
    done_at = None
    (folder / "task.txt").write_text(task, encoding="utf8")
    answer = folder / "answer.txt"
    with open(folder / "task.txt", encoding="utf8") as stdin, open(folder / "run.log", "w", encoding="utf8") as log, \
            open(answer if AGENT != "codex" else os.devnull, "w", encoding="utf8") as out:
        proc = subprocess.Popen(cmd, cwd=str(folder), env=env, stdin=stdin, stdout=out if AGENT != "codex" else log,
                                stderr=log, encoding="utf8", errors="replace")
        while proc.poll() is None:
            now = time.time()
            if now > limit:
                stop_tree(proc)
                raise subprocess.TimeoutExpired(cmd, timeout)
            if record is not None and done_at is None and is_finalized(record):
                done_at = now
            if done_at is not None and now - done_at > GRACE:
                stop_tree(proc)
                proc.wait(timeout=20)
                break
            time.sleep(1)
    return proc


def ask_json(folder, task, *, fast=False, images=(), schema=None, timeout=300, write=False, effort=None):
    """One agent run that must reply with JSON. Read-only unless write (then only inside folder)."""
    folder.mkdir(parents=True, exist_ok=True)
    cmd = agent_cmd(folder, fast=fast, images=images, schema=schema, write=write, effort=effort)
    proc = run_agent(cmd, folder, task, child_env(), timeout)
    text = (folder / "answer.txt").read_text(encoding="utf8", errors="replace") if (folder / "answer.txt").exists() else ""
    match = re.search(r"[\[{].*[\]}]", text, re.S)
    if not match:
        log = (folder / "run.log").read_text(encoding="utf8", errors="replace")
        raise RuntimeError(friendly(log + text) or f"The AI gave no answer (code {proc.returncode}).")
    return json.loads(match[0])


def new_job(kind, **fields):
    jid = time.strftime("%m%d-%H%M%S-") + uuid.uuid4().hex[:4]
    jobs[jid] = {"id": jid, "kind": kind, "status": "queued", "created": time.time(), **fields}
    return jid


# ---------- designing something new ----------

TASK = """Create a brick model with BrickWright for one request. Work only on this file: {build}. Do not read or change any other project file.
build.py already contains a test named "inventory" that reports bricks over the limit and bricks still available: keep that test, do not weaken it, and repair the build when it fails.

Run these commands exactly as shown, one per shell call, without cd or export:
- Read instructions once: brickwright external instructions
- Check: brickwright external validate {rid}
- Picture: brickwright external render {rid}   (then look at {png})
- Finish: brickwright external finalize {rid}

Request and allowed bricks:
{prompt}

Follow the BrickWright instructions: edit build.py, validate, repair, render, finalize.
The build must be recognizable as the requested object, not just a stack of bricks: give it the object's real proportions (e.g. a table needs a flat wide top and legs, not a tall tower) and check the picture for this before finalizing.
Mark the building steps for the instruction booklet: after the parts of each stage someone would build in one go (usually one layer), call add_step() on the build.
Use at most 12 validate calls. If the build is still not connected after 6 validate calls, simplify its SHAPE while keeping it recognizable (fewer bricks, but still proportioned like the object), not by stacking everything into one tall column. Always finish with finalize."""


def run_design(jid, request, rows, min_bricks):
    job = jobs[jid]
    with design_slots:
        job.update(status="running", started=time.time())
        folder = JOBS / jid
        folder.mkdir(parents=True, exist_ok=True)
        prompt = f"{request}. " + B.inventory_prompt(rows, min_bricks)
        env = {**child_env(), "BRICKWRIGHT_RECORDS_DIR": str(folder)}
        try:
            subprocess.run([EXE, "external", "init", prompt], cwd=str(folder), env=env, capture_output=True, timeout=60, check=True)
            record = next(folder.glob("*/build.py")).parent
            rid = record.name
            build_py = record / "build.py"
            build_py.write_text(B.add_inventory_test(build_py.read_text(encoding="utf8"), rows, min_bricks), encoding="utf8")
            task = TASK.format(build=build_py, rid=rid, png=record / "out" / "build.png", prompt=prompt)
            proc = run_agent(agent_cmd(folder, write=True), folder, task, env, record=record)
            if not (record / "out" / "build.ldr").exists() or not is_finalized(record):
                text = (folder / "run.log").read_text(encoding="utf8", errors="replace")
                job.update(status="failed", error=friendly(text) or f"No finished design (code {proc.returncode}). See {folder / 'run.log'}")
                return
            data = json.loads((record / "meta.json").read_text(encoding="utf8"))
            data["demo_title"] = request
            (record / "meta.json").write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf8")
            title = request[:1].upper() + request[1:60]
            d = add_design(rid, record, title, "Not saved")
            result = B.check(d["count"], inv_map(rows))
            if result["ok"]:
                with lock:
                    d = save_design(record, title)
            job.update(status="done" if result["ok"] else "rejected", design=rid, check=result, valid=data.get("status") == "valid")
        except subprocess.TimeoutExpired:
            job.update(status="failed", error="The run took too long and was stopped.")
        except Exception as exc:
            job.update(status="failed", error=f"Unexpected error: {type(exc).__name__}: {exc}"[:300])
        finally:
            job["ended"] = time.time()


def start_design(request, use_most=False):
    rows = load_inventory()
    total = sum(r["qty"] for r in rows if r.get("part"))
    min_bricks = int(total * .8) if use_most else None
    jid = new_job("design", request=request)
    threading.Thread(target=run_design, args=(jid, request, rows, min_bricks), daemon=True).start()
    return jobs[jid]


# ---------- asking in plain words ----------

ASK = """You help someone decide what to build from the building bricks they own.

Their pieces:
{inventory}

Saved designs they can build right now (id: title, pieces used):
{ready}

Saved designs they could build with a few more pieces (id: title, what is missing):
{near}

Their question: {question}

Answer in plain, friendly English, in at most 120 words. Use plain text without Markdown. Call saved designs by their titles, never by their ids.
Put the ids of the saved designs you recommend in "designs": the app shows them as pictures under your answer.
If they ask for something that no saved design covers, or for new ideas, say so and put up to 3 short objects to design from their pieces in "suggest" (for example "a small sailboat"). Otherwise leave "suggest" empty.
Do not run any commands. Reply with only the JSON object."""

ASK_SCHEMA = {"type": "object", "additionalProperties": False, "required": ["answer", "designs", "suggest"],
              "properties": {"answer": {"type": "string"}, "designs": {"type": "array", "items": {"type": "string"}},
                             "suggest": {"type": "array", "items": {"type": "string"}}}}


def fits(rows, near_limit=6):
    """Saved designs you can build now, and those a few pieces short."""
    inv = inv_map(rows)
    ready, near = [], []
    with lock:
        items = list(designs.values())
    for d in items:
        result = B.check(d["count"], inv)
        short = sum(m["need"] - m["have"] for m in result["missing"])
        if result["ok"]:
            ready.append((d, result))
        elif short <= near_limit:
            near.append((d, result, short))
    near.sort(key=lambda x: x[2])
    return ready, near


def run_ask(jid, question):
    job = jobs[jid]
    with quick_slots:
        job.update(status="running", started=time.time())
        try:
            rows = load_inventory()
            ready, near = fits(rows)
            name = lambda p: B.part_name(p) if B.known_part(p) else p
            ready_txt = "\n".join(f"- {d['id']}: {d['title']}, {r['used']} pieces" for d, r in ready) or "(none)"
            near_txt = "\n".join(
                f"- {d['id']}: {d['title']}, missing " + "; ".join(
                    f"{m['need'] - m['have']} x {name(m['part'])} {B.COLORS.get(m['color'], ('?',))[0]}" for m in r["missing"])
                for d, r, _ in near[:12]) or "(none)"
            task = ASK.format(inventory=B.inventory_prompt(rows), ready=ready_txt, near=near_txt, question=question)
            reply = ask_json(JOBS / jid, task, fast=True, schema=ASK_SCHEMA)
            ids = [i for i in reply.get("designs", []) if i in designs][:8]
            suggest = [" ".join(str(s).split())[:60] for s in reply.get("suggest", []) if str(s).strip()][:3]
            job.update(status="done", answer=str(reply.get("answer", ""))[:2000], designs=ids, suggest=suggest)
        except Exception as exc:
            job.update(status="failed", error=str(exc)[:300] or type(exc).__name__)
        finally:
            job["ended"] = time.time()


# ---------- reading a photo ----------

PHOTO = """Count the building bricks and pieces in the attached photo{where}.
{how}
Small pieces are easy to miss at full size. Cut the photo ({photo}) into enlarged, slightly overlapping sections with
Python and PIL (use the interpreter at {python}), save them in the current folder, and look at each one. Count a piece in the section
that holds its centre, so it is counted once. Hidden pieces you cannot see do not count.
For each kind of piece give its LDraw/BrickLink part number (for example 3001 = Brick 2 x 4, 3020 = Plate 2 x 4,
3023 = Plate 1 x 2, 3069b = Tile 1 x 2, 3040b = Slope 45 2 x 1, 4073 = Plate 1 x 1 Round), its colour, and how many you see.
Use only these colour names: {colors}.
If you cannot tell the part number, use "" and describe the piece in "desc". Use "sure" for how certain you are.
Count every piece exactly once. Reply with only the JSON object."""

HOW = ["Work across the photo in a grid, left to right and top to bottom, so you see every area.",
       "Work colour by colour: find every piece of one colour, then the next colour."]

PHOTO_SCHEMA = {"type": "object", "additionalProperties": False, "required": ["pieces"], "properties": {"pieces": {
    "type": "array", "items": {"type": "object", "additionalProperties": False,
                               "required": ["part", "color", "qty", "sure", "desc"],
                               "properties": {"part": {"type": "string"}, "color": {"type": "string"},
                                              "qty": {"type": "integer"}, "desc": {"type": "string"},
                                              "sure": {"type": "string", "enum": ["high", "medium", "low"]}}}}}}


def clean_read(pieces):
    """Turn one read of the photo into {(part, colour, desc): row}."""
    out = {}
    for p in pieces:
        part = str(p.get("part") or "").strip().lower().removesuffix(".dat")
        color = B.color_code(p.get("color", ""))
        desc = " ".join(str(p.get("desc") or "").split())[:120]
        qty = max(0, int(p.get("qty") or 0))
        if not qty:
            continue
        if part and not B.known_part(part):
            desc, part = f"part {part}? {desc}".strip(), ""
        sure = p.get("sure", "")
        if color is None:  # a colour name we do not know: keep it in the description and ask to check
            desc, color, sure = f"{p.get('color')}: {desc}".strip(": "), 71, "low"
        key = (part or None, color, "" if part else desc.lower())
        row = out.setdefault(key, {"part": part or None, "color": color, "qty": 0, "desc": desc, "sure": sure})
        row["qty"] += qty
    return out


def reconcile(a, b):
    """Two reads of the same photo, side by side. Every disagreement is marked to check.
    When both reads see a piece but count differently, the smaller count is kept."""
    rows = []
    for key in list(a) + [k for k in b if k not in a]:
        ra, rb = a.get(key), b.get(key)
        qa, qb = (ra or {}).get("qty", 0), (rb or {}).get("qty", 0)
        base = dict(ra or rb)
        unsure = not base["part"] or "low" in ((ra or {}).get("sure"), (rb or {}).get("sure"))
        base.update(a=qa, b=qb, qty=min(qa, qb) or max(qa, qb), check=qa != qb or unsure, name=B.part_name(base["part"]) if base["part"] else "")
        base.pop("sure", None)
        rows.append(base)
    rows.sort(key=lambda r: (not r["check"], r["part"] is None, r["name"]))
    return rows


def run_photo(jid, photo):
    job = jobs[jid]
    with quick_slots:
        job.update(status="running", started=time.time())
        try:
            colors = ", ".join(sorted({v[0] for v in B.COLORS.values()}))
            where = f" ({photo})" if AGENT != "codex" else ""
            results = [None, None]

            def read(i):
                task = PHOTO.format(where=where, how=HOW[i], colors=colors, photo=photo, python=sys.executable)
                try:
                    reply = ask_json(JOBS / jid / "ab"[i], task, images=[photo], schema=PHOTO_SCHEMA, timeout=1200,
                                     write=AGENT == "codex", effort=CONF.get("BRICKS_PHOTO_EFFORT", "high"))
                    results[i] = clean_read(reply["pieces"])
                except Exception as exc:
                    results[i] = exc

            threads = [threading.Thread(target=read, args=(i,)) for i in (0, 1)]
            for t in threads:
                t.start()
            for t in threads:
                t.join()
            good = [r for r in results if not isinstance(r, Exception)]
            if not good:
                raise results[0]
            rows = reconcile(good[0], good[1] if len(good) > 1 else {})  # one read only: check everything
            job.update(status="done", rows=rows, reads=len(good), photo=photo.name,
                       count=sum(r["qty"] for r in rows))
        except Exception as exc:
            job.update(status="failed", error=str(exc)[:300] or type(exc).__name__)
        finally:
            job["ended"] = time.time()


def save_photo(raw):
    im = ImageOps.exif_transpose(Image.open(io.BytesIO(raw))).convert("RGB")
    im.thumbnail((2400, 2400))
    PHOTOS.mkdir(parents=True, exist_ok=True)
    path = PHOTOS / (time.strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:4] + ".jpg")
    im.save(path, "JPEG", quality=90)
    return path


# ---------- pictures ----------

def thumb(rid):
    """Use the booklet camera, even before someone opens the booklet."""
    cover = CACHE / "booklets" / rid / "0.png"
    if cover.is_file():
        return cover.read_bytes()
    target = CACHE / "covers" / f"{rid}.png"
    if not target.is_file():
        K.render_cover(records[rid] / "out" / "build.ldr", target, LDRAW)
    return target.read_bytes()


def part_png(part, color):
    target = CACHE / "parts-320" / f"{part}-{color}.png"
    if not target.exists():
        K.render_part(part, color, target, LDRAW)
    return target.read_bytes()


def booklet_png(rid, n):
    folder = CACHE / "booklets" / rid
    with lock:
        rlock = booklet_locks.setdefault(rid, threading.Lock())
    with rlock:
        if not (folder / "0.png").exists():
            ldr = records[rid] / "out" / "build.ldr"
            K.render_booklet(ldr, K.step_groups(ldr.read_text(encoding="utf8")), folder, LDRAW)
    return (folder / f"{n}.png").read_bytes()


def summary(d, inv):
    return {"id": d["id"], "title": d["title"], "group": d["group"], **B.check(d["count"], inv)}


# ---------- web server ----------

class BrickServer(ThreadingHTTPServer):
    # A booklet or a tray of pieces requests dozens of images together.
    request_queue_size = 128


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def setup(self):
        super().setup()
        self.connection.settimeout(60)

    def handle(self):
        try:
            super().handle()
        except (BrokenPipeError, ConnectionResetError):
            # Switching views can cancel several in-flight image requests.
            self.close_connection = True

    def log_message(self, *args):
        pass

    def send(self, body, ctype="application/json", code=200, cache=False):
        if not isinstance(body, bytes):
            body = json.dumps(body, ensure_ascii=False).encode("utf8")
        self.send_response(code)
        if self.close_connection:
            self.send_header("Connection", "close")
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "private, max-age=86400" if cache else "no-store")
        self.end_headers()
        self.wfile.write(body)

    def allowed(self):
        """Only this computer, or the public name set in BRICKS_HOSTNAME; and no requests from other sites."""
        hosts = {f"127.0.0.1:{PORT}", f"localhost:{PORT}"}
        origins = {f"http://{h}" for h in hosts}
        if HOSTNAME:
            hosts.add(HOSTNAME)
            origins.add(f"https://{HOSTNAME}")
        origin = self.headers.get("Origin")
        return self.headers.get("Host") in hosts and (origin is None or origin in origins)

    def do_GET(self):
        if not self.allowed():
            return self.send({"error": "host not allowed"}, code=403)
        path = self.path.split("?")[0]
        if path == "/":
            return self.send((DEMO / "index.html").read_bytes(), "text/html; charset=utf-8")
        static_types = {".css": "text/css", ".svg": "image/svg+xml", ".js": "text/javascript"}
        if re.fullmatch(r"/static/[a-z-]+\.(css|svg|js)", path):
            asset = DEMO / path[1:]
            if asset.is_file():
                return self.send(asset.read_bytes(), static_types[asset.suffix])
        if path == "/api/state":
            rows = load_inventory()
            ids = set(B.PART_NAMES) | {r["part"] for r in rows if r.get("part")}
            with lock:
                ids |= {p for d in designs.values() for p, _ in d["count"]}
            return self.send({"inventory": rows, "agent": AGENT or None, "sample": not INV_FILE.exists(),
                              "parts": {p: B.part_name(p) for p in sorted(ids)},
                              "colors": {c: {"name": v[0], "hex": v[1]} for c, v in B.COLORS.items()}})
        if path == "/api/designs":
            inv = inv_map(load_inventory())
            with lock:
                return self.send([summary(d, inv) for d in designs.values()])
        if path == "/api/jobs":
            return self.send(sorted(jobs.values(), key=lambda j: j["created"], reverse=True))
        if path == "/api/library.csv":
            body = rebrickable_csv(load_inventory())
            self.send_response(200)
            self.send_header("Content-Type", "text/csv; charset=utf-8")
            self.send_header("Content-Disposition", 'attachment; filename="my-bricks-rebrickable.csv"')
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            return self.wfile.write(body)
        m = re.match(r"^/api/design/([\w-]+)$", path)
        if m and m[1] in designs:
            d = designs[m[1]]
            return self.send({**summary(d, inv_map(load_inventory())), "bricks": d["bricks"]})
        m = re.match(r"^/img/([\w-]+)\.png$", path)
        if m and m[1] in records and ID_RE.match(m[1]):
            return self.send(thumb(m[1]), "image/png", cache=True)
        m = re.match(r"^/part/([^/]+)/(\d+)\.png$", path)
        if m and PART_RE.match(m[1]) and int(m[2]) in B.COLORS:
            try:
                return self.send(part_png(m[1], int(m[2])), "image/png", cache=True)
            except Exception:
                return self.send({"error": "no picture for this part"}, code=404)
        m = re.match(r"^/fonts/([\w-]+\.woff2)$", path)
        if m and (DEMO / "fonts" / m[1]).exists():
            return self.send((DEMO / "fonts" / m[1]).read_bytes(), "font/woff2", cache=True)
        m = re.match(r"^/photo/([\w-]+\.jpg)$", path)
        if m and (PHOTOS / m[1]).exists():
            return self.send((PHOTOS / m[1]).read_bytes(), "image/jpeg", cache=True)
        m = re.match(r"^/booklet/([\w-]+)$", path)
        if m and m[1] in records:
            text = (records[m[1]] / "out" / "build.ldr").read_text(encoding="utf8")
            return self.send(K.page(m[1], designs[m[1]]["title"], text).encode("utf8"), "text/html; charset=utf-8")
        m = re.match(r"^/booklet/([\w-]+)/(\d+)\.png$", path)
        if m and m[1] in records:
            try:
                return self.send(booklet_png(m[1], int(m[2])), "image/png", cache=True)
            except FileNotFoundError:
                pass
        self.send({"error": "not found"}, code=404)

    def do_POST(self):
        # Some rejected uploads leave an unread request body.
        self.close_connection = True
        if not self.allowed():
            return self.send({"error": "host not allowed"}, code=403)
        if self.path == "/api/photo":
            length = int(self.headers.get("Content-Length", 0))
            if not 0 < length <= 25_000_000:
                return self.send({"error": "The photo must be smaller than 25 MB."}, code=400)
            if not AGENT:
                return self.send({"error": "Reading photos needs Codex or Claude Code on this computer."}, code=400)
            try:
                photo = save_photo(self.rfile.read(length))
            except Exception:
                return self.send({"error": "That image could not be read."}, code=400)
            jid = new_job("photo", request="Reading a photo", photo=photo.name)
            threading.Thread(target=run_photo, args=(jid, photo), daemon=True).start()
            return self.send(jobs[jid])
        size = min(int(self.headers.get("Content-Length", 0)), 1_000_000)
        try:
            data = json.loads(self.rfile.read(size) or b"{}")
            if self.path == "/api/inventory":
                save_inventory(validate_rows(data["inventory"]))
                return self.send({"ok": True})
            if self.path == "/api/library/add":
                rows = merge_rows(load_inventory(), validate_rows(data["rows"]))
                save_inventory(rows)
                return self.send({"ok": True, "total": sum(r["qty"] for r in rows)})
            if self.path in ("/api/ask", "/api/generate"):
                if not AGENT:
                    return self.send({"error": "This needs Codex or Claude Code signed in on this computer."}, code=400)
                text = " ".join(str(data.get("question") or data.get("request") or "").split())
                if not text:
                    return self.send({"error": "Type a question first."}, code=400)
                if self.path == "/api/generate":
                    return self.send(start_design(text[:80], bool(data.get("use_most"))))
                jid = new_job("ask", request=text[:300])
                threading.Thread(target=run_ask, args=(jid, text[:300]), daemon=True).start()
                return self.send(jobs[jid])
        except (ValueError, KeyError, TypeError) as exc:
            return self.send({"error": f"Invalid data: {exc}"}, code=400)
        self.send({"error": "not found"}, code=404)


if __name__ == "__main__":
    load_designs()
    for folder in (MINE / "records", JOBS, PHOTOS, CACHE):
        folder.mkdir(parents=True, exist_ok=True)
    print(f"{len(designs)} designs loaded; data in {HOME}; AI: {AGENT or 'none'}. Open http://127.0.0.1:{PORT}", flush=True)
    BrickServer(("127.0.0.1", PORT), Handler).serve_forever()
