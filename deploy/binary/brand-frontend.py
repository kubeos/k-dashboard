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

SPLASH_CSS = """<style>
      .splash {
        position: fixed;
        inset: 0;
        display: flex;
        align-items: center;
        justify-content: center;
        background: #050B05;
      }

      .kubeos-spinner {
        width: 60px;
        height: 60px;
        border-radius: 50%;
        border: 6px solid rgba(163, 240, 0, 0.2);
        border-top-color: #A3F000;
        animation: kubeos-spin 0.9s linear infinite;
      }

      @media (prefers-reduced-motion: reduce) {
        .kubeos-spinner {
          animation: none;
        }
      }

      @keyframes kubeos-spin {
        to {
          transform: rotate(360deg);
        }
      }
    </style>"""

# Runs inside the splash div. If the app has not mounted after 15 s, replace the ring with
# a Reload button: the splash can otherwise spin for ever when one request fails.
WATCHDOG = """<script>
      (function () {
        var started = Date.now();
        var timer = setInterval(function () {
          if (!document.querySelector('.kubeos-spinner')) { clearInterval(timer); return; }
          if (Date.now() - started < 5000) return;
          clearInterval(timer);
          var splash = document.querySelector('.splash');
          if (!splash) return;
          splash.innerHTML = '<div style="text-align:center;color:#c9cfc6;font:14px/1.6 system-ui,sans-serif">' +
            '<p style="margin:0 0 12px">The dashboard is taking longer than usual.</p>' +
            '<button onclick="location.reload()" style="background:#A3F000;color:#050B05;border:0;border-radius:6px;padding:8px 16px;font:600 14px system-ui,sans-serif;cursor:pointer">Reload</button></div>';
        }, 1000);
      })();
    </script>"""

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

    if "kubeos-spinner" in html:
        print("brand-frontend: already branded, nothing to do")
        return 0

    # 1. The loading splash: three dots -> one lime ring.
    html, style_count = re.subn(r"<style>.*?</style>", SPLASH_CSS, html, count=1, flags=re.S)
    if style_count != 1:
        die("could not find the splash <style> block in index.html")
    html = replace_once(html, 'class="loader"', 'class="kubeos-spinner"', "loader span")

    # 1b. A watchdog for the splash. The app waits for Headlamp's bundles AND the KubeOS
    #     plugin before it mounts, so a slow first load (or one failed request) leaves the
    #     ring spinning for ever. After 15 s the ring becomes a Reload button, which turns
    #     "stuck" into "recoverable". The preload starts the plugin fetch earlier: it is
    #     the largest single request on the critical path.
    html = replace_once(
        html,
        "</head>",
        '<link rel="preload" href="/plugins/kubeos/main.js" as="script">\n</head>',
        "head close",
    )
    html = replace_once(
        html,
        '<span class="kubeos-spinner" role="status" aria-live="polite" aria-label="Loading"></span>',
        '<span class="kubeos-spinner" role="status" aria-live="polite" aria-label="Loading"></span>'
        + WATCHDOG,
        "splash span",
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
