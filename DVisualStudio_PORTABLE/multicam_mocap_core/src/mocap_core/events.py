"""Eventos de trabajo: bus en proceso, suscripciones y serialización JSONL."""
from __future__ import annotations

import json
import logging
import queue
import threading

log = logging.getLogger("mocap_core")


def to_line(event: dict) -> str:
    return json.dumps(event, ensure_ascii=False, allow_nan=False)


class Subscription:
    """Con callback: entrega directa. Sin callback: iterable bloqueante hasta unsubscribe()."""

    def __init__(self, bus: "EventBus", callback=None, maxsize: int = 1000):
        self._bus, self._callback = bus, callback
        self._queue: queue.Queue = queue.Queue(maxsize)

    def _deliver(self, event: dict) -> None:
        if self._callback:
            try:
                self._callback(event)
            except Exception:  # un consumidor defectuoso no debe detener la captura
                log.exception("El suscriptor de eventos falló")
            return
        while True:
            try:
                self._queue.put_nowait(event)
                return
            except queue.Full:  # consumidor lento: se descarta lo más antiguo
                try:
                    self._queue.get_nowait()
                except queue.Empty:
                    pass

    def get(self, timeout: float | None = None) -> dict | None:
        return self._queue.get(timeout=timeout)

    def __iter__(self):
        while (event := self._queue.get()) is not None:
            yield event

    def unsubscribe(self) -> None:
        self._bus._remove(self)
        if not self._callback:
            self._deliver(None)


class EventBus:
    def __init__(self):
        self._subscribers: list[Subscription] = []
        self._lock = threading.Lock()

    def subscribe(self, callback=None) -> Subscription:
        sub = Subscription(self, callback)
        with self._lock:
            self._subscribers.append(sub)
        return sub

    def _remove(self, sub: Subscription) -> None:
        with self._lock:
            if sub in self._subscribers:
                self._subscribers.remove(sub)

    def publish(self, event: dict) -> None:
        with self._lock:
            subscribers = list(self._subscribers)
        for sub in subscribers:
            sub._deliver(event)
