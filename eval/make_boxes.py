"""Render SYNTHETIC Colombian medicine-box fronts from real INVIMA CUM rows.

Every printed string comes from a public registry row (data/mediclaro.db, table `cum`);
nothing is invented. The images are labelled synthetic everywhere (truth `synthetic: true`).

Usage: python -m eval.make_boxes
Deterministic: same DB + same seed => byte-identical JPEGs and JSON.
"""
from __future__ import annotations

import json
import random
import re
import sqlite3
import sys
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFilter, ImageFont

from eval import degrade

ROOT = Path(__file__).resolve().parent.parent
DB_PATH = ROOT / "data" / "mediclaro.db"
IMAGES_DIR = ROOT / "eval" / "images"
TRUTH_DIR = ROOT / "eval" / "truth"
SPLIT_PATH = ROOT / "eval" / "synth_boxes.json"
WIN_FONTS_DIR = Path("C:/Windows/Fonts")

SEED = 20261209
CANVAS = (1400, 900)
FACE = (1000, 620)

INGREDIENTS: tuple[str, ...] = (
    "LOSARTAN",
    "METFORMINA",
    "ATORVASTATINA",
    "AMLODIPINO",
    "OMEPRAZOL",
    "ACETAMINOFEN",
    "IBUPROFENO",
    "ENALAPRIL",
)

# (accent color, dark color) per case index
PALETTES: tuple[tuple[tuple[int, int, int], tuple[int, int, int]], ...] = (
    ((0, 122, 135), (12, 48, 56)),
    ((196, 40, 52), (70, 14, 20)),
    ((38, 99, 180), (14, 34, 70)),
    ((232, 140, 20), (80, 46, 8)),
    ((34, 140, 80), (12, 54, 32)),
    ((120, 62, 160), (44, 22, 62)),
    ((210, 70, 120), (74, 22, 42)),
    ((70, 80, 90), (24, 28, 34)),
)

# template -> (regular font, bold font)
TEMPLATE_FONTS: tuple[tuple[str, str], ...] = (
    ("arial.ttf", "arialbd.ttf"),
    ("bahnschrift.ttf", "bahnschrift.ttf"),
    ("verdana.ttf", "arialbd.ttf"),
    ("arial.ttf", "arialbd.ttf"),
)

_warned_fonts: set[str] = set()


def _font(name: str, size: int) -> ImageFont.ImageFont | ImageFont.FreeTypeFont:
    path = WIN_FONTS_DIR / name
    try:
        return ImageFont.truetype(str(path), size)
    except OSError:
        if name not in _warned_fonts:
            _warned_fonts.add(name)
            print(f"WARNING: font {path} not available, using Pillow default font")
        try:
            return ImageFont.load_default(size)
        except TypeError:  # very old Pillow
            return ImageFont.load_default()


def _fit_font(
    draw: ImageDraw.ImageDraw, text: str, name: str, max_w: int, start: int, min_size: int = 14
) -> ImageFont.ImageFont | ImageFont.FreeTypeFont:
    size = start
    while True:
        font = _font(name, size)
        width = draw.textlength(text, font=font)
        if width <= max_w or size <= min_size:
            return font
        size -= 2


# ---------------------------------------------------------------------------
# DB selection
# ---------------------------------------------------------------------------

def _open_ro(db_path: Path) -> sqlite3.Connection:
    uri = Path(db_path).resolve().as_uri() + "?mode=ro"
    conn = sqlite3.connect(uri, uri=True)
    conn.row_factory = sqlite3.Row
    return conn


_CLEAN_ING_RE = re.compile(
    r"^(?!.*\b(?:CD|GR[AÁ]NULOS?|MICROGR[AÁ]NULOS?|PELLETS?|AL|CALCIO)\b)[A-ZÁÉÍÓÚÑa-záéíóúñ ]{3,40}$"
)


_CLEAN_QTY_RE = re.compile(r"^\d{1,4}(\.\d{1,2})?$")


def _clean_ingredient(text: str) -> str:
    """Drop salt-equivalence tails like '(6.9) EQUIVALENTE A AMLODIPINO BASE'."""
    cut = re.search(r"\(|\s+EQUIVALENTE\b|\s*\d", text, re.IGNORECASE)
    if cut:
        text = text[: cut.start()]
    return " ".join(text.split())


