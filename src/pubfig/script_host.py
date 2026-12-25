"""Hosted preview & style-injection shell for custom Matplotlib .py scripts (Scheme B)."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Optional

from .renderer import build_rc_params
from .schema import StyleProfile
from .themes import get_theme_profile

_RUNNER_SNIPPET = r"""
import json, os, runpy, sys
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

rc_json, script_path, out_path, dpi_str = sys.argv[1:5]
rc = json.loads(rc_json)
plt.rcParams.update(rc)

captured = []
_orig_show = plt.show
def _capture_show(*args, **kwargs):
    for num in plt.get_fignums():
        captured.append(plt.figure(num))
plt.show = _capture_show

script_dir = os.path.dirname(os.path.abspath(script_path))
if script_dir not in sys.path:
    sys.path.insert(0, script_dir)
os.chdir(script_dir)

runpy.run_path(script_path, run_name="__main__")

figs = captured or [plt.figure(num) for num in plt.get_fignums()]
if not figs:
    raise RuntimeError("Script finished without creating any Matplotlib figure.")
fig = figs[-1]
fig.savefig(out_path, dpi=int(dpi_str), bbox_inches="tight", pad_inches=0.04)
"""


def render_custom_script(
    script_path: Path,
    output_path: Optional[Path] = None,
    style: Optional[StyleProfile] = None,
    theme: str = "ieee_times",
    dpi: int = 180,
    use_tex: bool = False,
    timeout: int = 45,
) -> Path:
    """Execute a custom Matplotlib .py script with PubFig theme rcParams injected, returning rendered image path."""
    sp = Path(script_path).resolve()
    if not sp.exists():
        raise FileNotFoundError(f"Script not found: {sp}")

    eff_style = style or get_theme_profile(theme)
    rc = build_rc_params(eff_style, use_tex=use_tex)
    out = Path(output_path) if output_path else (Path(tempfile.gettempdir()) / f"pubfig_script_{sp.stem}_{dpi}.png")
    out.parent.mkdir(parents=True, exist_ok=True)

    proc = subprocess.run(
        [sys.executable, "-c", _RUNNER_SNIPPET, json.dumps(rc), str(sp), str(out), str(dpi)],
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout).strip()
        raise RuntimeError(f"Custom script render failed ({sp.name}):\n{err}")
    return out
