## What changed
<!-- One feature or fix per PR. -->

## Why

## How I checked it
- [ ] `cd backend && python -m pytest -q` passes
- [ ] `cd frontend && npm test && npm run lint && npm run build` pass
- [ ] `docker compose up --build` starts with no `.env` and no keys, and the main screen loads
- [ ] Tried the core flow: speak or pick an order, hear the read-back, answer the question, send, clerk approves
- [ ] No keys, tokens or personal data in the diff

## Screens or clips
<!-- Phone width (390px) if it touches the UI. -->
