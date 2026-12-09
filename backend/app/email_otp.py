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


def send_otp_email(recipient: str, code: str, purpose: str) -> None:
    """Deliver an OTP through Gmail SMTP using a Google App Password."""
    if not SMTP_USER or not SMTP_APP_PASSWORD:
        raise EmailDeliveryError(
            "Email OTP is not configured. Set SMTP_USER and SMTP_APP_PASSWORD in the server environment."
        )

    subject = "Your FinSight AI verification code"
    action = "finish creating your FinSight AI account" if purpose == "register" else "complete your FinSight AI sign-in"
    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = SMTP_FROM_EMAIL or SMTP_USER
    message["To"] = recipient
    message.set_content(
        f"Use this code to {action}: {code}\n\n"
        "This code expires in 5 minutes. Do not share it with anyone. "
        "If you did not request this code, you can ignore this email."
    )

    try:
        with smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=15) as server:
            server.ehlo()
            server.starttls()
            server.ehlo()
            server.login(SMTP_USER, SMTP_APP_PASSWORD)
            server.send_message(message)
    except (OSError, smtplib.SMTPException) as exc:
        raise EmailDeliveryError("Gmail could not send the verification email. Check SMTP settings and the Google App Password.") from exc
