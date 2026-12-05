from datetime import datetime, timezone
from io import BytesIO
import sqlite3
import json
import zipfile

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from offerpilot.api import (
    _build_backup_archive,
    _event_create_from_payload,
    _provider_from_payload,
    create_app,
)
from offerpilot.config import (
    AIProviderProfile,
    AsrProviderProfile,
    Config,
    load_config,
    save_config,
)
from offerpilot.db import init_database
from offerpilot.models import Base
from offerpilot.repositories.wakeups import WakeupCreate, WakeupsRepository, wakeup_payload
from offerpilot.skills import SkillRegistryError, register_skill


def test_settings_preserve_asr_and_multimodal_and_reject_weak_auth_boolean(tmp_path):
    save_config(
        tmp_path,
        Config(
            asr=AsrProviderProfile(api_key="asr-secret"),
            multimodal_provider_id="vision-provider",
        ),
    )
    client = TestClient(create_app(data_dir=tmp_path))

    invalid = client.put("/api/settings", json={"auth_enabled": "false"})
    assert invalid.status_code == 422

    response = client.put("/api/settings", json={"auth_enabled": False})
    assert response.status_code == 200
    saved = load_config(tmp_path)
    assert saved.asr.api_key == "asr-secret"
    assert saved.multimodal_provider_id == "vision-provider"


def test_settings_cannot_enable_authentication_without_a_token(tmp_path):
    client = TestClient(create_app(data_dir=tmp_path))

    response = client.put("/api/settings", json={"auth_enabled": True, "auth_token": ""})

    assert response.status_code == 422
    assert load_config(tmp_path).auth_enabled is False


def test_provider_key_is_not_inherited_across_origins_and_unsafe_urls_are_rejected():
    current = AIProviderProfile(
        id="provider",
        api_key="secret",
        base_url="https://one.example/v1",
        context_window=8192,
        max_output_tokens=1024,
    )
    payload = {
        "id": "provider",
        "base_url": "https://two.example/v1",
        "context_window": 8192,
        "max_output_tokens": 1024,
    }

    assert _provider_from_payload(payload, current).api_key == ""
    for unsafe in ("https://user:pass@example.test/v1", "http://169.254.169.254/latest"):
        with pytest.raises(ValueError):
            _provider_from_payload({**payload, "base_url": unsafe}, current)


def test_event_assessment_must_be_written_test_and_round_nonnegative():
    base = {
        "event_type": "interview",
        "subtype": "assessment",
        "duration_minutes": 30,
        "application_id": 1,
        "scheduled_at": "2026-12-05T10:00:00Z",
    }
    mismatched_type = _event_create_from_payload(
        {**base, "event_type": "written_test", "round": -1}
    )
    assert mismatched_type.status_code == 422
    assert _event_create_from_payload(base).status_code == 422


def test_backup_redacts_asr_key_and_excludes_write_ledger_and_sqlite_sidecars(tmp_path):
    save_config(tmp_path, Config(asr=AsrProviderProfile(api_key="secret-asr")))
    (tmp_path / "write-operation-ledger.key").write_text("ledger secret", encoding="utf-8")
    (tmp_path / "write-operation-ledger.key.lock").write_text("lock", encoding="utf-8")
    (tmp_path / "data.db-wal").write_text("wal", encoding="utf-8")
    with sqlite3.connect(tmp_path / "data.db") as connection:
        connection.execute("CREATE TABLE sample (value TEXT)")

    with zipfile.ZipFile(BytesIO(_build_backup_archive(tmp_path))) as archive:
        names = set(archive.namelist())
        config = json.loads(archive.read("config.json"))
        snapshot = tmp_path / "restored.db"
        snapshot.write_bytes(archive.read("data.db"))
    with sqlite3.connect(snapshot) as connection:
        assert connection.execute("SELECT name FROM sqlite_master WHERE name='sample'").fetchone()
    assert config["asr"]["api_key"] == ""
    assert "write-operation-ledger.key" not in names
    assert "write-operation-ledger.key.lock" not in names
    assert "data.db-wal" not in names
    assert "data.db" in names


