"""
ZANDER Voice System
===================
Uses Microsoft Edge TTS (edge-tts) for synthesis.
Voice: en-US-AriaNeural — a natural, confident neural voice.
Zero cost, no API key, no cloud account needed.

Why Aria over pyttsx3?
  pyttsx3 uses your OS's built-in TTS engine (robotic).
  Aria is Microsoft's production neural voice — indistinguishable
  from a real person in most contexts.
"""

import asyncio
import os
import tempfile
import threading

import pygame
import edge_tts


# ---------------------------------------------------------------------------
# Voice configuration — change these to experiment
# ---------------------------------------------------------------------------
VOICE    = "en-US-AriaNeural"   # Natural female voice
RATE     = "-4%"                # Slightly slower → sounds more deliberate
PITCH    = "+0Hz"               # Neutral pitch (raise with e.g. "+2Hz")
VOLUME   = "+0%"                # 0% = default; raise with "+10%" etc.


class ZanderVoice:
    """
    Async-backed, non-blocking TTS for ZANDER.

    Usage:
        voice = ZanderVoice()
        voice.speak("Hello, I am ZANDER.", on_done=my_callback)
        # ... your UI keeps running ...

    The speak() call returns immediately.  on_done() fires on the
    background thread when playback finishes (use Qt signals to
    marshal back to the UI thread safely).
    """

    def __init__(self):
        # pygame.mixer must be initialized before any audio ops.
        # pre_init sets better defaults before the full init call.
        pygame.mixer.pre_init(frequency=44100, size=-16, channels=2, buffer=1024)
        pygame.mixer.init()

        self._stop_flag  = threading.Event()
        self._lock       = threading.Lock()
        self._is_speaking = False

    # ------------------------------------------------------------------ props

    @property
    def is_speaking(self) -> bool:
        return self._is_speaking

    # ------------------------------------------------------------------ public

    def speak(self, text: str, on_done=None) -> threading.Thread:
        """
        Synthesize and play text in a background daemon thread.

        Parameters
        ----------
        text    : str      — what ZANDER says
        on_done : callable — called with no args when playback ends
                             (NOT guaranteed to run on the Qt thread —
                              use pyqtSignal to marshal back to the UI)

        Returns
        -------
        threading.Thread  (already started, daemon=True)
        """
        with self._lock:
            # If already speaking, stop the old utterance first
            self._stop_flag.set()

        t = threading.Thread(target=self._speak_worker,
                             args=(text, on_done),
                             daemon=True)
        t.start()
        return t

    def stop(self):
        """Immediately silence ZANDER."""
        self._stop_flag.set()
        pygame.mixer.music.stop()
        self._is_speaking = False

    # ------------------------------------------------------------------ private

    async def _synthesize(self, text: str, path: str):
        """Run edge-tts synthesis and save MP3 to path."""
        comm = edge_tts.Communicate(
            text=text,
            voice=VOICE,
            rate=RATE,
            pitch=PITCH,
            volume=VOLUME,
        )
        await comm.save(path)

    def _speak_worker(self, text: str, on_done):
        """Background thread: synthesize → play → callback."""
        self._stop_flag.clear()
        self._is_speaking = True
        tmp_path = None

        try:
            # 1. Write audio to a temp MP3 file
            with tempfile.NamedTemporaryFile(suffix=".mp3", delete=False) as f:
                tmp_path = f.name

            # 2. Synthesize (asyncio.run creates a fresh event loop per call)
            asyncio.run(self._synthesize(text, tmp_path))

            if self._stop_flag.is_set():
                return

            # 3. Load and play
            pygame.mixer.music.load(tmp_path)
            pygame.mixer.music.play()

            # 4. Wait for playback to finish, checking stop_flag regularly
            clock = pygame.time.Clock()
            while pygame.mixer.music.get_busy():
                if self._stop_flag.is_set():
                    pygame.mixer.music.stop()
                    return
                clock.tick(20)   # poll at ~20 Hz

        except Exception as exc:
            print(f"[ZANDER Voice] Error: {exc}")

        finally:
            self._is_speaking = False

            # Clean up the temp file
            if tmp_path and os.path.exists(tmp_path):
                try:
                    os.unlink(tmp_path)
                except OSError:
                    pass

            # Fire callback only if we weren't forcibly stopped
            if on_done and not self._stop_flag.is_set():
                on_done()
