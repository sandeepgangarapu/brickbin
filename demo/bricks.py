"""Lee archivos LDraw (.ldr): cuenta piezas, compara con el inventario y separa por capas."""
from collections import Counter

# id LDraw -> (ancho, largo) en studs; el largo va sobre el eje X cuando no hay rotacion
PARTS = {"3005": (1, 1), "3004": (1, 2), "3010": (1, 4), "3009": (1, 6), "3003": (2, 2)}
PART_NAMES = {p: f"{w}×{l}" for p, (w, l) in PARTS.items()}

# codigo LDraw -> (nombre, color en pantalla, nombre en BrickLayer)
COLORS = {
    0: ("Black", "#1B2A34", "BLACK"),
    15: ("White", "#F2F2F2", "WHITE"),
    25: ("Orange", "#FE8A18", "ORANGE"),
    10: ("Bright green", "#4B9F4A", "BRIGHT_GREEN"),
    71: ("Gray", "#A0A5A9", "LIGHT_BLUISH_GRAY"),
    272: ("Dark blue", "#0A3463", "DARK_BLUE"),
    288: ("Dark green", "#184632", "DARK_GREEN"),
    322: ("Azure", "#36AEBF", "MEDIUM_AZURE"),
}

# Tus 36 piezas, contadas a mano desde la foto
DEFAULT_INVENTORY = [
    ("3005", 272, 9), ("3005", 322, 7), ("3005", 25, 8), ("3005", 10, 1),
    ("3004", 71, 1), ("3010", 0, 1),
    ("3009", 272, 1), ("3009", 15, 2), ("3009", 288, 1), ("3009", 25, 1),
    ("3003", 272, 1), ("3003", 288, 1), ("3003", 322, 1), ("3003", 0, 1),
]


def _add_bricklayer_colors():
    """Agrega los colores de BrickLayer (todos los colores recientes) sin cambiar los 8 originales."""
    try:
        import bricklayer as bl
    except ImportError:
        return
    for c in bl.Color:
        COLORS.setdefault(c.ldraw_id, (c.display_name, "#" + c.rgb, c.name))


_add_bricklayer_colors()


def part_name(part):
    """Name of a part from the BrickLayer catalogue, e.g. "Plate 2 x 4"."""
    try:
        import bricklayer as bl
        return " ".join(bl.Element(part, bl.Color.WHITE).spec.name.split())
    except Exception:
        return PART_NAMES.get(part, part)


def color_code(name):
    """LDraw colour code for a colour name such as "Bright Light Orange" or "BRIGHT_LIGHT_ORANGE"; None if unknown."""
    key = " ".join(str(name).replace("_", " ").replace("-", " ").lower().split())
    for code, (display, _, enum) in COLORS.items():
        if key in (display.lower(), enum.replace("_", " ").lower()):
            return code
    return None


def known_part(part):
    if part in PARTS:
        return True
    import bricklayer as bl
    return bl.part_exists(part)


def parse_ldr(text):
    """Devuelve las piezas del archivo sin ejecutar ningun codigo.

    Las 5 piezas del estudio se leen con el lector simple de siempre (niveles en ladrillos).
    Si el archivo usa otras piezas (placas, pendientes, SNOT...), se lee con BrickLayer y los
    niveles se cuentan en placas, para que cada placa sea un paso de las instrucciones.
    """
    parts = {t[14].lower().removesuffix(".dat") for t in (l.split() for l in text.splitlines())
             if len(t) >= 15 and t[0] == "1"}
    if parts <= PARTS.keys():
        return _parse_ldr_simple(text)
    return _parse_ldr_bricklayer(text)


def _parse_ldr_bricklayer(text):
    import bricklayer as bl
    bricks = []
    for p in bl.from_ldraw(text).flattened_placements:
        lo, hi = p.alignment_box
        bricks.append({
            "part": p.content.ldraw_id.lower(),
            "color": p.content.color.ldraw_id,
            "level": round(lo.z * 3),
            "x": round(lo.x),
            "z": round(lo.y),
            "sx": max(1, round(hi.x - lo.x)),
            "sz": max(1, round(hi.y - lo.y)),
        })
    return bricks


