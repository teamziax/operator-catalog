import unittest
from unittest.mock import patch

from handoff import CATALOG, alpha_head, pin, published


class HandoffTest(unittest.TestCase):
    def setUp(self):
        revision = "a" * 40
        self.run_data = {
            "metadata": {"namespace": "rocket-ci", "uid": "uid", "labels": {
                "pipelinesascode.tekton.dev/original-prname": "redis-olm-push",
                "pipelinesascode.tekton.dev/event-type": "push",
                "pipelinesascode.tekton.dev/repository": "rocket-data-platform",
            }},
            "spec": {"params": [
                dict(name="branch", value="production"),
                dict(name="revision", value=revision),
                dict(name="push", value="true"),
            ]},
            "status": {"conditions": [dict(type="Succeeded", status="True")],
                       "results": [dict(name="controller", value="image")]},
        }

    def test_runs_are_distinct(self):
        _, suffix = published(self.run_data, "rocket-ci", "rocket-data-platform", "redis-olm-push", "production")
        self.assertEqual(suffix, "git-" + "a" * 40 + "-uid")
        with self.assertRaises(ValueError):
            published(self.run_data, "ziax-ci", "operator-catalog", "operator-catalog-push", "master")

    def test_validation_only(self):
        self.run_data["spec"]["params"][2]["value"] = "false"
        with self.assertRaises(ValueError):
            published(self.run_data, "rocket-ci", "rocket-data-platform", "redis-olm-push", "production")

    def test_failed_push(self):
        self.run_data["status"]["conditions"][0]["status"] = "False"
        with self.assertRaises(ValueError):
            published(self.run_data, "rocket-ci", "rocket-data-platform", "redis-olm-push", "production")

    def test_wrong_uid(self):
        checksum = "sha256:" + "a" * 64
        with self.assertRaises(ValueError):
            pin(f"{CATALOG}:git-abc-other@{checksum}", CATALOG, "git-abc-uid")

    @patch("handoff.subprocess.check_output")
    def test_registry_mismatch(self, digest):
        digest.return_value = "sha256:" + "b" * 64
        with self.assertRaisesRegex(ValueError, "Registry digest differs"):
            pin(f"{CATALOG}:git-abc-uid@sha256:" + "a" * 64, CATALOG, "git-abc-uid")

    @patch("handoff.subprocess.check_output")
    def test_shared_task_result(self, digest):
        checksum = "sha256:" + "a" * 64
        digest.return_value = checksum
        self.assertEqual(pin(f"{CATALOG}:git-abc-uid@{checksum}", CATALOG, "git-abc-uid"),
                         f"{CATALOG}@{checksum}")

    def test_ambiguous_head(self):
        with self.assertRaises(ValueError):
            alpha_head("""schema: olm.channel
package: ziax-redis-operator
name: alpha
entries: [{name: a}, {name: b}]
""")
