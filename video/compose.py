"""Edit the demo: title cards + phone take + voice-over + burned-in captions -> video/mediclaro-demo-en.mp4.

Inputs: build/voice/scenes.json (make_voice.py), build/rec/marks.json + the .webm (record.py).
Outputs: mediclaro-demo-en.mp4, captions.srt, build/cards/*.png, build/clips/*.mp4.
"""
import json
import pathlib
import re
import subprocess

from playwright.sync_api import sync_playwright

HERE = pathlib.Path(__file__).parent
ROOT = HERE.parent
BUILD = HERE / "build"
CARDS = BUILD / "cards"
CLIPS = BUILD / "clips"
FONTS = ROOT / "static" / "fonts"
W, H, FPS = 1920, 1080, 30
LEAD = 0.35   # silence before each scene's narration
TAIL = 0.55   # picture after it
# Playwright's screencast paints the 390x844 viewport into the top-left of the 780x1688 frame
# (device scale factor is not applied to video), so clips crop it and scale it up 1.18x.
PHONE = {"x": 250, "y": 40, "w": 462, "h": 1000}

scenes = json.loads((BUILD / "voice" / "scenes.json").read_text(encoding="utf-8"))
marks = json.loads((BUILD / "rec" / "marks.json").read_text(encoding="utf-8"))

# Dead time in the take to drop (video seconds): the wait while the server draws the schedule
# PNG, between the tap on "Download my schedule" and the file arriving (marked by record.py).
_s = marks["schedule"]
CUTS = {"schedule": [(_s["dl_tap"] + 1.2, _s["dl_saved"] + 0.2)]} if "dl_tap" in _s else {}
TAKE = marks["video"]

PANEL = {
    "home": ("Live · mediclaro.onrender.com", "A photo in.<br>A schedule you can check, out."),
    "scan": ("Step 1 · Photos", "Gemini reads.<br>That is its only job."),
    "review": ("Step 2 · Review", "Nothing is scheduled<br>until you confirm."),
    "schedule": ("Step 3 · Schedule", "Today's pillbox,<br>drawn by code."),
    "alerts": ("Step 4 · Alerts", "Interactions from DDInter,<br>not from the model."),
}

BASE_CSS = f"""
@font-face {{ font-family: 'Brico'; src: url('{(FONTS / 'BricolageGrotesque-Variable.ttf').as_uri()}'); font-weight: 200 800; }}
@font-face {{ font-family: 'Plex'; src: url('{(FONTS / 'IBMPlexMono-SemiBold.ttf').as_uri()}'); }}
* {{ box-sizing: border-box; margin: 0; padding: 0; }}
html, body {{ width: {W}px; height: {H}px; overflow: hidden; }}
body {{ font-family: 'Brico', sans-serif; color: #1B1B1A; }}
.paper {{ background: #EFECE6; }}
.kicker {{ font: 26px 'Plex', monospace; letter-spacing: .06em; text-transform: uppercase; color: #1F3FBF; }}
.brand {{ display: flex; align-items: center; gap: 14px; font-weight: 800; font-size: 34px; }}
.dot {{ width: 40px; height: 40px; border-radius: 50%; border: 5px solid #1F3FBF; display: grid; place-items: center; }}
.dot i {{ width: 16px; height: 10px; border-radius: 6px; background: #1F3FBF; transform: rotate(-35deg); }}
mark {{ background: linear-gradient(transparent 12%, #F2D63A 12%, #F2D63A 88%, transparent 88%); color: inherit; padding: 0 .12em; }}
"""
BRAND = '<div class="brand"><span class="dot"><i></i></span>MediClaro</div>'


def img(rel):
    return (ROOT / rel).as_uri()


