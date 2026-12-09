"""Devpost gallery: 2x English screenshots of the live site + a 1200x800 thumbnail -> docs/devpost/.

Replays a saved "Try an example" result (build/revisar-live-take.html, a real scan), so no Gemini
scan is spent. Confirm and Alerts run live (Alerts makes one plain-language rewrite call).
"""
import pathlib
import sys
import time

from playwright.sync_api import sync_playwright

HERE = pathlib.Path(__file__).parent
ROOT = HERE.parent
OUT = ROOT / "docs" / "devpost"
BASE = "https://mediclaro.onrender.com"
SAVED = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else HERE / "build" / "revisar-live-take.html"
FONTS = ROOT / "static" / "fonts"


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    saved = SAVED.read_text(encoding="utf-8")
    with sync_playwright() as p:
        b = p.chromium.launch()
        ctx = b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, accept_downloads=True)

        def replay(route):
            if route.request.method != "POST":
                return route.continue_()
            time.sleep(6)
            route.fulfill(body=saved, content_type="text/html; charset=utf-8")

        ctx.route(BASE + "/ejemplo", replay)
        pg = ctx.new_page()
        pg.goto(BASE + "/?lang=en")
        pg.wait_for_load_state("networkidle")
        pg.screenshot(path=str(OUT / "01-home.png"), full_page=True)

        # Reading panel: let inicio.js show it, but keep the form from submitting for this shot.
        pg.evaluate("""() => document.getElementById('example-form').addEventListener(
            'submit', e => e.preventDefault(), {once: true})""")
        pg.click("#example-button")
        pg.wait_for_timeout(3000)
        pg.evaluate("document.getElementById('reading-panel').scrollIntoView({block: 'center'})")
        pg.wait_for_timeout(600)
        pg.screenshot(path=str(OUT / "02-reading.png"))
        pg.goto(BASE + "/?lang=en")
        pg.wait_for_load_state("networkidle")
        pg.click("#example-button", no_wait_after=True)
        pg.wait_for_selector("#review-submit", timeout=60000)
        pg.wait_for_load_state("networkidle")
        pg.wait_for_timeout(500)
        pg.screenshot(path=str(OUT / "03-review.png"))  # viewport: the sticky Confirm bar stays at the bottom

        # Saved page: reload it with a GET so the form posts normally (see record.py).
        ctx.route(BASE + "/__review", lambda r: r.fulfill(body=saved, content_type="text/html; charset=utf-8"))
        pg.goto(BASE + "/__review")
        pg.wait_for_load_state("networkidle")
        pg.click("#f-3-frequency")
        pg.keyboard.type("1-0-0")
        pg.locator("#f-3-frequency").scroll_into_view_if_needed()
        pg.evaluate("window.scrollBy(0, 160)")
        pg.wait_for_timeout(400)
        pg.screenshot(path=str(OUT / "04-review-confirm.png"))

        pg.click("#review-submit", no_wait_after=True)
        pg.wait_for_selector(".pastillero", timeout=90000)
        pg.wait_for_load_state("networkidle")
        pg.locator(".dose-toggle").first.click()
        pg.wait_for_timeout(400)
        pg.screenshot(path=str(OUT / "05-schedule.png"))
        with pg.expect_download() as dl:
            pg.click("#download-phone-form button")
        dl.value.save_as(OUT / "07-schedule-image.png")

        pg.click("form[action='/alertas'] button >> nth=-1", no_wait_after=True)
        pg.wait_for_url("**/alertas", timeout=120000)
        pg.wait_for_load_state("networkidle")
        pg.screenshot(path=str(OUT / "06-alerts.png"))

        # Thumbnail: 1200x800, the schedule screen in a phone frame.
        shot = (OUT / "05-schedule.png").as_uri()
        html = f"""<html><head><meta charset='utf-8'><style>
          @font-face {{ font-family: Brico; src: url('{(FONTS / 'BricolageGrotesque-Variable.ttf').as_uri()}'); font-weight: 200 800; }}
          @font-face {{ font-family: Plex; src: url('{(FONTS / 'IBMPlexMono-SemiBold.ttf').as_uri()}'); }}
          * {{ margin: 0; box-sizing: border-box; }}
          body {{ width: 1200px; height: 800px; background: #EFECE6; font-family: Brico; color: #1B1B1A; overflow: hidden; position: relative; }}
          .brand {{ display: flex; align-items: center; gap: 14px; font-weight: 800; font-size: 40px; }}
          .dot {{ width: 46px; height: 46px; border-radius: 50%; border: 6px solid #1F3FBF; display: grid; place-items: center; }}
          .dot i {{ width: 18px; height: 11px; border-radius: 6px; background: #1F3FBF; transform: rotate(-35deg); }}
          mark {{ background: linear-gradient(transparent 12%, #F2D63A 12%, #F2D63A 88%, transparent 88%); padding: 0 .1em; color: inherit; }}
          .phone {{ position: absolute; left: 790px; top: 60px; width: 330px; height: 714px; border-radius: 40px;
                    border: 12px solid #1B1B1A; overflow: hidden; background: #EFECE6; box-shadow: 0 30px 60px rgba(0,0,0,.22); }}
          .phone img {{ width: 100%; display: block; }}
        </style></head><body>
          <div style="position:absolute;left:80px;top:90px;width:660px">
            <div class="brand"><span class="dot"><i></i></span>MediClaro</div>
            <h1 style="font-size:64px;line-height:1.04;font-weight:800;letter-spacing:-.02em;margin-top:54px">
              One photo of your prescription and pill boxes → <mark>a schedule you checked.</mark></h1>
            <p style="font-size:27px;color:#5F5B52;margin-top:30px;line-height:1.35">Checked against Colombia's INVIMA registry,
              with interaction alerts in plain Spanish or English.</p>
            <p style="font:20px Plex;color:#1F3FBF;margin-top:40px;letter-spacing:.04em">GEMINI READS · CODE DECIDES · YOU CONFIRM</p>
          </div>
          <div class="phone"><img src="{shot}"></div></body></html>"""
        page = HERE / "build" / "thumbnail.html"
        page.write_text(html, encoding="utf-8")
        t = b.new_page(viewport={"width": 1200, "height": 800})
        t.goto(page.as_uri())
        t.wait_for_timeout(500)
        t.screenshot(path=str(OUT / "thumbnail.png"))
        b.close()
    for f in sorted(OUT.glob("*.png")):
        print(f.name, f.stat().st_size // 1024, "KB")


if __name__ == "__main__":
    main()
