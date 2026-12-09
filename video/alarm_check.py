"""Local check of the alarms flow at 390 px (no Gemini scan: posts a fixed extraction).

Usage: py video/alarm_check.py http://127.0.0.1:8777 out_dir
"""

from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8777"
OUT = Path(sys.argv[2] if len(sys.argv) > 2 else "video/build/alarm-check")
OUT.mkdir(parents=True, exist_ok=True)


def fv(value):
    return {"value": value, "confidence": "high", "unreadable": False}


def line(no, name, active, strength, dose, freq, duration, instructions=None):
    return {
        "line_no": no,
        "name_as_written": fv(name),
        "active_ingredient": fv(active),
        "strength": fv(strength),
        "form": fv("tableta"),
        "dose": fv(dose),
        "frequency": fv(freq),
        "duration": fv(duration),
        "instructions": fv(instructions),
    }


EXTRACTION = {
    "prescription_image_index": 0,
    "prescription_lines": [
        line(1, "Losartán 50 mg", "losartán", "50 mg", "1 tableta", "cada 12 horas", "permanente"),
        line(2, "Valsartán + indapamida tableta recubierta", None, "160 mg + 2.5 mg",
             "1 tableta", "1 al día", "permanente"),
        line(3, "Metformina 850 mg", "metformina", "850 mg", "1 tableta", "cada 12 horas",
             "30 días", "con las comidas"),
    ],
    "boxes": [],
    "unusable_images": [],
}

FORM_HTML = """<form id=f method=post action="{base}/confirmar?lang={lang}">
<input type=hidden name=extraction_json value='{data}'></form>
<script>document.getElementById('f').submit()</script>"""


def run(lang: str) -> dict:
    errors: list[str] = []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        ctx = browser.new_context(
            viewport={"width": 390, "height": 844},
            device_scale_factor=2,
            locale="es-CO" if lang == "es" else "en-US",
            timezone_id="America/Bogota",
        )
        ctx.grant_permissions(["notifications"], origin=BASE)
        page = ctx.new_page()
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: errors.append(str(e)))
        # 07:58 local: the 08:00 group is the next dose.
        page.clock.install(time=datetime(2026, 12, 9, 7, 58, 0))

        page.goto(f"{BASE}/?lang={lang}")
        data = json.dumps(EXTRACTION, ensure_ascii=False).replace("'", "&#39;")
        page.set_content(FORM_HTML.format(base=BASE, lang=lang, data=data))
        page.wait_for_selector(".pastillero", timeout=60000)
        page.wait_for_timeout(800)
        page.screenshot(path=str(OUT / f"{lang}-horario-top.png"))
        page.locator("#heading-alarmas").scroll_into_view_if_needed()
        page.wait_for_timeout(300)
        page.screenshot(path=str(OUT / f"{lang}-horario-alarmas.png"))
        next_dose = page.locator("#next-dose").inner_text()

        with page.expect_download() as dl:
            page.locator("form[action='/calendario.ics'] button").click()
        ics = Path(dl.value.path()).read_text(encoding="utf-8")

        page.locator("#alarm-save").click()
        page.wait_for_url("**/alarmas*")
        page.wait_for_timeout(800)
        page.screenshot(path=str(OUT / f"{lang}-alarmas.png"), full_page=True)
        page.locator("#alarm-enable").click()
        page.wait_for_timeout(1000)
        status = page.locator("#alarm-status").inner_text()

        # Time passes to 08:00:30: the due dialog should open.
        page.clock.fast_forward("02:40")
        page.wait_for_timeout(1500)
        page.screenshot(path=str(OUT / f"{lang}-alarmas-due.png"))
        due_open = page.evaluate(
            "() => { const d = document.getElementById('alarm-due');"
            " return !!d && (d.open || d.classList.contains('is-open')); }"
        )
        page.locator("#alarm-taken").click()
        page.wait_for_timeout(500)
        taken = page.evaluate(
            "() => localStorage.getItem('mediclaro.taken.2026-12-09')"
        )
        page.screenshot(path=str(OUT / f"{lang}-alarmas-after.png"), full_page=True)
        browser.close()
    return {
        "lang": lang,
        "errors": errors,
        "next_dose": next_dose,
        "status": status,
        "due_open": due_open,
        "taken": taken,
        "ics_events": ics.count("BEGIN:VEVENT"),
        "ics_alarms": ics.count("BEGIN:VALARM"),
    }


if __name__ == "__main__":
    for lang in ("es", "en"):
        print(json.dumps(run(lang), ensure_ascii=False))
