# KubeOS branding overlay for the vendored Headlamp frontend

These files are copied over the **extracted** Headlamp frontend by
`deploy/binary/brand-frontend.py`, which `deploy/binary/build-binary.sh` runs right after the
vendored `frontend.tgz` is unpacked. The tarball itself is never modified, so the layer digest
check in the build still proves what upstream shipped.

## Why an overlay and not the plugin

The KubeOS plugin already rewrites the document title and swaps `link[rel~="icon"]` at runtime
(`kubeos/src/index.tsx`). That is not enough for two surfaces, because the browser fetches them
**before** any plugin JavaScript runs:

- the **loading splash** — Headlamp's `index.html` draws three dots with a `box-shadow`
  animation, so every refresh flashes Headlamp's loader;
- the **tab icon** — the browser reads `favicon.ico` / `favicon-*.png` from the HTML head, and
  caches it, so a runtime swap loses.

## What the overlay changes

| Surface | Upstream | KubeOS |
|---|---|---|
| splash | three white dots (`box-shadow` animation) | one lime ring (`#A3F000` on `#050B05`), 0.9 s per turn, respects `prefers-reduced-motion` |
| tab icon | Headlamp yellow circle | KubeOS cube mark (`favicon.png` / `mark.png` from `kubeos/src/assets/`) |
| `manifest.json` | "Headlamp Kubernetes Dashboard", black theme | "KubeOS", `#050B05` theme and background |
| description meta | "Headlamp: Kubernetes Web UI" | "KubeOS: Kubernetes platform dashboard" |
| mask-icon | Headlamp monochrome mark | link removed |

## Provenance of the images

Generated from the plugin's own assets, not invented:

- `favicon-16x16.png`, `favicon-32x32.png`, `favicon.ico` — from `kubeos/src/assets/favicon.png`
  (48×48), Lanczos downscale; the `.ico` carries 16/32/48.
- `apple-touch-icon.png` (180), `android-chrome-192x192.png`, `android-chrome-512x512.png`,
  `mstile-150x150.png` — from `kubeos/src/assets/mark.png` (128×137), padded to a square with a
  transparent background, then Lanczos.

If the logo changes, regenerate these from the new source files; do not hand-edit the PNGs.

## Failure behaviour

`brand-frontend.py` asserts every upstream anchor exists exactly once. A Headlamp upgrade that
renames the splash class or the description meta **fails the build** instead of silently
shipping Headlamp branding. Re-running it on an already-branded tree is a no-op.
