"""Local voice: transcription (Parakeet v3) and synthesis (Pocket TTS), CPU only and loopback only.

The web bridge (web-bridge.py) forwards /api/stt and /api/tts here. All the VRAM stays with the text model.
"""

import base64
import ctypes
import io
import json
import os
import re
import threading
import time
import wave
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import numpy as np
import onnx_asr
import onnxruntime
from pocket_tts import TTSModel

from speech_text import numbers_to_words

# language -> (Pocket TTS name, default voice)
VOICES = {
    "it": ("italian", "giovanni"),
    "en": ("english", "alba"),
    "es": ("spanish", "lola"),
    "fr": ("french", "estelle"),
    "de": ("german", "juergen"),
    "pt": ("portuguese", "rafael"),
}
COMMON_WORDS = {
    "it": "il lo la gli che di non un una per con sono è del della nel come più questo ciao sì anche",
    "en": "the and is are you to of that it for with this what have not can be on yes hello",
    "es": "el los las que de no una por con es del como más este hola sí también pero y",
    "fr": "le les des est que de ne pas une pour avec ce dans vous je bonjour oui aussi et",
    "de": "der die das und ist nicht ein eine für mit ich du auf auch ja hallo zu den",
    "pt": "o os que de não um uma por com é do da como mais este olá sim também você",
}
COMMON_WORDS = {lang: set(words.split()) for lang, words in COMMON_WORDS.items()}

# With one thread per logical core transcription is about 5 times slower: 8 (the fast cores) is the sweet spot.
asr_options = onnxruntime.SessionOptions()
asr_options.intra_op_num_threads = 8
asr_options.add_session_config_entry("session.intra_op.allow_spinning", "0")
asr = onnx_asr.load_model("nemo-parakeet-tdt-0.6b-v3", quantization="int8", sess_options=asr_options)
asr_lock = threading.Lock()
tts_lock = threading.Lock()
tts_cache = {}


def detect_language(text, fallback="en"):
    words = re.findall(r"[^\W\d_]+", text.lower())
    scores = {lang: sum(word in common for word in words) for lang, common in COMMON_WORDS.items()}
    best = max(scores, key=scores.get)
    if not scores[best] or scores[best] == scores.get(fallback):
        return fallback
    return best


def tts_for(lang):
    if lang not in tts_cache:
        name, voice = VOICES[lang]
        model = TTSModel.load_model(language=name)
        tts_cache[lang] = (model, model.get_state_for_audio_prompt(voice))
    return tts_cache[lang]


def transcribe(wav_bytes):
    with wave.open(io.BytesIO(wav_bytes)) as audio:
        if audio.getsampwidth() != 2:
            raise ValueError("A 16-bit PCM WAV is required.")
        rate, channels = audio.getframerate(), audio.getnchannels()
        if audio.getnframes() > rate * 120:
            raise ValueError("Recording too long (2 minutes max).")
        samples = np.frombuffer(audio.readframes(audio.getnframes()), dtype="<i2").astype(np.float32) / 32768
    if channels > 1:
        samples = samples.reshape(-1, channels).mean(axis=1)
    if len(samples) < rate // 5:
        return ""
    with asr_lock:
        return asr.recognize(samples, sample_rate=rate).strip()


def synthesize(text, lang):
    with tts_lock:
        model, state = tts_for(lang)
        samples = model.generate_audio(state, text).numpy()
        rate = model.sample_rate
    pcm = (np.clip(samples, -1, 1) * 32767).astype("<i2").tobytes()
    out = io.BytesIO()
    with wave.open(out, "wb") as audio:
        audio.setnchannels(1)
        audio.setsampwidth(2)
        audio.setframerate(rate)
        audio.writeframes(pcm)
    return out.getvalue()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass  # no text or audio in the logs

    def reply(self, status, data, content_type="application/json"):
        if isinstance(data, dict):
            data = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        self.reply(200, {"status": "ok"})

    def do_POST(self):
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 8_000_000:
                return self.reply(413, {"error": "Request too large"})
            body = json.loads(self.rfile.read(length))
            if self.path == "/stt":
                if body.get("diag"):
                    print(time.strftime("%H:%M:%S"), "mic", str(body["diag"])[:500], flush=True)
                if not body.get("audio"):
                    return self.reply(200, {"text": "", "lang": "it"})
                text = transcribe(base64.b64decode(body["audio"]))
                return self.reply(200, {"text": text, "lang": detect_language(text)})
            if self.path == "/tts":
                text = str(body.get("text", "")).strip()[:600]
                if not text:
                    return self.reply(400, {"error": "Empty text"})
                lang = body.get("lang") if body.get("lang") in VOICES else "it"
                lang = detect_language(text, lang)
                return self.reply(200, synthesize(numbers_to_words(text, lang), lang), "audio/wav")
            self.reply(404, {"error": "Not found"})
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as exc:
            self.reply(500, {"error": str(exc)[:300]})


if __name__ == "__main__":
    # Qwen has priority: if the CPU is contended, the voice waits.
    if os.name == "nt":
        kernel32 = ctypes.windll.kernel32
        kernel32.GetCurrentProcess.restype = ctypes.c_void_p
        kernel32.SetPriorityClass(ctypes.c_void_p(kernel32.GetCurrentProcess()), 0x4000)  # BELOW_NORMAL
    tts_for("it")
    tts_for("en")
    print("Voice ready on http://127.0.0.1:8091", flush=True)
    ThreadingHTTPServer(("127.0.0.1", 8091), Handler).serve_forever()
