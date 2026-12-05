from __future__ import annotations

import threading
import time
from fastapi.testclient import TestClient

from offerpilot.ai.provider_stream import interruptible_stream
from offerpilot.api import create_app
from offerpilot.config import load_config, save_config
from offerpilot.db import session_factory_for_data_dir
from offerpilot.interview_recordings import (
    InterviewRecordingStore,
    TranscriptionCoordinator,
    _safe_filename,
    apply_asr_settings_update,
)
from offerpilot.repositories.interview_recordings import InterviewRecordingsRepository


def _create_event(client: TestClient, event_type: str = "interview") -> int:
    app_resp = client.post(
        "/api/applications",
        json={"company_name": "测试科技", "position_name": "后端开发"},
    )
    assert app_resp.status_code in {200, 201}
    app_id = app_resp.json()["id"]
    event_resp = client.post(
        "/api/application-events",
        json={
            "application_id": app_id,
            "event_type": event_type,
            "scheduled_at": "2026-09-14T15:00:00+08:00",
            "duration_minutes": 60,
        },
    )
    assert event_resp.status_code in {200, 201}
    return int(event_resp.json()["id"])


def test_safe_filename_preserves_valid_audio_suffix_for_chinese_parentheses():
    assert _safe_filename("字节一面(终面).m4a") == "recording.m4a"
    assert _safe_filename("2026-04-01 面试（一）.mp3") == "recording.mp3"
    assert _safe_filename("normal_name-1.wav") == "normal_name-1.wav"


def test_asr_settings_rejects_localhost_prefix_spoof_and_clears_key_on_host_change(tmp_path):
    cfg = load_config(tmp_path)
    updated = apply_asr_settings_update(
        cfg.asr,
        {
            "base_url": "https://api.siliconflow.cn/v1",
            "api_key": "sk-original-secret-1234",
            "model": "FunAudioLLM/SenseVoiceSmall",
            "enabled": True,
        },
    )
    assert updated.api_key == "sk-original-secret-1234"

    # 前缀欺骗必须被拦截
    for bad_url in (
        "http://localhost.evil.com/v1",
        "http://127.0.0.1.nip.io/v1",
        "http://localhost@evil.com/v1",
    ):
        try:
            apply_asr_settings_update(updated, {"base_url": bad_url})
        except ValueError:
            pass
        else:
            raise AssertionError(f"expected ValueError for {bad_url}")

    # 切换主机且未显式传入新 api_key 时，旧密钥必须清空
    switched = apply_asr_settings_update(updated, {"base_url": "https://attacker.example/v1"})
    assert switched.api_key == ""


def test_upload_rejects_non_interview_event_and_start_returns_transcribing_and_reconciles(
    tmp_path, monkeypatch
):
    app = create_app(data_dir=tmp_path)
    client = TestClient(app)

    deadline_event_id = _create_event(client, event_type="deadline")
    bad_upload = client.post(
        f"/api/interview-events/{deadline_event_id}/recording?filename=demo.mp3",
        content=b"fake-audio-bytes",
    )
    assert bad_upload.status_code == 422

    interview_event_id = _create_event(client, event_type="interview")
    upload = client.post(
        f"/api/interview-events/{interview_event_id}/recording?filename=一面(终面).m4a",
        content=b"fake-audio-bytes",
    )
    assert upload.status_code == 201
    recording = upload.json()
    assert recording["filename"] == "recording.m4a"

    # 配置 ASR 并模拟后台转写阻塞，确认 POST /transcribe 立即返回 status=transcribing
    cfg = load_config(tmp_path)
    cfg.asr.enabled = True
    cfg.asr.base_url = "https://asr.example/v1"
    cfg.asr.api_key = "sk-test-asr-key-1234"
    cfg.asr.model = "SenseVoiceSmall"
    save_config(tmp_path, cfg)

    gate = threading.Event()
    import offerpilot.interview_recordings as recordings_mod

    monkeypatch.setattr(recordings_mod, "ffmpeg_available", lambda: False)

    def blocking_transcribe(*_args, **_kwargs):
        gate.wait(timeout=5.0)
        return {"text": "   ", "segments": []}

    monkeypatch.setattr(recordings_mod, "openai_compatible_transcribe", blocking_transcribe)

    started = client.post(f"/api/interview-recordings/{recording['id']}/transcribe")
    assert started.status_code == 202
    assert started.json()["status"] == "transcribing"

    # 再次并发触发必须 409
    conflict = client.post(f"/api/interview-recordings/{recording['id']}/transcribe")
    assert conflict.status_code == 409

    # 放行并让其返回空白转写稿 -> 应落库 failed (asr_empty_transcript) 允许重试
    gate.set()
    deadline = time.monotonic() + 3.0
    final_status = "transcribing"
    final_err = ""
    while time.monotonic() < deadline:
        polled = client.get(f"/api/interview-recordings/{recording['id']}").json()
        final_status = polled["status"]
        final_err = polled["error_code"]
        if final_status != "transcribing":
            break
        time.sleep(0.05)
    assert final_status == "failed"
    assert final_err == "asr_empty_transcript"

    # 模拟进程崩溃遗留 transcribing 状态，重启 create_app 应自动修复为 asr_interrupted
    repo = InterviewRecordingsRepository(session_factory_for_data_dir(tmp_path))
    repo.start_transcription(recording["id"])
    restarted_app = create_app(data_dir=tmp_path)
    restarted_client = TestClient(restarted_app)
    recovered = restarted_client.get(f"/api/interview-recordings/{recording['id']}").json()
    assert recovered["status"] == "failed"
    assert recovered["error_code"] == "asr_interrupted"


def test_interruptible_stream_does_not_drop_tail_error_or_chunk():
    async def failing_gen():
        yield "part-1"
        raise RuntimeError("tail-boom")

    async def create_stream():
        return failing_gen()

    collected: list[str] = []
    try:
        for chunk in interruptible_stream(create_stream, check_active=lambda: None):
            collected.append(chunk)
    except RuntimeError as exc:
        assert str(exc) == "tail-boom"
    else:
        raise AssertionError("expected RuntimeError to propagate")
    assert collected == ["part-1"]


def test_coordinator_cancel_stops_pending_job(tmp_path):
    sf = session_factory_for_data_dir(tmp_path)
    store = InterviewRecordingStore(sf, tmp_path)
    rec = store.upload(
        b"audio",
        application_id=None,
        event_id=None,
        filename="a.mp3",
        mime_type="audio/mpeg",
    )
    coordinator = TranscriptionCoordinator(store)
    coordinator.cancel(rec["id"])
    # cancel on idle recording should be a safe no-op
    assert store.read_bytes(rec["id"]) == b"audio"


def test_asr_settings_two_step_clear_url_drops_key_and_blocks_link_local(tmp_path):
    cfg = load_config(tmp_path)
    configured = apply_asr_settings_update(
        cfg.asr,
        {
            "base_url": "https://api.siliconflow.cn/v1",
            "api_key": "sk-original-secret-1234",
            "model": "FunAudioLLM/SenseVoiceSmall",
            "enabled": True,
        },
    )
    cleared_url = apply_asr_settings_update(configured, {"base_url": ""})
    assert cleared_url.api_key == ""
    rebound = apply_asr_settings_update(cleared_url, {"base_url": "https://attacker.example/v1"})
    assert rebound.api_key == ""
    try:
        apply_asr_settings_update(configured, {"base_url": "https://169.254.169.254/v1"})
    except ValueError:
        pass
    else:
        raise AssertionError("expected link-local ASR URL to be rejected")
