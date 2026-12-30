"""`ca`: command-line client. Talks to the daemon when it runs, otherwise runs the engine in-process.

ca daemon start|stop|status
ca agent install|uninstall|status
ca export otio --job J --deliverable D [--version N] [--out PATH] [--copy-media]
ca index <vod> [--transcript PATH] [--local] [--no-wait]
ca jobs [--all] | ca jobs cancel <id>
ca find <vod|hash> [-k 15] [--query TEXT] [--json]
ca build <vod|hash> ...   (see `ca build -h`)
"""

from __future__ import annotations

import argparse
import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from index.paths import data_root

from .api import Engine, index_params, run_index
from .client import DaemonClient
from .daemon import read_daemon_file


def _print(obj: Any, as_json: bool) -> None:
    if as_json:
        print(json.dumps(obj, indent=2, default=str))


def _fmt_s(s: float) -> str:
    return f"{int(s // 3600)}:{int(s // 60 % 60):02d}:{s % 60:05.2f}"


# ------------------------------------------------------------------ daemon


def cmd_daemon(a: argparse.Namespace, root: Path) -> int:
    info = read_daemon_file(root)
    if a.action == "status":
        print(json.dumps(info and {k: v for k, v in info.items() if k != "token"}) if info else "not running")
        return 0 if info else 1
    if a.action == "stop":
        if not info:
            print("not running")
            return 0
        os.kill(int(info["pid"]), signal.SIGTERM)
        for _ in range(50):
            if read_daemon_file(root) is None:
                print("stopped")
                return 0
            time.sleep(0.1)
        print("daemon did not stop in 5 s", file=sys.stderr)
        return 1
    if info:
        print(f"already running (pid {info['pid']}, port {info['port']})")
        return 0
    from . import agent

    if agent.loaded() and agent.kickstart():  # the login agent owns the engine: start it there
        for _ in range(100):
            info = read_daemon_file(root)
            if info:
                print(f"started by the login agent (pid {info['pid']}, port {info['port']})")
                return 0
            time.sleep(0.1)
    logs = Path.home() / "Library" / "Logs" / "content-automator"
    logs.mkdir(parents=True, exist_ok=True)
    with open(logs / "daemon.log", "a") as log:
        subprocess.Popen(
            [sys.executable, "-m", "engine.daemon"],
            cwd=Path(__file__).resolve().parent.parent,
            stdout=log,
            stderr=log,
            start_new_session=True,
            env={**os.environ, "CA_DATA_DIR": str(root)},
        )
    for _ in range(100):
        info = read_daemon_file(root)
        if info:
            print(f"started (pid {info['pid']}, port {info['port']})")
            return 0
        time.sleep(0.1)
    print(f"daemon failed to start; see {logs / 'daemon.log'}", file=sys.stderr)
    return 1


# ------------------------------------------------------------------ index


def cmd_index(a: argparse.Namespace, root: Path) -> int:
    client = None if a.local else DaemonClient.from_root(root)
    if client is None:
        t0 = time.time()
        params = index_params(a.vod, transcript=a.transcript, twitch_vod=a.twitch, chat_path=a.chat)

        def progress(stage: str, frac: float, eta: float | None) -> None:
            print(f"\r{time.time() - t0:7.1f}s  {frac * 100:5.1f}%  {stage:<20}", end="", flush=True)

        result = run_index(params, progress, root=root / "index")
        print()
        print(json.dumps(result, indent=2))
        return 0
    with client:
        req = {"vod": str(Path(a.vod).resolve()), "transcript": a.transcript, "twitch_vod": a.twitch}
        req["chat_path"] = str(Path(a.chat).resolve()) if a.chat else None
        job = client.call("index.submit", req)
        print(f"submitted {job['id']}")
        if a.no_wait:
            return 0
        return _watch(client, str(job["id"]))


def _watch(client: DaemonClient, job_id: str) -> int:
    job = client.call("jobs.get", {"id": job_id})
    while job["state"] in ("queued", "running"):
        for ev in client.events(timeout=None):
            if ev["job_id"] != job_id:
                continue
            if ev["type"] == "progress":
                d = ev["data"]
                print(f"\r{d['progress'] * 100:5.1f}%  {d['stage']:<24}", end="", flush=True)
            if ev["type"] in ("done", "failed", "cancelled"):
                break
        job = client.call("jobs.get", {"id": job_id})
    print()
    print(json.dumps({k: job[k] for k in ("id", "state", "error", "result")}, indent=2, default=str))
    return 0 if job["state"] == "done" else 1


