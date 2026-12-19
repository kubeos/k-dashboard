#!/usr/bin/env python3
"""Generate the four SVG logo resources the Headlamp fork imports.

WHEN   once per logo change, before building the fork frontend:
           python3 deploy/frontend/make-logo-svg.py <headlamp-clone>/frontend/src/resources
WHY    Upstream's AppLogo.tsx imports icon-{dark,light}.svg and logo-{dark,light}.svg. The
       KubeOS mark and wordmark are 3D renders (2,863 / 3,419 distinct colours), so a real
       vector trace would be a redraw - which the branding rules forbid. These files wrap the
       exact PNGs in SVG, which gives the fork upstream's file format and keeps the artwork
       pixel-identical; at the 30 px display height the 128 px source is 4x oversampled.
       The PNGs are the source of truth (deploy/branding/source/), so this script is the record
       instead of a 200 KB binary patch.
SAFE   Re-runnable; it only writes the four files it names.
"""
import base64
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
ASSETS = os.path.join(REPO, "deploy", "branding", "source")
MARK = os.path.join(ASSETS, "mark.png")
WORDMARK = os.path.join(ASSETS, "wordmark.png")

# The look the dashboard already has in the top-left: mark 30 px tall, 10 px gap, wordmark
# 15 px tall. AppLogo.tsx renders the SVG at height:32px, so the lockup is centred in a 32 px
# box and the mark stays 30 px instead of growing to 32.
MARK_H = 30.0
WORD_H = 15.0
GAP = 10.0
BOX_H = 32.0


def png_size(path):
    data = open(path, "rb").read()
    return struct.unpack(">II", data[16:24])


def b64(path):
    return base64.b64encode(open(path, "rb").read()).decode()


def icon_svg():
    w, h = png_size(MARK)
    return (
        '<svg width="%d" height="%d" viewBox="0 0 %d %d" fill="none" '
        'xmlns="http://www.w3.org/2000/svg">\n'
        '  <image width="%d" height="%d" href="data:image/png;base64,%s"/>\n'
        "</svg>\n" % (w, h, w, h, w, h, b64(MARK))
    )


def logo_svg():
    mw, mh = png_size(MARK)
    ww, wh = png_size(WORDMARK)
    mark_w = MARK_H * mw / mh
    word_w = WORD_H * ww / wh
    total_w = mark_w + GAP + word_w
    mark_y = (BOX_H - MARK_H) / 2
    word_y = (BOX_H - WORD_H) / 2
    return (
        '<svg width="%.2f" height="%.0f" viewBox="0 0 %.2f %.0f" fill="none" '
        'xmlns="http://www.w3.org/2000/svg">\n'
        '  <image x="0" y="%.2f" width="%.2f" height="%.2f" href="data:image/png;base64,%s"/>\n'
        '  <image x="%.2f" y="%.2f" width="%.2f" height="%.2f" href="data:image/png;base64,%s"/>\n'
        "</svg>\n"
        % (
            total_w, BOX_H, total_w, BOX_H,
            mark_y, mark_w, MARK_H, b64(MARK),
            mark_w + GAP, word_y, word_w, WORD_H, b64(WORDMARK),
        )
    )


def main():
    if len(sys.argv) != 2:
        sys.exit("usage: make-logo-svg.py <headlamp-clone>/frontend/src/resources")
    out = sys.argv[1]
    if not os.path.isdir(out):
        sys.exit("not a directory: %s" % out)
    for name in ("icon-dark.svg", "icon-light.svg"):
        open(os.path.join(out, name), "w").write(icon_svg())
    for name in ("logo-dark.svg", "logo-light.svg"):
        open(os.path.join(out, name), "w").write(logo_svg())
    for name in ("icon-dark.svg", "icon-light.svg", "logo-dark.svg", "logo-light.svg"):
        print("%s: %d bytes" % (name, os.path.getsize(os.path.join(out, name))))


if __name__ == "__main__":
    main()
