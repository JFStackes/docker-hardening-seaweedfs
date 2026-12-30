"""Opt-in integration test using the pinned local images and disposable data."""

import json
import os
from pathlib import Path
import re
import shutil
import ssl
import subprocess
import tempfile
import time
import unittest
from urllib.error import HTTPError
from urllib.request import urlopen
import uuid


ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(os.environ.get("SEAWEEDFS_RUN_INTEGRATION") == "1", "requires local Docker images and boto3")
class RuntimeTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory(prefix="seaweedfs-integration-")
        self.addCleanup(work.cleanup)
        self.project = Path(work.name)
        for item in ("docker-compose.yml", "deploy.sh", "deploy.ps1"):
            shutil.copy2(ROOT / item, self.project)
        (self.project / "scripts").mkdir()
        shutil.copy2(ROOT / "scripts/configure.py", self.project / "scripts")
        (self.project / "config/nginx").mkdir(parents=True)
        shutil.copy2(ROOT / "config/security.example.toml", self.project / "config")
        shutil.copy2(ROOT / "config/nginx/nginx.conf", self.project / "config/nginx")
        self.env = {
            key: value for key, value in os.environ.items()
            if not key.startswith(("COMPOSE_", "SEAWEEDFS_", "NGINX_"))
        }
        self.env.update({
            "COMPOSE_PROJECT_NAME": f"seaweedfs-test-{uuid.uuid4().hex[:12]}",
            "SEAWEEDFS_S3_PORT": "0",
            "NGINX_HTTPS_PORT": "0",
        })

    def run_command(self, *args, **kwargs):
        return subprocess.run(args, cwd=self.project, env=self.env, check=True,
                              text=True, stdout=subprocess.PIPE, timeout=90, **kwargs).stdout

    def compose(self, *args, **kwargs):
        return self.run_command("docker", "compose", *args, **kwargs)

    def remove_test_data(self, helper):
        mounts = []
        for path in (self.project / "storage").glob("*"):
            mounts.extend(("--mount", f"type=bind,src={path},dst=/data/{path.name}"))
        if mounts:
            self.run_command("docker", "run", "--rm", "--pull", "never", "--network", "none",
                             "--read-only", "--cap-drop", "ALL", "--security-opt", "no-new-privileges:true",
                             "--user", "65532:65532", *mounts, "--entrypoint", "/bin/sh", helper,
                             "-ec", 'for path in /data/*; do find "$path" -mindepth 1 -delete; done')

    def endpoint(self, service, port, scheme):
        return f"{scheme}://{self.compose('port', service, port).strip()}"

    def wait_ready(self, endpoint, context=None):
        for _ in range(45):
            try:
                with urlopen(f"{endpoint}/readyz", context=context, timeout=2) as response:
                    self.assertEqual(response.status, 200)
                    return
            except HTTPError as error:
                error.close()
            except OSError:
                pass
            time.sleep(1)
        self.fail(f"S3 did not become ready through {endpoint}.")

    def verify_placement(self, bucket, key):
        metadata = self.compose("exec", "-T", "master", "/usr/bin/weed", "shell",
                                "-master=master:9333", "-filer=filer:8888",
                                input=f'fs.meta.cat "/buckets/{bucket}/{key}"\n')
        # fs.meta.cat includes structured file IDs. volume.list reports each node's volumes.
        ids = set(re.findall(r'"volumeId"\s*:\s*(\d+)', metadata))
        self.assertTrue(ids, metadata)
        topology = self.compose("exec", "-T", "master", "/usr/bin/weed", "shell",
                                "-master=master:9333", "-filer=filer:8888", input="volume.list -v=5\n")
        nodes = {}
        node = ""
        for line in topology.splitlines():
            header = re.search(r"DataNode (volume(?:-2)?):8080", line)
            if header:
                node = header[1]
                nodes.setdefault(node, set())
            listed = re.search(r"^\s+volume Id:(\d+),.* ReplicaPlacement:(\d+),", line)
            if node and listed and listed[1] in ids:
                self.assertEqual(listed[2], self.env["SEAWEEDFS_REPLICATION"])
                nodes[node].add(listed[1])
        expected = {"volume"} if self.env["SEAWEEDFS_REPLICATION"] == "000" else {"volume", "volume-2"}
        for volume_id in ids:
            self.assertEqual({name for name, volumes in nodes.items() if volume_id in volumes}, expected,
                             topology)

    def exercise_stack(self, profiles, replication):
        import boto3
        from botocore import UNSIGNED
        from botocore.config import Config
        from botocore.exceptions import ClientError

        self.env.update({"COMPOSE_PROFILES": profiles, "SEAWEEDFS_REPLICATION": replication})
        services = json.loads(self.compose("--profile", "nginx", "config", "--format", "json"))["services"]
        images = (service["image"] for service in services.values())
        for image in dict.fromkeys(images):
            self.run_command("docker", "image", "inspect", "--format", "{{.Id}}", image)
        self.addCleanup(self.remove_test_data, services["nginx"]["image"])
        self.addCleanup(self.compose, "--profile", "*", "down", "--remove-orphans")
        certificate = self.project / "config/tls/server.crt"
        tls = "nginx" in profiles
        if tls:
            certificate.parent.mkdir()
            self.run_command("openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
                             "-subj", "/CN=localhost", "-addext", "subjectAltName=DNS:localhost,IP:127.0.0.1",
                             "-keyout", "config/tls/server.key", "-out", "config/tls/server.crt",
                             stderr=subprocess.DEVNULL)
            self.run_command("setfacl", "-m", "u:101:r--", "config/tls/server.key")
        self.run_command("./deploy.sh", "init")
        if shutil.which("pwsh"):
            self.run_command("pwsh", "-NoProfile", "-File", "./deploy.ps1", "check")
        if tls:
            config = self.project / "config/nginx/nginx.conf"
            original = config.read_text(encoding="utf-8")
            config.write_text("invalid_test_directive;\n", encoding="utf-8")
            with self.assertRaises(subprocess.CalledProcessError) as error:
                self.run_command("./deploy.sh", "start", stderr=subprocess.STDOUT)
            self.assertIn('unknown directive "invalid_test_directive"', error.exception.stdout)
            self.assertFalse(self.compose("ps", "-aq").strip())
            config.write_text(original, encoding="utf-8")
        if profiles == "nginx" and shutil.which("pwsh"):
            self.run_command("pwsh", "-NoProfile", "-File", "./deploy.ps1", "start")
        else:
            self.run_command("./deploy.sh", "start")
        direct = self.endpoint("s3", "8333", "http")
        self.wait_ready(direct)
        self.assertIn("admin Bearer token required", self.compose("logs", "--no-color", "filer"))
        endpoint = direct
        verify = True
        if tls:
            endpoint = self.endpoint("nginx", "8443", "https")
            verify = str(certificate)
            context = ssl.create_default_context(cafile=verify)
            for version in (ssl.TLSVersion.TLSv1_2, ssl.TLSVersion.TLSv1_3):
                context.minimum_version = context.maximum_version = version
                self.wait_ready(endpoint, context)

        identities = json.loads((self.project / "config/s3.json").read_text(encoding="utf-8"))
        credential = identities["identities"][0]["credentials"][0]

        def client(url, signature, ca):
            return boto3.client(
                "s3", endpoint_url=url, region_name="us-east-1", verify=ca,
                aws_access_key_id=credential["accessKey"], aws_secret_access_key=credential["secretKey"],
                config=Config(signature_version=signature, s3={"addressing_style": "path"},
                              retries={"total_max_attempts": 1}),
            )

        signed = client(endpoint, "s3v4", verify)
        bucket = "integration-bucket"
        signed.create_bucket(Bucket=bucket)
        key = "test space+percent%25.bin"
        payload = b"seaweedfs" * (6 * 1024 * 1024 // 9)
        result = signed.put_object(Bucket=bucket, Key=key, Body=payload)
        self.assertNotIn("ServerSideEncryption", result)
        for url, ca in {(direct, True), (endpoint, verify)}:
            body = client(url, "s3v4", ca).get_object(Bucket=bucket, Key=key)["Body"]
            self.assertTrue(body.read() == payload)
            with self.assertRaises(ClientError) as error:
                client(url, UNSIGNED, ca).get_object(Bucket=bucket, Key=key)
            self.assertEqual(error.exception.response["ResponseMetadata"]["HTTPStatusCode"], 403)
        if tls:
            url = signed.generate_presigned_url("get_object", Params={
                "Bucket": bucket, "Key": key, "ResponseContentType": "application/octet-stream",
            }, ExpiresIn=60)
            with urlopen(url, context=ssl.create_default_context(cafile=verify)) as response:
                self.assertTrue(response.read() == payload)

        self.verify_placement(bucket, key)
        self.env["SEAWEEDFS_S3_PORT"] = direct.rsplit(":", 1)[1]
        self.compose("up", "-d", "--no-deps", "--no-build", "--pull", "never", "--force-recreate", "s3")
        self.wait_ready(direct)
        context = ssl.create_default_context(cafile=verify) if tls else None
        self.wait_ready(endpoint, context)
        self.assertTrue(signed.get_object(Bucket=bucket, Key=key)["Body"].read() == payload)
        self.compose("up", "-d", "--no-build", "--pull", "never", "--force-recreate")
        endpoint = self.endpoint("nginx", "8443", "https") if tls else direct
        self.wait_ready(endpoint, context)
        self.assertTrue(client(endpoint, "s3v4", verify).get_object(Bucket=bucket, Key=key)["Body"].read() == payload)

    def test_base_s3(self):
        self.exercise_stack("", "000")

    def test_second_volume(self):
        self.exercise_stack("volume-2", "001")

    def test_nginx(self):
        self.exercise_stack("nginx", "000")

    def test_nginx_and_second_volume(self):
        self.exercise_stack("volume-2,nginx", "001")
