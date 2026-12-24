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

## Publication

Before merging, review the whole catalog diff. Clusters polling `latest` can
pick up changes on their next refresh, including automatic OLM upgrades.

Pull requests build without push credentials. On matching pushes to `master`,
Tekton cancels superseded runs and uses the catalog robot to push the same
Buildah image first as `git-<commit>-<run-uid>` and then as `latest`.
The `catalog` result retains the unique tag and digest for that run.

Check `crane digest quay.io/ziax/operator-catalog:latest` against the most recent
successful push result. To roll back, revert the catalog change on `master`.
Do not rerun an older push to republish a stale catalog.
