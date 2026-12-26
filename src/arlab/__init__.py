"""Agent Reliability Lab.

Measure how reliable an LLM agent is across repeated trials, classify how its
runs fail, and predict failure early enough to hand the task to a human.
"""

from arlab.records import SCHEMA_VERSION

__version__ = "0.1.0"
__all__ = ["SCHEMA_VERSION", "__version__"]
