# Progress

Read `SPEC.md` first. This file says where we are and what comes next.

## Current stage
**Stage 10 — Shadow mode on the VPS** (next; needs the VPS: prepared up to that point). Stage 7 waits for one check by the owner:
a test message on a Discord test channel (acceptance criterion of Stage 7).

## Next
1. Owner: create a test channel in Discord, add its webhook in Notifications and press
   "Send test" (and "Send test" on a rule) to confirm the messages arrive.
2. Stage 10: install on the VPS in shadow mode next to the old system (see docs/DEPLOY.md).

## Decisions
- 2026-11-14: **Accounts in stock that also appear in the old extraction history**
  (ZephyrStore 157, Kawai 5, Jewelry 0) stay *available*, as in the old system. The owner
  decided not to quarantine them, so the cut-over migration runs without
  `--quarantine-overlaps`.
- 2026-11-14: **Spanish buyer replies are recognised in every store by default**
  (`reply_languages = ["en", "es"]`), at the owner's request for ZephyrStore, Kawai smurf and
  Jewelry. A store can still turn it off in Automation → Deliveries.
- 2026-11-14: **Restock has no separate "offer groups".** Listings that share a stock pool
  (the PC / PlayStation / Xbox offers of the old groups) draw from the same accounts, and the
  stock locks make sure an account goes to one vault only.
