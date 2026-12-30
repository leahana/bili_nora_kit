#!/bin/sh
set -eu

DATA_DIR="${DATA_DIR:-/data}"
mkdir -p "${DATA_DIR}/personas"

if [ ! -f "${DATA_DIR}/config.json" ]; then
  python3 /app/mvp/main.py init --persona "${PERSONA:-nora}" --provider "${LLM_PROVIDER:-openai_compatible}" >/dev/null
fi

exec "$@"
