# EarlyRx

It is 7 pm at Unity Medical in Sion, Mumbai. Rakesh has three customers at the counter and still has to send
tomorrow's order to his distributor. He writes the list by hand, takes a photo of it and WhatsApps it. Later he will
phone the distributor twice: once to add the Crocin he forgot, once to ask where the order is. At the distributor, a
clerk reads the photo and types every line into the billing software.

This is how chemists told us they order today. Rakesh and his shop are simulated; the habit is real.

**EarlyRx lets a chemist speak the order in Hindi, Marathi or Hinglish, asks back when a line is unclear, and sends
nothing until he says "haan".** The same app reads each medicine to the patient at the counter and checks they
understood it. Read together by pin code, the orders give the ward health officer an early sign of illness.

Built for the Scaler x Wispr Flow "India Runs on Voice" hackathon, Round 2. Theme: healthcare access. Team Mavericks.

- Live link: https://earlyrx-mavericks.onrender.com (free hosting: the first load after a quiet spell can take about a minute)
- Demo video: https://youtu.be/0AW0svOmXm0
- Pitch deck (PDF): [docs/wispr/EarlyRx_Round2_Deck.pdf](docs/wispr/EarlyRx_Round2_Deck.pdf)

> **Simulated data.** Shops, orders, people and ASHA reports are simulated and labelled so on screen. Pin codes,
> medicine brands and outbreak seasons come from real open data (see "Data sources").

## What it does

1. **Order by voice.** Rakesh says "Dolo 650 das patta, ORS paanch, Crocin ek box". Each line is matched to the
   distributor's catalogue by salt, strength and form. "Crocin" can be three products, so the app asks aloud:
   "Crocin Advance, Crocin 650 ya Crocin DS?" He says "advance wala". It reads the order back in Hindi, asks
   "Bhej doon?", and sends it only when he says "haan".
2. **The clerk approves.** Rohan at Sai Krupa Pharma sees the matched order, with Crocin marked "Chemist
   confirmed by voice". He says "approve karo", then "haan". Ready to bill.
3. **The two phone calls, by voice.** After sending, Rakesh says "ek aur add karo, Dolo 650 do patta" or "mera order
   kahan hai". A change is read back and applied only after "haan". The status answer comes from the order's real
   state. The photo of the handwritten list is still accepted and read into the same checked order.
4. **Dawa Samjho at the counter** (`/chemist/counter`). The chemist speaks the prescription. The patient hears each
   medicine in Hindi, Marathi or English from fixed sentences (when, how many, food, days), then says it back. Gaps
   are flagged to the chemist. Emergency words get "call 108" first. A printable slip goes home with the patient.
5. **Health signal.** Orders are counted by pin code and medicine group. An out-of-season rise across several
   chemists becomes a card for the health officer, who approves an ASHA visit list. The ASHA worker speaks her visit
   report, hears it read back and saves it with "haan". All of this runs on simulated data.

## Run it

```bash
git clone https://github.com/thebigsurf/earlyrx-mavericks.git earlyrx
cd earlyrx
docker compose up --build
```

Open <http://localhost:8080>. No `.env` file and no keys are needed. Without a key the header says the voice AI key
is not set, and every step still works.

- Change the port: `EARLYRX_PORT=9000 docker compose up` (bash). In PowerShell: `$env:EARLYRX_PORT=9000; docker compose up`.
- Optional settings: copy `.env.example` to `.env` (placeholders only). Any Docker Compose v2 works, with or without
  a `.env` file.
- The first build downloads the base images and packages (Docker Hub, npm, PyPI, Debian), so it needs internet and
  takes a few minutes.
- Stop: `docker compose down`.
- Speak in Chrome or Edge. The microphone works on `http://localhost` and on `https://` only. In other browsers,
  play a sample order or type.

Without Docker: Python 3.11 and Node 20+, then `./run_local.ps1` (Windows) or `bash run_local.sh` (macOS, Linux).
It serves on <http://localhost:8000>.

## Try it in 2 minutes

1. Open <http://localhost:8080> and tap **Try the order flow (90 seconds)**. No password is asked.
2. On Rakesh's order screen, tap the mic and say **"Dolo 650 das patta, ORS paanch, Crocin ek box"**. No mic? Use
   **No mic? Play a sample order**, or type the same line.
3. Dolo 650 and ORS are matched. The app asks aloud which Crocin. Say **"advance wala"** or tap the button.
   "Samajh nahi aaya" repeats the question. Silence is never taken as a no.
4. The app reads the order back and asks "Bhej doon?". Say **"haan"**. The order is sent.
5. Tap **Ask or add by voice** and say **"mera order kahan hai"**, or **"ek aur add karo, Dolo 650 do patta"**, then
   "haan".
6. Tap **See it at the distributor**. The clerk's inbox opens on this order. Say **"approve karo"**, then **"haan"**
   (or tap Approve). Voice approval works only when every line is checked; if not, the app says why.
7. In the top bar, open **Explain to patient**. Pick a sample prescription, say "haan" to the
   read-back, then answer as the patient. Try a wrong answer, then "saans nahi aa rahi" to see the 108 gate.
8. Tap **See the health signal**. Open the Sion card ("Matunga, Sion / Chunabhatti"; ORS and diarrhoea medicine up 6.6x, out of season, simulated)
   and approve the ASHA visit list. The list goes to the ASHA who covers Sion (Mangal, simulated).
9. Tap **Open Mangal's ASHA screen** (or the **ASHA report** tab), pick a visit and say "aaj 14 ghar gaye, 5 ghar mein
   dast". Without a key, the browser turns her speech into text (Chrome or Edge), or she types it. Vague lines show
   "Check this". The report is read back first and is saved and counted only after "haan".

