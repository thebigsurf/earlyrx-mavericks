# EarlyRx for the Wispr Flow hackathon

The product is described in the repo [README](../../README.md). This folder holds the Round 2 material, which describes the 1 Dec build.

| File | What is in it |
| --- | --- |
| `PATIENT_READBACK.md` | Dawa Samjho, the patient read-back at the counter (`/chemist/counter`) |
| `EVIDENCE.md` | Every number we quote, with its source and confidence |
| `BENCHMARK.md` | Offline benchmark of the keyless order reader |
| `EarlyRx_Round2_Deck.pdf` | The pitch deck as submitted |

## Real versus simulated data

Every data file is labelled in `data/sources.json` as `real`, `derived` or `simulated`, with source, URL and
licence. `GET /api/data/sources` serves it and the badge in the header reads from it.

- **Pin codes:** India Post's directory. All 20 demo pins are real.
- **Medicines:** 72 of our 160 brands matched to a public Indian medicine listing (maker, MRP, pack). Generics and
  unmatched brands stay unverified.
- **Outbreak season:** IDSP weekly outbreak reports for Maharashtra, 2009 to 2022, from the EpiClim dataset on
  Zenodo (CC BY 4.0). November is out of season for diarrhoea, so a November rise is flagged as unusual.

Shops, orders, people and ASHA reports are simulated, because no open dataset has chemist orders.

## Keys and accounts

| Need | Why | Where it goes |
| --- | --- | --- |
| `GEMINI_API_KEY` (optional) | Second reader for orders, transcription for browsers without speech recognition, natural Hindi and Marathi voice | `.env` locally, or the host's secret settings (Render environment, or Secret Manager on Cloud Run) |
| A Render account (free, optional) | One way to host it | `render.yaml` at the repo root |
| A Google Cloud project with billing on (optional) | Alternative host | `GOOGLE_CLOUD_PROJECT` for `infra/deploy.sh` |

Without a key every step runs on browser speech and offline rules. With a key, warm the spoken lines once:
`cd backend && python -m app.tts < ../data/demo/spoken_lines.tsv`. Lines never warmed use the browser's voice.

The microphone needs HTTPS, which Render and Cloud Run both give by default. The same Dockerfile runs on any host that serves a
container on port 8080. Deploy with `infra/deploy.sh` (Cloud Run) or `render.yaml` (Render).
