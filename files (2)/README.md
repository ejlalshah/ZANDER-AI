# ZANDER
### Zero Autonomous Neural Defense and Encryption Resource

A cyberpunk-themed personal AI assistant powered by Claude, with a natural female voice.

---

## Setup (Windows)

### 1 — Install Python dependencies

```cmd
pip install -r requirements.txt
```

> **Note:** If you're on a slow connection, `edge-tts` is small (~1 MB).
> `pygame` and `PyQt6` are larger but install from PyPI without issues.

### 2 — Set your Anthropic API key

**Option A — environment variable (recommended)**
```cmd
set ANTHROPIC_API_KEY=sk-ant-your-key-here
```

**Option B — .env file** (create in the ZANDER folder)
```
ANTHROPIC_API_KEY=sk-ant-your-key-here
```
ZANDER reads this automatically on startup.

Get your key at: https://console.anthropic.com

### 3 — Run ZANDER

```cmd
python zander_main.py
```

---

## Features

| Feature | Details |
|---|---|
| Voice | Microsoft Aria Neural — sounds like a real person |
| Brain | Claude Sonnet via streaming API |
| Memory | Persistent JSON at `~/.zander/memory.json` |
| UI | PyQt6 cyberpunk red theme |
| Waveform | Animated equalizer bars (idle + speaking modes) |

---

## File Structure

```
ZANDER/
├── zander_main.py          # Entry point — run this
├── zander_ui.py            # PyQt6 interface
├── zander_intelligence.py  # Claude API + memory
├── zander_voice.py         # edge-tts voice synthesis
├── requirements.txt        # pip dependencies
└── .env                    # (create this) API key
```

---

## Customization

### Change the voice
In `zander_voice.py`, change `VOICE`:
- `en-US-AriaNeural` — confident, natural (default)
- `en-US-JennyNeural` — warmer, friendlier
- `en-GB-SoniaNeural` — British accent
- `en-AU-NatashaNeural` — Australian accent

Run `edge-tts --list-voices` to see all 300+ options.

### Adjust speaking style
In `zander_voice.py`:
- `RATE` — speed: `"-10%"` slower, `"+10%"` faster
- `PITCH` — tone: `"+5Hz"` higher, `"-5Hz"` lower

### Change ZANDER's personality
Edit the `ZANDER_SYSTEM_PROMPT` in `zander_intelligence.py`.

---

## Troubleshooting

**No sound?**
- Make sure pygame installed correctly: `python -c "import pygame; print(pygame.version.ver)"`
- Check Windows audio output is working

**API errors?**
- Verify your API key: `echo %ANTHROPIC_API_KEY%`
- Check https://status.anthropic.com

**Window doesn't open?**
- Verify PyQt6: `python -c "from PyQt6.QtWidgets import QApplication"`
- On some systems: `pip install PyQt6 --force-reinstall`
