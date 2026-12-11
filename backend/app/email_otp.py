from __future__ import annotations

import smtplib
from email.message import EmailMessage

from .config import (
    SMTP_APP_PASSWORD,
    SMTP_FROM_EMAIL,
    SMTP_HOST,
    SMTP_PORT,
    SMTP_USER,
)


class EmailDeliveryError(RuntimeError):
    """Raised when the configured transactional email service cannot deliver."""


def _send_message(message: EmailMessage) -> None:
    if not SMTP_USER or not SMTP_APP_PASSWORD:
        raise EmailDeliveryError(
            "Transactional email is not configured. Set SMTP_USER and SMTP_APP_PASSWORD in the server environment."
        )

    try:
        with smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=15) as server:
            server.ehlo()
            server.starttls()
            server.ehlo()
            server.login(SMTP_USER, SMTP_APP_PASSWORD)
            server.send_message(message)
    except (OSError, smtplib.SMTPException) as exc:
        raise EmailDeliveryError(
            "Gmail could not send the email. Check SMTP settings and the Google App Password."
        ) from exc


def send_otp_email(recipient: str, code: str, purpose: str) -> None:
    """Deliver a short-lived verification code through Gmail SMTP."""
    actions = {
        "register": ("Verify your FinSight AI account", "finish creating your account"),
        "login": ("Your FinSight AI sign-in code", "complete your sign-in"),
        "password_reset": ("Reset your FinSight AI password", "reset your password"),
        "forgot_email": ("Recover your FinSight AI sign-in email", "recover your sign-in email"),
        "recovery_change": ("Verify your FinSight AI recovery email", "verify this recovery email"),
    }
    subject, action = actions.get(
        purpose,
        ("Your FinSight AI verification code", "complete your verification"),
    )
    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = SMTP_FROM_EMAIL or SMTP_USER
    message["To"] = recipient
    message.set_content(
        f"Use this code to {action}: {code}\n\n"
        "This code expires in 5 minutes. Do not share it with anyone. "
        "If you did not request this code, you can ignore this email."
    )

    _send_message(message)


def send_security_notification(recipient: str, subject: str, body: str) -> None:
    """Send a security notice without including passwords, codes, or session data."""
    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = SMTP_FROM_EMAIL or SMTP_USER
    message["To"] = recipient
    message.set_content(body)
    _send_message(message)
