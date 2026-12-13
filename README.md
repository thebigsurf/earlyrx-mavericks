# EarlyRx

It is 7 pm at Unity Medical in Sion, Mumbai. Rakesh has three customers at the counter and still has to send
tomorrow's order to his distributor. He writes the list by hand, takes a photo of it and WhatsApps it. Later he will
phone the distributor twice: once to add the Crocin he forgot, once to ask where the order is. At the distributor, a
clerk reads the photo and types every line into the billing software.

This is how chemists told us they order today. Rakesh and his shop are simulated; the habit is real.

**EarlyRx lets a chemist speak the order in Hindi, Marathi or Hinglish, asks back when a line is unclear, and sends
nothing until he says "haan".** The same app reads each medicine to the patient at the counter and checks they
understood it. Read together by pin code, the orders give the ward health officer an early sign of illness.

Built for the Scaler x Wispr Flow "India Runs on Voice" hackathon. Theme: healthcare access. Team Mavericks.

- Live link: https://earlyrx.metacache.in
- Round 2 video (shows the 1 Dec build): https://youtu.be/0AW0svOmXm0
- Round 2 deck (PDF, the 1 Dec build): [docs/wispr/EarlyRx_Round2_Deck.pdf](docs/wispr/EarlyRx_Round2_Deck.pdf)

> **Simulated data.** Shops, orders, people and ASHA reports are simulated and labelled so on screen. Pin codes,
> medicine brands and outbreak seasons come from real open data (see "Data sources").

## What it does

1. **Order by voice.** Rakesh says "Dolo 650 das patta, ORS paanch, Crocin ek box". Each line is matched to the
   distributor's catalogue. "Crocin" can be three products, so the app asks back: "Crocin Advance, Crocin 650 ya
   Crocin DS?" He says "advance wala". A line the app still doubts is held for a person, with the reason shown. It
   is never shown as certain.
2. **Read-back, then "haan".** The app reads the order back and asks "Bhej doon?". It sends only on "haan" or a tap.
   When one distributor is out of an item, the order is split across distributors. A photo of a handwritten list is
   read into the same checked order when a Gemini key is set. After sending, the chemist can add to the order or
   ask where it is; the clerk sees the change as a note.
3. **The clerk reviews hands-free.** The distributor's clerk says "line 2 ko 10 karo", then "approve karo", then
   "haan". Voice approval works only when every line is checked. An approved order exports as a CSV file for the
   billing software.
4. **The chemist's back office, by voice.** Reorder, a same-salt swap when a brand is short, the refill register,
   expiry returns and the udhaar book.
5. **Dawa Samjho** at the counter (`/chemist/counter`) and on the patient page (`/patient`). The patient hears each
   medicine in plain sentences and says it back. Emergency words get "call 108" first.
6. **The outbreak signal.** Orders are counted by pin code and medicine group. An unusual rise across several
   chemists becomes a card for the ward health officer, who can question the data aloud with Ask EarlyRx and
   approve an ASHA visit list.
7. **Public alerts.** The officer publishes an alert, and it appears on the public page (`/alerts`).
8. **ASHA reports.** The ASHA worker speaks or types her visit report. It is read back and saved on "haan". With no
   network, the report waits in an offline outbox on her phone.

WhatsApp is shown only as an on-site prototype screen. No WhatsApp number is connected in this build.

## Run it

```bash
git clone https://github.com/thebigsurf/earlyrx-mavericks.git
cd earlyrx-mavericks
docker compose up --build
```

Open <http://localhost:8080>. No `.env` file and no keys are needed.

- Change the port: `PORT=9000 docker compose up` (bash). In PowerShell: `$env:PORT=9000; docker compose up`.
- Optional settings: copy `.env.example` to `.env` and fill in what you need. Keys live only in `.env`, which git
  ignores.
- The first build downloads base images and packages, so it needs internet and takes a few minutes.
- Demo state is kept in a Docker volume. Stop with `docker compose down`; add `-v` to reset the state.
- Speak in Chrome or Edge. The microphone works on `http://localhost` and on `https://` only. Typing always works.

Without Docker: Python 3.11 and Node 20+, then `./run_local.ps1` (Windows) or `bash run_local.sh` (macOS, Linux).
It serves on <http://localhost:8000>.

## Try it

1. Open <http://localhost:8080> and tap **Try it as a chemist**. The sign-in page also lists the demo seats; no
   password is needed for the demo.
2. Say or type **"Dolo 650 das patta, ORS paanch, Crocin ek box"**. Answer the Crocin question with
   **"advance wala"**, then say **"haan"** to the read-back.
