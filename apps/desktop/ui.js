const byId = id => document.getElementById(id);
function text(tag, value, className) {
  const element = document.createElement(tag);
  element.textContent = value;
  if (className) element.className = className;
  return element;
}
async function read(url) {
  const response = await fetch(url);
  if (!response.ok) throw Error("HTTP " + response.status);
  return response.json();
}
function citation(evidence) {
  const details = document.createElement("details");
  details.className = "citation";
  const locator = evidence.locator.paragraph || "第 " + evidence.locator.page + " 页";
  details.append(text("summary", "查看依据 · " + (evidence.article_no ?? locator)));
  const body = document.createElement("div");
  body.className = "evidence";
  body.append(text("strong", evidence.document.title), text("blockquote", evidence.original_text));
  const meta = text("div", [evidence.version.version_label, locator, evidence.evidence_id].join(" · "), "source-meta");
  if (evidence.version.source_url) {
    const link = text("a", "官方原文 ↗");
    link.href = evidence.version.source_url;
    link.target = "_blank";
    link.rel = "noopener noreferrer";
    meta.append(link);
  }
  body.append(meta);
  details.append(body);
  return details;
}
function answerRow(title, body, evidence) {
  const article = document.createElement("article");
  article.className = "answer";
  article.append(text("h3", title), text("p", body));
  for (const item of evidence) article.append(citation(item));
  return article;
}
const topics = {
  services: {
    title: "服务和管制如何分类？",
    entries: [
      ["第五条", "空中交通服务", "空中交通管制服务、飞行情报服务、告警服务"],
      ["第六条", "空中交通管制服务", "机场管制服务、进近管制服务、区域管制服务"]
    ]
  },
  management: {
    title: "空管涵盖哪些工作？",
    entries: [["第四条", "管理范围", "空中交通服务、空中交通流量管理、空域管理"]]
  }
};
function preference(key, value) {
  try {
    if (value === undefined) return localStorage.getItem("atc-reader-" + key);
    localStorage.setItem("atc-reader-" + key, value);
  } catch { return null; }
}
const trace = byId("trace");
const traceButton = byId("toggle-trace");
function openTrace(open) {
  trace.hidden = !open;
  byId("reading").classList.toggle("inspecting", open);
  traceButton.setAttribute("aria-expanded", String(open));
  traceButton.textContent = open ? "收起溯源" : "查看溯源";
  preference("trace-open", String(open));
}
traceButton.onclick = () => {
  openTrace(trace.hidden);
  if (!trace.hidden && window.matchMedia("(max-width:850px)").matches) {
    trace.scrollIntoView({block:"start"});
    byId("close-trace").focus({preventScroll:true});
  }
};
byId("close-trace").onclick = () => { openTrace(false); traceButton.focus(); };
const size = byId("trace-size");
size.value = preference("trace-width") || "340";
function resizeTrace() { byId("reading").style.setProperty("--trace-width", size.value + "px"); }
resizeTrace();
size.oninput = () => { resizeTrace(); preference("trace-width", size.value); };
openTrace(preference("trace-open") === "true");

function renderSources(extracts, items, steps) {
  byId("trace-scope").textContent = "快照 " + extracts.snapshot_id;
  const process = document.createElement("details");
  process.append(text("summary", "本地查阅记录 · " + steps.length + " 步"));
  const list = document.createElement("ol");
  for (const step of steps) list.append(text("li", step));
  process.append(list);
  byId("trace-steps").replaceChildren(process);
  const strip = byId("source-strip");
  strip.replaceChildren();
  byId("trace-evidence").replaceChildren();
  if (!items.length) return;
  const rail = document.createElement("div");
  rail.className = "strip";
  for (const item of items) {
    const button = text("button", item.article_no);
    button.type = "button";
    button.title = item.original_text.split("。")[0] + "。";
    button.onclick = () => {
      for (const mark of rail.children) mark.setAttribute("aria-pressed", String(mark === button));
      const source = citation(item);
      source.open = true;
      byId("trace-evidence").replaceChildren(source);
    };
    rail.append(button);
  }
  strip.append(text("h3", "引用条款 · " + items.length), rail);
  rail.firstElementChild.click();
}
function classification(entries) {
  const table = document.createElement("table");
  table.className = "classification";
  table.createCaption().textContent = "服务分类对照";
  const head = table.createTHead().insertRow();
  for (const label of ["层级", "所含服务及依据"]) head.append(text("th", label));
  const body = table.createTBody();
  for (const [item, heading, summary] of entries) {
    const row = body.insertRow();
    const scope = text("th", heading);
    scope.scope = "row";
    row.append(scope);
    row.insertCell().append(text("p", summary), citation(item));
  }
  return table;
}
async function initReader() {
  const extracts = await read("/extracts.json");
  const records = extracts.evidence;
  const field = byId("source-query");
  const output = byId("answers");
  function showTopic(id) {
    const topic = topics[id];
    const entries = topic.entries.map(([no, heading, summary]) => [
      records.find(item => item.article_no === no), heading, summary
    ]);
    byId("reader-title").textContent = topic.title;
    byId("reader-meta").textContent = "《民用航空空中交通管理规则》 · 总则";
    output.replaceChildren(id === "services" ? classification(entries) :
      answerRow(entries[0][1], entries[0][2], [entries[0][0]]));
    renderSources(extracts, entries.map(entry => entry[0]), [
      "打开预设选读「" + topic.title + "」", "按条号读取本地节选", "关联 " + entries.length + " 条原文"
    ]);
  }
  function search(query) {
    const terms = query.normalize("NFKC").trim().split(/\s+/u);
    const matches = records.filter(item =>
      terms.every(term => (item.article_no + " " + item.original_text).includes(term)));
    byId("reader-title").textContent = "查阅「" + query + "」";
    byId("reader-meta").textContent = "本地 " + records.length + " 条节选 · 命中 " + matches.length + " 条";
    output.replaceChildren(...matches.map(item => answerRow(
      item.article_no, item.original_text.split("。")[0] + "。", [item])));
    if (!matches.length) output.append(text("p", "当前节选没有匹配项。可以改用条号或关键词，例如「进近」或「告警」。"));
    renderSources(extracts, matches, ["收到检索词「" + query + "」", "对本地条号、原文逐项匹配", "返回 " + matches.length + " 条依据"]);
  }
  function reveal() { byId("reading").scrollIntoView({block:"start"}); }
  byId("source-search").onsubmit = event => {
    event.preventDefault();
    const query = field.value.trim();
    if (!query) return field.focus();
    const preset = Object.keys(topics).find(id => topics[id].title === query);
    if (preset) showTopic(preset); else search(query);
    reveal();
  };
  for (const button of document.querySelectorAll(".quick button")) button.onclick = () => {
    const topic = topics[button.dataset.topic];
    field.value = topic ? topic.title : button.dataset.query;
    byId("source-search").requestSubmit();
  };
  showTopic("services");
}
initReader().catch(err => byId("answers").textContent = "本地节选载入失败：" + err.message);

