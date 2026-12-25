"""Claves de traducción ES/EN para mensajes, errores y controles. La interfaz decide cómo mostrarlos."""
from __future__ import annotations

from .errors import CoreError
from .generation.controls import CONTROLS

_MESSAGES = {
    "job.queued": ("En cola", "Queued"), "job.running": ("En curso", "Running"),
    "job.completed": ("Terminado", "Done"), "job.failed": ("Falló", "Failed"),
    "job.cancelled": ("Cancelado", "Cancelled"), "job.loading_backend": ("Cargando el motor humano", "Loading human engine"),
    "job.creating_human": ("Creando el cuerpo", "Creating the body"), "job.applying_shape": ("Aplicando la forma", "Applying shape"),
    "job.rigging": ("Creando el esqueleto", "Building the skeleton"), "job.fitting_clothes": ("Ajustando ropa", "Fitting clothes"),
    "job.reusing_geometry": ("Reutilizando cuerpo y ropa", "Reusing body and clothes"),
    "job.applying_materials": ("Piezas y materiales", "Parts and materials"), "job.measuring": ("Midiendo", "Measuring"),
    "job.saving": ("Guardando", "Saving"), "job.importing_model": ("Importando el personaje", "Importing character"),
    "job.analyzing_parts": ("Analizando piezas", "Analyzing parts"), "job.building_preview": ("Preparando la vista previa", "Preparing preview"),
    "job.rendering": ("Dibujando la imagen", "Rendering image"), "job.auditing": ("Midiendo el original", "Auditing original"),
    "job.preparing_copy": ("Preparando la copia", "Preparing copy"), "job.building_lods": ("Creando niveles de detalle", "Building LODs"),
    "job.optimizing_materials": ("Optimizando materiales", "Optimizing materials"), "job.exporting": ("Exportando", "Exporting"),
    "job.validating": ("Comprobando", "Validating"),
    "warning.asset_mask_rejected": ("No se aplicó una máscara de piel sospechosa", "A suspicious skin mask was not applied"),
    "warning.cloth_detached": ("Una prenda está separada del cuerpo", "A garment is detached from the body"),
    "warning.cloth_intersection": ("Una prenda atraviesa la piel", "A garment intersects the skin"),
    "warning.export": ("Aviso de exportación", "Export warning"),
    "warning.height_not_reached": ("No se alcanzó la estatura pedida", "Requested height not reached"),
    "warning.material_simplified": ("El material se simplificó", "Material was simplified"),
    "warning.scale": ("La escala parece incorrecta", "Scale looks wrong"),
}
_ERRORS = {
    "INVALID_INPUT": ("Dato no válido", "Invalid input"), "CONTROL_INVALID": ("Valor de control no válido", "Invalid control value"),
    "REVISION_CONFLICT": ("El proyecto cambió; vuelva a abrirlo", "Project changed; reopen it"),
    "PROJECT_NOT_FOUND": ("No se encontró el proyecto", "Project not found"), "PROJECT_EXISTS": ("La carpeta no está vacía", "Folder is not empty"),
    "PROJECT_CORRUPT": ("El proyecto está dañado", "Project is damaged"), "JOB_NOT_FOUND": ("Trabajo desconocido", "Unknown job"),
    "NOTHING_GENERATED": ("Primero genere el personaje", "Generate the character first"),
    "ASSET_LICENSE_UNKNOWN": ("Licencia desconocida o no admitida", "Unknown or disallowed license"),
    "ASSET_CORRUPT": ("Archivo dañado o no permitido", "Damaged or disallowed file"),
    "UNSUPPORTED_TOPOLOGY": ("Recurso hecho para otra malla", "Asset made for another mesh"),
    "MATERIAL_MAP_MISSING": ("Falta un mapa del material", "Material map missing"),
    "MATERIAL_UNSUPPORTED": ("Material no admitido aquí", "Material not supported here"),
    "UV_INCOMPATIBLE": ("La pieza no tiene UV compatibles", "Incompatible UVs"),
    "CONFIRMATION_REQUIRED": ("Se necesita confirmación", "Confirmation required"), "PART_NOT_FOUND": ("Pieza inexistente", "Part not found"),
    "PARTS_NOT_CLASSIFIED": ("Faltan piezas por clasificar", "Parts not classified"),
    "MODEL_NOT_PARAMETRIC": ("Este modelo no admite edición paramétrica", "Model is not parametric"),
    "EXPORT_EXISTS": ("El destino ya existe", "Destination already exists"), "DEPENDENCY_MISSING": ("Falta una dependencia", "Missing dependency"),
    "BACKEND_INCOMPATIBLE": ("Versión de motor incompatible", "Incompatible engine version"),
    "BACKEND_TIMEOUT": ("El motor tardó demasiado", "Engine timed out"), "GENERATION_FAILED": ("Falló la generación", "Generation failed"),
    "RIG_INCOMPLETE": ("Falta el esqueleto", "Skeleton missing"), "DISK_FULL": ("Disco lleno", "Disk full"),
    "FILE_ACCESS": ("Archivo bloqueado o sin permiso", "File locked or no permission"),
    "DOWNLOAD_FAILED": ("Falló la descarga", "Download failed"), "EXPORT_INVALID": ("La exportación no superó la comprobación", "Export failed validation"),
    "BUDGET_NOT_MET": ("No cumple el presupuesto", "Budget not met"), "CANCELLED": ("Cancelado", "Cancelled"),
    "PROJECT_BUSY": ("El proyecto está en uso", "Project is busy"), "INTERNAL_ERROR": ("Error interno", "Internal error"),
}


def translations(locale: str = "es") -> dict[str, str]:
    if locale not in ("es", "en"):
        raise CoreError("INVALID_INPUT", "Idiomas: es, en")
    i = 0 if locale == "es" else 1
    table = {k: v[i] for k, v in _MESSAGES.items()}
    table |= {f"error.{k}": v[i] for k, v in _ERRORS.items()}
    for cid, control in CONTROLS.items():
        table[f"control.{cid}"] = control["labels"].get(locale, control["labels"]["en"])
        table[f"control.{cid}.help"] = describe(control, locale)
    return table


def describe(control: dict, locale: str) -> str:
    """Explicación corta a partir del rango real del control."""
    low, high, default = control["min"], control["max"], control["default"]
    name = control["labels"].get(locale, control["labels"]["en"])
    if locale == "es":
        kind = "negativo reduce, positivo aumenta" if low < 0 else "de menor a mayor"
        return f"{name}: de {low:g} a {high:g} ({kind}); valor inicial {default:g}."
    kind = "negative decreases, positive increases" if low < 0 else "lowest to highest"
    return f"{name}: {low:g} to {high:g} ({kind}); default {default:g}."
