#!/usr/bin/env python3
"""Prepare local storage and private S3 credentials, or check a deployment."""

import argparse
from collections import Counter
import json
import os
from pathlib import Path
import re
import secrets
import stat
import subprocess
import tempfile


ROOT = Path(__file__).resolve().parents[1]
IDENTITIES = ROOT / "config" / "s3.json"
CONTAINER_IDENTITIES = "/run/seaweedfs/s3.json"
MOUNT_LABEL = "org.jfstack.seaweedfs.storage-mount"
# Static action names from SeaweedFS 4.58 s3_constants/s3_actions.go.
S3_ACTIONS = {
    "Admin", "Read", "ReadAcp", "Write", "WriteAcp", "List", "Tagging",
    "DeleteBucket", "BypassGovernanceRetention", "GetObjectRetention", "PutObjectRetention",
    "GetObjectLegalHold", "PutObjectLegalHold", "GetBucketObjectLockConfiguration",
    "PutBucketObjectLockConfiguration", "PutBucketPolicy", "DeleteBucketPolicy", "PutBucketCors",
    "DeleteBucketCors", "PutBucketVersioning", "PutBucketQuota", "GetBucketQuota",
    "ListBucketMultipartUploads", "ListMultipartUploadParts", "GetIncompleteUpload",
}
BUCKET_NAME = re.compile(r"[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]")
EXAMPLE_KEY = re.compile(
    r"example|dummy|sample|placeholder|change[-_]?me|replace[-_]?me|"
    r"your[-_]?(?:access|secret|key)|do[-_]?not[-_]?use|password",
    re.IGNORECASE,
)


def initialize(reader_uid):
    if os.name != "posix":
        raise ValueError("Generate the identity file on the Linux host or in WSL.")
    if IDENTITIES.exists() or IDENTITIES.is_symlink():
        raise ValueError("config/s3.json already exists. Edit it to manage existing identities.")
    configuration = {"identities": [{
        "name": "admin",
        "credentials": [{"accessKey": secrets.token_hex(12), "secretKey": secrets.token_hex(24)}],
        "actions": ["Admin"],
    }]}
    with tempfile.NamedTemporaryFile(mode="w", prefix=".s3-", dir=IDENTITIES.parent) as output:
        json.dump(configuration, output, indent=2)
        output.write("\n")
        output.flush()
        if reader_uid != os.getuid():
            subprocess.run(["setfacl", "-m", f"u:{reader_uid}:r--", output.name], check=True)
        os.link(output.name, IDENTITIES)
    print("Created config/s3.json with an administrator identity.")


def unique_fields(pairs):
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError("Duplicate JSON fields are ambiguous.")
    return fields


def check_actions(actions):
    if not isinstance(actions, list) or not actions:
        raise ValueError("Each S3 identity needs at least one action.")
    grants = set()
    for grant in actions:
        if not isinstance(grant, str) or grant in grants:
            raise ValueError("S3 actions must be unique strings.")
        action, separator, bucket = grant.partition(":")
        if action not in S3_ACTIONS:
            raise ValueError("Use a supported SeaweedFS 4.58 static S3 action.")
        if separator and (
            not BUCKET_NAME.fullmatch(bucket) or ".." in bucket
            or re.fullmatch(r"(?:[0-9]+\.){3}[0-9]+", bucket)
        ):
            raise ValueError("For scoped S3 actions, specify an exact bucket name after the colon.")
        grants.add(grant)


def check_key_pair(credential):
    if not isinstance(credential, dict) or set(credential) != {"accessKey", "secretKey"}:
        raise ValueError("Each S3 credential needs an accessKey and a secretKey.")
    access, secret = credential["accessKey"], credential["secretKey"]
    if any(not isinstance(value, str) or EXAMPLE_KEY.search(value) for value in (access, secret)):
        raise ValueError("Replace example S3 keys with generated credentials.")
    if not re.fullmatch(r"[A-Za-z0-9._-]+", access):
        raise ValueError("Use letters, digits, dots, underscores or hyphens in S3 access keys.")
    if (
        not re.fullmatch(r"[!-~]{32,}", secret) or secret == access or len(set(secret)) < 10
        or len({secret[index:index + 4] for index in range(len(secret) - 3)}) < len(secret) // 2
        or any(sequence in secret.lower() for sequence in ("0123456789", "abcdefghijklmnopqrstuvwxyz"))
    ):
        raise ValueError("Use a generated S3 secret with at least 32 printable ASCII characters and no spaces.")
    return access, secret


