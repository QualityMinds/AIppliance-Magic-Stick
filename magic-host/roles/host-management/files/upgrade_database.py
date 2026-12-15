# SPDX-License-Identifier: BUSL-1.1
"""One-shot existing LiteLLM database enrollment; the operator still owns Flux."""
from contextlib import contextmanager
from copy import deepcopy
import hashlib
import json
import os
import re
import shutil
import subprocess
import uuid

import regression_guard as guard
import software_channel as software
from upgrade_manager import GIB, wait
from upgrade_host import sha

NAME = "magicstick-litellm-database-maintenance"
OWNER = "app-litellm"
PG = "litellm-postgresql-0"
JOB = "magicstick-litellm-migrate-v1-112-2"
PREFIX = "appliance.magicstick.dev/litellm-db-"
SYSTEM = "ai-system"
FLUX = "flux-system"
SQL = 'COPY (SELECT id, migration_name, checksum, finished_at, rolled_back_at, applied_steps_count FROM public."_prisma_migrations" ORDER BY id COLLATE "C") TO STDOUT WITH (FORMAT csv)'
STABLE = 'COPY (SELECT migration_name, checksum, applied_steps_count FROM public."_prisma_migrations" WHERE finished_at IS NOT NULL AND rolled_back_at IS NULL ORDER BY migration_name COLLATE "C") TO STDOUT WITH (FORMAT csv)'


def obj(kube, kind, name, ns="ai", optional=False):
    return kube(["get", kind, name, "-n", ns, *(["--ignore-not-found"] if optional else []), "-o", "json"])


def uid(item):
    if item["metadata"].get("deletionTimestamp"):
        raise RuntimeError("Resource is terminating.")
    return item["metadata"]["uid"]


def bundle():
    import yaml
    def load(name):
        return yaml.safe_load((software.BASE / name).read_text())
    policy = json.loads(load("module-catalog.yaml")["data"]["modules.json"])["modules"]["litellm"]["databaseMaintenance"]
    job = load("job.yaml")
    spec = job["spec"]["template"]["spec"]
    for key, image, expected in [("initContainers", "migrationPostgresImage", "migrationCheckCommandSHA256"),
                                 ("containers", "targetImage", "migrationRunCommandSHA256")]:
        container, = spec[key]
        if (container["image"] != policy[image] or
                hashlib.sha256(container["args"][0].encode()).hexdigest() != policy[expected]):
            raise RuntimeError("Unreviewed database migration.")
    if (job["spec"]["suspend"] is not True or job["spec"]["backoffLimit"] != 0
            or spec["containers"][0]["resources"]["limits"] != {"cpu": "1", "memory": "2Gi"}):
        raise RuntimeError("Wrong Job or resources.")
    return policy, job, load("network-policy.yaml")


def live(kube):
    activation, = [a for a in kube(["get", "moduleactivations.appliance.magicstick.dev", "-n", SYSTEM, "-o", "json"])["items"]
                   if a["spec"].get("module", a["metadata"]["name"]) == "litellm" and a["spec"].get("enabled", True)]
    owner = obj(kube, "kustomization", OWNER, FLUX)
    gateway = obj(kube, "deployment", "litellm")
    pvc = obj(kube, "pvc", "data-litellm-postgresql-0")
    if pvc["status"]["phase"] != "Bound":
        raise RuntimeError("Missing bound database volume.")
    return dict(schemaVersion="1", applianceUID=uid(obj(kube, "appliance", "local", SYSTEM)),
                activationUID=uid(activation), ownerUID=uid(owner), initializedDeploymentUID=uid(gateway),
                databasePVCUID=uid(pvc), sourceRevision=owner["status"]["lastAppliedRevision"])


