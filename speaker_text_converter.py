"""
Speaker-Text Converter — Dictation + natural voice reader
Uses Deepgram Nova-3 for real-time STT and Aura-2 for natural TTS.
No AI brain — just pure transcription and reading.

Uses async websockets (sync client has issues with Deepgram handshake).

Controls:
  M  — Mute / unmute microphone
  P  — Pause / resume transcription display
  C  — Copy full transcript buffer to clipboard
  V  — Paste clipboard text AND read it aloud via Deepgram TTS
  R  — Re-read the transcript buffer aloud
  S  — Stop TTS mid-read
  X  — Clear transcript buffer
  Q  — Quit (auto-copies buffer to clipboard)
"""

import os
import sys
import json
import time
import asyncio
import queue
import threading
import argparse
import urllib.request
import re

if sys.platform != "win32":
    print("[ERROR] This script uses msvcrt (Windows-only).")
    sys.exit(1)

import msvcrt
import numpy as np
import sounddevice as sd
import pyperclip
from dotenv import load_dotenv
import websockets

# ─── Load config ───────────────────────────────────────────────
load_dotenv()
DEEPGRAM_API_KEY = os.getenv("DEEPGRAM_API_KEY")
if not DEEPGRAM_API_KEY:
    print("[ERROR] DEEPGRAM_API_KEY not found in .env")
    print("        Copy .env.example to .env and add your key from console.deepgram.com")
    sys.exit(1)

# ─── Audio constants ──────────────────────────────────────────
STT_SAMPLE_RATE = 16000
TTS_SAMPLE_RATE = 16000
CHANNELS = 1
BLOCKSIZE = 4000

# ─── Deepgram Aura-2 voices ──────────────────────────────────
VOICES = {
    "thalia":    "aura-2-thalia-en",
    "andromeda": "aura-2-andromeda-en",
    "helena":    "aura-2-helena-en",
    "athena":    "aura-2-athena-en",
    "luna":      "aura-2-luna-en",
    "stella":    "aura-2-stella-en",
    "hera":      "aura-2-hera-en",
    "orion":     "aura-2-orion-en",
    "arcas":     "aura-2-arcas-en",
    "perseus":   "aura-2-perseus-en",
}

# ─── State ─────────────────────────────────────────────────────
muted = False
paused = False
running = True
stop_tts = threading.Event()
tts_active = threading.Event()
audio_queue: asyncio.Queue = None  # set in main
transcript_lines: list = []
interim_text = ""


# ═══════════════════════════════════════════════════════════════
#  DISPLAY
# ═══════════════════════════════════════════════════════════════

def clear_line():
    sys.stdout.write("\r" + " " * 120 + "\r")
    sys.stdout.flush()


def print_status():
    mic = "MIC OFF" if muted else "MIC ON"
    mode = "PAUSED" if paused else "LISTENING"
    lines = len(transcript_lines)
    reading = " [READING]" if tts_active.is_set() else ""
    clear_line()
    sys.stdout.write(f"\r  [{mic}] [{mode}] [{lines} lines]{reading} > {interim_text}")
    sys.stdout.flush()


def print_final(text: str):
    clear_line()
    print(f"  >> {text}")
    print_status()


# ═══════════════════════════════════════════════════════════════
#  DEEPGRAM TTS (Aura-2 via REST) — runs in thread
# ═══════════════════════════════════════════════════════════════

def deepgram_speak(text: str, voice_model: str):
    """Send text to Deepgram Aura TTS, play audio back."""
    tts_active.set()
    stop_tts.clear()

    paragraphs = [p.strip() for p in text.split("\n") if p.strip()]
    if len(paragraphs) == 1 and len(paragraphs[0]) > 500:
        sentences = re.split(r'(?<=[.!?])\s+', paragraphs[0])
        paragraphs = []
        chunk = []
        for s in sentences:
            chunk.append(s)
            if len(" ".join(chunk)) > 120:
                paragraphs.append(" ".join(chunk))
                chunk = []
        if chunk:
            paragraphs.append(" ".join(chunk))

    total = len(paragraphs)

    for i, paragraph in enumerate(paragraphs):
        if stop_tts.is_set():
            break
        if not paragraph.strip():
            continue

        clear_line()
        preview = paragraph[:70] + ("..." if len(paragraph) > 70 else "")
        sys.stdout.write(f"\r  [READING {i+1}/{total}] {preview}")
        sys.stdout.flush()

        try:
            url = (
                f"https://api.deepgram.com/v1/speak"
                f"?model={voice_model}"
                f"&encoding=linear16"
                f"&sample_rate={TTS_SAMPLE_RATE}"
            )
            headers = {
                "Authorization": f"Token {DEEPGRAM_API_KEY}",
                "Content-Type": "application/json",
            }
            payload = json.dumps({"text": paragraph}).encode("utf-8")
            req = urllib.request.Request(url, data=payload, headers=headers, method="POST")
            response = urllib.request.urlopen(req, timeout=30)
            audio_bytes = response.read()

            if stop_tts.is_set():
                break

            audio_array = np.frombuffer(audio_bytes, dtype=np.int16)
            if len(audio_array) == 0:
                continue

            sd.play(audio_array, samplerate=TTS_SAMPLE_RATE)

            while sd.get_stream().active:
                if stop_tts.is_set():
                    sd.stop()
                    break
                time.sleep(0.05)

        except Exception as e:
            clear_line()
            print(f"\r  [TTS ERROR] {e}")
            break

    tts_active.clear()
    clear_line()
    if stop_tts.is_set():
        sys.stdout.write("\r  [READING STOPPED]\n")
    else:
        sys.stdout.write("\r  [READING DONE]\n")
    sys.stdout.flush()
    print_status()


