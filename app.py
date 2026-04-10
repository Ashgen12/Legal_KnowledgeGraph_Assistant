import os
import tempfile
import uuid
import json
import shutil
import subprocess
import time
import wave
from typing import Optional

import chainlit as cl
import httpx

try:
    import google.generativeai as genai
except ImportError:  # pragma: no cover
    genai = None


BACKEND_URL = os.getenv("BACKEND_URL", "http://localhost:8000")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-pro")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")

AUDIO_BUFFER_KEY = "audio_buffer"
AUDIO_MIME_KEY = "audio_mime_type"
TRACE_STORE_KEY = "trace_store"

_gemini_model = None
_gemini_configured = False

STARTER_QUESTIONS = [
    (
        "Current version of Section 58",
        "What is the current version of Section 58?",
    ),
    (
        "Amendments affecting Section 58",
        "What amendments affected Section 58?",
    ),
    (
        "Rules applicable under Section 3",
        "Which rules are applicable under Section 3?",
    ),
    (
        "Explain Section 10A with context",
        "Explain Section 10A with context.",
    ),
]


def _get_gemini_model():
    global _gemini_model
    global _gemini_configured

    if _gemini_model is not None:
        return _gemini_model

    if not genai or not GEMINI_API_KEY:
        return None

    if not _gemini_configured:
        genai.configure(api_key=GEMINI_API_KEY)
        _gemini_configured = True

    _gemini_model = genai.GenerativeModel(GEMINI_MODEL)
    return _gemini_model


def _mime_to_suffix(mime_type: str) -> str:
    normalized = (mime_type or "").split(";", 1)[0].strip().lower()

    mapping = {
        "audio/webm": ".webm",
        "audio/wav": ".wav",
        "audio/x-wav": ".wav",
        "audio/mpeg": ".mp3",
        "audio/mp3": ".mp3",
        "audio/ogg": ".ogg",
        "audio/mp4": ".m4a",
        "audio/pcm": ".pcm",
        "pcm16": ".pcm",
    }
    return mapping.get(normalized, ".webm")


def _normalize_mime_type(mime_type: str) -> str:
    normalized = (mime_type or "").split(";", 1)[0].strip().lower()
    alias_map = {
        "pcm16": "audio/pcm",
        "audio/pcm16": "audio/pcm",
        "audio/l16": "audio/pcm",
        "audio/raw": "audio/pcm",
    }
    normalized = alias_map.get(normalized, normalized)
    return normalized or "audio/webm"


def _extract_response_text(response) -> str:
    text = (getattr(response, "text", None) or "").strip()
    if text:
        return text

    candidates = getattr(response, "candidates", [])
    if candidates:
        parts = getattr(candidates[0].content, "parts", [])
        combined = " ".join(getattr(part, "text", "") for part in parts).strip()
        if combined:
            return combined

    return ""


def _wait_for_uploaded_file_ready(file_name: str, timeout_seconds: int = 20) -> bool:
    deadline = time.time() + timeout_seconds

    while time.time() < deadline:
        try:
            file_obj = genai.get_file(file_name)
        except Exception:
            return True

        state = getattr(file_obj, "state", None)
        state_name = str(getattr(state, "name", "") or "").upper()

        if not state_name:
            return True

        if state_name in {"FAILED", "ERROR"}:
            return False

        if state_name not in {"PROCESSING", "STATE_UNSPECIFIED"}:
            return True

        time.sleep(0.4)

    return False


def _convert_audio_to_wav(source_path: str) -> Optional[str]:
    ffmpeg_path = shutil.which("ffmpeg")
    if not ffmpeg_path:
        return None

    target_path = f"{source_path}.wav"

    try:
        subprocess.run(
            [ffmpeg_path, "-y", "-i", source_path, target_path],
            check=True,
            capture_output=True,
        )
    except Exception:
        return None

    return target_path if os.path.exists(target_path) else None


def _write_pcm16_to_wav(raw_pcm_bytes: bytes, sample_rate: int = 24000) -> Optional[str]:
    if not raw_pcm_bytes:
        return None

    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as handle:
        wav_path = handle.name

    try:
        with wave.open(wav_path, "wb") as wav_file:
            wav_file.setnchannels(1)
            wav_file.setsampwidth(2)
            wav_file.setframerate(sample_rate)
            wav_file.writeframes(raw_pcm_bytes)
        return wav_path
    except Exception:
        try:
            os.remove(wav_path)
        except Exception:
            pass
        return None


