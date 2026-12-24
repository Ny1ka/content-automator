"""Turn a pytest -rfE report into workflow annotations, so failures can be read without signing in."""

import pathlib
import sys

title = sys.argv[2] if len(sys.argv) > 2 else "pytest"
lines = pathlib.Path(sys.argv[1]).read_text(errors="replace").splitlines()
bad = [line for line in lines if line.startswith(("FAILED ", "ERROR "))]
print(f"::notice title={title} summary::" + (lines[-1] if lines else "no output"))
for i in range(0, min(len(bad), 360), 40):
    chunk = "%0A".join(b[:180] for b in bad[i : i + 40])
    print(f"::warning title={title} failures {i // 40 + 1}::{chunk}")
