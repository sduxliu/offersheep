from __future__ import annotations

import json
from datetime import datetime
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from typer.testing import CliRunner

import offerpilot.agent_cli as agent_cli
from offerpilot.api import create_app
from offerpilot.cli import app as cli_app

runner = CliRunner()
DUMMY_ASR_KEY = "t" * 8


class _Reusable:
    """让每条命令复用同一个 TestClient，而不是每次触发应用生命周期。"""

    def __init__(self, client: TestClient):
        self.client = client

    def __enter__(self) -> TestClient:
        return self.client

    def __exit__(self, *exc: object) -> bool:
        return False


def _wire(monkeypatch, tmp_path, chat_model=None) -> TestClient:
    client = TestClient(create_app(data_dir=tmp_path, chat_model=chat_model))
    monkeypatch.setattr(agent_cli, "build_client", lambda: _Reusable(client))
    return client


def _run(*args: str) -> dict | list:
    result = runner.invoke(cli_app, ["track", *args])
    assert result.exit_code == 0, result.output
    return json.loads(result.stdout)


def test_application_add_list_and_status_change(monkeypatch, tmp_path):
    _wire(monkeypatch, tmp_path)
    created = _run("add-app", "--company", "星澜智能", "--position", "测试开发", "--notes", "Boss 直聘")
    assert created["status"] == "applied"

    _run("set-status", str(created["id"]), "interview")
    apps = _run("apps", "--status", "interview")
    assert [item["id"] for item in apps] == [created["id"]]
    assert apps[0]["notes"] == "Boss 直聘"


def test_closing_requires_reason(monkeypatch, tmp_path):
    _wire(monkeypatch, tmp_path)
    created = _run("add-app", "--company", "A", "--position", "B")
    result = runner.invoke(cli_app, ["track", "set-status", str(created["id"]), "closed"])
    assert result.exit_code == 1


def test_todo_with_reminder_and_done(monkeypatch, tmp_path):
    _wire(monkeypatch, tmp_path)
    app_id = _run("add-app", "--company", "A", "--position", "B")["id"]
    todo = _run("add-todo", str(app_id), "--title", "跟进一面结果", "--due", "2026-11-20 10:00")
    assert todo["status"] == "todo" and todo["remind_at"]
    assert [item["id"] for item in _run("todos", "--pending")] == [todo["id"]]

    _run("done", str(todo["id"]))
    assert _run("todos", "--pending") == []


def test_mail_import_creates_pending_suggestion(monkeypatch, tmp_path):
    _wire(monkeypatch, tmp_path)
    mail = tmp_path / "invite.txt"
    mail.write_text(
        "感谢您投递云岚数据的后端开发岗位。\n面试时间：2026年11月12日 14:00\n面试时长：60分钟\n",
        encoding="utf-8",
    )
    result = _run("mail-import", str(mail), "--subject", "一面邀请")
    suggestion = result["items"][0]
    assert suggestion["status"] == "pending" and suggestion["action"] == "create_event"

    listed = _run("mail-suggestions")
    assert [item["id"] for item in listed["items"]] == [suggestion["id"]]


def test_mail_sync_reports_unconnected_mailbox(monkeypatch, tmp_path):
    _wire(monkeypatch, tmp_path)
    result = runner.invoke(cli_app, ["track", "mail-sync"])
    assert result.exit_code == 1
    assert "not_connected" in result.stderr


def test_parse_local_time_adds_offset():
    value = agent_cli.parse_local_time("2026-11-20 10:00")
    assert value.startswith("2026-11-20T10:00:00") and ("+" in value[19:] or "-" in value[19:])


def test_transcribe_reports_unconfigured_asr(monkeypatch, tmp_path):
    _wire(monkeypatch, tmp_path)
    app_id = _run("add-app", "--company", "A", "--position", "B")["id"]
    event = _run("add-interview", str(app_id), "--at", "2026-11-12 14:00")
    sample = tmp_path / "a.wav"
    sample.write_bytes(b"RIFF" + b"\x00" * 64)
    recording = _run("upload", str(event["id"]), str(sample))
    result = runner.invoke(cli_app, ["track", "transcribe", str(recording["id"]), "--no-wait"])
    assert result.exit_code == 1
    assert "asr_unconfigured" in result.stderr


class _DraftModel:
    supports_json_schema = False

    def complete(self, messages, tools, response_format=None):
        return SimpleNamespace(content=json.dumps({
            "summary": "整体顺利", "questions": "- 项目介绍",
            "self_reflection": "表达清晰", "difficulty_points": "缓存细节",
        }, ensure_ascii=False))


