# contracts/

The **only** place modules meet. If two modules need to agree on something, it is written here. Change procedure: [`docs/contracts/README.md`](../docs/contracts/README.md).

| Folder | What | Format |
| --- | --- | --- |
| `mqtt/` | Device and service messages, topic table | JSON Schema 2020-12, Markdown |
| `http/` | The REST + SSE API used by `web` and `agents` | OpenAPI 3.1 |
| `db/` | Tables and views that more than one module reads or writes | Markdown (structure lives in `modules/db/migrations`) |
| `model-adapter/` | `CowModel` protocol and model manifest | Python Protocol, JSON Schema |
| `agent-tools/` | Agent tool names, params, returns and allowlists | JSON Schema 2020-12 |
| `examples/` | Valid and invalid examples per schema, used by `scripts/check_contracts.py` and contract tests | JSON |

## Rules

1. **Semver per file.** The version is in the file name (`*.v1.schema.json`) and, for OpenAPI and the manifest, in `info.version` / `$comment`.
2. **Additive-only within v1.** Allowed: new optional fields, new enum values only where the schema says the list is open, new topics, new endpoints. Not allowed: removing or renaming fields, making optional fields required, narrowing types or ranges.
3. **Breaking change ⇒ new `v2` file.** Both versions are supported until every consumer has migrated; producers dual-publish.
4. **Every schema has examples.** `examples/valid/<schema>__<case>.json` must pass and `examples/invalid/<schema>__<case>.json` must fail. `<schema>` is the file name without `.schema.json` (for example `cow.observation.v1`).
5. **Generated code is never hand-edited.** Run `make codegen`; the output in `packages/contracts-py` and `packages/contracts-ts` is committed.
6. **No baked English.** User-facing text is a message key plus parameters.
7. **Times are UTC ISO 8601 with `Z`.** Display conversion (Africa/Algiers) happens in the UI.

## Check

```bash
make contracts-check   # schemas valid, examples pass/fail as expected, OpenAPI valid, packages up to date
make codegen           # regenerate packages/contracts-py and packages/contracts-ts
```
