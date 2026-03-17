#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SECRETS_DIR="$ROOT_DIR/.secrets"
SECRETS_FILE="$SECRETS_DIR/env.sh"
TTY="/dev/tty"

mkdir -p "$SECRETS_DIR"
chmod 700 "$SECRETS_DIR"

if [[ ! -r "$TTY" || ! -w "$TTY" ]]; then
  echo "无法访问交互终端($TTY)，请在本地交互终端执行此脚本。" >&2
  exit 1
fi

read_secret() {
  local var_name="$1"
  local prompt="$2"
  local secret="${3:-true}"
  local allow_empty="${4:-false}"
  local pattern="${5:-}"
  local pattern_hint="${6:-格式不正确，请重试。}"
  local value=""
  while true; do
    printf "%s" "$prompt" > "$TTY"
    if [[ "$secret" == "true" ]]; then
      IFS= read -r -s value < "$TTY"
      printf "\n" > "$TTY"
    else
      IFS= read -r value < "$TTY"
    fi
    if [[ "$allow_empty" == "true" || -n "$value" ]]; then
      if [[ -n "$value" && "$var_name" != "DEFAULT_MODEL" ]]; then
        if [[ "$value" =~ [[:space:]] || "$value" =~ ^(source|cd|export)[[:space:]] ]]; then
          printf "%s 看起来像命令而不是密钥，请重新输入。\n" "$var_name" > "$TTY"
          continue
        fi
      fi
      if [[ -n "$pattern" && -n "$value" ]]; then
        if [[ "$value" =~ $pattern ]]; then
          break
        fi
        printf "%s\n" "$pattern_hint" > "$TTY"
      else
        break
      fi
    else
      printf "%s 不能为空，请重新输入。\n" "$var_name" > "$TTY"
    fi
  done
  printf '%s="%s"\n' "$var_name" "$value" >> "$SECRETS_FILE"
  printf "  [%s] length=%d\n" "$var_name" "${#value}" > "$TTY"
}

: > "$SECRETS_FILE"
chmod 600 "$SECRETS_FILE"

printf '#!/usr/bin/env bash\n' >> "$SECRETS_FILE"
printf 'set -a\n' >> "$SECRETS_FILE"

printf "开始录入密钥（敏感项不回显）...\n" > "$TTY"
read_secret "STRAVA_CLIENT_ID" "STRAVA_CLIENT_ID（可见输入）: " false false '^[0-9]+$' "STRAVA_CLIENT_ID 应为纯数字（不要输入命令）。"
read_secret "STRAVA_CLIENT_SECRET" "STRAVA_CLIENT_SECRET: " true false
read_secret "STRAVA_REFRESH_TOKEN" "STRAVA_REFRESH_TOKEN: " true false
read_secret "GMAIL_CLIENT_ID" "GMAIL_CLIENT_ID: " true false
read_secret "GMAIL_CLIENT_SECRET" "GMAIL_CLIENT_SECRET: " true false
read_secret "GMAIL_REFRESH_TOKEN" "GMAIL_REFRESH_TOKEN: " true false
read_secret "OPENROUTER_API_KEY" "OPENROUTER_API_KEY: " true false
read_secret "DEFAULT_MODEL" "DEFAULT_MODEL（回车=openai/gpt-5.3-codex）: " false true

printf 'set +a\n' >> "$SECRETS_FILE"

if grep -q '^DEFAULT_MODEL=""$' "$SECRETS_FILE"; then
  sed -i '' 's/^DEFAULT_MODEL=""/DEFAULT_MODEL="openai\/gpt-5.3-codex"/' "$SECRETS_FILE"
fi

cat > "$TTY" <<MSG
Secrets saved to: $SECRETS_FILE
Run this before commands that need credentials:
  source "$ROOT_DIR/scripts/use_secrets.sh"
MSG

echo "Saved fields (length check):" > "$TTY"
awk -F'=' '/^(STRAVA_CLIENT_ID|STRAVA_CLIENT_SECRET|STRAVA_REFRESH_TOKEN|GMAIL_CLIENT_ID|GMAIL_CLIENT_SECRET|GMAIL_REFRESH_TOKEN|OPENROUTER_API_KEY|DEFAULT_MODEL)=/{gsub(/^\"|\"$/,"",$2); printf "  %s length=%d\n", $1, length($2)}' "$SECRETS_FILE" > "$TTY"
