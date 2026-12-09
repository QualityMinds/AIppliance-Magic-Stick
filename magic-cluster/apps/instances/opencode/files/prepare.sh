#!/bin/sh
set -eu
umask 077
mkdir -p /state/workspace /state/home /state/data /state/config
# The terminal receives only the workspace subPath, never the PVC root.
# Keep new files writable for both distinct Linux identities.
[ ! -L /state/workspace ]
chmod 2770 /state/workspace

# Only the init container writes these files. Regenerate on every new Pod;
# retain neither the password nor rendered proxy credentials on the PVC.
password="$(od -An -N32 -tx1 /dev/urandom | tr -d '[:space:]')"
case "$password" in *[!0-9a-f]*) exit 1 ;; esac
[ "${#password}" -eq 64 ]
printf '%s\n' "$password" > /run/opencode-native/password
basic="$(printf 'opencode:%s' "$password" | base64 | tr -d '\n')"
[ "${#basic}" -eq 100 ]
printf 'proxy_set_header Authorization "Basic %s";\n' "$basic" > /run/opencode-proxy/authorization.conf
chmod 0440 /run/opencode-proxy/authorization.conf
