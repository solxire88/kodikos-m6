# Contracts: how they work and how to change them

`contracts/` is the only place modules meet. Rules for the files themselves (semver, additive-only, examples): [`contracts/README.md`](../../contracts/README.md).

## What counts as a contract

| Kind | File | Consumers check it with |
| --- | --- | --- |
| MQTT messages | `contracts/mqtt/schemas/*.v1.schema.json`, `topics.md` | `barn_contracts.validate`, contract tests |
| HTTP API | `contracts/http/openapi.yaml` | `barn_contracts.http_models`, `@barn/contracts` types, Prism mock |
| DB tables and views | `contracts/db/README.md`, `views.md` (structure in `modules/db/migrations`) | `modules/db` contract tests, role grants |
| Model adapter | `contracts/model-adapter/*` | `barn_contracts.model_adapter`, manifest validation |
| Agent tools | `contracts/agent-tools/tools.schema.json` | allowlist validation in `api`, `orchestrator`, `agents` |

## Contract change procedure

1. **Open an issue** labelled `contract-change`: what is needed, why, and which producer and consumer modules are affected.
2. **Change only `contracts/`** (plus regenerated `packages/` via `make codegen`, plus `modules/db/migrations` if a DB contract changes) in a **dedicated PR labelled `contract-change`**. No feature code in that PR.
   - Within `v1`: additive changes only (new optional field, new topic, new endpoint, new view column).
   - Breaking change: create a `v2` file (`*.v2.schema.json`, `/v2` topic, `*_v2` view). Both versions are supported until every consumer has migrated; producers dual-publish.
3. **Update** `contracts/CHANGELOG.md`, add valid and invalid examples, and update the `CONTRACTS.md` of every affected module.
4. **CI** runs `make contracts-check` (schemas, examples, OpenAPI, generated packages up to date). **CODEOWNERS** requires approval from the owners of every producer and consumer module.
5. **Only after merge** may module PRs use the new contract.

## Quick checklist for the contract PR

- [ ] Issue linked, label `contract-change`
- [ ] Only `contracts/`, `packages/` (generated) and, if needed, `modules/db/migrations` changed
- [ ] Additive within the major version, or a new `v2` file
- [ ] Valid + invalid examples added
- [ ] `make codegen` run and committed; `make contracts-check` green
- [ ] `contracts/CHANGELOG.md` and affected `CONTRACTS.md` files updated
- [ ] Owners of all producers and consumers approved