def select_rows(
    db_path: Path, ingredients: tuple[str, ...] = INGREDIENTS
) -> tuple[list[dict[str, Any]], list[str]]:
    """Pick one qualifying CUM row per ingredient. Returns (rows, skipped ingredients)."""
    conn = _open_ro(db_path)
    try:
        cols = {r[1] for r in conn.execute("PRAGMA table_info(cum)")}
        has_consec = "consecutivocum" in cols
        consec = "consecutivocum" if has_consec else "''"
        order = "(expediente || '-' || consecutivocum)" if has_consec else "expediente"
        chosen: list[dict[str, Any]] = []
        skipped: list[str] = []
        for ing in ingredients:
            cur = conn.execute(
                f"""
                SELECT expediente, {consec} AS consecutivocum, producto, titular,
                       registrosanitario, principioactivo, concentracion, cantidad,
                       unidadmedida, formafarmaceutica, descripcioncomercial
                FROM cum
                WHERE estadocum = 'Activo'
                  AND upper(viaadministracion) LIKE '%ORAL%'
                  AND (upper(formafarmaceutica) LIKE '%TABLETA%'
                       OR upper(formafarmaceutica) LIKE '%CAPSULA%')
                  AND principioactivo NOT LIKE '%+%'
                  AND upper(principioactivo) NOT LIKE '% Y %'
                  AND (upper(principioactivo) LIKE ? OR upper(principioactivo) LIKE ?)
                  AND trim(coalesce(cantidad, '')) <> ''
                  AND trim(coalesce(unidadmedida, '')) <> ''
                  AND trim(coalesce(registrosanitario, '')) <> ''
                  AND trim(coalesce(producto, '')) <> ''
                  AND trim(coalesce(titular, '')) <> ''
                ORDER BY {order}
                """,
                (f"{ing}%", f"% {ing}%"),
            )
            pick = None
            for row in cur:
                d = dict(row)
                # Registry text sometimes has broken encoding; never print replacement chars.
                if any("\ufffd" in str(d[k]) for k in ("producto", "titular", "principioactivo", "unidadmedida")):
                    continue
                # Keep rows whose registry text is clean enough to print on a box face.
                d["principioactivo_cum"] = d["principioactivo"]
                d["principioactivo"] = _clean_ingredient(str(d["principioactivo"]))
                if not _CLEAN_ING_RE.match(d["principioactivo"]):
                    continue
                if re.search(r"[+/]", str(d["producto"])):  # combination products
                    continue
                if not _CLEAN_QTY_RE.match(str(d["cantidad"]).strip()):
                    continue
                desc = str(d.get("descripcioncomercial") or "").upper()
                if "MUESTRA" in desc or "SIN DATO" in desc or "INSTITUCIONAL" in desc:
                    continue
                pick = d
                break
            if pick is None:
                skipped.append(ing)
            else:
                chosen.append(pick)
        return chosen, skipped
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Text derived from the row
# ---------------------------------------------------------------------------

_CUT_RE = re.compile(
    r"(?:\s*(?:TABLETAS?\b|CAPSULAS?\b|CÁPSULAS?\b|COMPRIMIDOS?\b)|\s+X\s*\d|\s*\d)", re.IGNORECASE
)


def _short_brand(producto: str) -> str:
    text = " ".join(producto.split())
    m = _CUT_RE.search(text)
    if m and m.start() > 0:
        text = text[: m.start()]
    return text.strip(" -,.") or producto.strip()


def _fmt_num(value: str) -> str:
    text = str(value).strip().replace(",", ".")
    try:
        num = float(text)
    except ValueError:
        return str(value).strip()
    return str(int(num)) if num == int(num) else str(num)


def box_texts(row: dict[str, Any]) -> dict[str, str]:
    form_upper = str(row["formafarmaceutica"]).upper()
    is_caps = "CAPSULA" in form_upper.replace("Á", "A") and "TABLETA" not in form_upper
    form_word = "cápsulas" if is_caps else "tabletas"
    m = re.search(r"\b(?:X|POR)\s*(\d+)\b", str(row.get("descripcioncomercial") or ""), re.IGNORECASE)
    units = int(m.group(1)) if m else 30
    reg = str(row["registrosanitario"]).strip()
    reg_line = reg if reg.upper().startswith("INVIMA") else f"INVIMA {reg}"
    return {
        "brand": _short_brand(str(row["producto"])),
        "ingredient": str(row["principioactivo"]).strip().title(),
        "strength": f"{_fmt_num(row['cantidad'])} {str(row['unidadmedida']).strip().rstrip('.')}",
        "form": form_word,
        "units": f"{units} {form_word}",
        "caja": f"Caja x {units} {form_word}",
        "reg_line": f"Reg. San. {reg_line}",
        "registro": reg,
        "lab": str(row["titular"]).strip(),
        "rx": "Venta bajo fórmula médica",
    }