def load_identities(path):
    mode = path.lstat().st_mode
    permissions = stat.S_IMODE(mode)
    restricted = permissions & ~0o640 == 0 and bool(permissions & stat.S_IRUSR)
    if not stat.S_ISREG(mode) or (os.name == "posix" and not restricted):
        raise ValueError("The S3 identity file must be a regular file with restrictive permissions.")
    try:
        with path.open(encoding="utf-8") as source:
            configuration = json.load(source, object_pairs_hook=unique_fields)
    except (json.JSONDecodeError, UnicodeError) as error:
        raise ValueError("The S3 identity file must contain valid JSON.") from error
    if not isinstance(configuration, dict) or set(configuration) != {"identities"}:
        raise ValueError("The S3 configuration must use the static identities format.")
    identities = configuration["identities"]
    if not isinstance(identities, list) or not identities:
        raise ValueError("Configure at least one S3 identity.")
    names = set()
    keys = set()
    used_secrets = set()
    active = False
    for identity in identities:
        if not isinstance(identity, dict) or set(identity) - {"name", "credentials", "actions", "disabled"}:
            raise ValueError("Use static S3 identities with name, credentials and actions.")
        name = identity.get("name")
        if not isinstance(name, str) or not name or name != name.strip() or name.casefold() == "anonymous" or name in names:
            raise ValueError("Give each S3 identity a unique, non-anonymous name.")
        names.add(name)
        disabled = identity.get("disabled", False)
        if not isinstance(disabled, bool):
            raise ValueError("The disabled field must be a JSON boolean.")
        active = active or not disabled
        check_actions(identity.get("actions"))
        credentials = identity.get("credentials")
        if not isinstance(credentials, list) or not credentials:
            raise ValueError("Configure credentials for every S3 identity.")
        for credential in credentials:
            access, secret = check_key_pair(credential)
            if access in keys or secret in used_secrets:
                raise ValueError("S3 access keys and secrets must be unique.")
            keys.add(access)
            used_secrets.add(secret)
    if not active:
        raise ValueError("Keep at least one active S3 identity.")


def flag(service, name):
    prefix = f"-{name}="
    return next((arg[len(prefix):] for arg in reversed(service["command"]) if arg.startswith(prefix)), "")


def check_topology(services):
    policy = flag(services["master"], "defaultReplication")
    if not re.fullmatch(r"[0-9]{3}", policy) or int(policy) > 255:
        raise ValueError("SEAWEEDFS_REPLICATION must be three digits from 000 through 255.")
    if flag(services["filer"], "defaultReplicaPlacement") != policy:
        raise ValueError("Master and filer must agree on the default replication policy.")

    volumes = [service for service in services.values() if "volume" in (service.get("command") or [])]
    addresses = [flag(service, "ip") for service in volumes]
    if not all(addresses) or len(set(addresses)) != len(addresses):
        raise ValueError("Give each Volume Server a unique -ip DNS name.")
    positions = [(flag(service, "dataCenter"), flag(service, "rack")) for service in volumes]
    if any(not (dc and rack) for dc, rack in positions):
        raise ValueError("Set the datacenter and rack for each Volume Server.")
    nodes = Counter(positions)
    racks = Counter(dc for dc, _ in nodes)
    remote_dc, remote_rack, same_rack = map(int, policy)
    if len(racks) <= remote_dc or not any(
        count > same_rack and racks[dc] > remote_rack for (dc, _), count in nodes.items()
    ):
        raise ValueError(f"Replication {policy} needs more Volume Servers in the required racks or datacenters.")
    return policy


