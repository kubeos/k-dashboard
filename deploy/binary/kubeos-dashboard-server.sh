#!/bin/sh
# KubeOS: the product name for `headlamp-server --version`.
#
# WHEN   installed as /usr/lib/kubeos-dashboard/headlamp-server, in front of the vendored
#        upstream binary (renamed headlamp-server.real).
# WHY    the upstream Go binary prints "Headlamp unknown (linux/amd64)" for --version. The
#        string is compiled in and appears 292 times in the binary (mostly Go type names
#        such as HeadlampConfig), so patching the file would break reflection and JSON
#        tags. This wrapper answers the one flag an operator reads and execs the real
#        binary for everything else - no extra process, no behaviour change.
# SAFE   Re-runnable; it only intercepts --version/-version and execs the real binary.
set -eu

REAL=/usr/lib/kubeos-dashboard/headlamp-server.real

case "${1:-}" in
    --version | -version | version)
        printf 'KubeOS dashboard (linux/amd64)\n'
        exit 0
        ;;
esac

exec "$REAL" "$@"
