"""Shared SMTP transport for checkout and workflow notifications."""

import os
import smtplib
import ssl
from contextlib import closing
from email.errors import HeaderParseError
from email.headerregistry import Address
from email.message import EmailMessage


def _required(name: str) -> str:
    value = os.getenv(name)
    if not value or not value.strip():
        raise OSError(f"Missing SMTP setting: {name}")
    return value


def _address(value: str, field: str) -> Address:
    try:
        address = Address(addr_spec=value)
        if address.username and address.domain and address.addr_spec.isascii():
            return address
    except (ValueError, HeaderParseError):
        pass
    raise OSError(f"Invalid SMTP {field} address")


def send_mail(*, to: str, subject: str, body: str) -> None:
    """Send one plain-text message over TLS. Raise OSError on failure."""
    host = _required("FRAUDOPS_SMTP_HOST")
    user = _required("FRAUDOPS_SMTP_USER")
    password = _required("FRAUDOPS_SMTP_PASSWORD")
    sender = _address(_required("FRAUDOPS_SMTP_FROM"), "sender")
    try:
        port = int(os.getenv("FRAUDOPS_SMTP_PORT", "465"))
        if not 1 <= port <= 65535:
            raise ValueError
    except ValueError:
        raise OSError("Invalid SMTP port setting") from None

    message = EmailMessage()
    message["From"] = sender
    message["To"] = _address(to, "recipient")
    try:
        message["Subject"] = subject
        message.set_content(body)
    except ValueError:
        raise OSError("Invalid SMTP message format") from None

    context = ssl.create_default_context(cafile=os.getenv("FRAUDOPS_SMTP_CA_FILE") or None)
    with closing(smtplib.SMTP_SSL(host, port, timeout=5, context=context)) as smtp:
        smtp.login(user, password)
        smtp.send_message(message)
