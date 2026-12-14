# KubeOS frontend fork (Headlamp v0.46.0)

The KubeOS pages and branding are moving **out of the plugin and into Headlamp's own
frontend**, so they are part of the app instead of a runtime bundle. This directory holds the
fork as a patch set: the upstream source stays pristine, and the build applies these patches.

## Why a fork

The plugin has real failure modes we hit in production: `Failed to load plugins`, the
splash waiting on a 482 KB runtime bundle, deep links not mounting, cache workarounds.
Built-in pages remove that whole class: one bundle, one version, no runtime plugin load.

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

**The logo resources are generated, not patched.** `make-logo-svg.py` writes
`icon-{dark,light}.svg` and `logo-{dark,light}.svg` from `kubeos/src/assets/{mark,wordmark}.png`.
The artwork is a 3D render (2,863 / 3,419 distinct colours), so a real vector trace would be a
redraw, which the branding rules forbid; the SVGs wrap the exact PNGs, which gives the fork
upstream's file format and keeps the pixels identical. The lockup keeps the look the dashboard
already had: mark 30 px tall, 10 px gap, wordmark 15 px tall, centred in the 32 px box
`AppLogo.tsx` renders.

## Status

- ✅ step 1: upstream v0.46.0 builds reproducibly (the built `index.5674c9b52c.js` is
  byte-identical to the vendored one)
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
- ✅ favicon and chart colour built-in: the overlay cache-busts the icon URLs (`?v=2`) so a browser
  with Headlamp's icon cached re-fetches once, the broken `logo192.png` touch icon points at the
  real file, and the plugin's runtime branding block is gone (it now carries only the pages)
- ⏳ next: Join Cluster / Helm / Snapshots / Rebalance / Notifications, then drop the plugin
  from the release.

## Regenerating a patch

Work in a clone at the pinned tag, make the change, then:

```sh
git add -N frontend/src/components/kubeos   # include new files
git diff > ../deploy/frontend/patches/000N-<name>.patch
```
