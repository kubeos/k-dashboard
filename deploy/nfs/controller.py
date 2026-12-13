#!/usr/bin/env python3
"""KubeOS NFS controller: reconcile NFSExport objects into mounts and PV/PVCs.

WHEN   as a systemd service on the control plane (kubeos-nfs-controller.service).
WHY    The dashboard's NFS page used to create a PV/PVC by hand and mount the export
       on demand through the console service. That left three sources of truth (the
       page, the CLI, the mount) and no repair: a reboot or an NFS server restart
       left the mount gone until someone browsed again. This controller makes the
       NFSExport object the single source of truth, the way Headlamp's own pages are
       views of Kubernetes objects: it mounts the export, creates the PV/PVC, writes
       the status, and re-reconciles every few seconds.
SAFE   Re-runnable and idempotent: it only creates what is missing, patches the status
       it owns, and never deletes a PV whose NFSExport still exists. A finalizer makes
       deletion clean even if the controller was down when the object was removed.
"""
import hashlib
import json
import os
import re
import subprocess
import sys
import time

KUBECONFIG = os.environ.get("KUBEOS_NFS_KUBECONFIG", "/etc/kubernetes/admin.conf")
KUBECTL = "/usr/bin/kubectl"
MOUNT = "/usr/bin/mount"
UMOUNT = "/usr/bin/umount"
MOUNT_ROOT = "/run/kubeos-nfs"
STORAGE_CLASS = "nfs-static"
FINALIZER = "storage.kubeos.io/nfs-cleanup"
POLL_SECONDS = 5
DEFAULT_OPTIONS = "nfsvers=4.1,hard,timeo=600,retrans=2"
DEFAULT_CAPACITY = "20Gi"
DEFAULT_ACCESS = "ReadWriteMany"
DEFAULT_RECLAIM = "Retain"

SERVER_RE = re.compile(r"^[A-Za-z0-9._:\[\]-]+$")
PATH_RE = re.compile(r"^/[A-Za-z0-9._/ :-]*$")
OPTIONS_RE = re.compile(r"^[A-Za-z0-9._=:@/-]+(,[A-Za-z0-9._=:@/-]+)*$")


def log(message: str) -> None:
    print(f"kubeos-nfs-controller: {message}", flush=True)


