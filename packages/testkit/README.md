# barn-testkit

Shared, hand-written test helpers. Any module may depend on it (dev dependency only). It holds **no business logic**.

| Helper | What |
| --- | --- |
| `barn_testkit.contracts` | `examples(schema, kind)`, `repo_root()`; load files from `contracts/examples` |
| `barn_testkit.herd` | `sample_herd(n, seed)`: deterministic cows, tags and record events (`source='sim'`) |
| `barn_testkit.notes` | sample notes and document metadata in English and Arabic |
| `barn_testkit.streams` | `observation_stream(...)`, `reader_stream(...)`: recorded-style message streams for replay |
| `barn_testkit.db` | `migrated_database(admin_url)`: throwaway Postgres DB with all `modules/db` migrations applied (extra `db`) |
| `barn_testkit.mqtt` | `FakeBroker` (in-memory pub/sub with MQTT wildcards) and `topic_matches` (extra `mqtt` only for the real client helper) |

`barn_testkit.db` reads the SQL in `modules/db/migrations/`: the database structure is a contract owned by `db`, so reading those files is allowed; importing code from a module is not.

```toml
[dependency-groups]
dev = ["barn-testkit"]

[tool.uv.sources]
barn-testkit = { path = "../../packages/testkit", editable = true }
```