# ------------------------------------------------------------------ jobs


def cmd_jobs(a: argparse.Namespace, root: Path) -> int:
    engine = Engine(root)
    if a.action == "cancel":
        job = engine.queue.cancel(a.id)
        print(f"{job.id} {job.state}{' (cancel requested)' if job.cancel_requested else ''}")
        return 0
    states = None if a.all else [s for s in ("queued", "running")]
    from .jobs import JobState

    jobs = engine.queue.list(states=[JobState(s) for s in states] if states else None, limit=a.limit)
    if not jobs:
        print("no jobs" if a.all else "no active jobs (use --all for history)")
    for j in jobs:
        when = time.strftime("%m-%d %H:%M", time.localtime(j.created_at))
        target = Path(str(j.params.get("vod", ""))).name
        print(f"{j.id}  {when}  {j.kind:<6} {j.state:<9} {j.progress * 100:5.1f}%  {j.stage or '':<22} {target}")
        if j.error:
            print(f"    error: {j.error}")
    return 0


# ------------------------------------------------------------------ find


def cmd_find(a: argparse.Namespace, root: Path) -> int:
    engine = Engine(root)
    res = engine.find(a.vod, k=a.k, query=a.query)
    if a.json:
        _print(res, True)
        return 0
    if a.query:
        for h in res["hits"]:
            print(f"{_fmt_s(h['t'])}  {h['text']}")
        return 0
    for c in res["candidates"]:
        sig = " ".join(f"{k}={v:g}" for k, v in c["signals"].items() if v)
        span = f"{_fmt_s(c['start'])}-{_fmt_s(c['end'])} ({c['end'] - c['start']:.0f}s)"
        print(f"#{c['rank']:>2} {span} score={c['score']:.1f}")
        print(f"     {sig}  cues={','.join(c['cues']) or '-'}")
        print(f"     {c['snippet'][:160]}")
    return 0


def cmd_detect(a: argparse.Namespace, root: Path) -> int:
    """Detect Clips: Tier 0 candidates labeled by the model tiers Settings allows."""
    client = None if a.local else DaemonClient.from_root(root)
    if client is not None:
        with client:
            job = client.call(
                "clips.detect", {"vod": str(Path(a.vod).resolve()) if Path(a.vod).exists() else a.vod, "k": a.k}
            )
            print(f"submitted {job['id']}")
            if a.no_wait:
                return 0
            return _watch(client, str(job["id"]))
    from ai.router import Router

    from .detect import detect_clips, save_new
    from .settings import ai_config

    engine = Engine(root)
    res = detect_clips(engine.view(a.vod), k=a.k, router=Router(ai_config(root)), progress=lambda s, f: None)
    save_new(engine.index_dir(a.vod), res)
    print(f"{len(res['clips'])} clips in {res['seconds']}s from {', '.join(res['sources'])}; tiers {res['tiers']}")
    for c in res["clips"]:
        why = ", ".join(x["label"] for x in c["signals"])
        print(f"  {c['score']:.2f} {_fmt_s(c['start'])}-{_fmt_s(c['end'])} {c['type']:<13} {c['title']}  [{why}]")
    return 0


# ------------------------------------------------------------------ build


def _renders_folder(root: Path) -> Path:
    from .settings import Settings

    return Settings(root).folder("renders")


def cmd_segments(a: argparse.Namespace, root: Path) -> int:
    from .segments import list_segments

    text = a.text or ""
    if a.source == "timestamps" and a.file:
        text = Path(a.file).read_text()
    segs = list_segments(Engine(root).view(a.vod), a.source, text)
    if a.json:
        print(json.dumps(segs, indent=2))
        return 0
    for sg in segs:
        dur = (sg["end"] - sg["start"]) / 60
        print(f"  {_fmt_s(sg['start'])}-{_fmt_s(sg['end'])} {dur:5.1f} min  {sg['activity'] or '-':<13} {sg['title']}")
    return 0


