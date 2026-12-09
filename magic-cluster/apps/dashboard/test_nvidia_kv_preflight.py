import unittest
from unittest.mock import Mock, patch

from test_dashboard_api import load_server


class NvidiaKvPreflightTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.api = load_server()

    def setUp(self):
        self.node = {"metadata": {"name": "node-a", "uid": "uid-a", "labels": {
            "nvidia.com/gpu.count": "2", "appliance.magicstick.dev/nvidia-dra-config": "owned"}},
            "status": {"nodeInfo": {"bootID": "boot-a"}}}
        self.cards = [{"node": "node-a", "nodeUid": "uid-a", "bootId": "boot-a",
                       "uuid": f"GPU-00000000-0000-0000-0000-{i:012d}", "cudaComputeCapability": sm}
                      for i, sm in enumerate(["8.6.0", "8.9.0"])]
        self.dra = {"backend": "dra", "phase": "Ready", "nodeUid": "uid-a", "devices": self.cards}

    def target(self):
        return {"id": "nvidia-gpu", "kvCacheTypes": {"VLLM": self.api["kv_cache_options"]("VLLM", "nvidia-gpu", [self.node], self.dra)}}

    def selected(self, *indices):
        return {"gpuDevices": [{"uuid": self.cards[i]["uuid"], "nodeUid": "uid-a", "nodeName": "node-a"} for i in indices]}

    def test_pool_and_each_exact_card_use_native_capability_not_product_name(self):
        admit = self.api["require_kv_cache_type_available"]
        target = self.target()
        self.assertEqual(admit(target, "VLLM", "auto", self.selected(0)), "auto")
        for local in ({}, self.selected(0), self.selected(1, 0)):
            with self.subTest(local=local), self.assertRaisesRegex(self.api["KvCacheConflict"], r"SM 8\.9.*SM 8\.6.*Use Auto") as exc:
                admit(target, "VLLM", "fp8", local)
            self.assertEqual((exc.exception.status, exc.exception.code), (409, "KV_CACHE_INCOMPATIBLE"))
        for sm in ("8.9.0", "9.0.0", "10.0.0"):
            self.cards[1]["cudaComputeCapability"] = sm
            self.assertEqual(admit(self.target(), "VLLM", "fp8", self.selected(1)), "fp8")
        self.assertFalse(any(o.get("unavailableReason") for o in self.api["kv_cache_options"]("VLLM", "amd-gpu")))
        self.assertFalse(any(o.get("deviceChecks") for o in self.api["kv_cache_options"]("OLlama", "nvidia-gpu")))

    def test_missing_stale_or_ambiguous_evidence_is_not_a_supported_gpu(self):
        admit = self.api["require_kv_cache_type_available"]
        for field, value in (("cudaComputeCapability", "86"), ("cudaComputeCapability", None),
                             ("cudaComputeCapability", "not-a-version"), ("bootId", "old"), ("nodeUid", "other")):
            with self.subTest(field=field), patch.dict(self.cards[1], {field: value}), self.assertRaisesRegex(self.api["KvCacheConflict"], "Cannot verify"):
                admit(self.target(), "VLLM", "fp8", self.selected(1))
        with patch.dict(self.dra, {"devices": self.cards[:1]}), self.assertRaisesRegex(self.api["KvCacheConflict"], "Cannot verify"):
            admit(self.target(), "VLLM", "fp8", self.selected(1))
        labels=self.node["metadata"]["labels"]
        labels.clear()
        labels.update({"nvidia.com/gpu.count": "1", "nvidia.com/gpu.compute.major": "8", "nvidia.com/gpu.compute.minor": "6"})
        with self.assertRaisesRegex(self.api["KvCacheConflict"], r"SM 8\.6"):
            admit(self.target(), "VLLM", "fp8")
        labels["nvidia.com/gpu.compute.minor"]="9"
        self.assertEqual(admit(self.target(), "VLLM", "fp8"), "fp8")
        with patch.dict(labels, {"nvidia.com/mig.config": "all-1g.5gb"}), self.assertRaisesRegex(self.api["KvCacheConflict"], "Cannot verify"):
            admit(self.target(), "VLLM", "fp8")
        labels["nvidia.com/gpu.count"]="2"
        with self.assertRaisesRegex(self.api["KvCacheConflict"], "Cannot verify"):
            admit(self.target(), "VLLM", "fp8")

    def test_existing_fp8_start_and_edit_reject_before_write_but_stop_is_available(self):
        local = {"engine": "VLLM", "computeTarget": "nvidia-gpu", "kvCacheType": "fp8", **self.selected(0)}
        activation = {"metadata": {"name":"demo","uid":"uid-1","resourceVersion":"42","generation":2},
                      "spec":{"type":"local","local":local,"enabled":False}}
        write=Mock(return_value=activation)
        with patch.dict(self.api, {"editable_model_activation":lambda _: activation, "patch_model_configuration":write,
                                   "require_compute_target_available":lambda *_: self.target()}):
            with self.assertRaisesRegex(self.api["KvCacheConflict"], r"SM 8\.6"):
                self.api["model_lifecycle_action"]("demo","start",{"expectedRevision":"42"})
            with self.assertRaisesRegex(self.api["KvCacheConflict"], r"SM 8\.6"):
                self.api["update_model_activation"]("demo",{"expectedRevision":"42","local":{"kvCacheType":"fp8"}})
            write.assert_not_called()
            self.api["model_lifecycle_action"]("demo","stop",{"expectedRevision":"42"})
            self.assertFalse(write.call_args.args[2]["spec"]["enabled"])
            self.assertEqual(local["kvCacheType"],"fp8")

    def test_create_route_returns_specific_409_before_resource_or_pod_creation(self):
        body = {"name":"demo", "computeTarget":"cpu", "engine":"OLlama", "kvCacheType":"auto",
                "local":{"computeTarget":"nvidia-gpu", "engine":"VLLM", "kvCacheType":"fp8", **self.selected(0)}}
        target = Mock(return_value=self.target())
        builds, writes = Mock(), Mock()
        handler = self.api["Handler"].__new__(self.api["Handler"])
        handler.path, handler.headers = "/api/models/local", {}
        handler.require_access, handler.send_json = Mock(), Mock()
        with patch.dict(self.api, {"app_catalog_json":lambda: {}, "read_body":lambda _: body, "require_compute_target_available":target,
                                   "model_activation_payload":builds, "create_or_patch":writes}):
            handler.do_POST()
        handler.require_access.assert_called_with("operator")
        target.assert_called_once_with("nvidia-gpu","VLLM")
        data, status = handler.send_json.call_args.args
        self.assertEqual((status,data["code"]),(409,"KV_CACHE_INCOMPATIBLE"))
        self.assertIn("SM 8.6. Use Auto.",data["error"])
        builds.assert_not_called()
        writes.assert_not_called()
