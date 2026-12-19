"""Compilers: Edit IR -> output (§6.1). Phase 1: FFmpeg. Phase 2: Resolve."""

from .ffmpeg import RenderResult, compile_ffmpeg

__all__ = ["RenderResult", "compile_ffmpeg"]