def serving(kube, policy, path, protected, parked=False):
    owner = obj(kube, "kustomization", OWNER, FLUX)
    gateway = obj(kube, "deployment", "litellm")
    if not gateway.get("status") or not owner.get("status"):
        return False
    container, = [c for c in gateway["spec"]["template"]["spec"]["containers"] if c["name"] == "litellm"]
    count = 0 if parked else 1
    return (owner["spec"]["path"].lstrip("./") == path and not owner["spec"].get("suspend")
            and owner["metadata"]["generation"] == owner["status"].get("observedGeneration")
            and any(c["type"] == "Ready" and c["status"] == "True" for c in owner["status"].get("conditions", []))
            and gateway["metadata"]["generation"] == gateway["status"].get("observedGeneration")
            and gateway["spec"]["replicas"] == gateway["status"].get("readyReplicas", 0) == count
            and gateway["status"].get("replicas", 0) == count
            and container["image"] == policy["targetImage" if path == policy["targetPath"] else "baselineImage"]
            and (not protected or [e.get("value") for e in container["env"] if e["name"] == "DISABLE_SCHEMA_UPDATE"] == ["true"])
            and (not parked or not kube(["get", "pods", "-n", "ai", "-l", "app=litellm", "-o", "json"])["items"]))


def execute(pod, container, argv, *, stdin=None, stdout=None, timeout=600):
    args = [guard.K3S, "kubectl", "--kubeconfig=" + str(guard.CONFIG), "exec", "-n", "ai"]
    if stdin is not None:
        args.append("-i")
    result = subprocess.run([*args, pod, "-c", container, "--", *argv],
                            stdin=stdin, stdout=stdout or subprocess.PIPE, stderr=subprocess.DEVNULL,
                            timeout=timeout, check=False)
    if result.returncode:
        raise RuntimeError("Database maintenance command failed.")
    return result.stdout


def pg(pod, *args, **kwargs):
    setup = ('export PGDATABASE="$POSTGRES_DB" PGUSER="$POSTGRES_USER" PGPASSWORD="$POSTGRES_PASSWORD" '
             'PGHOST=127.0.0.1 PGOPTIONS="-c TimeZone=UTC -c DateStyle=ISO,YMD"; exec "$@"')
    if pod != PG:
        setup = 'POSTGRES_PASSWORD=$(cat /auth/pw); ' + setup
    return execute(pod, "postgresql", ["sh", "-ec", setup, "pg", *args], **kwargs)


def query(pod, sql):
    return pg(pod, "psql", "-X", "-qAt", "--no-password", "-v", "ON_ERROR_STOP=1", "-c", sql)


def fingerprint(pod):
    if query(pod, 'SELECT count(*) FILTER (WHERE finished_at IS NOT NULL AND rolled_back_at IS NULL) > 0 AND '
                  'count(*) FILTER (WHERE finished_at IS NULL AND rolled_back_at IS NULL) = 0 '
                  'FROM public."_prisma_migrations"').strip() != b"t":
        raise RuntimeError("Incomplete migration ledger.")
    return dict(databaseSystemId=query(pod, "SELECT system_identifier FROM pg_catalog.pg_control_system()").decode().strip(),
                schema=hashlib.sha256(pg(pod, "pg_dump", "--schema-only", "--no-owner", "--no-acl", "--no-password")).hexdigest(),
                ledger=hashlib.sha256(query(pod, SQL)).hexdigest(), stable=hashlib.sha256(query(pod, STABLE)).hexdigest())


def inspect(current, kube):
    policy, _, _ = bundle()
    if not obj(kube, "deployment", "litellm", optional=True):
        return dict(before="Not installed", after="Optional", state="current", detail="No serving gateway to migrate.")
    if serving(kube, policy, policy["targetPath"], True):
        return dict(before="1.112.2", after="1.112.2", state="current", detail="Protected target is serving.")
    data = live(kube)
    approval = obj(kube, "configmap", NAME, FLUX, True)
    protected = serving(kube, policy, policy["protectedPath"], True)
    if (not protected and not serving(kube, policy, "magic-cluster/apps/ai/litellm/base", False)
            or approval and (not protected or approval["data"].get("stage") not in ("protect", "resume-old-unmodified")
                             or any(approval["data"].get(k) != v for k, v in data.items()))
            or obj(kube, "job", JOB, optional=True) or obj(kube, "job", JOB + "-r2", optional=True)
            or not data["sourceRevision"].endswith(software.git_commit(current["checkout"]))):
        raise RuntimeError("Existing or unknown database operation.")
    data["protected"] = protected
    data["approvalUid"] = uid(approval) if approval else ""
    data["postgresUID"] = uid(obj(kube, "pod", PG))
    data["source"] = fingerprint(PG)
    size = int(query(PG, "SELECT pg_database_size(current_database())"))
    if shutil.disk_usage(software.STATE).free < max(3 * GIB, size * 4):
        raise RuntimeError("Insufficient restore storage.")
    return dict(before="1.101.0", after="1.112.2", state="ready", evidence=data,
                detail="Drain API traffic first. Pause the gateway, verify a local backup and isolated restore, "
                       "then authorize one 2 GiB migration Job. Retain the backup for recovery.")


