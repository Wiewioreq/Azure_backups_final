# Azure Backup Suite — public demonstration

An independent Python implementation of backup orchestration concepts, using synthetic files and optional Azure Blob Storage. The original production-oriented project and its history are retained privately; this repository contains a standalone portfolio edition, not the production implementation.

## Features

- Create ZIP bundles with a SHA-256 manifest.
- Verify archive paths and file integrity; restore into a new directory.
- Optional upload, list and verified download from Azure Blob Storage.
- Local retention planning that never deletes files.
- Streamed hashing and copy operations rather than whole-file buffering.

## Quick start (PowerShell)

Python 3.11+; the local workflows need only the standard library.

```powershell
mkdir demo_input
Set-Content demo_input\sample.txt "Synthetic backup data"
python backup_suite.py create demo_input demo_backup.zip
python backup_suite.py verify demo_backup.zip
python backup_suite.py restore demo_backup.zip demo_restored
python backup_suite.py retention-plan . --keep 3
```

## Optional Azure integration

```powershell
python -m pip install -r requirements-azure.txt
$env:AZURE_STORAGE_ACCOUNT_URL = "https://YOUR_ACCOUNT.blob.core.windows.net"
# Authenticate using an authorized Azure identity with appropriate blob permissions.
python backup_suite.py push demo_backup.zip YOUR_CONTAINER sample/demo_backup.zip
python backup_suite.py list YOUR_CONTAINER
python backup_suite.py pull downloaded.zip YOUR_CONTAINER sample/demo_backup.zip
```

Use your own test account and container. No account keys, SAS tokens or
passwords are bundled. Azure authentication relies on the SDK's
`DefaultAzureCredential`. Upload does not overwrite an existing blob.

## Tests

```powershell
python -m unittest discover -v
```

Local archive creation, verification, restoration, malformed manifests and
unsafe archive paths are covered by tests. Azure integration is optional and
has not been tested against a live cloud account. This demonstrator handles
files such as already-created SQL backup artifacts; it does not create live
SQL backups or claim production-ready disaster recovery.