- 2026-11-15: **No two-factor sign-in** (owner's decision): sign-in stays with the password
  only. **"All stores" only in Overview and Reports** (owner's decision), as a switch on those
  two pages; every other page works per store.
- 2026-11-15: **Stage 10 runs on the Windows Server 2022 remote desktop** (where the old bots
  run) until the Linux VPS exists: native install without Docker (see docs/DEPLOY-WINDOWS.md).
- 2026-11-14: **A top-up is never marked delivered by the platform.** When the Top-Ups module is
  on, the instructions are sent and the order waits in Orders → Needs you ("Top-up: waiting for
  you") until the owner does it and marks it delivered on the marketplace.
- 2026-11-14: **Review reminders start in manual mode** (as the old tool): the owner picks the
  buyers and starts each batch; automatic mode is a setting. A batch never goes past the day's
  limit. Nothing is queued or sent while the store is in shadow mode.
- 2026-11-14: **Owner away (from 17:00): stages continue without approvals.** Every change is
  listed in `docs/REVIEW.md` so it can be reviewed and changed afterwards.
- 2026-11-14: **Notifications are not posted for stores in shadow mode** unless the channel says
  so ("Also post for stores in shadow mode"): during the parallel run the old system already
  announces every sale, so the same sale would be posted twice.
- 2026-11-14: **Revenue is the order total.** The Eldorado seller API does not return fees, so
  reports show revenue, not net.
- 2026-11-14: **Notification texts are English presets.** The import of the old settings keeps
  the channels, the shown fields, the colours and the switched-off offers, not the old texts.
- 2026-11-14: **An upload whose outcome is unknown and is not in the vault afterwards is
  quarantined, not returned to stock**: it may have been stored and sold already. The owner
  checks it before putting it back.

## Done
- 2026-11-14: `SPEC.md` approved (v1.0).
- 2026-11-14: Repository pushed to GitHub (`zephyr-rl/zephyr-platform`).
- 2026-11-14: Stage 1 — visual direction **Graphite** chosen
  (canvas: https://claude.ai/artifact/3WEgxpEEBm3gzSxo1Lz8Py). Tokens in `DESIGN.md` and
  `frontend/src/styles/tokens.css`.
- 2026-11-14: **Stage 2 — Foundation.**
  - Backend: owner login (argon2id, HttpOnly session cookie, CSRF token, login rate limit,
    session list / revoke / log out everywhere), stores, marketplace connections with
    AES-256-GCM encrypted credentials (key rotation supported), per-store module switches
    with schema-validated, versioned settings, append-only audit log (database trigger),
    transactional outbox + event bus, PostgreSQL job queue (SKIP LOCKED, retries with backoff,
    dead-letter, stale-lock recovery, idempotency keys), connector protocol + fake marketplace +
    shadow (dry-run) wrapper, worker and scheduler (leader lock, idempotent periodic runs),
    JSON logs, `/health` and `/ready`, Alembic initial migration.
  - Panel (Graphite): sign-in, app shell with store selector, Overview, Automation (module
    switches with undo, settings forms generated from the schemas), Settings (stores, shadow
    mode with confirmation, connections, sessions, audit log). Works at phone width.
  - Quality: 51 backend tests against PostgreSQL (invariants I5, I6, I7, I8, I9; concurrent
    workers never run a job twice), 6 frontend tests, ruff + mypy strict, browser walkthrough.
  - Delivery: Dockerfile, `docker-compose.yml` (postgres, migrate, api, worker, scheduler,
    nightly backup, Caddy), GitHub Actions CI.

- 2026-11-14: **Stage 3 — Stock.**
  - Pools and items: payload AES-GCM encrypted, login fingerprint (HMAC) unique per store in any
    state, so an account sold or removed can never be imported and sold again. Twitch tokens as
    encrypted secrets. Append-only item history. Database triggers: items are never deleted,
    `delivered` and `void` are final.
  - Importer for every supplier format (colon/pipe/slash/spaces, tokens, e-mail credentials,
    numbered and glued lists, Russian labels, name/password blocks, supplier headers) with
    preview → confirm (guarded by the text hash).
  - FIFO extraction with copy/download and undo, quarantine/release/void, moves within and across
    stores, low-stock and depleted events, search by exact login.
  - `migrate-legacy`: verified on copies of the three stores — 5,707 / 6,513 / 186 accounts and
    1,391 / 1,391 Twitch tokens reconcile; history imported as 1,762 / 2,564 / 3 "extracted"
    items; a second run creates nothing. (Run again on fresh copies at cut-over.)
  - Panel: Stock (pools, search, recent extractions), pool page (filters, import preview,
    extract, bulk actions, item history), Overview shows stock and low pools.

- 2026-11-14: **Stage 4 — Eldorado connector and listings.**
  - `app/connectors/eldorado`: seller API + TalkJS chat behind the connector protocol. OAuth
    token cached and refreshed on 401, per-connection rate limit, reads retried on
    timeouts/429/5xx, writes never retried blindly; failed deliveries, cancels and vault uploads
    re-read the remote state first (I4). Orders queried per state (the API returns one page of
    50), order lookup by exact id only (the old portal could return a different order), unknown
    states never mapped to known ones, offers of every kind with kind-specific endpoints.
  - 27 contract tests on fixtures (no network), including "shadow mode sends no write".
    Fixtures are built from the field names the old portal used; `eldorado-record` refreshes
    them from the live API with GET requests only and redacts secrets.
  - Listings: read-only sync of every offer, fulfilment settings per listing (stock pool,
    manual / assisted / automatic / message-only, accounts per unit, Twitch confirmation,
    messages, vault info, e-mail details). New listings start as **manual**.
  - `open_connector()` applies shadow mode at run time: writes become `shadow.<action>` audit
    entries and never reach the marketplace.
  - Panel: Listings screen (read offers, edit delivery per offer), Eldorado credentials form.
  - 2026-11-14: checked against a read-only, redacted recording of the live API for the three
    stores (the owner ran `_tests_claude/eldorado_record.py`; GET requests only). Fixed from it:
    order lists are paged with a cursor (the old code thought one page of 50 was all), order
    lookup by id is not available to the seller API (403) so orders are searched in the list,
    reviews are nested in `reviews.results[].orderReview`, chat text comes in a `content`
    array, and the `Buyer_Does_Not_Need_It_Anymore` cancel reason exists. All recorded orders
    (102), offers (51), reviews (100) and messages (10) parse with no unknown states.

- 2026-11-14: **Stage 5 — Deliveries.**
  - Orders polled per store every minute (cursor pages), recorded once; each new paid order
    gets exactly one fulfilment (I2: unique per order, row locked while a step runs).
  - Fulfilment steps commit one at a time: reserve (no partial reservations; one active
    reservation per item, enforced by the database) → send credentials in the chat → items
    delivered (I1: once sent they never come back) → mark delivered on the marketplace.
    Before sending, the order is re-read and the chat is checked, so a lost answer never causes
    a second send (I4). Marketplace errors retry with backoff; after 6 tries or a final error
    the order stops as "needs attention".
  - Modes: manual, message only, automatic, assisted (owner approves), plus the Twitch buyer
    confirmation (CONFIRM / CANCEL; one clarification, then a person; the owner writing in the
    chat stops automation). Messages are the ones buyers already received from the old portal.
  - Reply classifier: English built in, Spanish as a per-store pack (on by default since the
    decision of 2026-11-14).
  - Kill switch: "Deliver automatically" off holds every automatic listing for approval.
  - Shadow mode: records what would happen (mode, confirmation, stock available) and touches no
    stock and sends nothing (I9).
  - Orders screen: "Needs you" / "In progress" / "All", order timeline, approve (with
    confirmation), retry, mark handled by hand (unsent accounts go back to stock), attention
    badge in the menu, "Check for new orders".
  - Design note: credentials are sent before marking the order delivered (the order the old
    portal used in production), so the items are committed as delivered the moment they leave.

- 2026-11-14: **Stage 6 — Restock.**
  - Per listing (account offers only): "Keep the vault stocked", accounts kept in the vault
    (or the store default), resume the offer when it was paused with an empty vault. Delivery
    stays Manual on these listings (the marketplace delivers from the vault), and paid orders on
    them are only recorded.
  - A pass per listing, under a database lock (two workers never upload to the same vault):
    read the vault → resolve earlier uploads with an unknown outcome → top up from the pool →
    resume the offer if it was paused and something was uploaded.
  - Every upload is a `vault_uploads` row (history: never deleted, a resolved row is final),
    committed as "pending" with the account reserved *before* calling the marketplace. Success:
    the account is delivered for good (I1). Refused: back to stock. Unknown (timeout): stays
    pending and is resolved by reading the vault on the next pass.
  - Accounts already in the vault are quarantined instead of uploaded twice.
  - Shadow mode records "would upload" / "would resume" and touches no stock (I9).
  - Runs every minute; each listing is checked when its interval (store setting) has passed.
    "Restock now" in Listings runs one listing immediately, after a confirmation dialog that
    says the accounts leave the stock for good (or that nothing is sent, in shadow mode).
  - Listings screen: vault count against the target, last result, recent uploads (login hint
    and state only, never passwords).
  - Tests: 205 backend (19 new: top-up, refill after a sale, e-mail details, store default,
    empty pool, duplicates, refused / unknown / unknown-but-stored uploads, resume rules, shadow
    mode, 4 concurrent passes, restock and chat delivery sharing a pool, history triggers,
    validation, interval, API). Browser walkthrough on the fake marketplace.

- 2026-11-14: **Stage 7 — Notifications, chat monitor, reports.**
  - Notifications: Discord webhook channels (URL encrypted, shown as a hint), rules = event +
    store (or all) + channel + template, with English presets in the layout of the old
    notifications (sale, buyer message, daily report, delivery problem, low / empty stock,
    vault restocked). Template editor with variables and a live Discord-like preview, "Send
    test" per channel and per rule, log of every message with "Send again" for failures.
  - Delivery: one message per (event, rule), unique in the database, so a re-dispatched event
    never posts twice; sent by a job that follows Discord's rate limit (retry_after) and retries
    outages with backoff; a deleted webhook stops and is shown on the channel. Credentials never
    appear in a message. HTTP client logs are silenced (they contain the webhook URL).
  - Instant-delivery sales (from the vault) are announced once when first seen, if recent.
  - Chat monitor (module, on by default, read-only): the old anti-spam rules (new and at most
    5 minutes old, not answered, seller not active in the last 3 minutes, 20-minute cooldown,
    courtesy replies on delivered orders ignored, automatic messages are not the seller,
    CONFIRM / CANCEL left to deliveries), alert words mark a message urgent. Messages page with
    the conversations waiting for a reply, "Mark handled", and a badge in the menu.
  - Reports (module): numbers for any range in the store's time zone (revenue, orders,
    accounts delivered, cancellations, by product type, by listing, stock), CSV export (safe
    against spreadsheet formulas), Reports page with a revenue-per-day chart (with table view).
    Daily report at the store's time, exactly once per store and day (database), sent up to
    3 hours late if the platform was down at that time.
  - `migrate-legacy-settings`: imports the old Discord webhooks, notification layout, chat
    cooldown, report time, time zone (Kawai smurf: Europe/Madrid) and last reported day.
  - Tests: 242 backend (37 new), 7 frontend. Browser walkthrough with a fake Discord.

- 2026-11-14: **Stage 8 — Top-ups and review reminders.**
  - Top-ups (module): when a top-up order is paid, the instructions are sent once in the order
    chat (the listing's own message, else the imported per-offer message, else the module's
    default) and the order goes to the new state "Top-up: waiting for you" (Needs you). When the
    owner marks it delivered on the marketplace, it is done; if the buyer cancels, cancelled.
    The platform never marks a top-up delivered. Before sending again after a failed attempt the
    chat is read (I4). Listings: per top-up listing, "Send the top-up instructions" and its own
    message. Module off, or the offer switched off: nothing is sent (manual).
  - Review reminders (module): candidates = delivered/completed orders at least `delay_hours`
    and at most `lookback_days` old, never reminded, one per buyer within the cooldown, after
    the review filter (skip negative / skip reviewed / remind all, read from the marketplace's
    reviews). One reminder per order ever (database). Sent one at a time through the job queue
    with a random pause (20-50 s by default), at most `daily_cap` a day, re-checking the review
    right before sending; committed as "sending" before the message goes out and checked in the
    chat after an interruption. Retryable errors: up to 3 tries. Page "Review reminders": today's
    count against the limit, the buyers to remind (select and send, with confirmation), empty the
    queue, history.
  - `migrate-legacy-settings` also imports `topup_config.json` (default and per-offer messages,
    offers switched off; `{buyerUsername}` → `{buyer}`, `{productName}` → `{product}`,
    `{orderId}` → `{order}`) and `buyer_reminder_config.json` / `buyer_reminder_history.json`
    (settings, and every order already reminded so it is never reminded again).
  - Automation: settings with a fixed set of choices are shown as a select; settings edited per
    listing are shown as a count with a pointer to Listings.
  - Tests: 268 backend (26 new), 7 frontend. Browser walkthrough (top-up in Needs you, listing
    switch, Automation, reminders queued and sent).

- 2026-11-14: **Stage 9 — Panel screens, desktop and mobile.**
  - Top bar: global search (orders by id or buyer; stock accounts only by their exact login,
    also when pasted as login:password, since logins are stored as fingerprints). Enter or click
    opens the order, or the account's history in its pool (deep links `/orders?order=` and
    `/stock/<pool>?item=`).
  - Overview: today's revenue, orders, accounts delivered and orders that need you; a "To do"
    list (orders that need you, buyers waiting, low pools, failed jobs); recent activity of the
    store (from the audit log).
  - Settings: change password (signs out every other session), backups (the nightly dumps,
    with an alert when the newest is older than 36 hours; the folder is mounted read-only into
    the API container).
  - Phones: every page checked at 390 px wide, no horizontal scrolling; row actions wrap under
    the text.
  - Not done (left for the owner to decide): an "All stores" choice in the store selector (each
    page works per store; Notifications is already for all stores), and optional two-factor
    sign-in (TOTP).
  - Tests: 272 backend (4 new), 7 frontend; desktop and mobile walkthrough.

- 2026-11-14: **Stage 10 prepared (up to the point that needs the VPS).**
  - `docs/DEPLOY.md`: install on the VPS, import, shadow period with the daily comparison and
    its exit criterion, cut-over store by store, rollback.
  - `compare-shadow`: compares the old system's logs (deliveries with their number of accounts,
    top-up instructions, vault uploads per offer) with the platform's simulated deliveries and
    shadow decisions for the same period; never reads the delivered messages (they hold
    credentials); says when the old logs (about 200 entries) do not cover the period; exits
    with an error when there are differences (for cron).
  - `migrate-legacy --sync-removed`: before the cut-over, takes out of sale every account
    imported earlier that is no longer in the old stock (sold or removed by the old system
    during the shadow period), matched by login so an account moved to another category there
    is kept. Without it, those accounts would be on sale twice.
  - CI starts the whole production stack (`docker compose up`) and checks the API and the panel
    answer through Caddy. It found that access by IP (no domain) failed at the TLS handshake:
    browsers send no server name to an IP; fixed with `ZP_DEFAULT_SNI` in the Caddyfile.
  - Tests: 275 backend (3 new).

- 2026-11-15: **All stores in Overview and Reports.**
  - A "<store> / All stores" switch on both pages (remembered per page in the browser).
  - Overview, all stores: today's totals, one row per store (revenue, orders, accounts, orders
    that need you, buyers waiting, low pools; each number opens that store's page), activity
    of every store with its name.
  - Reports, all stores: the same numbers added up, each store's days in its own time zone
    (Kawai smurf: Madrid), plus "By store"; listings and pools show their store. The CSV export
    stays per store.
  - API: `GET /all/summary`, `GET /all/overview`.
  - The old system's SQLite database is opened read-only with its path quoted (Windows folders
    have spaces).
