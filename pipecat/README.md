# Pipecat service

Build from the repository root. The editor and client are compiled during the build.
The running container needs only the local services and receives its settings
and LiteLLM key from the instance chart.

```sh
docker build -f pipecat/Dockerfile --target verify .
```

The verify target runs the server tests with mocked HTTP responses, a real
Pipecat pipeline and the compiled assets. The main workflow runs those tests
on the exact AMD64 and ARM64 images before publishing the two-platform index.
The normal [image promotion](../docs/development/image-promotion.md) pins
that digest alongside any dashboard, API, console and runner updates for the
same source. Pipecat uses a separate tag prefix in the already public
Magic Stick dashboard image package. A bare source merge is not a rollout.

The pinned Flows Editor uses the source patch under `editor/`. The graphical
editor is served by the Pipecat instance; the parent dashboard handles the
authenticated flow-only save. The AMD64 PR build extracts the static files
from the tested image to run the desktop/mobile editor tests alongside the
dashboard. For a development branch the Pipecat workflow can also be started
manually to publish both tested platforms; it does not change any pins.

The browser must use the operator's SSO route with TLS. The WebSocket checks
the Origin against Host and relies on the same gateway authorization as the
page. Keep the ingress policy in place. Local STT and TTS services must be in
the ai namespace and accept a placeholder bearer token. See the
[administrator guide](../docs/user-guide/dashboard.md#local-voice-assistants).
