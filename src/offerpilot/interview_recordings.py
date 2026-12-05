from __future__ import annotations

# 面试录音：上传存储 + OpenAI 兼容 ASR 转写。
# 上传边界见 interview_recordings_contracts.py；转写为后台线程任务，状态落库，
# 由 API 轮询读取。录音文件保存在 <data_dir>/interview-recordings/ 下。

import hashlib
import json
import re
import shutil
import subprocess  # noqa: S404 - 仅以受控参数调用 ffmpeg/ffprobe
import tempfile
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable
from uuid import uuid4

import httpx

from offerpilot.interview_recordings_contracts import (
    ACCEPTED_RECORDING_SUFFIX,
    INTERVIEW_RECORDING_DIRNAME,
    MAX_RECORDING_BYTES,
    InterviewRecordingError,
)
from offerpilot.repositories.interview_recordings import (
    InterviewRecordingsRepository,
    RecordingCreate,
    TranscriptResult,
    recording_json,
)

_SHA = re.compile(r"^[0-9a-f]{64}\Z")
_SAFE_SUFFIX = re.compile(r"^[. A-Za-z0-9_\u4e00-\u9fff-]{1,120}\Z")


def ffmpeg_available() -> bool:
    return shutil.which("ffmpeg") is not None and shutil.which("ffprobe") is not None


def _safe_filename(name: str) -> str:
    name = (name or "recording").strip()
    if _SAFE_SUFFIX.fullmatch(name):
        return name
    suffix = Path(name).suffix.lower()
    if suffix in ACCEPTED_RECORDING_SUFFIX:
        return f"recording{suffix}"
    return "recording.bin"


class InterviewRecordingStore:
    """录音文件的受信存储边界：校验、去重落盘、路径解析带符号链接防护。"""

    def __init__(self, session_factory, data_dir: Path):  # type: ignore[no-untyped-def]
        self._session_factory = session_factory
        self._root = Path(data_dir) / INTERVIEW_RECORDING_DIRNAME
        self._root.mkdir(parents=True, exist_ok=True)

    def _resolve(self, sha256: str, recording_id: int) -> Path | None:
        if not _SHA.fullmatch(str(sha256 or "")):
            return None
        root = self._root.resolve()
        candidate = root / f"{recording_id}_{sha256[:16]}"
        if not candidate.is_file():
            return None
        try:
            resolved = candidate.resolve()
            if root not in resolved.parents:
                return None
        except OSError:
            return None
        return candidate

    def upload(
        self,
        content: bytes,
        *,
        application_id: int | None,
        event_id: int | None,
        filename: str,
        mime_type: str,
        note_id: int | None = None,
    ) -> dict[str, Any]:
        if not content:
            raise InterviewRecordingError("recording_empty")
        if len(content) > MAX_RECORDING_BYTES:
            raise InterviewRecordingError("recording_too_large")
        suffix = Path(filename or "").suffix.lower()
        if suffix not in ACCEPTED_RECORDING_SUFFIX:
            raise InterviewRecordingError("recording_format_unsupported")
        digest = hashlib.sha256(content).hexdigest()
        repository = InterviewRecordingsRepository(self._session_factory)
        recording = repository.create(RecordingCreate(application_id, event_id, _safe_filename(filename or "recording.bin"), (mime_type or "")[:120], len(content), digest))
        target = self._root / f"{recording.id}_{digest[:16]}"
        try:
            if not target.exists():
                self._write_atomic(target, content)
        except Exception:
            repository.delete(recording.id)
            raise
        return recording_json(recording)

    def upload_from_path(
        self,
        temp_path: Path,
        *,
        size_bytes: int,
        sha256: str,
        application_id: int | None,
        event_id: int | None,
        filename: str,
        mime_type: str,
        note_id: int | None = None,
    ) -> dict[str, Any]:
        try:
            if size_bytes <= 0:
                raise InterviewRecordingError("recording_empty")
            if size_bytes > MAX_RECORDING_BYTES:
                raise InterviewRecordingError("recording_too_large")
            suffix = Path(filename or "").suffix.lower()
            if suffix not in ACCEPTED_RECORDING_SUFFIX:
                raise InterviewRecordingError("recording_format_unsupported")
            repository = InterviewRecordingsRepository(self._session_factory)
            recording = repository.create(
                RecordingCreate(
                    application_id=application_id,
                    application_event_id=event_id,
                    filename=_safe_filename(filename or "recording.bin"),
                    mime_type=(mime_type or "")[:120],
                    size_bytes=size_bytes,
                    sha256=sha256,
                )
            )
            target = self._root / f"{recording.id}_{sha256[:16]}"
            try:
                if target.exists():
                    temp_path.unlink(missing_ok=True)
                else:
                    temp_path.replace(target)
            except Exception:
                repository.delete(recording.id)
                raise
            return recording_json(recording)
        finally:
            if temp_path.exists():
                try:
                    temp_path.unlink(missing_ok=True)
                except OSError:
                    pass

    def upload_file(
        self,
        file: Any,
        *,
        application_id: int | None,
        event_id: int | None,
        filename: str,
        mime_type: str,
    ) -> dict[str, Any]:
        temp_path = self._root / f".upload-{uuid4().hex}.tmp"
        size = 0
        digest = hashlib.sha256()
        try:
            with temp_path.open("wb") as out:
                while True:
                    chunk = file.read(1024 * 1024)
                    if not chunk:
                        break
                    size += len(chunk)
                    if size > MAX_RECORDING_BYTES:
                        raise InterviewRecordingError("recording_too_large")
                    digest.update(chunk)
                    out.write(chunk)
        except Exception:
            temp_path.unlink(missing_ok=True)
            raise
        return self.upload_from_path(
            temp_path,
            size_bytes=size,
            sha256=digest.hexdigest(),
            application_id=application_id,
            event_id=event_id,
            filename=filename,
            mime_type=mime_type,
        )

    def _write_atomic(self, target: Path, content: bytes) -> None:
        temp = target.with_name(f".{target.name}.{uuid4().hex}.tmp")
        try:
            temp.write_bytes(content)
            temp.replace(target)
        except Exception:
            temp.unlink(missing_ok=True)
            raise

    def delete(self, recording_id: int) -> None:
        repository = InterviewRecordingsRepository(self._session_factory)
        recording = repository.get(recording_id)
        if recording is None:
            raise InterviewRecordingError("recording_not_found")
        repository.delete(recording_id)
        path = self._resolve(recording.sha256, recording.id)
        if path is not None:
            try:
                path.unlink(missing_ok=True)
            except OSError:
                pass

    def resolve_path(self, recording_id: int) -> Path:
        repository = InterviewRecordingsRepository(self._session_factory)
        recording = repository.get(recording_id)
        if recording is None:
            raise InterviewRecordingError("recording_not_found")
        path = self._resolve(recording.sha256, recording.id)
        if path is None:
            raise InterviewRecordingError("recording_file_missing")
        return path

    def read_bytes(self, recording_id: int) -> bytes:
        return self.resolve_path(recording_id).read_bytes()


