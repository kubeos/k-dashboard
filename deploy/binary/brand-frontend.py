#!/usr/bin/env python3
"""Apply the KubeOS branding overlay to the extracted Headlamp frontend.

WHEN   deploy/binary/build-binary.sh, right after the vendored frontend layer is
       extracted into the release tree.
WHY    Headlamp's index.html carries a three-dot loading splash and its own favicon
       set. The browser fetches both BEFORE the KubeOS plugin runs, so the plugin's
       runtime override (kubeos/src/index.tsx) cannot win: the tab shows Headlamp's
       icon and every refresh flashes Headlamp's dots. This overlay is the only place
       that can change what the browser sees first.
SAFE   Re-runnable (a second run detects the overlay and exits 0). Every replacement
       asserts its upstream anchor exists exactly once, so a Headlamp upgrade fails
       the build loudly instead of silently shipping Headlamp branding.

Usage: brand-frontend.py <extracted-frontend-dir>
"""
import json
import pathlib
import re
import shutil
import sys

# The only thing left of the loading screen: a background colour, so a refresh does not
# flash white while the app mounts. No spinner, no text, no Reload button (user decision
# 2026-12-14: "just remove it from all over dashboard").
MINIMAL_CSS = """<style>
      html, body { margin: 0; background: #050B05; }
    </style>"""

MANIFEST = {
    "short_name": "KubeOS",
    "name": "KubeOS",
    "icons": [
        {
            "src": "favicon.ico",
            "sizes": "256x256 128x128 64x64 32x32 24x24 16x16",
            "type": "image/x-icon",
        },
        {"src": "android-chrome-192x192.png", "sizes": "192x192", "type": "image/png"},
        {"src": "android-chrome-512x512.png", "sizes": "512x512", "type": "image/png"},
    ],
    "start_url": ".",
    "display": "standalone",
    "theme_color": "#050B05",
    "background_color": "#050B05",
}

ASSETS = (
    "favicon.ico",
    "favicon-16x16.png",
    "favicon-32x32.png",
    "apple-touch-icon.png",
    "android-chrome-192x192.png",
    "android-chrome-512x512.png",
    "mstile-150x150.png",
)


def die(message: str) -> None:
    sys.exit(f"brand-frontend: {message}")


def replace_once(text: str, old: str, new: str, what: str) -> str:
    count = text.count(old)
    if count != 1:
        die(f"expected exactly one {what} in index.html, found {count}")
    return text.replace(old, new)


