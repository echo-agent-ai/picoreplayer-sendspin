(() => {
  "use strict";
  const form = document.getElementById("pairing-actions");
  const panel = document.getElementById("pairing-guide");
  const message = document.getElementById("pairing-message");
  const code = document.getElementById("pairing-code");
  const codeRow = document.getElementById("pairing-code-row");
  const retry = document.getElementById("pairing-retry");
  const POLL_MS = 2000;
  const WINDOW_MS = 120000;
  let open = false;
  let sawActive = false;
  let deadline = 0;
  let generation = 0;
  let request = null;
  let timer = null;
  let expiry = null;

  function clearCode() {
    code.textContent = "";
    codeRow.hidden = true;
    const manual = document.getElementById("pairing-manual-code");
    if (manual) { manual.textContent = ""; manual.hidden = true; }
  }

  function interrupt() {
    generation += 1;
    clearTimeout(timer);
    timer = null;
    if (request) request.abort();
    request = null;
    clearCode();
  }

  function finish(text) {
    open = false;
    interrupt();
    clearTimeout(expiry);
    message.textContent = text;
    retry.hidden = false;
  }

  function expired() {
    finish("Monitoring timed out. Click Try again, then start pairing in Music Assistant.");
  }

  function valid(snapshot) {
    return snapshot && ["active", "idle", "paired", "stopped", "unavailable"].includes(snapshot.state)
      && ["paired", "unpaired", "unknown"].includes(snapshot.trust)
      && typeof snapshot.code === "string"
      && (snapshot.code === "" || (snapshot.state === "active" && /^[0-9]{6}$/.test(snapshot.code)))
      && (snapshot.state !== "paired" || snapshot.trust === "paired");
  }

  async function poll() {
    if (!open || document.hidden || request) return;
    if (Date.now() >= deadline) { expired(); return; }
    const current = generation;
    const controller = new AbortController();
    request = controller;
    try {
      const response = await fetch("sendspin.cgi", {
        method: "POST", cache: "no-store", credentials: "same-origin", signal: controller.signal,
        body: new URLSearchParams({ ACTION: "Pairing status", CSRF_TOKEN: form.elements.CSRF_TOKEN.value })
      });
      const snapshot = await response.json();
      if (current !== generation || !open || document.hidden) return;
      if (!response.ok || !valid(snapshot)) throw new Error("Pairing status is unavailable. Check the player and try again.");
      clearCode();
      if (snapshot.state === "paired") {
        finish("Paired with the current server.");
      } else if (snapshot.state === "active") {
        sawActive = true;
        if (snapshot.code) {
          code.textContent = snapshot.code;
          codeRow.hidden = false;
          message.textContent = "Enter this code in Music Assistant. Waiting for confirmation…";
        } else {
          message.textContent = "Pairing is in progress. Waiting for a code or confirmation…";
        }
      } else if (snapshot.state === "idle") {
        if (sawActive) finish("The pairing attempt ended or expired. Click Try again to monitor a new attempt.");
        else message.textContent = "Waiting for a pairing request. Start pairing in Music Assistant.";
      } else if (snapshot.state === "stopped") {
        finish("Player is stopped. Start Sendspin, then try again.");
      } else {
        finish("Pairing status is unavailable. Check the player and try again.");
      }
    } catch (error) {
      if (current === generation && open && error.name !== "AbortError") finish(error.message);
    } finally {
      if (current === generation) {
        request = null;
        if (open && !document.hidden) timer = setTimeout(poll, POLL_MS);
      }
    }
  }

  function begin() {
    interrupt();
    clearTimeout(expiry);
    open = true;
    sawActive = false;
    deadline = Date.now() + WINDOW_MS;
    panel.hidden = false;
    retry.hidden = true;
    message.textContent = "Checking pairing status…";
    expiry = setTimeout(expired, WINDOW_MS);
    poll();
  }

  form.addEventListener("submit", event => {
    if (event.submitter?.value !== "Show pairing code") return;
    event.preventDefault();
    begin();
  });
  retry.addEventListener("click", begin);
  document.getElementById("pairing-close").addEventListener("click", () => {
    finish("");
    panel.hidden = true;
  });
  document.addEventListener("visibilitychange", () => {
    if (!open) return;
    interrupt();
    if (document.hidden) message.textContent = "Monitoring paused while this page is hidden.";
    else if (Date.now() >= deadline) expired();
    else poll();
  });
  window.addEventListener("pagehide", () => { finish(""); panel.hidden = true; });
})();