@dataclass(frozen=True)
class AsrSettings:
    provider: str
    base_url: str
    api_key: str
    model: str
    language: str


def asr_settings_from_config(config: Any) -> AsrSettings | None:
    asr = config.asr
    if not asr.enabled or not asr.api_key.strip() or not asr.base_url.strip() or not asr.model.strip():
        return None
    return AsrSettings(
        provider=asr.provider,
        base_url=asr.base_url.strip(),
        api_key=asr.api_key.strip(),
        model=asr.model.strip(),
        language=asr.language.strip(),
    )


def asr_capability(config: Any) -> dict[str, Any]:
    settings = asr_settings_from_config(config)
    return {
        "enabled": settings is not None,
        "reason": "" if settings is not None else "语音识别服务未配置",
        "provider": config.asr.provider,
        "model": config.asr.model,
        "ffmpeg_available": ffmpeg_available(),
        "max_file_bytes": MAX_RECORDING_BYTES,
    }


TranscribeCall = Callable[[AsrSettings, bytes, str], dict[str, Any]]


def _mask_key(key: str) -> str:
    key = key.strip()
    if not key:
        return ""
    return f"{key[:3]}…{key[-4:]}" if len(key) > 8 else "已设置"


def asr_settings_view(config: Any) -> dict[str, Any]:
    """设置页读取用：密钥只返回是否已设置与掩码，不回传明文。"""
    asr = config.asr
    return {
        "provider": asr.provider,
        "base_url": asr.base_url,
        "model": asr.model,
        "language": asr.language,
        "enabled": asr.enabled,
        "api_key_set": bool(asr.api_key.strip()),
        "api_key_hint": _mask_key(asr.api_key),
        "ffmpeg_available": ffmpeg_available(),
    }


_ASR_EDITABLE = frozenset({"base_url", "model", "language", "enabled", "api_key", "clear_api_key"})


