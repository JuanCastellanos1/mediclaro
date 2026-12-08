from __future__ import annotations

import hashlib
import json
import random
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
IMAGES_DIR = ROOT / "eval" / "images"
TRUTH_DIR = ROOT / "eval" / "truth"
FONTS_DIR = ROOT / "eval" / "fonts"
WIN_FONTS_DIR = Path("C:/Windows/Fonts")

CANVAS_WIDTH = 1240
CANVAS_HEIGHT = 1754
BASE_SEED = 20261208

LINE_FIELDS = (
    "name_as_written",
    "active_ingredient",
    "strength",
    "form",
    "dose",
    "frequency",
    "duration",
    "instructions",
)

CASES: list[dict[str, Any]] = [
    # --- 6 PRINTED PRESCRIPTIONS ---
    {
        "id": "rx_print_01",
        "style": "printed",
        "difficulty": "normal",
        "font": "arial.ttf",
        "clinic": "IPS Salud Ejemplo Norte (ficticia)",
        "patient": "Ana Prueba Ruiz",
        "doctor": "Dr. Alejandro Ficticio M. - RM 10001",
        "date": "2026-11-10",
        "lines": [
            {
                "name_as_written": "losartán",
                "active_ingredient": None,
                "strength": "50 mg",
                "form": "tableta",
                "dose": "1 tableta",
                "frequency": "una vez al día",
                "duration": "permanente",
                "instructions": "en la mañana",
            },
            {
                "name_as_written": "metformina",
                "active_ingredient": None,
                "strength": "850 mg",
                "form": "tableta",
                "dose": "1 tableta",
                "frequency": "1-0-1",
                "duration": "permanente",
                "instructions": "con las comidas",
            },
            {
                "name_as_written": "Lipitor",
                "active_ingredient": "atorvastatina",
                "strength": "20 mg",
                "form": "tableta",
                "dose": "1 tableta",
                "frequency": "1 vez al día en la noche",
                "duration": "90 días",
                "instructions": None,
            },
        ],
    },
    {
        "id": "rx_print_02",
        "style": "printed",
        "difficulty": "normal",
        "font": "arialbd.ttf",
        "clinic": "IPS Centro Médico Demo (ficticia)",
        "patient": "Carlos Ficticio Gómez",
        "doctor": "Dra. Beatriz Demo L. - RM 10002",
        "date": "2026-11-12",
        "lines": [
            {
                "name_as_written": "warfarina",
                "active_ingredient": None,
                "strength": "5 mg",
                "form": "tableta",
                "dose": "1 tableta",
                "frequency": "0-0-1",
                "duration": "permanente",
                "instructions": "según control de INR",
            },
            {
                "name_as_written": "ibuprofeno",
                "active_ingredient": None,
                "strength": "400 mg",
                "form": "tableta",
                "dose": "1 tableta",
                "frequency": "cada 8 horas si hay dolor",
                "duration": "5 días",
                "instructions": "con las comidas",
            },
            {
                "name_as_written": "omeprazol",
                "active_ingredient": None,
                "strength": "20 mg",
                "form": "cápsula",
                "dose": "1 cápsula",
                "frequency": "en ayunas",
                "duration": "30 días",
                "instructions": None,
            },
        ],
    },
    {
        "id": "rx_print_03",
        "style": "printed",
        "difficulty": "normal",
        "font": "cour.ttf",
        "clinic": "IPS Clínica Prueba Sur (ficticia)",
        "patient": "María Ejemplo Torres",
        "doctor": "Dr. Camilo Ensayo R. - RM 10003",
        "date": "2026-11-14",
        "lines": [
            {
                "name_as_written": "amoxicilina",
                "active_ingredient": None,
                "strength": "250 mg/5 mL",
                "form": "jarabe",
                "dose": "5 mL",
                "frequency": "cada 8 horas",
                "duration": "7 días",
                "instructions": "agitar antes de usar",
            },
            {
                "name_as_written": "acetaminofén",
                "active_ingredient": None,
                "strength": "500 mg",
                "form": "tableta",
                "dose": "1 tableta",
                "frequency": "cada 6 horas",
                "duration": "5 días",
                "instructions": "si hay fiebre o dolor",
            },
            {
                "name_as_written": "loratadina",
                "active_ingredient": None,
                "strength": "10 mg",
                "form": "tableta",
                "dose": "1 tableta",
                "frequency": "una vez al día",
                "duration": "10 días",
                "instructions": None,
            },
            {
                "name_as_written": "salbutamol inhalador",
                "active_ingredient": None,
                "strength": "100 mcg",
                "form": "inhalador",
                "dose": "2 inhalaciones",
                "frequency": "cada 6 horas",
                "duration": "5 días",
                "instructions": "en caso de ahogo",
            },
        ],
    },
    {
        "id": "rx_print_04",
        "style": "printed",
        "difficulty": "normal",
        "font": "times.ttf",
        "clinic": "IPS Atención Integral Modelo (ficticia)",
        "patient": "Luis Muestra Vargas",
        "doctor": "Dra. Diana Simulada P. - RM 10004",
        "date": "2026-11-15",
        "lines": [
            {
                "name_as_written": "Glucophage",
                "active_ingredient": "metformina",
                "strength": "850 mg",
                "form": "tableta",
                "dose": "1 tableta",
                "frequency": "c/12h",
                "duration": "permanente",
                "instructions": "con desayuno y cena",
            },
            {
                "name_as_written": "insulina glargina",
                "active_ingredient": None,
                "strength": "100 UI/mL",
                "form": "inyección",
                "dose": "14 unidades",
                "frequency": "antes de dormir",
                "duration": "permanente",
                "instructions": "vía subcutánea",
            },
            {
                "name_as_written": "amlodipino",
                "active_ingredient": None,
                "strength": "5 mg",
                "form": "tableta",
                "dose": "1 tableta",
                "frequency": "una vez al día",
                "duration": "60 días",
                "instructions": None,
            },
            {
                "name_as_written": "ácido acetilsalicílico",
                "active_ingredient": None,
                "strength": "100 mg",
                "form": "tableta",
                "dose": "1 tableta",
                "frequency": "una vez al día",
                "duration": "permanente",
                "instructions": "después del almuerzo",
            },
        ],
    },
    {
        "id": "rx_print_05",
        "style": "printed",
        "difficulty": "normal",
        "font": "arial.ttf",
        "clinic": "IPS Vida Sintética (ficticia)",
        "patient": "Sofía Demo Castro",
        "doctor": "Dr. Eduardo Caso V. - RM 10005",
        "date": "2026-11-17",
        "lines": [
            {
                "name_as_written": "sertralina",
                "active_ingredient": None,
                "strength": "50 mg",
                "form": "tableta",
                "dose": "1 tableta",
                "frequency": "una vez al día",
                "duration": "60 días",
                "instructions": "en la mañana",
            },
            {
                "name_as_written": "tramadol",
                "active_ingredient": None,
                "strength": "50 mg",
                "form": "cápsula",
                "dose": "1 cápsula",
                "frequency": "cada 8 horas",
                "duration": "5 días",
                "instructions": "si hay dolor intenso",
            },
            {
                "name_as_written": "omeprazol",
                "active_ingredient": None,
                "strength": "20 mg",
                "form": "cápsula",
                "dose": "1 cápsula",
                "frequency": "en ayunas",
                "duration": "30 días",
                "instructions": None,
            },
        ],
    },
    {
        "id": "rx_print_06",
        "style": "printed",
        "difficulty": "normal",
        "font": "times.ttf",
        "clinic": "IPS Consulta Externa Prueba (ficticia)",
        "patient": "Pedro Simulado Díaz",
        "doctor": "Dra. Fernanda Test C. - RM 10006",
        "date": "2026-11-18",
        "lines": [
            {
                "name_as_written": "levotiroxina",
                "active_ingredient": None,
                "strength": "50 mcg",
                "form": "tableta",
                "dose": "1 tableta",
                "frequency": "en ayunas",
                "duration": "permanente",
                "instructions": "30 minutos antes del desayuno",
            },
            {
                "name_as_written": "hidroclorotiazida",
                "active_ingredient": None,
                "strength": "25 mg",
                "form": "tableta",
                "dose": "1 tableta",
                "frequency": "una vez al día",
                "duration": "30 días",
                "instructions": "en la mañana",
            },
            {
                "name_as_written": "prednisolona",
                "active_ingredient": None,
                "strength": "5 mg",
                "form": "tableta",
                "dose": "1 tableta",
                "frequency": "tres veces al día",
                "duration": "7 días",
                "instructions": "con las comidas",
            },
        ],
    },
    # --- 8 HANDWRITTEN PRESCRIPTIONS (07 and 08 are "hard") ---
    {
        "id": "rx_hand_01",
        "style": "handwritten",
        "difficulty": "normal",
        "font": None,
        "clinic": "IPS Consultorio Ejemplo (ficticia)",
        "patient": "Lucía Test Morales",
        "doctor": "Dr. Gabriel Muestra S. - RM 20001",
        "date": "2026-11-19",
        "lines": [
            {
                "name_as_written": "amoxicilina",
                "active_ingredient": None,
                "strength": "500 mg",
                "form": "cápsula",
                "dose": "1 cápsula",
                "frequency": "1-1-1",
                "duration": "7 días",
                "instructions": "completar tratamiento",
            },
            {
                "name_as_written": "acetaminofén",
                "active_ingredient": None,
                "strength": "500 mg",
                "form": "tableta",
                "dose": "1 tableta",
                "frequency": "cada 8 horas",
                "duration": "5 días",
                "instructions": None,
            },
            {
                "name_as_written": "loratadina",
                "active_ingredient": None,
                "strength": "10 mg",
                "form": "tableta",
                "dose": "1 tableta",
                "frequency": "c/12h",
                "duration": "5 días",
                "instructions": None,
            },
        ],
    },
    {
        "id": "rx_hand_02",
        "style": "handwritten",
        "difficulty": "normal",
        "font": None,
        "clinic": "IPS Salud Urbana Demo (ficticia)",
        "patient": "Jorge Ensayo Herrera",
        "doctor": "Dra. Helena Ficticia B. - RM 20002",
        "date": "2026-11-20",
        "lines": [
            {
                "name_as_written": "simvastatina",
                "active_ingredient": None,
                "strength": "20 mg",
                "form": "tableta",
                "dose": "1 tableta",
                "frequency": "antes de dormir",
                "duration": "permanente",
                "instructions": None,
            },
            {
                "name_as_written": "claritromicina",
                "active_ingredient": None,
                "strength": "500 mg",
                "form": "tableta",
                "dose": "1 tableta",
                "frequency": "c/12h",
                "duration": "10 días",
                "instructions": "con abundante agua",
            },
            {
                "name_as_written": "omeprazol",
                "active_ingredient": None,
                "strength": "20 mg",
                "form": "cápsula",
                "dose": "1 cápsula",
                "frequency": "en ayunas",
                "duration": "14 días",
                "instructions": None,
            },
        ],
    },
    {
        "id": "rx_hand_03",
        "style": "handwritten",
        "difficulty": "normal",
        "font": None,
        "clinic": "IPS Unidad Cardiovascular Prueba (ficticia)",
        "patient": "Elena Modelo Rojas",
        "doctor": "Dr. Iván Plantilla G. - RM 20003",
        "date": "2026-11-21",
        "lines": [
            {
                "name_as_written": "Cozaar",
                "active_ingredient": "losartán potásico",
                "strength": "50 mg",
                "form": "tableta",
                "dose": "1 tableta",
                "frequency": "1-0-1",
                "duration": "permanente",
                "instructions": None,
            },
            {
                "name_as_written": "hidroclorotiazida",
                "active_ingredient": None,
                "strength": "25 mg",
                "form": "tableta",
                "dose": "1 tableta",
                "frequency": "una vez al día",
                "duration": "30 días",
                "instructions": "en la mañana",
            },
            {
                "name_as_written": "atorvastatina",
                "active_ingredient": None,
                "strength": "40 mg",
                "form": "tableta",
                "dose": "1 tableta",
                "frequency": "1 vez al día en la noche",
                "duration": "permanente",
                "instructions": None,
            },
        ],
    },
    {
        "id": "rx_hand_04",
        "style": "handwritten",
        "difficulty": "normal",
        "font": None,
        "clinic": "IPS Respiratoria Sintética (ficticia)",
        "patient": "Mateo Sintético Silva",
        "doctor": "Dra. Julia Demo A. - RM 20004",
        "date": "2026-11-22",
        "lines": [
            {
                "name_as_written": "salbutamol inhalador",
                "active_ingredient": None,
                "strength": "100 mcg",
                "form": "inhalador",
                "dose": "2 inhalaciones",
                "frequency": "cada 6 horas",
                "duration": "7 días",
                "instructions": "con inhalocámara",
            },
            {
                "name_as_written": "prednisolona",
                "active_ingredient": None,
                "strength": "5 mg",
                "form": "tableta",
                "dose": "2 tabletas",
                "frequency": "una vez al día",
                "duration": "5 días",
                "instructions": "con el desayuno",
            },
        ],
    },
    {
        "id": "rx_hand_05",
        "style": "handwritten",
        "difficulty": "normal",
        "font": None,
        "clinic": "IPS Medicina Interna Ejemplo (ficticia)",
        "patient": "Camila Plantilla Ortiz",
        "doctor": "Dr. Kevin Prueba D. - RM 20005",
        "date": "2026-11-24",
        "lines": [
            {
                "name_as_written": "enalapril",
                "active_ingredient": None,
                "strength": "20 mg",
                "form": "tableta",
                "dose": "1 tableta",
                "frequency": "c/12h",
                "duration": "permanente",
                "instructions": None,
            },
            {
                "name_as_written": "espironolactona",
                "active_ingredient": None,
                "strength": "25 mg",
                "form": "tableta",
                "dose": "1 tableta",
                "frequency": "una vez al día",
                "duration": "permanente",
                "instructions": "control de potasio",
            },
            {
                "name_as_written": "ácido acetilsalicílico",
                "active_ingredient": None,
                "strength": "100 mg",
                "form": "tableta",
                "dose": "1 tableta",
                "frequency": "0-0-1",
                "duration": "permanente",
                "instructions": "con la cena",
            },
        ],
    },
    {
        "id": "rx_hand_06",
        "style": "handwritten",
        "difficulty": "normal",
        "font": None,
        "clinic": "IPS Endocrinología Demo (ficticia)",
        "patient": "Andrés Caso Navarro",
        "doctor": "Dra. Laura Simulada E. - RM 20006",
        "date": "2026-11-25",
        "lines": [
            {
                "name_as_written": "levotiroxina",
                "active_ingredient": None,
                "strength": "75 mcg",
                "form": "tableta",
                "dose": "1 tableta",
                "frequency": "en ayunas",
                "duration": "permanente",
                "instructions": "con agua solamente",
            },
            {
                "name_as_written": "metformina",
                "active_ingredient": None,
                "strength": "500 mg",
                "form": "tableta",
                "dose": "1 tableta",
                "frequency": "tres veces al día",
                "duration": "60 días",
                "instructions": "con las comidas",
            },
            {
                "name_as_written": "amlodipino",
                "active_ingredient": None,
                "strength": "10 mg",
                "form": "tableta",
                "dose": "1 tableta",
                "frequency": "una vez al día",
                "duration": "60 días",
                "instructions": None,
            },
            {
                "name_as_written": "ibuprofeno",
                "active_ingredient": None,
                "strength": "400 mg",
                "form": "tableta",
                "dose": "1 tableta",
                "frequency": "cada 8 horas si hay dolor",
                "duration": "3 días",
                "instructions": None,
            },
        ],
    },
    {
        "id": "rx_hand_07",
        "style": "handwritten",
        "difficulty": "hard",
        "font": None,
        "clinic": "IPS Urgencias Ejemplo (ficticia)",
        "patient": "Valeria Muestra Pineda",
        "doctor": "Dr. Mauricio Test F. - RM 20007",
        "date": "2026-11-26",
        "lines": [
            {
                "name_as_written": "sertralina",
                "active_ingredient": None,
                "strength": "100 mg",
                "form": "tableta",
                "dose": "1 tableta",
                "frequency": "una vez al día",
                "duration": "30 días",
                "instructions": "en la mañana",
            },
            {
                "name_as_written": "tramadol",
                "active_ingredient": None,
                "strength": "50 mg",
                "form": "cápsula",
                "dose": "1 cápsula",
                "frequency": "cada 8 horas",
                "duration": "5 días",
                "instructions": "si hay dolor",
            },
            {
                "name_as_written": "acetaminofén",
                "active_ingredient": None,
                "strength": "500 mg",
                "form": "tableta",
                "dose": "1 tableta",
                "frequency": "cada 6 horas",
                "duration": "5 días",
                "instructions": None,
            },
        ],
    },
    {
        "id": "rx_hand_08",
        "style": "handwritten",
        "difficulty": "hard",
        "font": None,
        "clinic": "IPS Atención Primaria Modelo (ficticia)",
        "patient": "Diego Prueba Mendoza",
        "doctor": "Dra. Natalia Ensayo H. - RM 20008",
        "date": "2026-11-28",
        "lines": [
            {
                "name_as_written": "losartán",
                "active_ingredient": None,
                "strength": "100 mg",
                "form": "tableta",
                "dose": "1 tableta",
                "frequency": "1-0-1",
                "duration": "permanente",
                "instructions": None,
            },
            {
                "name_as_written": "atorvastatina",
                "active_ingredient": None,
                "strength": "20 mg",
                "form": "tableta",
                "dose": "1 tableta",
                "frequency": "antes de dormir",
                "duration": "permanente",
                "instructions": None,
            },
            {
                "name_as_written": "insulina glargina",
                "active_ingredient": None,
                "strength": "100 UI/mL",
                "form": "inyección",
                "dose": "18 unidades",
                "frequency": "1 vez al día en la noche",
                "duration": "permanente",
                "instructions": "aplicar a la misma hora",
            },
        ],
    },
]


