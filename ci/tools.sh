#!/usr/bin/env bash
# Run from the repository root with a fresh tool directory.
set -euo pipefail
tools="${1:?Pass an absolute tools directory}"
opm_image=$(awk '/^FROM / {print $2}' catalog.Containerfile)
mkdir -p "$tools"
cd "$tools"
function fetch_verified() {
    local file="$1"
    local url="$2"
    local checksum="$3"
    curl -q -fsSL --retry 4 --retry-all-errors -o "$file" "$url"
    echo "$checksum  $file" | sha256sum -c -
}

fetch_verified crane.tar.gz \
    https://github.com/google/go-containerregistry/releases/download/v0.22.1/go-containerregistry_Linux_x86_64.tar.gz \
    0ab7a1d6932a213aed964ce97666c3077fe691c8606413674a8b3e0b9ec4cda0
tar -xzf crane.tar.gz crane
./crane export "$opm_image" opm.tar
tar -xf opm.tar --strip-components=2 usr/bin/opm usr/bin/grpc_health_probe
rm opm.tar
# The Buildah image has Python but no pip. Extract only the pure Python package.
fetch_verified yaml.tar.gz \
    https://files.pythonhosted.org/packages/05/8e/961c0007c59b8dd7729d542c61a4d537767a59645b82a0b521206e1e25c2/pyyaml-6.0.3.tar.gz \
    d76623373421df22fb4cf8817020cbb7ef15c725b9d5e45f17e189bfc384190f
tar -xzf yaml.tar.gz --strip-components=2 pyyaml-6.0.3/lib/yaml
