import assert from "node:assert/strict";

const endpoint = process.env.CHROME_CDP ?? "http://127.0.0.1:9222";
const origin = process.env.DASHBOARD_URL ?? "http://127.0.0.1:4173/";
const token = process.env.SENTINELGATE_ADMIN_TOKEN;
assert.ok(token, "temporary gateway administrator credential must be supplied");
const browser = await fetch(`${endpoint}/json/version`).then((response) => response.json());
const socket = new WebSocket(browser.webSocketDebuggerUrl);
await new Promise((resolve, reject) => {
  socket.addEventListener("open", resolve, { once: true });
  socket.addEventListener("error", reject, { once: true });
});

let sequence = 0;
const pending = new Map();
socket.addEventListener("message", (event) => {
  const message = JSON.parse(event.data);
  if (message.id && pending.has(message.id)) {
    const callbacks = pending.get(message.id);
    pending.delete(message.id);
    message.error ? callbacks.reject(new Error(message.error.message)) : callbacks.resolve(message.result);
  }
});

function command(method, params = {}, sessionId) {
  const id = ++sequence;
  return new Promise((resolve, reject) => {
    pending.set(id, { resolve, reject });
    socket.send(JSON.stringify({ id, method, params, ...(sessionId ? { sessionId } : {}) }));
  });
}

const { targetId } = await command("Target.createTarget", { url: "about:blank" });
const { sessionId } = await command("Target.attachToTarget", { targetId, flatten: true });
await command("Page.enable", {}, sessionId);
await command("Runtime.enable", {}, sessionId);
await command("Page.navigate", { url: origin }, sessionId);

async function evaluate(expression) {
  const { result, exceptionDetails } = await command(
    "Runtime.evaluate",
    { expression, awaitPromise: true, returnByValue: true },
    sessionId,
  );
  assert.equal(exceptionDetails, undefined, `page evaluation failed: ${JSON.stringify(exceptionDetails)}`);
  return result.value;
}

async function pressKey(key, code, windowsVirtualKeyCode) {
  await command("Input.dispatchKeyEvent", { type: "keyDown", key, code, windowsVirtualKeyCode }, sessionId);
  await command("Input.dispatchKeyEvent", { type: "keyUp", key, code, windowsVirtualKeyCode }, sessionId);
}

async function waitFor(expression, message) {
  for (let attempt = 0; attempt < 60; attempt += 1) {
    if (await evaluate(expression)) return;
    await new Promise((resolve) => setTimeout(resolve, 200));
  }
  assert.fail(message);
}

await waitFor("document.body.innerText.includes('Authentication required')", "auth screen did not load");
assert.equal(await evaluate("document.querySelector('#admin-token')?.type"), "password");
await evaluate("document.querySelector('#admin-token').focus()");
await command("Input.dispatchKeyEvent", { type: "keyDown", key: "Control", code: "ControlLeft", modifiers: 2, windowsVirtualKeyCode: 17 }, sessionId);
await command("Input.dispatchKeyEvent", { type: "keyDown", key: "a", code: "KeyA", modifiers: 2, windowsVirtualKeyCode: 65 }, sessionId);
await command("Input.dispatchKeyEvent", { type: "keyUp", key: "a", code: "KeyA", modifiers: 2, windowsVirtualKeyCode: 65 }, sessionId);
await command("Input.dispatchKeyEvent", { type: "keyUp", key: "Control", code: "ControlLeft", modifiers: 0, windowsVirtualKeyCode: 17 }, sessionId);
await command("Input.insertText", { text: token }, sessionId);
await waitFor("document.querySelector('button[type=submit]')?.disabled === false", "token entry did not enable sign-in");
await evaluate(`(() => {
  const realFetch = window.fetch.bind(window);
  window.__signInRequestEvidence = [];
  window.fetch = async (input, init) => {
    const headers = new Headers(init?.headers);
    const authorization = headers.get('Authorization');
    const response = await realFetch(input, init);
    if (String(input).includes('/api/dashboard/snapshot')) {
      window.__signInRequestEvidence.push({
        hasAuthorization: authorization !== null,
        authorizationMatches: authorization === ${JSON.stringify(`Bearer ${token}`)},
        status: response.status,
      });
    }
    return response;
  };
  document.querySelector('#admin-token').focus();
  return document.activeElement === document.querySelector('#admin-token');
})()`);
assert.equal(await evaluate("document.activeElement === document.querySelector('#admin-token')"), true, "keyboard focus left the token field unexpectedly");
await pressKey("Tab", "Tab", 9);
assert.equal(await evaluate("document.activeElement === document.querySelector('button[type=submit]')"), true, "Tab did not move focus to sign-in");
await pressKey("Enter", "Enter", 13);
try {
  await waitFor("document.querySelector('h1')?.innerText === 'Gateway overview'", "dashboard heading did not appear");
} catch (error) {
  const diagnostic = await evaluate(
    "({heading: document.querySelector('h1')?.innerText, message: document.querySelector('[role=alert]')?.innerText, requests: window.__signInRequestEvidence ?? []})",
  );
  assert.fail(`admin sign-in did not load dashboard: ${JSON.stringify(diagnostic)}; ${error.message}`);
}
assert.equal(await evaluate("Object.keys(localStorage).some((key) => /token|auth|credential/i.test(key))"), false, "admin credential was written to local storage");
assert.ok(await evaluate("document.body.innerText.includes('Requests · 24h')"), "authenticated dashboard metrics missing");
console.log(JSON.stringify({ flow: "authenticated-sign-in", outcome: "passed", dashboard: "actual-loopback-api" }));

