#!/bin/sh
# WHEN   run on any Linux with tar and sha256sum to produce the dashboard as a
#        systemd-deployable release instead of a container image:
#            deploy/binary/build-binary.sh              # offline, from vendor/
#            deploy/binary/build-binary.sh --online     # ignore vendor/, use ghcr.io
#            FRONTEND_TGZ=/path/frontend.tgz deploy/binary/build-binary.sh --vendor
#                                                       # upstream bump: vendor the ghcr.io binary
#                                                       # + the freshly built fork frontend
# WHY    KubeOS runs its control plane as host services and keeps no base Pods, so the
#        dashboard has to run as a binary on the node. Upstream Headlamp publishes no
#        standalone server binary (its releases are Electron desktop builds), so this
#        assembles the release from the two pieces a host install needs: the static
#        `headlamp-server` (a layer of the official image) and the frontend built from
#        the KubeOS fork. Nothing else from the image is used - not the base OS, not the
#        52 MB `chown` layer that duplicates those files, not the upstream bundled plugins.
#
#        Both pieces are VENDORED, on the repository's `vendor` branch (not on dev/main:
#        a tarball committed to a normal branch adds a blob on every release, which is what
#        forced a history rewrite each time). scripts/vendor-fetch.sh materialises them into
#        vendor/ from that branch, so a clone of kubeos-dashboard builds a working dashboard
#        with no network and no registry account. A layer digest IS the sha256 of its bytes,
#        so the pinned digests below verify the vendored files on every build - a corrupted
#        or swapped file fails instead of shipping.
# SAFE   Re-runnable. Default mode touches release/ only. --vendor also rewrites
#        vendor/headlamp/<version>/ (run it only when bumping HEADLAMP_VERSION: it needs
#        network, and the files it writes go into git). It never touches a node or a
#        cluster.
#
# There is no runtime plugin to build: the KubeOS pages are compiled into the frontend
# fork (deploy/frontend/README.md) and consumed from the vendored frontend layer.
set -eu

log() { printf 'build-binary: %s\n' "$*"; }
die() { printf 'build-binary: ERROR: %s\n' "$*" >&2; exit 1; }

HERE=$(cd "$(dirname "$0")" && pwd)
REPO=$(cd "$HERE/../.." && pwd)
OUT=$REPO/release
CACHE=$OUT/.cache

# One edit per bump. Digests and file names from:
#   docker manifest inspect ghcr.io/headlamp-k8s/headlamp:v0.46.0   (amd64 image)
#   docker manifest inspect ghcr.io/headlamp-k8s/headlamp@sha256:<that digest>
# Layer 1 = the only file in it is headlamp/headlamp-server.
# Layer 2 = headlamp/frontend/ (index.html plus the built assets). For the KubeOS build this
# is not an upstream layer: it is the frontend built from the fork, rebuilt and repackaged
# first (deploy/frontend/README.md), and the digest is the sha256 of that frontend.tgz. On a
# bump, pass the rebuilt tarball as FRONTEND_TGZ with --vendor and this digest is set from it.
HEADLAMP_VERSION=${HEADLAMP_VERSION:-v0.46.0}
IMAGE_REPO=${IMAGE_REPO:-headlamp-k8s/headlamp}
BINARY_LAYER=${BINARY_LAYER:-sha256:f745ef7900f22b212a50bd446fb6a1a180457b1ddc1b80116e1e223295eb4a16}
FRONTEND_LAYER=${FRONTEND_LAYER:-sha256:8ccafdfda3b0c34a173eda82ff18d4c2c9bd5071e6c5525f7031e46c6e6b5f56}
VENDOR_DIR=$REPO/vendor/headlamp/$HEADLAMP_VERSION

# auto   = vendored files if present, ghcr.io otherwise (the normal build)
# online = always ghcr.io, ignores vendor/ (use when the version is not vendored yet)
# vendor = fetch the binary layer from ghcr.io, take the fork frontend from FRONTEND_TGZ,
#          then write both into vendor/ (the upstream bump path; see deploy/frontend/README.md)
MODE=auto
while [ $# -gt 0 ]; do
    case $1 in
        --online) MODE=online; shift ;;
        --vendor) MODE=vendor; shift ;;
        -h | --help)
            sed -n '2,26p' "$0" | sed 's/^# \{0,1\}//'
            exit 0
            ;;
        *) die "unknown argument: $1 (try --help)" ;;
    esac
