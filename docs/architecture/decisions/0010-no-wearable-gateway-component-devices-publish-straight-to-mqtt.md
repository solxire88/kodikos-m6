# ADR 0010: No wearable gateway component: devices publish straight to MQTT

Status: accepted · Date: 2026-12-04 · Source: `docs/brief/00-brief.md`

## Context

A wearable (temperature, activity, rumination) comes later and must be vendor-agnostic (brief §1).

## Decision

Wearables and other sensors publish `sensor.reading.v1` and `device.status.v1` directly to Mosquitto on `barn/{site}/device/{device_id}/...`. Ingest maps device to cow through `device_assignment`. The simulator publishes on the same topics in the MVP.

## Rejected alternative

A dedicated gateway service translating vendor protocols: another component to build, deploy and keep alive for a device we do not have yet.

## Consequences

If a vendor cannot speak MQTT, a small adapter lives in `edge-devices` and still publishes the same contract. Missing wearable data is no row, never zero.
