# KubeOS branding overlay for the vendored Headlamp frontend

These files are copied over the **extracted** frontend by
`deploy/binary/brand-frontend.py`, which `deploy/binary/build-binary.sh` runs right after the
vendored `frontend.tgz` is unpacked. The tarball itself is never modified, so its digest check
in the build still proves the extracted tree is the one that was tested.

## Why an overlay

The browser fetches two surfaces **before** any app JavaScript runs, so a runtime override
(the old plugin's, or any React code) cannot reach them:

- the **loading splash** — Headlamp's `index.html` draws three dots with a `box-shadow`
  animation, so every refresh flashes Headlamp's loader;
- the **tab icon** — the browser reads `favicon.ico` / `favicon-*.png` from the HTML head, and
  caches it, so a runtime swap loses.

The runtime plugin, which used to rewrite the title and swap the icon, was removed from the
release in `0.1.0-46`; the overlay is now the only branding step.

## What the overlay changes

| Surface | Upstream | KubeOS |
|---|---|---|
| splash | three white dots (`box-shadow` animation) | removed entirely (user decision 2026-12-14); only the `#050B05` background stays |
| tab icon | Headlamp yellow circle | KubeOS cube mark (`favicon.png` / `mark.png` from `deploy/branding/source/`) |
| `manifest.json` | "Headlamp Kubernetes Dashboard", black theme | "KubeOS", `#050B05` theme and background |
| description meta | "Headlamp: Kubernetes Web UI" | "KubeOS: Kubernetes platform dashboard" |
| mask-icon | Headlamp monochrome mark | link removed |

## Provenance of the images

Generated from the KubeOS assets, not invented (they were the plugin's; they now live in
`deploy/branding/source/` so the artwork survives the plugin's removal):

- `favicon-16x16.png`, `favicon-32x32.png`, `favicon.ico` — from `deploy/branding/source/favicon.png`
  (48×48), Lanczos downscale; the `.ico` carries 16/32/48.
- `apple-touch-icon.png` (180), `android-chrome-192x192.png`, `android-chrome-512x512.png`,
  `mstile-150x150.png` — from `deploy/branding/source/mark.png` (128×137), padded to a square with a
  transparent background, then Lanczos.

If the logo changes, regenerate these from the new source files; do not hand-edit the PNGs.

## Failure behaviour

`brand-frontend.py` asserts every upstream anchor exists exactly once. A Headlamp upgrade that
renames the splash class or the description meta **fails the build** instead of silently
shipping Headlamp branding. Re-running it on an already-branded tree is a no-op.
