"""
ZANDER Bridge
=============
Exposes Python capabilities to the HTML dashboard via QWebChannel.

Every slot that does I/O (network, email) runs on a daemon thread
so it never blocks Qt's event loop — the UI stays responsive.
Results come back via pyqtSignal → JS signal.connect().

Slots (called from JS):
    ask_zander(msg)    → emits ai_response(str)
    clear_memory()     → clears chat history
    fetch_emails()     → emits email_data(json_str)
    fetch_news()       → emits news_data(json_str)
    open_whatsapp()    → emits open_whatsapp_sig  (main.py handles the window)

Setup required in .env:
    OPENAI_API_KEY      = sk-...
    GMAIL_ADDRESS       = you@gmail.com
    GMAIL_APP_PASSWORD  = xxxx xxxx xxxx xxxx   (16-char Google App Password)
"""

import json
import os
import threading
import imaplib
import email as email_lib
from email.header import decode_header

import feedparser
from PyQt6.QtCore import QObject, pyqtSlot, pyqtSignal

from zander_intelligence import ZanderIntelligence

# ── OSINT / News sources ──────────────────────────────────────────────────────
# All free RSS — no API keys needed.
# Twitter/X requires a paid API; you can add it here when available.
NEWS_FEEDS = {
    "SECURITY": [
        "https://www.bleepingcomputer.com/feed/",
        "https://feeds.feedburner.com/TheHackersNews",
        "https://www.securityweek.com/feed",
    ],
    "TECH": [
        "https://techcrunch.com/feed/",
        "https://www.theverge.com/rss/index.xml",
        "https://feeds.arstechnica.com/arstechnica/index",
    ],
    "WORLD": [
        "https://feeds.bbci.co.uk/news/world/rss.xml",
        "https://news.google.com/rss?hl=en-US&gl=US&ceid=US:en",
        "https://www.aljazeera.com/xml/rss/all.xml",
    ],
    "CONFLICT": [
        "https://www.defensenews.com/arc/outboundfeeds/rss/category/global/",
        "https://news.google.com/rss/search?q=armed+conflict+war&hl=en",
        "https://www.janes.com/feeds/news",
    ],
}

# Max articles per feed before we move on
MAX_PER_FEED = 4


