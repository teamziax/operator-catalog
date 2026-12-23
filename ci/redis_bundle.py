"""Check pinned Redis bundles against the actual public registry contents."""
import base64
import json
import re
import subprocess
import time
from pathlib import Path

import yaml

PACKAGE = "ziax-redis-operator"
DIRECTORY = Path("catalog") / PACKAGE
OPERATOR = "quay.io/ziax/redis-operator"
BUNDLE = OPERATOR + "-bundle"
DIGEST = r"sha256:[0-9a-f]{64}"


def render(bundle, controller):
    for image, repo in [(bundle, BUNDLE), (controller, OPERATOR)]:
        if not re.fullmatch(re.escape(repo) + "@" + DIGEST, image):
            raise ValueError(f"Expected a digest pin for {repo}")
    if subprocess.check_output(["crane", "digest", controller], text=True).strip() != controller.split("@")[1]:
        raise ValueError("Controller digest mismatch")
    entry = json.loads(subprocess.check_output(["opm", "render", bundle, "-o", "json"]))
    if entry["package"] != PACKAGE:
        raise ValueError("Wrong Redis bundle or version")
    objects = [json.loads(base64.b64decode(p["value"]["data"])) for p in entry["properties"]
               if p["type"] == "olm.bundle.object"]
    csv, = [obj for obj in objects if obj["kind"] == "ClusterServiceVersion"]
    if entry["name"] != f"{PACKAGE}.v{csv['spec']['version']}" or csv["metadata"]["name"] != entry["name"]:
        raise ValueError("Bundle name and CSV version differ")
    deployment, = csv["spec"]["install"]["spec"]["deployments"]
    container, = deployment["spec"]["template"]["spec"]["containers"]
    if container["image"] != controller or csv["metadata"]["annotations"]["containerImage"] != controller:
        raise ValueError("Bundle CSV differs from the controller pin")
    entry["image"] = bundle
    entry["relatedImages"] = [{"image": bundle, "name": ""}, {"image": controller, "name": "operator"}]
    return entry


def verify_catalog():
    for path in DIRECTORY.glob(f"{PACKAGE}.v*.yaml"):
        version = path.stem.removeprefix(f"{PACKAGE}.v")
        if version in {"2.0.3-9", "2.0.4"}:
            continue  # Historical tag-based releases.
        entry = yaml.safe_load(path.read_text())
        controller, = [img["image"] for img in entry["relatedImages"] if img["name"] == "operator"]
        if entry["name"] != path.stem or entry != render(entry["image"], controller):
            raise ValueError(f"{path} differs from the published bundle")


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


if __name__ == "__main__":
    verify_catalog()
    check_serving("catalog")
