import json
import os
from pathlib import Path
import secrets
import shutil
import subprocess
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


class JwtConfigurationTests(unittest.TestCase):
    @unittest.skipUnless(os.name == "posix", "requires POSIX modes")
    def test_initialization_creates_a_private_key_and_refuses_replacement(self):
        with tempfile.TemporaryDirectory() as work, patch("builtins.print"):
            path = Path(work) / "security.toml"
            configure.initialize_security(os.getuid(), path)
            content = path.read_text(encoding="utf-8")
            configure.load_security(path)
            self.assertRegex(content, r'key = "[0-9a-f]{64}"')
            self.assertIn("expires_after_seconds = 10", content)
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            with self.assertRaises(FileExistsError):
                configure.initialize_security(os.getuid(), path)
            self.assertTrue(path.read_text(encoding="utf-8") == content)

    def test_invalid_key_or_expiry_is_rejected_without_disclosing_key(self):
        key = secrets.token_hex(32)
        header = "[jwt.filer_signing]\n"
        expiry = "expires_after_seconds = 10\n"
        for content in (
            header + 'key = ""\n' + expiry,
            header + f'key = "{key[:32]}"\n' + expiry,
            header + f'key = "{key}"\nexpires_after_seconds = 0\n',
            header + f'key = "{key}"\n' + expiry * 2,
            header + f'key = "{key}"\n' + expiry + "[grpc]\n",
            header + f'key = "{key}"\n' + expiry + "# invalid\0comment\n",
        ):
            with self.subTest(case=content.count("\n")):
                with self.assertRaises(ValueError) as error:
                    configure.validate_security(content)
                self.assertNotIn(key, str(error.exception))


@unittest.skipUnless(os.name == "posix" and shutil.which("docker") and shutil.which("getfacl")
                     and shutil.which("setfacl"), "requires Compose and Linux ACL tools")
class DeploymentPreflightTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        (self.root / "config/nginx").mkdir(parents=True)
        for item in ("docker-compose.yml", "config/nginx/nginx.conf", "config/security.example.toml"):
            shutil.copyfile(configure.ROOT / item, self.root / item)
        self.env = {
            key: value for key, value in os.environ.items()
            if not key.startswith(("COMPOSE_", "SEAWEEDFS_", "NGINX_"))
        }
        self.env["SEAWEEDFS_READER_UID"] = str(os.getuid())
        self.env["NGINX_READER_UID"] = str(os.getuid())
        for patcher in (
            patch.object(configure, "ROOT", self.root),
            patch.object(configure, "SECURITY_TEMPLATE", self.root / "config/security.example.toml"),
            patch.dict(os.environ, self.env, clear=True),
            patch("builtins.print"),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_all_profile_combinations_and_strict_bind_modes(self):
        base = {"master", "volume", "filer", "s3"}
        for profiles, optional in (
            ("", set()), ("volume-2", {"volume-2"}), ("nginx", {"nginx"}),
            ("volume-2,nginx", {"volume-2", "nginx"}),
        ):
            with self.subTest(profiles=profiles), patch.dict(os.environ, COMPOSE_PROFILES=profiles):
                subprocess.run(["docker", "compose", "config", "--quiet"], cwd=self.root, check=True)
                services = configure.compose_services()
                self.assertEqual(set(services), base | optional)
                for name in ("master", "volume", "volume-2", "filer"):
                    if name in services:
                        self.assertFalse(services[name].get("ports"))
                for name in ("filer", "s3"):
                    source = configure.required_bind(name, services[name], configure.CONTAINER_SECURITY, True)
                    self.assertEqual(source, self.root / "config/security.toml")
                if "nginx" in services:
                    nginx = services["nginx"]
                    self.assertEqual(set(nginx["networks"]), {"edge"})
                    self.assertEqual(nginx["user"], "101:101")
                    self.assertTrue(nginx["read_only"])
                    self.assertEqual(nginx["cap_drop"], ["ALL"])
                    self.assertIn("no-new-privileges:true", nginx["security_opt"])
                    self.assertEqual(nginx["logging"]["driver"], "local")
                    self.assertEqual(nginx["ports"][0]["host_ip"], "127.0.0.1")
                    self.assertEqual(str(nginx["ports"][0]["published"]), "443")
                    self.assertEqual(nginx["ports"][0]["target"], 8443)

    def test_base_requires_security_and_reuses_existing_files(self):
        configure.check_deployment(prepare=True)
        path = self.root / "config/security.toml"
        inode = path.stat().st_ino
        configure.check_deployment(prepare=True)
        self.assertEqual(path.stat().st_ino, inode)
        path.unlink()
        with self.assertRaises(FileNotFoundError):
            configure.check_deployment()
        self.assertFalse(path.exists())

    def test_active_storage_missing_is_not_created_by_check(self):
        configure.check_deployment(prepare=True)
        with patch.dict(os.environ, COMPOSE_PROFILES="volume-2"):
            with self.assertRaisesRegex(ValueError, "missing local data directory"):
                configure.check_deployment()
            self.assertFalse((self.root / "storage/volume-2").exists())
            configure.check_deployment(prepare=True)

    @unittest.skipUnless(shutil.which("openssl"), "requires OpenSSL for disposable TLS fixtures")
    def test_nginx_requires_matching_tls_files_and_private_key_mode(self):
        configure.check_deployment(prepare=True)
        with patch.dict(os.environ, COMPOSE_PROFILES="nginx"):
            with self.assertRaises(FileNotFoundError):
                configure.check_deployment()
            tls = self.root / "config/tls"
            tls.mkdir()
            for name in ("server", "other"):
                subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
                                "-subj", "/CN=localhost", "-keyout", str(tls / f"{name}.key"),
                                "-out", str(tls / f"{name}.crt")], stderr=subprocess.DEVNULL, check=True)
            key = tls / "server.key"
            key.chmod(0o644)
            with self.assertRaisesRegex(ValueError, "restrictive permissions"):
                configure.check_deployment()
            key.chmod(0o600)
            configure.check_deployment()
            (tls / "other.key").replace(key)
            with self.assertRaisesRegex(ValueError, "matching"):
                configure.check_deployment()
