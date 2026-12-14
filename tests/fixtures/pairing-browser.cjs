const assert = require("node:assert/strict");
const fs = require("node:fs");

module.exports = async function pairingWorkflow(page) {
  const endpoint = "http://127.0.0.1:18800/cgi-bin/sendspin.cgi";
  const errors = [];
  let polls = 0;
  page.on("pageerror", error => errors.push(error.message));
  page.on("request", request => {
    if (request.url() === endpoint && request.postData()?.includes("ACTION=Pairing+status")) polls += 1;
  });
  async function control(action, body) {
    const response = await fetch("http://127.0.0.1:18799/" + action, {
      method: body === undefined ? "GET" : "POST",
      headers: { "Content-Type": "application/json" }, body: body === undefined ? undefined : JSON.stringify(body)
    });
    const text = await response.text();
    assert(response.ok, text);
    return JSON.parse(text);
  }
  async function textContains(text) {
    await page.waitForFunction(text => document.getElementById("pairing-message")?.textContent.includes(text), text);
  }
  async function activeCode() {
    await page.waitForFunction(() => /^[0-9]{6}$/.test(document.getElementById("pairing-code")?.textContent));
    return page.locator("#pairing-code").textContent();
  }
  async function stoppedPolling() {
    const before = polls;
    await page.waitForTimeout(2400);
    assert.equal(polls, before);
    assert.equal(await page.locator("#pairing-code").textContent(), "");
  }
  const initial = await control("observe");
  await page.goto(endpoint);
  await page.locator('#pairing-actions input[value="Show pairing code"]').waitFor();
  assert.equal(polls, 0, "GET must not start monitoring");
  await page.locator('#pairing-actions input[value="Show pairing code"]').click();
  await textContains("Waiting for a pairing request");
  await page.evaluate(() => {
    Object.defineProperty(document, "hidden", { configurable: true, get: () => true });
    document.dispatchEvent(new Event("visibilitychange"));
  });
  await stoppedPolling();
  await page.evaluate(() => {
    Object.defineProperty(document, "hidden", { configurable: true, get: () => false });
    document.dispatchEvent(new Event("visibilitychange"));
  });
  await textContains("Waiting for a pairing request");
  await page.clock.install();
  await page.clock.fastForward(120001);
  await textContains("Monitoring timed out");
  await stoppedPolling();
  await page.clock.resume();
  await page.locator("#pairing-retry").click();
  await textContains("Waiting for a pairing request");
  await page.evaluate(() => window.dispatchEvent(new PageTransitionEvent("pagehide")));
  await stoppedPolling();
  await page.locator('#pairing-actions input[value="Show pairing code"]').click();
  await control("pair/start", {});
  await activeCode();
  await page.locator("#pairing-close").click();
  await stoppedPolling();
  await page.locator('#pairing-actions input[value="Show pairing code"]').click();
  await activeCode();
  await control("pair/cancel", {});
  await textContains("ended or expired");
  await stoppedPolling();
  await page.locator("#pairing-retry").click();
  await control("pair/start", {});
  const code = await activeCode();
  const paired = await control("pair/submit", { code });
  assert(paired.paired && paired.encrypted);
  await textContains("Paired with the current server");
  await stoppedPolling();
  assert.equal((await control("observe")).pid, initial.pid);
  await page.locator("#pairing-guide").screenshot({ path: "/work/pairing-confirmed.png" });
  assert.deepEqual(errors, []);
  fs.writeFileSync("/work/pairing-result.json", JSON.stringify({
    reference_server: "aiosendspin 10.0.0", real_encrypted_dynamic_code_pairing: true,
    explicit_paired_confirmation: true, no_player_restart: true, polling_stops_on_success_close_end_timeout: true,
    hidden_pause_and_resume: true, pagehide_stops_monitoring: true, stale_codes_cleared: true, idle_waits_and_ended_is_not_success: true,
    lifecycle_clock_and_visibility_simulated: true, installed_music_assistant: false
  }));
};
