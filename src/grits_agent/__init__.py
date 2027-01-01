"""GRiTS Data Cubes client. Optional GIS and MCP modules load on demand."""

from .client import GRiTS
from .project import Project

__all__ = ["GRiTS", "Project"]