- 2026-11-15: **Windows Server kit** (Stage 10 runs on the remote desktop, next to the old bots).
  - `scripts/build_windows_kit.py` builds the kit: backend, built panel, `deploy/windows/`
    scripts, docs/DEPLOY-WINDOWS.md. `INSTALL.bat` / `UPDATE.bat` (elevate themselves).
  - Install into `C:\ZephyrPlatform`: uv + Python 3.12, PostgreSQL 16 (EDB installer,
    unattended, service ZephyrPostgres, port 5433, localhost only), `.env` with generated keys
    (never replaced; readable by Administrators and SYSTEM only), database and owner account,
    scheduled tasks "Zephyr Platform" (supervisor at boot + every 5 minutes, one instance) and
    "Zephyr Platform backup" (04:17, 14 days kept). Panel on `127.0.0.1:8600` only; the old
    ports 5000/7000/8000 are untouched.
  - `app/deploy/`: `supervisor.py` (runs migrations, then the API, 2 workers and the scheduler;
    restarts with backoff; rotated logs; stops on `run\stop`), `backup.py` (pg_dump, prune),
    `setup.py` (init-env, init-db, has-owner, check), `run.py` (zephyr.bat: CLI with the
    install's settings), `legacy_snapshot.py` (SNAPSHOT_OLD.bat: read-only copy of
    `C:\EldoradoBots\Eldorado API - *`; SQLite through its backup API; backup folders skipped).
  - The worker and the scheduler also stop when `ZP_STOP_FILE` exists (no SIGTERM on Windows).
  - `create-owner --password-env` for unattended installs.
  - CI job `windows-kit` (windows-2022) builds the kit and runs INSTALL, sign-in, backup,
    CHECK, a second INSTALL (keys unchanged), UPDATE, STOP and START for real.
- 2026-11-15: **Installer: owner password asked by PowerShell** with a `*` per character and
  a repeat; the first real install on the server stopped there because Python's hidden prompt
  showed nothing while typing. The password reaches `create-owner` through a temporary
  environment variable that is removed right after.
- 2026-11-15: **Time zone picker** in Settings > Stores: type a city, country or offset
  (`utc-03`), pick from the list (offset shown). `GET /timezones` lists the tz database the
  backend uses (Region/City names plus UTC, old duplicate names of the same city hidden);
  aliases a browser reports are still accepted. On the server the owner had typed
  "Buenos Aires/Argentina", which is not a tz name.
- 2026-11-16: **Messages: CONFIRM / CANCEL replies and "thanks" no longer count as waiting.**
  Seen on the server (3 threads: 2 ZephyrStore, 1 Kawai smurf): buyers' "confirm" on orders
  the old system had already delivered and answered. In shadow mode there is no fulfilment
  here, so only the alert was silenced, not the "waiting" count. Now `chat_threads.no_reply_needed`
  is worked out on every scan (CONFIRM/CANCEL in any enabled language; a thanks on a delivered
  or completed order), also for threads of orders that are no longer scanned.
- 2026-11-16: **Update over SSH stopped half way once** (platform down about a minute, no
  data touched): with all output redirected, Windows PowerShell turned uv's progress lines
  on stderr into errors after the platform was already stopped. Running UPDATE again brought
  it back. The scripts now judge native programs by their exit code only, and CI runs UPDATE
  with redirected output.
- 2026-11-16: **Old data imported on the server** (over SSH; old folders only read).
  - `legacy_snapshot`: copies of `C:\EldoradoBots\Eldorado API - *` in
    `C:\ZephyrPlatform\legacy` (folder restricted to Administrators and SYSTEM).
  - `migrate-legacy` (dry run first, then real; reports in `legacy\reports`): Zephyr 5669
    accounts in 19 pools, 1769 history items; Kawai 6461 in 4 pools, 2616 history items;
    Jewelry 179 in 2 pools, 3 history items. All "OK, counts reconcile". In stock and also in
    the old history: 157 (Zephyr) + 5 (Kawai) = 162, left available as decided.
  - `migrate-legacy-settings`: 5 Discord channels, 3 rules per store, chat cooldown, report
    time, last reported day (2026-11-15), Zephyr top-up messages and 221 already-reminded
    orders. Jewelry's time zone set to America/Argentina/Buenos_Aires from the old config
    (it had been created with Europe/Madrid). Channels do not post while stores are in shadow
    mode.
- 2026-11-16: Owner's decisions: the 162 accounts in stock and in the old history stay
  available (confirmed again after seeing where they came from: mostly category renames and
  moves, Oct 2 - Nov 10). Jewelry's time zone set to **Europe/Madrid** (audited store update);
  running `migrate-legacy-settings` again for Jewelry would put the old config's Buenos Aires
  back, so do not re-run it without checking.
