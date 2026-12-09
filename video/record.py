"""Record the live-site scenes (2-6) at phone size in one continuous take.

Writes video/build/rec/<id>.webm (780x1688, from a 390x844 viewport at DSF 2), marks.json
(scene start/end seconds in that video), the downloaded schedule PNG and .ics.
Spends one Gemini scan (the built-in example) and one alerts call.
"""
import base64
import json
import pathlib
import sys
import time
import urllib.request

from playwright.sync_api import sync_playwright

HERE = pathlib.Path(__file__).parent
BUILD = HERE / "build"
REC = BUILD / "rec"
BASE = "https://mediclaro.onrender.com"
PAD = 0.9  # seconds of picture after the narration ends
# Optional: a saved review page (a real /ejemplo result). The example tap then shows the app's real
# reading panel, and the saved page is served as the answer, so no Gemini scan is spent.
DRY = sys.argv[1] if len(sys.argv) > 1 else None
REPLAY_DELAY_S = 9.0

scenes = {s["slug"]: s for s in json.loads((BUILD / "voice" / "scenes.json").read_text(encoding="utf-8"))}

TAP_JS = r"""
Object.defineProperty(navigator, 'canShare', {value: undefined, configurable: true});
addEventListener('pointerdown', e => {
  const d = document.createElement('div');
  d.style.cssText = `position:fixed;left:${e.clientX-22}px;top:${e.clientY-22}px;width:44px;height:44px;
    border-radius:50%;background:rgba(31,63,191,.28);border:2px solid rgba(31,63,191,.7);
    pointer-events:none;z-index:2147483647;transition:transform .5s ease-out,opacity .5s ease-out;`;
  document.documentElement.appendChild(d);
  requestAnimationFrame(() => { d.style.transform = 'scale(1.8)'; d.style.opacity = '0'; });
  setTimeout(() => d.remove(), 700);
}, true);
"""


def warm_up():
    for i in range(40):
        try:
            with urllib.request.urlopen(BASE + "/health", timeout=60) as r:
                if r.status == 200:
                    print("render warm after", i, "tries")
                    return
        except Exception as exc:  # noqa: BLE001
            print("waiting for Render:", exc)
        time.sleep(5)
    sys.exit("Render did not wake up")


