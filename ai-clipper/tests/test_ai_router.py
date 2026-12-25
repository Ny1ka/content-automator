from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

import pytest

from ai import AiCache, AIConfig, Budget, RecordedBackend, Router
from ai.backends import AppleFoundationBackend, BackendUnavailable, CloudBackend, MlxVlmBackend
from ai.tasks import CLIP_LABEL, FRAME_LABEL, clip_label_inputs


def _inputs() -> dict[str, Any]:
    return clip_label_inputs(
        transcript="no way he put him in S tier, bro that's insane, clip that",
        options={"A": (0.0, 24.0, "setup and payoff"), "B": (6.0, 24.0, "payoff only")},
        hooks={"H1": "He put HIM in S tier?", "H2": "Clip that."},
        signals={"loud": 3.0, "spike": 2.4, "cue": 5.0},
        cues=["no way", "clip that"],
    )


GOOD = json.dumps({"option": "A", "type": "crazy", "hook": "H1", "title": "The S tier pick nobody saw coming"})
BAD_OPTION = json.dumps({"option": "Z", "type": "crazy", "hook": "H1", "title": "Bad option"})


def _router(tmp_path: Path, **tiers: RecordedBackend) -> Router:
    return Router(AIConfig(order=("tier1", "tier2", "tier0")), backends=dict(tiers), cache=AiCache(tmp_path / "c.db"))


def test_valid_output_is_used_and_cached(tmp_path: Path) -> None:
    t1 = RecordedBackend("tier1", {"Boundary options": GOOD})
    r = _router(tmp_path, tier1=t1)
    res = r.run(CLIP_LABEL, _inputs())
    assert res.tier == "tier1" and res.value.option == "A" and res.calls == 1 and not res.cached
    again = r.run(CLIP_LABEL, _inputs())
    assert again.cached and again.value == res.value and len(t1.calls) == 1


def test_one_repair_then_fallback(tmp_path: Path) -> None:
    class Flaky(RecordedBackend):
        def generate(self, prompt: str, **kw: Any) -> str:  # type: ignore[override]
            self.calls.append(prompt)
            return GOOD if "previous answer was invalid" in prompt else BAD_OPTION

    flaky = Flaky("tier1", {})
    res = _router(tmp_path, tier1=flaky).run(CLIP_LABEL, _inputs())
    assert res.tier == "tier1" and res.calls == 2 and "option must be one of" in res.errors[0]

    always_bad = RecordedBackend("tier1", {"Boundary options": BAD_OPTION})
    res = _router(tmp_path / "2", tier1=always_bad).run(CLIP_LABEL, _inputs())
    assert res.is_fallback and res.fallback_reason == "invalid output after repair" and res.calls == 2
    # Tier 0 answer is still valid and uses the offered ids
    assert (
        res.value.option == "A"
        and res.value.hook == "H1"
        and res.value.type == "funny"
        or res.value.type
        in (
            "crazy",
            "cool",
        )
    )


def test_unavailable_tier_falls_through_to_next(tmp_path: Path) -> None:
    t1 = RecordedBackend("tier1", {"Boundary options": BackendUnavailable("down")})
    t2 = RecordedBackend("tier2", {"Boundary options": GOOD}, model_id="qwen")
    res = _router(tmp_path, tier1=t1, tier2=t2).run(CLIP_LABEL, _inputs())
    assert res.tier == "tier2" and res.model == "qwen"


def test_budget_and_context_limits(tmp_path: Path) -> None:
    t1 = RecordedBackend("tier1", {"Boundary options": GOOD})
    budget = Budget(1)
    r = _router(tmp_path, tier1=t1)
    assert r.run(CLIP_LABEL, _inputs(), budget=budget).tier == "tier1"
    other = {**_inputs(), "transcript": "something else entirely"}
    res = r.run(CLIP_LABEL, other, budget=budget)
    assert res.is_fallback and res.fallback_reason == "budget exhausted"
    huge = {**_inputs(), "transcript": "word " * 5000}
    res = r.run(CLIP_LABEL, huge)
    assert res.is_fallback and "tokens" in (res.fallback_reason or "")


def test_image_tasks_skip_text_only_tiers(tmp_path: Path) -> None:
    class TextOnly(RecordedBackend):
        supports_images = False

    t1 = TextOnly("tier1", {"Label this video frame": "{}"})
    label = {"scene": "browser", "on_screen_text": "Followers: 33", "description": "a tier list in a browser"}
    t2 = RecordedBackend("tier2", {"Label this video frame": json.dumps(label)})
    img = tmp_path / "f.png"
    img.write_bytes(b"\x89PNG fake")
    res = _router(tmp_path, tier1=t1, tier2=t2).run(FRAME_LABEL, {"scenes": "gameplay, browser"}, images=[img])
    assert res.tier == "tier2" and res.value.scene == "browser" and not t1.calls
    no_img = _router(tmp_path, tier2=t2).run(FRAME_LABEL, {"scenes": "x", "vision_labels": ["screenshot"]})
    assert no_img.is_fallback and no_img.value.scene == "browser"


