"""Time POST /confirmar on the live site with a saved scan result (spends no Gemini scan).

Usage: py -3 video/check_confirm.py <saved review page> [tries]
"""
import html
import pathlib
import re
import sys
import time
import urllib.parse
import urllib.request

BASE = "https://mediclaro.onrender.com"
src = pathlib.Path(sys.argv[1]).read_text(encoding="utf-8")
ext = html.unescape(re.search(r'name="extraction_json" value="([^"]*)"', src).group(1))
data = urllib.parse.urlencode({"extraction_json": ext, "model_used": "x", "elapsed_s": "1",
                               "f-3-frequency": "1-0-0", "ok-3-frequency": "1"}).encode()
for i in range(int(sys.argv[2]) if len(sys.argv) > 2 else 1):
    t = time.time()
    try:
        r = urllib.request.urlopen(urllib.request.Request(BASE + "/confirmar?lang=en", data=data), timeout=150)
        body = r.read().decode("utf-8", "replace")
        banner = "alert banner" if "SEVERE / MODERATE" in body else "NO banner"
        print(f"{time.strftime('%H:%M:%S')} {r.status} {time.time() - t:.1f}s {banner}", flush=True)
    except Exception as exc:  # noqa: BLE001
        print(f"{time.strftime('%H:%M:%S')} ERR {exc} {time.time() - t:.1f}s", flush=True)