def _transcribe_audio_sync(audio_bytes: bytes, mime_type: str) -> Optional[str]:
    model = _get_gemini_model()
    if model is None:
        return None

    temp_path = None
    conversion_path = None
    pcm_wav_path = None
    last_error = None

    try:
        normalized_mime = _normalize_mime_type(mime_type)
        suffix = _mime_to_suffix(normalized_mime)
        with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as handle:
            handle.write(audio_bytes)
            temp_path = handle.name

        upload_candidates: list[tuple[str, str]] = [(temp_path, normalized_mime)]

        if normalized_mime in {"audio/webm", "audio/ogg"}:
            conversion_path = _convert_audio_to_wav(temp_path)
            if conversion_path:
                upload_candidates.insert(0, (conversion_path, "audio/wav"))

        if normalized_mime == "audio/pcm":
            pcm_wav_path = _write_pcm16_to_wav(audio_bytes, sample_rate=24000)
            if pcm_wav_path:
                upload_candidates.insert(0, (pcm_wav_path, "audio/wav"))

        for candidate_path, candidate_mime in upload_candidates:
            uploaded_file = None
            try:
                uploaded_file = genai.upload_file(path=candidate_path, mime_type=candidate_mime)

                if not _wait_for_uploaded_file_ready(uploaded_file.name):
                    continue

                response = model.generate_content(
                    [
                        "Transcribe this user speech audio exactly. Return only plain transcript text.",
                        uploaded_file,
                    ],
                    generation_config={"temperature": 0},
                )
                transcript = _extract_response_text(response).strip()
                if transcript:
                    return transcript
            except Exception as exc:
                last_error = str(exc)
            finally:
                if uploaded_file is not None:
                    try:
                        genai.delete_file(uploaded_file.name)
                    except Exception:
                        pass
    except Exception as exc:
        last_error = str(exc)
        return None
    finally:
        if temp_path and os.path.exists(temp_path):
            try:
                os.remove(temp_path)
            except Exception:
                pass

        if conversion_path and os.path.exists(conversion_path):
            try:
                os.remove(conversion_path)
            except Exception:
                pass

        if pcm_wav_path and os.path.exists(pcm_wav_path):
            try:
                os.remove(pcm_wav_path)
            except Exception:
                pass

    if last_error:
        print(f"Audio transcription failed: {last_error}")

    return None


async def _transcribe_audio(audio_bytes: bytes, mime_type: str) -> Optional[str]:
    return await cl.make_async(_transcribe_audio_sync)(audio_bytes, mime_type)


async def _ask_backend(question: str) -> Optional[dict]:
    payload = {"question": question}

    try:
        async with httpx.AsyncClient(timeout=120) as client:
            response = await client.post(f"{BACKEND_URL}/query", json=payload)

        if response.status_code != 200:
            error_text = f"Backend error {response.status_code}: {response.text}"
            await cl.Message(content=error_text).send()
            return None

        return response.json()

    except Exception as exc:
        error_text = f"Could not reach backend at {BACKEND_URL}. Error: {exc}"
        await cl.Message(content=error_text).send()
        return None


def _format_trace(trace: dict) -> str:
    cypher = trace.get("cypher", "")
    params = trace.get("parameters", {})
    records = trace.get("records", [])
    preview = records[:3]

    return (
        "Execution trace\n"
        f"Query type: {trace.get('query_type')}\n\n"
        "Cypher:\n"
        f"{cypher}\n\n"
        "Parameters:\n"
        f"{json.dumps(params, indent=2, ensure_ascii=True)}\n\n"
        f"Record count: {len(records)}\n"
        f"Record preview: {json.dumps(preview, indent=2, ensure_ascii=True)}"
    )


def _store_trace(trace: dict) -> str:
    trace_store = cl.user_session.get(TRACE_STORE_KEY)
    if not isinstance(trace_store, dict):
        trace_store = {}

    trace_id = str(uuid.uuid4())
    trace_store[trace_id] = trace

    if len(trace_store) > 50:
        overflow = len(trace_store) - 50
        for key in list(trace_store.keys())[:overflow]:
            trace_store.pop(key, None)

    cl.user_session.set(TRACE_STORE_KEY, trace_store)
    return trace_id


