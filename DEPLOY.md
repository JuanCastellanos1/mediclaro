# Deploying MediClaro

The image builds the registry database itself (`python -m scripts.load_data` downloads INVIMA CUM,
the OTC list and DDInter 2.0 at build time), so no data file is committed or uploaded.

## Hugging Face Spaces (Docker SDK, free CPU)

1. Create a Space: SDK **Docker**, visibility public. `README.md` carries the Space metadata
   (`sdk: docker`, `app_port: 7860`).
2. Push this repository to the Space's git remote.
3. In the Space: **Settings → Variables and secrets → New secret**: `GEMINI_API_KEY` = a free key from
   https://aistudio.google.com/apikey. Never commit it.
4. Wait for the build (the data download takes a few minutes), then open the Space URL.

## Render (alternative)

New **Web Service** → this repo → runtime **Docker**. Add the environment variable `GEMINI_API_KEY`
(secret). Render sets `PORT`; the image reads it.

## Settings (environment variables)

| Variable | Default | Meaning |
| --- | --- | --- |
| `GEMINI_API_KEY` | – | Required. Free-tier Gemini key. |
| `MEDICLARO_MODEL` | `gemini-3.5-flash-lite` | First model tried. |
| `MEDICLARO_TRUSTED_PROXIES` | `1` in the image, `0` locally | How many `X-Forwarded-For` entries, counted from the right, were added by proxies you trust. Used for the per-visitor limit. |
| `MEDICLARO_SCANS_PER_HOUR` / `MEDICLARO_SCANS_PER_DAY` | 5 / 300 | Photo reads per visitor per hour / for everyone per day. |
| `MEDICLARO_ALERTS_PER_HOUR` / `MEDICLARO_ALERTS_PER_DAY` | 10 / 100 | Alert pages (at most one Gemini call each). |

Limits are kept in memory and reset when the container restarts; Google's own free-tier quota still
applies, and the app shows "límite diario" pages instead of errors when either is reached.
