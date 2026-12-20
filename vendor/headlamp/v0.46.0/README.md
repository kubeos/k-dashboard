# Vendored Headlamp v0.46.0 (KubeOS fork)

Source: `headlamp-server` from `ghcr.io/headlamp-k8s/headlamp:v0.46.0` (linux/amd64 manifest);
`frontend.tgz` is built from the KubeOS fork.

| file | contents | digest |
|---|---|---|
| `headlamp-server.tgz` | `headlamp/headlamp-server` (static Go binary), **upstream, unmodified** | `sha256:f745ef7900f22b212a50bd446fb6a1a180457b1ddc1b80116e1e223295eb4a16` |
| `frontend.tgz` | `headlamp/frontend/` (built UI), **built from the KubeOS fork** | `sha256:8ccafdfda3b0c34a173eda82ff18d4c2c9bd5071e6c5525f7031e46c6e6b5f56` |

Upstream is Apache-2.0: see `LICENSE` and `NOTICE` in the repository root.
The digests above are re-verified on every build, so a swapped file cannot ship.

**The frontend is no longer upstream's.** It is built from a clone of the pinned tag with
`deploy/frontend/patches/` applied (the KubeOS pages, compiled into the app with no runtime
plugin), then packaged as `headlamp/frontend/` and vendored here. The patch set is the record
of what changed; `deploy/frontend/README.md` explains the build. The Go server binary stays
byte-identical to upstream.

**Branding overlay (2026-12-13).** On top of the fork, `deploy/binary/brand-frontend.py`
rewrites the *extracted* frontend after the digest check - Headlamp's three-dot loading
splash is removed, and its favicon set / `manifest.json` / description meta become
KubeOS's (`deploy/branding/`).
This is deliberate: the browser fetches the splash and the tab icon before the app's scripts
run, and there is no runtime plugin to override them. The overlay asserts its upstream
anchors, so a Headlamp upgrade fails the build instead of silently shipping Headlamp branding.

**Product name (2026-12-14).** The fork's `app/app-build-manifest.json` carries
`"product": { "productName": "KubeOS" }`, which is upstream's own mechanism for a product
build: it sets `REACT_APP_HEADLAMP_PRODUCT_NAME` at build time, so the document title and the
About dialog say KubeOS without a runtime DOM rewrite.
