from __future__ import annotations

import email
import imaplib
import re
from email.header import decode_header

from src.collectors.public_sources import clean_html
from src.schemas.job import RawJobPosting

URL_RE = re.compile(r"https?://[^\s\"'<>()]+")


def _decode_mime(value: str | None) -> str:
    if not value:
        return ""
    parts = decode_header(value)
    decoded = []
    for content, charset in parts:
        if isinstance(content, bytes):
            decoded.append(content.decode(charset or "utf-8", errors="replace"))
        else:
            decoded.append(content)
    return "".join(decoded).strip()


def _extract_body(msg: email.message.Message) -> str:
    plain_chunks: list[str] = []
    html_chunks: list[str] = []
    if msg.is_multipart():
        for part in msg.walk():
            ctype = part.get_content_type()
            if ctype == "text/plain":
                payload = part.get_payload(decode=True)
                if payload:
                    plain_chunks.append(payload.decode(errors="replace"))
            elif ctype == "text/html":
                payload = part.get_payload(decode=True)
                if payload:
                    html_chunks.append(payload.decode(errors="replace"))
    else:
        payload = msg.get_payload(decode=True)
        if payload:
            text = payload.decode(errors="replace")
            if msg.get_content_type() == "text/html":
                html_chunks.append(text)
            else:
                plain_chunks.append(text)
    if plain_chunks:
        return "\n".join(plain_chunks)
    return clean_html("\n".join(html_chunks))


def fetch_gmail_job_alerts(
    user: str,
    app_password: str,
    label: str = "JobAlerts",
    limit: int = 20,
) -> list[RawJobPosting]:
    """Conector seguro (solo lectura IMAP) para alertas oficiales de empleo en Gmail."""
    if not user or not app_password:
        return []

    jobs: list[RawJobPosting] = []
    mail = imaplib.IMAP4_SSL("imap.gmail.com")
    try:
        mail.login(user, app_password)
        status, _ = mail.select(f'"{label}"', readonly=True)
        if status != "OK":
            print(f"[WARN] Etiqueta Gmail IMAP no encontrada: {label}")
            return []

        status, data = mail.search(None, "ALL")
        if status != "OK" or not data or not data[0]:
            return []

        msg_ids = data[0].split()[-limit:]
        for msg_id in reversed(msg_ids):
            res, msg_data = mail.fetch(msg_id, "(RFC822)")
            if res != "OK" or not msg_data or not isinstance(msg_data[0], tuple):
                continue
            msg = email.message_from_bytes(msg_data[0][1])
            subject = _decode_mime(msg.get("Subject"))
            sender = _decode_mime(msg.get("From"))
            body = _extract_body(msg)
            urls = URL_RE.findall(body)
            primary_url = urls[0] if urls else f"mailto:{sender}#{msg_id.decode()}"
            jobs.append(
                RawJobPosting(
                    source="gmail_imap",
                    external_id=msg_id.decode(),
                    title=subject or "Email Job Alert",
                    company=sender.split("<")[0].strip() or "Email Alert",
                    url=primary_url,
                    location_raw="Remote (from email alert)",
                    published_at=msg.get("Date") or "",
                    description_text=body[:8000],
                )
            )
    except Exception as exc:
        print(f"[WARN] Error leyendo Gmail IMAP: {exc}")
    finally:
        try:
            mail.logout()
        except Exception:
            pass
    return jobs