def start_tts(text: str, voice_model: str):
    if tts_active.is_set():
        stop_tts.set()
        sd.stop()
        time.sleep(0.3)
    t = threading.Thread(target=deepgram_speak, args=(text, voice_model), daemon=True)
    t.start()


# ═══════════════════════════════════════════════════════════════
#  KEYBOARD (paste-proof) — runs in thread
# ═══════════════════════════════════════════════════════════════

def drain_keyboard_buffer():
    while msvcrt.kbhit():
        msvcrt.getch()


def keyboard_loop(voice_model: str):
    global muted, paused, running, transcript_lines, interim_text

    while running:
        if msvcrt.kbhit():
            try:
                raw = msvcrt.getch()
                key = raw.decode("utf-8", errors="ignore").upper()
            except Exception:
                continue

            if key == "M":
                drain_keyboard_buffer()
                muted = not muted
                clear_line()
                print(f"  ** Microphone {'MUTED' if muted else 'UNMUTED'}")
                print_status()

            elif key == "P":
                drain_keyboard_buffer()
                paused = not paused
                clear_line()
                print(f"  ** Transcription {'PAUSED' if paused else 'RESUMED'}")
                print_status()

            elif key == "C":
                drain_keyboard_buffer()
                full_text = "\n".join(transcript_lines)
                if full_text:
                    pyperclip.copy(full_text)
                    clear_line()
                    print(f"  ** Copied {len(transcript_lines)} lines to clipboard")
                else:
                    clear_line()
                    print("  ** Buffer empty — nothing to copy")
                print_status()

            elif key == "V":
                drain_keyboard_buffer()
                try:
                    clip = pyperclip.paste()
                except Exception:
                    clip = ""
                if clip and clip.strip():
                    clear_line()
                    words = len(clip.split())
                    print(f"  ** Pasted {words} words — reading aloud...")
                    for line in clip.strip().splitlines():
                        line = line.strip()
                        if line:
                            transcript_lines.append(line)
                    start_tts(clip.strip(), voice_model)
                else:
                    clear_line()
                    print("  ** Clipboard empty — nothing to paste")
                print_status()

            elif key == "R":
                drain_keyboard_buffer()
                full_text = "\n".join(transcript_lines)
                if full_text:
                    clear_line()
                    print(f"  ** Reading {len(transcript_lines)} lines aloud...")
                    start_tts(full_text, voice_model)
                else:
                    clear_line()
                    print("  ** Buffer empty — nothing to read")
                print_status()

            elif key == "S":
                drain_keyboard_buffer()
                if tts_active.is_set():
                    stop_tts.set()
                    sd.stop()
                    clear_line()
                    print("  ** Stopping reader...")
                print_status()

            elif key == "X":
                drain_keyboard_buffer()
                count = len(transcript_lines)
                transcript_lines.clear()
                interim_text = ""
                clear_line()
                print(f"  ** Cleared {count} lines from buffer")
                print_status()

            elif key == "Q":
                drain_keyboard_buffer()
                if tts_active.is_set():
                    stop_tts.set()
                    sd.stop()
                full_text = "\n".join(transcript_lines)
                if full_text:
                    pyperclip.copy(full_text)
                    clear_line()
                    print(f"\n  ** Auto-copied {len(transcript_lines)} lines to clipboard")
                running = False
        else:
            time.sleep(0.05)


# ═══════════════════════════════════════════════════════════════
#  AUDIO CALLBACK — pushes mic data to async queue via thread-safe
# ═══════════════════════════════════════════════════════════════

_sync_queue = queue.Queue()  # thread-safe bridge: sounddevice -> asyncio


def audio_callback(indata, frames, time_info, status):
    if muted:
        # Send silence to keep connection alive
        _sync_queue.put(b'\x00' * len(indata))
    else:
        _sync_queue.put(bytes(indata))


# ═══════════════════════════════════════════════════════════════
#  ASYNC CORE — websocket send/recv + audio bridge
# ═══════════════════════════════════════════════════════════════

async def audio_sender(ws):
    """Bridge audio from sync queue to async websocket."""
    loop = asyncio.get_event_loop()
    while running:
        try:
            data = await loop.run_in_executor(None, lambda: _sync_queue.get(timeout=0.5))
            await ws.send(data)
        except queue.Empty:
            continue
        except Exception:
            if running:
                break


