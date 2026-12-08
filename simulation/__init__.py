"""Multi-agent model of building evacuation during a fire (Python + Mesa)."""
from .model import EvacuationModel
from .parameters import DEFAULT_PARAMETERS, PROFILES

__all__ = ["EvacuationModel", "DEFAULT_PARAMETERS", "PROFILES"]
