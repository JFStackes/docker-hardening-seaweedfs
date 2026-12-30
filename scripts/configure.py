#!/usr/bin/env python3
"""Prepare local storage and private SeaweedFS configuration, or check a deployment."""

import argparse
from collections import Counter
import json
import os
from pathlib import Path
import re
import secrets
import ssl
import stat
import subprocess
import tempfile


ROOT = Path(__file__).resolve().parents[1]
IDENTITIES = ROOT / "config" / "s3.json"
SECURITY_TEMPLATE = ROOT / "config" / "security.example.toml"
CONTAINER_IDENTITIES = "/run/seaweedfs/s3.json"
CONTAINER_SECURITY = "/etc/seaweedfs/security.toml"
CONTAINER_DATA = "/data/filerldb2"
NGINX_CONFIG = "/etc/nginx/nginx.conf"
TLS_CERTIFICATE = "/etc/nginx/tls/server.crt"
TLS_KEY = "/etc/nginx/tls/server.key"
MOUNT_LABEL = "org.jfstack.seaweedfs.storage-mount"
UID_LABEL = "org.jfstack.seaweedfs.host-uid"
GID_LABEL = "org.jfstack.seaweedfs.host-gid"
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


def write_private_file(path, content, reader_uid, prefix):
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", prefix=prefix, dir=path.parent) as output:
        output.write(content)
        output.flush()
        if reader_uid != os.getuid():
            subprocess.run(["setfacl", "-m", f"u:{reader_uid}:r--", output.name], check=True)
        # Publish only if the destination is absent, even with concurrent initializers.
        os.link(output.name, path)


def initialize(reader_uid, path=None):
    path = path if path is not None else IDENTITIES
    if path.exists() or path.is_symlink():
        raise ValueError(f"{path.name} already exists. Edit it to manage existing identities.")
    configuration = {"identities": [{
        "name": "admin",
        "credentials": [{"accessKey": secrets.token_hex(12), "secretKey": secrets.token_hex(24)}],
        "actions": ["Admin"],
    }]}
    write_private_file(path, json.dumps(configuration, indent=2) + "\n", reader_uid, ".s3-")
    print(f"Created {path.name} with an administrator identity.")


def initialize_security(reader_uid, path):
    template = SECURITY_TEMPLATE.read_text(encoding="utf-8")
    content = template.replace('key = ""', f'key = "{secrets.token_hex(32)}"', 1)
    validate_security(content)
    write_private_file(path, content, reader_uid, ".security-")
    print(f"Created {path.name} with an internal JWT signing key.")


def validate_security(content):
    # Accept the project template's TOML subset, including comments and either
    # string quote style. Keep bootstrap compatible with Python 3.8 and offline.
    content = content.replace("\r\n", "\n")
    if re.search(r"[\x00-\x08\x0b-\x1f\x7f]", content):
        raise ValueError("The internal JWT configuration contains invalid TOML characters.")
    lines = [line.partition("#")[0].strip(" \t") for line in content.split("\n")]
    lines = [line for line in lines if line]
    fields = {}
    if lines and lines.pop(0) == "[jwt.filer_signing]":
        for line in lines:
            name, _, value = line.partition("=")
            name = name.strip(" \t")
            if name in fields:
                raise ValueError("The internal JWT configuration contains duplicate fields.")
            fields[name] = value.strip(" \t")
    if set(fields) != {"key", "expires_after_seconds"}:
        raise ValueError("Use the minimal [jwt.filer_signing] configuration in security.example.toml.")
    key = re.fullmatch(r"""(['"])([0-9a-fA-F]{64})\1""", fields["key"])
    if key is None or int(key[2], 16) == 0:
        raise ValueError("Configure an internal JWT key generated from 32 random bytes, encoded as hex.")
    expiry = fields["expires_after_seconds"]
    if not re.fullmatch(r"[1-9][0-9]{0,9}", expiry) or int(expiry) > (2**63 - 1) // 10**9:
        raise ValueError("Set the internal JWT expiry to a positive number of seconds.")


