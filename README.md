# MediClaro

MediClaro is a Spanish-first mobile web app that helps patients and caregivers turn photos of Colombian medical prescriptions (fórmulas médicas) and medicine boxes into a verified medication schedule, calendar export, and drug-interaction alerts backed by INVIMA CUM and DDInter. / MediClaro es una aplicación web móvil en español que ayuda a pacientes y cuidadores a convertir fotos de fórmulas médicas colombianas y cajas de medicamentos en un horario verificado, exportación al calendario y alertas de interacciones basadas en INVIMA CUM y DDInter.

## Setup

```powershell
py -3.12 -m venv .venv
pip install -r requirements.txt
uvicorn app.main:app --reload
```

## Credentials

Provide a free Gemini API key (https://aistudio.google.com/apikey) as `GEMINI_API_KEY=...` in a `.env` file (gitignored).

**Privacy:** MediClaro never stores your photos. It uses the Gemini API free tier, where Google may use submitted content to improve its products, so test only with synthetic prescriptions and your own medicine boxes, never real patient data.

## Disclaimer

Información, no consejo médico.
