# SPDX-License-Identifier: BUSL-1.1
"""Render contracts for the opt-in LiteLLM database maintenance profiles."""
import copy
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

import yaml


MODULE = Path(__file__).resolve().parents[1]
CLUSTER = MODULE.parents[2]
COMPONENT = MODULE / "maintenance" / "protected-v1.101.0"
BASELINE_IMAGE = (
    "ghcr.io/berriai/litellm:v1.101.0"
    "@sha256:d295634e09c648dcdb72c4cc2dd226f5fb87823a73e88cbbed6f205e4deb044b"
)
DEPLOYMENT = ("Deployment", "ai", "litellm")
CONFIG = ("ConfigMap", "ai", "litellm-config")
GUARD = "DISABLE_SCHEMA_UPDATE"
FRAGMENT = "zz-protect-initialized-database.yaml"
MAINTENANCE = MODULE / "maintenance"
FENCE = ("NetworkPolicy", "ai", "magicstick-litellm-postgres-fence")


def build(path):
    return subprocess.run(
        ["kubectl", "kustomize", str(path)], capture_output=True, text=True, timeout=30, check=False,
    )


def resources(result):
    if result.returncode:
        raise AssertionError(result.stderr)
    return {
        (item["kind"], item["metadata"].get("namespace"), item["metadata"]["name"]): item
        for item in yaml.safe_load_all(result.stdout)
        if item
    }


def serve(deployment):
    return deployment["spec"]["template"]["spec"]["containers"][0]


