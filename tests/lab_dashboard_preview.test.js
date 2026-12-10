"use strict";
const assert = require("node:assert/strict");
const crypto = require("node:crypto");
const fs = require("node:fs");
const path = require("node:path");
const { execFileSync } = require("node:child_process");
const os = require("node:os");
const test = require("node:test");
const vm = require("node:vm");

const root = path.resolve(__dirname, "..");
const code = fs.readFileSync(path.join(root, "dashboard/index.html"), "utf8").match(/<script>([\s\S]*)<\/script>/)[1];
const dir = fs.mkdtempSync(path.join(os.tmpdir(), "lab-preview-"));
let manifest;
try {
  const output = path.join(dir, "engine-manifest.json");
  execFileSync(process.env.PYTHON || "python", ["-B", "engine_manifest.py", "--output", output], {cwd:root});
  manifest = fs.readFileSync(output);
} finally {
  fs.rmSync(dir, {recursive:true, force:true});
}
const manifestData = JSON.parse(manifest);

function element() {
  return {
    children: [], style: {}, textContent: "", handlers: {},
    addEventListener(event, fn) { this.handlers[event] = fn; },
    append(...children) { this.children.push(...children); },
    prepend(...children) { this.children.unshift(...children); },
    replaceChildren(...children) { this.children = children; }
  };
}

function launch({corrupt, omit, replaceManifest, holdPreview}={}) {
  const elements = new Map(), requests = [], pending = [];
  const node = id => {
    if (!elements.has(id)) elements.set(id, element());
    return elements.get(id);
  };
  node("source").value = "lab-preview";
  const ctx = vm.createContext({
    crypto: crypto.webcrypto, TextDecoder, Intl, Date,
    document:{getElementById:node, createElement:element},
    fetch: async url => {
      requests.push(url);
      if (url.startsWith("https://api.github.com/")) return {ok:true,json:async()=>({workflow_runs:[]})};
      if (url === omit) return {ok:false,status:404};
      if (url === "./engine-manifest.json") {
        if (holdPreview) await new Promise(resolve=>pending.push(resolve));
        return {ok:true,json:async()=>replaceManifest || JSON.parse(manifest)};
      }
      const file = url.startsWith("../") ? url.slice(3) : url.split("/main/").at(-1);
      const bytes = fs.readFileSync(path.join(root, file));
      const served = url === corrupt ? Buffer.concat([bytes, Buffer.from(" ")]) : bytes;
      return {
        ok:true,
        arrayBuffer:async()=>served.buffer.slice(served.byteOffset, served.byteOffset+served.byteLength),
        json:async()=>JSON.parse(served)
      };
    }
  });
  vm.runInContext(code, ctx);
  return {node, requests, pending, load:()=>vm.runInContext("load()",ctx)};
}

test("actual dashboard renders the generated offline bundle only after verifying all files", async () => {
  const app = launch();
  await app.load();
  assert.match(app.node("manifest-status").textContent, /تأیید شد/);
  assert.equal(app.node("assets").children.length, manifestData.asset_count);
  assert.match(app.node("freshness").textContent, /قدیمی/);
  assert(!app.requests.some(url=>url.includes("raw.githubusercontent")));
});

for (const options of [
  {corrupt:"../data/dual_screen_v53.json"},
  {corrupt:"../data/unified_guard_v548.json"},
  {corrupt:"../data/delivery_health_v550.json"},
  {omit:"./engine-manifest.json"},
  {replaceManifest:{...manifestData, status:"FAIL"}}
]) {
  test("fails closed: "+JSON.stringify(options).slice(0, 100), async () => {
    const app = launch(options);
    await app.load();
    assert.equal(app.node("assets").children.length, 0);
    assert.equal(app.node("scanned").textContent, "—");
    assert.equal(app.node("manifest-status").textContent, "بسته تأیید نشد");
    assert(!app.requests.some(url=>url.includes("raw.githubusercontent")));
  });
}

test("late LAB response cannot mark main reports as verified", async () => {
  const app = launch({holdPreview:true});
  app.node("source").value = "main";
  await app.load();
  app.pending.forEach(resume=>resume());
  await new Promise(resolve=>setImmediate(resolve));
  assert.equal(app.node("engine-version").textContent, "main");
  assert.equal(app.node("manifest-hash").textContent, "—");
  assert.equal(app.node("manifest-status").textContent, "جدا از اعتبارسنجی آزمایشگاه");
  assert.equal(app.node("assets").children.length, manifestData.asset_count);
});
