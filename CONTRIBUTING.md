# How we work

- `main` is what judges and users see. Keep it working.
- Every change goes through a pull request from a branch: `feat/<short-name>`, `fix/<short-name>`, `docs/<short-name>`.
- One feature or fix per PR. Small is better.
- Manaswa reviews and merges. Utkarsh owns product calls; open a draft PR early if a call is needed.
- Before asking for review: backend tests, frontend tests, lint and build pass, and `docker compose up --build` starts with no keys.
- Never commit keys or a `.env` file. Put new settings in `.env.example` with a placeholder.
