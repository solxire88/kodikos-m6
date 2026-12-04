"""Publish through an unreliable link: keep what could not be sent, replay it in order.

While the broker is away, messages wait in a bounded queue (the oldest are dropped first and
counted). Retained messages are not queued: only the newest state matters, so the newest retained
message per topic is kept and sent first on reconnect. Everything is sent oldest first, so late
data keeps its event time order (ingest accepts late data by `ts`).
"""

from __future__ import annotations

from collections import OrderedDict, deque
from collections.abc import Callable
from typing import Any

Send = Callable[[str, dict[str, Any], bool], None]


class BufferedPublisher:
    def __init__(self, send: Send, max_items: int = 10_000) -> None:
        self._send = send
        self._queue: deque[tuple[str, dict[str, Any]]] = deque()
        self._retained: OrderedDict[str, dict[str, Any]] = OrderedDict()
        self.max_items = max_items
        self.dropped = 0
        self.connected = True

    @property
    def pending(self) -> int:
        return len(self._queue) + len(self._retained)

    def publish(self, topic: str, payload: dict[str, Any], retain: bool = False) -> None:
        if self.connected and not self._queue and not self._retained:
            try:
                self._send(topic, payload, retain)
                return
            except OSError:
                self.connected = False
        if retain:
            self._retained.pop(topic, None)
            self._retained[topic] = payload
            return
        if len(self._queue) >= self.max_items:
            self._queue.popleft()
            self.dropped += 1
        self._queue.append((topic, payload))

    def set_connected(self, connected: bool) -> int:
        """Call when the link changes. On reconnect, replays and returns the number sent."""
        self.connected = connected
        return self.replay() if connected else 0

    def replay(self) -> int:
        sent = 0
        try:
            while self._retained:
                topic = next(iter(self._retained))
                self._send(topic, self._retained[topic], True)
                del self._retained[topic]
                sent += 1
            while self._queue:
                topic, payload = self._queue[0]
                self._send(topic, payload, False)
                self._queue.popleft()
                sent += 1
        except OSError:
            self.connected = False
        return sent