for (const width of [320, 390, 768, 1440]) {
  await command("Emulation.setDeviceMetricsOverride", { width, height: 900, deviceScaleFactor: 1, mobile: width < 600 }, sessionId);
  const report = await evaluate(`(() => {
    const focusable = [...document.querySelectorAll('a[href],button,input,select,textarea,[tabindex]:not([tabindex="-1"])')]
      .filter((element) => !element.disabled && element.getClientRects().length);
    const unnamed = focusable.filter((element) => !(element.getAttribute('aria-label') || element.getAttribute('aria-labelledby') || element.labels?.length || element.innerText?.trim() || element.title || element.placeholder));
    return { viewport: innerWidth, body: document.documentElement.scrollWidth, title: document.title, focusable: focusable.length, unnamed: unnamed.map((element) => element.outerHTML.slice(0, 160)) };
  })()`);
  assert.equal(report.viewport, width, `viewport emulation failed at ${width}px`);
  assert.ok(report.title.includes("SentinelGate"), `dashboard title missing at ${width}px`);
  assert.ok(report.body <= width, `horizontal overflow at ${width}px: ${report.body}px`);
  assert.ok(report.focusable > 0, `no keyboard controls found at ${width}px`);
  assert.deepEqual(report.unnamed, [], `unnamed keyboard controls at ${width}px`);
  console.log(JSON.stringify({ width, horizontalOverflow: false, focusable: report.focusable }));
}

await command("Emulation.clearDeviceMetricsOverride", {}, sessionId);
const navigationFocus = await evaluate(`(() => {
  const links = [...document.querySelectorAll('a[href="#traffic"]')];
  const visibleLink = links.find((link) => link.getClientRects().length > 0 && getComputedStyle(link).visibility !== "hidden");
  visibleLink?.focus();
  return {
    viewport: innerWidth,
    visibleTargets: links.filter((link) => link.getClientRects().length > 0).length,
    focused: document.activeElement === visibleLink,
  };
})()`);
assert.equal(navigationFocus.focused, true, `no visible Traffic navigation link received focus at ${navigationFocus.viewport}px`);
assert.ok(navigationFocus.visibleTargets > 0, "no visible Traffic navigation link exists");
await pressKey("Enter", "Enter", 13);
await waitFor("location.hash === '#traffic'", "Traffic navigation did not work");
const filterResult = await evaluate(`(() => {
  const input = document.querySelector('input[type="search"]');
  input.focus();
  return input.value;
})()`);
assert.ok(filterResult !== undefined, "request filter is missing");
await command("Input.dispatchKeyEvent", { type: "keyDown", key: "Control", code: "ControlLeft", modifiers: 2, windowsVirtualKeyCode: 17 }, sessionId);
await command("Input.dispatchKeyEvent", { type: "keyDown", key: "a", code: "KeyA", modifiers: 2, windowsVirtualKeyCode: 65 }, sessionId);
await command("Input.dispatchKeyEvent", { type: "keyUp", key: "a", code: "KeyA", modifiers: 2, windowsVirtualKeyCode: 65 }, sessionId);
await command("Input.dispatchKeyEvent", { type: "keyUp", key: "Control", code: "ControlLeft", modifiers: 0, windowsVirtualKeyCode: 17 }, sessionId);
await command("Input.insertText", { text: "gpt-4o-mini" }, sessionId);
const filteredCount = await evaluate(`(() => {
  return document.querySelector('.filter-count')?.innerText;
})()`);
assert.match(filteredCount ?? "", /\d+ \/ \d+/, "request filter did not update its result count");
console.log(JSON.stringify({ flow: "keyboard-navigation-and-filter", outcome: "passed", filterCount: filteredCount }));