def test_default_config_never_uses_cloud_and_makes_no_network_calls(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")

    def unavailable(self: object) -> bool:
        return False

    monkeypatch.setattr(AppleFoundationBackend, "available", unavailable)
    monkeypatch.setattr(MlxVlmBackend, "available", unavailable)
    r = Router(AIConfig(cache_path=tmp_path / "c.db"))
    assert "tier3" not in r.config.effective_order()
    assert not CloudBackend().available()  # key alone is not enough: must be enabled
    res = r.run(CLIP_LABEL, _inputs())  # the conftest socket guard fails this test on any network use
    assert res.is_fallback


def test_disabled_ai_is_tier0_only(tmp_path: Path) -> None:
    t1 = RecordedBackend("tier1", {"Boundary options": GOOD})
    r = Router(AIConfig(disabled=True), backends={"tier1": t1}, cache=AiCache(tmp_path / "c.db"))
    assert r.run(CLIP_LABEL, _inputs()).is_fallback and not t1.calls


def test_schema_is_flat_with_enums() -> None:
    s = CLIP_LABEL.json_schema()
    assert s["properties"]["type"]["enum"][0] == "funny"
    assert "$defs" not in json.dumps(s) and set(s["required"]) == {"option", "type", "hook", "title"}
    with pytest.raises(KeyError):
        CLIP_LABEL.render({"types": "x"})


# ---------------------------------------------------------------- real models on this Mac


def _real_frame(tmp_path: Path) -> Path | None:
    vod = Path("eval/vods/RANKING STREAMERS(pre-edit).mp4")
    if not vod.exists():
        return None
    out = tmp_path / "frame.png"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", "5000", "-i", str(vod), "-frames:v", "1", "-vf",
                    "scale=960:-2", str(out)], check=True)  # fmt: skip
    return out


@pytest.mark.integration
def test_real_tier1_clip_label(tmp_path: Path) -> None:
    b = AppleFoundationBackend()
    if not b.available():
        pytest.skip("Apple Intelligence not available")
    r = Router(AIConfig(order=("tier1", "tier0")), backends={"tier1": b}, cache=AiCache(tmp_path / "c.db"))
    res = r.run(CLIP_LABEL, _inputs())
    assert res.tier == "tier1", res.errors
    assert res.value.option in ("A", "B") and res.value.hook in ("H1", "H2")


@pytest.mark.integration
def test_real_tier2_frame_label(tmp_path: Path) -> None:
    b = MlxVlmBackend(idle_s=5)
    if not b.available():
        pytest.skip("Tier 2 component not installed")
    frame = _real_frame(tmp_path)
    if frame is None:
        pytest.skip("real VOD not present")
    r = Router(AIConfig(order=("tier2", "tier0")), backends={"tier2": b}, cache=AiCache(tmp_path / "c.db"))
    res = r.run(FRAME_LABEL, {"scenes": "gameplay, facecam, browser, desktop, menu, other"}, images=[frame])
    b.unload()
    assert res.tier == "tier2", res.errors
    assert res.value.scene in ("browser", "facecam")


def test_dynamic_enums_constrain_ids_per_call() -> None:
    s = CLIP_LABEL.json_schema(_inputs())
    assert s["properties"]["option"]["enum"] == ["A", "B"]
    assert s["properties"]["hook"]["enum"] == ["H1", "H2"]


def test_cached_answer_that_fails_todays_checks_is_a_miss(tmp_path: Path) -> None:
    from ai.router import cache_key

    t1 = RecordedBackend("tier1", {"Boundary options": GOOD})
    r = _router(tmp_path, tier1=t1)
    prompt = CLIP_LABEL.render(_inputs())
    # an answer cached before a check tightened: option Z isn't offered
    r.cache.put(cache_key(CLIP_LABEL, prompt, [], t1.model_id), json.loads(BAD_OPTION))
    res = r.run(CLIP_LABEL, _inputs())
    assert not res.cached and res.value.option == "A" and len(t1.calls) == 1
    assert r.run(CLIP_LABEL, _inputs()).cached  # the fresh answer replaced it


def test_segment_game_must_be_fully_grounded_and_title_words_are_fine() -> None:
    from ai.tasks import SEGMENT_LABEL, SegmentLabel, sanitize_segment_label

    inputs = {"ocr": "none", "markers": "none", "keywords": "league, interns, tft", "previous": "none",
              "transcript": "[0:50:12] we were playing rocket earlier, league is fun, opera uses less ram"}  # fmt: skip
    bad = SegmentLabel(activity="gameplay", game="Rocket League", title="Playing Rocket League", summary="Playing.")
    clean = sanitize_segment_label(bad, inputs)  # "rocket" is only said, not shown: the game goes, the label stays
    assert (clean.activity, clean.game, clean.title) == ("gameplay", "", "Gameplay")
    shown = {**inputs, "ocr": "ROCKET LEAGUE; KICKOFF"}
    assert sanitize_segment_label(bad, shown).game == "Rocket League"
    ok = SegmentLabel(activity="just_chatting", title="Comparing Opera and Chrome RAM Usage", summary="Talk.")
    assert SEGMENT_LABEL.check(ok, inputs) == []  # Title Case words are ordinary words, not names
    named = SegmentLabel(activity="just_chatting", title="Talk", summary="They talk to Oregon about it.")
    assert SEGMENT_LABEL.check(named, inputs)  # a name in the summary that nothing in the inputs has