def apply_asr_settings_update(current: Any, payload: dict[str, Any]) -> Any:
    """api_key 为空或缺省时保留原值；端点身份改变时不保留旧密钥。"""
    if set(payload) - _ASR_EDITABLE:
        raise ValueError("包含不支持的字段")
    data = current.model_dump()
    old_url = str(data.get("base_url") or "").strip()
    for field in ("base_url", "model", "language"):
        if field in payload:
            if not isinstance(payload[field], str):
                raise ValueError(f"{field} 必须是字符串")
            data[field] = payload[field].strip()
    if "enabled" in payload:
        if not isinstance(payload["enabled"], bool):
            raise ValueError("enabled 必须是布尔值")
        data["enabled"] = payload["enabled"]
    if payload.get("clear_api_key") is True:
        data["api_key"] = ""
    elif isinstance(payload.get("api_key"), str) and payload["api_key"].strip():
        data["api_key"] = payload["api_key"].strip()
    import ipaddress
    from urllib.parse import urlsplit

    provided_new_key = isinstance(payload.get("api_key"), str) and bool(payload["api_key"].strip())
    if data["base_url"]:
        parsed = urlsplit(data["base_url"])
        try:
            _ = parsed.port
        except ValueError as exc:
            raise ValueError("服务地址端口无效") from exc
        is_https = parsed.scheme == "https"
        is_local_http = parsed.scheme == "http" and parsed.hostname in {
            "127.0.0.1",
            "localhost",
            "::1",
        }
        if not (is_https or is_local_http):
            raise ValueError("服务地址需使用 https（本机地址除外）")
        if parsed.username or parsed.password or not parsed.hostname:
            raise ValueError("服务地址无效")
        try:
            addr = ipaddress.ip_address(parsed.hostname)
        except ValueError:
            addr = None
        if addr is not None and addr.is_link_local:
            raise ValueError("服务地址不允许链路本地地址")
        if old_url:
            old_parsed = urlsplit(old_url)
            old_endpoint = (old_parsed.scheme, old_parsed.hostname, old_parsed.port)
            new_endpoint = (parsed.scheme, parsed.hostname, parsed.port)
            if old_endpoint != new_endpoint and not provided_new_key and payload.get("clear_api_key") is not True:
                data["api_key"] = ""
    elif old_url and not provided_new_key and payload.get("clear_api_key") is not True:
        data["api_key"] = ""
    return type(current)(**data)


def silent_wav(seconds: float = 1.0) -> bytes:
    """连接测试用的静音 WAV（16kHz 单声道），不含任何用户内容。"""
    import io
    import wave

    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(16000)
        handle.writeframes(b"\x00\x00" * int(16000 * seconds))
    return buffer.getvalue()


def openai_compatible_transcribe(
    settings: AsrSettings, audio: bytes, filename: str, *, client: httpx.Client | None = None
) -> dict[str, Any]:
    """POST {base_url}/audio/transcriptions；verbose_json 不被支持时退回 json。"""
    url = settings.base_url.rstrip("/") + "/audio/transcriptions"
    headers = {"Authorization": f"Bearer {settings.api_key}"}
    data: dict[str, str] = {"model": settings.model, "response_format": "verbose_json"}
    if settings.language:
        data["language"] = settings.language
    http = client or httpx.Client(timeout=600.0)
    try:
        response = http.post(url, headers=headers, data=data, files={"file": (filename, audio)})
        if response.status_code in {400, 422}:
            data["response_format"] = "json"
            response = http.post(url, headers=headers, data=data, files={"file": (filename, audio)})
    except httpx.HTTPError as exc:
        raise InterviewRecordingError("asr_request_failed") from exc
    finally:
        if client is None:
            http.close()
    if response.status_code >= 400:
        raise InterviewRecordingError("asr_request_failed")
    try:
        payload = response.json()
    except ValueError as exc:
        raise InterviewRecordingError("asr_response_invalid") from exc
    text = payload.get("text") if isinstance(payload, dict) else None
    if not isinstance(text, str):
        raise InterviewRecordingError("asr_response_invalid")
    segments: list[dict[str, Any]] = []
    for item in payload.get("segments") or []:
        if isinstance(item, dict) and isinstance(item.get("text"), str):
            segments.append({
                "start": float(item.get("start") or 0.0),
                "end": float(item.get("end") or 0.0),
                "text": item["text"].strip(),
            })
    return {"text": text.strip(), "segments": segments}


CHUNK_SECONDS = 600