# ---------------------------------------------------------------------------
# Rendering
# ---------------------------------------------------------------------------

def _text(draw: ImageDraw.ImageDraw, xy: tuple[float, float], text: str, font: Any, fill: Any, anchor: str = "la") -> None:
    draw.text(xy, text, font=font, fill=fill, anchor=anchor)


def _face_t0(t: dict[str, str], accent: Any, dark: Any, fonts: tuple[str, str]) -> Image.Image:
    w, h = FACE
    img = Image.new("RGB", FACE, (250, 250, 247))
    d = ImageDraw.Draw(img)
    reg, bold = fonts
    d.rectangle([0, 0, w, 190], fill=accent)
    d.rectangle([0, 190, w, 202], fill=dark)
    _text(d, (44, 96), t["brand"], _fit_font(d, t["brand"], bold, w - 100, 92), (255, 255, 255), "lm")
    _text(d, (44, 262), t["ingredient"], _fit_font(d, t["ingredient"], bold, w - 100, 54), dark, "lm")
    _text(d, (44, 360), t["strength"], _fit_font(d, t["strength"], bold, 420, 96), accent, "lm")
    _text(d, (44, 450), t["caja"], _fit_font(d, t["caja"], reg, w - 100, 40), dark, "lm")
    d.rectangle([44, 490, 440, 536], outline=(180, 30, 30), width=3)
    _text(d, (60, 513), t["rx"], _fit_font(d, t["rx"], bold, 370, 24), (180, 30, 30), "lm")
    _text(d, (44, 566), t["reg_line"], _fit_font(d, t["reg_line"], reg, w - 100, 26), (40, 40, 40), "lm")
    _text(d, (44, 596), t["lab"], _fit_font(d, t["lab"], reg, w - 100, 24), (40, 40, 40), "lm")
    return img


def _face_t1(t: dict[str, str], accent: Any, dark: Any, fonts: tuple[str, str]) -> Image.Image:
    w, h = FACE
    img = Image.new("RGB", FACE, (255, 255, 255))
    d = ImageDraw.Draw(img)
    reg, bold = fonts
    d.rectangle([0, 0, w, 26], fill=accent)
    d.rectangle([0, h - 26, w, h], fill=accent)
    _text(d, (w / 2, 96), t["brand"], _fit_font(d, t["brand"], bold, w - 120, 78), dark, "mm")
    d.rectangle([0, 170, w, 290], fill=accent)
    _text(d, (w / 2, 230), t["ingredient"], _fit_font(d, t["ingredient"], bold, w - 120, 60), (255, 255, 255), "mm")
    _text(d, (w / 2, 354), t["strength"], _fit_font(d, t["strength"], bold, w - 200, 88), dark, "mm")
    _text(d, (w / 2, 432), t["caja"], _fit_font(d, t["caja"], reg, w - 120, 38), dark, "mm")
    _text(d, (w / 2, 490), t["rx"], _fit_font(d, t["rx"], reg, w - 120, 28), (170, 30, 30), "mm")
    _text(d, (w / 2, 534), t["reg_line"], _fit_font(d, t["reg_line"], reg, w - 120, 26), (40, 40, 40), "mm")
    _text(d, (w / 2, 568), t["lab"], _fit_font(d, t["lab"], reg, w - 120, 26), (40, 40, 40), "mm")
    return img