def _case_rng(case_id: str) -> random.Random:
    digest = hashlib.sha1(f"{BASE_SEED}:{case_id}".encode("utf-8")).digest()
    return random.Random(int.from_bytes(digest[:8], "big"))


def _load_printed_font(
    font_name: str, size: int, win_fonts_dir: Path = WIN_FONTS_DIR
) -> tuple[ImageFont.FreeTypeFont | ImageFont.ImageFont, str]:
    candidates = [win_fonts_dir / font_name, win_fonts_dir / "arial.ttf"]
    for path in candidates:
        if path.exists():
            return ImageFont.truetype(str(path), size=size), path.name
    return ImageFont.load_default(), "default"


def _resolve_handwritten_font(
    hand_index: int,
    size: int,
    fonts_dir: Path = FONTS_DIR,
    win_fonts_dir: Path = WIN_FONTS_DIR,
) -> tuple[ImageFont.FreeTypeFont | ImageFont.ImageFont, str]:
    ttf_files = sorted(fonts_dir.glob("*.ttf")) if fonts_dir.exists() else []
    if ttf_files:
        chosen = ttf_files[hand_index % len(ttf_files)]
        return ImageFont.truetype(str(chosen), size=size), chosen.name
    return _load_printed_font("arial.ttf", size=size, win_fonts_dir=win_fonts_dir)