class LiteLlmSchemaProtectionTests(unittest.TestCase):
    def render_maintenance(self, *, deployment_edit=None, config_edit=None):
        with tempfile.TemporaryDirectory(prefix="litellm-phase-a-contract-") as directory:
            root = Path(directory)
            shutil.copytree(MODULE / "base", root / "base")
            shutil.copytree(COMPONENT, root / "phase-a")
            (root / "kustomization.yaml").write_text(json.dumps({
                "apiVersion": "kustomize.config.k8s.io/v1beta1",
                "kind": "Kustomization",
                "resources": ["base"],
                "components": ["phase-a"],
            }), encoding="utf-8")
            for name, edit in (("deployment.yaml", deployment_edit), ("configmap.yaml", config_edit)):
                if edit is not None:
                    path = root / "base" / name
                    content = yaml.safe_load(path.read_text(encoding="utf-8"))
                    edit(content)
                    path.write_text(yaml.safe_dump(content), encoding="utf-8")
            return build(root)

    def test_default_and_fresh_install_keep_the_existing_bootstrap_path(self):
        default = resources(build(MODULE / "base"))
        serving = serve(default[DEPLOYMENT])
        self.assertEqual(serving["image"], BASELINE_IMAGE)
        self.assertNotIn(GUARD, {entry["name"] for entry in serving["env"]})
        self.assertNotIn(FRAGMENT, default[CONFIG]["data"])
        self.assertFalse(any(kind == "Job" for kind, _, _ in default))
        catalog = yaml.safe_load(
            (CLUSTER / "platform" / "magicstick-operator" / "module-catalog.yaml").read_text(encoding="utf-8")
        )
        modules = next(json.loads(value) for value in catalog["data"].values() if '"litellm"' in value)
        self.assertEqual(modules["modules"]["litellm"]["path"], "magic-cluster/apps/ai/litellm/base")

    def test_explicit_overlay_protects_the_exact_old_proxy_without_touching_other_resources(self):
        baseline = resources(build(MODULE / "base"))
        protected = resources(self.render_maintenance())
        expected = copy.deepcopy(baseline)
        env = serve(expected[DEPLOYMENT])["env"]
        env.append({"name": GUARD, "value": "true"})
        # Strategic merge can order the named entry differently; Kubernetes
        # references in the original env sequence must keep their order.
        actual_env = serve(protected[DEPLOYMENT])["env"]
        entries = [item for item in actual_env if item["name"] == GUARD]
        self.assertEqual(entries, [{"name": GUARD, "value": "true"}])
        self.assertEqual([item for item in actual_env if item["name"] != GUARD], env[:-1])
        serve(expected[DEPLOYMENT])["env"] = actual_env

        fragments = protected[CONFIG]["data"]
        flag = "disable_prisma_schema_update"
        resolved = yaml.safe_load("".join(fragments[key] for key in sorted(fragments)))
        self.assertIs(resolved["general_settings"][flag], True)
        self.assertEqual(resolved["litellm_settings"]["callbacks"], ["mesh_qos.mesh_qos"])
        self.assertTrue(resolved["litellm_settings"]["turn_off_message_logging"])
        self.assertEqual(set(fragments) - set(baseline[CONFIG]["data"]), {FRAGMENT})
        expected[CONFIG]["data"][FRAGMENT] = fragments[FRAGMENT]
        # In particular: same Postgres StatefulSet, PVC templates, Services,
        # Secret templates, route/SSO policies, and no new migration Job/RBAC.
        self.assertEqual(protected, expected)

    def test_unqualified_image_or_parallel_serving_is_refused(self):
        def image(d):
            serve(d)["image"] = "ghcr.io/berriai/litellm:v1.112.1"

        def replicas(d):
            d["spec"]["replicas"] = 2

        def strategy(d):
            d["spec"]["strategy"]["type"] = "RollingUpdate"

        def entrypoint(d):
            serve(d)["command"] = ["/bin/sh"]

        for mutation in (image, replicas, strategy, entrypoint):
            with self.subTest(mutation=mutation.__name__):
                result = self.render_maintenance(deployment_edit=mutation)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("test", result.stderr)

    def test_preexisting_config_override_is_refused_not_shadowed(self):
        def custom_config(cm):
            cm["data"]["00-provider.yaml"] = "general_settings:\n  disable_prisma_schema_update: false\n"

        result = self.render_maintenance(config_edit=custom_config)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("test", result.stderr)

    def test_environment_reference_cannot_leave_two_schema_flag_values(self):
        def custom_env(d):
            serve(d)["env"].append({
                "name": GUARD,
                "valueFrom": {"configMapKeyRef": {"name": "example", "key": "enable-schema-writes"}},
            })

        protected = resources(self.render_maintenance(deployment_edit=custom_env))
        flags = [entry for entry in serve(protected[DEPLOYMENT])["env"] if entry["name"] == GUARD]
        self.assertEqual(flags, [{"name": GUARD, "value": "true"}])

    def test_only_parked_profiles_add_database_ingress_and_stop_the_gateway(self):
        old = resources(build(MAINTENANCE / "serve-protected-v1.101.0"))
        target = resources(build(MAINTENANCE / "serve-protected-v1.112.2"))
        expected = copy.deepcopy(old)
        old_image = serve(old[DEPLOYMENT])["image"]
        self.assertEqual(old_image, BASELINE_IMAGE)
        policy = self.maintenance_policy()
        self.assertEqual(serve(target[DEPLOYMENT])["image"], policy["targetImage"])
        serve(expected[DEPLOYMENT])["image"] = policy["targetImage"]
        self.assertEqual(target, expected)  # all config, routes, workloads, and DB templates retained
        for version, serving in (("1.101.0", old), ("1.112.2", target)):
            with self.subTest(version=version):
                parked = resources(build(MAINTENANCE / f"quiesce-protected-v{version}"))
                fence = parked.pop(FENCE)["spec"]
                labels = fence["ingress"][0]["from"][0]["podSelector"]["matchLabels"]
                self.assertEqual(labels, {"app.kubernetes.io/name": "magicstick-litellm-migrator",
                                          "batch.kubernetes.io/job-name": "magicstick-litellm-migrate-v1-112-2"})
                self.assertEqual(fence["ingress"][0]["ports"], [{"port": 5432, "protocol": "TCP"}])
                expected_parked = copy.deepcopy(serving)
                expected_parked[DEPLOYMENT]["spec"]["replicas"] = 0
                self.assertEqual(parked, expected_parked)
                self.assertFalse(any(kind == "Job" for kind, _, _ in serving))

    @staticmethod
    def maintenance_policy():
        catalog = yaml.safe_load((CLUSTER / "platform/magicstick-operator/module-catalog.yaml").read_text(encoding="utf-8"))
        return json.loads(catalog["data"]["modules.json"])["modules"]["litellm"]["databaseMaintenance"]

    def test_migration_job_is_standalone_suspended_bound_and_checked(self):
        bundle = resources(build(MAINTENANCE / "migrate-v1.112.2"))
        job_name = "magicstick-litellm-migrate-v1-112-2"
        self.assertEqual(set(bundle), {("Job", "ai", job_name), ("NetworkPolicy", "ai", job_name)})
        job = bundle["Job", "ai", job_name]["spec"]
        pod = job["template"]["spec"]
        self.assertTrue(job["suspend"])
        self.assertEqual((job["parallelism"], job["completions"], job["backoffLimit"]), (1, 1, 0))
        self.assertEqual(pod["restartPolicy"], "Never")
        self.assertFalse(pod["automountServiceAccountToken"])
        self.assertNotEqual(job["template"]["metadata"]["labels"].get("app"), "litellm")
        self.assertEqual(set(job["template"]["metadata"]["annotations"].values()), {"unapproved"})
        preflight, = pod["initContainers"]
        migrator, = pod["containers"]
        policy = self.maintenance_policy()
        self.assertEqual(preflight["image"], policy["migrationPostgresImage"])
        self.assertEqual(migrator["image"], policy["targetImage"])
        for container, key in ((preflight, "migrationCheckCommandSHA256"), (migrator, "migrationRunCommandSHA256")):
            self.assertEqual(hashlib.sha256(container["args"][0].encode()).hexdigest(), policy[key])
            references = [item["valueFrom"]["secretKeyRef"] for item in container["env"]
                          if "secretKeyRef" in item.get("valueFrom", {})]
            self.assertEqual({ref["name"] for ref in references}, {"litellm-postgresql-secret"})
            self.assertEqual({ref["key"] for ref in references}, {"POSTGRES_DB", "POSTGRES_USER", "POSTGRES_PASSWORD"})
        check = preflight["args"][0]
        subprocess.run(["sh", "-n"], input=check, text=True, timeout=5, check=True)
        compile(migrator["args"][0], "litellm-migrate.py", "exec")
        self.assertIn("--skip_server_startup", migrator["args"][0])
        simulation = subprocess.run(preflight["command"] + [check], env={"PATH": "/bin:/usr/bin", "APPLIANCE_UID": "unapproved",
                                    "ACTIVATION_UID": "unapproved", "OWNER_UID": "unapproved",
                                    "DEPLOYMENT_UID": "unapproved", "PVC_UID": "unapproved"},
                                    capture_output=True, text=True, timeout=5, check=False)
        self.assertEqual(simulation.returncode, 1)
        self.assertEqual(simulation.stderr.strip(), "litellm-db-source-rejected:missing-resource-identity")


if __name__ == "__main__":
    unittest.main()
