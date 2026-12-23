"""Import a Redis publication for review or collect the matching catalog publication."""
import argparse
import json
import re
import subprocess
import tarfile
import tempfile
from pathlib import Path

import yaml

from redis_bundle import BUNDLE, DIGEST, DIRECTORY, OPERATOR, PACKAGE, render
from release import CATALOG, catalog_patch


def published(run, namespace, repository, pipeline, branch):
    meta = run["metadata"]
    labels = meta["labels"]
    params = {item["name"]: item["value"] for item in run["spec"]["params"]}
    results = {item["name"]: item["value"].strip() for item in run["status"]["results"]}
    succeeded = any(condition["type"] == "Succeeded" and condition["status"] == "True"
                    for condition in run["status"]["conditions"])
    revision = params["revision"]
    if (not succeeded or meta["namespace"] != namespace or params["branch"] != branch
            or labels["pipelinesascode.tekton.dev/original-prname"] != pipeline
            or labels["pipelinesascode.tekton.dev/event-type"] != "push"
            or labels["pipelinesascode.tekton.dev/repository"] != repository
            or not re.fullmatch("[0-9a-f]{40}", revision) or results["published"] != revision):
        raise ValueError(f"Expected a successful {pipeline} publication from {branch}")
    return results, f"{revision[:12]}-{meta['uid']}"


def pin(row, name, repo, tag):
    key, ref, checksum = row.split()
    if key != name or ref != f"{repo}:{tag}" or not re.fullmatch(DIGEST, checksum):
        raise ValueError(f"Invalid {name} lock entry")
    return f"{repo}@{checksum}"


def redis_release(run):
    results, suffix = published(run, "rocket-ci", "rocket-data-platform", "redis-olm-push", "production")
    lock = results["images-lock"]
    operator_row, bundle_row = lock.splitlines()
    version = operator_row.split()[1].split(":")[1].split("-")[0]
    if not re.fullmatch(r"\d+\.\d+\.\d+", version):
        raise ValueError("Expected a stable Redis version")
    tag = f"{version}-{suffix}"
    controller = pin(operator_row, "operator", OPERATOR, tag)
    bundle = pin(bundle_row, "bundle", BUNDLE, tag)
    return lock, version, render(version, bundle, controller)


def alpha_head(index):
    channel, = [doc for doc in yaml.safe_load_all(index) if doc["schema"] == "olm.channel"
                and doc["package"] == PACKAGE and doc["name"] == "alpha"]
    entries = channel["entries"]
    replaced = {entry.get("replaces") for entry in entries}
    head, = [entry["name"] for entry in entries if entry["name"] not in replaced]
    return head


def stage(version, entry, base):
    index = DIRECTORY / f"{PACKAGE}.yaml"
    bundle = DIRECTORY / f"{PACKAGE}.v{version}.yaml"
    original = subprocess.check_output(["git", "show", f"{base}:{index}"], text=True)
    head = alpha_head(original)
    previous = head.removeprefix(f"{PACKAGE}.v")
    if tuple(map(int, version.split("."))) <= tuple(map(int, previous.split("."))):
        raise ValueError(f"Bump the Redis version above {previous}")
    if subprocess.check_output(["git", "ls-tree", base, "--", bundle]):
        raise ValueError("Refusing to replace a merged release")
    candidate = original.rstrip() + f"\n  - name: {entry['name']}\n    replaces: {head}\n"
    if index.read_text() not in (original, candidate) or alpha_head(candidate) != entry["name"]:
        raise ValueError("Review other alpha changes before staging this release")
    index.write_text(candidate)
    bundle.write_text(yaml.safe_dump(entry, explicit_start=True, sort_keys=False))
    subprocess.run(["opm", "validate", "catalog"], check=True)


def collect(redis_lock, version, entry, run, destination):
    results, suffix = published(run, "ziax-ci", "operator-catalog", "operator-catalog-push", "master")
    catalog = pin(results["images-lock"], "catalog", CATALOG, f"git-{suffix}")
    if (json.loads(results["catalog-pin"]) != catalog_patch(catalog)
            or not re.fullmatch(DIGEST, results["base-digest"])):
        raise ValueError("Invalid catalog handoff")
    with tempfile.TemporaryDirectory() as tmp:
        archive = Path(tmp) / "catalog.tar"
        subprocess.run(["crane", "export", catalog, archive], check=True)
        with tarfile.open(archive) as source:
            files = {}
            for filename in [f"{PACKAGE}.yaml", f"{PACKAGE}.v{version}.yaml"]:
                member = source.getmember(f"configs/{PACKAGE}/{filename}")
                if not member.isfile():
                    raise ValueError(f"Invalid catalog entry {filename}")
                files[filename] = source.extractfile(member).read()
    if (alpha_head(files[f"{PACKAGE}.yaml"]) != entry["name"]
            or yaml.safe_load(files[f"{PACKAGE}.v{version}.yaml"]) != entry):
        raise ValueError("Published catalog does not match this Redis release")
    destination.mkdir()
    package = destination / DIRECTORY
    package.mkdir(parents=True)
    for filename, data in files.items():
        (package / filename).write_bytes(data)
    lock = redis_lock + "\n" + results["images-lock"] + "\n"
    (destination / "images.lock").write_text(lock)
    (destination / "catalog-pin.json").write_text(results["catalog-pin"] + "\n")
    (destination / "base.digest").write_text(results["base-digest"] + "\n")
    print(lock)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    stage_parser = actions.add_parser("stage")
    stage_parser.add_argument("redis", type=Path)
    stage_parser.add_argument("--base", default="origin/master")
    collect_parser = actions.add_parser("collect")
    collect_parser.add_argument("redis", type=Path)
    collect_parser.add_argument("catalog", type=Path)
    collect_parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    lock, version, entry = redis_release(json.loads(args.redis.read_text()))
    if args.action == "stage":
        stage(version, entry, args.base)
    else:
        collect(lock, version, entry, json.loads(args.catalog.read_text()), args.destination)