def change(kube, data, stage, expected):
    old = obj(kube, "configmap", NAME, FLUX, True)
    if (uid(old) if old else "") != expected:
        raise RuntimeError("Approval identity changed.")
    resource = old or {"apiVersion": "v1", "kind": "ConfigMap", "metadata": {"name": NAME, "namespace": FLUX}}
    resource["data"] = {**data, "stage": stage}
    return uid(guard.kube(["replace" if old else "create", "-f", "-", "-o", "json"], resource))


def create(resource):
    return guard.kube(["create", "-f", "-", "-o", "json"], resource)


def bind(job, data):
    values = {"mode": "existing", "appliance-uid": "applianceUID", "activation-uid": "activationUID",
              "owner-uid": "ownerUID", "deployment-uid": "initializedDeploymentUID", "pvc-uid": "databasePVCUID",
              "system-id": "databaseSystemId", "source-schema-sha256": "preMigrationSchemaSHA256",
              "source-ledger-sha256": "preMigrationLedgerSHA256", "backup-sha256": "backupSHA256"}
    target = job["spec"]["template"]["metadata"]["annotations"]
    if set(target) != {PREFIX + k for k in values}:
        raise RuntimeError("Unknown Job binding.")
    for key, name in values.items():
        target[PREFIX + key] = name if key == "mode" else data[name]


def private_pod(job, name):
    """Ephemeral rehearsal, no live secrets or service endpoints. PostgreSQL listens on loopback only."""
    spec = job["spec"]["template"]["spec"]
    migrate = deepcopy(spec["containers"][0])
    checker = deepcopy(spec["initContainers"][0])
    # The credential is generated inside the isolated pod; it never enters the API.
    mount = dict(name="auth", mountPath="/auth")
    migrate.update(command=["python3", "-c", "import time; time.sleep(2100)"], args=[],
                   env=[], volumeMounts=[mount])
    # Keep the source checker in its own reviewed 128 MiB cgroup. Only the restore DB
    # itself gets the larger PostgreSQL budget and the data directory.
    checker.update(command=["/bin/sh", "-ec", "exec sleep 2100"], args=[], env=[],
                   volumeMounts=[dict(mount, readOnly=True), dict(name="proof", mountPath="/proof")])
    db = dict(name="postgresql", image=checker["image"], securityContext={**checker["securityContext"],
              "runAsUser": 999, "runAsGroup": 999, "runAsNonRoot": True},
              command=["/bin/sh", "-ec"], args=[
                  "umask 027; head -c 36 /dev/urandom | base64 > /auth/pw; "
                  "exec docker-entrypoint.sh postgres -c listen_addresses=127.0.0.1"],
              env=[dict(name="POSTGRES_PASSWORD_FILE", value="/auth/pw"), dict(name="POSTGRES_DB", value="copy"),
                   dict(name="POSTGRES_USER", value="copy"), dict(name="PGDATA", value="/copy/db")],
              resources=dict(requests=dict(cpu="100m", memory="128Mi"), limits=dict(cpu="1", memory="1Gi")),
              volumeMounts=[mount, dict(name="copy", mountPath="/copy")])
    return dict(apiVersion="v1", kind="Pod", metadata=dict(namespace="ai", name=name, labels={"rehearsal": name}),
                spec=dict(automountServiceAccountToken=False, enableServiceLinks=False, restartPolicy="Never",
                          activeDeadlineSeconds=2100, securityContext={"fsGroup": 999, **spec["securityContext"]},
                          containers=[db, migrate, checker], volumes=[dict(name="copy", emptyDir={}),
                          dict(name="auth", emptyDir={"medium": "Memory"}),
                          dict(name="proof", emptyDir={"medium": "Memory", "sizeLimit": "32Mi"})]))