def main() -> int:
    if len(sys.argv) != 2:
        die("usage: brand-frontend.py <extracted-frontend-dir>")
    frontend = pathlib.Path(sys.argv[1])
    index = frontend / "index.html"
    if not index.is_file():
        die(f"{index} is missing")
    html = index.read_text(encoding="utf-8")

    if "kubeos-branded" in html:
        print("brand-frontend: already branded, nothing to do")
        return 0
    html = "<!-- kubeos-branded -->\n" + html

    # 1. NO loading splash (user decision 2026-12-14). Headlamp's three-dot splash - and the
    #    KubeOS ring that replaced it - is removed outright: a refresh shows the page's
    #    background until the app mounts, with no spinner, no text and no Reload button. The
    #    splash's <style> block goes with it; only the background colour stays, so the page
    #    does not flash white. Removing the div also removes the old splash watchdog, which
    #    lived inside it.
    if 'class="splash"' in html:
        html, style_count = re.subn(r"<style>.*?</style>", MINIMAL_CSS, html, count=1, flags=re.S)
        if style_count != 1:
            die("could not find the splash <style> block in index.html")
        # A previously branded file also carries the old splash watchdog INSIDE the div, and
        # that script contains a '</div>' in a JS string - so match to the script's closing
        # tag first and fall back to the plain div (a fresh upstream extraction has no script).
        html, splash_count = re.subn(
            r'\s*<div class="splash">.*?</script>\s*</div>', "", html, count=1, flags=re.S
        )
        if splash_count != 1:
            html, splash_count = re.subn(
                r'\s*<div class="splash">.*?</div>', "", html, count=1, flags=re.S
            )
        if splash_count != 1:
            die("could not find the splash div in index.html")

    # 1b. Start the plugin fetch earlier: it is the largest single request on the critical
    #     path, and there is no splash left to hide the wait.
    html = replace_once(
        html,
        "</head>",
        '<link rel="preload" href="/plugins/kubeos/main.js" as="script">\n</head>',
        "head close",
    )

    # 2. The tab icon: Headlamp's files are replaced below; drop the mask-icon link
    #    (a monochrome Headlamp mark Safari would otherwise use) and retheme the page.
    html = replace_once(
        html,
        '<link rel="mask-icon" href="./safari-pinned-tab.svg" color="#5bbad5" />',
        "",
        "mask-icon link",
    )
    html = replace_once(
        html,
        '<meta name="description" content="Headlamp: Kubernetes Web UI" />',
        '<meta name="description" content="KubeOS: Kubernetes platform dashboard" />',
        "description meta",
    )
    html = replace_once(
        html,
        '<meta name="theme-color" content="#000000" />',
        '<meta name="theme-color" content="#050B05" />',
        "theme-color meta",
    )

    # 2b. Cache-bust the icon URLs. Chrome keeps favicons in its own cache keyed by URL, and a
    #     hard reload does NOT clear it - so a browser that saw Headlamp's icon before this
    #     overlay existed keeps showing it in the tab even though the files on disk are KubeOS
    #     now. A new query string makes each icon a different resource, so every browser
    #     re-fetches it exactly once. The old `logo192.png` apple-touch-icon pointed at a file
    #     the build does not ship (it answered with the SPA HTML); it now points at the real
    #     KubeOS touch icon.
    for old, new in (
        (
            '<link rel="icon" href="./favicon.ico" />',
            '<link rel="icon" href="./favicon.ico?v=2" />',
        ),
        (
            '<link rel="icon" type="image/png" sizes="32x32" href="./favicon-32x32.png" />',
            '<link rel="icon" type="image/png" sizes="32x32" href="./favicon-32x32.png?v=2" />',
        ),
        (
            '<link rel="icon" type="image/png" sizes="16x16" href="./favicon-16x16.png" />',
            '<link rel="icon" type="image/png" sizes="16x16" href="./favicon-16x16.png?v=2" />',
        ),
        (
            '<link rel="apple-touch-icon" sizes="180x180" href="./apple-touch-icon.png" />',
            '<link rel="apple-touch-icon" sizes="180x180" href="./apple-touch-icon.png?v=2" />',
        ),
        (
            '<link rel="apple-touch-icon" href="logo192.png" />',
            '<link rel="apple-touch-icon" href="./apple-touch-icon.png?v=2" />',
        ),
        # rsbuild injects a SECOND favicon link right before the scripts, without the "./"
        # prefix. It was the one the browser could still answer from its cached Headlamp
        # icon, so it has to be cache-busted too.
        (
            '<link rel="icon" href="favicon.ico">',
            '<link rel="icon" href="favicon.ico?v=2">',
        ),
    ):
        html = replace_once(html, old, new, "icon link")
    index.write_text(html, encoding="utf-8")

    # 3. The icon files themselves, so the very first fetch is KubeOS.
    branding = pathlib.Path(__file__).resolve().parent.parent / "branding"
    for name in ASSETS:
        source = branding / name
        if not source.is_file():
            die(f"branding asset {source} is missing")
        shutil.copy2(source, frontend / name)

    # 3b. Headlamp ships precompressed brotli twins and headlamp-server serves them when the
    #     browser sends Accept-Encoding: br - so a replaced favicon.ico would still answer
    #     with Headlamp's icon from favicon.ico.br. Remove the stale twins, plus the two
    #     Headlamp-only images nothing references any more (the mask-icon link is gone and
    #     the app JS never mentions logo-light/icon.ico), so the server falls back to the
    #     KubeOS files.
    for stale in (
        "favicon.ico.br",
        "icon.ico",
        "icon.ico.br",
        "icon.icns",
        "logo-light.svg",
        "logo-light.svg.br",
        "safari-pinned-tab.svg",
        "safari-pinned-tab.svg.br",
    ):
        path = frontend / stale
        if path.exists():
            path.unlink()

    # 4. The web-app manifest (install name, icons, colours).
    (frontend / "manifest.json").write_text(
        json.dumps(MANIFEST, indent=2) + "\n", encoding="utf-8"
    )

    print("brand-frontend: splash, favicon set and manifest replaced")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
