# Pipecat service

Build from this directory. The editor and client are compiled during the build.
The running container needs only the local services and receives its settings
and LiteLLM key from the instance chart.

```sh
docker build --target verify .
docker build -t ghcr.io/qualityminds/aippliance-magic-stick/pipecat:0.1.0 .
```

The verify target runs the server tests with mocked HTTP responses, a real
Pipecat pipeline and the compiled assets. The release tag in the chart is a
build target pending publication and digest promotion. Promote the dashboard
and API images together with the service. In particular, YAML validation
requires the updated API dependencies.

The browser must use the operator's SSO route with TLS. The WebSocket checks
the Origin against Host and relies on the same gateway authorization as the
page. Keep the ingress policy in place. Local STT and TTS services must be in
the ai namespace and accept a placeholder bearer token. See the
[administrator guide](../docs/user-guide/dashboard.md#local-voice-assistants).
