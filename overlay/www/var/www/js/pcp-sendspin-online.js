(() => {
  "use strict";
  const online = "/cgi-bin/sendspin-online.cgi";
  const fixed = "/cgi-bin/sendspin-update.cgi";
  const el = (name) => document.getElementById("online-" + name);
  let token, status, candidate, available, busy;

  function render() {
    if (!status) return;
    const release = (key) => status.releases[status[key]]?.release || "Unknown";
    el("running").textContent = release("running");
    el("pending").textContent = status.pending_reboot ? release("selected") + " (pending)" : "No change";
    el("available").textContent = available === undefined ? "Not checked" : available || "No newer release found";
    el("download").hidden = !available || !!candidate || status.pending_reboot;
    el("install").hidden = !candidate || candidate.id !== status.candidate || status.pending_reboot;
    el("cancel").hidden = !status.pending_reboot;
    el("reboot").hidden = !status.pending_reboot;
    for (const id of ["check", "download", "install", "cancel", "reboot"]) {
      el(id).disabled = el(id).hidden || busy || !token || status.reboot_requested;
    }
  }

  async function request(url, body) {
    const response = await fetch(url, { method: body ? "POST" : "GET", credentials: "same-origin", cache: "no-store", body });
    const reply = await response.json();
    if (!response.ok || !reply.ok || !reply.status) throw new Error(reply.error || "Update service unavailable");
    status = reply.status;
    return reply;
  }

  async function act(action) {
    if (busy) return;
    busy = true;
    const isOnline = action === "check" || action === "download";
    if (isOnline) {
      candidate = null;
      el("message").textContent = action === "check" ? "Checking GitHub…" : "Downloading and verifying…";
    }
    render();
    try {
      const body = new URLSearchParams({ action, csrf_token: token });
      if (action === "install") body.set("generation", candidate.id);
      const reply = await request(isOnline ? online : fixed, body);
      if (isOnline) available = reply.release;
      if (action === "download") {
        candidate = reply.candidate;
        el("message").textContent = "Verified " + candidate.release + ". Install for the next boot when ready.";
      } else {
        el("message").textContent = reply.message || "Check complete.";
      }
    } catch (error) {
      if (action === "check") available = undefined;
      el("message").textContent = error.message || "Request interrupted. Refresh and retry.";
    } finally {
      busy = false;
      render();
    }
  }

  for (const [id, action] of [["check", "check"], ["download", "download"], ["install", "install"],
                              ["cancel", "cancel-pending"], ["reboot", "reboot"]]) {
    el(id).addEventListener("click", () => act(action));
  }
  request(online).then((reply) => {
    token = reply.csrf_token;
    render();
  }).catch(() => {
    el("running").textContent = el("pending").textContent = "Unavailable";
    el("message").textContent = "Could not read update status. Refresh or open Updates and recovery.";
  });
})();
