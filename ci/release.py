"""Validate and build the reviewed file-based catalog without push credentials."""
import hashlib
import json
import os
import re
import shutil
import subprocess
import time
from pathlib import Path

from redis_bundle import verify_catalog

CATALOG = "quay.io/ziax/operator-catalog"
OUTPUT = Path("build/release")
ARCHIVES = Path("build/oci")


def run(*command):
    subprocess.run(command, check=True)


def output(*command):
    return subprocess.check_output(command, text=True).strip()


def digest(reference):
    value = output("crane", "digest", reference)
    if not re.fullmatch(r"sha256:[0-9a-f]{64}", value):
        raise ValueError(f"Invalid image digest for {reference}")
    return value


def layout_digest(layout):
    descriptor, = json.loads((layout / "index.json").read_text())["manifests"]
    value = descriptor["digest"]
    if not re.fullmatch(r"sha256:[0-9a-f]{64}", value):
        raise ValueError(f"Invalid digest in {layout}")
    manifest = layout / "blobs" / "sha256" / value.split(":")[1]
    if "sha256:" + hashlib.sha256(manifest.read_bytes()).hexdigest() != value:
        raise ValueError(f"Manifest digest mismatch in {layout}")
    return value


def catalog_patch(image):
    # Apply only to the existing Ziax CatalogSource during the first dev handover.
    return [
        {"op": "test", "path": "/spec/image", "value": f"{CATALOG}:latest"},
        {"op": "test", "path": "/spec/updateStrategy", "value": {"registryPoll": {"interval": "10m"}}},
        {"op": "replace", "path": "/spec/image", "value": image},
        {"op": "remove", "path": "/spec/updateStrategy"},
    ]


def check_serving(configs):
    # Use the server and health probe extracted from the same pinned catalog base.
    with subprocess.Popen(["opm", "serve", configs]) as server:
        try:
            for _ in range(30):
                if server.poll() is not None:
                    break
                probe = subprocess.run(["grpc_health_probe", "-addr=localhost:50051"])
                if probe.returncode == 0:
                    return
                time.sleep(1)
            raise RuntimeError("Catalog did not become ready")
        finally:
            server.terminate()


def main():
    revision = output("git", "rev-parse", "HEAD")
    run_id = os.environ.get("PIPELINE_RUN_UID", "local")
    tag = f"git-{revision[:12]}-{run_id}"
    ref = f"{CATALOG}:{tag}"
    for folder in [OUTPUT, ARCHIVES]:
        if folder.exists():
            shutil.rmtree(folder)
        folder.mkdir(parents=True)
    base = digest(f"{CATALOG}:latest")
    (OUTPUT / "base.digest").write_text(base + "\n")
    run("opm", "validate", "catalog")
    verify_catalog()
    check_serving("catalog")
    run("buildah", "build", "--platform=linux/amd64", "-t", ref, "-f", "catalog.Containerfile", ".")
    layout = ARCHIVES / "catalog"
    run("buildah", "push", "--format", "oci", ref, f"oci:{layout}")
    checksum = layout_digest(layout)
    lock = f"catalog {ref} {checksum}\n"
    (OUTPUT / "images.lock").write_text(lock)
    patch = catalog_patch(f"{CATALOG}@{checksum}")
    (OUTPUT / "catalog-pin.json").write_text(json.dumps(patch, indent=2) + "\n")
    print(lock)


if __name__ == "__main__":
    main()