3. Open the distributor seat. In the inbox say **"line 2 ko 10 karo"**, then **"approve karo"**, then **"haan"**.
4. Open `/chemist/counter` for Dawa Samjho, the officer seat for the outbreak signal, and the ASHA seat for a visit
   report.

## How it is built and what was measured

- **The order reader is our own rules.** It works with no key, and with no key it makes no AI call: number words in Hindi, Marathi,
  Hinglish and English, Devanagari brand names, then catalogue matching.
- **A speech key adds a natural voice** for spoken replies. With `OPENROUTER_API_KEY` set, replies are spoken by
  Gemini 3.8 Flash TTS, then ElevenLabs if that fails, then the device voice. With no key the device voice speaks.
- **A Gemini key adds photo and audio reading.** `GEMINI_API_KEY` lets the app read a photo of a handwritten list
  and an uploaded voice clip.
- **One container.** A FastAPI backend serves the API and the built React app on one port. There is no database
  service.

Measured on this build:

| Check | Result |
| --- | --- |
| Offline evaluation, order lines read right | 55 of 55 |
| The same lines with noise added | 275 of 275 |
| Silent errors (a wrong line shown as certain), both runs | 0 |
| Automated backend tests (pytest) | more than 1,400 |
| Automated frontend tests (vitest) | more than 290 |

Not measured: real microphones in a busy shop, and a field trial with chemists. The evaluation uses written
lines, so it does not test speech recognition.

Re-run:

```bash
cd backend
python -m tests.eval_offline && python -m tests.eval_offline --noise
python -m pytest
cd ../frontend
npm test && npm run lint && npm run build
```

[docs/wispr/BENCHMARK.md](docs/wispr/BENCHMARK.md) holds the benchmark of the 1 Dec build.

## Environment variables

All are optional. Names are from `.env.example`.

| Variable | What it does |
| --- | --- |
| `GEMINI_API_KEY` | Photo and audio reading. |
| `GEMINI_SPEECH_ONLY` | `1` uses the Gemini key only for the spoken voice; orders stay on the rules. |
| `OPENROUTER_API_KEY` | Natural voice for spoken replies. Used for speech only. |
| `OPENROUTER_TTS_MODEL` | Speech models tried in order, comma-separated. |
| `OPENROUTER_TTS_VOICE` | Voice of the first speech model. |
| `SARVAM_API_KEY`, `SARVAM_TTS_MODEL`, `SARVAM_TTS_SPEAKER` | An optional second speech provider. |
| `GOOGLE_CLOUD_PROJECT`, `GOOGLE_CLOUD_REGION` | Only for the Cloud Run scripts in `infra/`. |
| `DAILY_GEMINI_BUDGET_INR`, `USD_INR` | Daily cap on Gemini spend, and the exchange rate used to count it. |
| `RATE_LIMIT_PER_MIN` | Requests allowed per client per minute. |
| `GEMINI_MAX_CONCURRENCY` | Gemini calls allowed at once. |
| `GEMINI_IMAGE_RESOLUTION` | Image detail sent to Gemini. |

## Safety

- A doubtful line is held for a person with the reason. It is never shown as certain.
- A question accepts only an offered option or "unclear". Silence never counts as an answer.
- Nothing is sent or approved without "haan" or a tap.
- The app does not swap a medicine on its own. A same-salt swap is offered to the chemist, who decides.
- Sign-in is a demo. Seats are picked on screen, so this build is not ready for real patient or shop data.

## Data sources

Every data file is labelled `real`, `derived` or `simulated` in `data/sources.json`. Details in
[data/real/SOURCES.md](data/real/SOURCES.md).

- **Pin codes:** India Post All India Pincode Directory (Government of India open data), via
  github.com/dropdevrahul/pincodes-india (MIT).
- **Medicines:** brands matched to the A-Z Indian Medicine Dataset,
  github.com/junioralive/Indian-Medicine-Dataset (MIT).
- **Outbreak season:** IDSP weekly outbreak reports for Maharashtra, 2009 to 2022, from the EpiClim dataset on
  Zenodo (DOI 10.5281/zenodo.14580510, CC BY 4.0).
- **Jan Aushadhi generics:** the PMBI product list (Government of India price list).

## Repo map

| Path | What is there |
| --- | --- |
| `backend/app` | FastAPI app: order reader, catalogue matching, ask-back, Dawa Samjho, signal engine, ASHA reports |
| `backend/tests` | pytest tests and the offline evaluation |
| `frontend/src` | React, Vite, TypeScript app |
| `data/` | Catalogue, simulated history, real open data, sample orders |
| `infra/Dockerfile`, `docker-compose.yml` | One image, port 8080 |
| `docs/wispr/` | Round 2 deck, evidence, benchmark, patient read-back |

## Team

Team Mavericks: Utkarsh Tiwari and Manaswa Singh.
