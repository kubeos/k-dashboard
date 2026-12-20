# KubeOS frontend fork (Headlamp v0.46.0)

The KubeOS pages and branding are built **into Headlamp's own frontend** instead of being
loaded as a runtime plugin, so they are part of the app. This directory holds the fork as a
patch set: the upstream source stays pristine, and the build applies these patches. Every
KubeOS page is built in; the runtime plugin has been removed from the repository and the
release.

## Why a fork

The plugin had real failure modes we hit in production: `Failed to load plugins`, the
splash waiting on a runtime bundle, deep links not mounting, cache workarounds. Built-in
pages remove that whole class: one bundle, one version, no runtime plugin load. The plugin
itself was dropped from the release in `0.1.0-46` (`kubeos/` is deleted; the server gets
`--plugins-dir=` and `--user-plugins-dir=`, so it scans no plugin directory at all).

The trade-off is honest: we now own a frontend fork, so upstream Headlamp updates need
rebasing. That is the price of the stability.

## How the build uses it

1. Clone upstream at the pinned tag:
   `git clone --depth 1 --branch v0.46.0 https://github.com/kubernetes-sigs/headlamp`
2. Apply every patch in `patches/` in order:
   `git -C headlamp apply ../deploy/frontend/patches/*.patch`
3. Generate the logo resources (they are not in a patch — see below):
   `python3 deploy/frontend/make-logo-svg.py headlamp/frontend/src/resources`
4. Build the frontend:
   `cd headlamp/frontend && npm ci && npm run build`
5. Package `headlamp/frontend/build/` as `headlamp/frontend/` in `frontend.tgz`, vendor it in
   `vendor/headlamp/v0.46.0/`, and update `FRONTEND_LAYER` in `deploy/binary/build-binary.sh`.
   The branding overlay `deploy/binary/brand-frontend.py` still runs on top of it.

The build needs Node >= 22.12 and network for `npm ci` (the builder has both).

## Patches

