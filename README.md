# Speaker-Text Converter

**Dictation + natural voice reader powered by Deepgram — no AI brain.**

Speak and your words become text (Nova-3). Paste text and it reads aloud in a natural voice (Aura-2). A note-taker and reader in one tool.

## What It Does

- **Dictation mode** — speak into your mic, Deepgram Nova-3 transcribes in real time, text accumulates in a copyable buffer
- **Reader mode** — paste text from anywhere (articles, emails, docs), Deepgram Aura-2 reads it back in a natural voice
- **No AI brain** — no LLM, no conversation, no Claude — just pure transcription and reading
- **Same Deepgram account** you already use for Voice Coder and Voice-to-Text

## Quick Start

```powershell
# 1. Place folder at:
cd C:\Users\HP\TechSentials-Cowork\speaker-text-converter

# 2. Create venv with Python 3.13
py -3.13 -m venv venv
venv\Scripts\activate

# 3. Install dependencies
pip install -r requirements.txt

# 4. Set up your Deepgram key
copy .env.example .env
# Edit .env and paste your key from console.deepgram.com

# 5. Launch
python speaker_text_converter.py
```

Or just double-click **`Speaker-Text-Converter.bat`**.

## Controls

| Key | Action |
|-----|--------|
| **M** | Mute / unmute microphone |
| **P** | Pause / resume transcription |
| **C** | Copy transcript buffer to clipboard |
| **V** | Paste clipboard text + read it aloud (Aura-2 TTS) |
| **R** | Re-read the full buffer aloud |
| **S** | Stop reading mid-sentence |
| **X** | Clear the transcript buffer |
| **Q** | Quit (auto-copies buffer to clipboard) |

## Voice Selection

Your favorite Deepgram voices, via command-line flags:

```powershell
python speaker_text_converter.py --voice thalia       # default
python speaker_text_converter.py --voice andromeda
python speaker_text_converter.py --voice helena
```

List all available voices:
```powershell
python speaker_text_converter.py --list-voices
```

## Text Capacity

The buffer has no practical limit. Paste articles, emails, multi-page documents — it handles them. TTS reads in paragraph/sentence chunks so you can stop anytime with S.

## Tech Stack

| Component | Service | Where |
|-----------|---------|-------|
| Speech-to-text | Deepgram Nova-3 | Cloud |
| Text-to-speech | Deepgram Aura-2 | Cloud |
| Audio capture | sounddevice | Local |
| Clipboard | pyperclip | Local |
| Keyboard | msvcrt | Local |
| AI Brain | **None** | — |

## Lessons Applied (from Voice Coder & Voice-to-Text)

- Python 3.13 target — 3.14 lacks pre-built wheels for some deps
- `deepgram-sdk>=3,<4` — v7 breaks the v3 API
- `sounddevice` over PyAudio for broader compatibility
- 16000 Hz for STT input / 24000 Hz for TTS output
- `msvcrt.kbhit()` buffer drain prevents paste from triggering controls
- `.bat` launcher uses `py -3.13` and `cd /d "%~dp0"`
- UTF-8 encoding for `.env` (no BOM)

## TechSentials Voice Tools Suite

| Tool | What It Does | Cloud | AI Brain |
|------|-------------|-------|----------|
| **Voice Coder** | Two-way voice + AI assistant | Deepgram + Claude | Yes |
| **Voice-to-Text** | Cloud STT dictation | Deepgram Nova-3 | No |
| **Speaker-Text Converter** | Dictation + voice reader | Deepgram Nova-3 + Aura-2 | No |
