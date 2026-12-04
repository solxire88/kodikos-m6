"""Settings from the environment and the versioned rules file (rules/rules.v0.yaml)."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

MODULE_ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class Settings:
    site_id: str = "site-dev"
    database_url: str = ""
    rules_file: Path = MODULE_ROOT / "rules" / "rules.v0.yaml"
    coverage_min: float = 0.6  # a window below this share of observed time is ignored
    daily_budget: int | None = None  # None: use the rules file
    interval_s: float = 60.0  # live: how often to run
    mqtt_host: str = ""
    mqtt_port: int = 1883
    mqtt_username: str | None = None
    mqtt_password: str | None = None
    # LightGBM label predictions. "shadow" predicts and logs, never touches an alert; "off" skips.
    ml_mode: str = "shadow"
    ml_model_dir: Path | None = None  # None: the model shipped in ml/model
    ml_shadow_log: Path | None = None  # sick predictions, one JSON per line; None: not written

    @classmethod
    def from_env(cls) -> Settings:
        env = os.environ.get
        rules = Path(env("RULES_FILE") or "rules/rules.v0.yaml")
        if not rules.is_absolute() and not rules.exists():
            rules = MODULE_ROOT / rules
        budget = env("ALERT_DAILY_BUDGET")
        return cls(
            site_id=env("SITE_ID", "site-dev"),
            database_url=env("DATABASE_URL", ""),
            rules_file=rules,
            coverage_min=float(env("COVERAGE_MIN", "0.6")),
            daily_budget=int(budget) if budget else None,
            interval_s=float(env("RUN_INTERVAL_S", "60")),
            mqtt_host=env("MQTT_HOST", ""),
            mqtt_port=int(env("MQTT_PORT", "1883")),
            mqtt_username=env("MQTT_USERNAME") or None,
            mqtt_password=env("MQTT_PASSWORD") or None,
            ml_mode=_ml_mode(env("ML_MODE", "shadow")),
            ml_model_dir=Path(env("ML_MODEL_DIR")) if env("ML_MODEL_DIR") else None,
            ml_shadow_log=Path(env("ML_SHADOW_LOG")) if env("ML_SHADOW_LOG") else None,
        )


def _ml_mode(value: str) -> str:
    if value not in ("off", "shadow"):
        raise ValueError("ML_MODE must be 'off' or 'shadow' (ML never opens alerts in v0)")
    return value


def load_rules(path: Path) -> dict[str, Any]:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    for key in ("version", "window_h", "baseline", "herd", "signals", "rules", "lifecycle"):
        if key not in data:
            raise ValueError(f"{path}: missing '{key}'")
    for rule in data["rules"].values():
        rule.setdefault("sustain", data.get("sustain", {}))
    if 24 % int(data["window_h"]):
        raise ValueError("window_h must divide 24")
    for name, rule in data["rules"].items():
        for spec in [*rule.get("must", []), *rule.get("any_of", {}).get("signals", [])]:
            if spec["signal"] not in data["signals"]:
                raise ValueError(f"rule {name}: unknown signal {spec['signal']}")
            if spec["dir"] not in ("up", "down"):
                raise ValueError(f"rule {name}: dir must be up or down")
    return data
