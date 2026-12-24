# KubeOS Dashboard

The web dashboard for **KubeOS**, built on [Headlamp](https://headlamp.dev/).

This repository holds only the KubeOS-specific layer:

| Path | What it is |
|---|---|
| `deploy/frontend/` | Headlamp frontend fork: patches for branding, NFS, Join Cluster, node removal/notice, Node Health, Helm, Rebalance, Snapshots and Notifications; Disks (LVM/LVM-Thin) is in the vendored `frontend.tgz` but its patch was never generated (`deploy/frontend/README.md`) |
| `deploy/binary/` | the host release: gateway, console, installer, `kubeos-trust-ca` |
| `vendor/headlamp/` | upstream's server binary and the fork's built frontend, vendored by digest **on the `vendor` branch** (see below) |

Nothing here modifies Headlamp's Go server: the binary is upstream's, unmodified. The
frontend is built from a fork: most changes are the patch set in `deploy/frontend/`, with the
branding overlay applied at package time (`deploy/binary/brand-frontend.py`) and the Disks
change currently only in the vendored layer (`deploy/frontend/README.md`). KubeOS delivers the
dashboard as a **host service** (a static binary + systemd units), because a KubeOS node runs
its control plane as host services and keeps no base Pods. All KubeOS pages are compiled into
the frontend fork; no runtime plugin is loaded.

## Branches

`dev` is the default branch and the only branch that receives work. `main` is a
release mirror, updated only when its maintainer asks for it by fast-forwarding
it to `dev`. Nothing is committed to `main` directly and nothing is pushed to
it automatically.

## Attribution

Based on Headlamp, Copyright The Kubernetes Authors, Apache-2.0. Headlamp is a
CNCF sandbox project; KubeOS is not affiliated with or endorsed by CNCF, the
Kubernetes project, or the Headlamp maintainers. See `NOTICE`.

## Versions that must move together

| Component | Pinned to | Why |
|---|---|---|
| Headlamp server binary | `v0.46.0` | `HEADLAMP_VERSION` in `deploy/binary/build-binary.sh`, verified by layer digest |
| Frontend fork | built from `v0.46.0` | `deploy/frontend/patches/`, rebuilt and vendored as `frontend.tgz` |

Bump it in one commit, then re-check that the theme still applies.

## Build

```sh
deploy/binary/build-binary.sh   # -> release/kubeos-dashboard-<v>-linux-amd64.tar.gz
```

The KubeOS pages are compiled into the frontend fork, so there is no runtime plugin to build
and no Node toolchain is needed for the release.

## Deploy as a binary (systemd, no container)

**Step by step from `git clone` to a running service: [`BUILD.md`](BUILD.md).** The short version
follows here.

The dashboard also ships as a **host service**: a static `headlamp-server` binary, the
built frontend (with the KubeOS pages compiled in), a systemd unit and an installer - no
container runtime, no Pod. This is the form KubeOS itself uses, because the node runs its
control plane as host services and keeps no base Pods.

```sh
deploy/binary/build-binary.sh                 # -> release/kubeos-dashboard-<v>-linux-amd64.tar.gz
```

On the node:

```sh
tar -xzf kubeos-dashboard-0.1.0-linux-amd64.tar.gz && cd kubeos-dashboard-0.1.0-linux-amd64
./install.sh --kubeconfig /etc/kubernetes/admin.conf
```

`build-binary.sh` needs only tar and sha256sum, and **no network**: the two pieces it
assembles - the static `headlamp-server` and the built frontend - are vendored in
[`vendor/headlamp/`](vendor/README.md), verified against their pinned digests on every build.
The three large binaries live on the **`vendor` branch**, not on `dev`/`main` (git history is
append-only, so a tarball committed to a normal branch would add a blob on every release);
`scripts/vendor-fetch.sh` puts them in the working tree from that branch, and both
`build-binary.sh` and `debian/rules` call it.
So a clone of this repository produces a deployable dashboard with no docker, no Go, no Node
and no registry account. Upstream publishes no standalone server binary, and compiling
Headlamp needs Go 1.26, so reusing the released binary keeps us on upstream's exact build;
vendoring it keeps that from turning into a dependency on `ghcr.io`. Upstream's `LICENSE` and
`NOTICE` travel in the tarball, since it redistributes upstream's binary.

Two things the installer handles that are easy to get wrong:

- **The cluster id is the kubeconfig context name.** Headlamp builds every URL as
  `/c/<context>/...`, so the installer renames the context in its *copy* of the kubeconfig
  to `main` - the same id the in-cluster deployment used, so existing links keep working.
- **`--app-name=KubeOS`** comes from the backend flag, so the page title carries the KubeOS
  name without any DOM rewriting.

Everything else lives in [`deploy/binary/README.md`](deploy/binary/README.md): layout,
options (`--port`, `--san`, `--tls-cert/--tls-key`), the shared-identity model, and the
unit's hardening.

## Cluster usage metrics

The CPU and memory cards need the `metrics.k8s.io` API, which Kubernetes does not
provide by itself. Without a metrics server they quietly show capacity instead of
usage. See `deploy/metrics-server/` for the pinned metrics-server, why it needs
`--kubelet-insecure-tls` on KubeOS, and how to side-load the image offline:

```sh
kubectl apply -f deploy/metrics-server/components.yaml
```

## Node controls (top bar)

Three buttons sit in Headlamp's top bar, left of the settings and user icons:
**Restart**, **Power off** and **Shell**. They act on the node, not on a resource, so
they are reachable from every page. **No button creates a Pod** (AGENTS.md §0.1): all three go
through `kubeos-console.service`, the root service on the node (`deploy/binary/console.py`,
python3 standard library only), reachable only through the gateway's `/console-api/*` proxy on
the dashboard's own origin. The browser never opens a second port or certificate.

- **Restart / Power off** are a plain confirmation (user decision 2026-11-12): the dialog spells
  out the consequence, and Power off stays the red button. The page `POST`s to
  `/console-api/action/restart` or `/action/poweroff`; the console answers 202 and then runs
  `systemctl reboot` / `systemctl poweroff` on the host in a detached session, so the reply
  reaches the browser before the network goes down. A repeat click within 120 s is refused
  (`already running`). Nothing is created in the cluster, so a node that goes down mid-request
  leaves no debris.
- **Shell** opens a terminal activity backed by a WebSocket to `/console-api/ws`; the console
  runs a PTY as root on the node and the gateway forwards it. The token is the per-machine
  Secret `kubeos-system/kubeos-console-token`, read through the API the dashboard already
  proxies; the console only accepts it from the gateway. Closing the terminal ends the PTY; a
  page refresh can reattach to the same session. Honest limit: anyone who can read that Secret
  can open a root shell, but the dashboard's kubeconfig is cluster-admin, so that is the same
  set of people. `--console-port <n>` moves the port, `--no-console` leaves it out.

`?view=exec&container=<c>` deep links are **not** used for the shell: on Headlamp
v0.46.0 they crash the page (React "maximum update depth exceeded") because `PodDetails`
auto-launches the terminal from an effect whose guard resets when the activity takes over
the screen. The button calls `Activity.launch()` with `CommonComponents.Terminal`
directly, the same path the Pod page's own "Terminal / Exec" button takes.

## Authentication

The dashboard is a **host service**, not an in-cluster deployment: `kubeos-dashboard-auth`
(the gateway) listens on `30443` with TLS and a **login page**, and `kubeos-dashboard`
(Headlamp) listens on loopback behind it. There is no unauthenticated dashboard and no
NodePort.

- **The sign-in name** is the administrator's email address the KubeOS installer collected
  (`/etc/kubeos/admin-email`, the same address the node sends its alerts to). It is typed by
  the person signing in - the page never shows it - and the password is the node's own root
  password, checked against `/etc/shadow`. `root` is not a sign-in name; a node with no
  address set (installed before the installer required one) falls back to it, or it could not
  be signed into at all.
- **Forgot the address?** After a failed sign-in the page offers **Forgot Email?**, which asks
  for the node's root password only. A correct password signs the owner in and shows the
  address before the dashboard, so the next sign-in uses the email. The password itself cannot
  be recovered - a lost password means reinstalling the node.
- **The Log in button** steps away from the pointer while either field is empty, so the form
  cannot be submitted blank. It settles as soon as both fields have content, and the behaviour
  is off for touch devices, keyboard users and `prefers-reduced-motion`.
- **The browser** signs in on the gateway; the session is a signed, `HttpOnly`, `Secure`,
  `SameSite=Strict` cookie with a 12-hour expiry, and logging out revokes it on the server.
- **The gateway** proxies `/console-api/*` to `kubeos-console` on `127.0.0.1:30444`; the
  console token is a per-machine secret (`kubeos-system/kubeos-console-token`) and the
  console is loopback-only.
- **The dashboard's kubeconfig** (`/etc/kubeos-dashboard/kubeconfig`) is the identity
  Headlamp uses to talk to the API; `install.sh` writes it from the node's admin kubeconfig
  (or the join string's handover kubeconfig on a worker). It is cluster-admin because the
  dashboard shows everything; the gateway login is what protects it.
- **The console** runs as root on the node for the Shell button and the node actions; it is
  reachable only through the gateway, never on the LAN.

`install.sh` sets all of this up; there is no Helm chart to install.

## Known limits

- **Terminal colours**: the KubeOS console palette is an installer UI palette
  (index 7 is the panel background, index 0 is body text). It does not map onto
  ANSI semantics, where black must be dark; copying it verbatim would make
  `\e[30m` render light. Terminals therefore keep Headlamp's auto-selected ANSI
  palette.
