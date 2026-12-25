"""Editor passes: pure functions (IR, context) -> IR with provenance (§7.5)."""

from .build import PHASE1_PASSES, build_short, empty_ir
from .context import PassContext, RecordMap

__all__ = ["PHASE1_PASSES", "PassContext", "RecordMap", "build_short", "empty_ir"]
