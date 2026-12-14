const assert = require("node:assert/strict");
const fs = require("node:fs");
const { chromium } = require("/work/browser-tools/package");

(async () => {
  const browser = await chromium.launch({ headless: true, executablePath: process.env.CHROMIUM_SHELL });
  const page = await browser.newPage({ viewport: { width: 1100, height: 900 } });
  const errors = [];
  page.on("pageerror", error => errors.push(error.message));
  const url = "http://127.0.0.1:18800/cgi-bin/sendspin-update.cgi";
  const fixture = JSON.parse(fs.readFileSync("/work/fixture.json", "utf8"));
  async function pilot(action, method = "GET") {
    const response = await fetch("http://127.0.0.1:18799/" + action, { method });
    const text = await response.text();
    assert(response.ok, text);
    return JSON.parse(text);
  }
  async function observe() {
    return await (await fetch("http://127.0.0.1:18799/observe")).json();
  }
  async function click(action) {
    const response = page.waitForResponse(r => r.url() === url && r.request().method() === "POST");
    await page.locator(`[data-action="${action}"]`).click();
    const reply = await (await response).json();
    assert(reply.ok, JSON.stringify(reply));
    return reply;
  }
  try {
    const online = process.argv[2] === "online";
    if (process.argv[2] === "pairing" || online) {
      await require("./pairing-browser.cjs")(page);
    }
    await page.goto(url);
    await page.locator("#upload-button").waitFor();
    const initial = await observe();
    assert.equal(initial.status.running, fixture.A);
    await page.locator("#update-file").setInputFiles("/work/B/update.pcpsu");
    const uploaded = page.waitForResponse(r => r.url() === url && r.request().method() === "POST");
    await page.locator("#upload-button").click();
    const reply = await (await uploaded).json();
    assert(reply.ok, JSON.stringify(reply));
    await page.locator("#candidate-panel").waitFor();
    assert.equal(await page.locator("#candidate-version").textContent(), fixture.to_release);
    assert.equal((await observe()).status.selected, fixture.A);
    await page.screenshot({ path: "/work/update-preview-desktop.png", fullPage: true });
    await click("install");
    const pending = await observe();
    assert.equal(pending.status.selected, fixture.B);
    assert.equal(pending.status.running, fixture.A);
    assert.equal(pending.pid, initial.pid);
    assert.deepEqual(pending.data, initial.data);
    assert.equal(pending.rebooted, false);
    await page.setViewportSize({ width: 360, height: 800 });
    assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    await page.screenshot({ path: "/work/update-pending-mobile.png", fullPage: true });
    await click("cancel-pending");
    assert.equal((await observe()).status.selected, fixture.A);
    await click("install");
    await click("reboot");
    const rebootDeadline = Date.now() + 6000;
    while (!(await observe()).rebooted) {
      assert(Date.now() < rebootDeadline, "Explicit reboot sentinel did not run");
      await new Promise(resolve => setTimeout(resolve, 50));
    }
    assert.equal((await observe()).pid, initial.pid);
    await pilot("boot", "POST");
    await page.reload();
    const upgraded = await observe();
    assert.equal(upgraded.status.running, fixture.B);
    assert.deepEqual(upgraded.data, initial.data);
    if (online) {
      const result = await require("./online-browser.cjs")({page, fixture, pilot, observe, click, upgraded, initial});
      assert.deepEqual(errors, []);
      fs.writeFileSync("/work/target-result.json", JSON.stringify({
        ...result, from_release: fixture.from_release, manual_release: fixture.to_release,
        browser: await browser.version(), physical_reboot: false,
      }));
      return;
    }
    await click("rollback");
    assert.equal((await observe()).pid, upgraded.pid);
    await pilot("boot", "POST");
    await page.reload();
    assert.equal((await observe()).status.running, fixture.A);
    await pilot("break-helpers", "POST");
    await page.reload();
    assert.equal(await page.locator("#version-running").textContent(), fixture.from_release);
    await click("recover-factory");
    assert.deepEqual((await observe()).data, initial.data);
    assert.deepEqual(errors, []);
    fs.writeFileSync("/work/target-result.json", JSON.stringify({
      upgrade_rollback: "A -> B -> A", browser: await browser.version(),
      from_release: fixture.from_release, to_release: fixture.to_release,
      protected_http_upload_install_cancel_rollback: true, desktop_mobile_layout: true,
      production_player_pid_preserved_before_reboot: true, player_data_preserved: true,
      recovery_without_replaceable_helpers: true, no_automatic_reboot: true,
      explicit_reboot_sentinel: true,
      physical_reboot: false
    }));
  } finally {
    await browser.close();
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