def _probe_duration(path: Path) -> float | None:
    ffprobe = shutil.which("ffprobe")
    if ffprobe is None:
        return None
    try:
        out = subprocess.run(  # noqa: S603 - 固定参数列表，无 shell
            [ffprobe, "-v", "error", "-show_entries", "format=duration",
             "-of", "default=noprint_wrappers=1:nokey=1", str(path)],
            capture_output=True, text=True, timeout=120, check=True,
        )
        return round(float(out.stdout.strip()), 2)
    except (subprocess.SubprocessError, ValueError, OSError):
        return None


def _split_chunks(
    source: Path,
    workdir: Path,
    *,
    cancel_event: threading.Event | None = None,
    on_process: Callable[[subprocess.Popen[bytes] | None], None] | None = None,
) -> list[Path]:
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg is None:
        return []
    cmd = [
        ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-i", str(source),
        "-vn", "-ac", "1", "-ar", "16000", "-f", "segment",
        "-segment_time", str(CHUNK_SECONDS), "-c:a", "pcm_s16le",
        str(workdir / "chunk_%04d.wav"),
    ]
    if cancel_event is None and on_process is None:
        try:
            subprocess.run(  # noqa: S603 - 固定参数列表，无 shell
                cmd,
                capture_output=True,
                timeout=3600,
                check=True,
            )
        except (subprocess.SubprocessError, OSError) as exc:
            raise InterviewRecordingError("asr_chunk_failed") from exc
        return sorted(workdir.glob("chunk_*.wav"))
    try:
        proc = subprocess.Popen(  # noqa: S603 - 固定参数列表，无 shell
            cmd,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
        )
    except OSError as exc:
        raise InterviewRecordingError("asr_chunk_failed") from exc
    if on_process is not None:
        on_process(proc)
    try:
        if cancel_event is not None and cancel_event.is_set():
            proc.terminate()
            raise InterviewRecordingError("asr_cancelled")
        _, _ = proc.communicate(timeout=3600)
        if cancel_event is not None and cancel_event.is_set():
            raise InterviewRecordingError("asr_cancelled")
        if proc.returncode != 0:
            raise InterviewRecordingError("asr_chunk_failed")
    except subprocess.TimeoutExpired as exc:
        proc.kill()
        proc.wait()
        raise InterviewRecordingError("asr_chunk_failed") from exc
    finally:
        if on_process is not None:
            on_process(None)
    return sorted(workdir.glob("chunk_*.wav"))