- 2026-11-16: **Cross-platform cards** (the old system's "crossPlatformGroups"; missed in the
  first plan, pointed out by the owner).
  - `listing_groups` + `listings.group_id/device`. A card joins the PC, PlayStation and Xbox
    offers of one product, one stock pool, one vault target per platform, the extra text,
    e-mail details and auto-resume. The card copies its settings to its listings, so restock
    keeps working per listing (same locks, same never-sold-twice rules), all from one pool.
    A member listing refuses pool/vault changes of its own ("change it on the card").
  - A card can wait for an offer not synced yet; "Read offers from marketplace" attaches it.
  - API `/stores/{id}/listing-groups` (list, create, update, on/off, delete, restock now).
    Deleting a card leaves the offers, with restock off.
  - Panel: Listings → "Cross-platform cards" (platform state, vault n/target, pool stock,
    on/off, Restock now, editor); member rows show "Card · PC" and "Edit card".
  - Sale notifications get `{platform}` (PC / PlayStation / Xbox); the sale preset shows it.
  - `migrate-legacy-restock`: restock module (on/off, interval rounded up to minutes, default
    target), cards (matched by the old group id on re-runs), single offers with a category.
    "Manual only" offers are left alone; extra-text presets are not imported (already in each
    card).
- 2026-11-16: **Restock setup imported on the server** (`migrate-legacy-restock`, dry run
  first): Zephyr 6 cards (all 18 offers attached; restock module on, every 1 min), Kawai 1
  card (restock module off, as in the old system), Jewelry 1 card (module on, every 2 min).
  Kawai's and Jewelry's offers attach when their offers are read from the marketplace.
  Stores stay in shadow mode: restock only records what it would upload.
  `zephyr.bat` now prints reports as UTF-8 (offer names with emoji broke the Windows console).
