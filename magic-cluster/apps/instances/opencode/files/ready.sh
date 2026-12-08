#!/bin/sh
set -eu

# The web shell is served before startup, and /api/info alone does not prove
# that the selected model is available. Do not mark an empty picker Ready.
result="$(wget -q -T 3 -O - --header "Host: ${OPENCODE_LOCAL_HOST:?}" http://127.0.0.1:8080/api/model/default)"
printf '%s' "$result" | grep -Fq '"providerID":"magicstick-litellm"'
printf '%s' "$result" | grep -Fq "\"modelID\":\"${OPENCODE_MODEL:?}\""
