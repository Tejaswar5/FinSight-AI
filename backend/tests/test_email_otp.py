import smtplib

import pytest

from app import email_otp
from app.email_otp import EmailDeliveryError


def test_otp_email_uses_starttls_and_hides_credentials(monkeypatch):
    calls = []
    user = "sender@example.com"
    app_password = "test-app-password"

    class FakeSMTP:
        def __init__(self, host, port, timeout):
            calls.append(("connect", host, port, timeout))

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def ehlo(self):
            calls.append(("ehlo",))

        def starttls(self):
            calls.append(("starttls",))

        def login(self, username, password):
            calls.append(("login", username == user, password == app_password))

        def send_message(self, message):
            calls.append(("send", message))

    monkeypatch.setattr(email_otp.smtplib, "SMTP", FakeSMTP)
    monkeypatch.setattr(email_otp, "SMTP_HOST", "smtp.gmail.com")
    monkeypatch.setattr(email_otp, "SMTP_PORT", 587)
    monkeypatch.setattr(email_otp, "SMTP_USER", user)
    monkeypatch.setattr(email_otp, "SMTP_APP_PASSWORD", app_password)
    monkeypatch.setattr(email_otp, "SMTP_FROM_EMAIL", user)

    email_otp.send_otp_email("recipient@example.com", "123456", "login")

    assert calls[:5] == [
        ("connect", "smtp.gmail.com", 587, 15),
        ("ehlo",),
        ("starttls",),
        ("ehlo",),
        ("login", True, True),
    ]
    message = calls[-1][1]
    assert message["From"] == user
    assert message["To"] == "recipient@example.com"
    assert "123456" in message.get_content()
    assert app_password not in message.as_string()


def test_otp_email_wraps_server_disconnect_without_leaking_credentials(monkeypatch):
    user = "sender@example.com"
    app_password = "test-app-password"

    class DisconnectedSMTP:
        def __init__(self, *_args, **_kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def ehlo(self):
            return None

        def starttls(self):
            return None

        def login(self, *_args):
            raise smtplib.SMTPServerDisconnected("connection closed")

    monkeypatch.setattr(email_otp.smtplib, "SMTP", DisconnectedSMTP)
    monkeypatch.setattr(email_otp, "SMTP_USER", user)
    monkeypatch.setattr(email_otp, "SMTP_APP_PASSWORD", app_password)

    with pytest.raises(EmailDeliveryError) as error:
        email_otp.send_otp_email("recipient@example.com", "123456", "login")

    assert "Gmail could not send" in str(error.value)
    assert user not in str(error.value)
    assert app_password not in str(error.value)
