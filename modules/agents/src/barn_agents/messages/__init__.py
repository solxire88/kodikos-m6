"""Bilingual templates for agent output, keyed by message key (brief 3.6).

Templates use `{name}` placeholders. A parameter may itself be a `{"key", "params"}` message,
which is rendered first, so alert types, severities and signals stay translatable.
Numbers are inserted as written by the tool, with Western digits in both languages.
"""

from __future__ import annotations

import json
import re
from functools import cache
from importlib import resources
from typing import Any

LOCALES = ("en", "ar")
_PLACEHOLDER = re.compile(r"\{(\w+)\}")


@cache
def catalog(locale: str) -> dict[str, str]:
    path = resources.files(__package__).joinpath(f"{locale}.json")
    return json.loads(path.read_text("utf-8"))


def message(key: str, **params: Any) -> dict[str, Any]:
    """A message as stored in agent output: key plus parameters, never rendered text."""
    return {"key": key, "params": params}


def render(msg: dict[str, Any], locale: str) -> str:
    """Render a message in `locale`. An unknown key renders as the key itself."""
    template = catalog(locale).get(msg["key"])
    if template is None:
        return msg["key"]
    params = msg.get("params") or {}

    def value(match: re.Match[str]) -> str:
        name = match.group(1)
        if name not in params:
            return match.group(0)
        v = params[name]
        if isinstance(v, dict) and "key" in v:
            return render(v, locale)
        return str(v)

    return _PLACEHOLDER.sub(value, template)