class TranscriptionCoordinator:
    """每个录音同一时刻最多一个转写线程；进程退出由 daemon 线程自然终止。"""

    def __init__(self, store: InterviewRecordingStore) -> None:
        self._store = store
        self._lock = threading.Lock()
        self._active: set[int] = set()
        self._cancel_events: dict[int, threading.Event] = {}
        self._active_procs: dict[int, subprocess.Popen[bytes]] = {}

    def cancel(self, recording_id: int) -> None:
        proc: subprocess.Popen[bytes] | None = None
        with self._lock:
            event = self._cancel_events.get(recording_id)
            if event is not None:
                event.set()
            proc = self._active_procs.get(recording_id)
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
            except OSError:
                pass

    def start(
        self,
        recording_id: int,
        *,
        load_config: Callable[[], Any],
        transcribe: TranscribeCall | None = None,
    ) -> Any:
        transcribe_fn = transcribe or openai_compatible_transcribe
        repository = InterviewRecordingsRepository(self._store._session_factory)
        with self._lock:
            if recording_id in self._active:
                raise InterviewRecordingError("recording_state_conflict")
            existing = repository.get(recording_id)
            if existing is None:
                raise InterviewRecordingError("recording_not_found")
            if existing.status in {"transcribing", "completed"}:
                raise InterviewRecordingError("recording_state_conflict")
            recording = repository.start_transcription(recording_id)
            if recording is None:
                raise InterviewRecordingError("recording_not_found")
            if recording.status != "transcribing":
                raise InterviewRecordingError("recording_state_conflict")
            cancel_event = threading.Event()
            self._active.add(recording_id)
            self._cancel_events[recording_id] = cancel_event
        try:
            thread = threading.Thread(
                target=self._run,
                args=(recording_id, load_config, transcribe_fn),
                kwargs={"repository": repository, "cancel_event": cancel_event},
                daemon=True,
                name=f"asr-{recording_id}",
            )
            thread.start()
        except Exception:
            with self._lock:
                self._active.discard(recording_id)
                self._cancel_events.pop(recording_id, None)
            repository.fail_transcription(recording_id, "asr_request_failed")
            raise
        return recording

    def run_inline(
        self,
        recording_id: int,
        *,
        load_config: Callable[[], Any],
        transcribe: TranscribeCall,
    ) -> None:
        """测试与同步场景：在当前线程执行完整转写流程。"""
        repository = InterviewRecordingsRepository(self._store._session_factory)
        self._run(recording_id, load_config, transcribe, repository=repository)

    def _run(
        self,
        recording_id: int,
        load_config: Callable[[], Any],
        transcribe: TranscribeCall,
        *,
        repository: InterviewRecordingsRepository,
        cancel_event: threading.Event | None = None,
    ) -> None:
        try:
            if cancel_event is not None and cancel_event.is_set():
                raise InterviewRecordingError("asr_cancelled")
            settings = asr_settings_from_config(load_config())
            if settings is None:
                raise InterviewRecordingError("asr_unconfigured")
            recording = repository.get(recording_id)
            if recording is None:
                raise InterviewRecordingError("recording_not_found")
            result = self._transcribe_all(
                recording_id,
                repository,
                settings,
                recording.filename,
                transcribe,
                cancel_event=cancel_event,
            )
            if cancel_event is not None and cancel_event.is_set():
                raise InterviewRecordingError("asr_cancelled")
            if not result.text.strip():
                raise InterviewRecordingError("asr_empty_transcript")
            repository.complete_transcription(recording_id, result)
        except InterviewRecordingError as exc:
            repository.fail_transcription(recording_id, str(exc))
        except Exception:  # noqa: BLE001 - 未知异常统一落库为请求失败，不泄露内容
            repository.fail_transcription(recording_id, "asr_request_failed")
        finally:
            with self._lock:
                self._active.discard(recording_id)
                self._cancel_events.pop(recording_id, None)
                self._active_procs.pop(recording_id, None)

    def _set_active_proc(
        self, recording_id: int, proc: subprocess.Popen[bytes] | None
    ) -> None:
        with self._lock:
            if proc is None:
                self._active_procs.pop(recording_id, None)
            else:
                self._active_procs[recording_id] = proc

    def _transcribe_all(
        self,
        recording_id: int,
        repository: InterviewRecordingsRepository,
        settings: AsrSettings,
        filename: str,
        transcribe: TranscribeCall,
        *,
        cancel_event: threading.Event | None = None,
    ) -> TranscriptResult:
        if not ffmpeg_available():
            # 无 ffmpeg：整文件单次提交，受服务商单文件大小限制。
            audio = self._store.read_bytes(recording_id)
            repository.set_progress(recording_id, 1, 0)
            part = transcribe(settings, audio, filename or "recording.bin")
            segments = part["segments"] or (
                [{"start": 0.0, "end": 0.0, "text": part["text"]}] if part["text"] else []
            )
            return TranscriptResult(
                text=part["text"],
                segments_json=json.dumps(segments, ensure_ascii=False),
                duration_seconds=None,
                asr_provider=settings.provider,
                asr_model=settings.model,
                chunk_count=1,
            )
        source_path = self._store.resolve_path(recording_id)
        with tempfile.TemporaryDirectory(prefix="offerpilot-asr-") as tmp:
            workdir = Path(tmp)
            duration = _probe_duration(source_path)
            chunks = _split_chunks(
                source_path,
                workdir,
                cancel_event=cancel_event,
                on_process=lambda proc: self._set_active_proc(recording_id, proc),
            )
            if not chunks:
                raise InterviewRecordingError("asr_chunk_failed")
            repository.set_progress(recording_id, len(chunks), 0)
            texts: list[str] = []
            merged_segments: list[dict[str, Any]] = []
            for index, chunk in enumerate(chunks):
                if cancel_event is not None and cancel_event.is_set():
                    raise InterviewRecordingError("asr_cancelled")
                with chunk.open("rb") as handle:
                    chunk_audio = handle.read()
                part = transcribe(settings, chunk_audio, chunk.name)
                offset = float(index * CHUNK_SECONDS)
                if part["text"]:
                    texts.append(part["text"])
                if part["segments"]:
                    for seg in part["segments"]:
                        merged_segments.append({
                            "start": round(seg["start"] + offset, 2),
                            "end": round(seg["end"] + offset, 2),
                            "text": seg["text"],
                        })
                elif part["text"]:
                    merged_segments.append({
                        "start": offset, "end": offset + CHUNK_SECONDS, "text": part["text"],
                    })
                repository.set_progress(recording_id, len(chunks), index + 1)
            return TranscriptResult(
                text="\n".join(texts),
                segments_json=json.dumps(merged_segments, ensure_ascii=False),
                duration_seconds=duration,
                asr_provider=settings.provider,
                asr_model=settings.model,
                chunk_count=len(chunks),
            )