class Bridge(QObject):
    """Qt object exposed to JavaScript via QWebChannel."""

    # ── Signals (Python → JS) ─────────────────────────────────────────────────
    ai_response      = pyqtSignal(str)   # ZANDER chat reply
    email_data       = pyqtSignal(str)   # JSON array of emails
    news_data        = pyqtSignal(str)   # JSON array of articles
    open_whatsapp_sig = pyqtSignal()     # tells main.py to show the WA window
    status_update    = pyqtSignal(str)   # general status message for the UI

    def __init__(self):
        super().__init__()
        self.brain = ZanderIntelligence()

    # ── Chat ──────────────────────────────────────────────────────────────────

    @pyqtSlot(str)
    def ask_zander(self, message: str):
        """Fire-and-forget: runs AI call on daemon thread, emits ai_response."""
        threading.Thread(
            target=self._do_chat, args=(message,), daemon=True
        ).start()

    def _do_chat(self, message: str):
        try:
            response = self.brain.chat(message)
            self.ai_response.emit(response)
        except Exception as exc:
            self.ai_response.emit(f"System fault: {exc}")

    @pyqtSlot()
    def clear_memory(self):
        self.brain.clear_memory()

    # ── Email ─────────────────────────────────────────────────────────────────

    @pyqtSlot()
    def fetch_emails(self):
        """Fetch latest 25 Gmail messages via IMAP."""
        threading.Thread(target=self._do_fetch_emails, daemon=True).start()

    def _do_fetch_emails(self):
        addr = os.environ.get("GMAIL_ADDRESS", "").strip()
        pw   = os.environ.get("GMAIL_APP_PASSWORD", "").strip()

        # ── Credentials missing ───────────────────────────────────────────────
        if not addr or not pw:
            self.email_data.emit(json.dumps({
                "error": (
                    "Gmail not connected. Add to your .env file:\n"
                    "  GMAIL_ADDRESS=you@gmail.com\n"
                    "  GMAIL_APP_PASSWORD=xxxx xxxx xxxx xxxx\n\n"
                    "Generate an App Password at:\n"
                    "  Google Account → Security → 2-Step Verification → App Passwords"
                )
            }))
            return

        try:
            mail = imaplib.IMAP4_SSL("imap.gmail.com", 993)
            mail.login(addr, pw)
            mail.select("inbox")

            # Fetch IDs of last 25 messages
            _, data = mail.search(None, "ALL")
            ids = data[0].split()
            latest = ids[-25:][::-1]   # newest first

            emails = []
            for eid in latest:
                try:
                    _, raw = mail.fetch(eid, "(RFC822 FLAGS)")
                    flags = raw[0][0] if raw and raw[0] else b""
                    unread = b"\\Seen" not in flags

                    msg = email_lib.message_from_bytes(raw[0][1])

                    subject = _decode_header_field(msg.get("Subject", "(No Subject)"))
                    sender  = _decode_header_field(msg.get("From", "Unknown"))
                    date    = msg.get("Date", "")

                    # Body preview
                    preview = _extract_preview(msg)

                    emails.append({
                        "from":    sender,
                        "subject": subject,
                        "preview": preview,
                        "date":    date,
                        "unread":  unread,
                    })
                except Exception:
                    continue

            mail.logout()
            self.email_data.emit(json.dumps({"emails": emails}))

        except imaplib.IMAP4.error as exc:
            self.email_data.emit(json.dumps({
                "error": (
                    f"IMAP login failed: {exc}\n\n"
                    "Make sure your App Password is correct and IMAP is enabled in Gmail:\n"
                    "  Gmail → Settings → See all settings → Forwarding and POP/IMAP → Enable IMAP"
                )
            }))
        except Exception as exc:
            self.email_data.emit(json.dumps({"error": str(exc)}))

    # ── News / OSINT ──────────────────────────────────────────────────────────

    @pyqtSlot()
    def fetch_news(self):
        """Scrape RSS feeds across all categories, emit consolidated list."""
        threading.Thread(target=self._do_fetch_news, daemon=True).start()

    def _do_fetch_news(self):
        articles = []

        for category, urls in NEWS_FEEDS.items():
            for url in urls:
                try:
                    feed = feedparser.parse(url)
                    source_name = feed.feed.get("title", url.split("/")[2])

                    for entry in feed.entries[:MAX_PER_FEED]:
                        # Strip HTML from summary
                        summary = entry.get("summary", "")
                        summary = _strip_html(summary)[:200]

                        articles.append({
                            "title":     entry.get("title", "Untitled")[:140],
                            "summary":   summary,
                            "link":      entry.get("link", ""),
                            "source":    source_name,
                            "category":  category,
                            "published": entry.get("published", ""),
                        })
                except Exception:
                    # Individual feed failure should never crash the whole fetch
                    pass

        self.news_data.emit(json.dumps({"articles": articles}))

    # ── WhatsApp ──────────────────────────────────────────────────────────────

    @pyqtSlot()
    def open_whatsapp(self):
        """
        Signal main.py to show the dedicated WhatsApp Web window.
        WhatsApp uses a persistent profile so the QR scan is only needed once.
        """
        self.open_whatsapp_sig.emit()


# ── Helpers ────────────────────────────────────────────────────────────────────

def _decode_header_field(raw: str) -> str:
    """Decode RFC2047-encoded email header fields safely."""
    try:
        parts = decode_header(raw)
        decoded = []
        for part, enc in parts:
            if isinstance(part, bytes):
                decoded.append(part.decode(enc or "utf-8", errors="ignore"))
            else:
                decoded.append(str(part))
        return " ".join(decoded).strip()
    except Exception:
        return raw or ""


def _extract_preview(msg) -> str:
    """Extract a short text preview from an email message object."""
    try:
        if msg.is_multipart():
            for part in msg.walk():
                if part.get_content_type() == "text/plain":
                    payload = part.get_payload(decode=True)
                    if payload:
                        return payload.decode("utf-8", errors="ignore")[:220].strip().replace("\n", " ")
        else:
            payload = msg.get_payload(decode=True)
            if payload:
                return payload.decode("utf-8", errors="ignore")[:220].strip().replace("\n", " ")
    except Exception:
        pass
    return ""


def _strip_html(text: str) -> str:
    """Remove HTML tags from RSS summaries."""
    import re
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip()