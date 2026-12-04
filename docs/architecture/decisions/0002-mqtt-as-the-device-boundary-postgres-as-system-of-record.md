# ADR 0002: MQTT as the device boundary, Postgres as system of record

Status: accepted · Date: 2026-12-04 · Source: `docs/brief/00-brief.md`

## Context

Cameras (via the vision worker), RFID readers, wearables and the simulator must be interchangeable (brief §2, §3.2). Readers, ESP32 boards and wearables speak MQTT natively. Load is about 100 messages a minute.

## Decision

Every producer publishes versioned JSON to Mosquitto (QoS 1) on the topics in `contracts/mqtt/topics.md`. One ingest path writes to PostgreSQL, which is the only system of record. Live alerts go from Postgres `NOTIFY` to the API's SSE stream, not over MQTT.

## Rejected alternative

Kafka or Redis Streams: operational weight for this volume. Writing devices straight into the DB: couples devices to the schema and breaks the simulator swap story.

## Consequences

Simulated and real data are indistinguishable downstream (except `source`). Every consumer must be idempotent because MQTT redelivers. Swapping the simulator for devices is configuration.
