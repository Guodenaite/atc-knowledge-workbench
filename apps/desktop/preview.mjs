import http from "node:http";
import { readFile } from "node:fs/promises";

const snapshot = process.env.ATC_SNAPSHOT_ID || "atc-role1-full-20261208-v2";
if (!/^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$/.test(snapshot)) {
  throw Error("ATC_SNAPSHOT_ID 格式不正确");
}
const kbBase = process.env.ATC_KB_URL || "http://127.0.0.1:8765";
const modelsBase = process.env.ATC_MODELS_URL || "http://127.0.0.1:8766";
const agentBase = process.env.ATC_AGENT_URL || "http://127.0.0.1:8767";
const postRoutes = new Map([
  ["/api/agent/chat", [new URL("/v1/agent/chat", agentBase), 420000, "查证服务"]],
  ["/api/gateway/chat", [new URL("/v1/chat", modelsBase), 200000, "模型网关"]],
  ["/api/gateway/web-chat", [new URL("/v1/web-chat", modelsBase), 200000, "联网问答"]],
]);
const jsonHeaders = {"Content-Type":"application/json; charset=utf-8", "Cache-Control":"no-store"};

const routes = new Map([
  ["/", ["./index.html", "text/html"]],
  ["/reader.css", ["./reader.css", "text/css"]],
  ["/assets/tower-at-dawn.webp", ["./assets/tower-at-dawn.webp", "image/webp"]],
  ["/assets/field-notes.webp", ["./assets/field-notes.webp", "image/webp"]],
  ["/catalog.json", [`../../database/snapshots/${snapshot}/source-bundle.json`, "application/json"]],
  ["/extracts.json", ["./extracts.json", "application/json"]],
  ["/ui.js", ["./ui.js", "text/javascript"]],
  ["/session.json", ["../../contracts/session.example.json", "application/json"]],
]);

function localRequest(req) {
  const {host, origin} = req.headers;
  return /^(127\.0\.0\.1|localhost)(:\d+)?$/.test(host || "") && (!origin || origin === "http://" + host);
}

function jsonError(res, status, message, headers = {}) {
  res.writeHead(status, {...jsonHeaders, ...headers}).end(JSON.stringify({error:{message}}));
}

async function relay(res, target, options, timeout, label) {
  try {
    const response = await fetch(target, {...options, signal:AbortSignal.timeout(timeout)});
    const body = await response.text();
    res.writeHead(response.status, jsonHeaders).end(body);
  } catch (error) {
    const timeout = error.name === "TimeoutError";
    jsonError(res, timeout ? 504 : 503, timeout ? label + "超时，请稍后重试。" : "无法连接" + label + "，请检查服务是否已启动。");
  }
}

const server = http.createServer(async (req, res) => {
  const url = new URL(req.url, "http://127.0.0.1");
  const postRoute = postRoutes.get(url.pathname);
  if (postRoute) {
    if (!localRequest(req)) {
      jsonError(res, 403, "只接受本机阅读台的请求。");
      return;
    }
    if (req.method !== "POST") {
      jsonError(res, 405, "请使用 POST。", {Allow:"POST"});
      return;
    }
    if (req.headers["content-type"]?.split(";")[0].trim().toLowerCase() !== "application/json") {
      jsonError(res, 415, "请发送 JSON 请求。");
      return;
    }
    const [target, timeout, label] = postRoute;
    try {
      let size = 0;
      const chunks = [];
      for await (const chunk of req.iterator({destroyOnReturn:false})) {
        size += chunk.length;
        if (size > 32768) {
          req.resume();
          jsonError(res, 413, "问题内容过长。");
          return;
        }
        chunks.push(chunk);
      }
      await relay(res, target, {
        method:"POST", headers:{"Content-Type":"application/json"}, body:Buffer.concat(chunks),
      }, timeout, label);
    } catch {
      if (!res.destroyed) jsonError(res, 400, "未收到完整的请求。");
    }
    return;
  }
  if (req.method === "GET" && url.pathname === "/api/gateway/models") {
    if (!localRequest(req)) {
      jsonError(res, 403, "只接受本机阅读台的请求。");
      return;
    }
    await relay(res, new URL("/v1/models", modelsBase), {}, 12000, "模型网关");
    return;
  }
  if (req.method === "GET" && url.pathname === "/api/lookup") {
    const query = (url.searchParams.get("q") || "").trim();
    if (!query || query.length > 200) { res.writeHead(400).end(); return; }
    const version_id = url.searchParams.get("version");
    try {
      const result = await fetch(new URL(`/v1/snapshots/${snapshot}/lookup`, kbBase), {
        method: "POST", headers: {"Content-Type":"application/json"},
        body: JSON.stringify({query, top_k:10, ...(version_id ? {version_id} : {})}), signal: AbortSignal.timeout(8000)
      });
      res.writeHead(result.status, {"Content-Type":"application/json; charset=utf-8","Cache-Control":"no-store"}).end(await result.text());
    } catch { res.writeHead(503).end(); }
    return;
  }
  if (req.method === "GET" && url.pathname === "/questions.json") {
    try {
      const file = new URL("../../data/samples/data/atc-sft-v1.0.jsonl", import.meta.url);
      const rows = (await readFile(file,"utf8")).trim().split(/\r?\n/).map(line=>JSON.parse(line));
      const picks = ["R3-0001","R3-0002","R3-0005","R3-0034"];
      res.writeHead(200, {"Content-Type":"application/json; charset=utf-8"}).end(JSON.stringify(rows.filter(r=>picks.includes(r.sample_id))));
    } catch { res.writeHead(500).end(); }
    return;
  }

  const item = routes.get(req.url);
  if (!item || req.method !== "GET") {
    res.writeHead(404).end();
    return;
  }
  try {
    const body = await readFile(new URL(item[0], import.meta.url));
    res.writeHead(200, {"Content-Type": item[1].startsWith("image/") ? item[1] : item[1] + "; charset=utf-8", "Cache-Control":"no-store"}).end(body);
  } catch {
    res.writeHead(500).end("Preview resource unavailable");
  }
});
server.on("error", err => { console.error(err.message); process.exitCode = 1; });
server.listen(Number(process.env.ATC_PREVIEW_PORT ?? 4176), "127.0.0.1", () => {
  console.log("ATC preview: http://127.0.0.1:" + server.address().port);
});