| Patch | What it adds |
|---|---|
| `0001-nfs-page.patch` | the NFS page as a built-in route under Storage (`components/kubeos/NfsPage.tsx`, `brand.ts`, `consoleapi.ts`, the route in `lib/router/index.tsx`, the sidebar entry in `components/Sidebar/useSidebarItems.tsx`) |
| `0002-node-actions.patch` | Restart / Power off / Shell in the top bar (`components/kubeos/NodeActions.tsx`, rendered from `components/App/TopBar.tsx`; the Shell opens the terminal activity) |
| `0003-product-name.patch` | `app/app-build-manifest.json` carries `"product": { "productName": "KubeOS" }` — upstream's own mechanism, so `REACT_APP_HEADLAMP_PRODUCT_NAME` makes the document title and the About dialog say KubeOS without a runtime DOM rewrite |
| `0004-logo-svg.patch` | `AppLogo.tsx` renders the mark + wordmark lockup whenever `logoType` is not `'small'` (the top bar passes no `logoType`, and the product look there is the lockup; the collapsed sidebar keeps the mark alone) |
| `0005-theme.patch` | the KubeOS theme is the only theme: `defaultAppThemes.ts` exports `kubeosTheme` and ships `[kubeosTheme]`, `lib/themes.ts` `getThemeName()` always returns it (no localStorage preference, no OS preference) and `createMuiTheme` takes the link colour from the theme instead of the hardcoded `#6CB6F2`, and the theme picker is gone from Settings and from the global search |
| `0006-about.patch` | `app/app-build-manifest.json` declares `product.version` 0.2.0; `VersionDialog.tsx` shows only the product version row (`KubeOS Version 0.2.0`, no Headlamp version row) plus the Apache-2.0 attribution line ("Based on Headlamp <version> (Apache-2.0)", version from the build); `TopBar.tsx` labels the user-menu entry "About KubeOS" instead of "KubeOS 0.46.0" |
| `0007-chart-colour.patch` | the Overview gauges come from the theme: `lib/themes.ts` `createMuiTheme` takes the measured slice (`chartStyles.fillColor` and `success.main`) from the theme accent instead of `#929191` / MUI `green[50]`, the track (`defaultFillColor`) from the muted surface instead of `rgba(20,20,20,0.1)`, and the centre label (`labelColor`) from the body text instead of `#fff`; `Chart.tsx` passes that label colour as an attribute too, because recharts otherwise paints the label with its own `#808080` |
| `0008-remove-node-shell-and-appearance.patch` | removes Headlamp features that do not belong in KubeOS: **Node Shell** (the Settings → Cluster section, the Node-page action and `NodeShellTerminal`, which created a privileged Pod with the host root mounted — the product rule is that no dashboard button creates a Pod; the top-bar Shell goes through `kubeos-console.service` instead) and **Appearance** (accent colour + cluster icon, with `IconPicker`/`ColorPicker`); the cluster icon now defaults to `mdi:database` |
| `0009-join-page.patch` | the **Join Cluster** page as a built-in route (`components/kubeos/JoinNodePage.tsx`, route `kubeosJoin` in `lib/router/index.tsx`, sidebar entry in `useSidebarItems.tsx`) |
| `0010-node-remove.patch` | node **Delete/Remove** writes `kubeos.io/remove=true` instead of deleting the Node object, plus the "removed, rebuilding" notice (`components/kubeos/RemovalNotice.tsx`, rendered from `App/Layout.tsx`, and the fork's `DeleteButton.tsx`) |
| `0011-node-health.patch` | the **"Node Health"** card as a built-in Node-page DetailsGrid section (`components/kubeos/NodeHealthSection.tsx`, added to `extraSections` in `components/node/Details.tsx`); the plugin's `nodehealth.tsx` and its `registerDetailsViewSection` are removed |
| `0012-helm.patch` | the **Helm** section as built-in pages: sidebar group `Helm` with **Releases** (`/kubeos-helm/releases`) and **Install** (`/kubeos-helm/install`) in `useSidebarItems.tsx`, routes in `lib/router/index.tsx`, and both pages in `components/kubeos/HelmPage.tsx`; the plugin's `helm.tsx` and its registrations are removed |
| `0013-rebalance.patch` | the **Rebalance** page as a built-in top-level page: `components/kubeos/RebalancePage.tsx`, route `kubeosRebalance` (`/kubeos-rebalance`) in `lib/router/index.tsx`, sidebar entry `Rebalance` in `useSidebarItems.tsx`; the plugin's `rebalance.tsx` and its registrations are removed, the gateway endpoint is unchanged |
| `0014-snapshots.patch` | the **Snapshots** page as a built-in top-level page: `components/kubeos/SnapshotsPage.tsx`, route `kubeosSnapshots` (`/kubeos-snapshots`) in `lib/router/index.tsx`, sidebar entry `Snapshots` in `useSidebarItems.tsx`; the plugin's `snapshots.tsx` and its registrations are removed, the console endpoints are unchanged. The restore hint shows the corrected etcd 3.6 procedure (`mv` the data dir aside, then `etcdutl snapshot restore` with `etcd.service`'s flags; `etcdctl` dropped restore — see `CLI_REQUIREMENTS.md`) |
| `0015-notifications.patch` | the **Notifications** page as a built-in top-level page: `components/kubeos/NotificationsPage.tsx`, route `kubeosNotifications` (`/kubeos-notifications`) in `lib/router/index.tsx`, sidebar entry `Notifications` in `useSidebarItems.tsx`; the plugin's `notifications.tsx` and its registrations are removed, the gateway endpoints are unchanged |
| `0016-remove-plugin-settings.patch` | removes Headlamp's **Settings → Plugins** page: the `plugins` sub-item is dropped from the Settings group in `useSidebarItems.tsx`, and the `plugins` (`/settings/plugins`) and `pluginDetails` (`/settings/plugins/:name/:type?`) routes and their imports are removed from `lib/router/index.tsx`. The plugin mechanism is gone from the product, so the page had nothing to show and its "add plugin" field could only mislead |
| `0017-logout.patch` | makes the user-menu **Logout** end the KubeOS session: `TopBar.tsx`'s logout callback now does a full navigation to `/kubeos-logout` after Headlamp's own cleanup, so the gateway revokes the `kubeos_session` cookie and returns to the login page. Headlamp's logout only cleared its own token cookie, which KubeOS does not use, so the session survived a reload |
| `0018-node-remove-label.patch` | the Nodes list's row menu says **Remove from Cluster** instead of "Delete" (`DeleteButton`'s `label()` returns the node wording), and the **bulk-delete trash icon** above the Actions column is not offered for nodes (`ResourceTableMultiActions` skips `DeleteMultipleButton` when every selected item is a Node) |
| `0020-topbar-order.patch` | the top bar's right-hand order: **Restart · Power off · Shell** sit between the cluster title and the settings gear (`TopBar.tsx` adds `<NodeActions />` to the app-bar action list before `DefaultAppBarAction.SETTINGS`, instead of rendering it after `<AppBarActions />`) |