Other tools (reorder, refill register, expiry returns, udhaar book, stock radar, visit notes, audit log) sit under
**More tools for the shop** on the chemist screen and **More** in the distributor workspace.

## Keyless and keyed

| Step | No key (default) | With `GEMINI_API_KEY` set |
| --- | --- | --- |
| Speech to text | Browser speech recognition (`hi-IN`, `mr-IN`, `en-IN`) in Chrome and Edge. Typing, taps and samples always work. | Same browser recognition first. Browsers without it send a short clip to Gemini. |
| Reading the order | Offline rules: Hindi, Marathi, Hinglish and English number words, Devanagari brand names, then catalogue matching | Gemini reads the order and the rules read it again. Where the two disagree on an item or count, the line is asked back. |
| Read-back voice | Browser speech synthesis | Gemini voice for Hindi and Marathi, cached on disk. Uncached lines use the browser voice. |
| Dawa Samjho | Rules and fixed sentence templates | Same rules and templates. Only the voice can change. |
| Health signal and ASHA report | Signal maths on simulated history; ASHA reports read by rules | Gemini can also structure free-form ASHA reports and explain a rise |

## Safety

- EarlyRx never swaps one medicine for another. A brand not in the catalogue stays a red line for the clerk.
- An unclear name, a strength that is not on sale, a syrup ordered as strips or a half box is asked back. Only an
  offered option, or "unclear", is accepted.
- Nothing is sent, changed or approved without "haan" or a tap. Silence never counts.
- The patient hears only fixed sentences. Emergency words get "call 108" first. Questions about stopping, skipping
  or swapping a medicine go to the doctor or chemist.
- Every approval is logged with who and when. Orders hold the chemist, pin code, items and time. ASHA reports hold
  counts. Alerts name areas, and one shop buying in bulk does not raise one.

## Dependencies and what happens if they get costly or stop

Prices from vendor pricing pages, 30 Nov 2026 (Rs 88 per USD). Sources in
[docs/wispr/EVIDENCE.md](docs/wispr/EVIDENCE.md).

| Dependency | Used for | Cost | If it gets costly or stops |
| --- | --- | --- | --- |
| Browser speech recognition and synthesis (Chrome, Edge) | Listening and read-back | Free. Chrome sends audio to Google's speech service, so there is no offline guarantee | Typing, taps and samples always work. A self-hosted open model can take over behind the same text step. |
| Gemini API (optional) | Harder lines, transcription for other browsers, natural Hindi and Marathi voice | About Rs 0.2 per minute of audio in | Not needed. `DAILY_GEMINI_BUDGET_INR` (default 300) and a per-IP rate limit cap the spend. Without it the offline rules run every step. |
| Sarvam (not wired in) | A possible Indian-language speech and voice provider | Rs 0.49 a minute to listen; about Rs 1.3 per order with read-back | An option, not a dependency. |
| AI4Bharat IndicConformer, Whisper | Open fallback for speech to text | Free, MIT licence; needs a server we run | Our plan if browser speech or Gemini stops being usable. |
| Hosting | One Docker container, no database service | One small container | Runs on any Docker host. |

We spoke our specs and prompts to Wispr Flow and built with AI coding tools. Neither is needed to run the app.

## Tests and benchmark

- Offline benchmark of the keyless path ([docs/wispr/BENCHMARK.md](docs/wispr/BENCHMARK.md)): 25 of 26 spoken orders
  and 37 of 38 lines read right, in Hindi, Marathi, Hinglish and English.
  Re-run: `cd backend && python -m tests.benchmark_orders`.
- 650+ back-end tests (pytest) and about 165 front-end tests (vitest), all offline:
  `cd backend && python -m pytest`, and `cd frontend && npm test && npm run lint && npm run build`. The full
  back-end run takes under a minute.

## Next

- Pilot with chemists and one distributor in Sion and Kurla, Mumbai. Demo shops, orders and people are sample data.
- Each distributor loads its own catalogue (the demo has 160 brands) and Rx-only flags from its data.
- More languages for Dawa Samjho after Hindi, Marathi and English.
- Write-back into the distributor's billing software.
- Speaking works best in Chrome and Edge today.
- Real sign-in. The demo seats are picked on screen and the API trusts them, so approving, publishing a public
  alert and resetting the demo need no password here; a pilot puts these behind the health department's login.

## Data sources

Every data file is labelled `real`, `derived` or `simulated` in `data/sources.json`. Details in
[data/real/SOURCES.md](data/real/SOURCES.md).

- **Pin codes:** India Post All India Pincode Directory (Government of India open data), via
  github.com/dropdevrahul/pincodes-india (MIT).
- **Medicines:** 72 of our 160 brands matched to the A-Z Indian Medicine Dataset,
  github.com/junioralive/Indian-Medicine-Dataset (MIT).
- **Outbreak season:** IDSP weekly outbreak reports for Maharashtra, 2009 to 2022, from the EpiClim dataset on
  Zenodo (DOI 10.5281/zenodo.14580510, CC BY 4.0).
- **Jan Aushadhi generics:** the PMBI product list (Government of India price list).

## Repo map

| Path | What is there |
| --- | --- |
| `backend/app` | FastAPI app: order reader, catalogue matching, talk-back, follow-up, Dawa Samjho, signal engine, ASHA reports |
| `backend/tests` | pytest tests and the benchmark, all offline |
| `frontend/src` | React, Vite, TypeScript app |
| `data/` | Catalogue, simulated history, real open data, sample orders |
| `infra/Dockerfile`, `docker-compose.yml` | One image, port 8080 |
| `docs/wispr/` | Deck, evidence, benchmark, patient read-back |

## Team

Team Mavericks: Utkarsh Tiwari and Manaswa Singh.