def test_review_draft_save_creates_linked_note(monkeypatch, tmp_path):
    import wave

    client = _wire(monkeypatch, tmp_path, chat_model=_DraftModel())
    app_id = _run("add-app", "--company", "星澜智能", "--position", "测试开发")["id"]
    event = _run("add-interview", str(app_id), "--at", "2026-11-12 14:00", "--round", "二面")
    sample = tmp_path / "a.wav"
    with wave.open(str(sample), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(16000)
        handle.writeframes(b"\x00\x00" * 16000)
    recording = _run("upload", str(event["id"]), str(sample))

    from offerpilot.config import load_config
    from offerpilot.db import session_factory_for_data_dir
    from offerpilot.interview_recordings import InterviewRecordingStore, TranscriptionCoordinator

    config = load_config(tmp_path)
    config.asr.enabled, config.asr.api_key = True, DUMMY_ASR_KEY
    store = InterviewRecordingStore(session_factory_for_data_dir(tmp_path), tmp_path)
    TranscriptionCoordinator(store).run_inline(
        recording["id"], load_config=lambda: config,
        transcribe=lambda s, a, f: {"text": "请介绍一下项目", "segments": []},
    )

    preview = _run("review-draft", str(recording["id"]))
    assert preview["saved"] is False and client.get("/api/notes").json() == []

    saved = _run("review-draft", str(recording["id"]), "--save")
    assert saved["saved"] is True
    note = saved["note"]
    assert note["application_event_id"] == event["id"]
    assert note["round"] == "二面"
    assert note["questions"] == "- 项目介绍"
    assert "总结：整体顺利" in note["self_reflection"]


@pytest.mark.parametrize(("url", "include_token"), [
    (None, True),
    ("http://localhost:8099", True),
    ("http://[::1]:8099", True),
    ("https://api.example.test", False),
])
def test_build_client_loopback_token_is_never_sent_to_external_hosts(
    monkeypatch, url, include_token
):
    captured = {}
    config = SimpleNamespace(local_port=8123, auth_enabled=True, auth_token="local-secret")
    monkeypatch.setattr(agent_cli, "load_config", lambda _: config)
    monkeypatch.setattr(agent_cli, "resolve_data_dir", lambda: None)
    if url is None:
        monkeypatch.delenv("OFFERSHEEP_API", raising=False)
    else:
        monkeypatch.setenv("OFFERSHEEP_API", url)
    monkeypatch.setattr(agent_cli.httpx, "Client", lambda **kwargs: captured.update(kwargs) or kwargs)
    client = agent_cli.build_client()
    assert client["base_url"] == (url or "http://127.0.0.1:8123")
    assert ("X-OfferPilot-Token" in client["headers"]) is include_token


def test_request_configuration_error_is_structured_json(monkeypatch):
    monkeypatch.setattr(agent_cli, "build_client", lambda: (_ for _ in ()).throw(ValueError("bad config")))
    result = runner.invoke(cli_app, ["track", "apps"])
    assert result.exit_code == 1
    assert json.loads(result.stderr) == {
        "ok": False, "error": "请求 OfferSheep 服务失败", "detail": {"type": "ValueError"}
    }


def test_mail_suggestions_and_sync_use_unprocessed_status_and_sync_timeout_fails(monkeypatch):
    calls = []
    monkeypatch.setattr(agent_cli, "_request", lambda method, path, **kwargs: calls.append(
        (method, path, kwargs)) or {"items": []})
    suggestions = runner.invoke(cli_app, ["track", "mail-suggestions"])
    assert suggestions.exit_code == 0
    assert calls[-1][2]["params"]["status"] == "unprocessed"
    calls.clear()
    monkeypatch.setattr(agent_cli, "_request", lambda method, path, **kwargs: calls.append(
        (method, path, kwargs)) or {"id": "run-1"})
    timed_out = runner.invoke(cli_app, ["track", "mail-sync", "--timeout", "0"])
    assert timed_out.exit_code == 1
    assert json.loads(timed_out.stderr)["error"] == "邮箱同步等待超时"


def test_review_draft_fills_missing_event_names_and_saves_local_event_date(monkeypatch):
    calls = []
    event = {"id": 4, "application_id": 7, "subtype": "二面",
             "scheduled_at": "2026-01-01T16:30:00Z"}

    def request(method, path, **kwargs):
        calls.append((method, path, kwargs))
        if path == "/interview-recordings/3":
            return {"application_event_id": 4}
        if path == "/application-events/4":
            return event
        if path == "/applications/7":
            return {"company_name": "样例公司", "position_name": "后端工程师"}
        if path == "/interview-recordings/3/review-draft":
            assert kwargs["json"] == {"company": "样例公司", "position": "后端工程师", "round": "二面"}
            return {"draft": {"summary": "", "self_reflection": "", "questions": "", "difficulty_points": []}}
        if path == "/applications/7/notes":
            return {"date": kwargs["json"]["date"]}
        raise AssertionError(path)

    monkeypatch.setattr(agent_cli, "_request", request)
    result = runner.invoke(cli_app, ["track", "review-draft", "3", "--save"])
    assert result.exit_code == 0, result.output
    note_payload = next(kwargs["json"] for method, path, kwargs in calls if path == "/applications/7/notes")
    expected = datetime.fromisoformat(event["scheduled_at"].replace("Z", "+00:00")).astimezone().date().isoformat()
    assert note_payload["date"] == expected
