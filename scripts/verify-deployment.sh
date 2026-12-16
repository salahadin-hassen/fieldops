#!/usr/bin/env bash
# Check a running FieldOps deployment against the deployment items of docs/security.md.
#
#   scripts/verify-deployment.sh https://fieldops.example.com
#   scripts/verify-deployment.sh --local http://localhost:8080     # no TLS checks (CI compose)
#
# Read-only: it sends GET/HEAD requests only. Exits non-zero if any check fails.
set -uo pipefail
LOCAL=0
if [[ "${1:-}" == "--local" ]]; then LOCAL=1; shift; fi
BASE="${1:?usage: verify-deployment.sh [--local] <base-url>}"
BASE="${BASE%/}"
fails=0
pass() { printf '  ok    %s\n' "$1"; }
fail() { printf '  FAIL  %s\n' "$1"; fails=$((fails + 1)); }
check() { if eval "$2"; then pass "$1"; else fail "$1"; fi; }
headers() { curl -fsS -o /dev/null -D - --max-time 15 "$1" | tr -d '\r'; }
has() { grep -qi "^$2:" <<<"$1"; }
value() { grep -i "^$2:" <<<"$1" | head -1 | cut -d: -f2- | sed 's/^ *//'; }

security_headers() {
  local label="$1" h="$2"
  local csp; csp="$(value "$h" content-security-policy)"
  check "$label: Content-Security-Policy restricts scripts to self" '[[ "$csp" == *"default-src '"'"'self'"'"'"* && "$csp" != *"unsafe-eval"* ]]'
  check "$label: framing denied" '[[ "$csp" == *"frame-ancestors '"'"'none'"'"'"* ]] || [[ "$(value "$h" x-frame-options)" == DENY ]]'
  check "$label: X-Content-Type-Options nosniff" '[[ "$(value "$h" x-content-type-options)" == nosniff ]]'
  check "$label: Referrer-Policy set" 'has "$h" referrer-policy'
  if [[ $LOCAL == 0 ]]; then
    check "$label: HSTS at least 180 days" '[[ "$(value "$h" strict-transport-security)" =~ max-age=([0-9]+) ]] && (( BASH_REMATCH[1] >= 15552000 ))'
  fi
  check "$label: server version hidden" '! [[ "$(value "$h" server)" =~ [0-9] ]]'
}

echo "Checking $BASE"
if [[ $LOCAL == 0 ]]; then
  [[ "$BASE" == https://* ]] || { echo "Use an https:// URL (or --local)."; exit 2; }
  host="${BASE#https://}"; host="${host%%/*}"
  check "TLS certificate is valid for $host" 'curl -fsS -o /dev/null --max-time 15 "$BASE/healthz"'
  expiry="$(echo | openssl s_client -servername "$host" -connect "$host:443" 2>/dev/null | openssl x509 -noout -enddate 2>/dev/null | cut -d= -f2)"
  if [[ -n "$expiry" ]]; then
    days=$(( ($(date -d "$expiry" +%s) - $(date +%s)) / 86400 ))
    check "certificate expires in more than 14 days ($days days)" '(( days > 14 ))'
  else
    fail "could not read the certificate"
  fi
  redirect="$(curl -s -o /dev/null -w '%{http_code} %{redirect_url}' --max-time 15 "http://$host/")"
  check "plain HTTP redirects to HTTPS ($redirect)" '[[ "$redirect" =~ ^30[178]\ https:// ]]'
fi

ready="$(curl -fsS --max-time 15 "$BASE/readyz" 2>/dev/null)"
check "readyz reports the database ok" '[[ "$ready" == *"\"database\": \"ok\""* || "$ready" == *"\"database\":\"ok\""* ]]'

page_h="$(headers "$BASE/")"
check "app page served" '[[ -n "$page_h" ]]'
security_headers "app page" "$page_h"
check "app page is not cached long-term" '[[ "$(value "$page_h" cache-control)" == *no-cache* ]]'

asset="$(curl -fsS --max-time 15 "$BASE/" | grep -o '/assets/[^"]*\.js' | head -1)"
if [[ -n "$asset" ]]; then
  asset_h="$(headers "$BASE$asset")"
  security_headers "static asset" "$asset_h"
  check "static asset cached as immutable" '[[ "$(value "$asset_h" cache-control)" == *immutable* ]]'
else
  fail "no script asset found in the app page"
fi

api_status="$(curl -s -o /dev/null -w '%{http_code}' --max-time 15 "$BASE/api/v1/auth/me/")"
check "API answers 401 when signed out" '[[ "$api_status" == 401 ]]'
api_h="$(curl -s -o /dev/null -D - --max-time 15 "$BASE/api/v1/auth/me/" | tr -d '\r')"
security_headers "API response" "$api_h"

cookie="$(curl -s -o /dev/null -D - --max-time 15 "$BASE/api/v1/auth/csrf/" | tr -d '\r' | grep -i '^set-cookie: csrftoken=' | head -1)"
check "CSRF cookie is SameSite=Lax" '[[ "$cookie" == *"SameSite=Lax"* ]]'
if [[ $LOCAL == 0 ]]; then
  check "CSRF cookie is Secure" '[[ "$cookie" == *"; Secure"* ]]'
fi

admin="$(curl -s -o /dev/null -w '%{http_code}' --max-time 15 "$BASE/admin/login/")"
check "Django admin is not at the default /admin/ ($admin)" '[[ "$admin" != 200 ]]'

if (( fails )); then
  echo "$fails check(s) failed."
  exit 1
fi
echo "All checks passed."
