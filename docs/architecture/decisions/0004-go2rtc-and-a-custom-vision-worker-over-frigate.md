# ADR 0004: go2rtc and a custom vision worker over Frigate

Status: accepted · Date: 2026-12-04 · Source: `docs/brief/00-brief.md`

## Context

One camera feed must reach the vision worker, the clip recorder and the browser. Frigate is built around person/car/pet objects and its own event store.

## Decision

go2rtc relays the camera (one connection, fanned out; WebRTC/MSE live view). A custom Python vision worker owns frame grabbing, tracking and zones and calls models through the `CowModel` adapter. Clips are cut with ffmpeg stream copy from a ring buffer.

## Rejected alternative

Frigate as the whole pipeline: our per-cow schema would fight its event model. MediaMTX: equivalent relay but no built-in browser live view.

## Consequences

We own tracking and zone logic. A looped real video through go2rtc makes the demo partly real without a barn.
