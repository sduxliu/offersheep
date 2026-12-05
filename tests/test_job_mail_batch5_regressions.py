from datetime import datetime, timezone
from email.message import EmailMessage

from offerpilot.job_mail.extraction import ParsedMail, parse_mail, recognize


def _mail(subject: str, body: str) -> ParsedMail:
    return ParsedMail(1, "1", "INBOX", "<test>", "2026-05-01T00:00:00Z",
                      "hr@example.test", subject, body, "fingerprint")


def test_gbk_mail_is_decoded_as_gb18030():
    raw = (
        b"From: hr@example.test\r\nSubject: =?utf-8?b?5ZCI6K+V?=\r\n"
        + b"Content-Type: text/plain; charset=gbk\r\n\r\n"
        + "面试邀请".encode("gb18030")
    )
    parsed = parse_mail(raw, uid=1, uidvalidity="1", folder="INBOX",
                        received_at=datetime(2026, 5, 1, tzinfo=timezone.utc))
    assert parsed.body_text == "面试邀请"


def test_html_body_replaces_plain_placeholder():
    message = EmailMessage()
    message["From"] = "hr@example.test"
    message["Subject"] = "面试邀请"
    message.set_content("请使用支持 HTML 的客户端查看")
    message.add_alternative("<p>面试时间：2026-05-12T14:00:00+08:00</p>", subtype="html")
    parsed = parse_mail(message.as_bytes(), uid=1, uidvalidity="1", folder="INBOX",
                        received_at=datetime(2026, 5, 1, tzinfo=timezone.utc))
    assert "面试时间" in parsed.body_text
    assert "请使用支持 HTML" not in parsed.body_text


def test_interview_subject_precedes_passed_written_test_body():
    item = recognize(_mail("面试邀请", "恭喜通过笔试和测评，现邀请您面试。"))[0]
    assert (item.event_type, item.subtype) == ("interview", "")


def test_footer_cancellation_and_deadline_text_does_not_downgrade_invitation():
    item = recognize(_mail(
        "面试邀请", "面试时间：2026-05-12T14:00:00+08:00\n"
        "如需取消或改期请联系招聘同事；请勿转发。"
    ))[0]
    assert item.action == "create_event"
    assert item.time_mode == "fixed"
    assert item.scheduled_at == "2026-05-12T14:00:00+08:00"


def test_chinese_explicit_date_formats_and_hour_durations():
    rows = [
        ("2026年5月12日 14:30", "1小时", "2026-05-12T14:30:00+08:00"),
        ("2026/05/12 14:00-15:00", "1小时", "2026-05-12T14:00:00+08:00"),
        ("2026-05-12 下午2:00", "1.5小时", "2026-05-12T14:00:00+08:00"),
    ]
    for when, duration, expected in rows:
        item = recognize(_mail("面试邀请", f"面试时间：{when}\n时长：{duration}"))[0]
        assert item.scheduled_at == expected
        assert item.action == "create_event"
        assert item.duration_minutes == (90 if duration == "1.5小时" else 60)


def test_common_interview_label_aliases_are_extracted():
    item = recognize(_mail("面试邀请", "应聘岗位：后端工程师\n会议地址：会议室A"))[0]
    assert item.position == "后端工程师"
    assert item.location == "会议室A"


def test_untrusted_or_relative_date_remains_manual_without_scheduled_time():
    item = recognize(_mail("面试邀请", "面试改期至明天下午三点，请开始之前调试设备。"))[0]
    assert item.action == "manual_only"
    assert item.scheduled_at is None
    assert item.time_mode == "unknown"


def test_empty_charset_falls_back_without_rejecting_message():
    raw = (b"From: hr@example.test\r\nSubject: Interview\r\n"
           b"Content-Type: text/plain; charset=x-broken-charset\r\n\r\n"
           b"interview invite")
    parsed = parse_mail(raw, uid=1, uidvalidity="1", folder="INBOX",
                        received_at=datetime(2026, 5, 1, tzinfo=timezone.utc))
    assert parsed.body_text == "interview invite"


def test_chinese_single_digit_dates_and_morning_time_parse_cleanly():
    for body, expected_prefix in [
        ("面试邀请：请于 2026年5月1日 上午9:30 参加技术一面，时长1小时。", "2026-05-01T09:30:00+08:00"),
        ("面试邀请：时间 2026/5/1 14:00-15:00。", "2026-05-01T14:00:00+08:00"),
        ("面试邀请：时间 2026-5-1 14:00，时长60分钟。", "2026-05-01T14:00:00+08:00"),
    ]:
        candidates = recognize(_mail("面试邀请", body))
        assert len(candidates) == 1
        assert candidates[0].scheduled_at == expected_prefix
