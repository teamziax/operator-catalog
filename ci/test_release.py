import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import publish
from handoff import alpha_head, pin, published
from release import CATALOG


class PublishTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.revision = "a" * 40
        self.tag = "git-aaaaaaaaaaaa-uid"
        self.checksum = "sha256:" + "1" * 64
        self.ref = f"{CATALOG}:{self.tag}"
        self.lock = self.root / "images.lock"
        self.lock.write_text(f"catalog {self.ref} {self.checksum}\n")
        (self.root / "base.digest").write_text(self.checksum)
        self.start_patch(patch.dict(os.environ, TARGET_BRANCH="master", EVENT_TYPE="push",
                                    PIPELINE_RUN_UID="uid", REVISION=self.revision))
        self.start_patch(patch.object(publish, "OUTPUT", self.root))
        self.start_patch(patch.object(publish, "layout_digest", return_value=self.checksum))
        self.output = self.start_patch(patch.object(publish, "output", side_effect=[self.revision, "latest"]))
        self.digest = self.start_patch(patch.object(publish, "digest", return_value=self.checksum))
        self.push = self.start_patch(patch.object(publish, "run"))

    def start_patch(self, patcher):
        self.addCleanup(patcher.stop)
        return patcher.start()

    def test_publish_only_catalog(self):
        publish.publish()
        self.push.assert_called_once_with("crane", "push", publish.ARCHIVES / "catalog", self.ref)
        self.assertEqual((self.root / "published").read_text().strip(), self.revision)

    def test_reject_wrong_destination(self):
        self.lock.write_text(f"catalog quay.io/ziax/redis-operator:{self.tag} {self.checksum}")
        with self.assertRaises(ValueError):
            publish.publish()
        self.push.assert_not_called()

    def test_refuse_overwrite(self):
        self.output.side_effect = [self.revision, self.tag]
        with self.assertRaises(ValueError):
            publish.publish()
        self.push.assert_not_called()

    def test_pull_request(self):
        os.environ["EVENT_TYPE"] = "pull_request"
        with self.assertRaises(ValueError):
            publish.publish()
        self.push.assert_not_called()

    def test_other_branch(self):
        os.environ["TARGET_BRANCH"] = "production"
        with self.assertRaises(ValueError):
            publish.publish()
        self.push.assert_not_called()

    def test_source_drift(self):
        self.output.side_effect = ["b" * 40]
        with self.assertRaises(ValueError):
            publish.publish()
        self.push.assert_not_called()

    def test_catalog_drift(self):
        self.digest.return_value = "sha256:changed"
        with self.assertRaises(ValueError):
            publish.publish()
        self.push.assert_not_called()

    def test_registry_mismatch(self):
        self.digest.side_effect = [self.checksum, "sha256:changed"]
        with self.assertRaises(ValueError):
            publish.publish()
        self.assertFalse((self.root / "published").exists())


class HandoffTest(unittest.TestCase):
    def setUp(self):
        revision = "a" * 40
        self.run_data = {
            "metadata": {"namespace": "rocket-ci", "uid": "uid", "labels": {
                "pipelinesascode.tekton.dev/original-prname": "redis-olm-push",
                "pipelinesascode.tekton.dev/event-type": "push",
                "pipelinesascode.tekton.dev/repository": "rocket-data-platform",
            }},
            "spec": {"params": [dict(name="branch", value="production"), dict(name="revision", value=revision)]},
            "status": {"conditions": [dict(type="Succeeded", status="True")],
                       "results": [dict(name="published", value=revision)]},
        }

    def test_runs_are_distinct(self):
        _, suffix = published(self.run_data, "rocket-ci", "rocket-data-platform", "redis-olm-push", "production")
        self.assertEqual(suffix, "aaaaaaaaaaaa-uid")
        with self.assertRaises(ValueError):
            published(self.run_data, "ziax-ci", "operator-catalog", "operator-catalog-push", "master")

    def test_validation_only(self):
        self.run_data["status"]["results"][0]["value"] = "false"
        with self.assertRaises(ValueError):
            published(self.run_data, "rocket-ci", "rocket-data-platform", "redis-olm-push", "production")

    def test_wrong_uid(self):
        checksum = "sha256:" + "a" * 64
        with self.assertRaises(ValueError):
            pin(f"catalog {CATALOG}:git-aaaaaaaaaaaa-other {checksum}", "catalog", CATALOG, "git-aaaaaaaaaaaa-uid")

    def test_ambiguous_head(self):
        with self.assertRaises(ValueError):
            alpha_head("""schema: olm.channel
package: ziax-redis-operator
name: alpha
entries: [{name: a}, {name: b}]
""")
