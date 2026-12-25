"""Errores con código estable, mensaje, sugerencia y detalle técnico opcional."""
from __future__ import annotations

EXIT_OK, EXIT_INPUT, EXIT_DEPENDENCY, EXIT_FAILED, EXIT_CANCELLED = 0, 2, 3, 4, 5
INPUT_CODES = {"INVALID_INPUT", "CONTROL_INVALID", "REVISION_CONFLICT", "PROJECT_NOT_FOUND", "PROJECT_EXISTS",
               "JOB_NOT_FOUND", "PROJECT_CORRUPT", "NOTHING_GENERATED",
               "ASSET_LICENSE_UNKNOWN", "ASSET_CORRUPT", "UNSUPPORTED_TOPOLOGY", "MATERIAL_MAP_MISSING",
               "MATERIAL_UNSUPPORTED", "UV_INCOMPATIBLE", "CONFIRMATION_REQUIRED", "PART_NOT_FOUND",
               "PARTS_NOT_CLASSIFIED", "MODEL_NOT_PARAMETRIC", "EXPORT_EXISTS"}  # el resto: EXIT_FAILED
DEPENDENCY_CODES = {"DEPENDENCY_MISSING", "BACKEND_INCOMPATIBLE"}


class CoreError(Exception):
    def __init__(self, code: str, message: str, suggestion: str = "", detail: str = ""):
        super().__init__(f"{code}: {message}")
        self.code, self.message, self.suggestion, self.detail = code, message, suggestion, detail

    def to_dict(self) -> dict:
        data = {"code": self.code, "message": self.message, "suggestion": self.suggestion}
        if self.detail:
            data["detail"] = self.detail[-4000:]
        return data

    @property
    def exit_code(self) -> int:
        if self.code in INPUT_CODES:
            return EXIT_INPUT
        if self.code in DEPENDENCY_CODES:
            return EXIT_DEPENDENCY
        return EXIT_CANCELLED if self.code == "CANCELLED" else EXIT_FAILED
