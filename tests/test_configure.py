import json
import os
from pathlib import Path
import secrets
import tempfile
import unittest
from unittest.mock import patch

from scripts import configure


def identity(name, actions):
    return {
        "name": name,
        "actions": actions,
        "credentials": [{"accessKey": secrets.token_hex(12), "secretKey": secrets.token_hex(24)}],
    }


class S3ConfigurationTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.path = Path(work.name) / "s3.json"
        self.path.touch(mode=0o600)

    def write(self, *identities):
        self.path.write_text(json.dumps({"identities": identities}), encoding="utf-8")

    def test_scoped_actions_and_multiple_identities(self):
        self.write(identity("admin", ["Admin"]), identity("reader", ["Read:example-bucket"]),
                   identity("writer", ["List:example-bucket", "Write:example-bucket"]))
        configure.load_identities(self.path)

    def test_invalid_or_duplicate_actions(self):
        for actions in ([], "Read", [None], ["delete"], ["Read:"], ["Read:*"],
                        ["Write:bad..bucket"], ["Read:192.0.2.1"], ["Read", "Read"]):
            with self.subTest(actions=actions):
                self.write(identity("operator", actions))
                with self.assertRaises(ValueError):
                    configure.load_identities(self.path)

    def test_weak_and_example_secrets_are_rejected_without_printing_them(self):
        operator = identity("operator", ["Admin"])
        for secret in ("short", "a" * 40, "0123456789abcdef" * 3, "example-" + secrets.token_hex(20)):
            operator["credentials"][0]["secretKey"] = secret
            self.write(operator)
            with self.assertRaises(ValueError) as error:
                configure.load_identities(self.path)
            self.assertNotIn(secret, str(error.exception))

    def test_public_disabled_and_reused_identities(self):
        administrator = identity("operator", ["Admin"])
        duplicate = dict(administrator, name="second")
        for identities in ((dict(administrator, name="Anonymous"),),
                           (dict(administrator, disabled=True),), (administrator, duplicate)):
            self.write(*identities)
            with self.assertRaises(ValueError):
                configure.load_identities(self.path)

    def test_duplicate_json_fields(self):
        self.path.write_text('{"identities": [], "identities": []}', encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "Duplicate JSON fields"):
            configure.load_identities(self.path)

    @unittest.skipUnless(os.name == "posix", "requires POSIX modes")
    def test_read_only_group_and_unsafe_file_modes(self):
        self.write(identity("operator", ["Admin"]))
        self.path.chmod(0o640)
        configure.load_identities(self.path)
        for mode in (0o644, 0o660, 0o700):
            with self.subTest(mode=oct(mode)):
                self.path.chmod(mode)
                with self.assertRaisesRegex(ValueError, "restrictive permissions"):
                    configure.load_identities(self.path)

    @unittest.skipUnless(os.name == "posix", "requires POSIX modes")
    def test_generated_credentials_pass_and_are_not_overwritten(self):
        self.path.unlink()
        with patch.object(configure, "IDENTITIES", self.path), patch("builtins.print"):
            configure.initialize(os.getuid())
            configure.load_identities(self.path)
            with self.assertRaisesRegex(ValueError, "already exists"):
                configure.initialize(os.getuid())
