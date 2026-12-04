"""In-memory MQTT stand-in so modules can test publish/subscribe without a broker."""

from __future__ import annotations

import json
from collections import defaultdict
from collections.abc import Callable
from typing import Any

Handler = Callable[[str, dict[str, Any]], None]


def topic_matches(pattern: str, topic: str) -> bool:
    """MQTT wildcard match: '+' one level, '#' the rest."""
    p_parts, t_parts = pattern.split("/"), topic.split("/")
    for i, p in enumerate(p_parts):
        if p == "#":
            return True
        if i >= len(t_parts) or (p != "+" and p != t_parts[i]):
            return False
    return len(p_parts) == len(t_parts)


class FakeBroker:
    """Records every publish; delivers to matching subscribers synchronously."""

    def __init__(self) -> None:
        self.published: list[tuple[str, dict[str, Any], bool]] = []
        self.retained: dict[str, dict[str, Any]] = {}
        self._subs: dict[str, list[Handler]] = defaultdict(list)

    def subscribe(self, pattern: str, handler: Handler) -> None:
        self._subs[pattern].append(handler)
        for topic, payload in self.retained.items():
            if topic_matches(pattern, topic):
                handler(topic, payload)

    def publish(
        self, topic: str, payload: dict[str, Any] | str | bytes, retain: bool = False
    ) -> None:
        if isinstance(payload, (str, bytes)):
            payload = json.loads(payload)
        self.published.append((topic, payload, retain))
        if retain:
            self.retained[topic] = payload
        for pattern, handlers in self._subs.items():
            if topic_matches(pattern, topic):
                for h in handlers:
                    h(topic, payload)

    def messages(self, pattern: str = "#") -> list[dict[str, Any]]:
        return [p for t, p, _ in self.published if topic_matches(pattern, t)]
