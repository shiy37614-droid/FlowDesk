from email.message import EmailMessage
from email.utils import formataddr
import smtplib
import ssl

from app.core.config import settings


class SMTPNotConfiguredError(Exception):
    """SMTP settings are missing or disabled."""


class EmailDeliveryError(Exception):
    """SMTP server rejected or could not deliver the message."""


def smtp_configuration_status() -> dict[str, object]:
    password_value = (
        settings.smtp_password.get_secret_value()
        if settings.smtp_password is not None
        else ""
    )
    has_username = bool(settings.smtp_username and settings.smtp_username.strip())
    has_password = bool(password_value)
    has_credentials = has_username == has_password
    transport_valid = not (settings.smtp_use_tls and settings.smtp_use_ssl)
    configured = bool(
        settings.smtp_enabled
        and settings.smtp_host
        and settings.smtp_from_email
        and has_credentials
        and transport_valid
    )
    return {
        "enabled": settings.smtp_enabled,
        "configured": configured,
        "sender": settings.smtp_from_email,
    }


def send_email(recipient: str, subject: str, body_text: str) -> None:
    status = smtp_configuration_status()
    if not status["configured"]:
        raise SMTPNotConfiguredError(
            "SMTP is disabled or configuration is incomplete"
        )

    message = EmailMessage()
    message["From"] = formataddr((settings.smtp_from_name, settings.smtp_from_email))
    message["To"] = recipient
    message["Subject"] = subject
    message.set_content(body_text)

    context = ssl.create_default_context()
    try:
        if settings.smtp_use_ssl:
            with smtplib.SMTP_SSL(
                settings.smtp_host,
                settings.smtp_port,
                timeout=settings.smtp_timeout_seconds,
                context=context,
            ) as server:
                if settings.smtp_username:
                    server.login(
                        settings.smtp_username,
                        settings.smtp_password.get_secret_value(),
                    )
                server.send_message(message)
        else:
            with smtplib.SMTP(
                settings.smtp_host,
                settings.smtp_port,
                timeout=settings.smtp_timeout_seconds,
            ) as server:
                server.ehlo()
                if settings.smtp_use_tls:
                    server.starttls(context=context)
                    server.ehlo()
                if settings.smtp_username:
                    server.login(
                        settings.smtp_username,
                        settings.smtp_password.get_secret_value(),
                    )
                server.send_message(message)
    except SMTPNotConfiguredError:
        raise
    except Exception as exc:
        # Do not expose SMTP credentials or raw server responses to API clients.
        raise EmailDeliveryError(
            f"SMTP delivery failed ({type(exc).__name__})"
        ) from exc
