# Learn Style (M4.4): mockup and decisions

§7.10 lists Learn Style as a screen with no mockup, so here is one: `mockups/LearnStyle.html` (screenshot
`mockups/screens/LearnStyle.png`). It uses only `design/system` components.

Decided (Claude, per the checkpoint policy; Nyika reviews at the final test):

- **Where.** Inside a preset's detail in the Presets tab, below its values. There is no separate screen.
  The button says "Learn style" the first time and "Re-learn" after, as in `ScreenPresets`.
- **Before.** Each reference row carries a status Badge (text, not color alone): Measured, New, Needs
  download, Failed. Links wait for the downloader (yt-dlp needs Nyika's OK first), and a warn Banner
  says so. Files work now.
- **Learning.**
  - It's a job (it also shows in Jobs), with a Progress bar, the reference being read, and Stages:
    Measure references, Combine, Effects across references, Write style notes, Report.
  - Cancel stops it. References already measured stay cached, so a re-run resumes.
- **Learned.**
  - **"Always the same":** the signature fields, which the references agree on.
  - **"Changes from video to video":** the rest. Each value shows the references' range.
  - **"Inserted media":** the top trigger→media rules with their share.
  - Then "Open style report" (the browser) and "Edit values".
- **Not MetricRow.** MetricRow and StyleScore show an output against its references, which is the
  M4.5 style check. A learned value is the references' own middle, so it's always "in range", and its
  badge would say nothing. Learned values are plain rows (label, value, range), built from
  typography, so no new component is needed. If the row is reused, promote it to `ValueRow` then.
- **The style report** is a self-contained HTML file in the preset folder (`report.html`, images
  inline). For each section (zooms, captions, cuts, inserts, effects, audio, colour) it gives a sentence
  of the numbers, example frames from the references, and `style.md` at the end.
