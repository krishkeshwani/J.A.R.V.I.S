"""JARVIS voice: free / open-source text-to-speech with automatic fallback.

Order tried for every line:
  1. VoiceStudio  - local open-source engine (same one Margin Club uses), if it is running
  2. edge-tts     - free Microsoft neural voice (default: Andrew, same as the shorts)
  3. pyttsx3      - offline Windows voice, last resort

Settings (all optional, in config.py):
  JARVIS_VOICE       = "en-US-AndrewMultilingualNeural"   # edge-tts voice
  VOICESTUDIO_VOICE  = "default"                          # VoiceStudio voice name/id; "" disables it
  VOICESTUDIO_URL    = "http://127.0.0.1:3900"
"""
import asyncio
import json
import os
import subprocess
import tempfile
import time
import urllib.request
import wave
import winsound

try:
    import config as _cfg
except Exception:
    _cfg = None

EDGE_VOICE = getattr(_cfg, "JARVIS_VOICE", "en-US-AndrewMultilingualNeural")
VS_VOICE = getattr(_cfg, "VOICESTUDIO_VOICE", "default")
VS_URL = getattr(_cfg, "VOICESTUDIO_URL", os.environ.get("VOICESTUDIO_URL", "http://127.0.0.1:3900")).rstrip("/")
SR = 24000

_vs_checked = 0.0
_vs_up = False
_pyttsx = None


def _play_pcm(pcm: bytes) -> None:
    fd, path = tempfile.mkstemp(suffix=".wav")
    os.close(fd)
    try:
        with wave.open(path, "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR); w.writeframes(pcm)
        winsound.PlaySound(path, winsound.SND_FILENAME)
    finally:
        try:
            os.remove(path)
        except OSError:
            pass


def _voicestudio_up() -> bool:
    """Cheap check, cached for 60 s so a stopped VoiceStudio doesn't slow every line."""
    global _vs_checked, _vs_up
    if not VS_VOICE:
        return False
    if time.time() - _vs_checked > 60:
        _vs_checked = time.time()
        try:
            urllib.request.urlopen(VS_URL + "/v1/audio/voices", timeout=0.3).read()
            _vs_up = True
        except Exception:
            _vs_up = False
    return _vs_up


def _voicestudio(text: str) -> bytes:
    body = json.dumps({"model": "omnivoice", "input": text, "voice": VS_VOICE,
                       "response_format": "pcm", "speed": 1.0}).encode()
    req = urllib.request.Request(VS_URL + "/v1/audio/speech", data=body,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=120) as r:
        pcm = r.read()
    if len(pcm) < SR:
        raise RuntimeError("VoiceStudio returned no audio")
    return pcm


def _edge(text: str) -> bytes:
    import edge_tts
    import imageio_ffmpeg

    async def grab():
        audio = bytearray()
        async for ch in edge_tts.Communicate(text, EDGE_VOICE).stream():
            if ch["type"] == "audio":
                audio += ch["data"]
        return bytes(audio)

    mp3 = asyncio.run(grab())
    ff = imageio_ffmpeg.get_ffmpeg_exe()
    return subprocess.run([ff, "-v", "error", "-i", "pipe:0", "-f", "s16le", "-ac", "1", "-ar", str(SR), "pipe:1"],
                          input=mp3, capture_output=True, check=True,
                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout


def _offline(text: str) -> None:
    global _pyttsx
    import pyttsx3
    if _pyttsx is None:
        _pyttsx = pyttsx3.init()
    _pyttsx.say(text)
    _pyttsx.runAndWait()


def speak(text) -> None:
    text = str(text).strip()
    if not text:
        return
    print("JARVIS:", text)
    if _voicestudio_up():
        try:
            return _play_pcm(_voicestudio(text))
        except Exception:
            pass
    try:
        return _play_pcm(_edge(text))
    except Exception:
        pass
    _offline(text)


if __name__ == "__main__":
    import sys
    speak(" ".join(sys.argv[1:]) or "Good evening sir. All systems are online.")
