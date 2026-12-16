# Native KubeAI speech candidate

The patches target kubeai-project/kubeai v0.23.5, commit
`1bf6fa55e88d19c8a3de62d39ae9b694c0c29d84`. In a clean, disposable checkout
of that exact revision set `SPEECH_DIR` to this directory and run:

```sh
git apply --check "$SPEECH_DIR"/kubeai-v0.23.5-{audio,internal}.patch
git apply "$SPEECH_DIR"/kubeai-v0.23.5-{audio,internal}.patch
go test -mod=readonly ./internal/apiutils ./internal/openaiserver ./internal/modelproxy ./internal/modelcontroller
python3 "$SPEECH_DIR/verify_role.py"
```

Upstream `TestOllamaStartupProbeExec` executes the generated startup command
with a recording CLI, including pull, alias, preload and failure propagation.
The speech patch leaves that command untouched.

The internal proxy uses Pod IPs. The separate internal-mode patch skips
watching and deleting Services in that mode. The HelmRelease removes the
upstream Service rule after checking its identity. The build verifies the
post-rendered Role against the published chart using Helm, kubectl and PyYAML.
Do not enable external proxy mode with this restricted Role.

The HTTP tests exercise the real request parser and proxy with a controlled
backend. They check the multipart model field for Ollama vs FasterWhisper,
and the speech JSON and binary response before completion. The catalog
requires `OPTIONS /openai/v1/audio/{transcriptions,speech}` to return 204 and
`KubeAI-Audio-Contract: model-preserved-v1` for the respective operation.
Do not enable a gateway by injecting the header. If upstream adopts another
contract, requalify the endpoints before updating discovery.

## Feature-branch build and rollback

Dispatch **Build MagicStick dashboard clients** on a feature branch with
`kubeai_speech=true` and tests enabled. The job checks out that exact
upstream commit, applies both patches and builds the regular manager for
Linux AMD64 and ARM64. It publishes a source-specific
`kubeai-speech-sha-<commit>` tag, not a moving alias. Pin the verified index
digest in the KubeAI HelmRelease alongside the three dashboard image pins.
The chart and installed CRDs remain upstream v0.23.5. Managed Ollama models
retain their original features; speech availability comes from the operator
observations and gateway contract, not a new Kubernetes enum.

For a full rollback select the previous software revision. Do not remove
only the manager image override: the stock manager needs additional Service
permissions. For a gateway withdrawal test use an isolated stock deployment.
After reconciliation the stock gateway lacks the contract, so the catalog
must withdraw both audio endpoints without removing the chat alias.

## Opt-in appliance test, separate from installation

In the patched disposable checkout only, place `allocated_test.go` beside
`internal/openaiserver/handler.go` as an additional test file. Build a test
binary with `CGO_ENABLED=0 GOOS=linux GOARCH=amd64 go test -mod=readonly -c
-o speech.test ./internal/openaiserver` (use arm64 for that target).
The adapter replaces **only allocation** with one already verified ready
model Pod. There is no Kubernetes client. It cannot test scheduling or the
production Service, and must never be published in a container.

Use a non-root disposable Pod, no service-account token, no incoming
traffic, and egress restricted to the verified model Pod and port 8000.
Check its owner UID, alias digest, generation and readiness before and
after the run. Do not use any existing LiteLLM database, service key,
workload settings or recorded speech.

1. Start `speech.test -test.run=^TestAllocatedAudio$ -test.timeout=12m`
   with `TEST_MODEL` and `TEST_MODEL_IP` set to the allocation. It binds
   to loopback port 18080. Stop it during cleanup.
2. Run the operator's metadata discovery against that allocation. Use
   a test snapshot of the activation, a new empty LiteLLM database on
   loopback and the normal LiteLLM callback. Point the test catalog to
   `http://127.0.0.1:18080/openai/v1`. Reconcile twice; verify one chat
   deployment, one ID and all supported endpoints.
3. Issue a disposable key with all three operation grants mapped to one ID
   and a chat-only control key for that same ID. Use the Pipecat image and `verify_voice.py` with local
   LiteLLM on port 4000, the application directory on the Python import
   path and the instance settings in `SETTINGS`. Supply the two keys
   through temporary secret references `LITELLM_API_KEY` and
   `TEST_CHAT_ONLY_KEY`. This is a German synthetic conversation fixture,
   not a generic model score. Never print keys or save speech.
4. Withdraw the speech observation from the snapshot. Verify both audio
   endpoints are unavailable, the chat response still succeeds and the original
   model Pod UID remains ready. Remove test keys, Pod, policy and secret by UID.

Before production promotion, require a reviewed gateway release including
compatible CRDs and multi-architecture images. Recheck through the real
Service, normal operator reconciliation and an authenticated browser session,
including disconnect/reconnect, instance removal and rollback. A successful
isolated trial is not that acceptance.
