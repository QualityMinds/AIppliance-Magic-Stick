#!/bin/sh
set -eu
umask 007
OPENCODE_PASSWORD="$(cat /run/opencode-native/password)"
[ "${#OPENCODE_PASSWORD}" -eq 64 ]
case "$OPENCODE_PASSWORD" in *[!0-9a-f]*) exit 1 ;; esac
export OPENCODE_PASSWORD
[ -n "${LITELLM_API_KEY:-}" ]
cd /state/workspace
# The official stdio mode keeps the native authentication check and removes
# its password from the JS environment before spawning tools. Hold stdin open
# without needing a TTY, a network listener, or a second long-running process.
stdin="/tmp/opencode-stdin-$$"
mkfifo -m 0600 "$stdin"
exec 3<>"$stdin"
rm "$stdin"
exec opencode serve --hostname 127.0.0.1 --port 4096 --stdio <&3 3<&-
