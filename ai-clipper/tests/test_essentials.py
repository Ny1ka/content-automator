"""The edits people ask for most: reading them, and finding them in what's said (ADR 0049)."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

import pytest

from ai.backends import RecordedBackend
from ai.router import AiCache, AIConfig, Router
from ai.tasks import FINDS_LINES
from polish.essentials import Finder, Line, read
from polish.find import finder, runs
from polish.places import Said, lines, locate

LINES = [
    (0.0, 3.0, "okay um so this is the third game"),
    (4.0, 7.0, "I had tacos before the stream"),
    (8.0, 11.0, "the salsa was way too hot"),
    (12.0, 15.0, "basically he never saw me coming"),
    (16.0, 19.0, "and that's the damn game goodbye"),
]
END = 20.0


def words() -> list[Said]:
    out: list[Said] = []
    for a, b, text in LINES:
        ws = text.split()
        step = (b - a) / len(ws)
        out += [Said(w, a + i * step, a + (i + 1) * step - 0.01) for i, w in enumerate(ws)]
    return out


def says(found: list[tuple[int, int]] | None) -> Finder:
    def find(rows: Sequence[Line], about: str) -> list[tuple[int, int]] | None:
        del rows, about
        return found

    return find


def cuts(text: str, find: Finder | None = None) -> list[tuple[float, float]]:
    r = read(text)
    got = locate(r.asks, r.kept, words(), END, find)
    return [(round(c.start, 1), round(c.end, 1)) for c in got.cuts]


@pytest.mark.parametrize(
    ("text", "kinds", "rest"),
    [
        ("remove the silence", ["silence"], ""),
        ("cut out all the ums and the dead air", ["silence", "fillers"], ""),
        ("bleep nothing, just cut the swearing", ["swearing"], "bleep nothing"),
        ("cut out the part where I talk about food and make the captions bigger", ["cut"], "make the captions bigger"),
        ("add captions and trim the start", ["add", "cut"], ""),
        ("only keep the part where I win", ["keep"], ""),
        ("remove silnce plz", ["silence"], ""),
        ("no captoins", [], "no captions"),
        ("skip the zooms", [], "remove the zooms"),
        ("cut a 30 second short of my raid", [], "cut a 30 second short of my raid"),
        ("cut it to 30 seconds", [], "cut it to 30 seconds"),
        ("take the part where i win", [], "take the part where i win"),
        ("cut the boring parts", [], "cut the boring parts"),
    ],
)
def test_what_is_read(text: str, kinds: list[str], rest: str) -> None:
    got = read(text)
    assert sorted(e.kind for e in got.asks) == sorted(kinds) and got.rest == rest


@pytest.mark.parametrize(
    ("text", "want"),
    [
        ("cut the first 5 seconds", [(0.0, 5.0)]),
        ("trim 2 seconds off the end", [(18.0, 20.0)]),
        ("cut from 0:04 to 0:08", [(4.0, 8.0)]),
        ("start it when I say basically", [(0.0, 11.9)]),
        ("cut the tacos part", [(3.9, 7.9)]),
        ("keep only the tacos part", [(0.0, 3.9), (7.3, 20.0)]),
        ("cut the part about tacos and the salsa", [(3.9, 11.9)]),
        ("cut the part about giraffes", []),
        ("don't cut the tacos part but cut the first 5 seconds", [(0.0, 3.9)]),
    ],
)
def test_where_it_is(text: str, want: list[tuple[float, float]]) -> None:
    assert cuts(text) == want


def test_words_are_cut_without_their_neighbours() -> None:
    [(a, b)] = cuts("remove the ums")
    um = words()[1]
    assert a >= words()[0].end - 0.1 and b <= words()[2].start + 0.1 and a <= um.start + 0.1 and b >= um.end - 0.1
    assert len(cuts("cut the swearing")) == 1 and len(cuts('take out the word "basically"')) == 1


def test_what_isnt_there_is_said_and_never_guessed() -> None:
    r = read("cut the part about giraffes, and cut everything")
    got = locate(r.asks, r.kept, words(), END)
    assert got.missing[0][1] == "giraffes" and not got.cuts
    r = read("cut the first 19.5 seconds")
    assert locate(r.asks, r.kept, words(), END).too_much


def test_the_model_finds_what_the_words_dont_say() -> None:
    asked: list[str] = []

    def find(rows: Sequence[Line], about: str) -> list[tuple[int, int]] | None:
        asked.append(about)
        return [(1, 2)]

    assert cuts("cut out the part about lunch", find) == [(3.9, 11.9)] and asked == ["the part about lunch"]
    assert cuts("cut out the part about lunch", says(None)) == []  # it couldn't say: the words, then


def test_a_line_missed_in_the_middle_goes_too_and_a_stray_one_stays() -> None:
    assert cuts("cut the part about lunch", says([(1, 1), (3, 3)])) == [(3.9, 15.9)]
    assert cuts("cut the part about lunch", says([(0, 1), (4, 4)])) == [(0.0, 7.9)]


def test_the_question_and_its_answer(tmp_path: Path) -> None:
    rows = lines(words())
    answer = '[{"1": "no"}, {"2": "yes"}, {"3": "yes"}, {"4": "no"}, {"5": "no"}]'
    says = {'it: "lunch"': answer, 'it: "half"': '{"1": "yes"}'}

    def on(model_id: str) -> Router:
        backend = RecordedBackend("tier2", says, model_id=model_id)
        return Router(AIConfig(order=("tier2",)), backends={"tier2": backend}, cache=AiCache(tmp_path / "c.sqlite"))

    router = on(FINDS_LINES[0])
    assert finder(router)(rows, "lunch") == [(1, 2)]
    assert finder(router)(rows, "half") is None  # not every line was answered, twice
    assert finder(router)(rows, "nothing recorded") is None
    assert finder(on("mlx-community/Qwen3.5-2B-4bit"))(rows, "lunch") is None  # it does worse than the words alone
    assert runs({"10": "yes", "9": "yes", "2": "no"}) == [(8, 9)]


@pytest.mark.parametrize("asked", ["anti-tank grenade", "anti tank grenade", "antitank grenade"])
def test_words_the_transcript_splits_differently_are_the_same_words(asked: str) -> None:
    heard = "build and that was an anti -tank grenade he cant lose".split()
    said = [Said(w, i * 0.5, i * 0.5 + 0.4) for i, w in enumerate(heard)]
    r = read(f"start when he says {asked}")
    assert [(c.start, round(c.end, 2)) for c in locate(r.asks, r.kept, said, 6.0).cuts] == [(0.0, 2.38)]
    r = read("end it right after he says can't")
    assert [round(c.start, 2) for c in locate(r.asks, r.kept, said, 6.0).cuts] == [5.0]


@pytest.mark.parametrize(
    ("text", "want"),
    [
        ("end it right after i say food fight", []),  # "food" is said, that isn't
        ("cut out the menu bit between 0:04 and 0:06", [(4.0, 6.0)]),
        ("cut out the part from 0:04 to 0:06", [(4.0, 6.0)]),
    ],
)
def test_only_what_was_said_or_the_time_that_was_given(text: str, want: list[tuple[float, float]]) -> None:
    assert cuts(text, says([(0, 0)])) == want


def test_one_word_isnt_every_filler_word() -> None:
    assert [(e.kind, e.about) for e in read('take out the word "like"').asks] == [("word", "like")]
    assert [e.kind for e in read("take out the likes and ums").asks] == ["fillers"]


def test_the_end_stops_before_the_next_word() -> None:
    said = [Said("gg", 5.0, 5.3), Said("boys", 5.35, 5.8), Said("bye", 7.0, 7.4)]
    r = read("end it right after i say gg")
    assert [c.start for c in locate(r.asks, r.kept, said, 8.0).cuts] == [5.35]
