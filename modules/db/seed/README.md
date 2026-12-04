# seed

Development seed data, applied with `make -C modules/db seed` after `migrate`. Simulated only (`source='sim'`).

| File | Content | Status |
| --- | --- | --- |
| `001_site_infra.sql` | site `site-dev`, camera `cam1`, readers, zones | done |
| `002_models.sql` | mock model `cow-behav@0.0.0-mock` in `model_registry`, schedule, signal bindings | TODO |
| `003_herd.sql` | 40-cow sim herd from `barnsim` export (or via `POST /imports/records`) | TODO |
| `004_users.sql` | admin user; password hash supplied from env, never committed | TODO |
