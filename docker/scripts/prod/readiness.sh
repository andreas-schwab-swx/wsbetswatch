#!/usr/bin/env bash
# Copyright (C) 2026 softworx by andreas schwab
# Licensed under GPL v3 - see LICENSE file or https://www.gnu.org/licenses/

# Deployment readiness for the wsbetswatch gunicorn unit, as in swxtrader.
#
# Success only when, within the deadline, ALL THREE hold in the same
# attempt:
#   1. systemd reports the unit active with a non-zero MainPID,
#   2. that PID has exactly the expected number of direct worker children,
#   3. HTTP 200 from /healthz/ through the gunicorn unix socket.
#
# A restart alone is NOT readiness: a boot-blocked gunicorn worker is
# never replaced by the arbiter, so an incomplete worker set must fail
# the deployment here.
#
# Usage: readiness.sh [service] [socket]
# Test/override knobs (used by docker/scripts/prod/tests/test_prod_deploy_readiness.sh):
#   READINESS_SYSTEMCTL, READINESS_PS, READINESS_CURL — probe commands
#   READINESS_EXPECTED_WORKERS (default 3)
#   READINESS_DEADLINE seconds (default 75), READINESS_SLEEP (default 2)
#   READINESS_HOST — Host header for the healthz probe (default: first
#     ALLOWED_HOSTS entry; deploy_step2.sh has sourced the .env by step [7/8])
set -uo pipefail

SERVICE="${1:-wsbetswatch-gunicorn.service}"
SOCKET="${2:-/run/wsbetswatch/gunicorn.sock}"
# Django answers only hosts in ALLOWED_HOSTS, so the probe presents one
# of them instead of widening that list. Bare-invocation fallback is
# localhost (works wherever ALLOWED_HOSTS includes it, e.g. dev).
PROBE_HOST="${READINESS_HOST:-${ALLOWED_HOSTS:-localhost}}"
PROBE_HOST="${PROBE_HOST%%,*}"
EXPECTED_WORKERS="${READINESS_EXPECTED_WORKERS:-3}"
DEADLINE="${READINESS_DEADLINE:-75}"
SLEEP_INTERVAL="${READINESS_SLEEP:-2}"
SYSTEMCTL_BIN="${READINESS_SYSTEMCTL:-systemctl}"
PS_BIN="${READINESS_PS:-ps}"
CURL_BIN="${READINESS_CURL:-curl}"

attempt() {
    if ! "$SYSTEMCTL_BIN" is-active --quiet "$SERVICE"; then
        echo "unit $SERVICE not active"
        return 1
    fi
    local main_pid
    main_pid="$("$SYSTEMCTL_BIN" show -p MainPID --value "$SERVICE" 2>/dev/null || true)"
    if [ -z "$main_pid" ] || [ "$main_pid" = "0" ]; then
        echo "unit $SERVICE has no MainPID"
        return 1
    fi
    local children
    children="$("$PS_BIN" -o pid= --ppid "$main_pid" 2>/dev/null | sed '/^[[:space:]]*$/d' | wc -l | tr -d ' ')"
    if [ "$children" -ne "$EXPECTED_WORKERS" ]; then
        echo "worker children: $children (expected $EXPECTED_WORKERS)"
        return 1
    fi
    local code
    # X-Forwarded-Proto mirrors nginx (SECURE_PROXY_SSL_HEADER): without
    # it SECURE_SSL_REDIRECT answers the plain-HTTP socket probe with a
    # 301 to https instead of 200 (swxtrader's first prod run, 2026-08-27).
    code="$("$CURL_BIN" -s -o /dev/null -w '%{http_code}' --max-time 5 \
        --unix-socket "$SOCKET" -H "X-Forwarded-Proto: https" \
        "http://${PROBE_HOST}/healthz/" 2>/dev/null || true)"
    if [ "$code" != "200" ]; then
        echo "healthz probe returned HTTP ${code:-none}"
        return 1
    fi
    return 0
}

started=$(date +%s)
reason=""
while :; do
    if reason="$(attempt)"; then
        echo "readiness OK: unit active, ${EXPECTED_WORKERS} workers, healthz 200"
        exit 0
    fi
    if [ $(( $(date +%s) - started )) -ge "$DEADLINE" ]; then
        echo "readiness FAILED after ${DEADLINE}s: $reason" >&2
        exit 1
    fi
    sleep "$SLEEP_INTERVAL"
done