def remove(kube, kind, name, identity):
    # All temporary names are unique. Never delete a replacement with a different UID.
    if uid(obj(kube, kind, name)) != identity:
        raise RuntimeError("Temporary resource was replaced.")
    command = [guard.K3S, "kubectl", "--kubeconfig=" + str(guard.CONFIG), "delete", "--raw",
               ("/api/v1/" if kind == "pod" else "/apis/networking.k8s.io/v1/") + "namespaces/ai/" +
               ("pods/" if kind == "pod" else "networkpolicies/") + name, "-f", "-"]
    subprocess.run(command, input=json.dumps({"apiVersion": "v1", "kind": "DeleteOptions",
                   "preconditions": {"uid": identity}}).encode(), check=True, capture_output=True, timeout=60)
    wait(lambda: not obj(kube, kind, name, optional=True), 120, "Wait for rehearsal cleanup.")


@contextmanager
def isolated(kube, job):
    name = "litellm-restore-" + uuid.uuid4().hex[:16]
    policy = dict(apiVersion="networking.k8s.io/v1", kind="NetworkPolicy", metadata=dict(name=name, namespace="ai"),
                  spec=dict(podSelector=dict(matchLabels={"rehearsal": name}), policyTypes=["Ingress", "Egress"]))
    network_uid = uid(create(policy))
    try:
        pod_uid = uid(create(private_pod(job, name)))
        try:
            def ready():
                pod = obj(kube, "pod", name)
                if uid(pod) != pod_uid or pod["status"]["phase"] in ("Succeeded", "Failed"):
                    raise RuntimeError("Rehearsal pod failed.")
                if pod["status"]["phase"] != "Running":
                    return False
                try:
                    pg(name, "pg_isready", "-q")
                    return True
                except RuntimeError:
                    return False
            wait(ready, 600, "Restore did not start.")
            yield name
        finally:
            remove(kube, "pod", name, pod_uid)
    finally:
        if not obj(kube, "pod", name, optional=True):
            remove(kube, "networkpolicy", name, network_uid)


def check_fence(kube, policy, probe=None):
    if not serving(kube, policy, policy["quiesceOldPath"], True, parked=True):
        raise RuntimeError("The gateway is not parked.")
    postgres = obj(kube, "pod", PG)
    labels = postgres["metadata"]["labels"]
    fence = "magicstick-litellm-postgres-fence"
    rules = kube(["get", "networkpolicies", "-n", "ai", "-o", "json"])["items"]
    expected = {"podSelector": {"matchLabels": {"app": "litellm-postgresql"}}, "policyTypes": ["Ingress"],
                "ingress": [{"from": [{"podSelector": {"matchLabels": {
                    "app.kubernetes.io/name": "magicstick-litellm-migrator", "batch.kubernetes.io/job-name": JOB}}}],
                    "ports": [{"port": 5432, "protocol": "TCP"}]}]}
    owned, = [r for r in rules if r["metadata"]["name"] == fence]
    if (owned["spec"] != expected or owned["metadata"]["labels"].get("kustomize.toolkit.fluxcd.io/name") != OWNER
            or owned["metadata"]["labels"].get("kustomize.toolkit.fluxcd.io/namespace") != FLUX
            or owned["metadata"].get("deletionTimestamp")):
        raise RuntimeError("PostgreSQL ingress is not fenced.")
    for rule in rules:
        selector = rule["spec"]["podSelector"].get("matchLabels", {})
        matches = lambda values: all(values.get(k) == v for k, v in selector.items())
        if (rule["metadata"]["name"] != fence and rule["spec"].get("ingress") and matches(labels)
                or probe and (rule["spec"].get("egress") or rule["spec"].get("ingress")) and matches({"rehearsal": probe})):
            raise RuntimeError("Another network policy can permit database traffic.")
    for svc in kube(["get", "services", "-n", "ai", "-o", "json"])["items"]:
        selector = svc["spec"].get("selector")
        if selector and all(labels.get(k) == v for k, v in selector.items()):
            if (svc["metadata"]["name"] != "litellm-postgresql" or svc["spec"]["type"] != "ClusterIP"
                    or svc["spec"].get("externalIPs")):
                raise RuntimeError("Unexpected database exposure.")
    if query(PG, "SELECT count(*) FROM pg_catalog.pg_stat_activity WHERE datname=current_database() "
                 "AND backend_type='client backend' AND pid <> pg_backend_pid()").strip() != b"0":
        raise RuntimeError("Database clients have not drained.")
    if probe:
        address = postgres["status"]["podIP"]
        execute(probe, "migrate", ["python3", "-c",
                "import errno,socket,sys; s=socket.socket(); s.settimeout(4)\n"
                "try: status=s.connect_ex((sys.argv[1],5432))\n"
                "except TimeoutError: status=errno.ETIMEDOUT\n"
                "if status not in (errno.ETIMEDOUT,errno.EAGAIN,errno.EHOSTUNREACH): raise SystemExit(1)", address])


