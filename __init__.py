"""Windows SAPI5 (System.Speech) text-to-speech for Hermes — offline, keyless.

Registers the ``sapi5`` TTS provider plus a ``/sapi5`` chat command. The voice
is resolved in this order:

1. the per-call ``voice`` (Hermes passes ``tts.voice`` from config.yaml),
2. the plugin setting ``voice`` (Desktop: Settings ▸ Plugins ▸ SAPI5,
   CLI: ``hermes plugins config sapi5``, chat: ``/sapi5 use <name>``),
3. the Windows default voice.

Audio is written as 16-bit PCM WAV by System.Speech; when a platform wants an
Opus voice bubble, Hermes converts it with ffmpeg itself (``voice_compatible``).
"""

from __future__ import annotations

import json
import logging
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional

from agent.tts_provider import TTSProvider

logger = logging.getLogger(__name__)

_HERE = Path(__file__).resolve().parent
_SPEAK_PS1 = _HERE / "speak.ps1"
_VOICES_PS1 = _HERE / "voices.ps1"

# Keep the console window from flashing when Hermes runs headless (desktop/gateway).
_CREATE_NO_WINDOW = 0x08000000 if os.name == "nt" else 0

_PS_EXE: Optional[str] = None


def _powershell() -> Optional[str]:
    """Path to Windows PowerShell once, or None when the host has no PowerShell."""
    global _PS_EXE
    if _PS_EXE is None:
        _PS_EXE = shutil.which("powershell") or shutil.which("pwsh") or ""
    return _PS_EXE or None


def _run_ps(script: Path, *args: str, timeout: int = 300) -> subprocess.CompletedProcess:
    """Run one of the plugin's PowerShell helpers; raises only on spawn/timeout."""
    exe = _powershell()
    if not exe:
        raise RuntimeError("sapi5: PowerShell was not found on PATH")
    cmd = [exe, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(script), *args]
    return subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        creationflags=_CREATE_NO_WINDOW,
    )


class Sapi5Provider(TTSProvider):
    """TTSProvider backed by the SAPI5 voices already installed in Windows."""

    def __init__(self, ctx: Any = None) -> None:
        self._ctx = ctx
        self._voices_cache: Optional[List[Dict[str, Any]]] = None

    @property
    def name(self) -> str:
        return "sapi5"

    @property
    def display_name(self) -> str:
        return "Windows SAPI5 (offline)"

    def is_available(self) -> bool:
        return os.name == "nt" and _powershell() is not None and _SPEAK_PS1.is_file()

    def list_voices(self) -> List[Dict[str, Any]]:
        if self._voices_cache is not None:
            return self._voices_cache
        if not self.is_available():
            return []
        try:
            proc = _run_ps(_VOICES_PS1, timeout=90)
        except Exception:  # never raise from a picker paint
            logger.debug("sapi5: voice listing failed", exc_info=True)
            return []
        if proc.returncode != 0:
            logger.warning("sapi5: voice listing failed: %s", (proc.stderr or "").strip()[:400])
            return []
        raw = (proc.stdout or "").strip()
        if not raw:
            return []
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            logger.warning("sapi5: unparsable voice listing: %s", raw[:200])
            return []
        if isinstance(data, dict):
            data = [data]
        voices: List[Dict[str, Any]] = []
        for item in data:
            if not isinstance(item, dict):
                continue
            name = str(item.get("name") or "").strip()
            if not name:
                continue
            culture = str(item.get("culture") or "").strip()
            gender = str(item.get("gender") or "").strip()
            voices.append({
                "id": name,
                "display": f"{name} [{culture}]" if culture else name,
                "language": culture or None,
                "gender": gender.lower() or None,
            })
        self._voices_cache = voices
        return voices

    @property
    def voice_compatible(self) -> bool:
        # WAV in, Hermes converts to Opus for voice bubbles when ffmpeg exists.
        return True

    # -- settings -----------------------------------------------------------

    def _setting(self, key: str, default: Any = None) -> Any:
        if self._ctx is None:
            return default
        try:
            value = self._ctx.get_config(key, default)
        except Exception:
            return default
        return default if value is None or value == "" else value

    def _resolve_voice(self, voice: Optional[str]) -> Optional[str]:
        if isinstance(voice, str) and voice.strip():
            return voice.strip()
        configured = self._setting("voice")
        if configured:
            return str(configured).strip()
        # Nothing saved yet: fall back to the first installed voice (the picker's
        # default, normally Microsoft Irina Desktop) so speech is never silent.
        voices = self.list_voices()
        return voices[0]["id"] if voices else None

    def _resolve_speed(self, speed: Optional[float]) -> float:
        value: Any = speed
        if value is None:
            value = self._setting("speed", 1.0)
        try:
            value = float(value)
        except (TypeError, ValueError):
            return 1.0
        return max(0.5, min(2.0, value))

    # -- synthesis ----------------------------------------------------------

    def synthesize(
        self,
        text: str,
        output_path: str,
        *,
        voice: Optional[str] = None,
        model: Optional[str] = None,
        speed: Optional[float] = None,
        format: str = "mp3",
        **extra: Any,
    ) -> str:
        if not isinstance(text, str) or not text.strip():
            raise ValueError("sapi5: nothing to say (empty text)")

        out = Path(output_path)
        if out.suffix.lower() != ".wav":
            out = out.with_suffix(".wav")
        out.parent.mkdir(parents=True, exist_ok=True)

        resolved_voice = self._resolve_voice(voice)
        resolved_speed = self._resolve_speed(speed)

        workdir = Path(tempfile.mkdtemp(prefix="hermes-sapi5-"))
        text_path = workdir / "text.txt"
        try:
            text_path.write_text(text, encoding="utf-8")
            args = ["-TextPath", str(text_path), "-OutPath", str(out), "-Speed", f"{resolved_speed:.3f}"]
            if resolved_voice:
                args += ["-Voice", resolved_voice]
            proc = _run_ps(_SPEAK_PS1, *args, timeout=600)
            if proc.returncode != 0:
                detail = (proc.stderr or proc.stdout or "").strip()
                raise RuntimeError(f"sapi5: {detail[-800:] or f'PowerShell exited {proc.returncode}'}")
            if not out.is_file() or out.stat().st_size <= 44:
                raise RuntimeError("sapi5: synthesis produced no audio")
            logger.info("sapi5: wrote %s (%s bytes, voice=%s)", out, out.stat().st_size, resolved_voice or "default")
            return str(out)
        finally:
            shutil.rmtree(workdir, ignore_errors=True)