def run(argv: list, stdin: str | None = None, timeout: int = 60) -> tuple:
    """Run a command and return (ok, stdout, stderr). Never raises."""
    try:
        done = subprocess.run(
            argv,
            input=stdin,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except (OSError, subprocess.TimeoutExpired) as reason:
        return False, "", str(reason)
    return done.returncode == 0, done.stdout, done.stderr


def kubectl(*args: str, stdin: str | None = None, timeout: int = 60) -> tuple:
    return run([KUBECTL, "--kubeconfig", KUBECONFIG, *args], stdin=stdin, timeout=timeout)


def mountpoint_for(server: str, path: str) -> str:
    # Same key as console.py's nfs_mountpoint (sha256(server:export)[:16]), so the
    # dashboard's browse reuses the mount this controller keeps alive instead of
    # mounting the same export a second time.
    key = hashlib.sha256(f"{server}:{path}".encode()).hexdigest()[:16]
    return os.path.join(MOUNT_ROOT, key)


def is_mounted(point: str) -> bool:
    try:
        with open("/proc/mounts", "r", encoding="utf-8") as handle:
            for line in handle:
                fields = line.split()
                if len(fields) > 1 and fields[1] == point:
                    return True
    except OSError:
        pass
    return False


def mount_export(server: str, path: str, options: str, point: str) -> tuple:
    """Mount the export if it is not mounted. Returns (ok, message)."""
    if is_mounted(point):
        return True, ""
    os.makedirs(point, exist_ok=True)
    ok, _, error = run([MOUNT, "-t", "nfs", "-o", options, f"{server}:{path}", point], timeout=60)
    if not ok:
        return False, error.strip() or "mount failed"
    return True, ""


def unmount_export(point: str) -> None:
    if is_mounted(point):
        ok, _, error = run([UMOUNT, point], timeout=30)
        if not ok:
            run([UMOUNT, "-l", point], timeout=30)
            log(f"lazy unmount of {point}: {error.strip()}")


def ensure_storage_class() -> None:
    ok, _, _ = kubectl("get", "storageclass", STORAGE_CLASS)
    if ok:
        return
    manifest = f"""apiVersion: storage.k8s.io/v1
kind: StorageClass
metadata:
  name: {STORAGE_CLASS}
  labels:
    kubeos.in/component: nfs
provisioner: kubernetes.io/no-provisioner
volumeBindingMode: Immediate
reclaimPolicy: Retain
"""
    ok, _, error = kubectl("apply", "-f", "-", stdin=manifest)
    if ok:
        log(f"created StorageClass {STORAGE_CLASS}")
    else:
        log(f"could not create StorageClass {STORAGE_CLASS}: {error.strip()}")


def ensure_pv(export: dict, spec: dict) -> tuple:
    """Create the PV if it is missing. Returns (ok, pvName, message)."""
    name = export["metadata"]["name"]
    ok, _, _ = kubectl("get", "pv", name)
    if ok:
        return True, name, ""
    options = [item for item in (spec.get("mountOptions") or DEFAULT_OPTIONS).split(",") if item]
    manifest = f"""apiVersion: v1
kind: PersistentVolume
metadata:
  name: {name}
  labels:
    kubeos.in/component: nfs
  annotations:
    kubeos.io/export: "{spec['server']}:{spec['path']}"
spec:
  capacity:
    storage: {spec.get('capacity') or DEFAULT_CAPACITY}
  accessModes:
    - {spec.get('accessMode') or DEFAULT_ACCESS}
  volumeMode: Filesystem
  storageClassName: {STORAGE_CLASS}
  persistentVolumeReclaimPolicy: {spec.get('reclaimPolicy') or DEFAULT_RECLAIM}
  mountOptions:
{os.linesep.join('    - ' + item for item in options)}
  nfs:
    server: {spec['server']}
    path: {spec['path']}
    readOnly: {'true' if (spec.get('accessMode') or DEFAULT_ACCESS) == 'ReadOnlyMany' else 'false'}
"""
    ok, _, error = kubectl("apply", "-f", "-", stdin=manifest)
    if not ok:
        return False, name, error.strip()
    log(f"created PV {name}")
    return True, name, ""


def ensure_pvc(export: dict, spec: dict, pv_name: str) -> tuple:
    """Create the claim if the export asks for one. Returns (ok, pvcName, message)."""
    claim = spec.get("claim") or {}
    name = claim.get("name")
    namespace = claim.get("namespace")
    if not name or not namespace:
        return True, "", ""
    ok, _, _ = kubectl("get", "pvc", "-n", namespace, name)
    if ok:
        return True, f"{namespace}/{name}", ""
    manifest = f"""apiVersion: v1
kind: PersistentVolumeClaim
metadata:
  name: {name}
  namespace: {namespace}
  labels:
    kubeos.in/component: nfs
spec:
  accessModes:
    - {spec.get('accessMode') or DEFAULT_ACCESS}
  storageClassName: {STORAGE_CLASS}
  volumeName: {pv_name}
  resources:
    requests:
      storage: {spec.get('capacity') or DEFAULT_CAPACITY}
"""
    ok, _, error = kubectl("apply", "-f", "-", stdin=manifest)
    if not ok:
        return False, f"{namespace}/{name}", error.strip()
    log(f"created PVC {namespace}/{name} -> {pv_name}")
    return True, f"{namespace}/{name}", ""


def patch_status(name: str, status: dict) -> None:
    payload = json.dumps({"status": status})
    ok, _, error = kubectl(
        "patch", "nfsexport", name, "--subresource=status", "--type=merge", "-p", payload
    )
    if not ok:
        log(f"could not patch status of {name}: {error.strip()}")


def set_finalizer(name: str, present: bool) -> None:
    finalizers = [FINALIZER] if present else []
    payload = json.dumps({"metadata": {"finalizers": finalizers}})
    kubectl("patch", "nfsexport", name, "--type=merge", "-p", payload)


def validate(spec: dict) -> str:
    server = spec.get("server") or ""
    path = spec.get("path") or ""
    options = spec.get("mountOptions") or DEFAULT_OPTIONS
    if not SERVER_RE.match(server):
        return "invalid NFS server"
    if not PATH_RE.match(path) or ".." in path:
        return "invalid NFS export path"
    if not OPTIONS_RE.match(options):
        return "invalid mount options"
    return ""


def reconcile(export: dict) -> None:
    name = export["metadata"]["name"]
    spec = export.get("spec") or {}
    generation = export["metadata"].get("generation", 0)

    if export["metadata"].get("deletionTimestamp"):
        cleanup(export)
        return

    set_finalizer(name, True)

    problem = validate(spec)
    if problem:
        patch_status(name, {"phase": "Error", "message": problem, "observedGeneration": generation})
        return

    server = spec["server"]
    path = spec["path"]
    options = spec.get("mountOptions") or DEFAULT_OPTIONS
    point = mountpoint_for(server, path)

    ok, message = mount_export(server, path, options, point)
    if not ok:
        patch_status(name, {
            "phase": "Error",
            "message": f"mount failed: {message}",
            "mountPoint": point,
            "observedGeneration": generation,
        })
        return

    ensure_storage_class()
    pv_ok, pv_name, pv_error = ensure_pv(export, spec)
    if not pv_ok:
        patch_status(name, {
            "phase": "Error",
            "message": f"PV failed: {pv_error}",
            "mountPoint": point,
            "observedGeneration": generation,
        })
        return

    pvc_ok, pvc_name, pvc_error = ensure_pvc(export, spec, pv_name)
    if not pvc_ok:
        patch_status(name, {
            "phase": "Error",
            "message": f"PVC failed: {pvc_error}",
            "mountPoint": point,
            "pvName": pv_name,
            "observedGeneration": generation,
        })
        return

    patch_status(name, {
        "phase": "Mounted",
        "message": "",
        "mountPoint": point,
        "pvName": pv_name,
        "pvcName": pvc_name,
        "observedGeneration": generation,
    })


def cleanup(export: dict) -> None:
    name = export["metadata"]["name"]
    spec = export.get("spec") or {}
    point = mountpoint_for(spec.get("server") or "", spec.get("path") or "")
    unmount_export(point)
    # Order matters: a Bound PV cannot be deleted while its claimRef points at a PVC, so
    # delete the claim first and clear the claimRef before deleting the PV. Without this
    # the PV sits in Terminating for ever and the finalizer never clears (measured on
    # 192.168.122.5, 2026-12-13).
    claim = spec.get("claim") or {}
    if claim.get("name") and claim.get("namespace"):
        kubectl("delete", "pvc", "-n", claim["namespace"], claim["name"],
                "--ignore-not-found", "--wait=false")
    kubectl("patch", "pv", name, "--type=merge", "-p", '{"spec":{"claimRef":null}}')
    ok, _, error = kubectl("delete", "pv", name, "--ignore-not-found", "--wait=false")
    if not ok:
        log(f"could not delete PV {name}: {error.strip()}")
    else:
        log(f"cleaned up {name}")
    set_finalizer(name, False)


def main() -> int:
    if not os.path.exists(KUBECONFIG):
        log(f"no kubeconfig at {KUBECONFIG}; this node is not a control plane")
        return 1
    os.makedirs(MOUNT_ROOT, exist_ok=True)
    log(f"watching NFSExport objects every {POLL_SECONDS}s (kubeconfig {KUBECONFIG})")
    while True:
        ok, out, error = kubectl("get", "nfsexports", "-o", "json", timeout=30)
        if not ok:
            log(f"cannot list NFSExport objects: {error.strip()}")
            time.sleep(POLL_SECONDS)
            continue
        try:
            items = json.loads(out).get("items", [])
        except ValueError:
            log("cannot parse the NFSExport list")
            time.sleep(POLL_SECONDS)
            continue
        for export in items:
            try:
                reconcile(export)
            except Exception as reason:  # one bad object must not stop the loop
                log(f"reconcile {export.get('metadata', {}).get('name', '?')} failed: {reason}")
        time.sleep(POLL_SECONDS)


if __name__ == "__main__":
    sys.exit(main())
