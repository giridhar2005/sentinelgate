import assert from "node:assert/strict";

const endpoint = process.env.CHROME_CDP ?? "http://127.0.0.1:9222";
const origin = process.env.DASHBOARD_URL ?? "http://127.0.0.1:4173/";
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
await new Promise((resolve) => setTimeout(resolve, 1200));

for (const width of [320, 390, 768, 1440]) {
  await command(
    "Emulation.setDeviceMetricsOverride",
    { width, height: 900, deviceScaleFactor: 1, mobile: width < 600 },
    sessionId,
  );
  const { result } = await command(
    "Runtime.evaluate",
    {
      expression: `(() => {
        const focusable = [...document.querySelectorAll('a[href],button,input,select,textarea,[tabindex]:not([tabindex="-1"])')]
          .filter((element) => !element.disabled && element.getClientRects().length);
        const unnamed = focusable.filter((element) => !(element.getAttribute('aria-label') || element.getAttribute('aria-labelledby') || element.labels?.length || element.innerText?.trim() || element.title || element.placeholder));
        return { viewport: innerWidth, body: document.documentElement.scrollWidth, title: document.title, focusable: focusable.length, unnamed: unnamed.map((element) => element.outerHTML.slice(0, 160)) };
      })()` ,
      returnByValue: true,
    },
    sessionId,
  );
  const report = result.value;
  assert.equal(report.viewport, width, `viewport emulation failed at ${width}px`);
  assert.ok(report.title.includes("SentinelGate"), `dashboard title missing at ${width}px`);
  assert.ok(report.body <= width, `horizontal overflow at ${width}px: ${report.body}px`);
  assert.ok(report.focusable > 0, `no keyboard controls found at ${width}px`);
  assert.deepEqual(report.unnamed, [], `unnamed keyboard controls at ${width}px`);
  console.log(JSON.stringify({ width, horizontalOverflow: false, focusable: report.focusable }));
}

await command("Emulation.clearDeviceMetricsOverride", {}, sessionId);
await command("Page.navigate", { url: origin }, sessionId);
await new Promise((resolve) => setTimeout(resolve, 300));
await command("Input.dispatchKeyEvent", { type: "keyDown", key: "Tab", code: "Tab", windowsVirtualKeyCode: 9 }, sessionId);
await command("Input.dispatchKeyEvent", { type: "keyUp", key: "Tab", code: "Tab", windowsVirtualKeyCode: 9 }, sessionId);
const { result: focusResult } = await command(
  "Runtime.evaluate",
  {
    expression: `(() => { const e=document.activeElement; return {tag:e?.tagName, name:e?.getAttribute('aria-label') || e?.labels?.[0]?.innerText || e?.innerText || e?.title || e?.placeholder || ''}; })()`,
    returnByValue: true,
  },
  sessionId,
);
assert.ok(focusResult.value.tag && focusResult.value.tag !== "BODY", "Tab did not move focus to a control");
console.log(JSON.stringify({ keyboardTab: focusResult.value }));
socket.close();
