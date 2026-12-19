# vendor/ - the vendored pieces, committed so the build needs no network

`kubeos-dashboard` does not compile Headlamp's Go server and does not download anything at
build time. The two pieces this product ships are **committed on the `vendor` branch** and every
build re-verifies them against the digests pinned in `deploy/binary/build-binary.sh`: the server
binary is upstream's, byte for byte; the frontend is built from the KubeOS fork
(`deploy/frontend/README.md`).

**Why a branch and not `dev`/`main`:** git history is append-only. A tarball committed to a
normal branch adds a new blob on every release while the old one stays in every earlier commit,
so "only one version in history" needed a full history rewrite each time (that happened for
0.1.0-44 and 0.1.0-47, and it forced `main` to be rewritten too). The `vendor` branch is a
single orphan commit that is rewritten per release, so it always has exactly one version of each
file and nothing accumulates. `dev`/`main` carry no large blobs at all; the three paths are
gitignored there, and `scripts/vendor-fetch.sh` materialises them from the branch (a normal
clone already has it, so the build still needs no network).

```
vendor/headlamp/v0.46.0/          (the .tgz files are on the `vendor` branch)
├── headlamp-server.tgz   40 MB   the image layer whose only file is headlamp/headlamp-server
├── frontend.tgz          12 MB   headlamp/frontend/ (the UI, built from the KubeOS fork)
├── SHA256SUMS                    sha256 of the two files above (committed on dev)
└── README.md                     provenance, written by build-binary.sh --vendor (on dev)

vendor/release/                   (the .tar.gz is on the `vendor` branch)
├── kubeos-dashboard-0.1.0-linux-amd64.tar.gz   the release the deb ships
├── RELEASE  SHA256                its name and checksum (committed on dev)
```

## Why commit 52 MB of binaries

Because the product must be buildable from this repository alone. Before this directory
existed, `deploy/binary/build-binary.sh` had to reach `ghcr.io/headlamp-k8s/headlamp` to fetch
the server binary - a network dependency on someone else's registry for a build that otherwise
needs nothing but `tar` and `sha256sum`. With it vendored (and the fork's frontend built once
and vendored next to it):

```sh
git clone https://github.com/skmdab/kubeos-dashboard && cd kubeos-dashboard
deploy/binary/build-binary.sh          # no docker, no Go, no Node, no registry, no network
# -> release/kubeos-dashboard-0.1.0-linux-amd64.tar.gz
```

That is the whole point: clone, one command, a deployable dashboard.

The cost is repository size (1.3 MB of our own code, 52 MB of vendored binaries). It is a
deliberate trade, taken 2026-11-11 after the alternative - a GitHub release asset - was
rejected because it would still make "having the dashboard" depend on downloading something.

## What is vendored, and what is not

Only the two pieces a host install needs. The upstream image is not vendored and not used:
its base OS, its 52 MB `chown` layer that duplicates the same two paths, and its bundled
plugins all stay out. We do not re-package upstream's image; we take two file trees out of
it.

## Provenance and licence

- Upstream: **Headlamp** <https://github.com/kubernetes-sigs/headlamp>, version **v0.46.0**,
  image `ghcr.io/headlamp-k8s/headlamp:v0.46.0` (linux/amd64) for `headlamp-server.tgz`.
- Licence: **Apache-2.0**. `LICENSE` and `NOTICE` in the repository root carry the attribution,
  and both are copied into every release tarball, because the tarball redistributes upstream's
  binary.
- `headlamp-server.tgz` is **unmodified** upstream. Not "roughly upstream" - the same bytes:
  its layer digest in `deploy/binary/build-binary.sh` is the sha256 of the file, and the build
  refuses any file that does not match.
- `frontend.tgz` is **not** upstream's: it is built from a clone of the pinned tag with
  `deploy/frontend/patches/` applied (the KubeOS pages, compiled in with no runtime plugin).
  Its digest is the sha256 of that build, so the same check still proves the file is the one
  that was tested.

Verify by hand at any time:

```sh
cd vendor/headlamp/v0.46.0 && sha256sum -c SHA256SUMS
```

Expect:

```
headlamp-server.tgz: OK
frontend.tgz: OK
```

The build performs exactly this check before it uses them, so a truncated clone, a corrupted
file, or a digest that was edited without re-vendoring fails loudly instead of shipping.

## Bumping Headlamp

```sh
HEADLAMP_VERSION=vX.Y.Z \
BINARY_LAYER=sha256:… FRONTEND_TGZ=/path/to/rebuilt/frontend.tgz \
  deploy/binary/build-binary.sh --vendor
```

Read the server-binary layer digest from the new image's manifest, and rebuild the fork
against the new tag first (`deploy/frontend/README.md`) to get `FRONTEND_TGZ`:

```sh
docker manifest inspect ghcr.io/headlamp-k8s/headlamp:vX.Y.Z            # pick the amd64 digest
docker manifest inspect ghcr.io/headlamp-k8s/headlamp@sha256:<that>     # its two layer digests
```

Then commit the small files (`SHA256SUMS`, `README.md`, the digest change in the script) on
`dev`, and put the new tarballs on the `vendor` branch with one commit:

```sh
git checkout vendor
cp <new tarballs> vendor/headlamp/vX.Y.Z/ vendor/release/
git add -f vendor/headlamp vendor/release
git commit --amend --no-edit          # the branch is always ONE commit
git push --force origin vendor
git checkout dev
```

The old version directory can be dropped in the same rewrite; keeping two versions doubles the
repository size for nothing.

## Why not git LFS

GitHub accepts these files as ordinary blobs (each is under 100 MB), and LFS would put the
same dependency back in the build - an LFS server, `git lfs pull`, credentials - which is
precisely what vendoring removes. Plain files also mean `git archive` and a tarball download
of the repository both produce a buildable tree.

## If you specifically want Headlamp out of this product

Vendoring makes the build self-contained; it does not make the dashboard our own code. Upstream
Headlamp is still the great majority of what runs (see `MEMORY.md` for the inventory: the
KubeOS pages are a few thousand lines in the frontend fork, upstream supplies the server and
the generic Kubernetes UI). Replacing it means writing and maintaining a dashboard server and
UI of our own - a different, much larger decision, deliberately not taken here.
