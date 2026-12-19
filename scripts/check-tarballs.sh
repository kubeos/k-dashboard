#!/bin/sh
# WHEN   before every push (and in CI), to keep the repository free of old tarball versions.
# WHY    Git history is append-only, so a tarball committed to a normal branch adds a new blob on
#        every release while the old one stays in every earlier commit - that is what forced a
#        history rewrite on every release. The fix: the three large binaries live on the `vendor`
#        branch, which is rewritten (force-pushed) per release and therefore always has exactly
#        one version of each; dev/main carry no large blobs at all. This script checks both
#        halves of that rule.
# SAFE   Read-only. Needs full history (not a shallow clone).
#
# Usage:  sh scripts/check-tarballs.sh
# Env:    KUBEOS_TARBALL_MIN_BYTES  size threshold for "large" (default 10000000)
#         KUBEOS_VENDOR_BRANCH      branch holding the binaries (default vendor)
set -eu

VENDOR_BRANCH=${KUBEOS_VENDOR_BRANCH:-vendor}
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

# The vendor branch: a local branch, else the remote-tracking one.
vendor_ref=""
for candidate in "refs/heads/$VENDOR_BRANCH" "refs/remotes/origin/$VENDOR_BRANCH"; do
    if git rev-parse --verify --quiet "$candidate" >/dev/null 2>&1; then
        vendor_ref=$candidate
        break
    fi
done
[ -n "$vendor_ref" ] || say_fail "no '$VENDOR_BRANCH' branch (local or origin/$VENDOR_BRANCH) - the build has nowhere to read the tarballs from"

tmp=$(mktemp)
trap 'rm -f "$tmp"' EXIT INT TERM

# Every large blob in history, as: path <TAB> object <TAB> bytes.
git rev-list --objects --all 2>/dev/null |
    git cat-file --batch-check='%(objecttype) %(objectname) %(objectsize) %(rest)' 2>/dev/null |
    awk -v min="$MIN_BYTES" '$1 == "blob" && $3 >= min { print $4 "\t" $2 "\t" $3 }' |
    sort > "$tmp"

# 1. No large blob outside the allowed tarballs, anywhere.
while IFS="$TAB" read -r path oid size; do
    [ -n "$path" ] || continue
    case "$path" in
        vendor/release/kubeos-dashboard-0.1.0-linux-amd64.tar.gz | \
        vendor/headlamp/v0.46.0/frontend.tgz | \
        vendor/headlamp/v0.46.0/headlamp-server.tgz) ;;
        *) say_fail "unexpected large blob: $path ($((size / 1048576)) MB, $oid)" ;;
    esac
done < "$tmp"

# 2. The vendor branch must carry exactly one version of each allowed path.
if [ -n "$vendor_ref" ]; then
    for path in $ALLOWED; do
        n=$(git rev-list --objects "$vendor_ref" 2>/dev/null |
            git cat-file --batch-check='%(objecttype) %(objectname) %(objectsize) %(rest)' 2>/dev/null |
            awk -v p="$path" '$1 == "blob" && $4 == p { n++ } END { print n + 0 }')
        if [ "$n" -eq 0 ]; then
            say_fail "$path: missing from the '$VENDOR_BRANCH' branch"
        elif [ "$n" -gt 1 ]; then
            say_fail "$path: $n versions on the '$VENDOR_BRANCH' branch (only the current one may exist)"
        fi
    done
fi

# 3. dev/main (HEAD) must NOT carry the tarballs: they are gitignored there and read from the
#    vendor branch. A tracked tarball on HEAD is the mistake this whole layout exists to prevent.
for path in $ALLOWED; do
    if git cat-file -e "HEAD:$path" 2>/dev/null; then
        say_fail "$path: tracked on HEAD (it belongs on the '$VENDOR_BRANCH' branch only)"
    fi
done

if [ "$fail" -eq 0 ]; then
    printf 'check-tarballs: OK - no large blobs on dev/main; the %s branch has exactly the current tarballs\n' "$VENDOR_BRANCH"
fi
exit "$fail"
