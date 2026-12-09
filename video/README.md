# Demo video (English, 2:33)

`mediclaro-demo-en.mp4`: 1920x1080, voice-over + burned-in captions (`captions.srt` is the same text as a sidecar file).

Rebuild (free tools: edge-tts, Playwright, ffmpeg):

1. `py -3 make_voice.py`: one WAV per scene from `narration.en.md`, with word timings.
2. `py -3 record.py [saved-review.html]`: phone-size take of the live site (390x844). With a saved
   `/ejemplo` result page it replays that result instead of spending a Gemini scan.
3. `py -3 compose.py`: title cards, phone frame, cuts, captions, final MP4.

`take-marks.json` holds the scene marks of the take used in the current MP4.
The take replays a real result of the "Try an example" scan made on 2026-12-08 (the reading panel on screen is the app's own).
