#!/usr/bin/env python3
"""Refresh the SAPI5 voice list in plugin.yaml from the voices installed on THIS PC.

Run it after adding or removing Windows voices:

    python refresh_voices.py

Any Python 3.9+ works; Hermes' own interpreter is fine too. The script reads
voices.ps1, keeps the ordering Irina → ru-RU → en-US → everything else, and
rewrites only the ``choices:`` block of ``config_schema.voice``. Comments and
other settings in plugin.yaml are preserved.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
MANIFEST = HERE / "plugin.yaml"
VOICES_PS1 = HERE / "voices.ps1"

_PREFERRED_DEFAULT = "Microsoft Irina Desktop"


def _powershell() -> str:
    for candidate in ("powershell", "pwsh"):
        try:
            subprocess.run([candidate, "-NoProfile", "-Command", "exit 0"], capture_output=True, timeout=30)
            return candidate
        except (OSError, subprocess.SubprocessError):
            continue
    raise SystemExit("PowerShell was not found on PATH — this plugin needs Windows PowerShell 5.1.")


def read_installed_voices() -> list[dict]:
    proc = subprocess.run(
        [_powershell(), "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(VOICES_PS1)],
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120,
    )
    if proc.returncode != 0:
        raise SystemExit(f"voices.ps1 failed: {(proc.stderr or proc.stdout or '').strip()[:500]}")
    data = json.loads((proc.stdout or "").strip() or "[]")
    return [data] if isinstance(data, dict) else data


def ordered_names(voices: list[dict]) -> list[str]:
    def key(name: str):
        culture = next((v.get("culture", "") for v in voices if v.get("name") == name), "")
        return (name != _PREFERRED_DEFAULT, culture != "ru-RU", culture != "en-US", culture, name)

    names = [v["name"] for v in voices if isinstance(v, dict) and v.get("name")]
    return sorted(dict.fromkeys(names), key=key)


def rewrite_manifest(names: list[str]) -> None:
    lines = MANIFEST.read_text(encoding="utf-8").splitlines(keepends=True)

    voice_idx = next((i for i, line in enumerate(lines) if re.match(r"^\s{2}voice:\s*$", line)), None)
    if voice_idx is None:
        raise SystemExit("plugin.yaml: config_schema.voice block not found")

    choices_idx = next(
        (i for i in range(voice_idx + 1, len(lines)) if re.match(r"^\s{4}choices:\s*$", lines[i])),
        None,
    )
    if choices_idx is None:
        raise SystemExit("plugin.yaml: config_schema.voice.choices not found")

    end = choices_idx + 1
    while end < len(lines):
        stripped = lines[end].strip()
        indent = len(lines[end]) - len(lines[end].lstrip(" "))
        if stripped and indent <= 4:
            break
        end += 1

    block = "".join(f'      - "{name}"\n' for name in names)
    lines[choices_idx + 1:end] = [block]

    # Keep the default pointing at a voice that actually exists.
    default_idx = next((i for i in range(voice_idx, choices_idx) if re.match(r"^\s{4}default:", lines[i])), None)
    if default_idx is not None:
        current = lines[default_idx].split(":", 1)[1].strip().strip('"')
        if current not in names:
            replacement = names[0] if names else ""
            lines[default_idx] = f'    default: "{replacement}"\n' if replacement else "    default: \"\"\n"

    MANIFEST.write_text("".join(lines), encoding="utf-8")


def main() -> int:
    voices = read_installed_voices()
    names = ordered_names(voices)
    if not names:
        raise SystemExit("No enabled SAPI5 voices found.")
    rewrite_manifest(names)
    print(f"plugin.yaml: {len(names)} voices written; first = {names[0]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
