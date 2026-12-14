(() => {
  "use strict";
  const endpoint = "/cgi-bin/sendspin-update.cgi";
  const token = document.querySelector('input[name="csrf_token"]').value;
  const fileInput = document.getElementById("update-file");
  const message = document.getElementById("message");
  const progress = document.getElementById("upload-progress");
  const controls = Array.from(document.querySelectorAll("button, input[type=file]"));
  let status = JSON.parse(document.getElementById("update-status").textContent);
  let candidate = null;
  let busy = false;

  function tell(text, error = false) {
    message.textContent = text;
    message.classList.toggle("error", error);
  }

  function render() {
    for (const role of ["running", "selected", "previous"]) {
      document.getElementById("version-" + role).textContent = status.releases[status[role]]?.release || "None";
    }
    document.getElementById("pending-message").textContent = status.reboot_requested
      ? "Reboot requested. Refresh after the device restarts."
      : status.pending_reboot ? "A release is selected for the next boot." : "No update is pending.";
    document.getElementById("recovery-message").textContent = [status.recovery, status.error].filter(Boolean).join(". ");
    document.querySelector('[data-action="reboot"]').hidden = !status.pending_reboot;
    document.querySelector('[data-action="cancel-pending"]').hidden = !status.pending_reboot || !status.running;
    document.querySelector('[data-action="rollback"]').hidden = status.pending_reboot || !status.previous;
    document.getElementById("candidate-panel").hidden = !candidate;
    if (candidate) {
      document.getElementById("candidate-version").textContent = candidate.release;
      document.getElementById("candidate-target").textContent = "Compatible with piCorePlayer " + candidate.pcp_version + " (ARM64).";
    }
    for (const control of controls) control.disabled = busy || status.reboot_requested;
    document.getElementById("upload-button").disabled ||= status.pending_reboot;
    fileInput.disabled ||= status.pending_reboot;
    document.querySelector('[data-action="install"]').disabled ||= !candidate || status.pending_reboot || candidate.id === status.running;
  }

  function accept(reply) {
    if (!reply || !reply.ok || !reply.status) throw new Error(reply?.error || "The device returned an invalid response.");
    status = reply.status;
    if (reply.candidate) candidate = reply.candidate;
    tell(reply.message || "Done.");
  }

  document.getElementById("upload-form").addEventListener("submit", (event) => {
    event.preventDefault();
    if (busy) return;
    const file = fileInput.files[0];
    if (!file || !file.size || file.size > 64 * 1024 * 1024) {
      tell("Choose a signed update bundle no larger than 64 MiB.", true);
      return;
    }
    candidate = null;
    busy = true;
    progress.hidden = false;
    progress.value = 0;
    tell("Uploading and verifying…");
    render();
    const request = new XMLHttpRequest();
    request.open("POST", endpoint);
    request.responseType = "json";
    request.setRequestHeader("Content-Type", "application/octet-stream");
    request.upload.addEventListener("progress", (event) => {
      if (event.lengthComputable) progress.value = Math.round(event.loaded * 100 / event.total);
    });
    request.addEventListener("load", () => {
      try { accept(request.response); } catch (error) { tell(error.message, true); }
    });
    request.addEventListener("error", () => tell("Upload interrupted. Check the connection and try again.", true));
    request.addEventListener("loadend", () => { busy = false; progress.hidden = true; render(); });
    request.send(new Blob([token + "\n", file], { type: "application/octet-stream" }));
  });

  for (const button of document.querySelectorAll("button[data-action]")) {
    button.addEventListener("click", async () => {
      if (busy) return;
      const action = button.dataset.action;
      const body = new URLSearchParams({ action, csrf_token: token });
      if (action === "install") {
        if (!candidate) return;
        body.set("generation", candidate.id);
      }
      busy = true;
      render();
      try {
        const reply = await fetch(endpoint, { method: "POST", body, cache: "no-store", credentials: "same-origin" });
        accept(await reply.json());
      } catch (error) {
        tell(error.message || "Could not contact the device. Refresh to check its current state.", true);
      } finally {
        busy = false;
        render();
      }
    });
  }
  render();
})();
