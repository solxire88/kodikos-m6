# barn-contracts (Python)

Generated from `contracts/` by `make codegen`. **Never edit `src/`.** Change the contract, then regenerate.

| Module | Content |
| --- | --- |
| `barn_contracts.mqtt.<schema>` | pydantic v2 models per MQTT message, e.g. `cow_observation_v1.CowObservationV1` |
| `barn_contracts.http_models` | pydantic models for OpenAPI `components.schemas` |
| `barn_contracts.model_manifest` | `ModelManifest` model |
| `barn_contracts.model_adapter` | `CowModel` Protocol, `Frame`, `Context`, `Detection` (copy of `contracts/model-adapter/cow_model.py`) |
| `barn_contracts.agent_tools` | params and result models for every agent tool |
| `barn_contracts.validate / errors` | JSON Schema validation against the shipped raw schemas |

Use from a module (`pyproject.toml`):

```toml
dependencies = ["barn-contracts"]

[tool.uv.sources]
barn-contracts = { path = "../../packages/contracts-py", editable = true }
```

```python
from barn_contracts import validate
from barn_contracts.mqtt.cow_observation_v1 import CowObservationV1

validate(msg)                          # raises jsonschema.ValidationError
obs = CowObservationV1.model_validate(msg)
```
