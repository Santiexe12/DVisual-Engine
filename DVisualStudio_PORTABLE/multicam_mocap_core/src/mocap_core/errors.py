"""Errores estructurados y códigos de salida de la CLI."""
from __future__ import annotations

EXIT_CODES = {"succeeded": 0, "failed": 1, "partial": 3, "canceled": 4, "blocked": 5}
EXIT_USAGE = 2
TERMINAL_STATES = frozenset(EXIT_CODES)


class MocapError(Exception):
    def __init__(self, code: str, message: str, *, stage: str = "core",
                 recoverable: bool = False, context: dict | None = None):
        super().__init__(f"{code}: {message}")
        self.code, self.message, self.stage = code, message, stage
        self.recoverable, self.context = recoverable, dict(context or {})

    def to_dict(self) -> dict:
        return {"code": self.code, "message": self.message, "stage": self.stage,
                "recoverable": self.recoverable, "context": self.context}
