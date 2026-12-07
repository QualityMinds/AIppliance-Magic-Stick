# SPDX-License-Identifier: BUSL-1.1
"""Reconcile LiteLLM's explicit, per-appliance database maintenance safely."""
import copy
import hashlib
import json
import unittest

import yaml

from test_controller import CLUSTER_ROOT, ROOT, load_controller


class LiteLlmMaintenanceTests(unittest.TestCase):
    def setUp(self):
        self.controller = load_controller()
        manifest = yaml.safe_load((ROOT / "module-catalog.yaml").read_text(encoding="utf-8"))
        self.catalog = json.loads(manifest["data"]["modules.json"])
        self.definition = self.catalog["modules"]["litellm"]
        self.policy = self.definition["databaseMaintenance"]
        self.source = {"kind": "GitRepository", "name": "flux-system"}
        self.activation = {"metadata": {"name": "litellm", "namespace": "ai-system",
                                        "uid": "module-uid", "generation": 2, "resourceVersion": "25"},
                           "spec": {"enabled": True, "module": "litellm", "parameters": {"postgresStorage": "5Gi"}}}
        self.appliance = {"metadata": {"uid": "appliance-uid"}}
        self.default_path = "./" + self.definition["path"]
        self.protected_path = "./" + self.policy["protectedPath"]
        self.marker = self.controller["LITELLM_DB_MODE_ANNOTATION"]
        self.checkpoint = self.controller["LITELLM_DB_CHECKPOINT"]
        self.system_id = "1234567890123456789"
        self.revision = "main@sha1:" + "a" * 40
        self.approval = {"data": {"schemaVersion": "1", "stage": "protect", "applianceUID": "appliance-uid",
                                  "activationUID": "module-uid", "initializedDeploymentUID": "gateway-uid",
                                  "ownerUID": "owner-uid", "databasePVCUID": "pvc-uid", "sourceRevision": self.revision}}
        self.repository = {"metadata": {"generation": 4}, "status": {"artifact": {"revision": self.revision}, "observedGeneration": 4,
                                      "conditions": [{"type": "Ready", "status": "True"}]}}
        self.owner = self.controller["generated_kustomization"](
            "litellm", self.definition, self.catalog, True, self.source, self.activation["spec"]["parameters"])
        self.owner["metadata"].update(generation=3, uid="owner-uid")
        self.owner["status"] = {"observedGeneration": 3, "lastAppliedRevision": self.revision,
                                "conditions": [{"type": "Ready", "status": "True"}]}
        self.gateway = {
            "metadata": {"uid": "gateway-uid", "generation": 8},
            "spec": {"replicas": 1, "template": {"spec": {"containers": [
                {"name": "litellm", "image": self.policy["baselineImage"]},
            ]}}},
            "status": {"observedGeneration": 8, "readyReplicas": 1, "replicas": 1},
        }
        self.pvc = {"metadata": {"uid": "pvc-uid", "resourceVersion": "13"}, "status": {"phase": "Bound"}}
        self.statefulset = {"metadata": {"uid": "pg-uid"}}
        self.gateway_pods = []
        self.fence = yaml.safe_load((CLUSTER_ROOT / "apps/ai/litellm/maintenance/postgres-fence/network-policy.yaml").read_text())
        self.fence["metadata"].update(uid="fence-uid", labels={"kustomize.toolkit.fluxcd.io/name": "app-litellm",
                                                             "kustomize.toolkit.fluxcd.io/namespace": "flux-system"})
        self.job = None
        self.migration_pods = []
        self.retry_job = None
        self.retry_pods = []
        self.applied = []
        self.status = []
        self.patches = []
        self.controller.update({
            "get_resource": self.get_resource,
            "get_core_resource": self.get_core_resource,
            "get_json": self.get_json,
            "get_applied_resource": self.get_applied_resource,
            "patch_json": lambda *args: self.patches.append(args),
            "appliance": lambda: self.appliance,
            "ensure_module_finalizer": lambda *_: None,
            "missing_module_dependencies": lambda *_: [],
            "apply_resource": self.applied.append,
            "patch_module_status": lambda *args: self.status.append(args),
        })

    def get_resource(self, group, version, plural, namespace, name):
        if (group, version, plural, namespace, name) == (
            "kustomize.toolkit.fluxcd.io", "v1", "kustomizations", "flux-system", "app-litellm",
        ):
            return self.owner
        if (group, version, plural, namespace, name) == ("apps", "v1", "deployments", "ai", "litellm"):
            return self.gateway
        if (group, version, plural, namespace, name) == ("apps", "v1", "statefulsets", "ai", "litellm-postgresql"):
            return self.statefulset
        if (group, version, plural, namespace, name) == ("source.toolkit.fluxcd.io", "v1", "gitrepositories", "flux-system", "flux-system"):
            return self.repository
        if (group, version, plural, namespace, name) == ("batch", "v1", "jobs", "ai", "magicstick-litellm-migrate-v1-112-2"):
            return self.job
        if (group, version, plural, namespace, name) == ("batch", "v1", "jobs", "ai", "magicstick-litellm-migrate-v1-112-2-r2"):
            return self.retry_job
        if (group, version, plural, namespace, name) == ("networking.k8s.io", "v1", "networkpolicies", "ai", "magicstick-litellm-postgres-fence"):
            return self.fence
        raise AssertionError("Unexpected Kubernetes read")

    def get_core_resource(self, version, plural, namespace, name):
        self.assertEqual((version, plural, namespace, name), ("v1", "persistentvolumeclaims", "ai", "data-litellm-postgresql-0"))
        return self.pvc

    def get_json(self, path):
        if path == "/api/v1/namespaces/ai/pods?labelSelector=app%3Dlitellm":
            return {"items": self.gateway_pods}
        if path == "/api/v1/namespaces/ai/pods?labelSelector=batch.kubernetes.io%2Fcontroller-uid%3Djob-uid":
            return {"items": self.migration_pods}
        if path == "/api/v1/namespaces/ai/pods?labelSelector=batch.kubernetes.io%2Fcontroller-uid%3Dretry-uid":
            return {"items": self.retry_pods}
        raise AssertionError(f"Unexpected Kubernetes read: {path}")

    def get_applied_resource(self, resource):
        self.assertEqual(resource, {"apiVersion": "v1", "kind": "ConfigMap",
                                    "metadata": {"name": "magicstick-litellm-database-maintenance",
                                                 "namespace": "flux-system"}})
        return self.approval

    def reconcile(self):
        return self.controller["reconcile_module"]("litellm", self.activation, self.catalog, self.source)

    def assert_blocked(self):
        self.assertEqual(self.reconcile()[0], "Degraded")
        self.assertEqual(self.status[-1][3], "DatabaseMaintenanceBlocked")
        self.assertEqual(self.applied, [], "No child spec may change on an invalid transition")

    def test_existing_owner_and_substitutions_preserved_for_protected_old_image(self):
        self.assertEqual(self.reconcile()[0], "Reconciling")  # old owner status cannot pass this apply
        expected = copy.deepcopy(self.owner)
        expected.pop("status")
        expected["metadata"].pop("generation")
        expected["metadata"].pop("uid")
        expected["spec"].update(path=self.protected_path, wait=True)
        self.assertEqual(self.applied, [expected])
        self.assertEqual([patch[1][0]["value"] for patch in self.patches], ["module-uid", "pvc-uid"])
        self.assertEqual([patch[1][1]["value"] for patch in self.patches], ["25", "13"])
        self.assertTrue(all(patch[1][2]["value"][self.marker] == "existing" for patch in self.patches))

    def test_default_and_new_install_without_approval_keep_the_unchanged_base(self):
        self.approval = None
        self.owner = None
        self.gateway = None
        self.reconcile()
        self.assertEqual(self.applied[0]["spec"]["path"], self.default_path)
        self.assertEqual(self.applied[0]["metadata"]["name"], "app-litellm")

    def test_wrong_device_or_unverified_old_deployment_does_not_change_owner(self):
        for field in ("applianceUID", "activationUID", "initializedDeploymentUID", "databasePVCUID", "ownerUID", "sourceRevision"):
            with self.subTest(field=field):
                initial = self.approval["data"][field]
                self.approval["data"][field] = "unexpected-uid"
                self.assert_blocked()
                self.approval["data"][field] = initial
        self.gateway["status"]["readyReplicas"] = 0
        self.assert_blocked()
        self.gateway["status"]["readyReplicas"] = 1
        self.gateway["spec"]["template"]["spec"]["containers"][0]["image"] = "ghcr.io/berriai/litellm:v1.112.2"
        self.assert_blocked()

    def test_non_ready_or_replaced_flux_owner_blocks_protection(self):
        self.owner["status"]["observedGeneration"] = 2
        self.assert_blocked()
        self.owner["status"]["observedGeneration"] = 3
        self.owner["metadata"]["labels"]["app.kubernetes.io/managed-by"] = "foreign-owner"
        self.assert_blocked()

    def test_removed_approval_does_not_fall_back_to_legacy_or_prune(self):
        self.set_profile("protectedPath")
        self.approval = None
        self.assertEqual(self.reconcile()[0], "Ready")
        self.assertEqual(self.applied[0]["spec"]["path"], self.protected_path)
        self.applied.clear()
        self.activation["spec"]["enabled"] = False
        self.assert_blocked()
        self.activation["spec"]["enabled"] = True
        self.activation["metadata"]["deletionTimestamp"] = "2026-12-07T00:00:00Z"
        self.assert_blocked()

    def set_profile(self, path_key, mode="existing"):
        self.owner["spec"]["path"] = "./" + self.policy[path_key]
        self.activation["metadata"]["annotations"] = {self.marker: mode}
        self.pvc["metadata"]["annotations"] = {self.marker: mode}
        if mode == "existing":
            self.pvc["metadata"]["annotations"][self.checkpoint] = f"{self.system_id}:{'b' * 64}:{'f' * 64}"
        replicas = 0 if path_key.startswith("quiesce") else 1
        image = self.policy["targetImage"] if path_key in ("targetPath", "quiesceTargetPath") else self.policy["baselineImage"]
        self.gateway["spec"].update(replicas=replicas)
        self.gateway["spec"]["template"]["spec"]["containers"][0].update(
            image=image, env=[{"name": "DISABLE_SCHEMA_UPDATE", "value": "true"}])
        self.gateway["status"].update(replicas=replicas, readyReplicas=replicas)

    def set_migration_receipt(self, mode="existing"):
        data = self.approval["data"]
        data.update(stage="serve-target", migrationJobUID="job-uid", databaseSystemId=self.system_id, preMigrationSchemaSHA256="b" * 64,
                    verifiedSchemaSHA256="c" * 64, verifiedLedgerSHA256="e" * 64)
        if mode == "existing":
            data["backupSHA256"] = "d" * 64
            data["preMigrationLedgerSHA256"] = "f" * 64
        self.job = yaml.safe_load((CLUSTER_ROOT / "apps/ai/litellm/maintenance/migrate-v1.112.2/job.yaml").read_text())
        self.job["metadata"]["uid"] = "job-uid"
        self.job["spec"]["suspend"] = False
        annotations = self.job["spec"]["template"]["metadata"]["annotations"]
        for key, value in {"mode": mode, "appliance-uid": "appliance-uid", "activation-uid": "module-uid",
                           "owner-uid": "owner-uid", "deployment-uid": "gateway-uid", "pvc-uid": "pvc-uid",
                           "system-id": data["databaseSystemId"], "source-schema-sha256": "b" * 64,
                           "source-ledger-sha256": data.get("preMigrationLedgerSHA256", "none"),
                           "backup-sha256": data.get("backupSHA256", "none")}.items():
            annotations[f"appliance.magicstick.dev/litellm-db-{key}"] = value
        self.job["status"] = {"succeeded": 1, "conditions": [{"type": "Complete", "status": "True"}]}
        terminated = {"state": {"terminated": {"exitCode": 0}}, "restartCount": 0}
        self.migration_pods = [{
            "metadata": {"ownerReferences": [{"kind": "Job", "controller": True, "uid": "job-uid",
                                               "name": "magicstick-litellm-migrate-v1-112-2"}]},
            "status": {"phase": "Succeeded", "initContainerStatuses": [{"name": "check-source", **terminated}],
                       "containerStatuses": [{"name": "migrate", **terminated,
                                              "imageID": "ghcr.io/berriai/litellm@" + self.policy["targetPlatformDigests"][0]}]},
        }]

    def test_owner_and_module_reconstruction_cannot_start_legacy_again(self):
        self.set_profile("targetPath")
        self.approval = None
        self.owner = None
        self.assert_blocked()
        self.activation["metadata"].pop("annotations")
        self.assert_blocked()  # immutable volume identity is still enrolled

    def test_cannot_park_until_protected_old_is_observed(self):
        self.approval["data"]["stage"] = "park-old"
        self.assert_blocked()
        self.set_profile("protectedPath")
        self.gateway["spec"]["template"]["spec"]["containers"][0]["env"] = []
        self.assert_blocked()
        self.set_profile("protectedPath")
        self.pvc["metadata"]["annotations"].pop(self.checkpoint)
        self.assert_blocked()  # no frozen database identity before quiescence
        self.approval["data"].update(databaseSystemId=self.system_id, preMigrationSchemaSHA256="b" * 64,
                                     preMigrationLedgerSHA256="f" * 64)
        self.reconcile()
        self.assertEqual(self.applied[-1]["spec"]["path"], "./" + self.policy["quiesceOldPath"])
        self.assertEqual(self.patches[-1][1][2]["value"][self.checkpoint], f"{self.system_id}:{'b' * 64}:{'f' * 64}")

    def test_serving_target_requires_quiescence_job_identity_and_database_evidence(self):
        self.set_profile("quiesceOldPath")
        self.set_migration_receipt()
        for key in ("migrationJobUID", "databaseSystemId", "preMigrationSchemaSHA256", "preMigrationLedgerSHA256",
                    "verifiedSchemaSHA256", "verifiedLedgerSHA256", "backupSHA256"):
            previous = self.approval["data"].pop(key)
            self.assert_blocked()
            self.approval["data"][key] = previous
        self.gateway_pods.append({"metadata": {"deletionTimestamp": "2026-12-07T00:00:00Z"}})
        self.assert_blocked()
        self.gateway_pods.clear()
        self.migration_pods[0]["status"]["containerStatuses"][0]["imageID"] = "unexpected"
        self.assert_blocked()
        self.set_migration_receipt()
        self.job["spec"]["template"]["spec"]["containers"][0]["args"] = ["# skipped the migration"]
        self.assert_blocked()
        self.set_migration_receipt()
        self.job["status"]["active"] = 1
        self.assert_blocked()
        self.job["status"].pop("active")
        self.reconcile()
        self.assertEqual(self.applied[-1]["spec"]["path"], "./" + self.policy["targetPath"])

    def test_missing_or_drifted_postgres_ingress_fence_blocks_serving(self):
        self.set_profile("quiesceOldPath")
        self.set_migration_receipt()
        fence = self.fence
        self.fence = None
        self.assert_blocked()
        self.fence = fence
        self.fence["spec"]["ingress"].append({})
        self.assert_blocked()

    def set_retained_oom(self):
        self.set_profile("protectedPath")
        self.set_migration_receipt()
        self.retry_job = copy.deepcopy(self.job)
        self.retry_job["metadata"].update(name=self.controller["LITELLM_DB_RETRY"], uid="retry-uid")
        self.retry_job["spec"]["template"]["metadata"]["annotations"]["appliance.magicstick.dev/litellm-db-backup-sha256"] = "1" * 64
        self.retry_pods = copy.deepcopy(self.migration_pods)
        self.retry_pods[0]["metadata"]["ownerReferences"][0].update(name=self.controller["LITELLM_DB_RETRY"], uid="retry-uid")
        self.retry_pods[0]["spec"] = copy.deepcopy(self.retry_job["spec"]["template"]["spec"])
        self.job["spec"]["template"]["spec"]["containers"][0]["resources"]["limits"]["memory"] = "1Gi"
        args = self.job["spec"]["template"]["spec"]["initContainers"][0]["args"]
        args[0] = args[0][:args[0].index("# A newly admitted Pod")] + args[0][args[0].index("system_id=$(query"):]
        self.assertEqual(hashlib.sha256(args[0].encode()).hexdigest(), self.policy["legacyOneGiCheckCommandSHA256"])
        self.job["status"] = {"failed": 1, "conditions": [{"type": "Failed", "status": "True"}]}
        self.migration_pods[0]["status"]["phase"] = "Failed"
        self.migration_pods[0]["status"]["containerStatuses"][0]["state"] = {"terminated": {"exitCode": 137, "reason": "OOMKilled"}}
        self.approval["data"].update(migrationAttempt="2", previousMigrationJobUID="job-uid",
                                     previousRestoredBackupSHA256="d" * 64, migrationJobUID="retry-uid", backupSHA256="1" * 64)

    def test_second_job_cannot_park_until_prior_oom_and_verified_restore_match(self):
        self.set_retained_oom()
        self.approval["data"]["stage"] = "park-old"
        self.assert_blocked()  # a second job already exists
        self.retry_job = None
        for key in ("previousRestoredBackupSHA256", "previousMigrationJobUID", "databasePVCUID"):
            old = self.approval["data"][key]
            self.approval["data"][key] = "unexpected"
            self.assert_blocked()
            self.approval["data"][key] = old
        self.job["status"]["active"] = 1
        self.assert_blocked()
        del self.job["status"]["active"]
        term = self.migration_pods[0]["status"]["containerStatuses"][0]["state"]["terminated"]
        term["reason"] = "Error"
        self.assert_blocked()
        term["reason"] = "OOMKilled"
        self.reconcile()
        self.assertEqual(self.applied[-1]["spec"]["path"], "./" + self.policy["quiesceOldRetryPath"])

    def test_second_job_only_releases_its_own_success_with_exact_limit_and_fence(self):
        self.set_retained_oom()
        self.set_profile("quiesceOldRetryPath")
        self.assert_blocked()  # stale fence targeting the first job
        self.fence["spec"]["ingress"][0]["from"][0]["podSelector"]["matchLabels"]["batch.kubernetes.io/job-name"] = self.controller["LITELLM_DB_RETRY"]
        for spec in (self.retry_job["spec"]["template"]["spec"], self.retry_pods[0]["spec"]):
            limits = spec["containers"][0]["resources"]["limits"]
            limits["memory"] = "1Gi"
            self.assert_blocked()
            limits["memory"] = "2Gi"
        self.approval["data"]["migrationJobUID"] = "job-uid"
        self.assert_blocked()
        self.approval["data"]["migrationJobUID"] = "retry-uid"
        self.approval["data"]["migrationAttempt"] = "1"
        self.assert_blocked()
        self.approval["data"]["migrationAttempt"] = "2"
        self.reconcile()
        self.assertEqual(self.applied[-1]["spec"]["path"], "./" + self.policy["targetPath"])

    def test_fresh_profile_cannot_adopt_existing_resources(self):
        self.approval["data"]["stage"] = "prepare-fresh"
        self.assert_blocked()
        self.owner = None
        self.gateway = None
        self.assert_blocked()  # StatefulSet preexisting
        self.statefulset = None
        self.assert_blocked()  # retained PVC preexisting
        self.pvc = None
        self.reconcile()
        self.assertEqual(self.applied[-1]["spec"]["path"], "./" + self.policy["quiesceTargetPath"])
        self.assertEqual(self.patches[-1][1][2]["value"][self.marker], "fresh")

    def test_fresh_target_accepts_only_fresh_completed_job_without_backup(self):
        self.set_profile("quiesceTargetPath", "fresh")
        self.pvc["metadata"].pop("annotations")
        self.set_migration_receipt("fresh")
        self.approval["data"]["backupSHA256"] = "d" * 64
        self.assert_blocked()
        self.approval["data"].pop("backupSHA256")
        self.reconcile()
        self.assertEqual(self.applied[-1]["spec"]["path"], "./" + self.policy["targetPath"])
        self.assertEqual(self.patches[-1][1][2]["value"][self.marker], "fresh")

    def test_downgrade_requires_parked_target_terminal_job_and_matching_restore(self):
        self.set_profile("targetPath")
        self.set_migration_receipt()
        self.approval["data"].update(stage="restore-old", restoredBackupSHA256="d" * 64, verifiedSchemaSHA256="b" * 64,
                                     verifiedLedgerSHA256="f" * 64)
        self.assert_blocked()
        self.set_profile("quiesceTargetPath")
        self.approval["data"]["restoredBackupSHA256"] = "e" * 64
        self.assert_blocked()
        self.approval["data"]["restoredBackupSHA256"] = "d" * 64
        self.job["status"]["conditions"] = []
        self.assert_blocked()
        self.job["status"]["conditions"] = [{"type": "Failed", "status": "True"}]
        self.reconcile()
        self.assertEqual(self.applied[-1]["spec"]["path"], self.protected_path)

    def test_abort_in_unchanged_parked_old_requires_original_checkpoint_and_no_job(self):
        self.set_profile("quiesceOldPath")
        self.set_migration_receipt()
        self.approval["data"].update(stage="resume-old-unmodified", verifiedSchemaSHA256="b" * 64,
                                     verifiedLedgerSHA256="f" * 64)
        self.assert_blocked()  # even a completed or failed Job prohibits this path
        self.job = None
        self.approval["data"]["verifiedLedgerSHA256"] = "e" * 64
        self.assert_blocked()
        self.approval["data"]["verifiedLedgerSHA256"] = "f" * 64
        self.set_profile("quiesceTargetPath")
        self.assert_blocked()
        self.set_profile("quiesceOldPath")
        self.reconcile()
        self.assertEqual(self.applied[-1]["spec"]["path"], self.protected_path)

    def test_parked_gateway_does_not_satisfy_runtime_module_dependencies(self):
        self.set_profile("quiesceOldPath")
        self.approval = None
        self.assertEqual(self.reconcile()[0], "Maintenance")
        self.assertFalse(self.controller["module_ready"]("litellm", self.catalog))


if __name__ == "__main__":
    unittest.main()