def card_html(slug):
    if slug == "hook":
        return f"""<body class="paper"><div style="position:absolute;left:120px;top:110px;width:820px">
          {BRAND}
          <h1 style="font-size:96px;line-height:1.02;font-weight:800;margin-top:70px;letter-spacing:-.02em">
            One prescription.<br><mark>Different names</mark><br>on every box.</h1>
          <p class="kicker" style="margin-top:44px;color:#5F5B52">Colombia · fórmula médica + pharmacy boxes</p></div>
          <div style="position:absolute;left:1010px;top:70px;width:560px;height:760px;overflow:hidden;border-radius:10px;
               transform:rotate(-3deg);box-shadow:0 30px 60px rgba(0,0,0,.18)">
            <img src="{img('samples/2-formula-warfarina-ibuprofeno-omeprazol.jpg')}" style="width:560px"></div>
          <img src="{img('samples/2-caja-motrin-ibuprofeno-400.jpg')}" style="position:absolute;left:1340px;top:420px;width:520px;
               transform:rotate(5deg);border-radius:12px;box-shadow:0 24px 50px rgba(0,0,0,.25)">
          <img src="{img('samples/2-caja-ulcepar-omeprazol-20.jpg')}" style="position:absolute;left:1180px;top:640px;width:470px;
               transform:rotate(-6deg);border-radius:12px;box-shadow:0 24px 50px rgba(0,0,0,.25)">
          <p style="position:absolute;left:1010px;top:30px;font:18px 'Plex';color:#5F5B52">Fictional sample · samples/ set 2</p></body>"""
    if slug == "tech":
        rows = [("Reads the photos", "Gemini 3.5 Flash-Lite, free tier"),
                ("Checks each medicine", "INVIMA CUM registry (Colombia)"),
                ("Finds interactions", "DDInter 2.0 curated database"),
                ("Explains them", "openFDA label → plain language, linked to DailyMed"),
                ("Runs on", "FastAPI · Render free plan · open source")]
        li = "".join(f'<div style="display:flex;gap:24px;padding:18px 0;border-bottom:2px solid #E4DFD5">'
                     f'<span style="width:300px;font-weight:700;font-size:30px">{a}</span>'
                     f'<span style="font-size:30px;color:#5F5B52">{b}</span></div>' for a, b in rows)
        stat = lambda n, l, c: (f'<div style="background:#fff;border-radius:24px;padding:30px 34px;margin-bottom:22px;border:2px solid #E4DFD5">'  # noqa: E731
                                f'<div style="font-size:92px;font-weight:800;line-height:1;color:{c}">{n}</div>'
                                f'<div style="font-size:27px;margin-top:10px">{l}</div></div>')
        return f"""<body class="paper"><div style="position:absolute;left:120px;top:90px;width:900px">
          <p class="kicker">Under the hood</p>
          <h1 style="font-size:66px;font-weight:800;margin:18px 0 26px;letter-spacing:-.01em">AI reads. Code decides.</h1>{li}</div>
          <div style="position:absolute;left:1120px;top:90px;width:680px">
          <p class="kicker">Evaluation · 20 held-out test photos</p><div style="height:26px"></div>
          {stat('98%', 'names and strengths read correctly (51 / 52)', '#1F3FBF')}
          {stat('100%', 'scheduled lines right after the app’s checks (29 / 29)', '#1F7A4D')}
          {stat('0', 'dangerous schedule errors · 9 of the 20 photos blurred', '#C2261B')}
          <p style="font:18px 'Plex';color:#5F5B52">Source: EVAL.md · gemini-3.5-flash-lite · 2026-12-08</p></div></body>"""
    if slug == "failure":
        return f"""<body class="paper"><div style="position:absolute;left:120px;top:90px;width:900px">
          <p class="kicker" style="color:#C2261B">A failure, shown honestly</p>
          <h1 style="font-size:64px;font-weight:800;margin:18px 0 40px;line-height:1.05">The model dropped “at night”,<br>and was sure of it.</h1>
          <div style="background:#fff;border-radius:24px;border:2px solid #E4DFD5;padding:30px 36px;font-size:30px">
            <div style="color:#5F5B52;font-size:24px">Prescribed (Lipitor, line 3)</div>
            <div style="font-family:'Plex';font-size:36px;margin:6px 0 22px">1 vez al día <mark>en la noche</mark></div>
            <div style="color:#5F5B52;font-size:24px">Model read · confidence: high</div>
            <div style="font-family:'Plex';font-size:36px;margin:6px 0 22px">1 vez al día</div>
            <div style="color:#1F7A4D;font-weight:700">Schedule still right (20:00) ✓<br><span style="color:#5F5B52;font-weight:400">2 of the 20 test photos had a silent error like this.</span></div></div>
          <p style="font:20px 'Plex';color:#5F5B52;margin-top:18px">EVAL.md · failure 1 · rx_print_01.jpg (fictional)</p></div>
          <div style="position:absolute;left:1120px;top:90px;width:640px;height:800px;overflow:hidden;border-radius:12px;
               box-shadow:0 30px 60px rgba(0,0,0,.18);transform:rotate(2deg)">
            <img src="{img('eval/images/rx_print_01.jpg')}" style="width:640px"></div></body>"""
    if slug == "close":
        return f"""<body class="paper" style="display:flex;flex-direction:column;align-items:center;padding-top:150px;text-align:center">
          <div style="transform:scale(1.7);margin-bottom:60px">{BRAND}</div>
          <h1 style="font-size:84px;font-weight:800;letter-spacing:-.02em"><mark>Information,</mark> not medical advice.</h1>
          <p style="font-size:36px;color:#5F5B52;margin-top:26px">It gets you to your pharmacist with the right questions.</p>
          <p style="font:40px 'Plex';color:#1F3FBF;margin-top:60px">mediclaro.onrender.com</p>
          <p style="font:30px 'Plex';color:#1B1B1A;margin-top:16px">github.com/JuanCastellanos1/mediclaro</p></body>"""
    raise KeyError(slug)