def check_dedicated_mount(name, source, mount_root):
    root = Path(mount_root)
    if not root.is_absolute() or subprocess.run(["mountpoint", "-q", "--", str(root)]).returncode:
        raise ValueError(f"{name}: expected an active filesystem mount at {root}.")
    root = root.resolve()
    if root.stat().st_dev == Path("/").stat().st_dev:
        raise ValueError(f"{name}: {root} is on the system root filesystem.")
    if not source.is_dir() or root not in source.parents or source.stat().st_dev != root.stat().st_dev:
        raise ValueError(f"{name}: bind an existing directory strictly below {root} on that filesystem.")


def local_directories_to_create(services, prepare=False):
    local_root = ROOT / "storage"
    used = []
    missing = []
    for name, service in services.items():
        if name == "s3":
            continue
        mount_root = service.get("labels", {}).get(MOUNT_LABEL)
        for mount in service.get("volumes", []):
            if (mount["type"] != "bind" or mount.get("read_only")
                    or mount.get("bind", {}).get("create_host_path", True)):
                raise ValueError(f"{name}: use writable bind mounts with create_host_path: false for data.")
            source = Path(mount["source"]).resolve()
            if any(source == other or source in other.parents or other in source.parents for other in used):
                raise ValueError(f"{name}: give each data mount its own non-overlapping storage directory.")
            used.append(source)
            if mount_root:
                check_dedicated_mount(name, source, mount_root)
            elif local_root not in source.parents:
                raise ValueError(f"{name}: a data path outside ./storage requires its corresponding *_MOUNT value.")
            elif not source.is_dir():
                if not prepare or source.exists():
                    raise ValueError(f"{name}: missing local data directory {source}. Run init first.")
                missing.append(source)
    return missing


def create_local_directory(path, reader_uid):
    try:
        path.mkdir(mode=0o700, parents=True)
    except FileExistsError:
        if path.is_dir() and not path.is_symlink():
            return
        raise
    try:
        if reader_uid != os.getuid():
            subprocess.run(["setfacl", "-m", f"u:{reader_uid}:rwx", str(path)], check=True)
    except (OSError, subprocess.CalledProcessError):
        path.rmdir()
        raise
    print(f"Created {path.relative_to(ROOT)}.")


def compose_services():
    result = subprocess.run(["docker", "compose", "config", "--format", "json"],
                            cwd=ROOT, check=True, stdout=subprocess.PIPE, text=True)
    return json.loads(result.stdout)["services"]


def initialize_deployment(reader_uid):
    if os.name != "posix":
        raise ValueError("Initialize the deployment on the Linux host or in WSL.")
    services = compose_services()
    check_topology(services)
    missing = local_directories_to_create(services, prepare=True)
    if IDENTITIES.exists() or IDENTITIES.is_symlink():
        load_identities(IDENTITIES)
    else:
        initialize(reader_uid)
    for path in missing:
        create_local_directory(path, reader_uid)


def check():
    services = compose_services()
    s3_mount = next(mount for mount in services["s3"]["volumes"] if mount["target"] == CONTAINER_IDENTITIES)
    if (s3_mount["type"] != "bind" or not s3_mount.get("read_only")
            or s3_mount.get("bind", {}).get("create_host_path", True)):
        raise ValueError("Mount the S3 identity file as a read-only bind without automatic path creation.")
    load_identities(Path(s3_mount["source"]))
    policy = check_topology(services)
    local_directories_to_create(services)
    print(f"Compose, S3 identities and configured topology ({policy}) passed preflight.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    initializer = commands.add_parser("init", help="Prepare active local directories and missing S3 identities")
    initializer.add_argument("--reader-uid", type=int, default=65532, help="Host UID mapped to container UID 65532")
    commands.add_parser("check", help="Check the active Compose services, storage and S3 identity file")
    args = parser.parse_args()
    try:
        if args.action == "init":
            initialize_deployment(args.reader_uid)
        else:
            check()
    except FileNotFoundError as error:
        parser.exit(1, f"Required path or tool missing: {error.filename}. Generate S3 credentials with init.\n")
    except subprocess.CalledProcessError as error:
        parser.exit(error.returncode, f"{error.cmd[0]} failed. Check the preceding diagnostic.\n")
    except (OSError, ValueError, KeyError, StopIteration) as error:
        parser.exit(1, f"Configuration check failed: {error}\n")


if __name__ == "__main__":
    main()
