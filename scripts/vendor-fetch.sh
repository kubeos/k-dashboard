#!/bin/sh
# WHEN   by deploy/binary/build-binary.sh and by debian/rules, before either needs the
#        vendored tarballs; also by hand after a fresh clone.
# WHY    The three large binaries (the release tarball and Headlamp's two layers) live on the
#        `vendor` branch, not on dev/main. Git history is append-only: a tarball committed to a
#        normal branch adds a new blob on every release while the old one stays in every earlier
#        commit, so the one-tarball rule needed a history rewrite on every release. One branch
#        that is rewritten per release has exactly one version by construction, and dev/main
#        stay free of large blobs.
# SAFE   Read-only for the repository; it writes only the three files under vendor/ (which are
#        gitignored on dev/main). Idempotent: when the files are already present and match the
#        checksums committed on dev, it does nothing. Needs no network when the `vendor` branch
#        is already fetched (a normal clone has it); it fetches it only when it is missing.
set -eu

REPO=$(cd "$(dirname "$0")/.." && pwd)
cd "$REPO"

VENDOR_BRANCH=${KUBEOS_VENDOR_BRANCH:-vendor}

FILES="vendor/headlamp/v0.46.0/headlamp-server.tgz
vendor/headlamp/v0.46.0/frontend.tgz
vendor/release/kubeos-dashboard-0.1.0-linux-amd64.tar.gz"

log() { printf 'vendor-fetch: %s\n' "$*"; }
die() { printf 'vendor-fetch: ERROR: %s\n' "$*" >&2; exit 1; }

# Already there and correct? The checksums live on dev (SHA256SUMS / SHA256), so this also
# catches a stale file left over from an older release.
present=1
for f in $FILES; do
    [ -s "$f" ] || present=0
done
if [ "$present" -eq 1 ]; then
    if ( cd vendor/headlamp/v0.46.0 && sha256sum -c --quiet SHA256SUMS >/dev/null 2>&1 ) &&
        ( cd vendor/release && sha256sum -c --quiet SHA256 >/dev/null 2>&1 ); then
        exit 0
    fi
    log "the vendored files are present but do not match their checksums - re-reading the vendor branch"
fi

# Which ref? A clone has origin/vendor; a local checkout may have a local `vendor` branch.
ref=""
for candidate in vendor origin/vendor; do
    if git rev-parse --verify --quiet "$candidate" >/dev/null 2>&1; then
        ref=$candidate
        break
    fi
done
if [ -z "$ref" ]; then
    log "no local vendor branch - fetching it from origin"
    # Explicit refspec: a single-branch clone's default refspec would only put it in FETCH_HEAD.
    git fetch --quiet origin "refs/heads/$VENDOR_BRANCH:refs/remotes/origin/$VENDOR_BRANCH" 2>/dev/null || true
    for candidate in vendor origin/vendor; do
        if git rev-parse --verify --quiet "$candidate" >/dev/null 2>&1; then
            ref=$candidate
            break
        fi
    done
fi
[ -n "$ref" ] || die "no 'vendor' branch in this repository (git fetch origin vendor) and no vendored files in the working tree"

log "reading the vendored files from $ref"
# shellcheck disable=SC2086  # one path per word, by construction
git archive "$ref" $FILES | tar -x -C "$REPO" || die "could not extract the vendored files from $ref"

# Prove what we just wrote: the checksums on dev are the authority.
( cd vendor/headlamp/v0.46.0 && sha256sum -c --quiet SHA256SUMS ) || die "the extracted Headlamp layers do not match SHA256SUMS"
( cd vendor/release && sha256sum -c --quiet SHA256 ) || die "the extracted release tarball does not match SHA256"
log "vendored files in place and verified"
