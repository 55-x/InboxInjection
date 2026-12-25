import imaplib
import re
from dataclasses import dataclass
from email import message_from_bytes
from email.message import EmailMessage
from email.utils import formatdate, formataddr, make_msgid

from .oauth import ANDROID_ID, GMAIL_APP, GMAIL_SERVICE, get_scoped_token

IMAP_HOST = "imap.gmail.com"
IMAP_PORT = 993
INBOX = "INBOX"
EMAIL_RE = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")


@dataclass
class InjectionDetails:
    from_name: str = ""
    from_email: str = ""
    reply_to: str = ""
    subject: str = ""
    html_body: str = ""


def pick_email_details() -> InjectionDetails:
    from_name = input("From name: ").strip()
    from_email = input("From email: ").strip()
    reply_to = input("Reply email (Reply-To): ").strip()
    subject = input("Subject: ").strip()
    print("HTML body (empty line to finish):")
    lines = []
    while True:
        line = input()
        if not line:
            break
        lines.append(line)
    return InjectionDetails(
        from_name=from_name,
        from_email=from_email,
        reply_to=reply_to,
        subject=subject,
        html_body="\n".join(lines),
    )


def validate_details(details: InjectionDetails) -> str | None:
    if not details.subject:
        return "Subject is required."
    if not details.html_body:
        return "Email body is required."
    if details.from_email and not EMAIL_RE.fullmatch(details.from_email):
        return "Invalid sender email address."
    if details.reply_to and not EMAIL_RE.fullmatch(details.reply_to):
        return "Invalid reply-to email address."
    return None


def build_xoauth2_string(email: str, access_token: str) -> bytes:
    return f"user={email}\x01auth=Bearer {access_token}\x01\x01".encode("utf-8")


def resolve_gmail_token(
    gmail_user: str,
    access_token: str = "",
    master_token: str = "",
    android_id: str = ANDROID_ID,
) -> str | None:
    if access_token:
        return access_token
    if master_token:
        return get_scoped_token(gmail_user, master_token, android_id, GMAIL_SERVICE, GMAIL_APP)
    return None


def build_email_message(gmail_user: str, details: InjectionDetails) -> bytes:
    msg = EmailMessage()
    msg["X-Gmail-Labels"] = "Inbox"
    if details.from_email:
        msg["From"] = (
            formataddr((details.from_name, details.from_email))
            if details.from_name
            else details.from_email
        )
    else:
        msg["From"] = gmail_user
    msg["To"] = gmail_user
    if details.reply_to:
        msg["Reply-To"] = details.reply_to
    msg["Subject"] = details.subject
    msg["Date"] = formatdate(localtime=True)
    msg["Message-ID"] = make_msgid()
    plain = re.sub(r"<[^>]+>", "", details.html_body)
    msg.set_content(plain)
    msg.add_alternative(details.html_body, subtype="html")
    return msg.as_bytes()


def imap_test_connect(
    gmail_user: str,
    access_token: str = "",
    *,
    master_token: str = "",
    android_id: str = ANDROID_ID,
    host: str = IMAP_HOST,
    port: int = IMAP_PORT,
) -> dict:
    token = resolve_gmail_token(gmail_user, access_token, master_token, android_id)
    if not token:
        return {"ok": False, "error": "No Gmail access token or master token available."}
    try:
        with imaplib.IMAP4_SSL(host, port) as mail:
            mail.authenticate("XOAUTH2", lambda _: build_xoauth2_string(gmail_user, token))
        return {"ok": True}
    except (imaplib.IMAP4.error, OSError) as e:
        return {"ok": False, "error": str(e)}


def imap_inject(
    gmail_user: str,
    access_token: str = "",
    details: InjectionDetails | None = None,
    *,
    master_token: str = "",
    android_id: str = ANDROID_ID,
    mailbox: str = INBOX,
    host: str = IMAP_HOST,
    port: int = IMAP_PORT,
) -> dict:
    details = details or InjectionDetails()
    error = validate_details(details)
    if error:
        return {"ok": False, "error": error}

    token = resolve_gmail_token(gmail_user, access_token, master_token, android_id)
    if not token:
        return {"ok": False, "error": "No Gmail access token or master token available."}

    raw = build_email_message(gmail_user, details)
    try:
        print(f"[*] IMAP: connecting to {host}:{port}...")
        with imaplib.IMAP4_SSL(host, port) as mail:
            mail.authenticate("XOAUTH2", lambda _: build_xoauth2_string(gmail_user, token))
            print("[*] IMAP: XOAUTH2 authenticated; sending APPEND...")
            status, response = mail.append(mailbox, "", None, raw)
            print(f"[*] IMAP: APPEND returned {status}: {response}")
        if status != "OK":
            message = b" ".join(part for part in response if part).decode("utf-8", "replace")
            return {"ok": False, "error": message or "IMAP APPEND failed."}

        verified = None
        try:
            sel_status, _ = mail.select(mailbox)
            if sel_status == "OK":
                msg_id = message_from_bytes(raw)["Message-ID"]
                search_status, data = mail.search(None, "HEADER", "Message-ID", msg_id)
                verified = search_status == "OK" and bool(data and data[0].split())
        except (imaplib.IMAP4.error, OSError):
            pass
        return {"ok": True, "gmailUser": gmail_user, "verified": verified}
    except (imaplib.IMAP4.error, OSError) as e:
        return {"ok": False, "error": str(e)}


inject_email_via_imap = imap_inject