const keyButton = await evaluate(`(() => {
  const button = document.querySelector('[aria-label="Manage virtual keys"]');
  button?.focus();
  return { focused: document.activeElement === button, disabled: button?.disabled ?? true };
})()`);
assert.equal(keyButton.focused, true, "virtual-key trigger did not receive keyboard focus");
assert.equal(keyButton.disabled, false, "virtual-key trigger is disabled");
await pressKey("Enter", "Enter", 13);
let dialogOpened = await evaluate("document.querySelector('[role=dialog]') !== null");
let dialogActivationKey = "Enter";
if (!dialogOpened) {
  // Native buttons activate on Space as well as Enter. Keep this a keyboard
  // interaction while accommodating Chrome's button-specific keyup behavior.
  await pressKey(" ", "Space", 32);
  dialogOpened = await evaluate("document.querySelector('[role=dialog]') !== null");
  dialogActivationKey = "Space";
}
assert.equal(dialogOpened, true, `virtual-key dialog did not open from keyboard (active label: ${await evaluate("document.activeElement?.getAttribute('aria-label')")})`);
await waitFor("document.querySelector('[role=dialog]')", "virtual-key dialog did not open");
assert.equal(await evaluate("document.activeElement?.closest('[role=dialog]') !== null"), true, "dialog did not receive focus");
await pressKey("Escape", "Escape", 27);
await waitFor("!document.querySelector('[role=dialog]')", "Escape did not close virtual-key dialog");
assert.equal(await evaluate("document.activeElement?.innerText.includes('Virtual keys')"), true, "focus did not return to the dialog trigger");
console.log(JSON.stringify({ flow: "virtual-key-dialog-escape-focus-return", activationKey: dialogActivationKey, outcome: "passed" }));

await evaluate(`(() => {
  const realFetch = window.fetch.bind(window);
  window.fetch = (input, init) => String(input).includes('/api/dashboard/snapshot')
    ? Promise.resolve(new Response('controlled browser outage', { status: 503 }))
    : realFetch(input, init);
  document.querySelector('[aria-label="Refresh dashboard"]').focus();
})()`);
await pressKey("Enter", "Enter", 13);
await waitFor("document.querySelector('.stale-banner')", "dashboard degraded state did not appear after controlled outage");
assert.ok(await evaluate("document.querySelector('.stale-banner').innerText.includes('Showing the last successful snapshot')"));
console.log(JSON.stringify({ flow: "degraded-refresh-state", outcome: "passed" }));

await evaluate("document.querySelector('[aria-label=\"Admin session\"]').focus()");
await pressKey("Enter", "Enter", 13);
await waitFor("document.body.innerText.includes('Disconnect and clear token')", "admin session menu did not open");
await pressKey("Tab", "Tab", 9);
assert.equal(await evaluate("document.activeElement?.innerText.includes('Disconnect and clear token')"), true, "keyboard focus did not move to sign-out action");
await pressKey("Enter", "Enter", 13);
await waitFor("document.body.innerText.includes('Authentication required')", "sign-out did not return to authentication screen");
assert.equal(await evaluate("document.querySelector('#admin-token') !== null"), true);
console.log(JSON.stringify({ flow: "sign-out", outcome: "passed" }));
socket.close();