def frame_html(slug):
    kicker, title = PANEL[slug]
    p = PHONE
    return f"""<body style="background:transparent">
      <div style="position:absolute;left:{p['x']}px;top:{p['y']}px;width:{p['w']}px;height:{p['h']}px;border-radius:34px;
           box-shadow:0 0 0 14px #1B1B1A, 0 0 0 3000px #EFECE6"></div>
      <div style="position:absolute;left:{p['x'] - 14}px;top:{p['y'] - 14}px;width:{p['w'] + 28}px;height:{p['h'] + 28}px;
           border-radius:46px;box-shadow:0 40px 80px rgba(0,0,0,.22)"></div>
      <div style="position:absolute;left:860px;top:120px;width:960px">{BRAND}
        <p class="kicker" style="margin-top:70px">{kicker}</p>
        <h1 style="font-size:80px;line-height:1.04;font-weight:800;letter-spacing:-.02em;margin-top:20px">{title}</h1></div></body>"""


def render_pngs():
    CARDS.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page(viewport={"width": W, "height": H})
        for s in scenes:
            slug = s["slug"]
            transparent = slug in PANEL
            html = frame_html(slug) if transparent else card_html(slug)
            page = CARDS / f"{slug}.html"  # a file:// page, so the sample images load
            page.write_text(f"<html><head><meta charset='utf-8'><style>{BASE_CSS}</style></head>{html}</html>",
                            encoding="utf-8")
            pg.goto(page.as_uri())
            pg.wait_for_timeout(400)
            pg.screenshot(path=str(CARDS / f"{slug}.png"), omit_background=transparent)
        b.close()


def run(cmd):
    subprocess.run(cmd, check=True)


def take_segments(slug):
    m = marks[slug]
    segs = [(m["start"], m["end"])]
    for a, b in CUTS.get(slug, []):
        new = []
        for s, e in segs:
            if a <= s or b >= e:
                new.append((s, e))
            else:
                new += [(s, a), (b, e)]
        segs = new
    return segs


def make_clip(i, s):
    slug, narr = s["slug"], s["duration"]
    out = CLIPS / f"{i:02d}-{slug}.mp4"
    voice = ["-i", s["wav"]]
    if slug in PANEL:
        segs = take_segments(slug)
        picture = sum(e - a for a, e in segs)
        dur = max(picture, LEAD + narr + TAIL)
        trims = "".join(f"[0:v]trim={a}:{e},setpts=PTS-STARTPTS[t{k}];" for k, (a, e) in enumerate(segs))
        cat = "".join(f"[t{k}]" for k in range(len(segs))) + f"concat=n={len(segs)}:v=1:a=0[take];"
        fc = (trims + cat +
              f"[take]crop=390:844:0:0,fps={FPS},scale={PHONE['w']}:{PHONE['h']}:flags=lanczos,tpad=stop_mode=clone:stop_duration=30[ph];"
              f"color=c=0xEFECE6:s={W}x{H}:r={FPS}:d={dur}[bg];"
              f"[bg][ph]overlay={PHONE['x']}:{PHONE['y']}:shortest=1[v0];[v0][1:v]overlay=0:0[v1];"
              f"[v1]fade=in:st=0:d=0.25:color=0xEFECE6,fade=out:st={dur - 0.25}:d=0.25:color=0xEFECE6,format=yuv420p[v];"
              f"[2:a]adelay={int(LEAD * 1000)}|{int(LEAD * 1000)},apad,atrim=0:{dur}[a]")
        run(["ffmpeg", "-v", "error", "-y", "-i", TAKE, "-loop", "1", "-i", str(CARDS / f"{slug}.png"), *voice,
             "-filter_complex", fc, "-map", "[v]", "-map", "[a]", "-t", f"{dur}",
             "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-r", str(FPS), "-c:a", "aac", "-b:a", "192k",
             "-ar", "48000", str(out)])
    else:
        dur = LEAD + narr + TAIL + 0.3
        frames = int(dur * FPS)
        fc = (f"[0:v]scale={W * 2}:{H * 2},zoompan=z='1+0.035*on/{frames}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'"
              f":d={frames}:s={W}x{H}:fps={FPS},"
              f"fade=in:st=0:d=0.3:color=0xEFECE6,fade=out:st={dur - 0.3}:d=0.3:color=0xEFECE6,format=yuv420p[v];"
              f"[1:a]adelay={int(LEAD * 1000)}|{int(LEAD * 1000)},apad,atrim=0:{dur}[a]")
        run(["ffmpeg", "-v", "error", "-y", "-i", str(CARDS / f"{slug}.png"), *voice,
             "-filter_complex", fc, "-map", "[v]", "-map", "[a]", "-t", f"{dur}",
             "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-r", str(FPS), "-c:a", "aac", "-b:a", "192k",
             "-ar", "48000", str(out)])
    real = float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                                          "-of", "csv=p=0", str(out)]).decode())
    print(f"{slug:<9} narration {narr:5.2f}s  clip {real:5.2f}s")
    return out, real


