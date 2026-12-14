const assert = require("node:assert/strict");

// Called only after the fixed recovery CGI has installed B from the A card.
module.exports = async function onlineWorkflow({page, fixture, pilot, observe, click, upgraded, initial}) {
  const settings = "http://127.0.0.1:18800/cgi-bin/sendspin.cgi";
  const recovery = settings.replace("sendspin.cgi", "sendspin-update.cgi");
  const endpoint = settings.replace("sendspin.cgi", "sendspin-online.cgi");
  const transitions = [];
  function selection(point, observation, running, selected, previous) {
    const status = observation.status;
    assert.equal(status.running, fixture[running], point);
    assert.equal(status.selected, fixture[selected], point);
    assert.equal(status.previous, fixture[previous], point);
    assert.equal(status.pending_reboot, running !== selected, point);
    assert.deepEqual(observation.data, initial.data, point);
    transitions.push({point, running: status.running, selected: status.selected, previous: status.previous});
  }
  async function press(id, target, ok = true) {
    const [response] = await Promise.all([
      page.waitForResponse(r => r.url() === target && r.request().method() === "POST"),
      page.locator("#online-" + id).click(),
    ]);
    const reply = await response.json();
    assert.equal(reply.ok, ok, `${id}: ${JSON.stringify(reply)}`);
    return reply;
  }
  async function noRestart() {
    const observation = await observe();
    assert.equal(observation.pid, upgraded.pid);
    assert.equal(observation.reboots, upgraded.reboots);
    assert.deepEqual(observation.data, initial.data);
    return observation;
  }
  selection("manual .3 boot", upgraded, "B", "B", "A");
  await page.goto(settings);
  const offered = await press("check", endpoint);
  assert.equal(offered.release, fixture.online_release);
  await page.waitForFunction(tag => document.getElementById("online-available").textContent.includes(tag), offered.release);
  const rejected = [];
  const prematureInstall = [];
  for (const mode of ["damaged", "interrupted"]) {
    await pilot("asset/" + mode, "POST");
    const reply = await press("download", endpoint, false);
    rejected.push({mode, error: reply.error});
    const observation = await noRestart();
    selection(mode, observation, "B", "B", "A");
    assert.equal(observation.status.candidate, null);
    const install = page.locator("#online-install");
    if (await install.isEnabled() || await install.isVisible()) {
      prematureInstall.push({mode, ...await install.evaluate(node => ({
        hidden: node.hidden, disabled: node.disabled, computed_display: getComputedStyle(node).display,
      }))});
    }
    await press("check", endpoint);
  }
  await pilot("asset/valid", "POST");
  const verified = await press("download", endpoint);
  assert.equal(verified.candidate.id, fixture.C);
  assert.equal(verified.candidate.release, offered.release);
  selection("verified only", await noRestart(), "B", "B", "A");
  await press("install", recovery);
  selection("pending C", await noRestart(), "B", "C", "B");
  await press("cancel", recovery);
  selection("cancelled C", await noRestart(), "B", "B", "A");
  // Recheck/download to exercise a complete retry after cancel.
  await press("check", endpoint);
  await press("download", endpoint);
  await press("install", recovery);
  await page.screenshot({path: "/work/online-update-pending.png", fullPage: true});
  await press("reboot", recovery);
  const deadline = Date.now() + 6000;
  while ((await observe()).reboots === upgraded.reboots) {
    assert(Date.now() < deadline, "Explicit online reboot did not reach the sentinel");
    await new Promise(resolve => setTimeout(resolve, 50));
  }
  selection("online C boot", await pilot("boot", "POST"), "C", "C", "B");
  await page.goto(settings);
  assert.equal((await press("check", endpoint)).release, null, "Running release is not a newer update");
  await page.goto(recovery);
  await click("rollback");
  selection("rollback pending", await observe(), "C", "B", "C");
  selection("rollback boot", await pilot("boot", "POST"), "B", "B", "C");
  await pilot("break-helpers", "POST");
  await page.reload();
  assert.equal(await page.locator("#version-running").textContent(), fixture.to_release);
  await click("recover-factory");
  selection("fixed factory recovery", await observe(), "B", "A", "B");
  const traffic = await pilot("traffic");
  for (const mode of ["damaged", "interrupted", "valid"]) {
    assert(traffic.some(r => r.host === "release-assets.githubusercontent.com" && r.mode === mode));
  }
  assert.deepEqual(prematureInstall, [], "Install must not be offered after a rejected download");
  return {upgrade_rollback: "A -> B -> C -> B", transitions, rejected, tls_fixture_requests: traffic,
          release_checked: offered.release, verified_generation: verified.candidate.id,
          paired_encrypted_reconnect_with_restored_volume_23_and_mute: true};
};