async def _send_answer(body: dict) -> None:
    citations = body.get("citations", [])
    citation_block = "\n".join(f"- {item}" for item in citations) if citations else "- None"
    trace = body.get("trace") or {}

    actions = None
    if trace:
        trace_id = _store_trace(trace)
        actions = [
            cl.Action(
                name="show_trace",
                payload={"trace_id": trace_id},
                label="Show Trace",
                tooltip="Show Cypher, parameters, and record preview",
            )
        ]

    await cl.Message(
        content=(
            f"{body.get('answer', 'No answer generated.')}\n\n"
            f"Citations:\n{citation_block}"
        ),
        actions=actions,
    ).send()


async def _handle_question(question: str) -> None:
    clean_question = (question or "").strip()
    if not clean_question:
        await cl.Message(content="Please enter a question.").send()
        return

    async with cl.Step(
        name="Knowledge Graph Agent",
        type="tool",
        show_input=False,
        default_open=False,
    ) as step:
        step.input = clean_question
        body = await _ask_backend(clean_question)
        if body is None:
            step.output = "Backend request failed."
            return

        step.output = f"Processed as {body.get('query_type', 'unknown')}"

    if body is None:
        return
    await _send_answer(body)


@cl.set_starters
async def set_starters() -> list[cl.Starter]:
    return [
        cl.Starter(label=label, message=message)
        for label, message in STARTER_QUESTIONS
    ]


@cl.on_chat_start
async def on_chat_start() -> None:
    cl.user_session.set(AUDIO_BUFFER_KEY, bytearray())
    cl.user_session.set(AUDIO_MIME_KEY, "audio/webm")
    cl.user_session.set(TRACE_STORE_KEY, {})


@cl.on_message
async def on_message(message: cl.Message) -> None:
    await _handle_question(message.content)


@cl.action_callback("show_trace")
async def on_show_trace(action: cl.Action) -> None:
    payload = action.payload or {}
    trace_id = payload.get("trace_id")

    trace_store = cl.user_session.get(TRACE_STORE_KEY)
    if not isinstance(trace_store, dict):
        trace_store = {}

    trace = trace_store.get(trace_id)
    if not trace:
        await cl.Message(content="Trace data is no longer available for this response.").send()
        await action.remove()
        return

    await cl.Message(content=f"```text\n{_format_trace(trace)}\n```").send()
    await action.remove()


@cl.on_audio_start
async def on_audio_start() -> bool:
    cl.user_session.set(AUDIO_BUFFER_KEY, bytearray())
    cl.user_session.set(AUDIO_MIME_KEY, "audio/webm")

    if _get_gemini_model() is None:
        await cl.Message(
            content=(
                "Microphone is unavailable because speech transcription is not configured. "
                "Please set GEMINI_API_KEY and try again."
            )
        ).send()
        return False

    return True

@cl.on_audio_chunk
async def on_audio_chunk(chunk: cl.InputAudioChunk) -> None:
    audio_buffer = cl.user_session.get(AUDIO_BUFFER_KEY)
    if chunk.isStart or not isinstance(audio_buffer, bytearray):
        audio_buffer = bytearray()

    audio_buffer.extend(chunk.data)
    cl.user_session.set(AUDIO_BUFFER_KEY, audio_buffer)
    cl.user_session.set(AUDIO_MIME_KEY, chunk.mimeType or "audio/webm")


@cl.on_audio_end
async def on_audio_end() -> None:
    audio_buffer = cl.user_session.get(AUDIO_BUFFER_KEY)
    mime_type = cl.user_session.get(AUDIO_MIME_KEY) or "audio/webm"

    cl.user_session.set(AUDIO_BUFFER_KEY, bytearray())

    if not isinstance(audio_buffer, bytearray) or len(audio_buffer) == 0:
        await cl.Message(content="I could not capture audio. Please try again.").send()
        return

    transcript = await _transcribe_audio(bytes(audio_buffer), mime_type)
    if not transcript:
        await cl.Message(
            content=(
                "I could not transcribe your audio. "
                "Please allow microphone access and try again."
            )
        ).send()
        return

    await cl.Message(content=f"You said: {transcript}").send()
    await _handle_question(transcript)
