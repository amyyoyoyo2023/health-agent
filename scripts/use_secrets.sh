#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SECRETS_FILE="$ROOT_DIR/.secrets/env.sh"

if [[ ! -f "$SECRETS_FILE" ]]; then
  echo "Missing $SECRETS_FILE. Run scripts/setup_secrets.sh first." >&2
  return 1 2>/dev/null || exit 1
fi

# shellcheck disable=SC1090
source "$SECRETS_FILE"
echo "Loaded secrets from $SECRETS_FILE"
