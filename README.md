# MediClaro

MediClaro is a Spanish-first mobile web app that helps patients and caregivers turn photos of Colombian medical prescriptions (fórmulas médicas) and medicine boxes into a verified medication schedule, calendar export, and drug-interaction alerts backed by INVIMA CUM and DDInter. / MediClaro es una aplicación web móvil en español que ayuda a pacientes y cuidadores a convertir fotos de fórmulas médicas colombianas y cajas de medicamentos en un horario verificado, exportación al calendario y alertas de interacciones basadas en INVIMA CUM y DDInter.

## Setup

```powershell
py -3.12 -m venv .venv
pip install -r requirements.txt
uvicorn app.main:app --reload
```

## Credentials

Provide `ANTHROPIC_API_KEY` in a `.env` file (which is gitignored) or authenticate via `ant auth login`.

## Disclaimer

Información, no consejo médico.
