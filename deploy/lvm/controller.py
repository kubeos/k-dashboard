#!/usr/bin/env python3
"""KubeOS LVM controller: reconcile LVMVolumeGroup / LVMThinPool objects into LVM.

WHEN   as a systemd service on EVERY node (kubeos-lvm-controller.service).
WHY    The Disks page used to run pvcreate/vgcreate/lvcreate through the console
       service: an HTTP request with no object and no status, so nothing recorded what
       was asked for or why it failed, and the CLI duplicated the same logic. This
       controller makes the object the source of truth, the way Headlamp's own pages
       are views of Kubernetes objects: it runs the LVM commands and writes the status.
       LVM is per-machine, so each node's controller only handles objects whose
       spec.nodeName is its own hostname.
SAFE   Re-runnable and idempotent: a Created object whose volume group / thin pool still
       exists is left alone; an Error object is retried on the next pass. It never
       deletes a volume group or a thin pool - deleting the object only forgets it.
"""
import json
import os
import re
import socket
import subprocess
import sys
import time

KUBECTL = "/usr/bin/kubectl"
PVCREATE = "/usr/sbin/pvcreate"
VGCREATE = "/usr/sbin/vgcreate"
LVCREATE = "/usr/sbin/lvcreate"
VGS = "/usr/sbin/vgs"
LSBLK = "/usr/bin/lsblk"
FINDMNT = "/usr/bin/findmnt"
PVS = "/usr/sbin/pvs"
POLL_SECONDS = 5
NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9+_.-]{0,126}$")
DEVICE_RE = re.compile(r"^/dev/(?:[a-z]+[a-z0-9]*|[a-z]+[a-z0-9]*n[0-9]+|mmcblk[0-9]+)$")
SIZE_RE = re.compile(r"^[0-9]{1,6}(?:\.[0-9]{1,3})?[mMgGtT]$")
KUBECONFIGS = ("/etc/kubernetes/admin.conf", "/etc/kubeos-dashboard/kubeconfig")


def log(message: str) -> None:
    print(f"kubeos-lvm-controller: {message}", flush=True)


def kubeconfig() -> str:
    for path in KUBECONFIGS:
        if os.path.exists(path):
            return path
    return ""


