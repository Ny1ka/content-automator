# ADR 0038: Windows: what a port takes

- Status: proposed (2026-12-23). M7.4 of the master prompt. This is a spike: no Windows code ships yet.
- **Evidence:**
  - a static audit of every macOS tie in `ai-clipper/`;
  - the `windows` CI job, which runs the unit tests on `windows-latest` (not a gate). Its failing test ids
    come back as annotations.

## The engine's macOS ties, and a Windows answer for each

| Area | macOS today | Windows | Size |
| --- | --- | --- | --- |
| Data and folders | `~/Library/Application Support`, `~/Movies` | `%LOCALAPPDATA%\content-automator`, `%USERPROFILE%\Videos` | small |
| Engine daemon | JSON-RPC over WebSocket on 127.0.0.1, `daemon.json` mode 0600 | Same transport. The profile folder's ACL keeps the token private | none |
| Single instance | `fcntl.flock` | `msvcrt.locking` (done, 9065c15) | done |
| Start at login | launchd agent (`engine/agent.py`) | A per-user Task Scheduler logon task (`schtasks /create /sc onlogon`) with restart-on-failure | medium |
| Notifications | `osascript` | A WinRT toast through PowerShell, with the text passed as arguments, never in the script | small |
| Secrets | Keychain through `security -i` stdin (`media/keys.py`, `twitch/auth.py`) | Credential Manager through `CredWriteW`/`CredReadW` (ctypes, in-process, nothing on a command line) | small |
| Reveal and open | `open -R`, `open` | `explorer /select,`, `os.startfile` | small |
| Encoders | `h264_videotoolbox` and others, probed in `capabilities.json` | `h264_nvenc`, `h264_qsv`, `h264_amf`, with `libx264` as the fallback. The probe already picks from what FFmpeg has | small |
| Resolve paths | `/Applications/…`, `/Library/Application Support/Blackmagic Design/…` | `C:\Program Files\Blackmagic Design\DaVinci Resolve\fusionscript.dll`, `%PROGRAMDATA%\Blackmagic Design\DaVinci Resolve\Support\Developer\Scripting`, `…\Support\Workflow Integration Plugins` | small |
| Faces, OCR, shot classes | Apple Vision (Swift helper) | Not on Windows. The stage already skips cleanly without `swiftc`. Replacements would be ONNX models (a new model: ask Nyika) | large |
| Sound events | SoundAnalysis (Swift helper, ADR 0022) | Same. YAMNet through ONNX is the usual stand-in (a new model) | medium |
| Tier 1 AI | Apple Foundation Models | None. Windows uses Tier 2 or the grammar-only paths | n/a |
| Tier 2 AI | MLX Qwen (Apple only) | The same Qwen as GGUF through llama.cpp (`llama-cpp-python`, CPU or CUDA). It's a new runtime, but not a new model | medium |
| Speech | faster-whisper (CPU int8) | The same; CUDA when there's an NVIDIA GPU | none |
| Installer | `.pkg` with its own Python | An MSI or Inno Setup build with the same layout: Python from uv, the engine, `uv.exe`, `ffmpeg.exe` | medium |
| Menu-bar app | Tauri shell (ADR 0036) | The same Tauri app as a tray app. This is one more reason to pick Tauri over Swift | small once Tauri exists |

## What CI says

First full run (`windows-latest`, run 51505370017): **336 passed, 45 failed, 13 errors**, 28 deselected
(integration and Resolve). Python, uv, faster-whisper, PyAV, OTIO and Pillow all install from wheels.
Grouped by cause:

| Cause | Tests | Fix |
| --- | --- | --- |
| **Fonts:** Pillow can't open the caption and card font (macOS font paths), "cannot open resource" | about 30 (cards, inserts, callbacks, OTIO, Resolve compile, drift, patch) | Ship the font with the engine, or look it up per OS |
| **Test harness:** the network guard in `conftest` uses `socket.AF_UNIX` | 13 errors and 2 failures (every RPC test) | Guard for Windows. The daemon's own socket code needs no change |
| **POSIX path literals:** `"/tmp/…"`-style settings aren't absolute on Windows (`SettingsError`), and file references fail the reference check | 6 | Build test paths from `tmp_path`, and check references with `Path.is_absolute()` per OS |
| **Swift helper:** SoundAnalysis can't run ("not a valid Win32 application") | 3 | Expected. The stage skips. Tests mark it macOS-only |
| **Others:** `/dev/fd` in a test; launchd plist tests; one grounding check in the AI router (probably case or Unicode handling) | 4 | Each is small; the launchd tests become Task Scheduler tests |

So the engine's core logic runs on Windows already. Most of the work is the platform layer in the table
above, plus fonts.

## Decision

- **Order of work** (by size, cheapest first): paths and folders, notifications, secrets, reveal, encoders,
  Resolve paths, the logon task, the installer. That gives a Windows engine that indexes, builds in Resolve
  Studio and exports OTIO and XML.
- **What it lacks:** vision and sound events. Clip picking still works without them, as it does on a Mac
  without Xcode, at lower accuracy.
- **Tier 2 on Windows:** llama.cpp, after Nyika approves the runtime.
- **Not a gate yet:** the `windows` CI job stays non-blocking until the port starts. It then becomes a gate.
- **Nothing is verified on a real Windows machine.** The first check of the port is in
  `docs/HUMAN_TEST_PLAN.md`, for when there's one.