def load_security(path):
    check_config_file(path, private=True)
    try:
        validate_security(path.read_bytes().decode("utf-8"))
    except UnicodeError as error:
        raise ValueError("The internal JWT configuration must be valid UTF-8.") from error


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


def check_config_file(path, private=False, label=None):
    mode = path.lstat().st_mode
    permissions = stat.S_IMODE(mode)
    allowed = 0o640 if private else 0o644
    restricted = permissions & ~allowed == 0 and bool(permissions & stat.S_IRUSR)
    description = label or path.name
    if not stat.S_ISREG(mode) or (os.name == "posix" and not restricted):
        raise ValueError(f"{description} must be a regular file with restrictive permissions.")
    if not os.access(path, os.R_OK):
        raise ValueError(f"{description} must be readable by the operator.")


def load_identities(path):
    check_config_file(path, private=True, label="The S3 identity file")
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


def required_bind(service_name, service, target, read_only):
    mounts = [mount for mount in service.get("volumes", []) if mount["target"] == target]
    if len(mounts) == 1:
        mount = mounts[0]
        if (mount["type"] == "bind" and mount.get("read_only", False) == read_only
                and mount.get("bind", {}).get("create_host_path") is False):
            return Path(mount["source"])
    access = "read-only" if read_only else "writable"
    raise ValueError(f"{service_name}: {target} needs a {access} bind with create_host_path: false.")


def reader(service):
    uid, gid = service["user"].split(":")
    labels = service.get("labels", {})
    ids = tuple(int(labels.get(label, default)) for label, default in ((UID_LABEL, uid), (GID_LABEL, gid)))
    if any(not 0 <= number < 2**32 - 1 for number in ids):
        raise ValueError("Mapped host UIDs and GIDs must be valid numeric IDs.")
    return ids


def check_reader_access(path, uid, gid, required):
    metadata = path.stat()
    acl = subprocess.run(["getfacl", "-acnEp", "--", str(path)], check=True,
                         stdout=subprocess.PIPE, text=True)
    entries = {}
    for line in acl.stdout.splitlines():
        if line:
            kind, identifier, permissions = line.split(":")
            entries[kind, identifier] = set(permissions)
    mask = entries.get(("mask", ""), set("rwx"))
    needed = set(required)
    if uid == metadata.st_uid:
        allowed = needed <= entries["user", ""]
    elif ("user", str(uid)) in entries:
        allowed = needed <= entries["user", str(uid)] & mask
    else:
        groups = []
        if gid == metadata.st_gid:
            groups.append(entries["group", ""])
        if ("group", str(gid)) in entries:
            groups.append(entries["group", str(gid)])
        allowed = (any(needed <= permissions & mask for permissions in groups)
                   if groups else needed <= entries["other", ""])
    if not allowed:
        raise ValueError(f"{path}: mapped UID:GID {uid}:{gid} needs {required} access.")


def local_directories_to_create(services, prepare=False, reader_uid=None):
    local_root = ROOT / "storage"
    used = []
    missing = []
    for name, service in services.items():
        if name in {"s3", "nginx"}:
            continue
        mount_root = service.get("labels", {}).get(MOUNT_LABEL)
        source = required_bind(name, service, CONTAINER_DATA, read_only=False).resolve()
        if any(source == other or source in other.parents or other in source.parents for other in used):
            raise ValueError(f"{name}: give each data mount its own non-overlapping storage directory.")
        used.append(source)
        if mount_root:
            check_dedicated_mount(name, source, mount_root)
        elif local_root not in source.parents:
            raise ValueError(f"{name}: a data path outside ./storage requires its corresponding *_MOUNT value.")
        uid, gid = reader(service)
        uid = reader_uid if reader_uid is not None else uid
        if source.is_dir():
            check_reader_access(source, uid, gid, "rwx")
        elif not prepare or source.exists():
            raise ValueError(f"{name}: missing local data directory {source}. Run init first.")
        else:
            missing.append((source, uid))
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


