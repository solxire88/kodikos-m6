# UPS (NUT) notes

Goal (brief 4.4): a power cut must end in a clean shutdown and a clean restart, and the downtime must show as a data gap, not as sick cows.

| Step | What |
| --- | --- |
| 1 | Install `nut` on the host; configure the UPS driver in `/etc/nut/ups.conf` (USB HID UPS: `driver = usbhid-ups`). |
| 2 | `upsmon.conf`: `SHUTDOWNCMD "/sbin/shutdown -h +0"`, shut down at low battery. |
| 3 | BIOS: *power on after AC loss* = on. |
| 4 | `barn-stack.service` starts containers on boot; devices buffer and replay. |
| 5 | Host health publisher (Should) reports UPS state on `barn/{site}/health/edge-host/v1`; ingest writes the gap. |
| 6 | Drill: pull the plug during P3; check the "data gap" banner and that no cow alerts fire. |

Chrony + battery-backed RTC are required (brief 4.3): a power cut must not reset the clock.
