"""Voice-over: one WAV per scene from video/narration.en.md, plus word timings.

Uses edge-tts (free, no account). Output: video/build/voice/<n>-<slug>.wav and .json
(caption text, word boundaries in seconds, duration).
"""
import asyncio
import json
import pathlib
import re
import subprocess

import edge_tts

HERE = pathlib.Path(__file__).parent
OUT = HERE / "build" / "voice"
VOICE = "en-US-AndrewNeural"
RATE = "+0%"


def parse_scenes():
    text = (HERE / "narration.en.md").read_text(encoding="utf-8")
    scenes = []
    for block in re.split(r"^## ", text, flags=re.M)[1:]:
        head = block.splitlines()[0]
        m = re.match(r"(\d+)\. (\w+)", head)
        caption = " ".join(l[2:].strip() for l in block.splitlines() if l.startswith("> "))
        tts = next((l[5:].strip() for l in block.splitlines() if l.startswith("TTS: ")), caption)
        scenes.append({"n": int(m.group(1)), "slug": m.group(2), "caption": caption, "tts": tts})
    return scenes


async def synth(scene):
    base = OUT / f"{scene['n']}-{scene['slug']}"
    comm = edge_tts.Communicate(scene["tts"], VOICE, rate=RATE, boundary="WordBoundary")
    words, audio = [], bytearray()
    async for chunk in comm.stream():
        if chunk["type"] == "audio":
            audio += chunk["data"]
        elif chunk["type"] == "WordBoundary":
            words.append({"t": chunk["offset"] / 1e7, "d": chunk["duration"] / 1e7, "w": chunk["text"]})
    base.with_suffix(".mp3").write_bytes(audio)
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(base.with_suffix(".mp3")),
                    "-ar", "48000", "-ac", "2", str(base.with_suffix(".wav"))], check=True)
    dur = float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                                         "-of", "csv=p=0", str(base.with_suffix(".wav"))]).decode())
    scene.update(words=words, duration=dur, wav=str(base.with_suffix(".wav")))
    base.with_suffix(".json").write_text(json.dumps(scene, indent=1), encoding="utf-8")
    print(f"{scene['n']} {scene['slug']:<9} {dur:6.2f}s  {len(words)} words")


async def main():
    OUT.mkdir(parents=True, exist_ok=True)
    scenes = parse_scenes()
    for s in scenes:
        await synth(s)
    total = sum(s["duration"] for s in scenes)
    (OUT / "scenes.json").write_text(json.dumps(scenes, indent=1), encoding="utf-8")
    print(f"total narration {total:.1f}s")


if __name__ == "__main__":
    asyncio.run(main())
