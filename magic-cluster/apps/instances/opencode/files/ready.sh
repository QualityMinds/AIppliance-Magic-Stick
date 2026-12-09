#!/bin/sh
set -eu

# The HTTP server and even the provider register before OpenCode settles
# the model catalog. Keep the route out of service until the exact configured
# default (not a fallback) and the separate terminal both answer.
host="Host: ${OPENCODE_LOCAL_HOST:?}"
result="$(wget -q -T 4 -O - --header "$host" http://127.0.0.1:8080/api/model/default)"
printf '%s' "$result" | grep -Fq '"providerID":"magicstick-litellm"'
printf '%s' "$result" | grep -Fq '"id":"coding"'
printf '%s' "$result" | grep -Fq "\"modelID\":\"${OPENCODE_MODEL:?}\""
wget -q -T 3 -O /dev/null --header "$host" http://127.0.0.1:8080/terminal/
