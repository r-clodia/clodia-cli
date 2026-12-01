"""`clodia packs` against a fake agent-server (httpx.MockTransport)."""
from __future__ import annotations

import argparse
import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

import httpx

from clodia_cli import packs


class Fake:
    def __init__(self):
        self.calls: list[tuple[str, str, bytes]] = []

    def __call__(self, req: httpx.Request) -> httpx.Response:
        body = req.read()
        self.calls.append((req.method, req.url.path, body))
        if req.headers.get("authorization") != "Bearer T":
            return httpx.Response(401, json={"detail": "no token"})
        route = (req.method, req.url.path)
        if route == ("GET", "/clodia/packs"):
            return httpx.Response(200, json=[{"name": "tomato", "version": "0.33.1", "has_upstream": False,
                                              "setup_pending": True, "setup_pending_reason": "pip"}])
        if route == ("POST", "/clodia/packs/import"):
            assert b'filename="tomato-pack.zip"' in body
            return httpx.Response(200, json={"kind": "pack", "pack": "tomato", "version": "0.33.1",
                                             "agents": ["tomato.officer"], "plugins": [{"plugin": "tomato"}],
                                             "pack_ops": {"scheduled": True}})
        if route == ("POST", "/clodia/packs/import-url"):
            return httpx.Response(400, json={"error": "URL non valido"})
        if route == ("POST", "/clodia/packs/update-all"):
            return httpx.Response(200, json={"packs": [{"name": "google-pack", "version": "1.2.0", "setup_done": True}],
                                             "agents_restarted": 3})
        if route == ("GET", "/tools"):
            return httpx.Response(200, json={"connectors": [
                {"id": "letterhead", "transport": "stdio", "operational": False,
                 "issues": [{"detail": "unhandled errors in a TaskGroup"}]},
                {"id": "leads", "transport": "stdio", "operational": True},
                {"id": "gmail", "provider": "google", "operational": True}]})
        return httpx.Response(404, json={"detail": "not found"})


def run(argv: list[str], fake: Fake, token: str = "T") -> tuple[str, int]:
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    packs.add_parser(sub, lambda: httpx.Client(base_url="http://x", transport=httpx.MockTransport(fake),
                                              headers={"Authorization": f"Bearer {token}"}))
    args = p.parse_args(argv)
    out = io.StringIO()
    code = 0
    with contextlib.redirect_stdout(out):
        try:
            args.func(args)
        except SystemExit as e:
            code = e.code if isinstance(e.code, int) else 1
            if not isinstance(e.code, int):
                print(e.code)
    return out.getvalue(), code


class PacksTests(unittest.TestCase):
    def test_list(self):
        out, code = run(["packs"], Fake())
        self.assertEqual(code, 0)
        self.assertIn("tomato", out)
        self.assertIn("setup da fare: pip", out)

    def test_list_json(self):
        for argv in (["packs", "--json"], ["packs", "--json", "list"], ["packs", "list", "--json"]):
            out, _ = run(argv, Fake())
            self.assertEqual(json.loads(out)[0]["name"], "tomato", argv)

    def test_import_zip(self):
        with tempfile.TemporaryDirectory() as d:
            z = Path(d) / "tomato-pack.zip"
            z.write_bytes(b"PK\x03\x04fake")
            fake = Fake()
            out, code = run(["packs", "import", str(z)], fake)
        self.assertEqual(code, 0)
        self.assertEqual(fake.calls[0][:2], ("POST", "/clodia/packs/import"))
        self.assertIn("Importato: tomato 0.33.1", out)
        self.assertIn("agenti: tomato.officer", out)
        self.assertIn("riconciliazione avviata", out)

    def test_import_refuses_what_is_not_a_zip(self):
        fake = Fake()
        out, code = run(["packs", "import", "/nope/pack.tar"], fake)
        self.assertEqual(code, 1)
        self.assertEqual(fake.calls, [])

    def test_import_url_error_is_the_servers_message(self):
        out, code = run(["packs", "import", "https://example.org/p.zip"], Fake())
        self.assertEqual(code, 1)
        self.assertIn("URL non valido", out)

    def test_update_all(self):
        out, code = run(["packs", "update", "--all"], Fake())
        self.assertEqual(code, 0)
        self.assertIn("google-pack: 1.2.0 — setup ok", out)
        self.assertIn("agenti riavviati: 3", out)

    def test_mcp_exits_1_when_a_backend_is_down(self):
        out, code = run(["packs", "mcp"], Fake())
        self.assertEqual(code, 1)
        self.assertIn("letterhead", out)
        self.assertIn("NON operativo", out)
        self.assertNotIn("gmail", out)
        out, code = run(["packs", "mcp", "leads"], Fake())
        self.assertEqual(code, 0)

    def test_not_admin(self):
        out, code = run(["packs"], Fake(), token="other")
        self.assertEqual(code, 1)
        self.assertIn("Non autorizzato (401)", out)


if __name__ == "__main__":
    unittest.main()
