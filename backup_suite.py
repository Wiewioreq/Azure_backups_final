"""Portable backup/restore demo with optional Azure Blob Storage transport."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import tempfile
from datetime import datetime, timezone
import zipfile

MANIFEST = "manifest.json"
CHUNK = 1024 * 1024


def safe_name(name: str) -> PurePosixPath:
    p = PurePosixPath(name)
    if not name or not p.parts or p.is_absolute() or "\\" in name or ":" in name:
        raise ValueError(f"Unsafe archive path: {name!r}")
    if any(part in ("", ".", "..") for part in name.split("/")):
        raise ValueError(f"Unsafe archive path: {name!r}")
    return p


def digest_stream(src, dst=None):
    h = hashlib.sha256()
    size = 0
    while chunk := src.read(CHUNK):
        size += len(chunk)
        h.update(chunk)
        if dst is not None:
            dst.write(chunk)
    return {"size": size, "sha256": h.hexdigest()}


def create_backup(source: Path, bundle: Path):
    source, bundle = source.resolve(), bundle.resolve()
    if not source.is_dir() or bundle.exists() or bundle.is_relative_to(source):
        raise ValueError("Use an existing source directory and a new archive outside it.")
    bundle.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(dir=bundle.parent, suffix=".tmp")
    os.close(fd)
    tmp = Path(temp_name)
    manifest = {"version": 1, "created_utc": datetime.now(timezone.utc).isoformat(), "files": {}}
    try:
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
            for f in sorted(source.rglob("*")):
                if f.is_symlink():
                    raise ValueError(f"Symbolic links are not included: {f.name}")
                if f.is_file():
                    name = "files/" + f.relative_to(source).as_posix()
                    safe_name(name)
                    with f.open("rb") as src, z.open(name, "w") as dst:
                        manifest["files"][name] = digest_stream(src, dst)
            z.writestr(MANIFEST, json.dumps(manifest, indent=2))
        verify_backup(tmp)
        if bundle.exists():
            raise FileExistsError(bundle)
        tmp.rename(bundle)
        return manifest
    finally:
        tmp.unlink(missing_ok=True)


def verify_backup(bundle: Path):
    with zipfile.ZipFile(bundle) as z:
        names = z.namelist()
        if len(names) != len(set(names)) or len(names) != len({n.casefold() for n in names}):
            raise ValueError("Duplicate or ambiguous archive members.")
        for name in names:
            safe_name(name)
        manifest = json.loads(z.read(MANIFEST))
        files = manifest["files"]
        if manifest.get("version") != 1 or set(names) != set(files) | {MANIFEST}:
            raise ValueError("Unexpected archive members or manifest version.")
        for name, expected in files.items():
            if not name.startswith("files/") or len(safe_name(name).parts) < 2:
                raise ValueError("Archive members must be inside files/.")
            with z.open(name) as f:
                if digest_stream(f) != expected:
                    raise ValueError(f"Integrity check failed: {name}")
        return manifest


def restore_backup(bundle: Path, destination: Path):
    manifest = verify_backup(bundle)
    destination = destination.resolve()
    if destination.exists():
        raise FileExistsError("Restore destination must not exist.")
    destination.parent.mkdir(parents=True, exist_ok=True)
    temp = Path(tempfile.mkdtemp(dir=destination.parent, prefix=".restore-"))
    try:
        with zipfile.ZipFile(bundle) as z:
            for name, expected in manifest["files"].items():
                out = temp.joinpath(*safe_name(name).parts[1:])
                out.parent.mkdir(parents=True, exist_ok=True)
                with z.open(name) as src, out.open("xb") as dst:
                    if digest_stream(src, dst) != expected:
                        raise ValueError("Archive changed during restore.")
        if destination.exists():
            raise FileExistsError(destination)
        temp.rename(destination)
    finally:
        if temp.exists():
            shutil.rmtree(temp)


def container_client(container: str):
    """No embedded secrets; authenticate with SDK's DefaultAzureCredential."""
    from azure.identity import DefaultAzureCredential
    from azure.storage.blob import BlobServiceClient

    account_url = os.environ.get("AZURE_STORAGE_ACCOUNT_URL")
    if not account_url or not account_url.startswith("https://"):
        raise ValueError("Set AZURE_STORAGE_ACCOUNT_URL to your HTTPS storage account URL.")
    return BlobServiceClient(account_url, credential=DefaultAzureCredential()).get_container_client(container)


def upload(bundle: Path, container: str, blob: str):
    verify_backup(bundle)
    with bundle.open("rb") as f:
        container_client(container).upload_blob(name=blob, data=f, overwrite=False)


def download(container: str, blob: str, bundle: Path):
    if bundle.exists():
        raise FileExistsError(bundle)
    bundle.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(dir=bundle.parent, suffix=".download")
    os.close(fd)
    tmp = Path(name)
    try:
        with tmp.open("wb") as f:
            container_client(container).download_blob(blob).readinto(f)
        verify_backup(tmp)
        if bundle.exists():
            raise FileExistsError(bundle)
        tmp.rename(bundle)
    finally:
        tmp.unlink(missing_ok=True)


def retention_plan(directory: Path, keep: int):
    if keep < 1:
        raise ValueError("Keep must be at least one.")
    bundles = sorted(directory.glob("*.zip"), key=lambda p: p.stat().st_mtime, reverse=True)
    valid = []
    for bundle in bundles:
        try:
            verify_backup(bundle)
            valid.append(bundle)
        except (ValueError, KeyError, OSError, zipfile.BadZipFile):
            continue
    return valid[keep:]


def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("create")
    c.add_argument("source", type=Path)
    c.add_argument("bundle", type=Path)
    c = sub.add_parser("verify")
    c.add_argument("bundle", type=Path)
    c = sub.add_parser("restore")
    c.add_argument("bundle", type=Path)
    c.add_argument("destination", type=Path)
    for action in ("push", "pull"):
        c = sub.add_parser(action)
        c.add_argument("bundle", type=Path)
        c.add_argument("container")
        c.add_argument("blob")
    c = sub.add_parser("list")
    c.add_argument("container")
    c = sub.add_parser("retention-plan")
    c.add_argument("directory", type=Path)
    c.add_argument("--keep", type=int, default=3)
    a = p.parse_args()
    if a.cmd == "create":
        print(json.dumps(create_backup(a.source, a.bundle), indent=2))
    elif a.cmd == "verify":
        print(json.dumps(verify_backup(a.bundle), indent=2))
    elif a.cmd == "restore":
        restore_backup(a.bundle, a.destination)
        print("Verified restore completed.")
    elif a.cmd == "push":
        upload(a.bundle, a.container, a.blob)
        print("Upload completed.")
    elif a.cmd == "pull":
        download(a.container, a.blob, a.bundle)
        print("Verified download completed.")
    elif a.cmd == "list":
        for blob in container_client(a.container).list_blobs():
            print(blob.name, blob.size)
    else:
        for f in retention_plan(a.directory, a.keep):
            print("Candidate (no deletion):", f)


if __name__ == "__main__":
    main()
