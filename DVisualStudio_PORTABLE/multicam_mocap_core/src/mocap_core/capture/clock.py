"""Reloj monotónico inyectable, compartido por todos los productores de un proceso."""
from __future__ import annotations

import time


class Clock:
    def now_ns(self) -> int:
        return time.perf_counter_ns()

    def sleep_until(self, t_ns: int) -> None:
        delay = (t_ns - self.now_ns()) / 1e9
        if delay > 0:
            time.sleep(delay)
