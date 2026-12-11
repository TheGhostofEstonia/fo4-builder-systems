"""Publish the exact vehicle files used in a passing game test."""
import hashlib
import json
import os
from pathlib import Path
from drive_test import HERE, PLUGIN, assets, test_session
from installation import enabled_lists, transact


def publish():
    if test_session.running_games():
        raise SystemExit("Close Fallout 4 before installing the vehicle.")
    changes = assets()
    hashes = {path: hashlib.sha256(data).hexdigest() for path, data in changes.items()}
    for result in sorted((HERE / "test-output").glob("*/result.json"), reverse=True):
        if not json.loads(result.read_text()).get("passed"):
            continue
        receipts = list(result.parent.glob("install/*/receipt.json"))
        if len(receipts) != 1:
            continue
        receipt = json.loads(receipts[0].read_text())
        tested = {Path(item["path"]): item["after_sha256"] for item in receipt["files"]}
        if all(tested.get(path) == digest for path, digest in hashes.items()):
            break
    else:
        raise SystemExit("Run drive_test.py on this build before publishing it.")
    changes.update(enabled_lists(Path(os.environ["LOCALAPPDATA"]) / "Fallout4", PLUGIN, ["Fallout4.esm"]))
    changes = {p: data for p, data in changes.items() if not p.exists() or p.read_bytes() != data}
    if changes:
        record = transact(changes, history=HERE / "install-history", label="Install GAZ-51 drive")
        print("Installation receipt", record["receipt"])
    print("Verified against", result)


if __name__ == "__main__":
    publish()
