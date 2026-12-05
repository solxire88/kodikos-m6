# seed

Development seed data, applied with `make -C modules/db seed` after `migrate`. Simulated only (`source='sim'`).

| File | Content | Source |
| --- | --- | --- |
| `001_site_infra.sql` | site `site-dev`, camera `cam1`, readers, zones | hand-written |
| `002_models.sql` | mock model `cow-behav@0.0.0-mock` (live), signal bindings, schedule on `cam1` | generated from `contracts/examples/valid/model-manifest__mock.json` |
| `003_herd.sql` | 40 cows, groups, UHF tags, wearables `wear-<cow_id>` and assignments, calving/insemination records | generated from `barn_testkit.herd.sample_herd(40, seed=42)` |
| `004_users.sql` | admin user; `tools/seed.py` hashes `SEED_ADMIN_PASSWORD` in the API's scrypt format | hand-written, no secret in the file |
| `005_yolo_model.sql` | the YOLO11 cow detector and behaviour classifier as two registry entries, state `shadow`, no binding or schedule | hand-written |

Apply: `make -C modules/db seed` (runs `tools/seed.py`: all files in one transaction, idempotent).
Regenerate 002 and 003: `make -C modules/db gen-seed`. Never edit them by hand.
