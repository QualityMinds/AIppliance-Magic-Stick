# SPDX-License-Identifier: BUSL-1.1
"""Promote one tested dashboard build on its own channel, without force-pushes."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "magic-host/roles/host-management/files"))
sys.path.insert(0, str(ROOT / "magic-host/roles/k3s/files"))
import control_plane_release
import license_audit
import promote_regression_image as regression_promotion
from software_channel import image_source_path

REPOSITORY = "QualityMinds/AIppliance-Magic-Stick"
IMAGE = "ghcr.io/qualityminds/magicstick-dashboard"
REGISTRY = "https://ghcr.io/v2/qualityminds/magicstick-dashboard"
CHECKS = ("public-release-checks.yml", "dashboard-browser-smoke.yml")
FILES = {
    "web": ("magic-cluster/apps/dashboard/deployment.yaml", "image", "sha-"),
    "api": ("magic-cluster/apps/dashboard/api-deployment.yaml", "image", "api-sha-"),
    "cli": ("magic-host/roles/dashboard-console/defaults/main.yml", "dashboard_console_image", "cli-sha-"),
}
INVENTORY = "licenses/dependency-inventory.json"
NETWORK_MARKER = control_plane_release.MARKER.as_posix()
ALLOWED = {item[0] for item in FILES.values()} | {INVENTORY}
ALLOWED_WITH_NETWORK = ALLOWED | {NETWORK_MARKER}
AUTOMATION = {"tools/promote_dashboard_images.py", "tests/test_dashboard_image_promotion.py",
              "tools/promote_regression_image.py", ".github/workflows/regression-runner.yml",
              ".github/workflows/build-dashboard-image.yml", ".github/workflows/dashboard-browser-smoke.yml",
              ".github/workflows/public-release-checks.yml"}
AUTOMATION |= {"tools/trunk_promotion.py", "tools/promote_pipecat_image.py", "tools/product_release.py", "tests/test_trunk_promotion.py",
               ".github/workflows/promote-images-pr.yml", ".github/workflows/product-release.yml"}
LIMIT = 4 * 1024 * 1024
TITLES = {"web": "MagicStick React dashboard", "api": "MagicStick dashboard API",
          "cli": "MagicStick CLI and TUI runtime"}


class PromotionError(ValueError):
    pass


class Superseded(PromotionError):
    """A newer runtime build owns promotion; nothing has been changed."""


class GitError(PromotionError):
    def __init__(self, operation, returncode):
        self.operation, self.returncode = operation, returncode
        super().__init__("Git " + operation + " failed; no force-push or automatic conflict overwrite is allowed.")


class ChannelMoved(PromotionError):
    """Only a confirmed fast-forward channel advance permits another attempt."""


def validate(branch, source, digests):
    if not isinstance(branch, str) or branch not in {"main", "develop"} or \
            not isinstance(source, str) or not re.fullmatch(r"[a-f0-9]{40}", source):
        raise PromotionError("Only a full source commit on main or develop may be promoted.")
    if not isinstance(digests, dict) or set(digests) != set(FILES) or any(not isinstance(value, str) or
                                         not re.fullmatch(r"sha256:[a-f0-9]{64}", value)
                                         for value in digests.values()):
        raise PromotionError("All three published SHA-256 image-index digests are required.")


def git(root, *args):
    result = subprocess.run(["git", *args], cwd=root, text=True, capture_output=True, timeout=180)
    if result.returncode:
        # Do not print credential-bearing remotes, Git headers or command stderr.
        raise GitError(args[0], result.returncode)
    return result.stdout.strip()


def is_ancestor(root, ancestor, descendant):
    try:
        git(root, "merge-base", "--is-ancestor", ancestor, descendant)
        return True
    except GitError as error:
        if error.returncode == 1:
            return False
        raise


def channel_head(root, branch):
    git(root, "fetch", "--no-tags", "origin", "refs/heads/" + branch + ":refs/remotes/origin/" + branch)
    return git(root, "rev-parse", "refs/remotes/origin/" + branch)


def github(path):
    result = subprocess.run(["gh", "api", "--method", "GET", path], text=True,
                            capture_output=True, timeout=40)
    if result.returncode or len(result.stdout.encode()) > LIMIT:
        raise PromotionError("Required GitHub CI status could not be read.")
    try:
        return json.loads(result.stdout)
    except ValueError:
        raise PromotionError("GitHub returned invalid CI status.") from None


def check_state(payload, branch, source, missing="pending"):
    runs = payload.get("workflow_runs") if isinstance(payload, dict) else None
    if not isinstance(runs, list):
        raise PromotionError("GitHub returned an invalid workflow-run list.")
    if any(not isinstance(run, dict) or not isinstance(run.get("head_repository"), dict) for run in runs):
        raise PromotionError("GitHub returned invalid workflow-run metadata.")
    matches = [run for run in runs if run.get("head_sha") == source and run.get("head_branch") == branch
               and run.get("event") == "push" and
               run["head_repository"].get("full_name") == REPOSITORY]
    if not matches:
        return missing
    if any(type(run.get("id")) is not int or run["id"] <= 0 or
           type(run.get("run_attempt", 1)) is not int or run.get("run_attempt", 1) <= 0 for run in matches):
        raise PromotionError("GitHub returned an invalid workflow-run identity.")
    run = max(matches, key=lambda item: (item["id"], item.get("run_attempt", 1)))
    if run.get("status") != "completed":
        return "pending"
    if run.get("conclusion") != "success":
        raise PromotionError("Required CI is not successful (" + str(run.get("conclusion")) + ").")
    return "success"


def wait_for_checks(branch, source, checks=CHECKS, fetch=github, clock=time.monotonic, sleep=time.sleep,
                    timeout=1200):
    deadline = clock() + timeout
    pending = set(checks)
    last_report = float("-inf")
    while pending:
        states = {}
        for workflow in sorted(pending):
            query = urllib.parse.urlencode({"head_sha": source, "branch": branch, "event": "push", "per_page": 100})
            payload = fetch(f"repos/{REPOSITORY}/actions/workflows/{workflow}/runs?{query}")
            states[workflow] = check_state(payload, branch, source, missing="absent")
            if states[workflow] == "success":
                pending.remove(workflow)
        if not pending:
            return
        if clock() - last_report >= 60:
            print("Waiting for CI on " + branch + " at " + source[:12] + ": " +
                  ", ".join(workflow + "=" + states[workflow] for workflow in sorted(pending)) +
                  " (" + str(max(0, int(deadline - clock()))) + "s remaining).", file=sys.stderr)
            last_report = clock()
        if clock() >= deadline:
            raise PromotionError("Required CI did not complete successfully within the 20-minute promotion deadline.")
        sleep(min(15, max(0, deadline - clock())))


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def registry_fetch(url, headers=None):
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme != "https" or parsed.netloc != "ghcr.io" or parsed.username or parsed.password or parsed.fragment:
        raise PromotionError("Only the approved HTTPS registry may be inspected.")
    try:
        request = urllib.request.Request(url, headers=headers or {})
        opener = urllib.request.build_opener(NoRedirect)
        try:
            response = opener.open(request, timeout=30)
        except urllib.error.HTTPError as error:
            # GHCR serves hash-addressed configuration blobs through its CDN.
            # Permit just this one HTTPS hop, never copy Authorization, never
            # accept arbitrary redirects or log the signed CDN query string.
            location = error.headers.get("Location", "")
            target = urllib.parse.urlsplit(location)
            if error.code != 307 or not re.fullmatch(
                    r"/v2/qualityminds/magicstick-dashboard/blobs/sha256:[a-f0-9]{64}", parsed.path) or \
                    target.scheme != "https" or target.netloc != "pkg-containers.githubusercontent.com" or \
                    target.username or target.password or target.fragment:
                raise PromotionError("Registry returned an unapproved metadata redirect.") from None
            response = opener.open(urllib.request.Request(location), timeout=30)
        with response:
            body = response.read(LIMIT + 1)
    except (OSError, urllib.error.HTTPError):
        raise PromotionError("Published dashboard image metadata could not be read.") from None
    if len(body) > LIMIT:
        raise PromotionError("Registry metadata exceeds the inspection limit.")
    return body


def verified_json(raw, digest):
    if "sha256:" + hashlib.sha256(raw).hexdigest() != digest:
        raise PromotionError("Registry metadata does not match its immutable digest.")
    try:
        value = json.loads(raw)
    except ValueError:
        raise PromotionError("Registry returned invalid image metadata.") from None
    if not isinstance(value, dict):
        raise PromotionError("Registry image metadata must be an object.")
    return value


def verify_images(source, digests, fetch=registry_fetch):
    verify_image_indexes(source, {component: (digests[component], TITLES[component])
                                  for component in FILES}, fetch=fetch)


def verify_image_indexes(source, images, fetch=registry_fetch):
    """Verify named, native two-platform images in the public dashboard package."""
    auth = "https://ghcr.io/token?" + urllib.parse.urlencode({
        "service": "ghcr.io", "scope": "repository:qualityminds/magicstick-dashboard:pull"})
    try:
        authorization = json.loads(fetch(auth))
    except ValueError:
        raise PromotionError("Registry did not return valid public pull authorization.") from None
    token = authorization.get("token") if isinstance(authorization, dict) else None
    if not isinstance(token, str) or not token or "\n" in token or "\r" in token:
        raise PromotionError("Registry did not grant public pull authorization.")
    headers = {"Authorization": "Bearer " + token,
               "Accept": "application/vnd.oci.image.index.v1+json, application/vnd.oci.image.manifest.v1+json, "
                         "application/vnd.docker.distribution.manifest.list.v2+json, "
                         "application/vnd.docker.distribution.manifest.v2+json"}
    for component, (index_digest, title) in images.items():
        index = verified_json(fetch(REGISTRY + "/manifests/" + index_digest, headers), index_digest)
        entries = index.get("manifests") if isinstance(index, dict) else None
        if index.get("schemaVersion") != 2 or not isinstance(entries, list) or any(
                not isinstance(entry, dict) or not isinstance(entry.get("platform"), dict) for entry in entries):
            raise PromotionError(component + " requires a multi-architecture image index.")
        for architecture in ("amd64", "arm64"):
            selected = [entry for entry in entries if entry.get("platform", {}).get("os") == "linux" and
                        entry.get("platform", {}).get("architecture") == architecture]
            if len(selected) != 1:
                raise PromotionError(component + " requires exactly one Linux/" + architecture + " manifest.")
            digest = selected[0].get("digest", "")
            if not isinstance(digest, str) or not re.fullmatch(r"sha256:[a-f0-9]{64}", digest):
                raise PromotionError("Platform manifest is not SHA-256 pinned.")
            manifest = verified_json(fetch(REGISTRY + "/manifests/" + digest, headers), digest)
            descriptor = manifest.get("config")
            config_digest = descriptor.get("digest") if isinstance(descriptor, dict) else None
            if manifest.get("schemaVersion") != 2 or not isinstance(config_digest, str) or \
                    not re.fullmatch(r"sha256:[a-f0-9]{64}", config_digest):
                raise PromotionError("Platform image configuration is not SHA-256 pinned.")
            config = verified_json(fetch(REGISTRY + "/blobs/" + config_digest, headers), config_digest)
            runtime = config.get("config")
            labels = runtime.get("Labels") if isinstance(runtime, dict) else None
            if not isinstance(labels, dict) or config.get("os") != "linux" or config.get("architecture") != architecture or \
                    labels.get("org.opencontainers.image.revision") != source or \
                    labels.get("org.opencontainers.image.title") != title or \
                    labels.get("org.opencontainers.image.source") != "https://github.com/" + REPOSITORY:
                raise PromotionError(component + " platform/source provenance does not match the tested build.")


def read_pins(root):
    pins = {}
    for component, (path, key, prefix) in FILES.items():
        matches = re.findall(r"^\s*" + key + r":\s*([^\s#]+)", (root / path).read_text(), re.M)
        pattern = re.escape(IMAGE + ":" + prefix) + r"([a-f0-9]{40})@(sha256:[a-f0-9]{64})"
        if len(matches) != 1 or not re.fullmatch(pattern, matches[0]):
            raise PromotionError("Expected exactly one immutable " + component + " pin.")
        pins[component] = matches[0]
    return pins


def replacements(source, digests):
    return {component: IMAGE + ":" + item[2] + source + "@" + digests[component]
            for component, item in FILES.items()}


def candidate_head(root, branch, source):
    head = channel_head(root, branch)
    git(root, "merge-base", "--is-ancestor", source, head)
    if head != source:
        changed = git(root, "diff", "--name-only", source, head, "--").splitlines()
        if any(image_source_path(path) or path in AUTOMATION or path in ALLOWED_WITH_NETWORK - {INVENTORY}
               for path in changed):
            raise Superseded("A newer runtime or promotion revision owns this channel; the older build was not applied.")
    return head


def reference_line_matches(root, head, entry):
    if type(entry.get("line")) is not int or entry["line"] < 1:
        return False
    try:
        matches = git(root, "grep", "-n", "-F", "-e", entry["reference"], head, "--", entry["file"])
    except GitError as error:
        if error.returncode == 1:
            return False
        raise
    prefix = head + ":" + entry["file"] + ":" + str(entry["line"]) + ":"
    return any(line.startswith(prefix) and line[len(prefix):].strip() == entry["reference"]
               for line in matches.splitlines())


def runner_pin_only(root, parent, head, source):
    """Prove a generated pin delta by content, never by its author or message."""
    pin, inventory = regression_promotion.PIN, INVENTORY
    if set(git(root, "diff", "--name-only", parent, head, "--").splitlines()) != {pin, inventory}:
        return False
    before, after = (git(root, "show", revision + ":" + pin) for revision in (parent, head))
    match = re.search(r'^  image: "ghcr[.]io/qualityminds/magicstick-regression:sha-' + source +
                      r'@(sha256:[a-f0-9]{64})"$', after, re.M)
    if not match or regression_promotion.replacement(before, source, match[1]).strip() != after:
        return False
    try:
        expected, actual = (json.loads(git(root, "show", revision + ":" + inventory))
                            for revision in (parent, head))
        references = expected["deploymentReferences"]
        entries = [item for item in references if item["file"] == pin]
        old_line = next(line.strip() for line in before.splitlines() if line.startswith("  image:"))
        if len(entries) != 1 or entries[0]["reference"] != old_line:
            return False
        entries[0]["reference"] = match[0].strip()
        observed = actual["deploymentReferences"]
        if not isinstance(observed, list) or len(observed) != len(references):
            return False
        for expected_entry, observed_entry in zip(references, observed):
            if expected_entry == observed_entry:
                continue
            if not isinstance(observed_entry, dict) or \
                    {**expected_entry, "line": observed_entry.get("line")} != observed_entry or \
                    not reference_line_matches(root, head, observed_entry):
                return False
            # Navigation is not dependency identity; prove any refreshed line
            # against the exact public source instead of trusting its number.
            expected_entry["line"] = observed_entry["line"]
        expected["deploymentReferencesSha256"] = license_audit.references_checksum(references)
        # Package metadata, legal reviews and all unrelated references must stay
        # byte-for-value unchanged. Source checks run again before publication.
        return expected == actual
    except (KeyError, TypeError, ValueError, StopIteration):
        return False


def verify_channel_checks(root, branch, source, head):
    revision, runner_proof = head, False
    for _ in range(32):
        if revision == source:
            break
        parents = git(root, "rev-list", "--parents", "-n", "1", revision).split()
        if len(parents) != 2 or not runner_pin_only(root, parents[1], revision, source):
            break
        query = urllib.parse.urlencode({"head_sha": revision, "branch": branch, "event": "push", "per_page": 100})
        payload = github(f"repos/{REPOSITORY}/actions/workflows/{CHECKS[0]}/runs?{query}")
        # Never inherit over a real failed, queued or successful run. Only the
        # absent push run of a content-proven generated delta may use its parent.
        if check_state(payload, branch, revision, missing="absent") != "absent":
            break
        runner_proof, revision = True, parents[1]
    else:
        raise PromotionError("Too many generated promotion advances; review the current channel.")
    if runner_proof:
        print("Verified runner-pin-only advance; checking its exact-source runner CI and prior source CI.", file=sys.stderr)
        wait_for_checks(branch, source, checks=("regression-runner.yml",))
    if revision != source:
        wait_for_checks(branch, revision, checks=(CHECKS[0],))


def rewrite_pins(root, source, digests):
    old, new = read_pins(root), replacements(source, digests)
    # Validate and prepare every edit before writing any component.
    texts = {FILES[component][0]: re.sub(r"(^[ \t]*" + FILES[component][1] + r":[ \t]*)" +
                                       re.escape(old[component]) + r"(?=[ \t\r\n#]|$)",
                                       lambda match, component=component: match[1] + new[component],
                                       (root / FILES[component][0]).read_text(), flags=re.M)
             for component in FILES}
    marker = root / NETWORK_MARKER
    if marker.is_symlink():
        raise PromotionError("The managed network image declaration must be a regular file.")
    if marker.exists():
        try:
            texts[NETWORK_MARKER] = control_plane_release.rebind_api(marker.read_text(), old["api"], new["api"])
        except ValueError as error:
            raise PromotionError("Review the current managed network image declaration before promoting.") from error
    for path, text in texts.items():
        if text != (root / path).read_text():
            (root / path).write_text(text)
    return old != new


def publish(root, branch, source, digests, head):
    if branch == "main":
        raise PromotionError("Direct main pushes are disabled; propose a normal image-promotion PR instead.")
    if git(root, "status", "--porcelain"):
        raise PromotionError("Promotion requires its own clean CI checkout; existing changes will not be included.")
    if git(root, "rev-parse", "refs/remotes/origin/" + branch) != head:
        raise PromotionError("The reviewed channel head changed.")
    git(root, "checkout", "--detach", head)
    if read_pins(root) == replacements(source, digests):
        print("This exact dashboard build is already promoted; no commit was created.")
        return None
    rewrite_pins(root, source, digests)
    license_audit.refresh_references(root)
    errors = license_audit.source_checks(root)
    if errors:
        raise PromotionError("Promoted source/license inventory failed consistency checks; nothing was pushed.")
    changed = set(git(root, "diff", "--name-only").splitlines())
    if not changed or not changed <= ALLOWED_WITH_NETWORK:
        raise PromotionError("Promotion must change only the three image pins and their deployment references.")
    git(root, "add", "--", *sorted(changed))
    if set(git(root, "diff", "--cached", "--name-only").splitlines()) != changed:
        raise PromotionError("Unexpected staged content; nothing was pushed.")
    git(root, "-c", "user.name=github-actions[bot]", "-c",
        "user.email=41898282+github-actions[bot]@users.noreply.github.com", "commit", "-m",
        "chore(images): promote dashboard " + source[:12] + " on " + branch)
    commit = git(root, "rev-parse", "HEAD")
    # The push is still the atomic guard. A retry starts from a fresh reviewed
    # head and regenerates the inventory; it never rebases or force-pushes.
    try:
        git(root, "push", "origin", "HEAD:refs/heads/" + branch)
    except GitError:
        latest = channel_head(root, branch)
        if is_ancestor(root, commit, latest):
            return commit  # The server accepted it but its response was lost.
        if latest == head:
            raise  # Permissions/network/protection failure, not a branch race.
        if not is_ancestor(root, head, latest):
            raise PromotionError("Channel history changed; no promotion retry or overwrite is allowed.") from None
        raise ChannelMoved("Channel advanced during the push; a fresh verified attempt is required.") from None
    return commit


def promote(root, branch, source, digests, check_only=False):
    wait_for_checks(branch, source)
    verify_images(source, digests)
    for attempt in range(3):
        head = candidate_head(root, branch, source)
        verify_channel_checks(root, branch, source, head)
        if check_only:
            return None
        try:
            return publish(root, branch, source, digests, head)
        except ChannelMoved:
            if attempt == 2:
                raise PromotionError("Channel advanced repeatedly; promotion was not force-pushed.") from None
            print("Channel advanced; rechecking its source and CI before promotion attempt " + str(attempt + 2) + "/3.",
                  file=sys.stderr)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--branch", required=True)
    parser.add_argument("--source", required=True)
    for component in FILES:
        parser.add_argument("--" + component + "-digest", required=True)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check-only", action="store_true", help="Verify CI/provenance without editing or pushing")
    mode.add_argument("--push", action="store_true", help="Write a scoped promotion commit using the CI token")
    args = parser.parse_args(argv)
    digests = {component: getattr(args, component + "_digest") for component in FILES}
    try:
        validate(args.branch, args.source, digests)
        if args.push and args.branch == "main":
            raise PromotionError("Direct main promotion is disabled. Use tools/trunk_promotion.py --propose for a reviewed PR.")
        commit = promote(ROOT, args.branch, args.source, digests, check_only=args.check_only)
        if args.check_only:
            print("CI, both Linux architectures and image/source provenance verified. No files were edited or pushed.")
            return 0
        if commit:
            print("Promoted " + args.source + " to " + args.branch + " at " + commit + ". Appliance convergence is separate.")
        return 0
    except Superseded as error:
        print(str(error))
        return 0
    except (ValueError, OSError, KeyError, TypeError, subprocess.SubprocessError) as error:
        print(str(error) if isinstance(error, PromotionError) else "Promotion verification failed; nothing was pushed.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
