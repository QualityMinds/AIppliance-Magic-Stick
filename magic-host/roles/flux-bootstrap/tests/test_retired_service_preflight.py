# SPDX-License-Identifier: BUSL-1.1
"""CHANNEL-06: retiring a service never deletes its workspaces on upgrade."""
import runpy
from pathlib import Path
import unittest


ROLE = Path(__file__).resolve().parents[1]
CHECK = runpy.run_path(str(ROLE / "files/retired_service_preflight.py"))
APP = "appinstances.appliance.magicstick.dev"
APPLIANCE = "appliances.appliance.magicstick.dev"
MODULE = "moduleactivations.appliance.magicstick.dev"
FLUX = "kustomizations.kustomize.toolkit.fluxcd.io"
HELM = "helmreleases.helm.toolkit.fluxcd.io"


class RetirementPreflightTests(unittest.TestCase):
    def run_check(self, entries):
        types = {resource for _, resource in entries}

        def read(*args):
            if args[:2] == ("get", "customresourcedefinition"):
                self.assertEqual(args[3:], ("--ignore-not-found",))
                if args[2] not in types:
                    return None
                return {"kind": "CustomResourceDefinition", "metadata": {"name": args[2]}}
            self.assertEqual(args[0], "-n")
            self.assertEqual(args[2], "get")
            return {"items": entries.get((args[1], args[3]), [])}

        return CHECK["blockers"](read)

    def test_fresh_installation_and_standalone_opencode_are_unaffected(self):
        self.assertEqual(self.run_check({}), [])
        self.assertEqual(self.run_check({
            ("ai-system", APP): [{"spec": {"application": "opencode"}}],
            ("ai-system", MODULE): [{"spec": {"module": "opencode", "enabled": True}}],
            ("flux-system", FLUX): [{"metadata": {"name": "app-opencode"}, "spec": {}}],
            ("ai-system", HELM): [{"spec": {"chart": {"spec": {
                "chart": "./magic-cluster/apps/instances/opencode"}}}}],
        }), [])

    def test_stopped_instance_still_needs_normal_removal_before_upgrade(self):
        self.assertEqual(self.run_check({("ai-system", APP): [
            {"spec": {"application": "kubeopencode", "enabled": False}}
        ]}), ["registered instances"])

    def test_legacy_git_owned_configuration_must_be_archived_first(self):
        for spec in ({"instances": {"kubeopencode": [{"name": "old"}]}},
                     {"modules": {"kubeopencode": {"enabled": True}}}):
            with self.subTest(spec=spec):
                self.assertEqual(self.run_check({("ai-system", APPLIANCE): [{"spec": spec}]}),
                                 ["saved appliance configuration"])

    def test_disabled_module_only_passes_after_flux_has_removed_the_releases(self):
        disabled = {("ai-system", MODULE): [{"spec": {"module": "kubeopencode", "enabled": False}}]}
        self.assertEqual(self.run_check(disabled), [])
        for resource, item, reason in (
            (("flux-system", FLUX), {"metadata": {"name": "app-kubeopencode"}, "spec": {}},
             "Flux module reconciliation"),
            (("flux-system", HELM), {"metadata": {"name": "kubeopencode"}, "spec": {}},
             "operator Helm release"),
            (("ai-system", HELM), {"spec": {"chart": {"spec": {
                "chart": "./magic-cluster/apps/instances/kubeopencode"}}}}, "instance Helm releases"),
        ):
            with self.subTest(resource=resource):
                self.assertEqual(self.run_check({**disabled, resource: [item]}), [reason])
        self.assertEqual(self.run_check({("ai-system", MODULE): [{"spec": {"module": "kubeopencode"}}]}),
                         ["enabled module"])

    def test_unavailable_state_is_neither_absence_nor_permission_to_upgrade(self):
        with self.assertRaises(ValueError):
            CHECK["blockers"](lambda *args: {"items": []})
        with self.assertRaises(PermissionError):
            def unavailable(*_):
                raise PermissionError("test")
            CHECK["blockers"](unavailable)

    def test_preflight_executes_before_either_flux_source_is_changed(self):
        import yaml
        tasks = yaml.safe_load((ROLE / "tasks/main.yml").read_text())
        names = [task["name"] for task in tasks]
        check = names.index("Check that the retired service has been removed on the running revision")
        for name in ("Migrate legacy setup rollout strategy before Flux server-side apply",
                     "Bootstrap Flux through GitHub write-capable CLI path",
                     "Bootstrap Flux through public read-only path"):
            self.assertLess(check, names.index(name))
        self.assertFalse(tasks[check]["changed_when"])
