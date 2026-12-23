"""Check the catalog against published bundles using opm and crane."""
import json
import re
import subprocess

# Only these historical bundles predate digest pinning.
LEGACY = {
    "quay.io/ziax/doris-operator-bundle:25.4.0-rc3",
    "quay.io/ziax/metallb/operator-bundle:4.18.0-2025-08-25-142851",
    "quay.io/ziax/metallb/operator-bundle:4.18.0-2025-08-25-171011",
    "quay.io/ziax/redis-operator-bundle:2.0.3-9",
    "quay.io/ziax/redis-operator-bundle:2.0.4",
    "quay.io/ziax/spark-operator-bundle:2.1.1-rc0",
}


def render(source):
    return subprocess.check_output(["opm", "render", source, "-o", "json"], text=True)


# opm streams one JSON object per package, channel and bundle.
decoder = json.JSONDecoder()
stream = render("catalog").strip()
while stream:
    entry, end = decoder.raw_decode(stream)
    stream = stream[end:].lstrip()
    if entry["schema"] != "olm.bundle":
        continue

    bundle = entry["image"]
    tag = bundle.rsplit(":", 1)[-1]
    if bundle in LEGACY and entry["name"] == f"{entry['package']}.v{tag}":
        continue

    images = {bundle}
    images.update(item["image"] for item in entry.get("relatedImages", []))
    for image in sorted(images):
        if not re.fullmatch(r"[^@]+@sha256:[0-9a-f]{64}", image):
            raise ValueError(f"Expected a digest pin for {image}")
        subprocess.run(["crane", "manifest", image], stdout=subprocess.DEVNULL, check=True)

    if entry != json.loads(render(bundle)):
        raise ValueError(f"{entry['name']} differs from the published bundle")
