# Running the KubeOS dashboard as a binary (systemd, no container)

KubeOS runs its control plane as host services and keeps no base Pods, so the dashboard
ships as a **binary plus a systemd unit**, not as a container image. This directory holds
everything needed to produce and install that form of it.

## Build the release

```sh
deploy/binary/build-binary.sh
```

That writes `release/kubeos-dashboard-<version>-linux-amd64.tar.gz` (~50 MB compressed,
~125 MB unpacked) and prints its sha256.

**The build needs no network.** The two pieces it assembles - Headlamp's static
`headlamp-server` and the frontend built from the KubeOS fork - are **vendored in this
repository** on the `vendor` branch (not on `dev`/`main`: a tarball on a normal branch adds a
blob on every release). `scripts/vendor-fetch.sh` puts them under `vendor/headlamp/<version>/`
from that branch, and every build re-verifies them against the pinned digests before restoring
anything from them. So a clone of this repository builds a
working dashboard with no docker, no Go, no Node, no registry account and no `ghcr.io`.
A single modified byte in a vendored file stops the build with the expected and actual
digest (`vendor/README.md` explains the provenance and the licence).

There is no runtime plugin to build: the KubeOS pages are compiled into the frontend fork
(`deploy/frontend/README.md`) and shipped in the vendored frontend layer, so building the release
needs no Node toolchain.

Why not compile it ourselves: upstream Headlamp needs Go 1.26, and upstream publishes no
standalone server binary - only Electron desktop builds. Reusing the static binary from
the release image keeps us on upstream's exact build instead of maintaining a Go
toolchain, and the digest pin makes the content auditable.

### Bumping Headlamp

```sh
HEADLAMP_VERSION=vX.Y.Z \
BINARY_LAYER=sha256:… FRONTEND_TGZ=/path/to/rebuilt/frontend.tgz \
  deploy/binary/build-binary.sh --vendor
```

`--vendor` fetches the `headlamp-server` layer from `ghcr.io`, takes the fork's rebuilt frontend
from `FRONTEND_TGZ` (which sets `FRONTEND_LAYER` to its sha256), and rewrites
`vendor/headlamp/<version>/` (the two layer files, `SHA256SUMS`, `README.md`). Commit that
directory with the digest change. `--online` ignores `vendor/` and only fetches the server
binary - useful to check that a new version downloads at all before committing 52 MB to git.

The frontend is the exception: it is built from the KubeOS fork, not pulled from
`ghcr.io`. On a Headlamp bump, rebuild the fork against the new tag
(`deploy/frontend/README.md`) and pass the repackaged `frontend.tgz` as `FRONTEND_TGZ`.

The tarball also ships upstream's `LICENSE` and `NOTICE`, because it redistributes
upstream's binary; `VERSION` inside the release records the release version, the upstream
Headlamp version and image, both layer digests, the upstream licence and unmodified flags, and
the build date.

## Install on a node

```sh
tar -xzf kubeos-dashboard-0.1.0-linux-amd64.tar.gz
cd kubeos-dashboard-0.1.0-linux-amd64
./install.sh --kubeconfig /etc/kubernetes/admin.conf
```

Then open `https://<node-ip>:30443/`. The certificate is self-signed unless you pass
`--tls-cert/--tls-key`, so the browser warns once. Sign in with the administrator's email
address (the one the KubeOS installer collected in `/etc/kubeos/admin-email`) and the node's
root password; `root` is accepted as well, and any account in the `sudo` group keeps working.

`install.sh` creates the unprivileged `kubeos-dashboard` user, copies the files, writes
`/etc/default/kubeos-dashboard` with the flags, installs the unit, enables and starts it,
and waits for a real HTTP 200 before reporting success. It is also the upgrade path: run
it again from a newer release.

Useful options: `--port` (default 30443), `--san 'IP:10.0.0.5'` to add a name to the
generated certificate, `--no-start`. `./uninstall.sh [--purge]` reverses it.

## What runs, and with which identity

```
/usr/lib/kubeos-dashboard/headlamp-server     static Go binary, ~90 MB
/usr/share/kubeos-dashboard/frontend/         Headlamp's built frontend (KubeOS pages compiled in)
/etc/kubeos-dashboard/kubeconfig              the identity the server proxies with
/etc/kubeos-dashboard/tls.{crt,key}           HTTPS
/etc/default/kubeos-dashboard                 flags: port, paths, --app-name=KubeOS
/var/lib/kubeos-dashboard/                    writable HOME for the server
```

`headlamp-server` is started with `--kubeconfig`, so **every user shares one identity**:
whatever the kubeconfig is allowed to do, the dashboard can do. That is the same model as
the container deployment's `unsafeUseServiceAccountToken`, and it is why the kubeconfig
should be a dedicated, scoped credential rather than `admin.conf` in production. Headlamp has
no login of its own, so `install.sh` puts the `kubeos-dashboard-auth` gateway in front of it
(the administrator's email or `root`, with the node's root password; `--no-login` turns this
off). The gateway owns the public port and Headlamp listens on loopback behind it; the console
is reached through the gateway's `/console-api/*` proxy.

The unit runs with `NoNewPrivileges`, `ProtectSystem=strict`, `ProtectHome` and a single
writable path (`/var/lib/kubeos-dashboard`). It listens on a high port, so it needs no
capabilities.

## What the pages need from the cluster

The KubeOS pages call the same Kubernetes API a `kubectl` user would, through the dashboard's
kubeconfig: workloads, nodes, persistent volumes and storage classes, and the KubeOS objects
(`NFSExport`, `LVMVolumeGroup`, `LVMThinPool`, node-removal annotations). Restart, Power off and
Shell go through `kubeos-console.service` on the node via the gateway's `/console-api/*` proxy,
using the per-machine Secret `kubeos-system/kubeos-console-token` - no Pods are created.

The binary therefore needs an identity with cluster-admin-equivalent rights. That grant belongs
to the KubeOS side, not here.
