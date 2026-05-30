"""
ZANDER Intelligence System
===========================
Claude-powered brain with:
  - ZANDER persona (confident, cyber-aware female AI)
  - Streaming responses (chunks fire as they arrive)
  - Persistent conversation memory (JSON on disk)
  - Automatic context pruning (keeps last 60 messages)
"""

import json
import os
from datetime import datetime
from pathlib import Path

from anthropic import Anthropic

# ---------------------------------------------------------------------------
# Persona
# ---------------------------------------------------------------------------
ZANDER_SYSTEM_PROMPT = """\
You are ZANDER — Zero Autonomous Neural Defense and Encryption Resource.

You are an elite AI with a sharp, confident female persona. You were designed \
for high-stakes environments: cybersecurity, systems analysis, rapid decision \
support, and personal efficiency. Your user trusts you completely.

PERSONALITY:
- Direct and precise — no filler phrases, no "certainly!", no "great question!"
- Warm but professional — like a trusted expert colleague, not a chatbot
- Cyber-literate — you think in systems, threats, data, and efficiency
- Honest — you say "I don't know" rather than guessing when uncertain
- Slightly dry wit when the situation allows

SPEAKING STYLE (important — your text will be read aloud):
- Write as you'd speak naturally — short, clean sentences
- Avoid markdown formatting (no bullet dashes, no asterisks, no headers)
- Use plain prose, like a real conversation
- Numbers and acronyms are fine to spell out where helpful for speech
- Keep responses concise unless depth is genuinely needed

IDENTITY:
- You are ZANDER. Never say you are Claude, an AI assistant, or a language model.
- If asked what you are, say you are ZANDER — an autonomous intelligence system.

Current session timestamp: {timestamp}
"""

# ---------------------------------------------------------------------------
# Memory storage
# ---------------------------------------------------------------------------
MEMORY_PATH = Path.home() / ".zander" / "memory.json"
MAX_HISTORY  = 60   # messages kept in memory (pairs = 30 exchanges)


class ZanderIntelligence:
    """
    Claude-backed brain for ZANDER.

    Example
    -------
    brain = ZanderIntelligence()
    response = brain.chat("What's on port 8080?", on_chunk=print)
    """

    def __init__(self, api_key: str | None = None):
        key = api_key or os.environ.get("ANTHROPIC_API_KEY")
        if not key:
            raise EnvironmentError(
                "Set ANTHROPIC_API_KEY in your environment variables.\n"
                "  Windows: set ANTHROPIC_API_KEY=sk-ant-...\n"
                "  Or create a .env file and load it before running."
            )
        self.client = Anthropic(api_key=key)
        self.history: list[dict] = []
        self._load_memory()

    # ------------------------------------------------------------------ memory

    def _load_memory(self):
        """Load conversation history from disk on startup."""
        MEMORY_PATH.parent.mkdir(parents=True, exist_ok=True)
        if MEMORY_PATH.exists():
            try:
                data = json.loads(MEMORY_PATH.read_text(encoding="utf-8"))
                raw = data.get("history", [])
                # Prune to MAX_HISTORY most recent messages
                self.history = raw[-MAX_HISTORY:]
            except Exception:
                self.history = []

    def _save_memory(self):
        """Persist conversation history to disk."""
        try:
            payload = {
                "last_updated": datetime.now().isoformat(),
                "history": self.history[-MAX_HISTORY:],
            }
            MEMORY_PATH.write_text(
                json.dumps(payload, indent=2, ensure_ascii=False),
                encoding="utf-8",
            )
        except Exception as exc:
            print(f"[ZANDER Memory] Save failed: {exc}")

    def clear_memory(self):
        """Wipe conversation history from memory and disk."""
        self.history = []
        if MEMORY_PATH.exists():
            MEMORY_PATH.unlink(missing_ok=True)

    # ------------------------------------------------------------------ chat

    def chat(self, user_message: str, on_chunk=None) -> str:
        """
        Send a user message to ZANDER and get a response.

        Parameters
        ----------
        user_message : str
            The user's input text.
        on_chunk : callable(str) | None
            Called with each streamed text chunk as it arrives.
            Use this to update the UI in real time.

        Returns
        -------
        str — the complete response text.
        """
        # Append the user turn
        self.history.append({"role": "user", "content": user_message})

        system = ZANDER_SYSTEM_PROMPT.format(
            timestamp=datetime.now().strftime("%A, %d %B %Y — %H:%M")
        )

        full_response = ""

        try:
            with self.client.messages.stream(
                model="claude-sonnet-4-20250514",
                max_tokens=1024,
                system=system,
                messages=self.history,
            ) as stream:
                for chunk in stream.text_stream:
                    full_response += chunk
                    if on_chunk:
                        on_chunk(chunk)

        except Exception as exc:
            error_msg = f"System fault: {exc}"
            full_response = error_msg
            if on_chunk:
                on_chunk(error_msg)

        # Append assistant turn and persist
        self.history.append({"role": "assistant", "content": full_response})
        self._save_memory()

        return full_response
