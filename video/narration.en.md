# MediClaro demo video: English narration

Source of truth for `video/make_voice.py` (each `>` line is spoken and captioned) and for the screen actions in
`video/record.py`. All data on screen is fictional (samples/ set 2). Voice: edge-tts `en-US-AndrewNeural`.
`TTS:` lines only respell words for the voice; they keep the same number of words as the caption line.

## 1. hook (title card: the sample fórmula and its two boxes)
On screen: the fictional fórmula and the Motrin and Ulcepar boxes, side by side; headline "One prescription. Different names on every box."
> In Colombia you leave the pharmacy with a prescription and a bag of boxes that rarely use the same names. Older patients, and the relatives who care for them, are left to work out which box is which, how many to take, and when.

## 2. home (live site, phone size)
On screen: home in Spanish, tap EN, the page switches to English; scroll past "How it works".
> MediClaro turns one photo of the prescription, plus the boxes, into a daily schedule you can check and keep. It works in Spanish and in English.

## 3. scan (live site: Try an example)
On screen: tap "Try an example"; the reading panel runs while Gemini reads three photos.
> Let's try the built-in example: a fictional prescription with warfarin, ibuprofen and omeprazole, plus two boxes. Gemini, on Google's free tier, reads the photos and returns every field with its own confidence. Reading is the only job the AI has.
TTS: Let's try the built-in example: a fictional prescription with warfarin, ibuprofen and omeprazole, plus two boxes. Gemini, on Google's free tier, reads the photos and returns every field with its own confidence. Reading is the only job the A.I. has.

## 4. review (live site: step 2, Review)
On screen: NOT VERIFIED on warfarin ("Box missing"), VERIFIED INVIMA on ibuprofen and omeprazole; the yellow omeprazole frequency field; type 1-0-0, tick "This is correct", the Confirm button unlocks.
> Then plain code takes over. Each medicine is checked against INVIMA, Colombia's official drug registry. Ibuprofen and omeprazole match their boxes. Warfarin has no box, so it stays not verified. The prescription never says how often to take omeprazole, so the AI left that field blank instead of guessing. Nothing is scheduled until you fill it in and confirm: one capsule, in the morning.
TTS: Then plain code takes over. Each medicine is checked against Invima, Colombia's official drug registry. Ibuprofen and omeprazole match their boxes. Warfarin has no box, so it stays not verified. The prescription never says how often to take omeprazole, so the A.I. left that field blank instead of guessing. Nothing is scheduled until you fill it in and confirm: one capsule, in the morning.

## 5. schedule (live site: step 3, Schedule)
On screen: today's pillbox, tap a dose as taken; "Download my schedule"; the downloaded PNG full screen; the calendar file.
> Confirmed lines become today's pillbox: omeprazole on an empty stomach at six, warfarin at night, and ibuprofen, only if there's pain, stays off the clock. One tap downloads a schedule image for the lock screen or the fridge, drawn by code from exactly what you confirmed. There's also a calendar file.

## 6. alerts (live site: step 4, Alerts)
On screen: SEVERE card warfarin + ibuprofen, the plain-language text, "View the label on DailyMed", "Classification source: DDInter 2.0".
> Interaction alerts come from DDInter, a curated database, not from the model. Warfarin with ibuprofen is severe: a higher risk of bleeding. Gemini only rewrites the official FDA label in plain language, with a link to the source, and it is never allowed to call a combination safe or tell you to stop a medicine.
TTS: Interaction alerts come from D.D.Inter, a curated database, not from the model. Warfarin with ibuprofen is severe: a higher risk of bleeding. Gemini only rewrites the official F.D.A. label in plain language, with a link to the source, and it is never allowed to call a combination safe or tell you to stop a medicine.

## 7. tech (title card: stack + EVAL.md numbers)
On screen: stack list and the test-set numbers from EVAL.md (gemini-3.5-flash-lite, 20 held-out photos).
> Under the hood: FastAPI on Render's free plan, Gemini Flash-Lite for reading, and open data from INVIMA, DDInter and openFDA. On twenty held-out test photos, including blurred ones, it read ninety-eight percent of names and strengths. After the app's checks, every scheduled line was right, with zero dangerous errors.
TTS: Under the hood: FastAPI on Render's free plan, Gemini Flash-Lite for reading, and open data from Invima, D.D.Inter and open-F.D.A. On twenty held-out test photos, including blurred ones, it read ninety-eight percent of names and strengths. After the app's checks, every scheduled line was right, with zero dangerous errors.

## 8. failure (title card: EVAL.md failure 1, rx_print_01)
On screen: truth "1 vez al día en la noche" vs. read "1 vez al día", confidence high; schedule still 20:00.
> It isn't perfect. On one printed prescription the model read "once a day at night" as just "once a day", and it was sure of it. The schedule still came out right, but that is exactly why MediClaro shows you every line before you rely on it.

## 9. close (title card: links)
On screen: "Information, not medical advice." mediclaro.onrender.com and github.com/JuanCastellanos1/mediclaro.
> MediClaro is information, not medical advice. It gets you to your pharmacist with the right questions. Try it at mediclaro.onrender.com.
TTS: MediClaro is information, not medical advice. It gets you to your pharmacist with the right questions. Try it at mediclaro-dot-onrender-dot-com.
