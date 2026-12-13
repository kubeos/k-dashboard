# KubeOS frontend fork (Headlamp v0.46.0)

The KubeOS pages are moving **out of the plugin and into Headlamp's own frontend**, so
they are part of the app instead of a runtime bundle. This directory holds the fork as a
patch set: the upstream source stays pristine, and the build applies these patches.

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
3. Build the frontend:
   `cd headlamp/frontend && npm ci && npm run build`
4. Use `headlamp/frontend/build/` as the release's `share/frontend/` (the branding
   overlay `deploy/binary/brand-frontend.py` still runs on top of it).

The build needs Node >= 22.12 and network for `npm ci` (the builder has both).

## Patches

| Patch | What it adds |
|---|---|
| `0001-nfs-page.patch` | the NFS page as a built-in route under Storage (`components/kubeos/NfsPage.tsx`, `brand.ts`, `consoleapi.ts`, the route in `lib/router/index.tsx`, the sidebar entry in `components/Sidebar/useSidebarItems.tsx`) |
| `0002-node-actions.patch` | Restart / Power off / Shell in the top bar (`components/kubeos/NodeActions.tsx`, rendered from `components/App/TopBar.tsx`; the Shell opens the terminal activity) |

## Status

- ✅ step 1: upstream v0.46.0 builds reproducibly (the built `index.5674c9b52c.js` is
  byte-identical to the vendored one)
- ✅ step 2: NFS page built-in and tested on `192.168.122.5` (3 exports listed, plugin no
  longer contains the page)
- ✅ step 3: node actions built-in and tested on `.5` (Restart / Power off / Shell in the
  top bar, the Shell opens an xterm activity, the plugin no longer registers them)
- ⏳ next: Join Cluster, Disks, Helm, Snapshots, Rebalance, Notifications, About/logo/theme
  — one page per patch, then drop the plugin from the release.

## Regenerating a patch

Work in a clone at the pinned tag, make the change, then:

```sh
git add -N frontend/src/components/kubeos   # include new files
git diff > ../deploy/frontend/patches/000N-<name>.patch
```