**The logo resources are generated, not patched.** `make-logo-svg.py` writes
`icon-{dark,light}.svg` and `logo-{dark,light}.svg` from
`deploy/branding/source/{mark,wordmark}.png` (the plugin's assets, kept in the repo after the
plugin was removed).
The artwork is a 3D render (2,863 / 3,419 distinct colours), so a real vector trace would be a
redraw, which the branding rules forbid; the SVGs wrap the exact PNGs, which gives the fork
upstream's file format and keeps the pixels identical. The lockup keeps the look the dashboard
already had: mark 30 px tall, 10 px gap, wordmark 15 px tall, centred in the 32 px box
`AppLogo.tsx` renders.

## Status

- ✅ step 1: upstream v0.46.0 builds reproducibly (an unpatched build of the pinned tag was
  byte-identical to the upstream layer at the time; the vendored `frontend.tgz` is now the
  fork's build, so it no longer matches upstream's)
- ✅ step 2: NFS page built-in and tested on `192.168.122.5` (3 exports listed, plugin no
  longer contains the page)
- ✅ step 3: node actions built-in and tested on `.5` (Restart / Power off / Shell in the
  top bar, the Shell opens an xterm activity, the plugin no longer registers them)
- ✅ Disks (LVM / LVM-Thin) built-in — the patch was never generated, the change lives only in
  the vendored `frontend.tgz` and on the builder; **this is a gap to close**
- ✅ product name built-in (title + About title), verified with the plugin disabled
- ✅ logo built-in (SVG resources + `AppLogo.tsx`), verified with the plugin disabled
- ✅ theme built-in and forced: one theme (KubeOS), no picker, link colour from the theme;
  verified on `.5` (body `#050B05`, selected row `#A3F000`, link `#DBFF7A`, no stored preference)
- ✅ About built-in: attribution line + "About KubeOS" menu entry, plugin DOM rewrite removed
- ✅ Node Shell and Appearance removed from Cluster Settings (Node Shell created a privileged Pod,
  which the product rule forbids; Appearance is meaningless with one theme and one logo)
- ✅ Join Cluster built-in (route + sidebar; tested live on both VMs) and the plugin's
  `addnode.tsx` removed
- ✅ node removal built-in: Delete writes the remove label and the gateway shows the removal
  notice; the plugin no longer carries it
- ✅ "Node Health" card built-in: rendered from the Node page's `extraSections`; the
  plugin's `nodehealth.tsx` and `registerDetailsViewSection` are gone (gateway endpoint stays)
- ✅ Helm built-in: sidebar group with Releases and Install, routes and pages compiled into the
  fork; the plugin's `helm.tsx` is deleted and the console-backed Helm calls are unchanged
- ✅ Rebalance built-in: top-level page and sidebar entry compiled into the fork, the gateway
  endpoint and the confirm-dialog flow unchanged; the plugin's `rebalance.tsx` is deleted.
  Verified on both test VMs (`0.1.0-44`): sidebar entry, `/c/main/kubeos-rebalance` (click and
  full reload), gateway GET 200, the empty/`Already spread` state and Refresh. Both test VMs are
  currently single-node clusters, so a `would_move > 0` plan and the Move dialog could not be
  exercised.