def _text_width(text: str, font: ImageFont.FreeTypeFont | ImageFont.ImageFont) -> int:
    bbox = font.getbbox(text)
    return int(bbox[2] - bbox[0])


def _wrap_text(
    text: str,
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    max_width: int,
) -> list[str]:
    words = text.split()
    if not words:
        return [""]
    lines: list[str] = []
    current = words[0]
    for word in words[1:]:
        candidate = f"{current} {word}"
        if _text_width(candidate, font) <= max_width:
            current = candidate
        else:
            lines.append(current)
            current = word
    lines.append(current)
    return lines


def _format_line1(line_no: int, line: dict[str, Any]) -> str:
    parts = [
        p
        for p in (line["name_as_written"], line["strength"], line["form"])
        if p is not None
    ]
    return f"{line_no}. {' '.join(parts)}"


def _format_line2(line: dict[str, Any]) -> str:
    head = " ".join(p for p in (line["dose"], line["frequency"]) if p is not None)
    segments: list[str] = []
    if head:
        segments.append(head)
    if line["duration"] is not None:
        segments.append(f"Duración: {line['duration']}")
    if line["instructions"] is not None:
        segments.append(line["instructions"])
    return ". ".join(segments)


def _draw_handwritten_line(
    canvas: Image.Image,
    text: str,
    x: int,
    y: int,
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    ink_rgba: tuple[int, int, int, int],
    rng: random.Random,
    jitter_px: int,
    rot_deg: float,
) -> int:
    bbox = font.getbbox(text)
    text_w = max(1, int(bbox[2] - bbox[0]))
    text_h = max(1, int(bbox[3] - bbox[1]))
    pad = 24
    layer = Image.new("RGBA", (text_w + pad * 2, text_h + pad * 2), (0, 0, 0, 0))
    ldraw = ImageDraw.Draw(layer)
    ldraw.text((pad - bbox[0], pad - bbox[1]), text, font=font, fill=ink_rgba)

    angle = rng.uniform(-rot_deg, rot_deg)
    rotated = layer.rotate(
        angle,
        resample=Image.Resampling.BICUBIC,
        expand=True,
        fillcolor=(0, 0, 0, 0),
    )
    dx = rng.randint(-jitter_px, jitter_px)
    dy = rng.randint(-jitter_px, jitter_px)
    paste_x = max(10, x - pad + dx)
    paste_y = max(10, y - pad + dy)
    canvas.paste(rotated, (paste_x, paste_y), rotated)
    return text_h


