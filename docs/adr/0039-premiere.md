# ADR 0039: Premiere Pro: XML now, a UXP panel later

- Status: accepted for the interim route; the UXP panel is proposed (2026-12-23). M7.5 of the master
  prompt.
- Code: `compile/otio.py` writes `<timeline>.xml` (FCP 7 XML) beside every `.otio`, through
  `otio-fcp-adapter` (72 KB, pure Python, no network).

## Context

Premiere isn't installed on the dev Mac, so nothing in Premiere can be verified here. The plugin
platform is UXP, which replaces CEP and ExtendScript. Adobe's UXP reference has a Premiere DOM with:
- sequences, tracks, clips and markers;
- a `SequenceEditor` with insert and overwrite actions.

Developer threads from 2025–26 report problems:
- those actions sometimes fail with "Script Action failed to execute";
- there's no way to move a clip between tracks;
- the UI freezes and crashes during repeated timeline edits.

## Decision

1. **Now: the file route.** Every OTIO export also writes FCP 7 XML. That is the format Premiere has
   imported for over a decade, through File › Import. It comes from the same timeline, so it has:
   - the baked picture;
   - captions as alpha cards;
   - sound effects and music;
   - media in the export's `media/` folder.

   It's checked by importing it into real Resolve, which also reads FCP 7 XML. In the test it's
   frame-exact. On the real `m45_new/c0_truth` export, all 51 items are linked.
2. **Later: a UXP panel.** The panel would reuse the `panel/src/ui` components, like the menu-bar app.
   The engine stays the same. A Premiere compiler (`compile/premiere.py`) would replay the IR through
   UXP actions:
   - import media;
   - `createOverwriteItemAction` per clip;
   - markers for slots;
   - component parameters for zooms.

   It starts with its own spike on a Mac with Premiere installed. The spike must show, in rendered
   pixels, frame-exact placement and a keyframed scale. It should go to the Premiere version current at
   spike time.

## Consequences

- Premiere users can use edits today, with the same "redo by hand" list as free Resolve. That list
  covers gains, non-picture effects and insert sizes.
- **Unverified:** Premiere's own import of the XML. It's in `docs/HUMAN_TEST_PLAN.md`.
- Windows Premiere users need the engine on Windows first (ADR 0038).