def rehearse(kube, policy, job, archive, source, data):
    with isolated(kube, job) as name:
        check_fence(kube, policy, name)
        with archive.open("rb") as stream:
            pg(name, "pg_restore", "--exit-on-error", "--no-owner", "--no-acl", "-d", "copy", stdin=stream)
        restored = fingerprint(name)
        if (restored["databaseSystemId"] == source["databaseSystemId"]
                or any(restored[k] != source[k] for k in ("schema", "ledger", "stable"))):
            raise RuntimeError("Backup did not restore the source schema and ledger.")
        trial = deepcopy(job)
        bind(trial, {**data, "databaseSystemId": restored["databaseSystemId"]})
        template = trial["spec"]["template"]
        checker = template["spec"]["initContainers"][0]
        env = [entry["name"] + "=" + template["metadata"]["annotations"][
               entry["valueFrom"]["fieldRef"]["fieldPath"].split("'")[1]]
               for entry in checker["env"] if "fieldRef" in entry.get("valueFrom", {})]
        execute(name, "check-source", ["/bin/sh", "-ec",
                'limit=$(cat /sys/fs/cgroup/memory.max 2>/dev/null || cat /sys/fs/cgroup/memory/memory.limit_in_bytes); '
                '[ "$limit" = 134217728 ]; export PGHOST=127.0.0.1 PGPORT=5432 PGUSER=copy PGDATABASE=copy '
                'PGPASSWORD="$(cat /auth/pw)" PGCONNECT_TIMEOUT=5; exec "$@"', "check",
                "env", *env, *checker["command"], *checker["args"]])
        script = template["spec"]["containers"][0]["args"][0]
        execute(name, "migrate", ["python3", "-c",
                "import os,pathlib\n"
                "limits=[pathlib.Path(p) for p in ['/sys/fs/cgroup/memory.max','/sys/fs/cgroup/memory/memory.limit_in_bytes']]\n"
                "if not any(p.exists() and p.read_text().strip()=='2147483648' for p in limits): raise SystemExit(1)\n"
                "os.environ.update(PGHOST='127.0.0.1',PGPORT='5432',PGUSER='copy',PGDATABASE='copy',"
                "PGPASSWORD=pathlib.Path('/auth/pw').read_text().strip())\n" + script], timeout=1800)
        result = fingerprint(name)
        if result["schema"] == source["schema"] or result["stable"] == source["stable"]:
            raise RuntimeError("No verifiable schema and migration ledger change.")
        return result


def check_migration_policy(admitted, network):
    # The API omits empty ingress lists. Never normalize away a nonempty rule or
    # an absent policy type: defaulting to ingress-only would leave egress open.
    spec = admitted["spec"]
    if {"ingress": [], **spec} != network["spec"] or admitted["metadata"].get("deletionTimestamp"):
        raise RuntimeError("Migration policy differs.")