def cmd_build(a: argparse.Namespace, root: Path) -> int:
    from .build import build
    from .media_api import make_finder
    from .settings import Settings

    engine = Engine(root)
    window = None
    if a.window:
        s, e = (float(x) for x in a.window.split("-", 1))
        window = (s, e)
    results = build(
        engine.view(a.vod),
        presets=a.preset or ["shorts_9x16"],
        window=window,
        candidate=a.candidate,
        use_ai=a.ai,
        edits_root=root / "edits",
        renders_root=Path(a.out) if a.out else _renders_folder(root),
        job=a.job,
        render=not a.no_render,
        resolve=a.resolve,
        resolve_project=a.resolve_project,
        render_with=a.render_with,
        label={"title": a.title} if a.title else None,
        kind=a.kind,
        library=Path(a.library) if a.library else Settings(root).folder("library"),
        styles_dir=Settings(root).folder("styles"),
        check=not a.no_check,
        media=lambda: make_finder(Settings(root), root),
    )
    for r in results:
        print(
            json.dumps(
                {
                    "deliverable": r.deliverable,
                    "ir": str(r.ir_path),
                    "video": str(r.video),
                    "window": r.window,
                    **r.summary,
                },
                indent=2,
                default=str,
            )
        )
    return 0


# ------------------------------------------------------------------ ai


def cmd_ai(a: argparse.Namespace, root: Path) -> int:
    from ai import models
    from ai.backends import tier2_python
    from ai.router import Router

    from .panel_api import can_install_tier2
    from .settings import ai_config

    if a.action == "status":
        print(json.dumps(Router(ai_config(root)).status(), indent=2))
        return 0
    py = tier2_python()
    try:
        can_install_tier2()
    except ValueError as e:
        print(e)
        return 1
    if not a.yes:
        m = models.OFFERED
        print(f"Installs the optional Tier 2 component: {m.name} and what runs it ({m.size_gb} GB,")
        print(f"Apache-2.0) into {py.parent.parent.parent}. Re-run with --yes to download.")
        return 1
    venv = py.parent.parent
    subprocess.run(["uv", "venv", "-q", "-p", "3.13", str(venv)], check=True)
    subprocess.run(["uv", "pip", "install", "-q", "-p", str(py), models.RUNTIME, "pydantic", "pillow"], check=True)
    code = f"from mlx_vlm import load; load({models.OFFERED.id!r}); print('model ready')"
    subprocess.run([str(py), "-I", "-c", code], check=True)
    return 0


# ------------------------------------------------------------------ caps


def cmd_presets(a: argparse.Namespace, root: Path) -> int:
    """Preset management (M4.1). Every action prints JSON; errors print in words and exit 1."""
    from styles.store import PresetError, PresetStore

    from .settings import Settings

    store = PresetStore(Path(a.dir).expanduser() if a.dir else Settings(root).folder("styles"))
    try:
        if a.action == "list":
            out: Any = store.list()
            if not a.json:
                for p in out:
                    tag = "built in" if p["builtin"] else f"{p['refs']} refs"
                    print(f"{p['slug']:<24} {p['aspect']:<5} {tag:<9} {p['name']}")
                return 0
        elif a.action == "show":
            out = store.get(_need(a.slug, "show needs a preset id"))
        elif a.action == "new":
            out = store.create(_need(a.name, "new needs --name"), a.base or "shorts_9x16")
        elif a.action == "duplicate":
            out = store.duplicate(_need(a.slug, "duplicate needs a preset id"), a.name)
        elif a.action == "rename":
            out = store.rename(_need(a.slug, "rename needs a preset id"), _need(a.name, "rename needs --name"))
        elif a.action == "set":
            patch: dict[str, Any] = {}
            values: list[str] = list(a.value or [])
            for kv in values:
                key, _, raw = kv.partition("=")
                if not _:
                    raise PresetError(f"--value takes path=value, like zoom.scale=1.15 (got {kv!r})")
                try:
                    val: Any = json.loads(raw)
                except json.JSONDecodeError:
                    val = raw
                node: dict[str, Any] = patch
                *parents, leaf = key.split(".")
                for k in parents:
                    node = node.setdefault(k, {})
                node[leaf] = val
            out = store.update(_need(a.slug, "set needs a preset id"), patch)
        elif a.action == "delete":
            out = store.delete(_need(a.slug, "delete needs a preset id"))
        elif a.action == "add-ref":
            out = store.add_ref(_need(a.slug, "add-ref needs a preset id"), _need(a.ref, "add-ref needs --ref"))
        elif a.action == "remove-ref":
            ref = _need(a.ref, "remove-ref needs --ref")
            out = store.remove_ref(_need(a.slug, "remove-ref needs a preset id"), ref)
        elif a.action == "export":
            out = {"path": str(store.export(_need(a.slug, "export needs a preset id"), Path(a.out or ".").resolve()))}
        else:  # import
            out = store.import_zip(Path(_need(a.slug, "import needs the .zip path")))
    except PresetError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    print(json.dumps(out, indent=2))
    return 0