def main():
    warm_up()
    REC.mkdir(parents=True, exist_ok=True)
    marks = {}
    with sync_playwright() as p:
        browser = p.chromium.launch()
        ctx = browser.new_context(
            viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=False,
            accept_downloads=True, record_video_dir=str(REC), record_video_size={"width": 780, "height": 1688},
        )
        ctx.add_init_script(TAP_JS)
        if DRY:  # replay a saved review page instead of spending a scan
            saved = pathlib.Path(DRY).read_text(encoding="utf-8")
            def replay(route):
                if route.request.method != "POST":
                    return route.continue_()
                time.sleep(REPLAY_DELAY_S)  # about what the real scan took (12 s)
                route.fulfill(body=saved, content_type="text/html; charset=utf-8")
            ctx.route(BASE + "/ejemplo", replay)
            # The review scene reloads the same page with a GET: a form POST made from the
            # route-fulfilled page never completed in headless Chromium.
            ctx.route(BASE + "/__review", lambda r: r.fulfill(body=saved, content_type="text/html; charset=utf-8"))
        pg = ctx.new_page()
        t0 = time.monotonic()
        now = lambda: round(time.monotonic() - t0, 3)  # noqa: E731

        def start(slug):
            marks[slug] = {"start": now()}
            return time.monotonic()

        def hold(slug, began, extra=PAD):
            left = scenes[slug]["duration"] + extra - (time.monotonic() - began)
            if left > 0:
                pg.wait_for_timeout(left * 1000)
            marks[slug]["end"] = now()

        def tap(locator):
            locator.scroll_into_view_if_needed()
            box = locator.bounding_box()
            pg.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2, steps=8)
            pg.wait_for_timeout(250)
            pg.mouse.click(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)

        def glide(to_y, ms=1600):
            pg.evaluate("""([y, ms]) => new Promise(res => {
                const s = scrollY, t0 = performance.now();
                const f = t => { const k = Math.min(1, (t - t0) / ms), e = k < .5 ? 2*k*k : 1 - Math.pow(-2*k + 2, 2)/2;
                  scrollTo(0, s + (y - s) * e); k < 1 ? requestAnimationFrame(f) : res(); };
                requestAnimationFrame(f); })""", [to_y, ms])

        def glide_to(selector, offset=120, ms=1600):
            y = pg.evaluate("([s,o]) => document.querySelector(s).getBoundingClientRect().top + scrollY - o",
                            [selector, offset])
            glide(max(0, y), ms)

        def overlay_image(path, hold_ms):
            data = base64.b64encode(pathlib.Path(path).read_bytes()).decode()
            pg.evaluate("""d => { const o = document.createElement('div'); o.id = 'demo-ov';
              o.style.cssText = 'position:fixed;inset:0;z-index:2147483646;background:#1B1B1A;display:flex;' +
                'align-items:center;justify-content:center;opacity:0;transition:opacity .4s';
              const i = new Image(); i.src = 'data:image/png;base64,' + d;
              i.style.cssText = 'max-width:100%;max-height:100%;object-fit:contain';
              o.appendChild(i); document.body.appendChild(o); requestAnimationFrame(() => o.style.opacity = 1); }""", data)
            pg.wait_for_timeout(hold_ms)
            pg.evaluate("() => { const o = document.getElementById('demo-ov'); o.style.opacity = 0; setTimeout(() => o.remove(), 450); }")
            pg.wait_for_timeout(500)

        def toast(title, lines, hold_ms):
            pg.evaluate("""([t, ls]) => { const o = document.createElement('div'); o.id = 'demo-toast';
              o.style.cssText = 'position:fixed;left:16px;right:16px;top:90px;z-index:2147483646;background:#fff;' +
                'border:1px solid #E4DFD5;border-radius:18px;padding:16px 18px;box-shadow:0 12px 30px rgba(0,0,0,.18);' +
                'font:15px/1.45 "IBM Plex Mono",monospace;color:#1B1B1A;opacity:0;transform:translateY(-12px);transition:all .35s';
              o.innerHTML = '<div style="font:600 17px/1.3 system-ui,sans-serif;margin-bottom:8px">' + t + '</div>' +
                ls.map(l => '<div>' + l + '</div>').join('');
              document.body.appendChild(o); requestAnimationFrame(() => { o.style.opacity = 1; o.style.transform = 'none'; }); }""",
                        [title, lines])
            pg.wait_for_timeout(hold_ms)
            pg.evaluate("() => document.getElementById('demo-toast').remove()")

        try:
            # ---- 2 home: Spanish first, switch to English
            pg.goto(BASE + "/?lang=es")
            pg.wait_for_load_state("networkidle")
            pg.wait_for_timeout(800)
            began = start("home")
            pg.wait_for_timeout(1800)
            tap(pg.locator("a.lang-option[lang=en]"))
            pg.wait_for_load_state("networkidle")
            pg.wait_for_timeout(1500)
            glide_to("#example-form", offset=420, ms=2200)
            hold("home", began)

            # ---- 3 scan: the built-in example (1 Gemini scan)
            began = start("scan")
            tap(pg.locator("#example-button"))
            pg.wait_for_url("**/ejemplo", timeout=180000)
            pg.wait_for_load_state("networkidle")
            marks["scan"]["loaded"] = now()
            pg.wait_for_timeout(1200)
            hold("scan", began, extra=0.0)

            # ---- 4 review
            (BUILD / "revisar.html").write_text(pg.content(), encoding="utf-8")
            if DRY:
                pg.goto(BASE + "/__review")
                pg.wait_for_load_state("networkidle")
                pg.wait_for_timeout(600)
            began = start("review")
            pg.wait_for_timeout(4200)                       # warfarin NOT VERIFIED + Box missing
            glide(360, 1800)                                # ibuprofen VERIFIED INVIMA
            pg.wait_for_timeout(2600)
            checks = pg.locator("input[data-required-check]")
            for i in range(checks.count()):
                cb = checks.nth(i)
                cb_id = cb.get_attribute("id")
                field = pg.locator(f"[data-review-input='{cb_id}']")
                glide_to(f"#{cb_id}", offset=330, ms=1800)
                pg.wait_for_timeout(2200)
                if field.count() and not field.input_value().strip() and cb_id.endswith("frequency"):
                    tap(field)
                    pg.keyboard.type("1-0-0", delay=260)
                    pg.wait_for_timeout(500)
                lab = pg.locator(f"label[for='{cb_id}']")
                if not lab.count():
                    lab = cb.locator("xpath=ancestor::label")
                if not cb.is_checked():  # typing already ticks it (static/revisar.js)
                    tap(lab.first if lab.count() else cb)
                pg.wait_for_timeout(900)
            hold("review", began)
            tap(pg.locator("#review-submit"))
            print("submitted review", now(), flush=True)
            pg.wait_for_selector(".pastillero", timeout=90000)
            print("schedule loaded", now(), pg.url, flush=True)
            pg.wait_for_timeout(500)

            # ---- 5 schedule
            began = start("schedule")
            pg.wait_for_timeout(3000)
            glide_to(".pastillero", offset=150, ms=1500)
            pg.wait_for_timeout(600)
            tap(pg.locator(".dose-toggle").first)
            pg.wait_for_timeout(1600)
            glide(pg.evaluate("document.body.scrollHeight") - 1500, 1800)
            pg.wait_for_timeout(1500)
            marks["schedule"]["dl_tap"] = now()
            with pg.expect_download() as dl:
                tap(pg.locator("#download-phone-form button"))
            png = BUILD / "my-schedule-phone.png"
            dl.value.save_as(png)
            marks["schedule"]["dl_saved"] = now()  # compose.py cuts the wait between these
            pg.wait_for_timeout(300)
            overlay_image(png, 4200)
            with pg.expect_download() as dl:
                tap(pg.locator("form[action='/calendario.ics'] button"))
            ics = BUILD / "my-schedule.ics"
            dl.value.save_as(ics)
            events = [l.split(":", 1)[1] for l in ics.read_text(encoding="utf-8").splitlines() if l.startswith("SUMMARY:")]
            toast("my-schedule.ics added", [f"&#128197; {e}" for e in events[:3]], 2600)
            hold("schedule", began, extra=0.4)
            tap(pg.locator("form[action='/alertas'] button").last)
            pg.wait_for_url("**/alertas", timeout=120000)
            pg.wait_for_load_state("networkidle")
            pg.wait_for_timeout(500)

            # ---- 6 alerts
            began = start("alerts")
            pg.wait_for_timeout(5000)
            glide(260, 2200)
            pg.wait_for_timeout(4500)
            glide(560, 2000)
            hold("alerts", began, extra=1.2)

        except Exception:
            import traceback; traceback.print_exc()
            pg.screenshot(path=str(BUILD / "error.png"))
            (BUILD / "error.html").write_text(pg.content(), encoding="utf-8")
            print("failed at", pg.url, json.dumps(marks))
            raise
        marks["video"] = str(pg.video.path())
        ctx.close()
        browser.close()
    (REC / "marks.json").write_text(json.dumps(marks, indent=1), encoding="utf-8")
    print(json.dumps(marks, indent=1))


if __name__ == "__main__":
    main()