def test_skills_reject_string_booleans():
    cfg = Config()
    with pytest.raises(SkillRegistryError):
        register_skill(
            cfg,
            {"manifest": {"id": "safe-skill", "label": "Safe"}, "trusted": "false"},
        )


def test_config_save_leaves_no_partial_temporary_file(tmp_path):
    save_config(tmp_path, Config(api_key="first"))
    save_config(tmp_path, Config(api_key="second"))

    assert load_config(tmp_path).api_key == "second"
    assert list(tmp_path.glob(".config.*.tmp")) == []


def test_wakeup_normalizes_aware_time_and_formats_rfc3339(tmp_path):
    factory = sessionmaker(bind=create_engine("sqlite:///:memory:"), expire_on_commit=False)
    Base.metadata.create_all(factory.kw["bind"])
    repository = WakeupsRepository(factory)
    due_at = datetime(2026, 12, 5, 12, tzinfo=timezone.utc)

    wakeup = repository.create(WakeupCreate(kind="remind", due_at=due_at, payload={}))
    payload = wakeup_payload(wakeup)

    assert payload["due_at"].endswith("Z")
    dispatched = repository.dispatch_due(datetime(2026, 12, 5, 13, tzinfo=timezone.utc))
    assert [item.id for item in dispatched] == [wakeup.id]
    assert repository.dispatch_due(datetime(2026, 12, 5, 13, tzinfo=timezone.utc)) == []


def test_file_database_uses_wal_and_busy_timeout(tmp_path):
    factory = init_database(tmp_path / "data.db")
    engine = factory.kw["bind"]

    with engine.connect() as connection:
        assert connection.exec_driver_sql("PRAGMA journal_mode").scalar() == "wal"
        assert connection.exec_driver_sql("PRAGMA busy_timeout").scalar() == 10000
        assert connection.exec_driver_sql("PRAGMA synchronous").scalar() == 1


def test_pdf_reader_page_extraction_errors_are_normalized(monkeypatch):
    import offerpilot.api as api_module

    class BrokenPage:
        def extract_text(self):
            raise RuntimeError("corrupt page")

    class Reader:
        is_encrypted = False
        pages = [BrokenPage()]

    monkeypatch.setattr(api_module, "PdfReader", lambda _stream: Reader())
    with pytest.raises(ValueError, match="invalid PDF file"):
        api_module._extract_pdf_text(b"pdf bytes")


def test_cli_resume_add_does_not_store_external_file_path(monkeypatch, tmp_path):
    from typer.testing import CliRunner

    from offerpilot.cli import app
    from offerpilot.db import session_factory_for_data_dir
    from offerpilot.repositories.resumes import ResumesRepository

    monkeypatch.setenv("OFFERPILOT_DATA", str(tmp_path / "data"))
    external_file = tmp_path / "external-resume.txt"
    external_file.write_text("resume text", encoding="utf-8")

    result = CliRunner().invoke(app, ["resume", "add", "--file", str(external_file)])
    resumes = ResumesRepository(session_factory_for_data_dir(tmp_path / "data")).list()

    assert result.exit_code == 0, result.output
    assert len(resumes) == 1
    assert resumes[0].file_path == ""


def test_resume_download_rejects_path_outside_managed_directory(tmp_path):
    from offerpilot.db import session_factory_for_data_dir
    from offerpilot.repositories.resumes import ResumesRepository

    outside_file = tmp_path.parent / "outside.pdf"
    outside_file.write_bytes(b"not a resume")
    with TestClient(create_app(data_dir=tmp_path)) as client:
        created = client.post(
            "/api/resumes", json={"title": "Resume", "parsed_data": "text"}
        )
        resume_id = created.json()["id"]
        repository = ResumesRepository(session_factory_for_data_dir(tmp_path))
        repository.update_file(resume_id, "../outside.pdf")

        response = client.get(f"/api/resumes/{resume_id}/file")

    assert response.status_code == 404


def test_resume_upload_stops_when_stream_exceeds_10_mib(tmp_path):
    content = b"x" * (10 * 1024 * 1024 + 1)
    with TestClient(create_app(data_dir=tmp_path)) as client:
        response = client.post(
            "/api/resumes/upload",
            files={"file": ("oversized.pdf", content, "application/pdf")},
        )

    assert response.status_code == 413
