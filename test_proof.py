"""Deterministic tests for the Pull the Plug public CLI (standard library only)."""
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import unittest

import proof

SCRIPT = Path(__file__).with_name("proof.py")
STAGES = ("before", "old_fixture_shut_down", "retargeted")


def run(*args, flags=(), env=None):
    return subprocess.run(
        [sys.executable, "-B", *flags, str(SCRIPT), *args],
        capture_output=True, check=False, timeout=8, env=env,
    )


class PublicCLI(unittest.TestCase):
    def successful(self, *args, **kwargs):
        result = run(*args, **kwargs)
        self.assertEqual(result.returncode, 0, result.stderr.decode())
        self.assertEqual(result.stderr, b"")
        return result.stdout

    def test_default_preserves_original_receipt(self):
        row = json.loads(self.successful())
        self.assertEqual(row["fixture"], "lunch-counter")
        expected = sha256(proof.LUNCH.content).hexdigest()
        self.assertEqual([row[s]["menu_signature"] for s in STAGES], [expected] * 3)
        self.assertEqual([row[s]["order_page"] for s in STAGES],
                         [proof.CORRECT_ORDER, "Connection refused", proof.CORRECT_ORDER])
        for stage in STAGES:
            self.assertEqual(row[stage]["menu"], "seen")
        c = row["negative_controls"]
        self.assertEqual(len(c), 7)
        self.assertEqual(c["wrong_item"]["menu"], "not verified")
        self.assertEqual(c["wrong_price"]["menu"], "not verified")
        self.assertEqual(c["wrong_order"]["order_page"], "Wrong order page")
        self.assertEqual(c["redirect"]["order_page"], "HTTP 302")
        for case in ("wrong_path", "unapproved_origin"):
            self.assertEqual(c[case]["order_page"], proof.DENIED)
        self.assertEqual(c["duplicate_order_link"]["order_page"], "One explicit order link expected")

    def test_bike_receipt_form_declaration_and_real_closed_listener(self):
        row = json.loads(self.successful("--fixture", "bike-repair"))
        self.assertEqual(row["fixture"], "bike-repair")
        self.assertEqual([row[s]["quote_page"] for s in STAGES],
                         [proof.CORRECT_QUOTE, "Connection refused", proof.CORRECT_QUOTE])
        self.assertEqual(len({row[s]["brochure_signature"] for s in STAGES}), 1)
        self.assertIn("no form submitted", row["retargeted"]["quote_form"])
        c = row["negative_controls"]
        self.assertEqual(len(c), 9)
        self.assertEqual(c["wrong_form_method"]["quote_form"], "Unexpected quote form contract")
        self.assertEqual(c["wrong_form_field"]["quote_form"], "Unexpected quote form contract")
        self.assertEqual(c["duplicate_quote_form"]["quote_page"], "One explicit quote form expected")
        routes = row["legacy_redirect"]
        self.assertEqual(routes["baseline"], {"http_status": 301,
                                              "location_contract": "matched",
                                              "target_signature": sha256(proof.HOURS).hexdigest()})
        self.assertEqual([routes[key]["location_contract"] for key in
                          ("wrong_location", "missing_location", "wrong_status")], ["not matched"] * 3)
        self.assertEqual(routes["wrong_target_content"]["location_contract"], "matched")
        self.assertIsNone(routes["wrong_target_content"]["target_signature"])

    def test_json_is_repeatable_with_proxies_and_optimization(self):
        args = ("--fixture", "all")
        expected = self.successful(*args)
        for _ in range(4):
            self.assertEqual(self.successful(*args), expected)
        env = {**os.environ, "HTTP_PROXY": "http://127.0.0.1:1", "http_proxy": "http://127.0.0.1:1",
               "ALL_PROXY": "http://127.0.0.1:1", "NO_PROXY": ""}
        self.assertEqual(self.successful(*args, flags=("-O",), env=env), expected)
        reports = json.loads(expected)["fixtures"]
        self.assertEqual([r["fixture"] for r in reports], ["lunch-counter", "bike-repair"])

    def test_receipt_has_no_addresses_or_data_and_scopes_unverified_work(self):
        for fmt in ("json", "markdown"):
            output = self.successful("--fixture", "all", "--format", fmt).decode()
            self.assertNotRegex(output, r"https?://|127\.0\.0\.1:\d+|not-approved\.example")
            self.assertNotRegex(output, r"<h1>|<form|grilled cheese|flat repair", msg="No raw HTML")
            for marker in ("browser rendering, history and back/forward cache",
                           "real forms, order fulfillment and quote delivery", "live hosts, DNS and TLS"):
                self.assertIn(marker, output)
        markdown = self.successful("--fixture=all", "--format=markdown")
        self.assertIn(b"| Old host stopped | seen | Connection refused |", markdown)
        self.assertIn(b"no redirect was followed", markdown)

    def test_cli_is_allowlisted_and_rejects_external_targets(self):
        for args in (("https://not-approved.example/",), ("--fixture", "https://not-approved.example/"),
                     ("--format=html",), ("--fi", "all"), ("--target", "127.0.0.1")):
            result = run(*args)
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(result.stdout, b"")
        self.assertIn(b"--fixture", self.successful("--help"))


if __name__ == "__main__":
    unittest.main()
