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

const pinned = "a".repeat(40);
function launch({corrupt, omit, replaceManifest, holdPreview, dates, coverage, invalidCommit, mutate, workflowRuns=[]}={}) {
  const elements = new Map(), requests = [], pending = [];
  let tick;
  let now=Date.parse("2026-12-14T05:42:00Z");
  class Clock extends Date { static now(){return now} }
  const node = id => {
    if (!elements.has(id)) elements.set(id, element());
    return elements.get(id);
  };
  node("source").value = "lab-preview";
  const ctx = vm.createContext({
    crypto: crypto.webcrypto, TextDecoder, Intl, Date:Clock, setInterval:fn=>{tick=fn},
    document:{getElementById:node, createElement:element},
    fetch: async url => {
      requests.push(url);
      if (url.includes("/branches/")) return {ok:true,json:async()=>({commit:{sha:invalidCommit?"bad":pinned}})};
      if (url.startsWith("https://api.github.com/")) return {ok:true,json:async()=>({workflow_runs:workflowRuns})};
      if (url === omit) return {ok:false,status:404};
      if (url === "./engine-manifest.json") {
        if (holdPreview) await new Promise(resolve=>pending.push(resolve));
        return {ok:true,json:async()=>replaceManifest || JSON.parse(manifest)};
      }
      const file = url.startsWith("../") ? url.slice(3) : url.split("/"+pinned+"/").at(-1);
      const remoteRoot=process.env.MARKET_REAL_REPORT_ROOT;
      const bytes = fs.readFileSync(path.join(url.includes("raw.githubusercontent.com")&&remoteRoot?remoteRoot:root, file));
      const served = url === corrupt ? Buffer.concat([bytes, Buffer.from(" ")]) : bytes;
      return {
        ok:true,
        arrayBuffer:async()=>served.buffer.slice(served.byteOffset, served.byteOffset+served.byteLength),
        json:async()=>{
          const obj=JSON.parse(served);
          if(dates)Object.assign(obj,dates[file]||{});
          if(file.includes("delivery_health")&&coverage!==undefined)obj.freshness={summary:coverage};
          if(mutate)mutate(file,obj);
          return obj;
        }
      };
    }
  });
  vm.runInContext(code, ctx);
  return {node, requests, pending, advance:ms=>{now+=ms;tick()}, load:()=>vm.runInContext("load()",ctx)};
}

test("actual dashboard renders the generated offline bundle only after verifying all files", async () => {
  const app = launch();
  await app.load();
  assert.match(app.node("manifest-status").textContent, /تأیید شد/);
  assert.equal(app.node("assets").children.length, manifestData.asset_count);
  assert.match(app.node("freshness").textContent, /آرشیوی/);
  assert.match(app.node("feed-coverage").textContent, /پوشش ناقص/);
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

const recentDates={
  "data/dual_screen_v53.json": {generated_at_utc:"2026-12-14T05:40:00Z",source_generated_at_utc:"2026-12-14T05:39:00Z"},
  "data/unified_guard_v548.json": {generated_at_utc:"2026-12-14T05:40:10Z"},
  "data/delivery_health_v550.json": {generated_at_utc:"2026-12-14T05:40:20Z"}
};
async function mainReports(options){
  const app=launch(options);
  app.node("source").value="main";
  await app.load();
  return app;
}
test("remote files are read at one commit and age while the view stays open", async()=>{
  const app=await mainReports({dates:recentDates});
  const urls=app.requests.filter(u=>u.includes("raw.githubusercontent.com"));
  assert.equal(urls.length,3);
  assert(urls.every(u=>u.includes("/"+pinned+"/")));
  assert.match(app.node("freshness").textContent,/اخیر/);
  assert.match(app.node("feed-coverage").textContent,/پوشش ناقص/);
  app.advance(91*60*1000);
  assert.match(app.node("freshness").textContent,/قدیمی/);
});
test("recent processing cannot conceal old market input; missing coverage remains unknown",async()=>{
  const dates={...recentDates,"data/dual_screen_v53.json":{...recentDates["data/dual_screen_v53.json"],
    source_generated_at_utc:"2026-12-14T03:00:00Z"}};
  const app=await mainReports({dates,coverage:{}});
  assert.match(app.node("freshness").textContent,/قدیمی/);
  assert.match(app.node("feed-coverage").textContent,/نامشخص/);
});
test("remote read fails closed without a resolved commit",async()=>{
  const app=await mainReports({invalidCommit:true});
  assert.equal(app.node("assets").children.length,0);
  assert(!app.requests.some(url=>url.includes("raw.githubusercontent")));
});
test("reports with mismatched creation times are not rendered",async()=>{
  const dates={...recentDates,"data/delivery_health_v550.json":{generated_at_utc:"2026-12-14T05:00:00Z"}};
  const app=await mainReports({dates});
  assert.equal(app.node("assets").children.length,0);
  assert.match(app.node("error").textContent,/ناسازگار/);
});

for(const [name,mutate] of Object.entries({
  duplicate:(file,obj)=>{if(file.includes("dual_screen"))obj.evaluations[1]=obj.evaluations[0]},
  guardMismatch:(file,obj)=>{if(file.includes("unified_guard"))Object.values(obj.coins)[0].score=101},
  missingGuard:(file,obj)=>{if(file.includes("unified_guard"))delete obj.coins[Object.keys(obj.coins)[0]]},
  summaryMismatch:(file,obj)=>{if(file.includes("dual_screen"))obj.summary.scanned++},
  wrongMode:(file,obj)=>{if(file.includes("delivery_health"))obj.mode="live_transport"},
  falsePass:(file,obj)=>{if(file.includes("unified_guard"))Object.values(obj.coins).find(c=>c.original_tier==="below_threshold_watch_only").positive_publication_gate="PASS"}
})){
  test("remote bundle rejects "+name,async()=>{
    const app=await mainReports({mutate});
    assert.equal(app.node("assets").children.length,0);
    assert.equal(app.node("scanned").textContent,"—");
    assert.match(app.node("error").textContent,/ناموفق/);
  });
}
test("a research queue is not labelled as a transport",async()=>{
  const app=await mainReports({});
  assert.match(app.node("delivery").textContent,/ارسال اعلان در موتور فعال نیست/);
});

test("workflow history distinguishes identical display names without claiming publication", async()=>{
  const base={name:"Update crypto data",head_branch:"main",status:"completed",conclusion:"success",
    created_at:"2026-12-14T05:00:00Z"};
  const app=launch({workflowRuns:[
    {...base,id:49216168699,workflow_id:386572258,path:".github/workflows/update_v521.yml"},
    {...base,id:49239072982,workflow_id:386449577,path:".github/workflows/update.yml"},
    {...base,workflow_id:386449577,path:".github/workflows/update_v521.yml"},
    {...base,path:".github/workflows/update.yml"},
    {...base}
  ]});
  await app.load();
  const [,body]=app.node("runs").children[0].children;
  assert.deepEqual(body.children.map(r=>r.children[1].textContent),[
    "به‌روزرسانی پایه (بدون گزارش کامل)","سازندهٔ گزارش کامل","سایر / نامشخص",
    "سازندهٔ گزارش کامل","سایر / نامشخص"
  ]);
  assert(body.children.every(r=>r.children[3].textContent==="موفق"));
});
