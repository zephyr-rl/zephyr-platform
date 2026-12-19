# CLAUDE.md — Zephyr Platform

Guidance for Claude when working in this repository. Read this first, then
`PROGRESS.md` (current stage and change log), `SPEC.md` (design) and `DESIGN.md` (UI rules).

## Who and how

- The owner runs three Eldorado stores: **ZephyrStore** (`zephyr`, store id 1),
  **Kawai** (`kawai`, id 2) and **Jewelry** (`jewelry`, id 3). This platform replaces
  the old per-store bots ("Eldorado Store Tools").
- **Language:** all code, comments, commit messages, UI text, docs and logs are in
  **English**. Replies to the owner in chat are in **Spanish**.
- **Record every change.** New-platform changes go in `PROGRESS.md`. Changes to the old
  bots go in `D:\Zephyr\Store Tools\Proyectos en la VPS\CAMBIOS.md` on the owner's PC.

## Hard rules (owner's instructions — never break them)

1. **Never run anything that starts, sells, delivers or changes prices with real
   credentials** unless the owner explicitly asks for that exact action.
   Never call real Eldorado write endpoints from tests or dev.
2. The account databases and the secrets in the old bots' `config.json` may be edited.
   **Never touch the account backups:** `_archives/`, `SAFETY_ACCOUNTS_BACKUP/` and
   `C:\SAFETY_ACCOUNTS_BACKUP_20261113` on the server.
3. **Never print** tokens, passwords, cookies, webhook URLs or keys — not in chat, logs,
   commits or files. Eldorado Client IDs/secrets are never stored in the repo or in notes.
4. The FunPay `golden_key` is entered by the owner in Settings. Never read or print it.
5. **No purchases** (FunPay or anywhere) without the owner's explicit OK on item and total.
   Never press a "Pay" button on the owner's behalf during inspection.
6. Do not turn Zephyr auto-restock or other automation on/off unless the owner asks.
7. Do not push the security fixes of the separate `RL_Account_Checker` project.
8. **Store cut-over** (old bot → platform): compare old vs new (`cutover_diff.py`),
   get the owner's explicit OK, then stop **only that store's** old bot service.

## Repository layout

```
backend/    FastAPI API, worker, scheduler (Python 3.12, PostgreSQL 16, SQLAlchemy async, Alembic, uv)
  app/core/        config, database, crypto, audit log, events (outbox), jobs, module registry
  app/identity/    owner login, sessions, rate limit
  app/stores/      stores, marketplace connections, per-store module switches
  app/stock/       stock pools/items, importer, extraction, moves, quarantine
  app/legacy/      read-only importer for the old bots' databases
  app/connectors/  Eldorado (seller API + chat), fake marketplace, shadow (dry-run) wrapper
  app/listings/    offers, delivery modes, offer schedule (on/off hours), sync
  app/modules/     feature modules: deliveries, restock (+ trim), reports, ...
  app/resale/      FunPay resale (buy a lot when an Eldorado order arrives)
  app/notifications/ Discord rules, event catalog, presets
  app/workers/     worker + periodic scheduler
  migrations/      Alembic
  tests/           pytest against a real PostgreSQL
frontend/   React 19 + Vite + TanStack Router/Query + Tailwind
scripts/    build_windows_kit.py (deploy kit), cutover/ (one-off server scripts)
docs/       DEPLOY-WINDOWS.md, DEPLOY.md, REVIEW.md
```

## Commands

```bash
# backend
cd backend
uv sync
uv run pytest -q          # needs a PostgreSQL; all tests must pass before deploy
uv run ruff check . && uv run ruff format --check .
uv run mypy app
uv run alembic revision -m "..."   # new migration; keep one head

# frontend
cd frontend
npm ci
npm run typecheck && npm test -- --run && npm run build
```

Local run: see `README.md` (ZP_DATABASE_URL, ZP_SECRET_KEYS from
`uv run python -m app.cli generate-key`, ZP_COOKIE_SECURE=false, `alembic upgrade head`,
`app.cli create-owner`, uvicorn).

## Production server (no secrets here)

- Windows Server VPS, reached over OpenSSH (port 22) as `Administrator`. The host address
  and key live on the owner's PC (`_claude_ssh/`, `REMOTE_ACCESS_AND_VPS_DEPLOYMENT_WORKFLOW.md`).
