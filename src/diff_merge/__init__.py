"""Line-level Myers diff and three-way text merge."""

from .merge3 import Conflict, MergeResult, merge
from .myers import Op, diff

__version__ = "0.1.0"

__all__ = ["Conflict", "MergeResult", "Op", "diff", "merge"]
