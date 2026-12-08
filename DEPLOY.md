# Deploying MediClaro

The image builds the registry database itself (`python -m scripts.load_data` downloads INVIMA CUM,
the OTC list and DDInter 2.0 at build time), so no data file is committed or uploaded.

## Hugging Face Spaces (Docker SDK; needs HF PRO since late 2026)

1. Create a Space: SDK **Docker**, visibility public. Add Space metadata to the top of `README.md`
   (`sdk: docker`, `app_port: 7860`).
2. Push this repository to the Space's git remote.
3. In the Space: **Settings → Variables and secrets → New secret**: `GEMINI_API_KEY` = a free key from
   https://aistudio.google.com/apikey. Never commit it.
4. Wait for the build (the data download takes a few minutes), then open the Space URL.

## Render (used for the demo, free plan)

1. render.com → sign in with GitHub → **New → Blueprint** → pick this repository. `render.yaml` defines one
   free Docker web service.
2. When asked, enter `GEMINI_API_KEY` (it is stored by Render, not in the repo) → **Apply**.
3. The first build downloads the data and takes several minutes. Render sets `PORT`; the image reads it.

The free service sleeps after 15 idle minutes; the next visit wakes it in about a minute.

## Settings (environment variables)

| Variable | Default | Meaning |
| --- | --- | --- |
| `GEMINI_API_KEY` | – | Required. Free-tier Gemini key. |
| `MEDICLARO_MODEL` | `gemini-3.5-flash-lite` | First model tried. |
| `MEDICLARO_TRUSTED_PROXIES` | `1` in the image, `0` locally | How many `X-Forwarded-For` entries, counted from the right, were added by proxies you trust. Used for the per-visitor limit. |
| `MEDICLARO_CLIENT_IP_HEADER` | `true-client-ip` on Render (render.yaml) | Edge header with the real client address. On Render, Cloudflare sets it; Render's proxy appends to a client-supplied `X-Forwarded-For`, so that header alone can be forged. |
| `MEDICLARO_SCANS_PER_HOUR` / `MEDICLARO_SCANS_PER_DAY` | 5 / 300 | Photo reads per visitor per hour / for everyone per day. |
| `MEDICLARO_ALERTS_PER_HOUR` / `MEDICLARO_ALERTS_PER_DAY` | 10 / 100 | Alert pages (at most one Gemini call each). |

Limits are kept in memory and reset when the container restarts; Google's own free-tier quota still
applies, and the app shows "límite diario" pages instead of errors when either is reached.
