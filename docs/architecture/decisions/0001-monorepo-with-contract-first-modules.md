# ADR 0001: Monorepo with contract-first modules

Status: accepted · Date: 2026-12-04 · Source: `docs/brief/00-brief.md`

## Context

4–6 students, each with an AI coding agent, must build 12 parts in parallel in 48 hours and hand modules over cleanly later. Uncoordinated agents drift: they edit each other's code and invent incompatible message shapes.

## Decision

One monorepo. Modules live in `modules/<name>/`, depend only on `contracts/`, `packages/*` and infrastructure, and never import each other. Contracts (JSON Schema, OpenAPI, DB contract, tool schema) are written first, generated into `packages/`, and changed only via a dedicated PR. `make check-imports` enforces the rule.

## Rejected alternative

Polyrepo per service: version pinning across repos is too much overhead for a student team, and contracts would live in yet another repo. A shared-code monolith: fast at first, but parallel agents would collide constantly.

## Consequences

Every module runs and tests standalone with fakes. Contract changes are slower on purpose. Generated code is committed so nobody needs the toolchain to start.
