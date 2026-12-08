import http from "node:http";
import { readFile } from "node:fs/promises";

const routes = new Map([
  ["/", ["./index.html", "text/html"]],
  ["/reader.css", ["./reader.css", "text/css"]],
  ["/assets/tower-at-dawn.webp", ["./assets/tower-at-dawn.webp", "image/webp"]],
  ["/assets/field-notes.webp", ["./assets/field-notes.webp", "image/webp"]],
  ["/catalog.json", ["../../database/snapshots/atc-role1-full-20261208-v2/source-bundle.json", "application/json"]],
  ["/extracts.json", ["./extracts.json", "application/json"]],
  ["/ui.js", ["./ui.js", "text/javascript"]],
  ["/session.json", ["../../contracts/session.example.json", "application/json"]],
]);
const server = http.createServer(async (req, res) => {
  const url = new URL(req.url, "http://127.0.0.1");
  if (url.pathname === "/api/agent/chat") {
    const host = req.headers.host;
    const origin = req.headers.origin;
    if (!/^(127\.0\.0\.1|localhost)(:\d+)?$/.test(host || "") || (origin && origin !== "http://" + host)) {
      res.writeHead(403).end(); return;
    }
    if (req.method !== "POST") { res.writeHead(405, {Allow:"POST"}).end(); return; }
    if (req.headers["content-type"]?.split(";")[0] !== "application/json") { res.writeHead(415).end(); return; }
    try {
      let size = 0;
      const chunks = [];
      for await (const chunk of req) {
        size += chunk.length;
        if (size > 32768) { res.writeHead(413).end(); return; }
        chunks.push(chunk);
      }
      const upstream = await fetch("http://127.0.0.1:8767/v1/agent/chat", {
        method:"POST", headers:{"Content-Type":"application/json"}, body:Buffer.concat(chunks),
        signal:AbortSignal.timeout(210000)
      });
      const response = await upstream.text();
      res.writeHead(upstream.status, {"Content-Type":"application/json; charset=utf-8", "Cache-Control":"no-store"}).end(response);
    } catch (error) {
      const timeout = error.name === "TimeoutError";
      res.writeHead(timeout ? 504 : 503, {"Content-Type":"application/json; charset=utf-8"}).end(JSON.stringify({
        error:{message:timeout ? "查证超时，请稍后重试。" : "无法连接查证服务，请确认 Agent 已在 8767 端口启动。"}
      }));
    }
    return;
  }
  if (req.method === "GET" && url.pathname === "/api/lookup") {
    const query = (url.searchParams.get("q") || "").trim();
    if (!query || query.length > 200) { res.writeHead(400).end(); return; }
    const version_id = url.searchParams.get("version");
    try {
      const result = await fetch("http://127.0.0.1:8765/v1/snapshots/atc-role1-full-20261208-v2/lookup", {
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