# ---------- captions
def chunks(text, limit=78):
    words, out, cur = text.split(), [], []
    for w in words:
        if cur and len(" ".join(cur + [w])) > limit:
            out.append(cur); cur = []
        cur.append(w)
        if re.search(r"[.!?:]$", w) and len(" ".join(cur)) > 24:
            out.append(cur); cur = []
    if cur:
        out.append(cur)
    # avoid a lonely last word
    if len(out) > 1 and len(out[-1]) == 1:
        out[-2] += out.pop()
    return out


def two_lines(words):
    s = " ".join(words)
    if len(s) <= 40:
        return s
    best = min(range(1, len(words)), key=lambda k: abs(len(" ".join(words[:k])) - len(" ".join(words[k:]))))
    return " ".join(words[:best]) + r"\N" + " ".join(words[best:])


def ts(t, ass=True):
    h, r = divmod(max(t, 0), 3600)
    m, sec = divmod(r, 60)
    if ass:
        return f"{int(h)}:{int(m):02d}:{sec:05.2f}"
    return f"{int(h):02d}:{int(m):02d}:{int(sec):02d},{int(round((sec % 1) * 1000)) % 1000:03d}"


def captions(offsets):
    events = []
    for s, off in zip(scenes, offsets):
        cw = s["caption"].split()
        tw = s["words"]
        style = "Phone" if s["slug"] in PANEL else "Card"
        idx = 0
        groups = chunks(s["caption"])
        for gi, g in enumerate(groups):
            ti = min(round(idx * len(tw) / len(cw)), len(tw) - 1)
            start = off + LEAD + tw[ti]["t"]
            idx += len(g)
            if gi + 1 < len(groups):
                tj = min(round(idx * len(tw) / len(cw)), len(tw) - 1)
                end = off + LEAD + tw[tj]["t"] - 0.05
            else:
                end = off + LEAD + tw[-1]["t"] + tw[-1]["d"] + 0.35
            events.append((start, end, style, g))
    head = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {H}
WrapStyle: 2

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Phone,Bricolage Grotesque,50,&H001A1B1B,&H001A1B1B,&H00FFFFFF,&H00000000,0,0,0,0,100,100,0,0,3,14,0,1,874,110,96,1
Style: Card,Bricolage Grotesque,50,&H001A1B1B,&H001A1B1B,&H00FFFFFF,&H00000000,0,0,0,0,100,100,0,0,3,14,0,2,200,200,60,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    ass = head + "".join(f"Dialogue: 0,{ts(a)},{ts(b)},{st},,0,0,0,,{two_lines(g)}\n" for a, b, st, g in events)
    (BUILD / "captions.ass").write_text(ass, encoding="utf-8")
    srt = "".join(f"{n}\n{ts(a, False)} --> {ts(b, False)}\n{two_lines(g).replace(chr(92) + 'N', chr(10))}\n\n"
                  for n, (a, b, _, g) in enumerate(events, 1))
    (HERE / "captions.srt").write_text(srt, encoding="utf-8")
    return len(events)


def main():
    render_pngs()
    CLIPS.mkdir(parents=True, exist_ok=True)
    clips, offsets, t = [], [], 0.0
    for i, s in enumerate(scenes, 1):
        out, dur = make_clip(i, s)
        clips.append(out); offsets.append(t); t += dur
    (BUILD / "concat.txt").write_text("".join(f"file '{c.as_posix()}'\n" for c in clips), encoding="utf-8")
    run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(BUILD / "concat.txt"),
         "-c", "copy", str(BUILD / "nocaps.mp4")])
    n = captions(offsets)
    # libass paths: run from build/ so the filter arguments need no drive-letter escaping
    fonts_rel = pathlib.Path("..", "..", "static", "fonts").as_posix()
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", "nocaps.mp4",
                    "-vf", f"subtitles=captions.ass:fontsdir={fonts_rel}",
                    "-c:v", "libx264", "-preset", "slow", "-crf", "20", "-pix_fmt", "yuv420p", "-movflags", "+faststart",
                    "-c:a", "aac", "-b:a", "192k", "-af", "loudnorm=I=-16:TP=-1.5:LRA=11",
                    str(HERE / "mediclaro-demo-en.mp4")], check=True, cwd=BUILD)
    print(f"total {t:.1f}s, {n} caption events")


if __name__ == "__main__":
    main()