def _make_command(provider: Sapi5Provider, ctx: Any):
    """``/sapi5`` — list the installed voices or pick one (persisted plugin setting)."""

    def handler(raw_args: str) -> str:
        args = (raw_args or "").strip()
        voices = provider.list_voices()
        if not voices:
            return "SAPI5: no enabled Windows voices found (is System.Speech available?)."

        current = provider._setting("voice", "")
        lowered = args.lower()

        if not args or lowered in {"list", "ls", "voices"}:
            lines = [f"SAPI5 voices ({len(voices)}):"]
            for index, item in enumerate(voices, start=1):
                mark = "  <- current" if item["id"] == current else ""
                lines.append(f"{index:2d}. {item['id']}{mark}")
            lines.append("Pick one with: /sapi5 use <number or name>")
            return "\n".join(lines)

        if lowered in {"current", "show"}:
            stored = provider._setting("voice", "")
            effective = provider._resolve_voice(None)
            suffix = "" if stored else " (default)"
            return f"SAPI5 voice: {effective or '(Windows default)'}{suffix}"

        target = args
        if lowered.startswith("use "):
            target = args[4:].strip()
        elif lowered.startswith("voice "):
            target = args[6:].strip()
        if not target:
            return "Usage: /sapi5 [list | current | use <number or name>]"

        chosen: Optional[str] = None
        if target.isdigit():
            index = int(target)
            if 1 <= index <= len(voices):
                chosen = voices[index - 1]["id"]
        if chosen is None:
            for item in voices:
                if item["id"].lower() == target.lower():
                    chosen = item["id"]
                    break
        if chosen is None:
            needle = target.lower()
            matches = [item["id"] for item in voices if needle in item["id"].lower()]
            if len(matches) == 1:
                chosen = matches[0]
            elif len(matches) > 1:
                return "Several voices match: " + ", ".join(matches[:12])
        if chosen is None:
            return f"No installed SAPI5 voice matches {target!r}. Run /sapi5 list."

        ctx.set_config("voice", chosen)
        return f"SAPI5 voice set to: {chosen}"

    return handler


def register(ctx) -> None:
    provider = Sapi5Provider(ctx)
    ctx.register_tts_provider(provider)
    ctx.register_command(
        "sapi5",
        _make_command(provider, ctx),
        description="List or choose the Windows SAPI5 voice used for speech.",
        args_hint="[list|current|use <number or name>]",
    )
    logger.debug("sapi5: provider + /sapi5 command registered")
