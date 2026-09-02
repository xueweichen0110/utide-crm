from __future__ import annotations

import argparse
import email
from email.header import decode_header, make_header
import imaplib
import os
from pathlib import Path

from dotenv import load_dotenv


load_dotenv()


def decode_subject(message):
    return str(make_header(decode_header(message.get("Subject", ""))))


def decoded_part(part):
    payload = part.get_payload(decode=True) or b""
    return payload.decode(part.get_content_charset() or "utf-8", errors="replace")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--subject", default="UTIDE_SIGNATURE_TEMPLATE_DO_NOT_SEND"
    )
    args = parser.parse_args()
    output_dir = Path("data")
    output_dir.mkdir(exist_ok=True)

    mailbox = imaplib.IMAP4_SSL(
        os.environ["WECOM_MAIL_IMAP_HOST"],
        int(os.getenv("WECOM_MAIL_IMAP_PORT", "993")),
    )
    try:
        mailbox.login(
            os.environ["WECOM_MAIL_USERNAME"],
            os.environ["WECOM_MAIL_APP_PASSWORD"],
        )
        mailbox.select(os.getenv("WECOM_MAIL_DRAFTS_FOLDER", "Drafts"), readonly=True)
        status, data = mailbox.search(None, "ALL")
        target_number = None
        for number in (data[0].split() if status == "OK" and data else []):
            status, parts = mailbox.fetch(
                number, "(BODY.PEEK[HEADER.FIELDS (SUBJECT)])"
            )
            raw = next((part[1] for part in parts if isinstance(part, tuple)), b"")
            if raw and decode_subject(email.message_from_bytes(raw)) == args.subject:
                target_number = number
        if target_number is None:
            raise RuntimeError(f"Signature draft not found: {args.subject}")

        status, parts = mailbox.fetch(target_number, "(BODY.PEEK[])")
        raw = next((part[1] for part in parts if isinstance(part, tuple)), None)
        if status != "OK" or not raw:
            raise RuntimeError("Unable to read signature draft")
        message = email.message_from_bytes(raw)
        plain = ""
        html = ""
        for part in message.walk():
            if part.get_content_type() == "text/plain":
                plain = decoded_part(part)
            elif part.get_content_type() == "text/html":
                html = decoded_part(part)
        if not plain or not html:
            raise RuntimeError("Signature draft must contain plain-text and HTML parts")

        (output_dir / "wecom_email_signature.txt").write_text(
            plain.strip(), encoding="utf-8"
        )
        (output_dir / "wecom_email_signature.html").write_text(
            html.strip(), encoding="utf-8"
        )
    finally:
        try:
            mailbox.logout()
        except Exception:
            pass

    print("Imported plain-text and HTML email signature templates")


if __name__ == "__main__":
    main()
