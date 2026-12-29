# Slider

A numeric preset value with a live readout: zoom scale, ducking dB, caption size, words per caption.

- Provide `min`, `max`, `step`, `label` or an id tied to a Field, `value` + `onChange` or `defaultValue`, and `format` for the readout (units always shown).
- The readout is mono and right-aligned so values don't jump.
- Learned values are a starting point: show the reference range in the Field hint ("References: 1.15–1.30×").
