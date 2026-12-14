# Same static nonroot runtime as KubeAI v0.23.2. The context contains only
# CI-built Linux managers and notices, never test code or a source checkout.
FROM gcr.io/distroless/static:nonroot@sha256:8ce6dd87e9823c5b48dcfb2c8604714ccb351ce59607327bcc4957448da279b5
ARG TARGETARCH
WORKDIR /app
COPY --chmod=0555 ${TARGETARCH}/manager /app/manager
COPY notices/ /usr/share/licenses/kubeai/
USER 65532:65532
ENTRYPOINT ["/app/manager"]