async def transcript_receiver(ws):
    """Receive transcription results from Deepgram."""
    global interim_text
    while running:
        try:
            msg = await asyncio.wait_for(ws.recv(), timeout=0.5)
            data = json.loads(msg)

            if data.get("type") == "Results":
                channel = data.get("channel", {})
                alternatives = channel.get("alternatives", [{}])
                text = alternatives[0].get("transcript", "").strip()
                is_final = data.get("is_final", False)

                if text:
                    if is_final:
                        transcript_lines.append(text)
                        interim_text = ""
                        print_final(text)
                    else:
                        interim_text = text
                        print_status()

        except asyncio.TimeoutError:
            continue
        except websockets.exceptions.ConnectionClosed:
            if running:
                clear_line()
                print("\r  [STT] Connection closed")
            break
        except Exception as e:
            if running:
                clear_line()
                print(f"\r  [STT error] {e}")
            break


async def async_main(voice_model: str):
    """Main async loop — connect websocket, run send/recv tasks."""
    global running

    url = (
        "wss://api.deepgram.com/v1/listen"
        "?model=nova-3"
        "&language=en-US"
        "&encoding=linear16"
        f"&sample_rate={STT_SAMPLE_RATE}"
        f"&channels={CHANNELS}"
        "&smart_format=true"
        "&interim_results=true"
        "&utterance_end_ms=1500"
    )
    headers = {"Authorization": f"Token {DEEPGRAM_API_KEY}"}

    print("  Connecting to Deepgram...")

    async with websockets.connect(url, additional_headers=headers) as ws:
        print("  Connected! Speak now — your words appear below.")
        print("=" * 60)
        print()

        # Start audio capture
        stream = sd.RawInputStream(
            samplerate=STT_SAMPLE_RATE,
            blocksize=BLOCKSIZE,
            dtype="int16",
            channels=CHANNELS,
            callback=audio_callback,
        )
        stream.start()

        # Start keyboard in a thread
        kb_thread = threading.Thread(target=keyboard_loop, args=(voice_model,), daemon=True)
        kb_thread.start()

        # Run async send/recv
        sender = asyncio.create_task(audio_sender(ws))
        receiver = asyncio.create_task(transcript_receiver(ws))

        print_status()

        # Wait until Q is pressed
        while running:
            await asyncio.sleep(0.2)

        # Cleanup
        sender.cancel()
        receiver.cancel()
        stream.stop()
        stream.close()


# ═══════════════════════════════════════════════════════════════
#  MAIN
# ═══════════════════════════════════════════════════════════════

def main():
    voice_list = ", ".join(VOICES.keys())
    parser = argparse.ArgumentParser(
        description="Speaker-Text Converter — dictation + natural voice reader (Deepgram)"
    )
    parser.add_argument(
        "--voice", type=str, default="thalia",
        help=f"TTS voice name ({voice_list}). Default: thalia"
    )
    parser.add_argument(
        "--list-voices", action="store_true",
        help="List available Deepgram Aura-2 voices and exit"
    )
    args = parser.parse_args()

    if args.list_voices:
        print("\n  Available Deepgram Aura-2 voices:\n")
        for name, model in VOICES.items():
            marker = "  <- default" if name == "thalia" else ""
            print(f"    --voice {name:12s}  ({model}){marker}")
        print(f"\n  Example:  python speaker_text_converter.py --voice andromeda\n")
        sys.exit(0)

    voice_key = args.voice.lower()
    if voice_key not in VOICES:
        print(f"[ERROR] Unknown voice '{args.voice}'. Available: {voice_list}")
        sys.exit(1)
    voice_model = VOICES[voice_key]

    # Banner
    print()
    print("=" * 60)
    print("  SPEAKER-TEXT CONVERTER")
    print("  Dictation + natural voice reader")
    print("=" * 60)
    print()
    print(f"  STT      : Deepgram Nova-3 (cloud)")
    print(f"  TTS      : Deepgram Aura-2 — {voice_key} (cloud)")
    print(f"  Audio    : {STT_SAMPLE_RATE} Hz input / {TTS_SAMPLE_RATE} Hz output")
    print(f"  AI Brain : None — pure transcription + reading")
    print()
    print("  Controls:")
    print("    M — Mute / unmute microphone")
    print("    P — Pause / resume transcription")
    print("    C — Copy buffer to clipboard")
    print("    V — Paste clipboard text + read aloud")
    print("    R — Re-read buffer aloud")
    print("    S — Stop reading")
    print("    X — Clear buffer")
    print("    Q — Quit (auto-copies buffer)")
    print()
    print("=" * 60)

    # Run async main
    try:
        asyncio.run(async_main(voice_model))
    except KeyboardInterrupt:
        pass

    print()
    print("=" * 60)
    print("  Session ended.")
    if transcript_lines:
        print(f"  {len(transcript_lines)} lines saved to clipboard.")
    print("=" * 60)
    print()


if __name__ == "__main__":
    main()