def authorize(kube, job, network, policy, data, backup):
    bind(job, data)
    if obj(kube, "networkpolicy", JOB, optional=True):
        raise RuntimeError("Unexpected migration policy.")
    created_policy = create(network)
    check_migration_policy(created_policy, network)
    suspended = create(job)
    template = suspended["spec"]["template"]
    spec = template["spec"]
    expected = job["spec"]["template"]["spec"]
    if (suspended["spec"]["suspend"] is not True or spec.get("automountServiceAccountToken") is not False
            or spec.get("hostNetwork") or spec["restartPolicy"] != "Never" or suspended["spec"]["backoffLimit"] != 0
            or any(template["metadata"]["annotations"].get(k) != v for k, v in job["spec"]["template"]["metadata"]["annotations"].items())
            or any(len(spec[key]) != 1 or any(spec[key][0][k] != expected[key][0][k]
                                                for k in ("name", "image", "command", "args", "resources"))
                   for key in ("initContainers", "containers"))):
        raise RuntimeError("The admitted Job differs from the reviewed template.")
    data["migrationJobUID"] = uid(suspended)
    software.write_json(backup / "approved-job.json", data)
    guard.assert_idle(kube)
    check_fence(kube, policy)
    enforced = obj(kube, "networkpolicy", JOB)
    check_migration_policy(enforced, network)
    if uid(enforced) != uid(created_policy):
        raise RuntimeError("The reviewed migration policy was replaced.")
    if (any(data[k] != v for k, v in live(kube).items()) or sha(backup / "postgres.dump") != data["backupSHA256"]):
        raise RuntimeError("Live migration identity changed.")
    fresh = obj(kube, "job", JOB)
    if uid(fresh) != uid(suspended) or fresh["spec"] != suspended["spec"]:
        raise RuntimeError("The suspended Job changed during approval.")
    suspended = fresh
    patch = [{"op": "test", "path": "/metadata/uid", "value": uid(suspended)},
             {"op": "test", "path": "/metadata/resourceVersion", "value": suspended["metadata"]["resourceVersion"]},
             {"op": "test", "path": "/spec/suspend", "value": True},
             {"op": "replace", "path": "/spec/suspend", "value": False}]
    kube(["patch", "job", JOB, "-n", "ai", "--type=json", "-p", json.dumps(patch), "-o", "json"])
    def finished():
        current = obj(kube, "job", JOB)
        status = current.get("status", {})
        if uid(current) != uid(suspended) or status.get("failed"):
            raise RuntimeError("Migration failed. Do not retry.")
        return (status.get("succeeded") == 1 and not status.get("active")
                and any(c["type"] == "Complete" and c["status"] == "True" for c in status.get("conditions", [])))
    wait(finished, 1900, "Migration did not complete.")
    pod, = kube(["get", "pods", "-n", "ai", "-l", "batch.kubernetes.io/controller-uid=" + uid(suspended), "-o", "json"])["items"]
    if pod["spec"]["containers"][0]["resources"]["limits"]["memory"] != "2Gi":
        raise RuntimeError("The actual migration used a different memory limit.")


def migrate(kube, host, backup, evidence):
    policy, job, network = bundle()
    data = live(kube)
    source = evidence["source"]
    if (any(evidence[k] != v for k, v in data.items()) or not data["sourceRevision"].endswith(host["commit"])
            or fingerprint(PG) != source or evidence["postgresUID"] != uid(obj(kube, "pod", PG))):
        raise RuntimeError("Database identity changed.")
    approval = evidence["approvalUid"]
    if not evidence["protected"]:
        approval = change(kube, data, "protect", approval)
        wait(lambda: serving(kube, policy, policy["protectedPath"], True), 600, "Old gateway not protected.")
    data.update(databaseSystemId=source["databaseSystemId"], preMigrationSchemaSHA256=source["schema"],
                preMigrationLedgerSHA256=source["ledger"])
    software.write_json(backup / "checkpoint.json", data)
    approval = change(kube, data, "park-old", approval)
    wait(lambda: serving(kube, policy, policy["quiesceOldPath"], True, parked=True), 600, "Old gateway not parked.")
    archive = backup / "postgres.dump"
    try:
        check_fence(kube, policy)
        with archive.open("xb") as stream:
            os.fchmod(stream.fileno(), 0o600)
            pg(PG, "pg_dump", "--format=custom", "--no-owner", "--no-acl", "--no-password", stdout=stream)
            stream.flush()
            os.fsync(stream.fileno())
        data["backupSHA256"] = sha(archive)
        trial = rehearse(kube, policy, job, archive, source, data)
        software.write_json(backup / "trial.json", trial)
    except Exception:
        if fingerprint(PG) == source and not obj(kube, "job", JOB, optional=True):
            change(kube, {**data, "verifiedSchemaSHA256": source["schema"], "verifiedLedgerSHA256": source["ledger"]},
                   "resume-old-unmodified", approval)
        raise
    authorize(kube, job, network, policy, data, backup)
    result = fingerprint(PG)
    if (result["databaseSystemId"] != source["databaseSystemId"] or result["ledger"] == source["ledger"]
            or result["schema"] != trial["schema"] or result["stable"] != trial["stable"]):
        raise RuntimeError("Live database differs from rehearsal.")
    data.update(verifiedSchemaSHA256=result["schema"], verifiedLedgerSHA256=result["ledger"])
    software.write_json(backup / "after.json", data)
    change(kube, data, "serve-target", approval)
    wait(lambda: serving(kube, policy, policy["targetPath"], True), 720, "Protected target did not start.")


