// Test-only adapter for an already allocated model. There is deliberately no
// Kubernetes client, scaling, write access or public listener in this process.
package openaiserver

import (
	"context"
	"net"
	"net/http"
	"os"
	"testing"
	"time"

	v1 "github.com/kubeai-project/kubeai/api/k8s/v1"
	"github.com/kubeai-project/kubeai/internal/apiutils"
	"github.com/kubeai-project/kubeai/internal/metrics/metricstest"
	"github.com/kubeai-project/kubeai/internal/modelproxy"
)

type allocated struct{ name, address string }

func (b allocated) LookupModel(_ context.Context, model, adapter string, _ []string) (*v1.Model, error) {
	if model != b.name || adapter != "" {
		return nil, nil
	}
	m := &v1.Model{}
	m.Spec.Engine = v1.OLlamaEngine
	return m, nil
}
func (allocated) ScaleAtLeastOneReplica(context.Context, string) error { return nil }
func (b allocated) AwaitBestAddress(context.Context, *apiutils.Request) (string, func(), error) {
	return b.address, func() {}, nil
}

func TestAllocatedAudio(t *testing.T) {
	name, host := os.Getenv("TEST_MODEL"), net.ParseIP(os.Getenv("TEST_MODEL_IP"))
	if name == "" || host == nil || !host.IsPrivate() {
		t.Skip("requires allocated test model")
	}
	metricstest.Init(t)
	b := allocated{name, net.JoinHostPort(host.String(), "8000")}
	gateway := NewHandler(nil, modelproxy.NewHandler(b, b, 0, nil))
	server := &http.Server{Addr: "127.0.0.1:18080", Handler: gateway, ReadHeaderTimeout: 5 * time.Second}
	t.Fatal(server.ListenAndServe())
}