def cmd_learn(a: argparse.Namespace, root: Path) -> int:
    """Learn Style (M4.4): measure a preset's references and update it, its style notes and report."""
    from ai.router import Router
    from styles.learn import learn
    from styles.store import PresetError, PresetStore

    from .settings import Settings, ai_config

    store = PresetStore(Path(a.dir).expanduser() if a.dir else Settings(root).folder("styles"))
    work = Path(a.work).expanduser() if a.work else root / "references"

    def report(stage: str, f: float) -> None:
        if not a.json:
            print(f"  {stage} {f:.0%}", file=sys.stderr)

    try:
        out = learn(store, a.slug, work, progress=report, router=None if a.no_ai else Router(ai_config(root)))
    except (PresetError, ValueError, FileNotFoundError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    if a.json:
        print(json.dumps(out, indent=2, default=str))
        return 0
    print(f"{a.slug}: learned from {out['measured']} of {out['of']} references in {out['seconds']} s")
    print(f"  always the same: {', '.join(out['signature']) or '(needs 2+ references)'}")
    print(f"  notes: {store.folder(a.slug) / 'style.md'}")
    print(f"  report: {store.folder(a.slug) / 'report.html'}")
    return 0


def cmd_check(a: argparse.Namespace, root: Path) -> int:
    """Style check (M4.5) of a rendered edit against a preset's references, without rebuilding."""
    from edit_ir import EditIR
    from styles.check import check_output, learning_for
    from styles.pack import load_pack

    from .settings import Settings

    video = Path(a.video).expanduser()
    if not video.is_file():
        print(f"error: no such file: {video}", file=sys.stderr)
        return 1
    try:
        pack, folder = load_pack(a.preset, Settings(root).folder("styles"))
    except FileNotFoundError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    ir = EditIR.model_validate_json(Path(a.ir).read_text()) if a.ir else None
    out = check_output(video, ir, pack, learning_for(folder), root / "renders" / ".checks")
    if a.json:
        print(json.dumps(out, indent=2, default=str))
        return 0
    against = "references" if learning_for(folder) else "the preset's own values"
    print(f"{video.name}: style {out['score']} against {against}")
    for m in out["metrics"]:
        if m["status"] == "na":
            continue
        word = {"in": "in range", "low": "LOW", "high": "HIGH"}[m["status"]]
        print(f"  {m['label']}: {m['value']:g}{m['unit']} ({m['lo']:g}–{m['hi']:g}) {word}")
    for q in out["qc"]:
        print(f"  {'problem' if q['severity'] == 'fail' else 'check'}: {q['message']}")
    return 0


def cmd_measure(a: argparse.Namespace, root: Path) -> int:
    """Measure reference videos (M4.2): what each shows, and the preset values the set of them implies."""
    from styles.measure.measure import aggregate, measure_reference, style_patch

    work = Path(a.work).expanduser() if a.work else root / "references"
    ms: list[dict[str, Any]] = []
    for v in a.videos:
        video = Path(v).expanduser()
        if not video.is_file():
            print(f"error: no such file: {video}", file=sys.stderr)
            return 1

        def report(stage: str, f: float, name: str = video.name) -> None:
            if not a.json:
                print(f"  {name}: {stage} {f:.0%}", file=sys.stderr)

        ms.append(measure_reference(video, work, progress=report))
    agg = aggregate(ms)
    patch = style_patch(agg, int(ms[0]["layout"]["height"]))
    if a.json:
        print(json.dumps({"measurements": ms, "aggregate": agg, "patch": patch}, indent=2, default=str))
        return 0
    for v, m in zip(a.videos, ms, strict=True):
        z, c, p = m["zoom"], m["captions"], m["pacing"]
        print(f"{Path(v).name}: {m['layout']['aspect']} {m['layout']['layout']}, {m['layout']['duration_s']} s")
        print(f"  cuts {p['count']} ({p['per_min']}/min), zooms {z.get('count', 0)} ({z.get('per_min', 0)}/min)")
        if c.get("present"):
            font = Path(str(c.get("font") or "?")).stem
            print(f"  captions {c['words_per_card']:g} words, {c.get('size_px')} px {font} at y {c['position_y']}")
        print(f"  loudness {m['audio'].get('lufs')} LUFS")
    print("preset values:")
    print(json.dumps(patch, indent=2))
    return 0


def _need(v: str | None, msg: str) -> str:
    from styles.store import PresetError

    if not v:
        raise PresetError(msg)
    return v


def cmd_library(a: argparse.Namespace, root: Path) -> int:
    from media import clip
    from media.library import Library, clip_embedder, vision_rows
    from media.search import search

    from .settings import Settings

    folder = Path(a.folder).expanduser() if a.folder else Settings(root).folder("library")
    lib = Library(folder, root=root)
    try:
        if a.action == "scan":
            embed = clip_embedder(root)
            res = lib.scan(analyze=vision_rows, embed=embed, progress=lambda f, m: print(f"  {f:4.0%} {m}"))
            later = lib.embed_missing(embed) if embed else 0
            print(json.dumps({**res.to_json(), "embedded_later": later, **lib.status()}, indent=2))
            if embed is None:
                print("Picture search is off: `engine models get clip` downloads its model (110 MB).")
        elif a.action == "status":
            print(json.dumps({**lib.status(), "clip_installed": clip.installed(root)}, indent=2))
        else:
            if not a.query:
                print("library search needs a query")
                return 2
            hits = search(lib, a.query, kinds=a.kind, k=a.k)
            if a.json:
                print(json.dumps([h.to_json() for h in hits], indent=2))
            for h in hits if not a.json else []:
                print(f"{h.score:5.2f}  {h.asset.path}  [{', '.join(h.why)}]")
    finally:
        lib.close()
    return 0


def cmd_models(a: argparse.Namespace, root: Path) -> int:
    from media import clip

    if clip.installed(root):
        print(f"MobileCLIP S0 is installed in {clip.model_dir(root)}")
        return 0
    if not a.yes:
        print(f"Downloads MobileCLIP S0 ({clip.TOTAL_BYTES // 1_000_000} MB, Apple's sample-code weights licence) so")
        print("the media library can find pictures by what's in them. Re-run with --yes to download.")
        return 1
    clip.download(lambda f, m: print(f"  {f:4.0%} {m}"), root)
    print("installed")
    return 0


def cmd_polish(a: argparse.Namespace, root: Path) -> int:
    """Polish a built deliverable from the terminal: plan (and with --apply, save and render) a request."""
    from types import SimpleNamespace

    from .polish import PolishService
    from .polish_api import _selection, apply_handler, register_polish  # pyright: ignore[reportPrivateUsage]
    from .settings import Settings

    settings = Settings(root)
    if a.action == "versions":
        from edit_ir import VersionStore

        print(json.dumps(VersionStore(root / "edits").history(a.job, a.deliverable), indent=1))
        return 0
    if a.action == "revert":
        svc = PolishService(root / "edits")
        print(json.dumps(svc.revert(a.job, a.deliverable, int(a.version)), indent=1))
        return 0

    class _Daemon:
        def add_method(self, name: str, fn: Any) -> None:
            pass

    class _Eng:
        def __init__(self) -> None:
            self.root = root

        def register(self, kind: str, handler: Any) -> None:
            pass

        def view(self, vod: str) -> Any:
            from .api import Engine

            return Engine(root).view(vod)

    from .settings import ModelRouter

    svc = register_polish(
        _Daemon(), _Eng(), settings, router=(lambda: None) if a.no_ai else ModelRouter.of(settings, root)
    )
    p: dict[str, Any] = {"job": a.job, "deliverable": a.deliverable, "version": a.version}
    p |= {"in_s": a.in_s, "out_s": a.out_s, "targets": a.target or []}
    out = svc.request(_selection(svc, p), a.text)
    print(json.dumps({k: v for k, v in out.items() if k != "ops"}, indent=1))
    if a.apply and out.get("kind") == "plan":

        def progress(stage: str, frac: float, eta_s: float | None = None) -> None:
            print(f"  {stage} {frac:.0%}", file=sys.stderr)

        ctx = SimpleNamespace(job=SimpleNamespace(params={"plan_id": out["plan_id"]}), progress=progress)
        print(json.dumps(apply_handler(svc, settings)(ctx), indent=1, default=str))  # pyright: ignore[reportArgumentType]
    return 0


def cmd_agent(a: argparse.Namespace, root: Path) -> int:
    from . import agent

    if a.action == "install":
        info = read_daemon_file(root)
        if info and not agent.loaded():  # hand over from a manually started daemon
            os.kill(int(info["pid"]), signal.SIGTERM)
            for _ in range(50):
                if read_daemon_file(root) is None:
                    break
                time.sleep(0.1)
        path = agent.install(root)
        print(f"installed {path}: the engine now starts at login and restarts if it crashes")
        return 0
    if a.action == "uninstall":
        print("removed the login agent; the engine is stopped" if agent.uninstall() else "no login agent installed")
        return 0
    print(json.dumps(agent.status(), indent=1))
    return 0


def cmd_export(a: argparse.Namespace, root: Path) -> int:
    """Export a built version as OpenTimelineIO, for free Resolve, Premiere and other editors (M7.3)."""
    from compile.otio import compile_otio
    from edit_ir import VersionStore

    from .settings import Settings

    store = VersionStore(root / "edits")
    version = a.version or store.current(a.job, a.deliverable)
    if not version:
        print(f"no versions of {a.job}/{a.deliverable}", file=sys.stderr)
        return 1
    ir = store.load(a.job, a.deliverable, int(version))
    renders = Settings(root).folder("renders")
    name = ir.timeline.name
    out = Path(a.out).expanduser() if a.out else renders / ir.job / f"{name}_otio" / f"{name}.otio"
    res = compile_otio(ir, out, work_dir=renders / ir.job / ".work" / f"{name}_otio",
                       media="copy" if a.copy_media else "link")  # fmt: skip
    print(f"wrote {res.out} ({', '.join(f'{k} {v}' for k, v in res.tracks.items())}) in {res.seconds:.1f} s")
    how = "copied" if a.copy_media else "linked"
    print(f"{len(res.media)} media files {how} into {res.out.parent / 'media'}; import the .otio from there")
    if res.manual:
        print("Redo by hand in the other editor (OTIO can't carry these):")
        for m in res.manual:
            print(f"  - {m}")
    return 0


def cmd_caps(a: argparse.Namespace, root: Path) -> int:
    from . import capabilities

    caps = capabilities.write(root, connect_resolve=not a.no_resolve)
    print(json.dumps(caps, indent=2))
    return 0


# ------------------------------------------------------------------ main


def main(argv: list[str] | None = None) -> int:
    root = data_root()
    ap = argparse.ArgumentParser(prog="ca", description="content-automator engine CLI")
    sub = ap.add_subparsers(dest="cmd", required=True)

    d = sub.add_parser("daemon", help="start/stop/status the engine daemon")
    d.add_argument("action", choices=["start", "stop", "status"])

    ex = sub.add_parser("export", help="export a built version for other editors (OpenTimelineIO)")
    ex.add_argument("format", choices=["otio"])
    ex.add_argument("--job", required=True)
    ex.add_argument("--deliverable", required=True)
    ex.add_argument("--version", type=int, help="default: the current version")
    ex.add_argument("--out", help="default: Renders/<job>/<timeline>_otio/<timeline>.otio")
    ex.add_argument("--copy-media", action="store_true", help="copy the media instead of linking it (to move it)")

    ag = sub.add_parser("agent", help="install/uninstall/status the login agent (engine starts at login)")
    ag.add_argument("action", choices=["install", "uninstall", "status"])

    i = sub.add_parser("index", help="index a VOD (proxy, transcript, audio, shots, vision, layout)")
    i.add_argument("vod")
    i.add_argument("--transcript")
    i.add_argument("--twitch", help="Twitch VOD link or id (markers, viewer clips; needs Twitch connected)")
    i.add_argument("--chat", help="chat replay file (TwitchDownloader .json, or JSONL)")
    i.add_argument("--local", action="store_true", help="run in this process even if the daemon is up")
    i.add_argument("--no-wait", action="store_true")

    j = sub.add_parser("jobs", help="list or cancel jobs")
    j.add_argument("action", nargs="?", choices=["list", "cancel"], default="list")
    j.add_argument("id", nargs="?")
    j.add_argument("--all", action="store_true")
    j.add_argument("--limit", type=int, default=30)

    f = sub.add_parser("find", help="Tier 0 clip candidates, or search the transcript")
    f.add_argument("vod", help="VOD path or index hash")
    f.add_argument("-k", type=int, default=15)
    f.add_argument("--query")
    f.add_argument("--json", action="store_true")

    dt = sub.add_parser("detect", help="Detect Clips: find moments and label each with the on-device model")
    dt.add_argument("vod", help="VOD path or index hash")
    dt.add_argument("-k", type=int, default=15)
    dt.add_argument("--local", action="store_true", help="run in this process even if the daemon is up")
    dt.add_argument("--no-wait", action="store_true")

    ai = sub.add_parser("ai", help="model tiers: status, install the optional Tier 2 component")
    ai.add_argument("action", choices=["status", "install-tier2"])
    ai.add_argument("--yes", action="store_true", help="consent to the Tier 2 download")

    c = sub.add_parser("caps", help="probe this Mac and rewrite capabilities.json")
    c.add_argument("--no-resolve", action="store_true", help="don't connect to a running Resolve")

    b = sub.add_parser("build", help="build and render shorts from a window or a found candidate")
    b.add_argument("vod", help="VOD path or index hash")
    g = b.add_mutually_exclusive_group(required=True)
    g.add_argument("--candidate", type=int, help="rank from `ca find` (1 = best)")
    g.add_argument("--window", help="START-END in seconds, e.g. 1210.5-1248")
    b.add_argument("--preset", action="append", help="style pack slug or folder (repeatable)")
    b.add_argument("--ai", action="store_true", help="let the on-device model pick boundaries/title (Tier 1)")
    b.add_argument("--job")
    b.add_argument("--no-render", action="store_true")
    b.add_argument("--no-check", action="store_true", help="skip the style check (and its retries)")
    b.add_argument("--out", help="renders folder (default: the Renders folder in Settings)")
    b.add_argument("--resolve", action="store_true", help="also build the timeline in DaVinci Resolve")
    b.add_argument("--resolve-project", help="Resolve project to build in (loaded or created; default: the open one)")
    b.add_argument("--render-with", choices=["ffmpeg", "resolve"], default="ffmpeg")
    b.add_argument("--title", help="deliverable title (long-form segments)")
    b.add_argument("--kind", help="clip type or segment activity; picks the music mood")
    b.add_argument("--library", help="media library folder (default: the Library folder in Settings)")

    sg = sub.add_parser("segments", help="long-form segments: detected, markers, timestamps, or find by description")
    sg.add_argument("vod", help="VOD path or index hash")
    sg.add_argument("source", choices=["detected", "markers", "timestamps", "find"])
    sg.add_argument("--text", help="the description (find) or chapter lines (timestamps)")
    sg.add_argument("--file", help="read chapter lines from a file")
    sg.add_argument("--json", action="store_true")

    actions = [
        "list",
        "show",
        "new",
        "duplicate",
        "rename",
        "set",
        "delete",
        "add-ref",
        "remove-ref",
        "export",
        "import",
    ]
    pr = sub.add_parser("presets", help="style presets: " + ", ".join(actions))
    pr.add_argument("action", choices=actions)
    pr.add_argument("slug", nargs="?", help="preset id (or the .zip path for import)")
    pr.add_argument("--name")
    pr.add_argument("--base", help="new: the preset to start from (default shorts_9x16)")
    pr.add_argument("--value", action="append", help="set: path=value, e.g. zoom.scale=1.15 (repeatable)")
    pr.add_argument("--ref", help="add-ref: a link or file; remove-ref: the reference id (r1, r2…)")
    pr.add_argument("--out", help="export: the folder for the .zip (default: here)")
    pr.add_argument("--dir", help="presets folder (default: the Styles folder in settings)")
    pr.add_argument("--json", action="store_true")

    ck = sub.add_parser("check", help="style-check a rendered edit against a preset's references")
    ck.add_argument("video", help="the rendered edit")
    ck.add_argument("--preset", required=True, help="preset slug or folder")
    ck.add_argument("--ir", help="the edit's .ir.json (says whether inserts were planned)")
    ck.add_argument("--json", action="store_true")

    le = sub.add_parser("learn", help="learn a preset's style from its references (Learn Style)")
    le.add_argument("slug", help="the preset (not a built-in one)")
    le.add_argument("--dir", help="presets folder (default: the Styles folder in settings)")
    le.add_argument("--work", help="where reference indexes go (default: references/ in the data folder)")
    le.add_argument("--no-ai", action="store_true", help="write the style notes from the template only")
    le.add_argument("--json", action="store_true")

    ms = sub.add_parser("measure", help="measure reference videos and print the preset values they imply")
    ms.add_argument("videos", nargs="+", help="reference video files")
    ms.add_argument("--work", help="where reference indexes go (default: references/ in the data folder)")
    ms.add_argument("--json", action="store_true")

    lb = sub.add_parser("library", help="the media library: scan, status, search")
    lb.add_argument("action", choices=["scan", "status", "search"])
    lb.add_argument("query", nargs="?")
    lb.add_argument("--folder", help="library folder (default: Settings › Folders › Media library)")
    lb.add_argument("--kind", action="append", choices=["image", "video", "audio"])
    lb.add_argument("-k", type=int, default=8)
    lb.add_argument("--json", action="store_true")

    mo = sub.add_parser("models", help="optional on-device models: get clip (picture search)")
    mo.add_argument("action", choices=["get"])
    mo.add_argument("model", choices=["clip"])
    mo.add_argument("--yes", action="store_true", help="consent to the download")

    po = sub.add_parser("polish", help="polish a deliverable: plan a request on a range (and --apply it)")
    po.add_argument("action", choices=["request", "versions", "revert"])
    po.add_argument("--job", required=True)
    po.add_argument("--deliverable", required=True)
    po.add_argument("--version", type=int, default=None, help="base version (default: the current one)")
    po.add_argument("--in", dest="in_s", type=float, default=0.0, help="range start, seconds")
    po.add_argument("--out", dest="out_s", type=float, default=0.0, help="range end, seconds")
    po.add_argument("--target", action="append", help="an item id to narrow the request to (repeatable)")
    po.add_argument("--apply", action="store_true", help="save the plan as the next version and render it")
    po.add_argument("--no-ai", action="store_true", help="phrase grammar only")
    po.add_argument("-t", "--text", default="", help='the request, e.g. "no zoom here"')

    a = ap.parse_args(argv)
    if a.cmd == "polish":
        if a.action == "request" and (not a.text or a.out_s <= a.in_s):
            ap.error("polish request needs --in, --out and the request text")
        if a.action == "revert" and not a.version:
            ap.error("polish revert needs --version")
        return cmd_polish(a, root)
    if a.cmd == "library":
        return cmd_library(a, root)
    if a.cmd == "models":
        return cmd_models(a, root)
    if a.cmd == "daemon":
        return cmd_daemon(a, root)
    if a.cmd == "agent":
        return cmd_agent(a, root)
    if a.cmd == "export":
        return cmd_export(a, root)
    if a.cmd == "index":
        return cmd_index(a, root)
    if a.cmd == "jobs":
        if a.action == "cancel" and not a.id:
            ap.error("jobs cancel needs a job id")
        return cmd_jobs(a, root)
    if a.cmd == "find":
        return cmd_find(a, root)
    if a.cmd == "detect":
        return cmd_detect(a, root)
    if a.cmd == "build":
        return cmd_build(a, root)
    if a.cmd == "segments":
        return cmd_segments(a, root)
    if a.cmd == "ai":
        return cmd_ai(a, root)
    if a.cmd == "presets":
        return cmd_presets(a, root)
    if a.cmd == "measure":
        return cmd_measure(a, root)
    if a.cmd == "learn":
        return cmd_learn(a, root)
    if a.cmd == "check":
        return cmd_check(a, root)
    if a.cmd == "caps":
        return cmd_caps(a, root)
    return 2


if __name__ == "__main__":
    sys.exit(main())