done

retry() { # retry <attempts> <command...>
    attempts=$1; shift; i=1
    until "$@"; do
        if [ "$i" -ge "$attempts" ]; then return 1; fi
        log "attempt $i failed, retrying in 5s"
        i=$((i + 1)); sleep 5
    done
}

pull_token() {
    curl -fsS "https://ghcr.io/token?service=ghcr.io&scope=repository:${IMAGE_REPO}:pull" |
        sed -n 's/.*"token":"\([^"]*\)".*/\1/p'
}

verify() { # verify <file> <wanted-sha256>
    got=$(sha256sum "$1" | cut -d' ' -f1)
    [ "$got" = "$2" ] || die "digest mismatch for $1 (got $got, want $2)"
}

fetch_layer() { # fetch_layer <digest> <file>
    digest=$1; file=$2; want=${digest#sha256:}
    name=$(basename "$file")

    # Vendored first: this is what makes a fresh clone build with no network at all.
    if [ "$MODE" != online ] && [ -f "$VENDOR_DIR/$name" ]; then
        verify "$VENDOR_DIR/$name" "$want"
        cp -f "$VENDOR_DIR/$name" "$file"
        log "using vendored $name (offline, digest verified)"
        return 0
    fi
    [ "$MODE" = auto ] &&
        log "no vendored $name for $HEADLAMP_VERSION, falling back to ghcr.io (a vendored build needs vendor/headlamp/$HEADLAMP_VERSION/)"

    if [ -f "$file" ]; then
        if [ "$(sha256sum "$file" | cut -d' ' -f1)" = "$want" ]; then
            log "cached $file"
            return 0
        fi
        log "$file does not match its digest, downloading again"
        rm -f "$file"
    fi
    command -v curl >/dev/null 2>&1 || die "curl is needed to fetch layers from ghcr.io (or vendor/ them)"
    token=$(pull_token)
    [ -n "${token:-}" ] || die "no pull token for $IMAGE_REPO (network or registry change?)"
    retry 4 curl -fsSL -H "Authorization: Bearer $token" \
        "https://ghcr.io/v2/${IMAGE_REPO}/blobs/${digest}" -o "$file" ||
        die "download failed for $digest"
    verify "$file" "$want"
    log "downloaded and verified ${want} ($(du -h "$file" | cut -f1))"
}

# ---- inputs -------------------------------------------------------------
# The release name stays 0.1.0; the package version is in debian/changelog.
VERSION=${VERSION:-0.1.0}
NAME=kubeos-dashboard-${VERSION}-linux-amd64
STAGE=$OUT/$NAME

# The tarballs live on the `vendor` branch; put them in vendor/ before anything reads them.
sh "$REPO/scripts/vendor-fetch.sh"

mkdir -p "$CACHE"
if [ "$MODE" = vendor ]; then
    [ -n "${FRONTEND_TGZ:-}" ] ||
        die "--vendor needs the fork's built frontend: FRONTEND_TGZ=/path/to/frontend.tgz (see deploy/frontend/README.md)"
    [ -s "$FRONTEND_TGZ" ] || die "FRONTEND_TGZ=$FRONTEND_TGZ is missing or empty"
fi
fetch_layer "$BINARY_LAYER" "$CACHE/headlamp-server.tgz"
if [ "$MODE" = vendor ]; then
    cp -f "$FRONTEND_TGZ" "$CACHE/frontend.tgz"
    FRONTEND_LAYER=sha256:$(sha256sum "$CACHE/frontend.tgz" | cut -d' ' -f1)
    log "using fork frontend $FRONTEND_TGZ ($FRONTEND_LAYER)"
else
    fetch_layer "$FRONTEND_LAYER" "$CACHE/frontend.tgz"
fi

# ---- vendor -------------------------------------------------------------
# Only on the bump path. Everything written here is meant to be committed: it is what
# lets the next person build without ghcr.io.
if [ "$MODE" = vendor ]; then
    mkdir -p "$VENDOR_DIR"
    cp -f "$CACHE/headlamp-server.tgz" "$CACHE/frontend.tgz" "$VENDOR_DIR/"
    ( cd "$VENDOR_DIR" && sha256sum headlamp-server.tgz frontend.tgz > SHA256SUMS )
    {
        printf '# Vendored Headlamp %s (KubeOS fork)\n\n' "$HEADLAMP_VERSION"
        printf 'Source: `headlamp-server` from `ghcr.io/%s:%s` (linux/amd64 manifest);\n' "$IMAGE_REPO" "$HEADLAMP_VERSION"
        printf '`frontend.tgz` is built from the KubeOS fork.\n'
        printf '\n'
        printf '| file | contents | digest |\n|---|---|---|\n'
        printf '| `headlamp-server.tgz` | `headlamp/headlamp-server` (static Go binary), **upstream, unmodified** | `%s` |\n' "$BINARY_LAYER"
        printf '| `frontend.tgz` | `headlamp/frontend/` (built UI), **built from the KubeOS fork** | `%s` |\n\n' "$FRONTEND_LAYER"
        printf 'Upstream is Apache-2.0: see `LICENSE` and `NOTICE` in the repository root.\n'
        printf 'The digests above are re-verified on every build, so a swapped file cannot ship.\n\n'
        printf '**The frontend is no longer upstream'"'"'s.** It is built from a clone of the pinned tag with\n'
        printf '`deploy/frontend/patches/` applied (the KubeOS pages, compiled into the app with no runtime\n'
        printf 'plugin), then packaged as `headlamp/frontend/` and vendored here. The patch set is the record\n'
        printf 'of what changed; `deploy/frontend/README.md` explains the build. The Go server binary stays\n'
        printf 'byte-identical to upstream.\n\n'
        printf '**Branding overlay (2026-12-13).** On top of the fork, `deploy/binary/brand-frontend.py`\n'
        printf 'rewrites the *extracted* frontend after the digest check - Headlamp'"'"'s three-dot loading\n'
        printf 'splash is removed, and its favicon set / `manifest.json` / description meta become\n'
        printf 'KubeOS'"'"'s (`deploy/branding/`).\n'
        printf 'This is deliberate: the browser fetches the splash and the tab icon before the app'"'"'s scripts\n'
        printf 'run, and there is no runtime plugin to override them. The overlay asserts its upstream\n'
        printf 'anchors, so a Headlamp upgrade fails the build instead of silently shipping Headlamp branding.\n\n'
        printf '**Product name (2026-12-14).** The fork'"'"'s `app/app-build-manifest.json` carries\n'
        printf '`"product": { "productName": "KubeOS" }`, which is upstream'"'"'s own mechanism for a product\n'
        printf 'build: it sets `REACT_APP_HEADLAMP_PRODUCT_NAME` at build time, so the document title and the\n'
        printf 'About dialog say KubeOS without a runtime DOM rewrite.\n'
    } > "$VENDOR_DIR/README.md"
    log "vendored both layers into $VENDOR_DIR"
    log "now commit them to the 'vendor' branch (dev/main must not carry them):"
    log "  git checkout vendor && git add -f vendor/headlamp vendor/release && git commit -m 'vendor: <version>' && git push --force origin vendor"
fi

# ---- assemble -----------------------------------------------------------
log "assembling $NAME"
rm -rf "$STAGE"
mkdir -p "$STAGE/bin" "$STAGE/share/frontend" \
    "$STAGE/systemd" "$STAGE/console" "$STAGE/nfs" "$STAGE/lvm"

TMP=$CACHE/extract
rm -rf "$TMP"; mkdir -p "$TMP"
tar -xzf "$CACHE/headlamp-server.tgz" -C "$TMP"
tar -xzf "$CACHE/frontend.tgz" -C "$TMP"
[ -x "$TMP/headlamp/headlamp-server" ] || die "the binary layer did not contain headlamp/headlamp-server"
[ -s "$TMP/headlamp/frontend/index.html" ] || die "the frontend layer did not contain headlamp/frontend/index.html"

cp "$TMP/headlamp/headlamp-server" "$STAGE/bin/headlamp-server"
chmod 0755 "$STAGE/bin/headlamp-server"
# The --version wrapper: the vendored binary prints "Headlamp", and that string cannot be
# patched safely (it is also Go type names such as HeadlampConfig). install.sh puts this in
# front of the real binary as kubeos-dashboard-server, and the real one becomes
# headlamp-server.real; the process name in the journal is then KubeOS's too.
cp "$HERE/kubeos-dashboard-server.sh" "$STAGE/bin/kubeos-dashboard-server"
chmod 0755 "$STAGE/bin/kubeos-dashboard-server"
cp -a "$TMP/headlamp/frontend/." "$STAGE/share/frontend/"
# Branding overlay: Headlamp's three-dot splash and its favicon set are fetched BEFORE the
# app's scripts run, so they are replaced here, on the extracted frontend, and nowhere else
# (deploy/branding/, brand-frontend.py).
python3 "$HERE/brand-frontend.py" "$STAGE/share/frontend" || die "the branding overlay failed"

cp "$HERE/install.sh" "$HERE/uninstall.sh" "$STAGE/"
cp "$HERE/kubeos-dashboard.service" "$HERE/kubeos-dashboard.env.example" "$STAGE/systemd/"
cp "$HERE/kubeos-console.service" "$HERE/kubeos-dashboard-auth.service" "$STAGE/systemd/"
# The login gateway: asks for this node's password before Headlamp, which has no login of
# its own. It sits on the public port, so it is part of the release, not of the node.
cp "$HERE/authproxy.py" "$STAGE/authproxy.py"
chmod 0755 "$STAGE/authproxy.py"

# kubeos-trust-ca: the "why is https not secure" helper (install.sh puts it in /usr/bin).
cp "$HERE/trustca.sh" "$STAGE/trustca.sh"
chmod 0755 "$STAGE/trustca.sh"
# The host console: the node's own PTY over TLS, so the Shell button creates no Pod.
cp "$HERE/console.py" "$STAGE/console/console.py"
chmod 0644 "$STAGE/console/console.py"
# The NFS controller: NFSExport objects -> mount + PV/PVC + status (no Pod).
cp -a "$HERE/../nfs/." "$STAGE/nfs/"
# The LVM controller: LVMVolumeGroup / LVMThinPool objects -> pvcreate/vgcreate/lvcreate.
cp -a "$HERE/../lvm/." "$STAGE/lvm/"
cp "$HERE/README.md" "$STAGE/"
chmod 0755 "$STAGE/install.sh" "$STAGE/uninstall.sh"
# We redistribute upstream's binary, so upstream's licence and notice travel with it.
for f in LICENSE NOTICE LICENSE.headlamp; do
    [ -f "$REPO/$f" ] || die "missing $f - it must ship with the vendored upstream binary"
    cp "$REPO/$f" "$STAGE/$f"
done

{
    printf 'name: kubeos-dashboard\n'
    printf 'version: %s\n' "$VERSION"
    printf 'headlamp: %s\n' "$HEADLAMP_VERSION"
    printf 'image: ghcr.io/%s:%s\n' "$IMAGE_REPO" "$HEADLAMP_VERSION"
    printf 'binary-layer: %s\n' "$BINARY_LAYER"
    printf 'frontend-layer: %s\n' "$FRONTEND_LAYER"
    printf 'upstream-license: Apache-2.0\n'
    printf 'upstream-server-unmodified: yes\n'
    printf 'frontend: kubeos-fork\n'
    printf 'build-date: %s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)"
} > "$STAGE/VERSION"

( cd "$STAGE" && find . -type f ! -name sha256sums.txt | sort | xargs sha256sum > sha256sums.txt )

# ---- verify the artifact without docker ---------------------------------
"$STAGE/bin/headlamp-server" --version 2>&1 | head -3 | sed 's/^/build-binary:    /' || true
FILES=$(find "$STAGE" -type f | wc -l)
SIZE=$(du -sh "$STAGE" | cut -f1)

rm -f "$OUT/$NAME.tar.gz"
tar -czf "$OUT/$NAME.tar.gz" -C "$OUT" "$NAME"
log "release: $OUT/$NAME.tar.gz"
log "  unpacked $SIZE, $FILES files, $(du -h "$OUT/$NAME.tar.gz" | cut -f1) compressed"
log "  sha256: $(sha256sum "$OUT/$NAME.tar.gz" | cut -d' ' -f1)"
log "install on a node with: tar -xzf $NAME.tar.gz && cd $NAME && ./install.sh --kubeconfig /etc/kubernetes/admin.conf"
