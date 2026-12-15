# SPDX-License-Identifier: BUSL-1.1
"""CHANNEL: no root, real host, cluster, package installation or network required."""
from contextlib import ExitStack, closing
from copy import deepcopy
from pathlib import Path
import sqlite3
import sys
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "files"))
import software_channel as software
import software_contract as contract
import upgrade_database as database
import upgrade_host as host
import upgrade_manager as manager


class UpgradeTests(unittest.TestCase):
    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        self.root = Path(self.stack.enter_context(tempfile.TemporaryDirectory()))
        self.mock(software, "STATE", new=self.root)
        self.host = dict(config="a"*64, commit="b"*40, nodeUid="node", bootId="before")
        self.request = dict(nodeUid="node", bootId="before", operationUid="owner", requestId="a"*32,
                            upgradeStep="k3s-v1")
        self.model = dict(uid="my-uid", generation=3, enabled=True, spec="original", phase="Ready", deleting=False)
        self.models = dict(local=self.model, idle={**self.model, "uid":"other", "enabled":False, "phase":"Stopped"})
        self.journal = dict(host=self.host, step="k3s-v1", target={"id": "k3s-v1"}, models=deepcopy(self.models),
                            requestId=self.request["requestId"], stopping=[], starting=[], phase="prepared")

    def mock(self, module, name, **kwargs):
        return self.stack.enter_context(patch.object(module, name, **kwargs))

    def test_skip_releases_is_inventory_driven_and_current_steps_do_not_execute(self):
        self.mock(manager, "identity", return_value=self.host)
        self.mock(manager, "models", side_effect=lambda _: deepcopy(self.models))
        result = dict(state="current", detail="Already installed", before="A", after="A")
        for area in ("packages", "hardware", "k3s", "network", "ubuntu"):
            self.mock(host, area, return_value=result)
        self.mock(database, "inspect", return_value={**result, "state":"ready", "evidence":{"private":"not public"}})
        self.mock(manager.shutil, "disk_usage", return_value=Mock(free=5*manager.GIB))
        config = {"syncPath":"magic-cluster/flux/entrypoints/single-node"}
        preview = manager.plan(self.root, config, Mock(), False)
        self.assertNotIn("ready", [s["state"] for s in preview["steps"]])
        data = manager.plan(self.root, config, Mock(), True)
        public = contract.public_upgrade(data)
        self.assertEqual(public["models"], 1)
        self.assertEqual([s["id"] for s in public["steps"] if s["state"] == "ready"], ["litellm-v1"])
        self.assertNotIn("private", str(public))
        self.assertEqual(len(public["steps"]), 6)
        self.models["local"]["uid"] = "replacement"
        with self.assertRaisesRegex(ValueError, "changed"):
            manager.run(self.request, None, Mock(), config, {"commit":self.host["commit"], "upgradeDigest":contract.digest(data)})
        self.assertFalse((self.root / manager.JOURNAL).exists())

    def test_models_use_generation_and_uid_and_do_not_restart_foreign_changes(self):
        self.mock(manager, "models", side_effect=lambda _: deepcopy(self.models))
        def toggle(_, name, old, enabled):
            self.assertEqual(self.models[name]["uid"], old["uid"])
            self.models[name].update(generation=old["generation"]+1, enabled=enabled,
                                     phase="Ready" if enabled else "Stopped")
        change = self.mock(manager, "toggle", side_effect=toggle)
        manager.park(None, self.journal, Mock())
        self.assertEqual(self.journal["stopping"], ["local"])
        self.model["uid"] = "not-ours"
        with self.assertRaisesRegex(RuntimeError, "identity"):
            manager.restore(None, self.journal, Mock())
        self.assertEqual(change.call_count, 1)
        self.model["uid"] = "my-uid"
        manager.restore(None, self.journal, Mock())
        manager.restore(None, self.journal, Mock())
        self.assertEqual(change.call_count, 2)
        self.assertFalse(self.models["idle"]["enabled"])

    def test_sqlite_snapshot_includes_matching_token_and_restorable_history(self):
        server = self.root / "server"
        (server / "db").mkdir(parents=True)
        self.mock(host, "SERVER", new=server)
        self.mock(host, "K3S", new=self.root / "k3s")
        self.mock(host.os, "sync", create=True)
        host.K3S.write_text("test binary")
        (server / "token").write_text("synthetic")
        with closing(sqlite3.connect(server / "db/state.db")) as db, db:
            db.execute("create table kube(value text)")
            db.execute("insert into kube values ('preserve')")
        target = self.root / "backup"
        target.mkdir()
        host.backup_sqlite(target)
        self.assertEqual((target / "token").read_text(), "synthetic")
        with closing(sqlite3.connect(target / "db/state.db")) as db:
            self.assertEqual(db.execute("select * from kube").fetchall(), [("preserve",)])

    def test_version_hops_never_skip_downgrade_or_accept_an_unknown_build(self):
        self.assertEqual(host.k3s_path("v1.33.1+k3s1"), list(host.RELEASES))
        self.assertEqual(host.k3s_path("v1.35.9+k3s1"), [host.TARGET])
        self.assertEqual(host.k3s_path(host.TARGET), [])
        for bad in ["v1.32.0+k3s1", "v1.38.0+k3s1", "v1.36.4-rc1", "v1.3.8"]:
            with self.assertRaises(ValueError):
                host.k3s_path(bad)

    def fake_machine(self):
        lease = self.mock(manager.guard, "Reservation").return_value
        lease.uid = None
        lease.owner = "owner"
        self.mock(manager.guard, "assert_idle")
        self.mock(manager, "node", return_value={"metadata":{"uid":"node"}})
        self.mock(manager, "park")
        self.mock(manager, "restore")
        self.mock(software, "verify")
        self.mock(host, "verify", return_value=True)

    def test_planned_boot_only_verifies_no_repeated_install_or_restart(self):
        self.fake_machine()
        apply = self.mock(host, "apply", return_value=True)
        reboot = self.mock(manager.subprocess, "run")
        self.journal.update(step="hardware-v1")
        self.request.update(upgradeStep="hardware-v1")
        self.assertIsNone(manager.perform(self.root, self.journal, "hardware-v1", "owner", Mock(), None))
        self.assertEqual(reboot.call_count, 1)
        software.write_json(self.root / "state.json", {"current":{"operationUid":"owner","phase":"Applying"}})
        self.mock(software, "config", return_value={})
        self.mock(manager.host_updates, "process_start", return_value="100")
        self.mock(manager, "identity", side_effect=[self.host, {**self.host, "bootId":"new"}])
        with self.assertRaises(ValueError):
            manager.resume(self.request, None, Mock(), {})
        manager.resume(self.request, None, Mock(), {})
        self.assertFalse((self.root / manager.JOURNAL).exists())
        self.assertTrue((self.root / "upgrade-receipts/hardware-v1.json").exists())
        self.assertEqual(apply.call_count, 1)
        self.assertEqual(reboot.call_count, 1)
        with self.assertRaises(ValueError):
            manager.resume(self.request, None, Mock(), {})

    def test_failure_retains_the_original_snapshot_and_never_blindly_replays(self):
        self.fake_machine()
        apply = self.mock(host, "apply", side_effect=RuntimeError("power loss"))
        with self.assertRaises(RuntimeError):
            manager.perform(self.root, self.journal, "k3s-v1", "owner", Mock(), None)
        interrupted = software.read_json(self.root / manager.JOURNAL)
        self.assertEqual(interrupted["models"], self.journal["models"])
        self.assertEqual([s["id"] for s in manager.recovery_steps(self.root, interrupted)], ["verify-recovery"])
        host.verify.return_value = False
        manager.perform(self.root, interrupted, "verify-recovery", "new", Mock(), None)
        self.assertFalse((self.root / "upgrade-receipts/k3s-v1.json").exists())
        apply.assert_called_once()
        manager.restore.assert_called_once()

    def test_network_confirmation_and_rollback_are_distinct(self):
        self.fake_machine()
        self.journal["step"] = "network-v1"
        def transition(action, *_):
            path = self.root / manager.NETWORK
            if action == "apply":
                software.write_json(path, {"phase":"awaiting-verification"})
            else:
                path.unlink()
        self.mock(host, "transition", side_effect=transition)
        manager.perform(self.root, self.journal, "network-v1", "first", Mock(), None)
        manager.restore.assert_not_called()
        self.assertEqual([s["id"] for s in manager.recovery_steps(self.root, self.journal)],
                         ["confirm-network", "restore-network"])
        manager.perform(self.root, self.journal, "restore-network", "second", Mock(), None)
        self.assertFalse((self.root / "upgrade-receipts/network-v1.json").exists())
        manager.restore.assert_called_once()

    def bundle(self):
        base = ROOT / "magic-cluster"
        folder = base / "apps/ai/litellm/maintenance/migrate-v1.112.2"
        for path in (base / "platform/magicstick-operator/module-catalog.yaml", folder / "job.yaml", folder / "network-policy.yaml"):
            (self.root / path.name).write_bytes(path.read_bytes())
        self.mock(software, "BASE", new=self.root)
        return database.bundle()

    def test_rehearsal_uses_reviewed_bundle_but_no_production_mounts_or_credentials(self):
        policy, job, _ = self.bundle()
        pod = database.private_pod(job, "example")
        self.assertNotIn("secretKeyRef", str(pod))
        self.assertNotIn("persistentVolumeClaim", str(pod))
        self.assertNotIn("litellm-postgresql.ai", str(pod))
        self.assertFalse(pod["spec"]["automountServiceAccountToken"])
        self.assertTrue(all("emptyDir" in v for v in pod["spec"]["volumes"]))
        container = pod["spec"]["containers"][1]
        self.assertEqual(container["image"], policy["targetImage"])
        self.assertEqual(container["resources"]["limits"]["memory"], "2Gi")
        self.assertTrue(job["spec"]["suspend"])

    def test_failed_restore_proves_source_unchanged_before_resuming_and_never_arms_job(self):
        self.bundle()
        source = dict(databaseSystemId="123", schema="s", ledger="l", stable="st")
        evidence = dict(source=source, approvalUid="", postgresUID="pg", protected=False, sourceRevision="ref@sha1:"+"b"*40)
        self.mock(database,"live",return_value={"sourceRevision":evidence["sourceRevision"]})
        self.mock(database,"obj",side_effect=lambda _, kind, *args, **kwargs: {"metadata":{"uid":"pg"}} if kind=="pod" else None)
        self.mock(database,"fingerprint",return_value=source)
        self.mock(database,"serving",return_value=True)
        self.mock(database,"check_fence")
        self.mock(database,"pg",side_effect=lambda *args, stdout: stdout.write(b"synthetic backup"))
        self.mock(database,"rehearse",side_effect=RuntimeError("restore failed"))
        change = self.mock(database,"change",return_value="approved")
        authorize = self.mock(database,"authorize")
        with self.assertRaisesRegex(RuntimeError, "restore failed"):
            database.migrate(Mock(), self.host, self.root, evidence)
        self.assertEqual([x.args[2] for x in change.call_args_list], ["protect","park-old","resume-old-unmodified"])
        authorize.assert_not_called()

    def test_step_recovery_cannot_be_used_as_a_channel_switch_or_with_stale_evidence(self):
        channel = dict(kind="tag", value="v1.1.1")
        preview = dict(id="p", channel=channel, commit="c", ready=True, configurationId="id", checkedAtEpoch=1000,
                       upgrade=dict(active=True, steps=[dict(id="verify-recovery", state="ready")]))
        capability = dict(channel=channel, id="id", supported=True, hostCommit="c", upgradePending=True, preview=preview)
        payload = dict(softwarePreviewId="p", softwareChannel=channel, planId="id")
        for extra, now in [({},1001), ({"upgradeStep":"verify-recovery"},1901), ({"upgradeStep":"k3s-v1"},1001)]:
            with self.assertRaises(ValueError):
                contract.validate_request("apply-software-channel", payload | extra, capability, now)
        self.assertEqual(contract.validate_request("apply-software-channel", payload | {"upgradeStep":"verify-recovery"},
                                                   capability, 1001), channel)

    def test_only_suggest_dhcp_for_unconfigured_physical_ports_and_preserve_existing_routes(self):
        import ethernet_defaults
        import network_config
        config = {"network": {"ethernets": {"eno1": {"addresses": ["192.0.2.1/24"]},
                                            "eno2": {"dhcp4": False}, "eno3": {"dhcp4": True}}}}
        self.mock(network_config, "configuration", return_value=(deepcopy(config), {}, "fingerprint"))
        self.mock(network_config, "command", side_effect=["active", '[{"dev":"wlan0","metric":800}]'])
        self.mock(ethernet_defaults, "physical_ethernet", return_value=[("eno" + str(i), "") for i in range(1, 5)])
        self.assertEqual(host.missing_ethernet(), ["eno4 (metric 900)"])
        self.assertEqual(network_config.command.call_count, 2)

    def test_verified_migration_drift_is_blocked_but_recurrent_package_updates_are_allowed(self):
        self.mock(manager, "identity", return_value=self.host)
        self.mock(manager, "models", return_value={})
        self.mock(manager.shutil, "disk_usage", return_value=Mock(free=5*manager.GIB))
        for probe in ("network", "packages", "k3s", "ubuntu", "hardware", "inspect"):
            key = "litellm" if probe == "inspect" else probe
            self.mock(database if probe == "inspect" else host, probe, return_value=dict(
                state="ready", detail="Available", before="A", after="B"))
            software.write_json(self.root / "upgrade-receipts" / (key + "-v1.json"), {"nodeUid":"node"})
        data = manager.plan(self.root, {"syncPath":"magic-cluster/flux/entrypoints/single-node"}, Mock(), True)
        self.assertEqual([s["id"] for s in data["steps"] if s["state"] == "blocked"], ["network-v1", "litellm-v1"])

    def test_only_promote_live_database_after_comparing_with_rehearsed_schema_and_stable_ledger(self):
        self.bundle()
        source = dict(databaseSystemId="123", schema="original", ledger="old", stable="before")
        trial = dict(databaseSystemId="456", schema="new", ledger="trial-ledger", stable="verified")
        evidence = dict(source=source, approvalUid="", postgresUID="pg", protected=True, sourceRevision="ref@sha1:"+"b"*40)
        self.mock(database, "live", side_effect=lambda _: {"sourceRevision":evidence["sourceRevision"]})
        self.mock(database, "obj", return_value={"metadata":{"uid":"pg"}})
        self.mock(database, "serving", return_value=True)
        self.mock(database, "check_fence")
        self.mock(database, "pg", side_effect=lambda *args, stdout: stdout.write(b"synthetic backup"))
        self.mock(database, "rehearse", return_value=trial)
        change = self.mock(database, "change", return_value="approved")
        authorize = self.mock(database, "authorize")
        live = dict(trial, databaseSystemId="123", ledger="unique-production-ids")
        proof = self.mock(database, "fingerprint")
        for field in ("databaseSystemId", "schema", "stable", "ledger", "valid"):
            backup = self.root / field
            backup.mkdir()
            change.reset_mock()
            proof.side_effect = [source, live if field == "valid" else {**live, field: source["ledger"]}]
            if field == "valid":
                database.migrate(Mock(), self.host, backup, evidence)
                self.assertEqual([x.args[2] for x in change.call_args_list], ["park-old", "serve-target"])
                self.assertEqual(software.read_json(backup / "after.json")["verifiedLedgerSHA256"], live["ledger"])
            else:
                with self.assertRaisesRegex(RuntimeError, "differs from rehearsal"):
                    database.migrate(Mock(), self.host, backup, evidence)
                self.assertEqual([x.args[2] for x in change.call_args_list], ["park-old"])
                self.assertFalse((backup / "after.json").exists())
        self.assertEqual(authorize.call_count, 5)

    def test_kubernetes_may_omit_empty_ingress_but_may_not_change_migrator_access(self):
        _, job, network = self.bundle()
        actual = deepcopy(network)
        del actual["spec"]["ingress"]
        database.check_migration_policy(actual, network)
        for field, value in (("ingress", [{}]), ("egress", [{}]), ("policyTypes", ["Ingress"]),
                             ("podSelector", {})):
            with self.assertRaisesRegex(RuntimeError, "policy differs"):
                database.check_migration_policy({**actual, "spec": {**actual["spec"], field: value}}, network)
        checker = database.private_pod(job, "example")["spec"]["containers"][2]
        self.assertEqual(checker["name"], "check-source")
        self.assertEqual(checker["resources"]["limits"]["memory"], "128Mi")
        self.assertEqual(checker["env"], [])
        self.assertNotIn("/copy", str(checker["volumeMounts"]))
