# Ziax operator catalog

## Add a bundle

Use the bundle digest from the successful operator build. Render it with the same
`opm` as the catalog image. On Linux amd64, `bash ci/tools.sh "$tools"` installs
that version and `crane` into an existing temporary directory.

```bash
set -euo pipefail
tools=$(mktemp -d)
trap 'rm -rf "$tools"' EXIT
bash ci/tools.sh "$tools"
export PATH="$tools:$PATH"

# Set BUNDLE to repository@sha256:…, PACKAGE to the package and CSV to the new CSV name.
opm render "${BUNDLE:?}" -o yaml > "$tools/bundle.yaml"
cp -n "$tools/bundle.yaml" "catalog/${PACKAGE:?}/${CSV:?}.yaml"
```

Add the CSV to the channel in `catalog/<package>/<package>.yaml` with the previous
head as `replaces`. Preserve existing versions. Run `opm validate catalog` and
`python3 ci/verify.py` before opening a PR. CI compares each new entry with its
published bundle and checks that its image digests resolve. Historical tag-based
entries are listed in the verifier.

## Publish and promote

Tekton uses the shared Buildah task to build the full catalog and its cache.
Only a push to `master` gets the catalog robot. It publishes a unique
`git-<commit>-<run-uid>` tag and leaves `latest` unchanged.

Use the successful `ziax-ci` PipelineRun for the merged commit. Check its
`catalog` result against `crane digest <repository:tag>`. Compare
`opm render <repository@digest>` with the deployed catalog before promoting.
Pin the reviewed digest in dev GitOps and promote that same digest after verification.
