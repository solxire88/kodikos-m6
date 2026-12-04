# web — spec

Traces to `docs/brief/00-brief.md`: §2 (frontend), §3.6 (English and Arabic), §4.2 (cow page), §4.4 (what staff see), §5 (MVP list and demo script).

## Purpose

React PWA for staff: overview and attention list, cow page (record, notes, documents, signals, alerts), live view, system status and approval queue, in English and Arabic (RTL) from the first screen.

## Brief §5 features this module serves

| Tier   | Feature (brief §5)                                                                                                         |
| ------ | -------------------------------------------------------------------------------------------------------------------------- |
| Must   | Herd overview with a ranked **attention list** (top cows, severity, reason)                                                |
| Must   | Cow page: record summary, notes, documents, 7-day signals with personal baseline band, alert history, clips                |
| Must   | Alert evidence + event clip + acknowledge / false-alarm / vet-called buttons                                               |
| Must   | Live view with zone overlay and detections                                                                                 |
| Must   | System status page and data-gap banners (camera, reader, wearable, model, disk)                                            |
| Must   | Login, audit log and a bilingual interface (English and Arabic, right to left)                                             |
| Must   | Per-cow notes and document upload (PDF, photo) on one timeline with alerts                                                 |
| Must   | Agent alert explanations that cite the cow's events, notes and documents                                                   |
| Should | Agent layer: Supervisor, Herd Insights (briefing, alert explanation) and a Model Ops comparison report with approval queue |
| Should | Zone occupancy view of the barn                                                                                            |
| Should | Simulated wearable panel (temperature, rumination, activity)                                                               |
| Should | Tablet-friendly PWA                                                                                                        |

## Acceptance criteria

- [ ] Every string comes from an ICU message key with `en` and `ar` translations; no hard-coded UI text.
- [ ] Switching language flips `dir` on `<html>`; layouts use CSS logical properties; direction icons mirror.
- [ ] Cow numbers, tag IDs and time axes stay LTR inside RTL pages (bidi isolation).
- [ ] SIMULATED DATA banner is visible whenever `SystemStatus.simulated` is true.
- [ ] Runs fully against the mock server; fonts are bundled (no CDN).
- [ ] Screenshot tests in both directions for overview, cow page and status.

## Task checklist

Tiers follow brief §5: **Must** (MVP), **Should** (after Musts are stable), **Cut** (drop first under time pressure, in the brief's cut order).

- [x] (Must) App shell, routing, i18n (FormatJS/ICU) with `en` + `ar`, language switch saved per user, RTL
- [x] (Must) Bundled Arabic + Latin font (Noto Sans / Noto Sans Arabic via `@fontsource`)
- [x] (Must) API client typed from `@barn/contracts`; mock server from `openapi.yaml`
- [x] (Must) Login; overview with ranked attention list; SIMULATED banner; data-gap banners
- [ ] (Must) Cow page: record summary, timeline, notes (add from alert), documents upload, 7-day signals with baseline band, alert history, clips. Done: record summary, active tags, timeline, notes (add), documents (upload, download). Not yet: add note from an alert, signals, alert history, clips
- [x] (Must) Alert detail: evidence, clip, acknowledge / false alarm / vet called. Done: evidence against the cow's baseline band, record context, acknowledge, feedback (confirmed / false alarm / vet called), linked notes with add-from-alert, clip list. Not yet: clip playback (vision module)
- [ ] (Must) Live view (go2rtc) with zone overlay and detections; identity bound/unresolved. Done: camera list and status, live video (MSE over WebSocket, snapshot fallback), zone polygons with numbered legend, show/hide zones, right-to-left safe. Not yet: detections overlay and identity bound/unresolved (no HTTP endpoint or contract for them; needs a contract change proposal)
- [x] (Must) System status page (services, devices, battery, disk, open data gaps; stale shown as unknown; refreshes every 30 s and on live alerts)
- [ ] (Should) Approval queue (proposals), briefing view, alert explanation with citation chips. Done: approval queue (`#/approvals`: filter by status, action/model/evidence, approve or reject with a comment, 403/409 shown). Not yet: briefing view, citation chips
- [ ] (Should) Feeding, lying/activity and wearable charts (ECharts) shown only for available capabilities
- [x] (Should) PWA install + offline shell; tablet layout; audible alarm for urgent alerts. Done: manifest with icons, install button, service worker (offline shell only, never `/api/` or `/live/`), offline banner, tablet and touch-size CSS, alarm toggle with a beep for new urgent alerts
- [ ] (Cut) Trajectory and heat-map visualisations
- [ ] (Cut) Push / WhatsApp / SMS notifications

## Standalone dev mode

`pnpm --filter web mock` starts a Prism mock server from `contracts/http/openapi.yaml` on :4010; `pnpm --filter web dev` proxies `/api` to it. No backend needed.

## Definition of done

- Every Must task checked and every acceptance criterion met.
- `make test MODULE=web` and `make lint` green locally and in CI.
- Contract tests cover every contract listed in `CONTRACTS.md`.
- README maturity badge set to `ready for integration`.

## Handoff checklist

- [ ] `make test MODULE=web` and `make lint` green
- [ ] Contracts untouched, or changed only via the contract change procedure (`docs/contracts/README.md`)
- [ ] README (maturity badge) and this SPEC (task checklist) updated
- [ ] Fixtures committed under `fixtures/`
- [ ] `docs/plan/BOARD.md` row updated (status, branch/PR, date)
- [ ] Known gaps listed below

### Known gaps

- **Models and clips.** `#/models` lists the registered models (state, capabilities, signals) and shows a model's health counters and watchdog, read only, through `GET /orchestrator/models` and `.../health`. Alert pages play a clip with a `<video>` that loads `/api/v1/clips/{id}/content`, relying on the session cookie (the Bearer header cannot be set on a media element), so it needs the API and the page on the same origin. Both tested against a fake API; not run against the real services together. Health counters are shown as the orchestrator names them (technical names, not translated). The model page does not show comparisons or let anyone change a model: that is a proposal in the approval queue.
- Hardening and PWA done: error boundary, request timeout (20 s, uploads 120 s), 401 signs the user out, service worker, alarm, translation tests (key parity, ICU placeholders, Arabic plurals, no English left in Arabic). Not verified in a real browser: service worker offline behaviour, install prompt, alarm sound, tablet layout. The Arabic text is not reviewed by a native speaker.
- The alarm needs one click to enable (browser autoplay rules) and only sounds while the app is open: there are no push notifications.
- Phase 1 done: login, overview (counts, attention list), cow page (record, tags, timeline, notes, documents), SIMULATED and data-gap banners.
- Phase 2 done: alert page with evidence and actions, system status page, data-health banner, live updates from `GET /alerts/stream` (attention list, open alert and status refresh on change). Not yet: live view, signals charts, approval queue, PWA offline shell, clip playback.
- Phase 3 (live view) done: `#/live` and `#/live/<cam_id>`. Not yet: detections and identity on the video (needs a contract: no endpoint serves detections), signals charts, approval queue, PWA offline shell, clip playback.
- Live video uses MSE over the go2rtc WebSocket (`/live/api/ws`), not WebRTC: WebRTC needs UDP 8555 published and ICE candidates configured, which compose does not do (infra gap). Where MSE is missing or fails, the page shows `/live/api/frame.jpeg` refreshed every second and retries the stream with backoff (2 s to 30 s). Verified in a real browser against a real go2rtc with a synthetic H.264 stream.
- go2rtc refuses a WebSocket whose `Origin` differs from its `Host`. Behind Caddy both are the same site; the Vite dev proxy rewrites `Origin` to the target (see `vite.config.ts`, env `GO2RTC_PROXY`).
- Infra gaps found: Caddy's `/live/*` has no authentication, so anyone who can reach the edge can watch the cameras. The API on main has no `/config/cameras` or `/config/zones` routes yet (the Prism mock serves them), so the live page shows an error against the real API until they exist.
- Camera status on the live page is read once; it does not refresh on its own.
- Phase 3 (approval queue) done. The page lists `GET /proposals?status=` and decides with `POST /proposals/{id}/approve|reject`. The API on main has no `/proposals` routes yet (Prism serves them), and the buttons are shown to every signed-in user: the API must answer 403 for those not allowed, and the page shows that. Record drafts show summary and evidence only, because their payload shape is not in the contract.
- Live alerts are read with `fetch` (not `EventSource`) so the Bearer header goes along; reconnects with backoff (2 s to 60 s) and resumes with `Last-Event-ID`. Against the Prism mock the stream has no real events.
- Overview and status need the api phase-2 routes (`/herd/*`, `/alerts/*`, `/system/*`) when pointed at the real API.
- Routing is hash based (`#/`, `#/cows/<id>`): no router dependency and no server rewrite rules.
- The session token is kept in `sessionStorage` and sent as a Bearer header, because the Prism mock does not use the API's HttpOnly cookie. Once the UI only talks to the real API, the cookie alone is safer (an XSS cannot read it).
- Message keys the UI does not know yet (new alert types) fall back to a generic label per kind, never to raw English.
- No screenshot tests yet; behaviour tests in `src/App.test.tsx` use a fake `fetch` with simulated data.
- On a drive without symlink support (some Windows setups), `pnpm install` cannot link `@barn/contracts`; install with `--config.node-linker=hoisted` and copy `packages/contracts-ts` to `modules/web/node_modules/@barn/contracts`.
