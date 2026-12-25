"""Optimization Studio — motor local, independiente de la interfaz."""
__version__ = "0.1.0"
SCHEMA = "1.0"

from .core import Project, inspect, plan, optimize, validate, export
from .errors import OptimizationError