# No key leaves the serving container. Do not send a probe to an external alias.
SMOKE = """
import json, os, sys, urllib.request as http, urllib.error as errors
base = "http://127.0.0.1:4000"
def request(path, data=None, authorized=True):
    headers = {"Content-Type": "application/json"}
    if authorized:
        headers["Authorization"] = "Bearer " + os.environ["LITELLM_MASTER_KEY"]
    return http.urlopen(http.Request(base + path, data=json.dumps(data).encode() if data else None, headers=headers), timeout=120)

request("/health/liveliness", authorized=False).close()
try:
    request("/v1/models", authorized=False)
except errors.HTTPError as error:
    if error.code not in (401, 403): raise
else:
    raise RuntimeError("Unauthenticated model access")
models = json.load(request("/v1/models"))["data"]
if sys.argv[1]:
    name = sys.argv[1]
    if not any(item["id"] == name for item in models): raise RuntimeError("Missing local model")
    payload = {"model": name, "messages": [{"role": "user", "content": "Reply OK."}], "max_tokens": 64}
    choices = json.load(request("/v1/chat/completions", payload))["choices"]
    if not choices[0]["message"].get("content"): raise RuntimeError("Empty response")
    lines = request("/v1/chat/completions", dict(payload, stream=True))
    content = done = False
    for line in lines:
        if line.strip() == b"data: [DONE]":
            done = True
            break
        if line.startswith(b"data: "):
            content |= any(bool(c.get("delta", {}).get("content")) for c in json.loads(line[6:])["choices"])
    if not (content and done): raise RuntimeError("Incomplete stream")
"""


def verify(kube, backup, evidence, recovery):
    policy, _, _ = bundle()
    if any(evidence[k] != v for k, v in live(kube).items()):
        raise RuntimeError("Review replaced database resources.")
    current = fingerprint(PG)
    if recovery and current == evidence["source"] and (
            serving(kube, policy, policy["protectedPath"], True)
            or not evidence["protected"] and serving(kube, policy, "magic-cluster/apps/ai/litellm/base", False)):
        return False
    data = software.read_json(backup / "after.json")
    if (not data or not serving(kube, policy, policy["targetPath"], True)
            or current["databaseSystemId"] != data["databaseSystemId"] or current["schema"] != data["verifiedSchemaSHA256"]
            or current["ledger"] != data["verifiedLedgerSHA256"] or sha(backup / "postgres.dump") != data["backupSHA256"]):
        raise RuntimeError("Review verified backup and database state.")
    candidates = kube(["get", "modelactivations.appliance.magicstick.dev", "-n", SYSTEM, "-o", "json"])["items"]
    alias = next((item["metadata"]["name"] for item in candidates if item["spec"]["type"] == "local"
                  and item["status"].get("phase") == "Ready" and item["spec"]["local"].get("modelType", "chat") == "chat"
                  and item["status"].get("modelRef") == "kubeai/" + item["metadata"]["name"]), "")
    gateway, = kube(["get", "pods", "-n", "ai", "-l", "app=litellm", "-o", "json"])["items"]
    execute(gateway["metadata"]["name"], "litellm", ["python3", "-c", SMOKE, alias])
    software.write_json(backup / "smoke.json", {"chatAndStream": bool(alias)})
    return True
