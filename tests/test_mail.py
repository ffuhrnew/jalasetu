"""Mail by text command, without a network:  python3 -m unittest discover tests"""
import email
import email.header
import os
import sys
import time
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "bridge"))

from mail import Mailer, address_list  # noqa: E402
from router import Router  # noqa: E402
from settings import Settings  # noqa: E402

TO = "someone@example.org"


class FakeSmtp:
    """Stands in for the smtplib module and remembers what would have been sent."""
    sent = []
    fail = False

    def __init__(self, server, port, timeout=None):
        self.port = port
        self.logged_in = False
        self.tls = False

    @classmethod
    def SMTP(cls, *args, **kwargs):
        return cls(*args, **kwargs)

    SMTP_SSL = SMTP

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def starttls(self):
        self.tls = True

    def login(self, user, password):
        if FakeSmtp.fail:
            raise OSError("down")
        self.logged_in = True

    def sendmail(self, sender, recipients, text):
        assert self.logged_in
        FakeSmtp.sent.append((sender, recipients, text, self.tls))


def mailer(**kw):
    values = dict(server="smtp.example.org", port=587, user="bridge@example.org", password="x",
                  allowed={TO}, per_hour=2, smtp=FakeSmtp)
    values.update(kw)
    return Mailer(**values)


class Sending(unittest.TestCase):
    def setUp(self):
        FakeSmtp.sent, FakeSmtp.fail = [], False

    def test_sends_to_an_allowed_address(self):
        answer = mailer().handle(f"#SEND#MAIL#{TO}#Hello#text with # inside", "meshtastic")
        self.assertEqual(answer, "[MAIL] sent")
        sender, recipients, body, tls = FakeSmtp.sent[0]
        self.assertEqual((sender, recipients, tls), ("bridge@example.org", [TO], True))
        parsed = email.message_from_string(body)
        self.assertEqual(str(email.header.make_header(email.header.decode_header(parsed["Subject"]))), "Hello")
        self.assertIn("text with # inside", parsed.get_payload(decode=True).decode())

    def test_command_and_address_ignore_case(self):
        self.assertEqual(mailer().handle(f"#send#mail#{TO.upper()}#s#t", "lxmf"), "[MAIL] sent")

    def test_other_recipient_is_refused(self):
        self.assertEqual(mailer().handle("#SEND#MAIL#evil@example.net#s#t", "meshcore"),
                         "[MAIL] recipient not allowed")
        self.assertEqual(FakeSmtp.sent, [])

    def test_several_recipients_in_one_field_are_refused(self):
        self.assertEqual(mailer().handle(f"#SEND#MAIL#{TO},evil@example.net#s#t", "x"),
                         "[MAIL] recipient not allowed")

    def test_limit_per_hour_and_it_runs_out(self):
        now = [1000.0]
        m = mailer(clock=lambda: now[0])
        self.assertEqual(m.handle(f"#SEND#MAIL#{TO}#a#1", "x"), "[MAIL] sent")
        self.assertEqual(m.handle(f"#SEND#MAIL#{TO}#a#2", "x"), "[MAIL] sent")
        self.assertEqual(m.handle(f"#SEND#MAIL#{TO}#a#3", "x"), "[MAIL] limit reached, try later")
        now[0] += 3601
        self.assertEqual(m.handle(f"#SEND#MAIL#{TO}#a#4", "x"), "[MAIL] sent")

    def test_failed_attempts_count_and_hide_the_cause(self):
        FakeSmtp.fail = True
        m = mailer()
        self.assertEqual(m.handle(f"#SEND#MAIL#{TO}#a#1", "x"), "[MAIL] failed, see the log")
        m.handle(f"#SEND#MAIL#{TO}#a#2", "x")
        self.assertEqual(m.handle(f"#SEND#MAIL#{TO}#a#3", "x"), "[MAIL] limit reached, try later")

    def test_line_breaks_in_the_subject_cannot_add_headers(self):
        mailer().handle(f"#SEND#MAIL#{TO}#hi\r\nBcc: evil@example.net#text", "x")
        parsed = email.message_from_string(FakeSmtp.sent[0][2])
        self.assertIsNone(parsed["Bcc"])
        self.assertEqual(len(parsed.get_all("Subject")), 1)

    def test_wrong_format(self):
        self.assertIn("format", mailer().handle(f"#SEND#MAIL#{TO}#only subject", "x"))
        self.assertIn("format", mailer().handle("#SEND#MAIL#", "x"))

    def test_off_without_setup(self):
        self.assertFalse(mailer(allowed=set()).enabled)
        self.assertFalse(mailer(password="").enabled)
        self.assertEqual(mailer(allowed=set()).handle(f"#SEND#MAIL#{TO}#s#t", "x"),
                         "[MAIL] not enabled on this bridge")

    def test_port_465_uses_ssl_without_starttls(self):
        mailer(port=465).handle(f"#SEND#MAIL#{TO}#s#t", "x")
        self.assertFalse(FakeSmtp.sent[0][3])


class Settings_(unittest.TestCase):
    def test_typo_in_the_list_is_loud(self):
        with self.assertRaises(ValueError):
            address_list("someone@example.org, nonsense")
        self.assertEqual(address_list("A@Example.org, b@example.org"), {"a@example.org", "b@example.org"})

    def test_read_from_env(self):
        s = Settings({"SMTP_SERVER": "s", "SMTP_USER": "u", "SMTP_PASS": "p", "MAIL_ALLOWED": TO})
        self.assertEqual((s.smtp_port, s.mail_per_hour, s.mail_allowed), (587, 5, {TO}))
        self.assertEqual(Settings({}).mail_allowed, set())


class Side:
    def __init__(self):
        self.sent, self.dms = [], []

    def send(self, text):
        self.sent.append(text)

    def send_dm(self, to, text):
        self.dms.append((to, text))


class Routing(unittest.TestCase):
    def setUp(self):
        FakeSmtp.sent, FakeSmtp.fail = [], False
        self.router = Router(mailer())
        self.router.sides = {n: Side() for n in ("meshtastic", "meshcore", "lxmf")}

    def wait(self):
        for _ in range(100):
            if any(s.sent or s.dms for s in self.router.sides.values()):
                return
            time.sleep(0.05)

    def test_command_is_answered_where_it_came_from_and_not_passed_on(self):
        self.router.route("meshtastic", "ch", "Anna", f"#SEND#MAIL#{TO}#s#t")
        self.wait()
        sides = self.router.sides
        self.assertEqual(sides["meshtastic"].sent, ["[MAIL] sent"])
        self.assertEqual(sides["meshcore"].sent, [])
        self.assertEqual(sides["lxmf"].sent + sides["lxmf"].dms, [])

    def test_lxmf_gets_a_private_answer(self):
        self.router.route("lxmf", "", "ab" * 16, f"#SEND#MAIL#{TO}#s#t")
        self.wait()
        self.assertEqual(self.router.sides["lxmf"].dms, [("ab" * 16, "[MAIL] sent")])
        self.assertEqual(self.router.sides["meshtastic"].sent, [])

    def test_ordinary_messages_still_go_through(self):
        self.router.route("meshtastic", "ch", "Anna", "hello")
        self.assertEqual(self.router.sides["meshcore"].sent, ["[MT/ch/Anna] hello"])


if __name__ == "__main__":
    unittest.main()