const lab = byId("lab");

lab.querySelector(".close").onclick = () => lab.close();
const states = {supported:"已支持", needs_input:"需用户补充", insufficient:"证据不足"};
async function initLab() {
  const session = await read("/session.json");
  byId("question").textContent = session.question;
  byId("run").disabled = false;
  byId("run").onclick = () => {
    byId("model").textContent = "实际模型 · " + session.actual_model + "（模拟）";
    byId("history").textContent = session.question;
    byId("events").replaceChildren(...session.events.map(e => text("li", e.message)));
    byId("lab-answers").replaceChildren(...session.answers.map(answer => {
      const evidence = answer.evidence_ids.map(id => session.evidence.find(e => e.evidence_id === id)).filter(Boolean);
      return answerRow(answer.subquestion, states[answer.status] + " · " + answer.text, evidence);
    }));
  };
}
initLab().catch(err => byId("question").textContent = "模拟会话载入失败：" + err.message);

const gatewayBase = "http://127.0.0.1:8766";
const modelMenu = byId("gateway-model");
const refresh = byId("refresh-models");
const promptField = byId("gateway-question");
const send = byId("gateway-send");
const gatewayStatus = byId("gateway-status");
const reply = byId("gateway-reply");
let sending = false;
const availability = {available: "可用", missing_key: "缺少密钥", unreachable: "服务未连接"};

async function gatewayRequest(path, options, timeout) {
  let response;
  try {
    response = await fetch(gatewayBase + path, {...options, signal: AbortSignal.timeout(timeout)});
  } catch (error) {
    if (error.name === "TimeoutError") throw Error("请求超时，请检查网关运行状态。");
    throw Error("无法连接本机网关，请启动 8766 端口的模型服务。");
  }
  const data = await response.json();
  if (!response.ok) throw Error(data.error?.message ?? ("网关返回 HTTP " + response.status));
  return data;
}

function updateSend() {
  send.disabled = sending || modelMenu.disabled || !modelMenu.value || !promptField.value.trim();
}

async function loadModels() {
  if (refresh.disabled) return;
  const previous = modelMenu.value;
  refresh.disabled = true;
  modelMenu.disabled = true;
  updateSend();
  gatewayStatus.textContent = "正在读取网关模型…";
  try {
    const {models} = await gatewayRequest("/v1/models", {}, 12000);
    const placeholder = new Option("请选择可用模型", "");
    placeholder.disabled = true;
    modelMenu.replaceChildren(placeholder);
    for (const model of models) {
      const option = new Option(model.label + " · " + (availability[model.status] ?? model.status), model.id);
      option.disabled = model.status !== "available";
      modelMenu.add(option);
    }
    const available = models.filter(model => model.status === "available");
    modelMenu.value = available.find(model => model.id === previous)?.id
      ?? available.find(model => model.kind === "mock")?.id ?? "";
    modelMenu.disabled = !available.length;
    gatewayStatus.textContent = "网关已连接 · " + available.length + " / " + models.length + " 个模型可用";
  } catch (error) {
    modelMenu.replaceChildren(new Option("模型清单暂不可用", ""));
    gatewayStatus.textContent = error.message;
  } finally {
    refresh.disabled = false;
    updateSend();
  }
}

byId("open-lab").onclick = () => {
  lab.showModal();
  loadModels();
};
refresh.onclick = loadModels;
modelMenu.onchange = updateSend;
promptField.oninput = updateSend;
byId("gateway-form").onsubmit = async event => {
  event.preventDefault();
  if (send.disabled || sending) return;
  const selected = modelMenu.value;
  const question = promptField.value.trim();
  sending = true;
  updateSend();
  reply.textContent = "正在调用 " + selected + "…";
  try {
    const result = await gatewayRequest("/v1/chat", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({model: selected, messages: [{role: "user", content: question}]})
    }, 195000);
    reply.replaceChildren(
      text("p", result.content, "gateway-content"),
      text("p", "所选模型 " + selected + " · 实际模型 " + result.actual_model + " · " + result.latency_ms + " ms"),
      text("p", "调用编号 " + result.call_id)
    );
  } catch (error) {
    reply.textContent = selected + " 调用失败 · " + error.message;
  } finally {
    sending = false;
    updateSend();
  }
};