- Install root `C:\ZephyrPlatform`; panel at `127.0.0.1:8600`; PostgreSQL on port `5433`
  (db/user `zephyr`). Settings are `ZP_*` variables in `C:\ZephyrPlatform\.env`.
- Platform CLI on the server: `python -m app.deploy.run --root C:\ZephyrPlatform <command>`
  (e.g. `compare-shadow`, `migrate-legacy*`). To run ad-hoc Python, set `PYTHONPATH`,
  load the `ZP_*` variables from `.env`, redirect output with `*> file` and read the file.
- Old bots: NSSM services with files in `C:\EldoradoBots`.

## Deploy procedure

1. All checks green (pytest, ruff, mypy, typecheck, frontend tests, build). Commit and push.
2. `python scripts/build_windows_kit.py` → kit zip containing a `VERSION` file.
3. Copy the zip to the server (`C:\_staging`), extract to `C:\ZephyrKit`.
4. Find `update.ps1` (`Get-ChildItem -Recurse`) and run it with `-Root C:\ZephyrPlatform`
   (applies migrations, restarts API/worker/scheduler).
5. Check the served `VERSION` matches the commit and the services are running.

## Store status (update when it changes)

- **Zephyr:** live on the platform; old ZephyrStore service stopped and set to Manual.
  Auto-restock is ON.
- **Kawai:** live on the platform since 2026-12-18; old `Eldorado-Kawai` service stopped and set
  to Manual. Old accounts DB: `C:\EldoradoBots\Eldorado API - Kawai smurf\account_manager\accounts.sqlite3`.
- **Jewelry:** live on the platform since 2026-12-18; old `Eldorado-Jewelry` service stopped and
  set to Manual. Restock target 5 per platform (owner's choice; the old bot kept 1).
- All three stores now run on the platform; only the Price Sniper still runs as an old bot.
- **Price Sniper** (old bot, `C:\EldoradoBots\price-sniper`, service `Eldorado-PriceSniper`): prices
  the Credits top-ups; lowers 0.20 at a time until Featured Seller; ignores ehks (owner's friend).
- Server SSH is key-only (2026-12-14); Remote Desktop has NLA on.

## Domain notes and lessons from production incidents

- **Eldorado endpoints:** accounts pause/resume `PUT flexibleOffersUser/me/{id}/pause|resume`;
  items `POST v1/item-management/me/offers/{id}/pause|resume`; top-ups
  `PUT api/predefinedOffersUser/me/{id}/pause|resume` (HTTP 400 "must be active" =
  already in that state — verify against the live state). Vault:
  `GET/POST flexibleOffersUser/me/offers/{id}/secretDetails`, `DELETE …/secretDetails/{entryId}`.
- **Never trust saved offer state** before acting — refresh from the live API first
  (the 10:00 schedule failure came from stale state). Listings are synced every 5 minutes.
- **Never quarantine stock on a systematic error.** One account refused (HTTP 400) is
  released, and only quarantined after another account is accepted; two refusals in a row
  stop the run and raise one `system.error` alert. (A bad rule once quarantined 57 good
  accounts.)
- `email:password` accounts must send login/password in the email details when the
  listing has `include_email_details`.
- Vault trim keeps ≥1 account per platform (Eldorado does not allow 0); an account returns
  to stock only after the DELETE is confirmed by re-reading the vault.
- The order chat (`talkJsConversationId`) appears some time after payment: fetch the order
  again and retry; never drop the message.
- A DB trigger forbids editing a resolved vault-upload row: insert a new row instead.
- **FunPay** has no API; it uses the `golden_key` cookie. Purchase: lot page form →
  `POST /en/orders/new` with `preview=1` → confirm form (`form.js-form-payment`) → POST →
  `/en/orders/<ID>/`; the delivered data is in `.order-secrets-list .secret-placeholder`.
  The first real automatic purchase must be watched together with the owner.
- All time displays use 24-hour format (`hourCycle: "h23"`).
- Buyer replies: **no typo tolerance** (owner's rule). A misspelled CONFIRM/CANCEL never delivers or
  cancels; every new reply is read before deciding (a later clear reply wins).
