import http from "node:http";
import { readFile } from "node:fs/promises";

const routes = new Map([
  ["/", ["./index.html", "text/html"]],
  ["/reader.css", ["./reader.css", "text/css"]],
  ["/assets/tower-at-dawn.webp", ["./assets/tower-at-dawn.webp", "image/webp"]],
  ["/assets/field-notes.webp", ["./assets/field-notes.webp", "image/webp"]],
  ["/extracts.json", ["./extracts.json", "application/json"]],
  ["/ui.js", ["./ui.js", "text/javascript"]],
  ["/session.json", ["../../contracts/session.example.json", "application/json"]],
]);
const server = http.createServer(async (req, res) => {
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