def run(argv: list, timeout: int = 120) -> tuple:
    try:
        done = subprocess.run(argv, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as reason:
        return False, str(reason)
    return done.returncode == 0, ((done.stdout or "") + (done.stderr or "")).strip()


def kubectl(conf: str, *args: str, stdin: str | None = None, timeout: int = 60) -> tuple:
    """(ok, stdout, stderr) - the callers need stdout (JSON) and stderr separately."""
    try:
        done = subprocess.run([KUBECTL, "--kubeconfig", conf, *args], input=stdin,
                              capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as reason:
        return False, "", str(reason)
    return done.returncode == 0, (done.stdout or ""), (done.stderr or "")


def refresh_report() -> None:
    """Refresh the ConfigMap the Disks page reads, instead of waiting for the timer."""
    run(["/usr/bin/systemctl", "start", "kubeos-disks-report.service"], timeout=30)


def patch_status(conf: str, kind: str, name: str, status: dict) -> None:
    ok, _, error = kubectl(conf, "patch", kind, name, "--subresource=status",
                           "--type=merge", "-p", json.dumps({"status": status}))
    if not ok:
        log(f"could not patch status of {kind}/{name}: {error}")


def vg_exists(name: str) -> bool:
    ok, groups = run([VGS, "--noheadings", "-o", "vg_name"])
    return ok and name in groups.split()


def lv_exists(name: str) -> bool:
    ok, lvs = run(["/usr/sbin/lvs", "--noheadings", "-o", "lv_name"])
    return ok and name in lvs.split()


def vg_facts(name: str) -> tuple:
    ok, out = run([VGS, "--noheadings", "--units", "g", "--nosuffix", "-o", "vg_size,vg_free", name])
    if not ok or not out.strip():
        return "", ""
    fields = out.split()
    return (fields[0] + "g" if len(fields) > 0 else "", fields[1] + "g" if len(fields) > 1 else "")


def create_vg(conf: str, obj: dict) -> None:
    name = obj["metadata"]["name"]
    spec = obj.get("spec") or {}
    vg_name = spec.get("name") or name
    device = spec.get("device") or ""
    generation = obj["metadata"].get("generation", 0)

    if not NAME_RE.match(vg_name):
        patch_status(conf, "lvmvolumegroup", name, {
            "phase": "Error", "message": "invalid volume group name", "observedGeneration": generation})
        return
    if not DEVICE_RE.match(device):
        patch_status(conf, "lvmvolumegroup", name, {
            "phase": "Error", "message": "invalid device path", "observedGeneration": generation})
        return
    if vg_exists(vg_name):
        size, free = vg_facts(vg_name)
        patch_status(conf, "lvmvolumegroup", name, {
            "phase": "Created", "message": "", "vgName": vg_name,
            "size": size, "free": free, "observedGeneration": generation})
        return
    if not os.path.exists(device):
        patch_status(conf, "lvmvolumegroup", name, {
            "phase": "Error", "message": f"{device} does not exist", "observedGeneration": generation})
        return
    ok, kind = run([LSBLK, "-ndo", "TYPE", device])
    if not ok or kind.strip() != "disk":
        patch_status(conf, "lvmvolumegroup", name, {
            "phase": "Error",
            "message": f"{device} is not a whole disk (lsblk says {kind.strip() or 'nothing'})",
            "observedGeneration": generation})
        return
    ok, mounted = run([FINDMNT, "-rn", "-S", device])
    if ok and mounted.strip():
        patch_status(conf, "lvmvolumegroup", name, {
            "phase": "Error", "message": f"{device} is mounted", "observedGeneration": generation})
        return
    ok, group = run([PVS, "--noheadings", "-o", "vg_name", device])
    if ok and group.strip():
        patch_status(conf, "lvmvolumegroup", name, {
            "phase": "Error",
            "message": f"{device} already belongs to volume group {group.strip()}",
            "observedGeneration": generation})
        return
    ok, children = run([LSBLK, "-rno", "NAME", device])
    if ok and len(children.strip().splitlines()) > 1:
        patch_status(conf, "lvmvolumegroup", name, {
            "phase": "Error", "message": f"{device} has partitions on it; refusing to overwrite it",
            "observedGeneration": generation})
        return
    ok, output = run([PVCREATE, "-ff", "-y", device])
    if not ok:
        patch_status(conf, "lvmvolumegroup", name, {
            "phase": "Error", "message": f"pvcreate failed: {output[-500:]}",
            "observedGeneration": generation})
        return
    ok, output = run([VGCREATE, vg_name, device])
    if not ok:
        patch_status(conf, "lvmvolumegroup", name, {
            "phase": "Error", "message": f"vgcreate failed: {output[-500:]}",
            "observedGeneration": generation})
        return
    size, free = vg_facts(vg_name)
    log(f"created volume group {vg_name} on {device}")
    refresh_report()
    patch_status(conf, "lvmvolumegroup", name, {
        "phase": "Created", "message": "", "vgName": vg_name,
        "size": size, "free": free, "observedGeneration": generation})


def create_thinpool(conf: str, obj: dict) -> None:
    name = obj["metadata"]["name"]
    spec = obj.get("spec") or {}
    lv_name = spec.get("name") or name
    vg_name = spec.get("volumeGroup") or ""
    size = spec.get("size") or ""
    generation = obj["metadata"].get("generation", 0)

    if not NAME_RE.match(lv_name) or not NAME_RE.match(vg_name):
        patch_status(conf, "lvmthinpool", name, {
            "phase": "Error", "message": "invalid name", "observedGeneration": generation})
        return
    if size and not SIZE_RE.match(size):
        patch_status(conf, "lvmthinpool", name, {
            "phase": "Error", "message": "invalid size (for example 8g, 512m, 1.5t)",
            "observedGeneration": generation})
        return
    if lv_exists(lv_name):
        patch_status(conf, "lvmthinpool", name, {
            "phase": "Created", "message": "", "lvName": lv_name,
            "size": size, "observedGeneration": generation})
        return
    if not vg_exists(vg_name):
        patch_status(conf, "lvmthinpool", name, {
            "phase": "Error", "message": f"volume group {vg_name} does not exist",
            "observedGeneration": generation})
        return
    argv = [LVCREATE, "--type", "thin-pool"]
    argv += ["-L", size] if size else ["-l", "100%FREE"]
    argv += ["-n", lv_name, vg_name]
    ok, output = run(argv)
    if not ok:
        patch_status(conf, "lvmthinpool", name, {
            "phase": "Error", "message": f"lvcreate failed: {output[-500:]}",
            "observedGeneration": generation})
        return
    log(f"created thin pool {lv_name} in {vg_name}")
    refresh_report()
    patch_status(conf, "lvmthinpool", name, {
        "phase": "Created", "message": "", "lvName": lv_name,
        "size": size, "observedGeneration": generation})


def main() -> int:
    conf = kubeconfig()
    if not conf:
        log("no kubeconfig found; this node cannot reconcile LVM objects")
        return 1
    host = socket.gethostname()
    log(f"watching LVM objects for node {host} every {POLL_SECONDS}s (kubeconfig {conf})")
    while True:
        for kind, plural, handler in (
            ("lvmvolumegroup", "lvmvolumegroups", create_vg),
            ("lvmthinpool", "lvmthinpools", create_thinpool),
        ):
            ok, out, error = kubectl(conf, "get", plural, "-o", "json", timeout=30)
            if not ok:
                log(f"cannot list {plural}: {error.strip()}")
                continue
            try:
                items = json.loads(out).get("items", [])
            except ValueError:
                log(f"cannot parse the {plural} list")
                continue
            for obj in items:
                spec = obj.get("spec") or {}
                if spec.get("nodeName") != host:
                    continue
                status = obj.get("status") or {}
                if status.get("phase") == "Created":
                    continue
                try:
                    handler(conf, obj)
                except Exception as reason:  # one bad object must not stop the loop
                    log(f"reconcile {kind}/{obj.get('metadata', {}).get('name', '?')} failed: {reason}")
        time.sleep(POLL_SECONDS)


if __name__ == "__main__":
    sys.exit(main())
