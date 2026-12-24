#!/usr/bin/env bash
set -euo pipefail
tools="${1:?Pass a temporary tools directory}"
opm_image=$(awk '/^FROM / {print $2}' catalog.Containerfile)

cd "$tools"
curl -fsSL --retry 4 -o crane.tar.gz \
    https://github.com/google/go-containerregistry/releases/download/v0.22.1/go-containerregistry_Linux_x86_64.tar.gz
echo '0ab7a1d6932a213aed964ce97666c3077fe691c8606413674a8b3e0b9ec4cda0  crane.tar.gz' | sha256sum -c -
tar -xzf crane.tar.gz crane
./crane export "$opm_image" - | tar -xf - --strip-components=2 usr/bin/opm
