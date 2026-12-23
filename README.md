# Ziax Operators

Tekton builds the complete file-based catalog in this repository. Each matching pull request
into master validates the catalog and checks the Redis pins against their public bundles.
It builds the cache and probes the gRPC server without a registry push credential.
Only a master push binds the catalog robot to the shared Buildah task. It publishes
`quay.io/ziax/operator-catalog:git-<commit>-<run-uid>` and returns the image with its digest.
The image contains the reviewed Git tree. Check for drift from the deployed catalog before merging.

The catalog pipeline never updates latest. Keep existing automatic subscribers on their current
release until the promotion is reviewed. Avoid the legacy manual push scripts for this workflow.

## Redis upgrades

Use Python 3.10+, PyYAML, crane and opm. On Linux amd64, use the same versions as CI by
running the following in Bash from this checkout. Keep PipelineRun JSON files outside Git.

```bash
set -euo pipefail
tools=$(mktemp -d)
trap 'rm -rf "$tools"' EXIT
bash ci/tools.sh "$tools"
export PATH="$tools:$PATH" PYTHONPATH="$tools"
python3 -m unittest discover -s ci
```

On the catalog PR branch, fetch the upstream master and import the successful Redis push.
Use the upstream remote in place of origin if you cloned a fork. The stage command updates
the unmerged version in this branch and refuses to replace a version already in master.

```bash
git fetch origin master
python3 ci/handoff.py stage "$HOME/redis-run.json" --base origin/master
git status --short catalog
git diff -- catalog
```

Review the bundle digest, embedded controller, alpha predecessor and any unrelated catalog changes.
Run `python3 ci/redis_bundle.py` to verify the pins and probe the catalog locally, then commit the reviewed files.
After merging, use the matching master commit to select the catalog push. Use the exact merge SHA
if master has advanced. Pipelines-as-Code loads the definitions from the default branch, so the
first merge is the first live validation of new pipeline definitions.

```bash
git fetch origin master
revision=$(git rev-parse origin/master)
run=$(oc --context vin1-game1 -n ziax-ci get pipelineruns.tekton.dev \
  -l pipelinesascode.tekton.dev/original-prname=operator-catalog-push -o json |
  jq -er --arg sha "$revision" '[.items[] | select(any(.spec.params[]; .name=="revision" and .value==$sha))] |
    sort_by(.metadata.creationTimestamp) | last | .metadata.name // empty')
oc --context vin1-game1 -n ziax-ci wait --for=condition=Succeeded "pipelinerun/$run" --timeout=60m
oc --context vin1-game1 -n ziax-ci get "pipelinerun/$run" -o json > "$HOME/catalog-run.json"
python3 ci/handoff.py collect "$HOME/redis-run.json" "$HOME/catalog-run.json" "$HOME/$run"
```

The collector checks the successful push runs, each Buildah result against its registry tag,
and the recorded base against the current latest digest. It exports the catalog by digest
and requires the expected Redis bundle and alpha head. Compare `base.digest` to the
running source. Use `images.lock` for the GitOps pin and retain `catalog-pin.json` for the initial
move from latest. The collector does not modify the cluster.
