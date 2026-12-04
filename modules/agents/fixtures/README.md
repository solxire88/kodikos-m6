# fixtures

Committed test data for this module. Simulated only (`source: sim`), no real farm or personal data.

`scenarios/*.json`: tool results for one simulated alert, shaped like `tools.schema.json` results.

| Scenario | Used for |
| --- | --- |
| `lameness_4127` | full explanation with events, EN and AR notes, a vet report excerpt, and the briefing |
| `heat_4102_no_context` | no severity, no notes, no documents |
| `injection_4103` | the prompt-injection note from `barn_testkit.notes` |
