"""Phrase grammar, planning and interpretation (M6.2) on the polish eval fixture."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import pytest

from ai.router import AIConfig, Router
from edit_ir import Span
from eval.polish_fixture import f, ir, sfx_lookup, words
from eval.polish_score import HOLDOUT, load_cases, score
from polish.context import RangeContext, Word, chips, words_for
from polish.grammar import parse
from polish.intent import Intent
from polish.interpret import interpret, plausible
from polish.ops import FoundMedia, PolishEnv
from polish.plan import Ask, Plan, Say, build

ENV = PolishEnv(
    sfx=sfx_lookup,
    media=lambda q: FoundMedia(asset=f"/found/{q}.png", source="library"),
    regenerate=lambda ir, pass_name, span, overrides: [],
)


def _ctx(a: float, b: float, targets: list[str] | None = None) -> RangeContext:
    return RangeContext(ir(), Span(f(a), f(b)), targets or [], words(), 1.2, ["boom", "whoosh"])


def _grammar_accuracy(cases: list[dict[str, Any]]) -> float:
    right = 0
    for c in cases:
        intents = parse(c["request"])
        if intents is None:
            continue
        a, b = c["range"]
        right += score(build(intents, _ctx(a, b, c.get("targets")), ENV).to_json(), c)[0]
    return right / len(cases)


def test_grammar_accuracy_on_the_eval_suites() -> None:
    assert _grammar_accuracy(load_cases()) >= 0.95  # tuned on this suite: 51/52
    assert _grammar_accuracy(load_cases(HOLDOUT)) >= 0.8  # never tuned on: 14/16


def test_clauses_carry_their_target() -> None:
    got = parse("captions bigger and yellow")
    assert got is not None and [(i.action, i.target) for i in got] == [("bigger", "captions"), ("color", "captions")]


def test_bw_isnt_split_on_and() -> None:
    got = parse("make this black and white")
    assert got is not None and [i.action for i in got] == ["bw"]


def test_instead_of_names_what_to_leave() -> None:
    got = parse("make the zoom smooth instead of snapping")
    assert got is not None and got[0].action == "smooth"


def test_remarks_are_reasons_not_asks() -> None:
    got = parse("get rid of that zoom-in, it's distracting")
    assert got is not None and [(i.action, i.target) for i in got] == [("remove", "zoom")]


def test_unknown_request_is_none() -> None:
    assert parse("make this feel more dramatic") is None


def test_plan_lines_fold_caption_runs_and_flag_ripple() -> None:
    out = interpret("captions bigger", _ctx(4.4, 6.1), ENV)
    assert isinstance(out, Plan)
    assert len(out.lines) == 1 and "–" in out.lines[0].target and out.lines[0].verb == "Set"
    cut = interpret("cut the pause", _ctx(3.0, 5.0), ENV)
    assert isinstance(cut, Plan) and cut.warnings and cut.warnings[0].startswith("Ripple:")
    assert cut.applied.ir.version == 2


def test_ambiguity_asks_instead_of_guessing() -> None:
    out = interpret("make it bigger", _ctx(2.0, 4.5), ENV)
    assert isinstance(out, Ask) and out.options == ["Captions", "Zoom"]


def test_clicked_chip_decides_the_target() -> None:
    out = interpret("make it bigger", _ctx(2.0, 4.5, ["zoom_0001"]), ENV)
    assert isinstance(out, Plan) and out.ops[0].op == "set_param"


def test_nothing_to_change_says_so() -> None:
    out = interpret("less zoom", _ctx(10.0, 12.0), ENV)
    assert isinstance(out, Say) and "no zoom" in out.text


def test_word_not_in_range_says_so() -> None:
    out = interpret("add a boom on 'banana'", _ctx(2.0, 4.0), ENV)
    assert isinstance(out, Say) and "banana" in out.text


def test_model_item_of_the_wrong_kind_is_refused() -> None:
    out = build([Intent(action="less", target="zoom", item="cap_0002")], _ctx(2.0, 4.5), ENV, source="tier1")
    assert isinstance(out, Say) and "isn't a zoom" in out.text


def test_implausible_model_answers_are_not_plans() -> None:
    assert not plausible(Intent(action="color", target="sfx"))
    assert plausible(Intent(action="less", target="zoom"))


@dataclass
class _Backend:
    reply: str
    calls: int = 0
    model_id: str = "fake-model"
    supports_images: bool = False

    def available(self) -> bool:
        return True

    def generate(self, prompt: str, **_: Any) -> str:
        self.calls += 1
        return self.reply


def _router(reply: str, tmp_path: Any) -> tuple[Router, _Backend]:
    from ai.router import AiCache

    be = _Backend(reply)
    return Router(AIConfig(order=("tier1", "tier0")), backends={"tier1": be}, cache=AiCache(tmp_path / "c.sqlite")), be  # type: ignore[dict-item]


def test_model_fallback_is_one_call_and_becomes_a_plan(tmp_path: Any) -> None:
    router, be = _router('{"action":"swap","target":"media","value":"confused dog"}', tmp_path)
    out = interpret("show a confused dog instead", _ctx(6.0, 9.0), ENV, router=router)
    assert isinstance(out, Plan) and out.source == "tier1" and be.calls == 1
    assert out.ops[0].op == "replace_media"


def test_model_guess_that_fails_becomes_a_question(tmp_path: Any) -> None:
    router, be = _router('{"action":"color","target":"sfx","value":"#FF0000"}', tmp_path)
    out = interpret("make this part better", _ctx(6.0, 10.0), ENV, router=router)
    assert isinstance(out, Ask) and be.calls == 1


def test_grammar_match_makes_no_model_call(tmp_path: Any) -> None:
    router, be = _router('{"action":"none"}', tmp_path)
    out = interpret("no zoom here", _ctx(2.0, 4.5), ENV, router=router)
    assert isinstance(out, Plan) and out.source == "rule" and be.calls == 0


def test_chips_group_captions_and_hide_facecam() -> None:
    cs = chips(_ctx(2.0, 4.5))
    kinds = [c["kind"] for c in cs]
    assert kinds.count("caption") == 1 and "clip" in kinds
    assert not any(c["label"] == "facecam" for c in cs)
    zoom = next(c for c in cs if c["kind"] == "zoom")
    assert zoom["meta"] == "1.25×"


def test_words_for_maps_source_seconds_through_clips() -> None:
    @dataclass
    class W:
        text: str
        start: float
        end: float

    class View:
        def words_between(self, a: float, b: float) -> list[W]:
            src = [W("hello", 100.5, 100.9), W("there", 200.2, 200.6)]
            return [w for w in src if a <= w.start < b]

    got = words_for(ir(), View(), Span(0, f(20)))
    assert got == [Word("hello", f(0.5), f(0.9)), Word("there", f(6.2), f(6.6))]


@pytest.mark.parametrize("req", ["no zoom here", "captions bigger and yellow", "cut the pause", "music quieter"])
def test_common_asks_need_no_model(req: str) -> None:
    assert parse(req) is not None
