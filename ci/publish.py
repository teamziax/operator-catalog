"""Publish only the catalog produced by this master push."""
import os

from release import ARCHIVES, CATALOG, OUTPUT, digest, layout_digest, output, run


def publish():
    if os.environ.get("TARGET_BRANCH") != "master" or os.environ.get("EVENT_TYPE") != "push":
        raise ValueError("Only master pushes can publish")
    revision = os.environ["REVISION"]
    if output("git", "rev-parse", "HEAD") != revision:
        raise ValueError("Checkout differs from the master push")
    tag = f"git-{revision[:12]}-{os.environ['PIPELINE_RUN_UID']}"
    destination = f"{CATALOG}:{tag}"
    archive = ARCHIVES / "catalog"
    expected = layout_digest(archive)
    lock = (OUTPUT / "images.lock").read_text()
    if lock.strip() != f"catalog {destination} {expected}":
        raise ValueError("Unexpected catalog target or digest")
    if tag in output("crane", "ls", CATALOG).splitlines():
        raise ValueError(f"Refusing to overwrite {destination}")
    if digest(f"{CATALOG}:latest") != (OUTPUT / "base.digest").read_text().strip():
        raise ValueError("Shared catalog changed during the build. Review the new base.")
    run("crane", "push", archive, destination)
    if digest(destination) != expected:
        raise ValueError("Registry digest mismatch")
    (OUTPUT / "published").write_text(revision + "\n")


if __name__ == "__main__":
    publish()