def build_truth(case: dict[str, Any], font_name: str) -> dict[str, Any]:
    style = case["style"]
    kind = "rx_printed" if style == "printed" else "rx_handwritten"
    lines_out: list[dict[str, Any]] = []
    for idx, line in enumerate(case["lines"], start=1):
        entry: dict[str, Any] = {"line_no": idx}
        for field in LINE_FIELDS:
            entry[field] = line[field]
        lines_out.append(entry)

    return {
        "image": f"{case['id']}.jpg",
        "kind": kind,
        "tier": "good",
        "difficulty": case.get("difficulty", "normal"),
        "prescription_image_index": 0,
        "prescription_lines": lines_out,
        "boxes": [],
        "unusable_images": [],
        "expected_cum_expediente": None,
        "notes": f"synthetic; font={font_name}",
    }


def render_case(
    case: dict[str, Any],
    images_dir: Path = IMAGES_DIR,
    truth_dir: Path = TRUTH_DIR,
    fonts_dir: Path = FONTS_DIR,
    win_fonts_dir: Path = WIN_FONTS_DIR,
    hand_index: int = 0,
) -> tuple[Path, Path]:
    images_dir.mkdir(parents=True, exist_ok=True)
    truth_dir.mkdir(parents=True, exist_ok=True)

    rng = _case_rng(case["id"])
    is_hand = case["style"] == "handwritten"
    is_hard = case.get("difficulty") == "hard"

    paper_rgb = (248, 244, 234) if is_hand else (250, 248, 242)
    canvas = Image.new("RGBA", (CANVAS_WIDTH, CANVAS_HEIGHT), (*paper_rgb, 255))
    draw = ImageDraw.Draw(canvas)

    # Pre-printed clinic header fonts (always printed, even on handwritten pads)
    header_font, _ = _load_printed_font("arialbd.ttf", 36, win_fonts_dir)
    sub_font, _ = _load_printed_font("arial.ttf", 22, win_fonts_dir)
    title_font, _ = _load_printed_font("arialbd.ttf", 32, win_fonts_dir)
    meta_font, _ = _load_printed_font("arial.ttf", 26, win_fonts_dir)
    footer_font, _ = _load_printed_font("arialbd.ttf", 22, win_fonts_dir)

    margin_x = 85
    usable_w = CANVAS_WIDTH - margin_x * 2
    y = 75

    # Clinic header
    clinic_name = case.get("clinic", "IPS Salud Ejemplo (ficticia)")
    draw.text((margin_x, y), clinic_name, font=header_font, fill=(25, 45, 75, 255))
    y += 48
    draw.text(
        (margin_x, y),
        "NIT 900.000.000-0 (Ficticio) · Servicio Farmacéutico · Colombia",
        font=sub_font,
        fill=(90, 95, 105, 255),
    )
    y += 38
    draw.line(
        [(margin_x, y), (CANVAS_WIDTH - margin_x, y)],
        fill=(40, 70, 110, 255),
        width=3,
    )
    y += 28

    # Title
    title_text = "FÓRMULA MÉDICA"
    title_w = _text_width(title_text, title_font)
    draw.text(
        ((CANVAS_WIDTH - title_w) // 2, y),
        title_text,
        font=title_font,
        fill=(20, 20, 25, 255),
    )
    y += 58

    # Patient and date line
    patient_line = f"Paciente: {case['patient']}"
    date_line = f"Fecha: {case['date']}"
    draw.text((margin_x, y), patient_line, font=meta_font, fill=(30, 30, 35, 255))
    date_w = _text_width(date_line, meta_font)
    draw.text(
        (CANVAS_WIDTH - margin_x - date_w, y),
        date_line,
        font=meta_font,
        fill=(30, 30, 35, 255),
    )
    y += 44
    draw.line(
        [(margin_x, y), (CANVAS_WIDTH - margin_x, y)],
        fill=(180, 180, 185, 255),
        width=2,
    )
    y += 42

    # Body font selection
    if is_hand:
        hand_size = rng.randint(36, 41) if is_hard else rng.randint(44, 56)
        body_font, used_font_name = _resolve_handwritten_font(
            hand_index=hand_index,
            size=hand_size,
            fonts_dir=fonts_dir,
            win_fonts_dir=win_fonts_dir,
        )
        jitter_px = 8 if is_hard else 4
        rot_deg = 3.0 if is_hard else 1.5
        ink_choices = [(22, 34, 78, 240), (28, 30, 42, 238), (18, 42, 92, 232)]
        ink_rgba = rng.choice(ink_choices)
        if is_hard:
            ink_rgba = (ink_rgba[0], ink_rgba[1], ink_rgba[2], 205)
    else:
        body_font, used_font_name = _load_printed_font(
            case.get("font") or "arial.ttf", 30, win_fonts_dir
        )
        sub_body_font, _ = _load_printed_font(
            case.get("font") or "arial.ttf", 26, win_fonts_dir
        )

    # Render prescription lines
    for idx, line in enumerate(case["lines"], start=1):
        line1 = _format_line1(idx, line)
        line2 = _format_line2(line)
        pa_line = (
            f"Principio activo: {line['active_ingredient']}"
            if line["active_ingredient"] is not None
            else None
        )

        if is_hand:
            for wrapped in _wrap_text(line1, body_font, usable_w):
                h = _draw_handwritten_line(
                    canvas,
                    wrapped,
                    margin_x,
                    y,
                    body_font,
                    ink_rgba,
                    rng,
                    jitter_px,
                    rot_deg,
                )
                y += max(h + 14, 52)
            if pa_line:
                for wrapped in _wrap_text(pa_line, body_font, usable_w - 30):
                    h = _draw_handwritten_line(
                        canvas,
                        wrapped,
                        margin_x + 30,
                        y,
                        body_font,
                        ink_rgba,
                        rng,
                        jitter_px,
                        rot_deg,
                    )
                    y += max(h + 12, 48)
            for wrapped in _wrap_text(line2, body_font, usable_w - 30):
                h = _draw_handwritten_line(
                    canvas,
                    wrapped,
                    margin_x + 30,
                    y,
                    body_font,
                    ink_rgba,
                    rng,
                    jitter_px,
                    rot_deg,
                )
                y += max(h + 14, 52)
            y += 28
        else:
            for wrapped in _wrap_text(line1, body_font, usable_w):
                draw.text((margin_x, y), wrapped, font=body_font, fill=(18, 18, 22, 255))
                y += 42
            if pa_line:
                for wrapped in _wrap_text(pa_line, sub_body_font, usable_w - 32):
                    draw.text(
                        (margin_x + 32, y),
                        wrapped,
                        font=sub_body_font,
                        fill=(55, 55, 65, 255),
                    )
                    y += 36
            for wrapped in _wrap_text(line2, sub_body_font, usable_w - 32):
                draw.text(
                    (margin_x + 32, y),
                    wrapped,
                    font=sub_body_font,
                    fill=(35, 35, 42, 255),
                )
                y += 38
            y += 30

    # Signature block near bottom
    sig_y = max(y + 40, CANVAS_HEIGHT - 260)
    sig_y = min(sig_y, CANVAS_HEIGHT - 210)
    draw.line(
        [(margin_x, sig_y), (margin_x + 440, sig_y)],
        fill=(60, 60, 65, 255),
        width=2,
    )
    draw.text(
        (margin_x, sig_y + 12),
        case["doctor"],
        font=sub_font,
        fill=(40, 40, 45, 255),
    )
    draw.text(
        (margin_x, sig_y + 42),
        "Firma y sello médico (ficticio)",
        font=sub_font,
        fill=(105, 105, 112, 255),
    )

    # Synthetic disclaimer footer
    footer_text = "DOCUMENTO SINTÉTICO DE PRUEBA - NO VÁLIDO"
    footer_w = _text_width(footer_text, footer_font)
    footer_y = CANVAS_HEIGHT - 85
    draw.line(
        [(margin_x, footer_y - 16), (CANVAS_WIDTH - margin_x, footer_y - 16)],
        fill=(185, 185, 190, 255),
        width=1,
    )
    draw.text(
        ((CANVAS_WIDTH - footer_w) // 2, footer_y),
        footer_text,
        font=footer_font,
        fill=(150, 40, 40, 255),
    )

    img_path = images_dir / f"{case['id']}.jpg"
    truth_path = truth_dir / f"{case['id']}.json"

    canvas.convert("RGB").save(img_path, format="JPEG", quality=92)
    truth = build_truth(case, used_font_name)
    truth_path.write_text(
        json.dumps(truth, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return img_path, truth_path


def generate_all(
    images_dir: Path = IMAGES_DIR,
    truth_dir: Path = TRUTH_DIR,
    fonts_dir: Path = FONTS_DIR,
    win_fonts_dir: Path = WIN_FONTS_DIR,
    cases: list[dict[str, Any]] | None = None,
) -> list[tuple[Path, Path]]:
    selected_cases = CASES if cases is None else cases
    written: list[tuple[Path, Path]] = []
    hand_idx = 0
    for case in selected_cases:
        idx_for_case = hand_idx if case["style"] == "handwritten" else 0
        if case["style"] == "handwritten":
            hand_idx += 1
        pair = render_case(
            case,
            images_dir=images_dir,
            truth_dir=truth_dir,
            fonts_dir=fonts_dir,
            win_fonts_dir=win_fonts_dir,
            hand_index=idx_for_case,
        )
        written.append(pair)
    return written


def main() -> None:
    written = generate_all()
    print(f"Generated {len(written)} synthetic prescriptions:")
    for img_path, truth_path in written:
        rel_img = img_path.relative_to(ROOT)
        rel_truth = truth_path.relative_to(ROOT)
        print(f"  {rel_img}  ->  {rel_truth}")


if __name__ == "__main__":
    main()