def _parse_ldr_simple(text):
    bricks = []
    for line in text.splitlines():
        t = line.split()
        if len(t) < 15 or t[0] != "1":
            continue
        part = t[14].lower().removesuffix(".dat")
        w, l = PARTS.get(part, (1, 1))
        if abs(float(t[5])) < 0.5:  # girada 90 grados
            w, l = l, w
        size_x, size_z = l, w
        x, y, z = float(t[2]), float(t[3]), float(t[4])
        bricks.append({
            "part": part,
            "color": int(t[1]),
            "level": round(-y / 24) - 1,
            "x": round((x - size_x * 10) / 20),
            "z": round((z - size_z * 10) / 20),
            "sx": size_x,
            "sz": size_z,
        })
    return bricks


def count(bricks):
    return Counter((b["part"], b["color"]) for b in bricks)


def check(used, inventory):
    """Compara lo usado con lo disponible. inventory: {(part, color): cantidad}."""
    missing = [
        {"part": p, "color": c, "need": n, "have": inventory.get((p, c), 0)}
        for (p, c), n in sorted(used.items())
        if n > inventory.get((p, c), 0)
    ]
    return {
        "ok": not missing,
        "used": sum(used.values()),
        "owned": sum(inventory.values()),
        "missing": missing,
    }


def inventory_prompt(rows, min_bricks=None):
    """Mismo formato de lista que se uso en las pruebas."""
    total = sum(r["qty"] for r in rows if r["qty"] > 0 and r.get("part"))
    lines = [
        f"You may use ONLY these {total} bricks. Each line is the maximum quantity "
        "of that exact part and color; you do not have to use them all."
    ]
    for r in rows:
        if r["qty"] > 0 and r.get("part"):
            part = r["part"]
            name = f"brick {PART_NAMES[part]}" if part in PART_NAMES else part_name(part)  # the study's wording for its 5 bricks
            lines.append(f"{r['qty']} x {name} (part {part}), Color.{COLORS[r['color']][2]}".replace("×", "x"))
    if min_bricks:
        lines.append(f"You must use at least {min_bricks} of these {total} bricks, while keeping the object recognizable.")
    return "\n".join(lines)


def add_inventory_test(source, rows, min_bricks=None):
    """Agrega a build.py una prueba que avisa al agente que piezas se pasan del inventario."""
    marker = "    return tests.report()"
    if source.count(marker) != 1 or "def create_build" not in source:
        return source
    entries = ", ".join(
        f'bl.Element("{r["part"]}", bl.Color.{COLORS[r["color"]][2]}): {r["qty"]}' for r in rows if r["qty"] > 0 and r.get("part")
    )
    header = f"""from collections import Counter

INVENTORY = Counter({{{entries}}})
MIN_BRICKS = {min_bricks or 0}


def check_inventory(build):
    used = build.list_elements()
    over = {{e: n - INVENTORY[e] for e, n in used.items() if n > INVENTORY[e]}}
    total = sum(used.values())
    if over or total < MIN_BRICKS:
        left = {{e: INVENTORY[e] - used[e] for e in INVENTORY if INVENTORY[e] > used[e]}}
        parts = [f"used {{total}} bricks, need at least {{MIN_BRICKS}}"]
        if over:
            parts.append("OVER LIMIT, remove: " + "; ".join(f"{{n}} x {{e}}" for e, n in over.items()))
        parts.append("AVAILABLE: " + "; ".join(f"{{n}} x {{e}}" for e, n in left.items()))
        return False, ". ".join(parts)
    return True, f"used {{total}} bricks"


"""
    source = source.replace("def create_build", header + "def create_build", 1)
    return source.replace(marker, '    tests.check("inventory", *check_inventory(build))\n' + marker)