- ✅ Snapshots built-in: top-level page and sidebar entry compiled into the fork, the console
  endpoints and the take/download/delete flow unchanged; the plugin's `snapshots.tsx` is deleted
  (the bundle then carried only Notifications, until the plugin was removed in `0.1.0-46`). The
  restore hint shows the full corrected
  procedure — stop the services, `mv /var/lib/etcd` aside as a rollback copy, `etcdutl snapshot
  restore` with the flags that match `etcd.service`, start the services — because etcd 3.6 moved
  restore out of `etcdctl` to `etcdutl`, `etcdutl` refuses a non-empty data dir, and a default
  restore would leave the member's peer address at `http://localhost:2380` (KubeOS must ship
  `etcdutl` — tracked in `CLI_REQUIREMENTS.md`). The rendered hint text was checked. Verified on
  `.5` (`0.1.0-45`, frontend `index.802504a3c6.js`): sidebar order
  Helm → Rebalance → Snapshots → Notifications with one Snapshots entry; list of the two nightly
  snapshots; **Take snapshot** created a snapshot; **Download** produced a byte-identical file
  (sha256 `65378eee…` matched the node file for `kubeos-etcd-20261219T040230Z.db`); the **Delete**
  dialog kept Delete disabled for a wrong name and enabled it only for the exact name, Cancel
  cleared it, and Delete removed the row and the file; Notifications still rendered from the
  plugin at that point (it is built in from `0.1.0-46`). The deep link
  `/c/main/kubeos-snapshots` mounted directly and after full reload on
  both `.5` and `.6` (`.6` read-only: the two `shaik2` nightly snapshots listed); a rapid second
  headless reload was once blank (the same intermittent harness behaviour noted for earlier
  ports; repeated probes on `.5` passed).
- ✅ Notifications built-in: top-level page and sidebar entry compiled into the fork, the
  gateway's `/kubeos-notifications` endpoints and the Save / Send-test-email flow unchanged; the
  plugin's `notifications.tsx` is deleted. Verified on both VMs (`0.1.0-46`, frontend
  `index.af1a101bbc.js`): sidebar order Helm → Rebalance → Snapshots → Notifications with one
  entry; the page loads the node's saved admin address (`sk@pm.me` on both), shows "Emails can't
  be delivered until an SMTP server is set up" while Host is empty, **Save** with unchanged values
  returned "Saved." and a reload, and **Send test email** is disabled without a relay (the SMTP
  files were backed up and restored after the Save test); `/c/main/kubeos-notifications` mounted
  directly and after a full reload on both nodes; Snapshots, Rebalance, Helm and NFS still render;
  no page shows "Failed to load plugins". Each load made one `GET /plugins` returning `[]`, no
  `/plugins/kubeos/*` request, and the old bundle URL now answers 404. (On `.6` one run that
  reloaded four pages back-to-back rendered them blank; fresh tabs rendered every page on the
  first attempt — the same intermittent harness flake noted above.)
- ✅ runtime plugin dropped from the release (`0.1.0-46`): `kubeos/` and
  `scripts/embed-assets.mjs` are deleted; `build-binary.sh` no longer builds or ships
  `share/plugins/`; `install.sh` passes empty `--plugins-dir=` / `--user-plugins-dir=` (no
  default per-user plugin dirs are scanned either) and removes a leftover
  `/usr/share/kubeos-dashboard/plugins` on upgrade; `brand-frontend.py` no longer preloads
  `/plugins/kubeos/main.js`; `authproxy.py` has no `/plugins/*` cache special case. Both nodes:
  `0.1.0-46` active, `/usr/share/kubeos-dashboard/plugins` gone, no `plugins/kubeos` preload in
  the served index, `GET /plugins` → `[]`, `GET /plugins/kubeos/main.js` → 404. The KubeOS
  installer still leaves the old plugin copy in its own payload dir; that is a KubeOS CLI prune
  fix, tracked in `CLI_REQUIREMENTS.md`.
- ✅ Settings → Plugins removed (`0.1.0-47`): the sidebar sub-item and both routes are gone, so the
  Settings menu is General → Cluster only and `/settings/plugins` no longer resolves. The only
  remaining `settings/plugins` string in the bundle is inside `plugin/Plugins.tsx`'s
  `isElectron()`-only incompatible-plugin toast, which never runs in the web build.
- ✅ favicon and chart colour built-in: the overlay cache-busts the icon URLs (`?v=2`) so a browser
  with Headlamp's icon cached re-fetches once, the broken `logo192.png` touch icon points at the
  real file, and there is no runtime branding left to do it

## Regenerating a patch

For a patch that applies on top of the existing fork, diff against the *pre-change* files, not
upstream: snapshot the files you are about to edit in a temporary tree, make the change, and
diff the two (patches `0001`-`0012` are not all cumulative — `0003` and `0006` both edit
`app/app-build-manifest.json` from the same base). For a fresh patch against the pinned tag:

```sh
git add -N frontend/src/components/kubeos   # include new files
git diff > ../deploy/frontend/patches/000N-<name>.patch
```