- 2026-11-16: **Listings split in tabs, like the old system** (owner's request, plan approved).
  - Tabs Accounts (default) / Custom items / Top-ups, with counts; the tab is in the address
    (`/listings?tab=items`). Search by title, state filter (All / Active / Paused / Closed)
    and "Show offers gone from Eldorado" (off by default) on every tab.
  - Accounts: "Automatic restock" switch in the header (the store's Restock module, same as
    Automation → Restock). Turning it off is immediate; turning it on in a live store asks
    first. Then the cross-platform cards and the account offers table.
  - Custom items and Top-ups: compact cards (no images, owner's decision). Item card: price,
    units on Eldorado, pool and accounts left (or "Message only"), delivery mode, units per
    sale, CONFIRM, a switch for automatic delivery (off = Manual), first line of the
    message, Eldorado link, Edit. Top-up card: price, platform, units, "Send instructions"
    switch, own or general message, "N wait for you" linking to Orders filtered to that offer.
  - Listings store the offer's platform (Eldorado `tradeEnvironmentValues`); the listings API
    returns `platform` and `orders_need_you`; `GET /orders?listing_id=`.
- 2026-11-16: **Automation trimmed, switches moved to Listings** (owner's decisions).
  - Removed: Account check (it did nothing). Restock and Top-Ups are no longer listed in
    Automation (`managed_in="listings"`); they still run as modules.
  - Listings header: "Automatic deliveries" (the Deliveries kill switch, every tab), on
    Accounts "Automatic restock" with the check interval (1-60 min), on Top-ups "Top-up
    instructions" and "General message". Turning any of them on in a live store asks first.
  - Restock has no store default target any more: a card or offer without its own keeps 1
    (migration strips `target_quantity`; imported cards keep their 5 or 2).
  - Deliveries is always on (orders feed reports, top-ups, chat monitor and reminders): its
    switch is gone and the API refuses to turn it off.
  - Automation now says "settings for <store>": messages and settings are per store. Cards no
    longer stretch to the height of their neighbour (Reports was very tall).
- 2026-11-16: **Stock rebuilt as the old Account Manager** (owner's choices: credentials always
  visible, "Remove" instead of delete, export keeps accounts in stock with a warning).
  - Layout: pools on the left (game filter with totals, available count, ⚿ tokens, New pool,
    archived on demand), the selected pool on the right; /stock opens the first pool.
  - Top bar: Undo last extraction (pool and count), Convert format (structured blocks →
    login:password[:token], copy or import into the pool), Extraction history (all, by pool,
    view accounts, undo), Find a login (exact, every pool, history included).
  - Pool: Import, Extract, Copy all, Download .txt, Copy tokens, Settings (rename, game, alert,
    archive; delete only if it never had accounts). Table with login, password, token and
    e-mail always shown, copy buttons, search by login / e-mail / token (the server decrypts
    the pool in memory; nothing stored in plain), state filter, 25/50/100/250 per page with
    "1 / N", History, Remove / Put back, bulk Quarantine / Release / Move to pool / Move to
    store / Put back. Every view and export of credentials is in the audit log.
  - **Moving between stores without conflicts**: an account is in stock in one store at a
    time (the same fingerprint everywhere). Moving A→B→A brings back the old row in A
    (history kept in one place); accounts sold in the target store are kept in the source.
    Import: accounts in stock in another store are refused ("move them from there"); accounts
    taken out earlier in this panel (extracted, removed, moved away) can be put back with a
    checkbox; sold, voided and old-system history stay blocked. Checked on the server: no
    account is in stock in two stores today.
  - API: `/pools/{id}/accounts`, `/pools/{id}/export`, `DELETE /pools/{id}`, `/items/remove`,
    `/items/put-back`, `/convert`; import commit `put_back`; pool `tokens`.
- 2026-11-16: **Restock: an odd vault answer is an error, never an empty vault.** The old bot
  over-stocked "Affluenter … 35 Drops" (29 accounts for a target of 5) because a failed vault
  read left the count at 0 and it uploaded 5 more. Here a 429 / 5xx / timeout already stopped
  the pass; now a 200 that is not a list of accounts (an HTML page, another JSON shape, an
  entry without a login) also raises and nothing is uploaded. Tests: 5 odd answers, empty
  vault `[]`, and a restock pass after a failed read (0 uploaded, last count kept).
- 2026-11-17: **UI polish with unslop** (skill by Damir Sokolovsky, @heydamir, CC BY 4.0).
  Light-slop audit, so polish mode: same palette, fonts, features and section order.
  - Accent kept for primary actions: the chosen option of every segmented control is now a
    surface step; neutral logo mark; quieter nav counts.
  - Badges: calm states are a dot and text, only warnings and problems get a tint and an icon
    (no more ✕ / ▲ text glyphs). Stock uses line icons for copy and tokens.
  - Redundant labels removed ("Account" on every account offer). Headings at weight 500.
  - Reports chart: neutral columns, the latest day in the accent; table bars neutral.
  - Automation labels in sentence case; review filter hint without raw values.
  - Palette checkboxes. Fixed "1 unit ·" in Orders and the cut order id in Messages.
  - Overview rebuilt around "Needs you" (largest block, amber count, calm when empty), a
    "Today" card, Stock (low pools named) and System (connection, modules, jobs as status
    dots); activity groups repeats (×4) and shows 8 with "Show more". Same for All stores.
  - The sidebar "cut at 900px" seen in full-page screenshots is a capture artifact: it is
    sticky and fills the screen while scrolling.
- 2026-11-23: **Cut-over preparation started** (Antigravity subscription ended; the owner asked
  to take over the old project and move to the new one).
  - Shadow comparison over 72 h showed the platform would have delivered nothing: the custom
    item offers were never mapped (the old `item_delivery_config.json` had no importer) and
    Kawai's and Jewelry's offers had never been read.
  - New `migrate-legacy-items` (read-only on the old folder; `--sync` reads the offers first,
    `--dry-run`): store message ({items} + old guide, "Twitch Account" label), CONFIRM /
    CANCEL texts, kill switch; per offer the pool (old category), automatic or held for
    approval, accounts per unit, confirmation and own guide; "tip" offers become text-only.
    Tests: tests/test_legacy_items.py.
  - Applied on the server (stores still in shadow mode): stock re-synced with the old databases
    (`--sync-removed`: Jewelry +2 / 7 taken out, Kawai 6 taken out, Zephyr 129 taken out; all
    counts reconcile), offers read and item deliveries mapped (Jewelry 1, Kawai 6, Zephyr 7 +
    2 tip offers as text), restock setup re-imported.
  - Re-running the restock import changed Zephyr's restock switch; I set it back to on, but the
    owner had decided it stays off. Now off (interval 1 min kept; audit actor
    `claude:owner-asked-off`). The importer now only sets the switch and interval on the first
    import. Restock state: Zephyr off, Kawai off, Jewelry on (every 2 min).
- 2026-11-24: **Tools → Rocket Pass check** (the owner's RocketPassChecker, rewritten in Python).
  - Owner only, not tied to a store. Add an Epic account by pasting the authorization code (or
    the page text / URL); its session is kept encrypted (`rp-epic:` context) and refreshed on
    every use (Epic rotates refresh tokens). "Forget" deletes it; history stays.
  - Check (read the pass), Claim Fortnite Crew pass (claims and retries every 2 s for up to
    60 attempts), Xbox sync (Microsoft device code the first time, shown in the panel; the
    Xbox sign-in is then kept encrypted, `rp-xbox:`). Checks run as jobs; the page follows them.
  - Uses the games' private APIs (Epic launcher client, EOS, PsyNet websocket, Xbox Live), and
    the PsyNet keys from psy.jaren.wtf with built-in fallbacks, like the original script.
  - Tables rp_epic_accounts / rp_checks (migration b3e9c1d7a4f2); dependency `websockets`.
    Tests: tests/test_rocket_pass.py (protocol fakes, jobs, Xbox wait, API).
  - Owner's correction: adding an account is only a field to paste the code or the JSON, like
    the old project (no "Open Epic sign-in" button or steps).
  - "Copy Epic login link" (copies the launcher login URL without showing it; the button turns
    into "Copied"). "Show report" on accounts with the premium pass: the old checker's text
    (display name, account id, status, tier, XP boost, pips, season end
    "YYYY-MM-DD HH:MM:SS UTC (in Xd Yh Zm)") and "Copy text". Never the Entitlement Claim line
    (owner's choice).
- 2026-11-24: Shadow check day 1 of 3 (24 h): no differences in any store. Zephyr: 7 top-up
  instructions match, 7 account orders delivered by Eldorado from the vault (restock off on
  both sides), no custom-item orders yet. Kawai and Jewelry: 1 automatic item delivery each,
  same order as the old bot.
- 2026-11-24: **Messages count closer to Eldorado** (the panel showed 30 waiting in Zephyr, the
  site none). Eldorado does not expose which chats the seller read (TalkJS messages carry no
  readBy and the user-conversations endpoint answers 403), so the panel counts "buyer wrote
  last". Almost all 29 were closing messages after the seller's answer. Owner chose:
  - closing messages don't count: built-in list (thanks, thx, ty, appreciate, np, ima check,
    todo bien, esta bien, ...) matched as whole words in messages of up to 8 words without a
    question, plus the owner's own list; on delivered, completed, cancelled or refunded orders;
  - a conversation stops counting after 24 h without an answer (still under "All");
  - "Mark all as read" on Messages (`POST /messages/handled-all`, audited).
- 2026-11-24: **Rocket Pass check log.** Every check keeps a step log (`rp_checks.log`,
  migration c5a2d8e6f1b3): each HTTP answer (method, host and path, status and the error
  fields, never tokens), PsyNet keys source, websocket requests and answers, retries, the
  final result or the error with its type. Unexpected errors now end the check as failed
  with the reason instead of leaving it running. "Log" button on each history row, with
  "Copy log".

## Notes
- New stores start in **shadow mode**: nothing is sent to a marketplace until it is turned off
  (with a confirmation dialog).
- Only the fake (testing) marketplace exists until Stage 4.

## 2026-11-26 — French and Italian CONFIRM / CANCEL replies: clarify only

- Owner's decision: no typo tolerance for CONFIRM / CANCEL ("Congirm" stays unclear); keywords in French or Italian are clarified, never acted on.
- `deliveries/replies.py`: `FOREIGN_KEYWORDS` (French, Italian) and `foreign_language(text)`. Whole words only, at most 6 words, no "?". Only checked when the English/Spanish reading is unclear.
- `_read_replies`: a French or Italian keyword sends the new Deliveries text `language_clarification` once (asks for CONFIRM or CANCEL in English), adds the note `language_clarification_sent`, and raises the "Delivery needs you" alert saying the order is still waiting. Nothing is delivered or cancelled. A later English CONFIRM / CANCEL works as usual. A second French/Italian reply moves the order to needs-attention with an alert.
- The new text counts as an automated message (not the seller writing) in deliveries and the chat monitor.
- Tests: 3 new in tests/test_deliveries.py; 344 pass.

## 2026-11-26 — Shadow comparison, full 76 h (2026-11-23 18:12 to 2026-11-26 22:12 UTC)

- Zephyr: the same. 6 deliveries, 21 top-up instructions, 0 vault uploads (restock off in both systems, by the owner).
- Kawai: 2 the same, 2 explained:
  - 39aa9f77: the old bot asked, the buyer confirmed and it delivered within 21 s (16:37:34 to 16:37:55 UTC); the platform's next read was 16:38:01 and saw it delivered. Only possible while both run.
  - 17645779: the platform would have asked for CONFIRM; the buyer wrote "Congirm", opened a dispute, and the order was delivered by hand. Not a bot delivery on the old side.
- Jewelry: 1 delivery the same; restock differs because both systems check the same vaults every 2 minutes (old checkInterval 120 s, platform interval 2) and only the first to see a gap fills it. The platform's one upload (273d7e16 at 23:26:03 UTC) matches the old bot's at 23:26:47; the old bot got there first the other 4 times. All 3 listings show Vault 5/5 on the platform.
- No platform faults found. Zephyr meets the 3-day condition for its cut-over.

## 2026-11-26 22:25 UTC — Zephyr cut-over: live on the platform

- Old vs new comparison (scripts/cutover/cutover_diff.py: re-runs the items, restock and settings importers in one rolled-back transaction and diffs the platform before/after): 1 difference only, the new `language_clarification` text, which the old bot does not have. By design: Discord titles in English, orders read every 60 s (old: 20 s), restock off (owner's choice).
- Stock: 19 pools, 5,530 accounts, counts reconcile; 10 accounts taken out in the old system synced as removed.
- No order was half-handled: the old bot's 52 pending-confirmation records were all delivered or cancelled; no open order had a shadow fulfilment. Only c485d707 (in dispute since 11/24) is open, untouched by both.
- With the owner's explicit OK: `Eldorado-ZephyrStore` stopped and set to Manual start; final `migrate-legacy --sync-removed`; Zephyr's shadow mode turned off (scripts/cutover/shadow_off.py, audited as `claude:cutover-owner-ok`).
- Checked after: orders.poll, deliveries.check_replies, chat_monitor.scan and reports.daily run without errors and no shadow.* decision is recorded for Zephyr. Kawai and Jewelry stay in shadow.
- Known gap for the next cut-overs: a paid order that already has a shadow (simulated) fulfilment is not taken over when shadow ends. Check for those right after turning shadow off (shadow_off.py lists them).
- To do: rotate Zephyr's Eldorado credentials (the old bot's copy still holds them).

## 2026-11-27 — Pull back extras (vault trim)

- Cause of the over-stocked vaults (old system, restock_manager.py `restock_cross_platform_group`): when reading a vault failed (rate limit "Quota exceeded", Cloudflare 1015) the count stayed 0, so the whole target was uploaded again on top of what was there; it also ignored paused offers and resumed them. Logs (from 11/18): Ranked Ready PlayStation got batches of exactly 5 (5+5+10); 113 / 69 DROPS logged 60 and 22 "out of stock" warnings while their vaults held 4–15 each. The platform already refuses to read a failed vault as empty.
- New: `vault_remove` in the connectors (Eldorado: DELETE secretDetails/{id}; shadow records `shadow.vault_remove`; fake), `app/modules/restock/trim.py`, `POST /stores/{id}/listing-groups/{gid}/trim {keep, apply}` and a "Pull back extras" window on each cross-platform card (preview, then confirm).
- Rules: keep at least 1 per platform; vaults read live; accounts the platform took out by hand return as the same row, unknown ones are added from the vault's credentials; accounts in a final state stay in the vault; an account returns to sale only if Eldorado confirmed the removal and a new read no longer lists it; an unconfirmed removal of an account that is gone goes to quarantine; the card's restock lock is held. Audited as `listing_group.vault_trimmed`, item events `pulled_back`.
- Tests: tests/test_vault_trim.py (6). 350 pass.

## 2026-11-27 — Stock: accounts numbered 1, 2, 3… on screen

- Owner's request: the "#" column shows the row number in the current list (continues across pages); the fixed `position` stays in the database for ordering and history but is no longer shown. "Find a login" no longer shows the position.

## 2026-11-27 02:40 UTC — Zephyr: extras pulled back (owner's OK)

- Kept: Ranked Ready PC 5 / PlayStation 1 / Xbox 5; 69 DROPS and 113 DROPS 2 per platform (scripts/cutover/trim_run.py, actor `claude:owner-asked-trim`).
- 75 accounts removed from the Eldorado vaults and returned as available: Ranked Ready +45 (14 → 59), RLCS x49 +8 (0 → 8), RLCS x93 +22 (0 → 22). 0 quarantined, 0 errors. A fresh read confirms every vault at the kept number.
- The Eldorado DELETE secretDetails/{id} endpoint works (first use; the old system never called it).

## 2026-11-27 — Restock leaves paused offers alone

- A listing paused on the marketplace that still has accounts in its vault was paused by the owner (an offer that sold out has an empty vault): restock neither tops it up nor resumes it, and says "Paused with accounts in the vault: left as it is." A paused offer with an empty vault is still restocked and resumed as before.
- Test added in tests/test_restock.py; 351 pass.

## 2026-11-27 02:40 UTC — Zephyr restock on (owner's request)

- Restock module turned on for Zephyr (interval 1 min, actor `claude:owner-asked-restock-on`, scripts/cutover/restock_on.py).
- First pass: 12 accounts uploaded to vaults that had sold below target since the old bot stopped (Sky Blue Affluenter PS 3, PC 1; Black Neural Network Xbox 3, PS 5). Every vault now at its target or above; Ranked Ready PlayStation (paused, 1 account) left alone as designed.

## 2026-11-27 — Offer schedule (pause at night, turn on in the morning)

- Owner's request: offers left open at night by mistake. Each offer in Listings (accounts, custom items, top-ups) has a "Schedule" button: "Pause at" and "Turn on at" (store time zone, the window may cross midnight). The card shows "Schedule: Paused HH:MM–HH:MM every day".
- `app/listings/schedule.py`, job `listings.schedule` every 60 s for every active store (registered by the always-on Deliveries module), `PUT /stores/{id}/listings/{lid}/schedule {off, on}` (both null removes it). Migration d4f7a2c9e1b5 adds listings.schedule_off/on/applied/last_at/note.
- Acts only when the wanted state changes, so a pause or resume by hand in between is kept until the next scheduled time. Saving a schedule inside the off window pauses at once; inside the on window nothing happens until the next off time. Closed offers are left alone. Shadow mode only records. Failures raise a "System error" alert; a permanent error is not retried every minute.
- Eldorado connector: top-up offers can now be paused/resumed (they are item-management offers; the item endpoints are used).
- Tests: tests/test_offer_schedule.py (6); 357 pass. Checked in the browser.

## 2026-11-27 — Offer schedule: 24-hour times

- Owner's request: the browser's time picker showed AM/PM. The two fields are now plain 24-hour "HH:MM" text (type digits: "2330" → 23:30, "800" → 08:00), validated 00:00–23:59. Checked in the browser.

## 2026-11-27 — Whole panel in 24-hour time

- Owner's request: every date/time formatter in the panel (Orders, Overview, Listings, Stock, Messages, Notifications, Reminders, Reports, Settings, Rocket Pass) now uses `hourCycle: "h23"` ("Nov 27, 2026, 13:14"). Backend texts already used %H:%M.

## 2026-11-28 — Offer schedule fix: top-ups did not pause/resume

- What happened: at 01:00 the schedule tried to pause the two "Credits" top-ups with the item endpoint and Eldorado answered 404 (2 "System error" alerts). At 10:00 the saved state still said "active" (never refreshed since 11/23) so nothing was turned on while the offers were paused on Eldorado.
- Top-ups are "predefined offers": `PUT api/predefinedOffersUser/me/{id}/pause|resume` (checked live on an already-paused offer: PUT answers 400 "To pause an offer it must be active.", POST answers 405). A 400 on pause/resume is now checked against the live state and accepted when the offer is already there.
- The schedule reads the live state of the offers it is about to change before acting (if the read fails it tries again the next minute).
- Test added; 358 pass.

## 2026-11-28 — Daily report: new layout (owner: "todas", in English)

- Fixed all five points: fields the old panel had turned off are gone (date line/time zone, orders, accounts delivered, per-pool stock); offers are named short (first run of words between emojis/separators, seller warnings like "linking/check/not working" skipped, 45 chars) and added up across platforms with the platforms listed ("Credits (PC, PlayStation)"), top 8 by revenue + "… and N more"; the right words per type ("🚀 Top-ups: 10 in 10 orders", "📦 Custom items: 1 sale", "🎮 Accounts (instant): 4 in 4 orders").
- Fields now: Revenue, Cancelled, By product type, By listing, Stock at closing (total), Status (orders waiting for the owner, a real count). New variables `stock_total`, `status`.
- Migration e8b3c1f6a2d4 moves the saved daily-report rules still on a generated template to the new one (edited templates untouched). The legacy settings importer maps the old toggles to the new field names.
- Tests updated/added; 359 pass.

## 2026-11-28 — Resale from FunPay

- Owner's request: an Eldorado custom-item offer whose sales are bought automatically, one unit each, from a FunPay lot (first lot: https://funpay.com/en/lots/offer?id=79230403, saydis "Rocket League Twitch Drops", 116 items, auto-delivery). Owner chose automatic buying; price limit 3.50 USD with an alert when FunPay goes over.
- First purchase made by hand with the owner's explicit OK (FunPay order #C327HLUN, 2.92 USD from the balance): it showed the flow. FunPay has no API; the site is used with the `golden_key` cookie: lot page form (`csrf_token`, `price_guard` = base64 "rub|usd|eur" balance price) → `POST /en/orders/new preview=1` → confirmation `form.js-form-payment` (method 30 Litecoin, gate 45; "charged for X $ from Y $", "Remaining price 0 $" when the balance covers it) → `POST` it → `/en/orders/<ID>/`, delivered text in `.order-secrets-list .secret-placeholder`. The Pay form was inspected on a confirmation page the owner opened, without paying.
- New `DeliveryMode.resale` (custom items): after the buyer's CONFIRM (when asked) the platform buys on FunPay, sends the listing message with {items} = what FunPay delivered, and marks the order delivered. The FunPay order is not confirmed by the platform.
- Safety: one `resale_purchases` row per order (unique), set to "buying" and committed right before paying; an unclear payment (no answer / no order number) is never bought again by itself and needs a person (`POST …/resale/purchases/{id}/not-bought` after checking FunPay). Never pays unless the balance covers everything (remaining 0) and the price is ≤ the listing's limit. Price, balance and sign-in failures leave the order in Needs you with a Resale alert. Kill switch (automatic deliveries off) holds resale orders for approval. Delivered text stored encrypted.
- Price watch every 10 minutes for stores with resale listings; one "resale.alert" when the price goes over the limit and one when it comes back. Low balance alert after a purchase.
- Settings → FunPay (resale): connect with the golden_key (checked before saving, stored encrypted, only a hint shown), balance, check, disconnect.
- New alert event `resale.alert`; presets "Resale alert" and "System error".
- Migration f2c7d9a1b3e6. Tests: tests/test_resale.py (8, fake FunPay with the real markup); 367 pass. Checked in the browser.
- Found: no notification rules exist for `order.delivery_failed` or `system.error` in any store, so those alerts reached no one.

## 2026-11-28 — Resale: owner's adjustments

- Price limit for the saydis lot: 5 USD (set on the listing; the editor suggests 5.00).
- The buyer gets the store's default delivery message (or the listing's own, now optional) with the login and password read from the seller's delivery ("Twitch☑️Логин(login): …☑️ Пароль(password): …☑️") in the usual account block. If the delivery has no readable login and password, nothing is sent: the order waits in Needs you with an alert.
- Alert rules for Zephyr sent to the "Zephyr chat" channel: Delivery needs you, System error, Resale alert (scripts/cutover/alert_rules.py).
- Tests: 9 resale tests; 368 pass.

## 2026-11-30 — Listings out of step with Eldorado; restock stuck on Ranked Ready

- Owner's report: Eldorado showed Ranked Ready PC Active (4), PlayStation Paused + Expired (1), Xbox Closed; the platform showed PC 5/5, Xbox Active 4/5 and an HTTP 400.
- Causes found:
  1. Offers were only read when "Read offers from marketplace" was pressed (last: 11/23), so state, quantity and expiry were old.
  2. On 11/28 Eldorado refused one Ranked Ready account (HTTP 400; it was in stock but also in the old system's extraction history). Restock put it back in the pool, picked it again every minute and crashed on the one-upload-row-per-account rule, so PC and Xbox (same pool) were never restocked again; Xbox sold out and Eldorado closed it. The logs filled up (20 MB per rotation).
- Fixes:
  - Offers are read every 5 minutes for every store (`listings.sync`, read-only; the audit only records reads that create/remove offers or fail). Expiry (`expireDate`) is kept in `listings.remote_expires_at` (migration a3d5f7b9c2e1) and the panel shows "Expired" or "Expires in N d/h" (under 3 days).
  - An account the marketplace refuses (HTTP 400) is quarantined with the reason and the next account is tried (max 50 per pass), instead of going back to sale.
  - Failed upload attempts no longer block a later upload of the same account: the unique rule is now one non-failed row per account (`uq_vault_uploads_item_live`, migration b4e6a8c0d2f3); I1 holds. An account that already has a live upload is quarantined, never sent twice.
  - Restock treats a closed offer like a paused one: closed with an empty vault (sold out) is restocked and turned back on (auto-resume); closed with accounts left is left alone.
- Tests: 4 new/updated restock tests; 371 pass.
- Follow-up the same day: after deploying, restock quarantined all 57 available Ranked Ready accounts: Eldorado refused every one (HTTP 400) because the platform sent no e-mail details. Ranked Ready accounts are "email:password" and the offer has the original e-mail; the old system sent the login/password as the e-mail details too. Fixes:
  - Restock sends an "email:password" account's login and password as its e-mail details when the listing includes e-mail details.
  - A refused account is set aside only once another account is accepted in the same pass; if two in a row are refused, nothing is set aside, the pass stops and one "System error" alert says the marketplace refuses every account.
  - The 57 accounts were put back on sale (scripts/cutover/unquarantine.py). 2 accounts quarantined by "an earlier upload could not be confirmed" were left for the owner to check.
  - Tests: 2 more; 373 pass.

## 2026-11-30 — Top-up 74d39dd7 got no automatic message

- What happened: the order (Credits PC, buyer FondGrip-YKFN) was read at 15:48 ART while Eldorado had not created its chat yet (`talkJsConversationId` empty). The order was saved without a chat, never filled in later (the upsert did not update it), and sending the instructions stopped at once with "The order has no chat conversation to send to" (treated as permanent). 30 of the last 52 Zephyr orders had no chat saved for the same reason (most were instant sales that need no message).
- Sent by hand first (owner's request): the chat was read from Eldorado, saved on the order and the order retried; the instructions went out at 15:59 ART and the order waits for the owner to do the top-up.
- Fix: every read of an order fills in its chat when Eldorado has it (never clears one); before sending, a missing chat is asked to Eldorado again, and if it still does not exist the step is retried later instead of stopping. The same applied to account deliveries and CONFIRM messages.
- Test added; 374 pass.

- 2026-12-01: added CLAUDE.md (project rules, layout, commands, deploy, store status, incident lessons).
- 2026-12-01: Eldorado retired GET api/v1/item-management/me/offers/me/search (HTTP 404 from ~10:02 ART). The offer schedule could not read live states, so the Credits top-ups were not turned on at 10:00. Item offers are now read from api/v1/item-management/me/offers (old path kept as a 404 fallback). A failed state read in the schedule now raises one system.error alert per failure streak. Tests: 376 pass.
- 2026-12-10: Offer schedule hold: a top-up listing can name Eldorado sellers (owner: ehks). At turn-on time, if one of them sells Rocket Pass on the same platform (public market: topOffer + remainingOffers), the offer stays paused, one offer.schedule_held alert is sent and the panel shows "Turn on anyway"; the market is re-read every 5 minutes and the offer turns on by itself when they stop. Already-active offers are left alone; an unreadable market also holds. Migration c5f7a9b1d3e4. Tests: 386 backend, 7 frontend.
- 2026-12-10: Deployed 61e865d. Credits PlayStation (34) and PC (35) hold their 12:00 turn-on while ehks sells; rule "Scheduled turn-on held (Zephyr)" -> Zephyr chat (scripts/cutover/schedule_hold_ehks.py). Fixed CLAUDE.md frontend commands (no lint script).
- 2026-12-10: Hold change (owner): once held, the offer stays paused until "Turn on anyway"; when the held sellers stop selling a second alert asks for confirmation (once per stop; again if they come back and stop again). If they are not selling at the turn-on time, it turns on as usual. Migration d6a8b0c2e4f5. Price Sniper Featured Seller check activated (service restarted on owner OK).

## 2026-12-18 21:30 UTC — Kawai cut-over: live on the platform

- Shadow comparison, 7 days (`compare-shadow --store kawai --hours 168`): 2 the same, 2 explained, no platform fault:
  - 62dfd1a1 (2 accounts): the buyer asked to cancel while the confirmation was pending; the old bot cancelled and refunded. The platform has the same rule (reply "cancel" → cancel + refund); shadow mode does not simulate replies. The comparison counts the old bot's "canceled & refunded" log entry as a 1-account delivery (known quirk of `old_side`).
  - 616935d4 (1 account): the buyer confirmed in 36 s and the old bot delivered before the platform first saw the order (16 s later), so the platform only recorded it.
- With the owner's explicit OK: `Eldorado-Kawai` stopped and set to Manual; final `migrate-legacy --sync-removed` (old DB `account_manager\accounts.sqlite3`: 6402 = 6402, 53 accounts taken out of sale, 58 in stock and in the old history left as before, counts reconcile); shadow mode off (`scripts/cutover/shadow_off_store.py kawai`, actor `claude:cutover-owner-ok`).
- After: orders.poll, deliveries.check_replies, chat_monitor.scan, listings.* and reports.daily run for Kawai without errors; no shadow.* decision recorded. The 2 orders shown as "unknown" (45845948, eaa3f495) are Completed on Eldorado: nothing to deliver.
- Jewelry stays in shadow.

## 2026-12-18 22:05 UTC — Jewelry cut-over: live on the platform (all three stores now on the platform)

- Shadow comparison, 7 days: deliveries 20 the same; 2 only in the old bot (373f8c29, 591b764d): the buyer confirmed within a minute and the old bot (orders every 20 s) delivered before the platform (every 60 s) first saw the order. Vault uploads are not comparable one to one while both systems read the same live vault (whoever fills it first); the real difference was the target: old bot `targetStock` 1, platform 5 on the three "Sky Blue Affluenter" offers. Owner chose to keep 5.
- With the owner's explicit OK: `Eldorado-Jewelry` stopped and set to Manual; final `migrate-legacy --sync-removed` (old DB `account_manager\accounts.sqlite3`: 72 = 72, 102 taken out of sale since the first import, 29 in stock and in the old manual-extraction history left available as for the other stores, counts reconcile); shadow mode off (`shadow_off_store.py jewelry`); no open order had a shadow fulfilment.
- After: orders.poll, deliveries.check_replies, chat_monitor.scan, listings.*, reports.daily and restock.run (vaults PC 9/5, PlayStation 5/5, Xbox 8/5) run without errors.
- 2026-12-19: Fix (Jewelry order a0f8ae65): when a buyer sent several replies between two chat reads ("comfirm", then "CONFIRM"), the handler stopped at the first unclear one (sent the clarification) and the later CONFIRM was marked read and skipped; the order went to needs_attention and the buyer opened a dispute. Now every new reply is read before deciding: a clear CONFIRM or CANCEL wins over unclear ones; CONFIRM and CANCEL together go to a person; several unclear replies still get one clarification. Also found: Jewelry and Kawai had no Discord rule for order.delivery_failed, so the "needs you" alert was not sent. Tests: 390 backend, 7 frontend.
- 2026-12-19: Alert rules created (owner request): "Delivery needs you" and "System error" for Kawai (-> Kawai chat) and Jewelry (-> Jewelry sales, the only Jewelry channel), scripts/cutover/alert_rules_kawai_jewelry.py. Owner decision: no typo tolerance in buyer replies; misspelled CONFIRM/CANCEL never delivers or cancels.
- 2026-12-26: Zephyr order 52c335e3 delivered at the owner's request (1 account, pool AFFLUENTER 43 drops; scripts/cutover/deliver_52c335e3.py). It had stopped because the owner wrote in the chat. Known gaps, not fixed yet: (1) after needs_attention, later exact CONFIRM/CANCEL replies are not read (Jewelry 439446cd, disputed); (2) "Retry" on such an order asks the buyer to CONFIRM again instead of delivering.
- 2026-12-28: Six fixes, approved by the owner. (1) Offer schedule: a hold (ehks selling) ends with the day; every turn-on time decides again from the live market (held on the 27th and never confirmed, the top-ups stayed off on the 28th). Stopping mid-day still asks for confirmation. (2) An order stopped by an unclear reply keeps being read for 48 h: only the exact word CONFIRM delivers and only CANCEL cancels; nothing happens if the owner wrote in the chat or the order is no longer paid (Jewelry 439446cd). (3) Orders: "Deliver now" (`POST /orders/{id}/deliver-now`) delivers without asking the buyer to CONFIRM again; still checks that the order is paid. (4) A successful offers read clears the old connection error text. (5) Orders already closed on the marketplace leave "Needs you", except credentials sent on a cancelled order, accounts whose send may have gone out, and resale purchases. (6) Finished runs of periodic tasks are deleted after 3 days (`jobs.prune`, hourly); all other jobs stay. Also: an order that stopped being paid (dispute) before sending goes to needs_attention instead of staying "Starting". Tests: 407 backend, 7 frontend.
- 2026-12-28 17:49 UTC: version 01c6b07 installed (backup `zephyr-20261228-2048.dump`). After: three stores connected without old error text, 8 closed orders left "Needs you", no job errors, first `jobs.prune` run deleted 200,000 rows (the rest goes in the next hourly runs). "Deliver now" and the late CONFIRM were not exercised with a real order.
- 2026-12-30: 100 accounts moved from Zephyr pool 28 to a new Jewelry pool (id 55, same name) at the owner's request; the pool feeds no offer yet. Zephyr keeps 37.
- 2026-12-30: Jewelry card 24 (listings 54, 55, 56) and listing 57 now use pool 55; 2 accounts loaded per vault (94 left), offers left closed/paused at the owner's request. `auto_resume` is OFF on the card so restock cannot turn them on: turn it back on once the owner activates the offers.
- 2027-01-01: Notification channels can also be WhatsApp through CallMeBot (`app/notifications/whatsapp.py`, migration a7e3c5d9b1f2). NOT installed on the server yet: the bot answers "This Bot is full" to new users, so the owner has no key. Meanwhile, rule "New Rocket Pass order (Zephyr)" (event order.paid, listings 33-35) posts to the Discord channel "Zephyr sales". At the owner's request the top-ups did not turn on at 12:00 that day; the 01:00-12:00 schedule was restored afterwards.
- 2027-01-01: At the owner's request: Rocket Pass offers turned on by hand at 13:35, and `auto_resume` back ON for the Jewelry card 24 (the owner had activated its offers).
