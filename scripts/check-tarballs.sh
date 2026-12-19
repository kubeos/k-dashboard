#!/bin/sh
# WHEN   before every push (and in CI), to keep the repository free of old tarball versions.
# WHY    Every release used to re-commit the 50 MB release tarball and every frontend change
#        re-committed frontend.tgz, so git history accumulated 19 release tarballs and 14
#        frontend layers (about 1.1 GB) and every push carried them to GitHub. The user's hard
#        rule (2026-12-16): keep just ONE current tarball of each kind in the repo/remote.
#        This script is the gate: it fails when history contains more than the current
#        release tarball and the current Headlamp layers.
# SAFE   Read-only. Needs full history (not a shallow clone).
#
# Usage:  sh scripts/check-tarballs.sh
# Env:    KUBEOS_TARBALL_MIN_BYTES  size threshold for "large" (default 10000000)
set -eu

ALLOWED="vendor/release/kubeos-dashboard-0.1.0-linux-amd64.tar.gz
vendor/headlamp/v0.46.0/frontend.tgz
vendor/headlamp/v0.46.0/headlamp-server.tgz"
MIN_BYTES=${KUBEOS_TARBALL_MIN_BYTES:-10000000}
TAB=$(printf '\t')

fail=0
say_fail() { printf 'FAIL: %s\n' "$*" >&2; fail=1; }

if [ "$(git rev-parse --is-shallow-repository 2>/dev/null || echo false)" = "true" ]; then
    say_fail "shallow clone: history is incomplete; run 'git fetch --unshallow' first"
fi

tmp=$(mktemp)
trap 'rm -f "$tmp"' EXIT INT TERM

# Every large blob in history, as: path <TAB> object <TAB> bytes.
git rev-list --objects --all 2>/dev/null |
    git cat-file --batch-check='%(objecttype) %(objectname) %(objectsize) %(rest)' 2>/dev/null |
    awk -v min="$MIN_BYTES" '$1 == "blob" && $3 >= min { print $4 "\t" $2 "\t" $3 }' |
    sort > "$tmp"

# 1. No large blob outside the allowed current tarballs.
while IFS="$TAB" read -r path oid size; do
    [ -n "$path" ] || continue
    case "$path" in
        vendor/release/kubeos-dashboard-0.1.0-linux-amd64.tar.gz | \
        vendor/headlamp/v0.46.0/frontend.tgz | \
        vendor/headlamp/v0.46.0/headlamp-server.tgz) ;;
        *) say_fail "unexpected large blob: $path ($((size / 1048576)) MB, $oid)" ;;
    esac
done < "$tmp"

# 2. Each allowed path must have exactly one blob in history (the current version).
for path in $ALLOWED; do
    n=$(awk -F "$TAB" -v p="$path" '$1 == p { n++ } END { print n + 0 }' "$tmp")
    if [ "$n" -eq 0 ]; then
        say_fail "$path: no blob in history (is the current tarball committed?)"
    elif [ "$n" -gt 1 ]; then
        say_fail "$path: $n versions in history (only the current one may exist)"
    fi
done

# 3. HEAD must carry the current tarballs (the deb build and CI need them).
for path in $ALLOWED; do
    git cat-file -e "HEAD:$path" 2>/dev/null || say_fail "$path: missing from HEAD"
done

if [ "$fail" -eq 0 ]; then
    printf 'check-tarballs: OK - history has exactly the current release and Headlamp tarballs\n'
fi
exit "$fail"
