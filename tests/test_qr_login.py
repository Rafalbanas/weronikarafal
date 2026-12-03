import base64
import re
import subprocess
import unittest
from pathlib import Path
from unittest.mock import patch

import png

import test_admin
from test_guests import BASE
from wedding.store import authenticate_invitation, connect, digest, format_code, invitation, revoke


ROOT = Path(__file__).resolve().parents[1]


def decode_png(data):
    width, height, rows, _ = png.Reader(bytes=data).asRGBA8()
    pixels = b"".join(bytes(row) for row in rows)
    return subprocess.run(
        ["node", "-e", """
        const jsQR = require('./assets/jsqr.min.js');
        const pixels = Uint8ClampedArray.from(require('node:fs').readFileSync(0));
        process.stdout.write(jsQR(pixels, +process.argv[1], +process.argv[2])?.data || '');
        """, str(width), str(height)], input=pixels, capture_output=True, check=True, cwd=ROOT
    ).stdout.decode()


class QrLoginTests(unittest.TestCase):
    setUp = test_admin.AdminTests.setUp
    get = test_admin.AdminTests.get
    post = test_admin.AdminTests.post
    token = test_admin.AdminTests.token
    admin_login = test_admin.AdminTests.admin_login
    action = test_admin.AdminTests.action
    code = test_admin.AdminTests.code

    def decode_issued_qr(self, page):
        image = re.search(r'<img class="invitation-qr" src="(data:image/png;base64,([^"]+))"', page.text)
        self.assertIsNotNone(image)
        self.assertIn(f'href="{image[1]}" download="kod-zaproszenia.png"', page.text)
        self.assertIn("no-store", page.headers["Cache-Control"])
        self.assertIn("noindex", page.headers["X-Robots-Tag"])
        return decode_png(base64.b64decode(image[2], validate=True))

    def submit(self, client, code, **kwargs):
        return self.post("/login", {"csrf_token": self.token(client=client), "code": code}, client, **kwargs)

    def test_create_qr_contains_only_the_printed_code_and_opens_its_invitation(self):
        anonymous = self.app.test_client()
        payload = {"name": "Nowy gość QR"}
        unauthorized = self.post("/admin/guests", dict(payload, csrf_token=self.token(client=anonymous)), anonymous)
        self.assertEqual(unauthorized.status_code, 303)
        self.assertNotIn("data:image/png", unauthorized.text)
        self.assertEqual(self.admin_login().status_code, 303)
        created = self.post("/admin/guests", dict(payload, csrf_token=self.token("/admin")))
        code = self.decode_issued_qr(created)
        self.assertEqual(code, self.code(created))
        self.assertNotIn(code, self.get("/admin").text)
        self.assertNotIn("data:image/png", self.get("/admin").text)
        response = self.submit(anonymous, code)
        self.assertEqual(response.status_code, 303)
        self.assertEqual(response.location, "/guest")
        self.assertIn('<p class="guest-name">Nowy gość QR</p>', self.get(client=anonymous).text)
        self.assertNotIn(code, response.headers["Set-Cookie"])

    def test_rotation_and_revocation_invalidate_qr_and_existing_sessions(self):
        self.admin_login()
        first = self.decode_issued_qr(self.action())
        guest = self.app.test_client()
        self.assertEqual(self.submit(guest, first).status_code, 303)
        second = self.decode_issued_qr(self.action())
        self.assertNotEqual(first, second)
        self.assertEqual(self.get(client=guest).status_code, 303)
        self.assertEqual(self.submit(guest, first).status_code, 401)
        self.assertEqual(self.submit(guest, second).status_code, 303)
        self.assertEqual(self.action("revoke").status_code, 303)
        self.assertEqual(self.get(client=guest).status_code, 303)
        self.assertEqual(self.submit(guest, second).status_code, 401)

    def test_existing_code_can_be_turned_into_qr_without_rotating_or_logging_out(self):
        guest = self.app.test_client()
        self.assertEqual(self.submit(guest, self.alice_code).status_code, 303)
        self.admin_login()
        existing = self.action("qr", code=self.alice_code.upper())
        self.assertEqual(self.decode_issued_qr(existing), self.alice_code)
        self.assertIn("sesje gości nie zostały zmienione", existing.text)
        self.assertEqual(self.get(client=guest).status_code, 200)
        self.assertEqual(self.submit(self.app.test_client(), self.alice_code).status_code, 303)

    def test_existing_legacy_code_can_be_turned_into_qr_without_changing_legacy_hash(self):
        legacy = "abcdefab" * 4
        with connect(self.app.config["DATABASE"]) as db:
            db.execute("UPDATE guests SET code_id=NULL, code_hash=? WHERE id=?", (digest(legacy), self.alice))
        self.admin_login()
        existing = self.action("qr", code=legacy)
        code = self.decode_issued_qr(existing)
        self.assertEqual(code, format_code(legacy))
        with connect(self.app.config["DATABASE"]) as db:
            row = db.execute("SELECT code_hash, code_id FROM guests WHERE id=?", (self.alice,)).fetchone()
            self.assertEqual(tuple(row), (digest(legacy), None))
        self.assertEqual(self.submit(self.app.test_client(), code).status_code, 303)

    def test_existing_qr_requires_admin_csrf_and_code_of_chosen_active_invitation(self):
        self.admin_login()
        path = "/admin/guests/" + self.alice
        self.assertEqual(self.post(path, {"action": "qr", "code": self.alice_code}).status_code, 400)
        guest = self.app.test_client()
        result = self.post(path, {"action": "qr", "code": self.alice_code,
                                 "csrf_token": self.token(client=guest)}, guest)
        self.assertEqual(result.status_code, 303)
        self.assertEqual(result.location, "/admin/login")
        for invalid in ("not-a-code", self.bob_code):
            result = self.action("qr", code=invalid)
            self.assertEqual(result.location, "/admin#guest-" + self.alice)
            self.assertNotIn("data:image/png", result.text)
            admin = self.get("/admin")
            self.assertIn("Kod nie pasuje", admin.text)
            self.assertNotIn(invalid, admin.text)
        with connect(self.app.config["DATABASE"]) as db:
            revoke(db, self.alice)
        self.assertEqual(self.action("qr", code=self.alice_code).status_code, 303)

    def test_dashboard_keeps_edit_form_and_offers_qr_only_for_active_invitations(self):
        self.admin_login()
        with connect(self.app.config["DATABASE"]) as db:
            revoke(db, self.bob)
        page = self.get("/admin?lang=en").text

        def invitation_controls(guest_id):
            return page.split(f'<article id="guest-{guest_id}"', 1)[1].split("</article>", 1)[0]

        active = invitation_controls(self.alice)
        inactive = invitation_controls(self.bob)
        self.assertIn('name="action" value="edit"', active)
        self.assertIn('name="action" value="edit"', inactive)
        self.assertIn('name="action" value="qr"', active)
        self.assertNotIn('name="action" value="qr"', inactive)
        self.assertNotIn("Utwórz QR z posiadanego kodu", active)
        self.assertEqual(self.action("qr", code=self.bob_code).status_code, 303)
        self.assertIn("The code does not match this active invitation.", self.get("/admin").text)

    def test_scanner_uses_the_csrf_protected_rate_limited_form(self):
        page = self.get("/login?lang=en")
        self.assertIn('action="/login"', page.text)
        self.assertIn("Have a QR code?", page.text)
        self.assertIn('<input id="qr-file" type="file"', page.text)
        self.assertIn("camera=(self)", page.headers["Permissions-Policy"])
        self.assertIn("img-src 'self' data: blob:", page.headers["Content-Security-Policy"])
        for path in ("/", "/admin/login"):
            page = self.get(path)
            self.assertNotIn("jsqr.min.js", page.text)
            self.assertIn("camera=()", page.headers["Permissions-Policy"])
            self.assertNotIn("blob:", page.headers["Content-Security-Policy"])
        for filename in ("jsqr.min.js", "qr-login.js"):
            with self.get("/assets/" + filename) as asset:
                self.assertEqual(asset.status_code, 200)

        self.admin_login()
        code = self.decode_issued_qr(self.action())
        guest = self.app.test_client()
        self.assertEqual(self.post("/login", {"code": code}, guest).status_code, 400)
        self.assertEqual(self.submit(guest, code, headers={"Origin": "https://other.example"}).status_code, 400)
        self.assertEqual(guest.get("/login?code=" + code, base_url=BASE).status_code, 200)
        self.assertEqual(self.get(client=guest).status_code, 303)
        for _ in range(self.app.config["LOGIN_LIMIT"]):
            self.assertEqual(self.submit(self.app.test_client(), "0" * 48).status_code, 401)
        response = self.submit(guest, code)
        self.assertEqual(response.status_code, 429)
        self.assertNotIn(code, response.text)

    def test_code_rotated_after_verification_cannot_start_a_session(self):
        def verify_then_rotate(db, code):
            person = authenticate_invitation(db, code)
            self.assertIsNotNone(person)
            with connect(self.app.config["DATABASE"]) as writer:
                invitation(writer, person["name"], guest_id=person["id"])
            return person

        with patch("app.authenticate_invitation", side_effect=verify_then_rotate):
            self.assertEqual(self.submit(self.client, self.alice_code).status_code, 401)
        with connect(self.app.config["DATABASE"]) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM sessions").fetchone()[0], 0)