def _face_t2(t: dict[str, str], accent: Any, dark: Any, fonts: tuple[str, str]) -> Image.Image:
    w, h = FACE
    img = Image.new("RGB", FACE, accent)
    d = ImageDraw.Draw(img)
    reg, bold = fonts
    d.rectangle([30, 30, w - 30, h - 30], fill=(252, 252, 250))
    d.rectangle([30, 30, w - 30, h - 30], outline=dark, width=6)
    _text(d, (64, 100), t["brand"], _fit_font(d, t["brand"], bold, 560, 70), dark, "lm")
    _text(d, (64, 170), t["ingredient"], _fit_font(d, t["ingredient"], reg, 560, 36), (50, 50, 50), "lm")
    d.rectangle([640, 66, w - 64, 330], fill=accent)
    _text(d, (788, 198), t["strength"], _fit_font(d, t["strength"], bold, 250, 100), (255, 255, 255), "mm")
    _text(d, (64, 300), t["caja"], _fit_font(d, t["caja"], reg, 540, 36), dark, "lm")
    d.line([64, 384, w - 64, 384], fill=dark, width=3)
    _text(d, (64, 430), t["rx"], _fit_font(d, t["rx"], bold, w - 128, 28), (170, 30, 30), "lm")
    _text(d, (64, 490), t["reg_line"], _fit_font(d, t["reg_line"], reg, w - 128, 28), (40, 40, 40), "lm")
    _text(d, (64, 536), t["lab"], _fit_font(d, t["lab"], reg, w - 128, 28), (40, 40, 40), "lm")
    return img


def _face_t3(t: dict[str, str], accent: Any, dark: Any, fonts: tuple[str, str]) -> Image.Image:
    w, h = FACE
    img = Image.new("RGB", FACE, (255, 255, 255))
    d = ImageDraw.Draw(img)
    reg, bold = fonts
    _text(d, (60, 80), t["brand"], _fit_font(d, t["brand"], bold, w - 120, 56), (20, 20, 20), "lm")
    d.line([60, 124, 260, 124], fill=accent, width=6)
    _text(d, (60, 200), t["ingredient"], _fit_font(d, t["ingredient"], reg, w - 120, 46), (40, 40, 40), "lm")
    _text(d, (60, 290), t["strength"], _fit_font(d, t["strength"], bold, w - 120, 70), (20, 20, 20), "lm")
    _text(d, (60, 370), t["caja"], _fit_font(d, t["caja"], reg, w - 120, 32), (70, 70, 70), "lm")
    _text(d, (60, 470), t["rx"], _fit_font(d, t["rx"], reg, w - 120, 24), (90, 90, 90), "lm")
    _text(d, (60, 530), t["reg_line"], _fit_font(d, t["reg_line"], reg, w - 120, 24), (90, 90, 90), "lm")
    _text(d, (60, 566), t["lab"], _fit_font(d, t["lab"], reg, w - 120, 24), (90, 90, 90), "lm")
    return img


_FACES = (_face_t0, _face_t1, _face_t2, _face_t3)


def _background(rng: random.Random) -> Image.Image:
    """Soft vertical gradient in warm/neutral tones, like a table surface."""
    w, h = CANVAS
    top = (rng.randint(176, 214), rng.randint(168, 204), rng.randint(150, 190))
    bottom = tuple(max(0, c - rng.randint(30, 55)) for c in top)
    strip = Image.new("RGB", (1, h))
    px = strip.load()
    for y in range(h):
        f = y / (h - 1)
        px[0, y] = tuple(int(top[i] + (bottom[i] - top[i]) * f) for i in range(3))
    return strip.resize((w, h), Image.Resampling.BILINEAR)


def render_box(row: dict[str, Any], index: int, seed: int = SEED) -> Image.Image:
    rng = random.Random(seed * 1000 + index)
    t = box_texts(row)
    accent, dark = PALETTES[index % len(PALETTES)]
    template = index % 4
    face = _FACES[template](t, accent, dark, TEMPLATE_FONTS[template])

    canvas = _background(rng).convert("RGBA")
    angle = round(rng.uniform(0.0, 4.0), 2) * rng.choice((-1, 1))
    cw, ch = CANVAS
    fw, fh = FACE
    ox, oy = (cw - fw) // 2, (ch - fh) // 2

    # drop shadow
    shadow = Image.new("RGBA", CANVAS, (0, 0, 0, 0))
    ImageDraw.Draw(shadow).rectangle([ox + 14, oy + 22, ox + fw + 14, oy + fh + 22], fill=(0, 0, 0, 120))
    shadow = shadow.filter(ImageFilter.GaussianBlur(14))
    shadow = shadow.rotate(angle, resample=Image.Resampling.BICUBIC, center=(cw / 2, ch / 2))
    canvas = Image.alpha_composite(canvas, shadow)

    layer = Image.new("RGBA", CANVAS, (0, 0, 0, 0))
    layer.paste(face.convert("RGBA"), (ox, oy))
    layer = layer.rotate(angle, resample=Image.Resampling.BICUBIC, center=(cw / 2, ch / 2))
    canvas = Image.alpha_composite(canvas, layer).convert("RGB")

    noise = Image.frombytes("L", CANVAS, rng.randbytes(cw * ch)).convert("RGB")
    canvas = Image.blend(canvas, noise, 0.05)
    return canvas