def check_nginx(service):
    targets = {NGINX_CONFIG, TLS_CERTIFICATE, TLS_KEY}
    if set(service.get("networks", {})) != {"edge"} or {
        mount["target"] for mount in service.get("volumes", [])
    } != targets:
        raise ValueError("Nginx must use only the edge network and its three configuration and TLS binds.")
    uid, gid = reader(service)
    paths = {}
    for target in sorted(targets):
        path = required_bind("nginx", service, target, read_only=True)
        check_config_file(path, private=target == TLS_KEY)
        check_reader_access(path, uid, gid, "r")
        paths[target] = path
    try:
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(str(paths[TLS_CERTIFICATE]), str(paths[TLS_KEY]), password="")
    except ssl.SSLError as error:
        raise ValueError("Nginx needs a valid PEM certificate chain and its matching, unencrypted PEM key.") from error


def check_deployment(prepare=False, reader_uid=None, nginx_syntax=False):
    if os.name != "posix":
        raise ValueError("Run deployment preflight on the Linux host or in WSL.")
    if reader_uid is not None and not 0 <= reader_uid < 2**32 - 1:
        raise ValueError("The host reader UID must be a valid numeric ID.")
    services = compose_services()
    policy = check_topology(services)
    missing = local_directories_to_create(services, prepare, reader_uid)
    s3 = services["s3"]
    filer = services["filer"]
    identities = required_bind("s3", s3, CONTAINER_IDENTITIES, read_only=True)
    security = required_bind("s3", s3, CONTAINER_SECURITY, read_only=True)
    if required_bind("filer", filer, CONTAINER_SECURITY, read_only=True) != security:
        raise ValueError("Filer and S3 must bind the same internal JWT configuration.")
    if "nginx" in services:
        check_nginx(services["nginx"])
    s3_uid, s3_gid = reader(s3)
    filer_uid, filer_gid = reader(filer)
    if reader_uid is not None:
        filer_uid = s3_uid = reader_uid
    if prepare and not (identities.exists() or identities.is_symlink()):
        initialize(s3_uid, identities)
    load_identities(identities)
    check_reader_access(identities, s3_uid, s3_gid, "r")
    if prepare and not (security.exists() or security.is_symlink()):
        if s3_uid != filer_uid:
            raise ValueError("Use the same mapped host UID for Filer and S3 when generating security.toml.")
        initialize_security(s3_uid, security)
    load_security(security)
    for uid, gid in {(s3_uid, s3_gid), (filer_uid, filer_gid)}:
        check_reader_access(security, uid, gid, "r")
    for path, uid in missing:
        create_local_directory(path, uid)
    if nginx_syntax and "nginx" in services:
        subprocess.run(["docker", "compose", "run", "--rm", "--no-deps", "-T", "nginx", "-t"],
                       cwd=ROOT, check=True)
    profiles = ", ".join(name for name in ("volume-2", "nginx") if name in services) or "none"
    print(f"Compose, configuration and storage passed preflight (profiles: {profiles}; replication: {policy}).")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    initializer = commands.add_parser("init", help="Prepare active local directories and missing SeaweedFS secrets")
    initializer.add_argument("--reader-uid", type=int, help="Override SEAWEEDFS_READER_UID for this init")
    checker = commands.add_parser("check", help="Check active Compose services, storage and configuration files")
    checker.add_argument("--nginx-syntax", action="store_true", help="Run nginx -t with the active service image")
    args = parser.parse_args()
    try:
        if args.action == "init":
            check_deployment(prepare=True, reader_uid=args.reader_uid)
        else:
            check_deployment(nginx_syntax=args.nginx_syntax)
    except FileNotFoundError as error:
        parser.exit(1, f"Required path or tool missing: {error.filename}. Run init to prepare SeaweedFS files. "
                    "For Nginx, install the TLS files before running init.\n")
    except FileExistsError as error:
        parser.exit(1, f"A configuration file already exists at {error.filename}. It was preserved.\n")
    except subprocess.CalledProcessError as error:
        parser.exit(error.returncode, f"{error.cmd[0]} failed. Check the preceding diagnostic.\n")
    except (OSError, ValueError, KeyError) as error:
        parser.exit(1, f"Configuration check failed: {error}\n")


if __name__ == "__main__":
    main()
