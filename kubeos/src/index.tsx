/**
 * KubeOS branding plugin for Headlamp.
 *
 * Everything visual - the logo, the theme, the document title, the favicon and the About
 * dialog - is built into the frontend fork (deploy/frontend/). This plugin now only carries
 * the KubeOS pages and the node-health card.
 */
// Disks is imported FIRST of the KubeOS pages: Headlamp appends plugin entries after its own, and the
// order of these imports is the order they appear. It used to be moved into position with DOM surgery,
// which broke other groups' child lists (see the note in disks.tsx).
// The Disks pages (LVM, LVM-Thin) are now built into the frontend (fork); the plugin no
// longer registers them.
// import "./disks";
// The "Add node" page: join further machines to this cluster from the dashboard.
// It is now built into the frontend (fork), so a hard refresh on it no longer races the
// plugin load; the plugin no longer registers it.
// import "./addnode";
// The "Helm" section: the releases on this node and the operations on them (install,
// upgrade, rollback, uninstall). It runs helm on the host through kubeos-console.service,
// so no button creates a Pod.
import "./helm";
// The "NFS" page: attaches an existing NFS export as a PersistentVolume. It
// registers itself INSIDE Headlamp's Storage section (sidebar parent 'storage'),
// because that is where a user looks for storage.
// The NFS page is now built into the frontend (pilot for the fork); the plugin no
// longer registers it. Restore this import if the fork is abandoned.
// import "./nfs";
// Restart / Power off / Shell buttons in the top bar. Imported for its side
// effect: it calls registerAppBarAction. They act on the NODE, so they belong in
// the header rather than on a resource page.
// The node actions (Restart / Power off / Shell) are now built into the frontend's top
// bar (pilot for the fork); the plugin no longer registers them.
// import "./nodeactions";
// The node health card on the Node page: systemd, disks and versions, read from the host.
import "./nodehealth";
// The etcd snapshots page: take/list/download backups through the node's own console.
import "./snapshots";
// The "Rebalance" page: move pods off over-full nodes onto the ones with room.
// Kubernetes never moves a running pod by itself, so this is a deliberate action.
import "./rebalance";
// The "Notifications" page: the administrator's address and the SMTP relay that
// delivers this node's alerts. The address is set by the installer; the relay is
// configured here because an address alone cannot send mail.
import "./notifications";
