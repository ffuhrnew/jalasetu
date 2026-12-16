"""Send e-mail on request of a text message:  #SEND#MAIL#address#subject#text

The radio side of the bridge is not authenticated: everybody who knows the
channel key could write. So mail is OFF unless it is set up completely, goes
ONLY to addresses on a list in jalasetu.env, and is limited per hour.
Answers are short (they travel over LoRa) and never contain error details.
"""
import collections
import logging
import re
import smtplib
import threading
import time
from email.header import Header
from email.mime.text import MIMEText
from email.utils import formatdate, make_msgid

log = logging.getLogger("bridge")

COMMAND = re.compile(r"^\s*#SEND#MAIL#", re.IGNORECASE)
ADDRESS = re.compile(r"^[^\s@<>,;\"'()\\]+@[^\s@<>,;\"'()\\]+\.[^\s@<>,;\"'()\\]+$")
MAX_SUBJECT = 100
MAX_BODY = 1000
FORMAT = "[MAIL] format: #SEND#MAIL#address#subject#text"


def address_list(text):
    """Parse a comma separated list of e-mail addresses, refusing typos loudly."""
    result = set()
    for item in filter(None, (part.strip().lower() for part in (text or "").split(","))):
        if not ADDRESS.match(item):
            raise ValueError(f"not an e-mail address: {item}")
        result.add(item)
    return result


def _plain(text):
    """No line breaks or control characters: they would allow header injection."""
    return re.sub(r"[\x00-\x1f\x7f]+", " ", text).strip()


class Mailer:
    def __init__(self, server="", port=587, user="", password="", sender="",
                 allowed=(), per_hour=5, smtp=smtplib, clock=time.time):
        self.server, self.port, self.user, self.password = server, port, user, password
        self.sender = sender or user
        self.allowed = {a.lower() for a in allowed}
        self.per_hour = per_hour
        self._smtp = smtp
        self._clock = clock
        self._times = collections.deque()
        self._lock = threading.Lock()

    @property
    def enabled(self):
        return bool(self.server and self.user and self.password and self.allowed)

    @staticmethod
    def is_command(text):
        return bool(COMMAND.match(text))

    def _allowed_now(self):
        """Count this attempt; failed ones count too, so errors cannot be used to hammer."""
        now = self._clock()
        with self._lock:
            while self._times and now - self._times[0] > 3600:
                self._times.popleft()
            if len(self._times) >= self.per_hour:
                return False
            self._times.append(now)
            return True

    def handle(self, text, origin):
        """Run one command and return the short answer. Blocks while sending."""
        if not self.enabled:
            return "[MAIL] not enabled on this bridge"
        parts = COMMAND.sub("", text.strip(), count=1).split("#", 2)
        if len(parts) < 3 or not parts[2].strip():
            return FORMAT
        to, subject, body = parts[0].strip().lower(), _plain(parts[1]), parts[2].strip()
        if to not in self.allowed:
            log.warning("mail to a recipient that is not on the list was refused")
            return "[MAIL] recipient not allowed"
        if not self._allowed_now():
            log.warning("mail limit reached (%d per hour)", self.per_hour)
            return "[MAIL] limit reached, try later"
        message = MIMEText(f"{body[:MAX_BODY]}\n\n-- sent over {origin} by the bridge", "plain", "utf-8")
        message["Subject"] = Header(subject[:MAX_SUBJECT] or "(no subject)", "utf-8")
        message["From"] = self.sender
        message["To"] = to
        message["Date"] = formatdate(localtime=True)
        message["Message-ID"] = make_msgid()
        try:
            if self.port == 465:
                client = self._smtp.SMTP_SSL(self.server, self.port, timeout=15)
            else:
                client = self._smtp.SMTP(self.server, self.port, timeout=15)
            with client:
                if self.port != 465:
                    client.starttls()
                client.login(self.user, self.password)
                client.sendmail(self.sender, [to], message.as_string())
        except Exception as error:  # the cause goes to the log, not over the air
            log.error("mail could not be sent: %s", type(error).__name__)
            return "[MAIL] failed, see the log"
        log.info("mail sent over %s", origin)
        return "[MAIL] sent"
