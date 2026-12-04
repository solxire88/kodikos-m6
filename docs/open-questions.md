# Open questions

The ten questions from brief §8.3, the default this scaffold assumes, and an empty column for the real answer. Fill in **answer** when known and note which modules or ADRs it changes.

| # | Question | Default used | Affects | Answer |
| --- | --- | --- | --- | --- |
| 1 | **Housing and milking:** free-stall, tie-stall or pasture; is there a parlor? | Free-stall, about 60 cows | identity (tie-stall: stall position), vision scope | |
| 2 | **Tags today:** electronic tags already? Which type? | Visual tags only; buy passive UHF | `edge-devices` adapter, `reader.event.v1` `tag_type` | |
| 3 | **Reader positions:** feed fence visible to the camera? Single-file point for a gate reader? | Yes to feed fence; gate if a race exists | `ingest` binding rule, zone config | |
| 4 | **Camera and mount:** model, resolution, IR/low light, height, network and power | ONVIF PoE dome, 4–6 m height | `vision`, `infra/go2rtc` | |
| 5 | **Domain validation:** which vet or herd manager reviews rules and labels? | The pilot farm's vet; without one, thresholds stay unvalidated | `detection` rule config | |
| 6 | **Records:** what exists, form, documents and language; reliability of insemination and calving dates | Excel or notebooks, imported by CSV | `api` CSV import, `docs-worker` OCR languages | |
| 7 | **Alert delivery:** who sees the screen and when? | Tablet at the feed alley with an audible alarm | `web` (PWA, alarm) | |
| 8 | **Wearable:** device, budget per cow, number of cows | Simulated only until the pilot | `simulator`, `edge-devices`, `sensor.reading.v1` metrics | |
| 9 | **Hackathon judging:** demo impact or engineering depth? | Balanced; if impact wins, bring forward briefing and live view | `docs/plan/hackathon-48h.md` order | |
| 10 | **Budget and sourcing:** hardware budget in dinars and who imports | One mini PC, one camera, two readers, tags for 30 cows | `docs/plan/pilot.md` P1 | |

## Decisions the scaffold made where the brief was silent

| Decision | Default chosen | Where | Answer / override |
| --- | --- | --- | --- |
| Wearable heartbeat topic | Added `barn/{site}/device/{device_id}/status/v1` (`device.status.v1`) next to the reader status topic | `contracts/mqtt/topics.md` | |
| Who computes `cow_feature_1min` | `detection` (feature builder) writes it; hourly/daily rollups are TimescaleDB continuous aggregates over it | `contracts/db/README.md` | |
| Device status storage | New hypertable `device_status` (in addition to `system_health`) | `modules/db` migration 2 | |
| Record drafts from the Records agent | Stored as `agent_proposal` with `kind='record_draft'`, so there is one approval queue | `contracts/db`, `openapi.yaml` | |
| Structured alert mutes | New table `alert_suppression` (brief 4.2: mute as structured event with end date) | `modules/db` migration 1 | |
| Default UI language | Arabic (`ar`, RTL), switchable per user; `app_user.locale` default `ar` | `modules/web`, `modules/db` | |
| i18n library | FormatJS `react-intl` (ICU) | `modules/web` | |
| Bundled fonts | Noto Sans + Noto Sans Arabic via `@fontsource` | `modules/web` | |
| Mock API server | Prism (`@stoplight/prism-cli`) from `openapi.yaml` | `modules/web` | |
| Lockfiles | One `uv.lock` per Python module (no shared workspace lock, fewer merge conflicts); one pnpm workspace for `web` + `contracts-ts` | repo layout | |
| Dev DB credentials in Compose | Modules use the admin DB user in dev; per-role logins via `modules/infra/postgres/set-role-passwords.sh` | `docker-compose.yml` | |
| Agent tool contract shape | `tools.schema.json` validates a tool *call* (`agent`, `tool`, `params`) with per-agent `oneOf` allowlists; `x-tools` lists provider, endpoint and result schema | `contracts/agent-tools` | |
| Document size limit | 25 MB (brief's own assumption) | `openapi.yaml`, `cow_document` check | |
| Daily rollup timezone | `Africa/Algiers` buckets for `cow_feature_1d` | `modules/db` migration 2 | |