# ---------------------------------------------------------------------------
# Truth + orchestration
# ---------------------------------------------------------------------------

def _write_json(path: Path, data: Any) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _truth(row: dict[str, Any], t: dict[str, str], image_name: str) -> dict[str, Any]:
    consec = str(row.get("consecutivocum") or "").strip()
    ref = f"{row['expediente']}-{consec}" if consec else str(row["expediente"])
    return {
        "image": image_name,
        "kind": "box_clean",
        "tier": "good",
        "difficulty": "normal",
        "synthetic": True,
        "prescription_lines": [],
        "prescription_image_index": None,
        "unusable_images": [],
        "boxes": [
            {
                "image_index": 0,
                "brand_name": t["brand"],
                "active_ingredient": t["ingredient"],
                "strength": t["strength"],
                "form": t["form"],
                "units_per_box": t["units"],
                "registro_sanitario": t["registro"],
                "lab": t["lab"],
            }
        ],
        "expected_cum_expediente": str(row["expediente"]),
        "notes": f"Synthetic box rendered from INVIMA CUM row {ref}",
    }


def generate(
    db_path: Path = DB_PATH,
    out_dir: Path = IMAGES_DIR,
    truth_dir: Path = TRUTH_DIR,
    split_path: Path = SPLIT_PATH,
    seed: int = SEED,
    ingredients: tuple[str, ...] = INGREDIENTS,
) -> dict[str, Any]:
    rows, skipped = select_rows(Path(db_path), ingredients)
    out_dir, truth_dir = Path(out_dir), Path(truth_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    truth_dir.mkdir(parents=True, exist_ok=True)
    Path(split_path).parent.mkdir(parents=True, exist_ok=True)

    files: list[str] = []
    for i, row in enumerate(rows):
        stem = f"syn_box_{i + 1:02d}"
        img = render_box(row, i, seed)
        img_path = out_dir / f"{stem}.jpg"
        img.save(img_path, format="JPEG", quality=90)
        truth_path = truth_dir / f"{stem}.json"
        _write_json(truth_path, _truth(row, box_texts(row), img_path.name))
        files.append(img_path.name)

        result = degrade.degrade_one(img_path, truth_path, out_dir, truth_dir, force=True)
        assert result is not None
        blur_img, blur_truth_path = result
        blur_truth = json.loads(blur_truth_path.read_text(encoding="utf-8"))
        ops = str(blur_truth.get("notes", "")).split("; degraded:", 1)[-1].strip()
        blur_truth["synthetic"] = True
        blur_truth["notes"] = f"Blurred copy of {stem}.jpg (synthetic box); degraded: {ops}"
        _write_json(blur_truth_path, blur_truth)
        files.append(blur_img.name)

    _write_json(
        Path(split_path),
        {
            "_note": (
                "Synthetic Colombian medicine boxes: Pillow renders of real INVIMA CUM rows "
                "(eval/make_boxes.py), clean and blurred copies. Not photographs. Used with "
                "eval.py --split-file; kept apart from the main EVAL.md tables."
            ),
            "test": files,
        },
    )
    return {"rows": rows, "skipped": skipped, "files": files}


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    result = generate()
    for i, row in enumerate(result["rows"], start=1):
        print(f"syn_box_{i:02d}:")
        for key in (
            "expediente", "consecutivocum", "producto", "principioactivo", "concentracion",
            "cantidad", "unidadmedida", "formafarmaceutica", "descripcioncomercial",
            "registrosanitario", "titular",
        ):
            print(f"  {key}: {row.get(key)}")
    if result["skipped"]:
        print("skipped (no qualifying row):", ", ".join(result["skipped"]))
    print(f"wrote {len(result['files'])} images; split file {SPLIT_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
