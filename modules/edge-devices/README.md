# edge-devices

![maturity](https://img.shields.io/badge/maturity-ready%20for%20integration-green)

> Maturity values: `skeleton` → `in progress` → `ready for integration` → `done`. Update this badge together with `docs/plan/BOARD.md`.

Real-device adapters for the pilot: UHF and LF RFID readers, a reader simulator over serial/TCP, heartbeat and last-will, and a wearable publisher stub.

| | |
| --- | --- |
| Brief | §3.3 (tag choice, reader adapter), §1 (wearable publishes straight to MQTT), §4.4 (reader dead), §7.2 P1 |
| Wave | 2 |
| Owns | `modules/edge-devices/` |
| Consumes | reader hardware over serial or TCP (simulated in tests) |
| Produces | `reader.event.v1`, `device.status.v1`, `sensor.reading.v1` (stub) |

Details: [`SPEC.md`](SPEC.md) · [`CONTRACTS.md`](CONTRACTS.md) · [`AGENTS.md`](AGENTS.md)

## Run standalone

```bash
make -C modules/edge-devices install    # uv sync
uv run barn-edge-devices demo --kind uhf                # reader simulator into a reader device, messages to stdout
uv run barn-edge-devices demo --kind fdxb --outage       # link drops mid-run, buffer replays
make test MODULE=edge-devices           # from the repo root
```

No other module needs to be running. See `SPEC.md` → *Standalone dev mode*.
