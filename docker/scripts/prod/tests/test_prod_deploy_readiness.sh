#!/usr/bin/env bash
# Copyright (C) 2026 softworx by andreas schwab
# Licensed under GPL v3 - see LICENSE file or https://www.gnu.org/licenses/

# Tests for docker/scripts/prod/readiness.sh, as in swxtrader:
# active/inactive unit, missing master, wrong child counts, HTTP failure,
# deadline expiry, diagnostic reason output, the success path, and the
# healthz probe host derivation — all via stub probe commands, no
# systemd or gunicorn involved.
#
# Run anywhere with bash, e.g.:
#   bash docker/scripts/prod/tests/test_prod_deploy_readiness.sh
set -uo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
READINESS="$HERE/../readiness.sh"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

fails=0
fail() { echo "FAIL: $1" >&2; fails=$((fails + 1)); }
ok() { echo "OK: $1"; }

# Stub probes, driven by state files in $TMP:
#   $TMP/active      present  -> unit active
#   $TMP/mainpid     content  -> MainPID value
#   $TMP/children    content  -> one line per worker child
#   $TMP/httpcode    content  -> curl -w code
cat > "$TMP/systemctl" <<'EOF'
#!/usr/bin/env bash
case "$1" in
    is-active) [ -f "$STATE_DIR/active" ] ;;
    show) cat "$STATE_DIR/mainpid" ;;
    *) exit 1 ;;
esac
EOF
cat > "$TMP/ps" <<'EOF'
#!/usr/bin/env bash
cat "$STATE_DIR/children"
EOF
cat > "$TMP/curl" <<'EOF'
#!/usr/bin/env bash
echo "$@" > "$STATE_DIR/curl_args"
cat "$STATE_DIR/httpcode"
EOF
chmod +x "$TMP/systemctl" "$TMP/ps" "$TMP/curl"

run_readiness() {
    STATE_DIR="$TMP" \
    READINESS_SYSTEMCTL="$TMP/systemctl" \
    READINESS_PS="$TMP/ps" \
    READINESS_CURL="$TMP/curl" \
    READINESS_DEADLINE="${DEADLINE_OVERRIDE:-1}" \
    READINESS_SLEEP="0.2" \
    bash "$READINESS" wsbetswatch-gunicorn.service "$TMP/fake.sock" 2>&1
}

healthy_state() {
    touch "$TMP/active"
    echo "4711" > "$TMP/mainpid"
    printf '1\n2\n3\n' > "$TMP/children"
    echo "200" > "$TMP/httpcode"
}

# 1. Inactive unit fails with the reason named.
healthy_state; rm -f "$TMP/active"
out="$(run_readiness)"; rc=$?
[ $rc -ne 0 ] && echo "$out" | grep -q "not active" \
    && ok "inactive unit rejected" || fail "inactive unit: rc=$rc out=$out"

# 2. Missing master (MainPID 0) fails.
healthy_state; echo "0" > "$TMP/mainpid"
out="$(run_readiness)"; rc=$?
[ $rc -ne 0 ] && echo "$out" | grep -q "no MainPID" \
    && ok "missing master rejected" || fail "missing master: rc=$rc out=$out"

# 3. Child counts 0, 1, 2, and 4 all fail; the reason names the count.
for count in 0 1 2 4; do
    healthy_state
    : > "$TMP/children"
    for ((i = 1; i <= count; i++)); do echo "$i" >> "$TMP/children"; done
    out="$(run_readiness)"; rc=$?
    [ $rc -ne 0 ] && echo "$out" | grep -q "worker children: $count" \
        && ok "child count $count rejected" \
        || fail "child count $count: rc=$rc out=$out"
done

# 4. HTTP 5xx fails with the code in the reason.
healthy_state; echo "502" > "$TMP/httpcode"
out="$(run_readiness)"; rc=$?
[ $rc -ne 0 ] && echo "$out" | grep -q "HTTP 502" \
    && ok "healthz 502 rejected" || fail "healthz 502: rc=$rc out=$out"

# 5. Deadline expiry: permanently failing state exits non-zero after the
#    deadline and says so.
healthy_state; rm -f "$TMP/active"
started=$(date +%s)
out="$(DEADLINE_OVERRIDE=1 run_readiness)"; rc=$?
elapsed=$(( $(date +%s) - started ))
[ $rc -ne 0 ] && [ "$elapsed" -ge 1 ] && echo "$out" | grep -q "readiness FAILED after 1s" \
    && ok "deadline expiry reported" || fail "deadline: rc=$rc elapsed=$elapsed out=$out"

# 6. Success path: all three conditions hold -> exit 0 + OK line.
healthy_state
out="$(run_readiness)"; rc=$?
[ $rc -eq 0 ] && echo "$out" | grep -q "readiness OK" \
    && ok "success path" || fail "success path: rc=$rc out=$out"

# 7. Recovery within the deadline: unit becomes active on a later attempt.
healthy_state; rm -f "$TMP/active"
( sleep 0.5; touch "$TMP/active" ) &
out="$(DEADLINE_OVERRIDE=5 run_readiness)"; rc=$?
wait
[ $rc -eq 0 ] && ok "late recovery within deadline succeeds" \
    || fail "late recovery: rc=$rc out=$out"

# 8. Probe host: Django only answers ALLOWED_HOSTS entries, so the curl
#    URL must carry the FIRST entry (swxtrader's 2026-08-27 prod deploy
#    failed on a hardcoded localhost); READINESS_HOST overrides; a bare invocation
#    without ALLOWED_HOSTS falls back to localhost.
healthy_state
out="$(ALLOWED_HOSTS="wsbetswat.ch,www.wsbetswat.ch" run_readiness)"; rc=$?
[ $rc -eq 0 ] && grep -q "http://wsbetswat.ch/healthz/" "$TMP/curl_args" \
    && ok "probe host is first ALLOWED_HOSTS entry" \
    || fail "allowed-hosts probe host: rc=$rc args=$(cat "$TMP/curl_args")"

# 8b. The probe declares itself https-forwarded like nginx does —
#     without the header SECURE_SSL_REDIRECT answers 301, not 200.
grep -q "X-Forwarded-Proto: https" "$TMP/curl_args" \
    && ok "probe sends X-Forwarded-Proto https" \
    || fail "forwarded-proto header missing: args=$(cat "$TMP/curl_args")"

healthy_state
out="$(ALLOWED_HOSTS="wsbetswat.ch" READINESS_HOST="probe.local" run_readiness)"; rc=$?
[ $rc -eq 0 ] && grep -q "http://probe.local/healthz/" "$TMP/curl_args" \
    && ok "READINESS_HOST override wins" \
    || fail "READINESS_HOST override: rc=$rc args=$(cat "$TMP/curl_args")"

healthy_state
out="$( (unset ALLOWED_HOSTS; run_readiness) )"; rc=$?
[ $rc -eq 0 ] && grep -q "http://localhost/healthz/" "$TMP/curl_args" \
    && ok "bare invocation falls back to localhost" \
    || fail "localhost fallback: rc=$rc args=$(cat "$TMP/curl_args")"

[ "$fails" -eq 0 ] && echo "ALL OK" || { echo "$fails failure(s)" >&2; exit 1; }
