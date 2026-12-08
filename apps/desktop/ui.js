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
  details.append(text("summary", "" + (evidence.article_no ?? locator)));
  const body = document.createElement("div");
  body.className = "evidence";
  body.append(text("strong", evidence.document.title), text("blockquote", evidence.original_text));
  const meta = text("div", [evidence.version.version_label, locator, evidence.evidence_id].filter(Boolean).join(" · "), "source-meta");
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
const body = byId("desk-body");
const field = byId("source-query");
const tabs = [...document.querySelectorAll("[data-view]")];
let catalog, questions, snapshot, current = "laws", revision = 0;
let activeSource, lastClaim = "", lastQuestion = "";
const shelfKey = "atc-topic-notes-v1";
function button(label, action, className = "action") {
  const b = text("button", label, className);
  b.type = "button";
  b.onclick = action;
  return b;
}
function heading(title, meta = "") {
  byId("desk-title").textContent = title;
  byId("desk-meta").textContent = meta;
  body.replaceChildren();
}
function sources(bundle) {
  return bundle.evidence.map(e => {
    const c = bundle.clauses.find(x => x.clause_id === e.clause_id);
    const version = bundle.versions.find(x => x.version_id === c.version_id);
    return {...e, article_no:c.article_no, version, document:bundle.documents.find(d => d.document_id === version.document_id)};
  });
}
function inspect(item, claim = "") {
  activeSource = item;
  lastClaim = claim;
  navigate("proof", true);
}
function row(item, claim = "") {
  const block = document.createElement("article");
  block.className = "law-row";
  block.append(text("small", item.document.aliases.at(-1) + " · " + item.article_no),
    text("p", claim || item.original_text.split("。")[0] + "。"),
    citation(item), button("核对依据 ↗", () => inspect(item, claim)));
  return block;
}
function catalogView() {
  heading("法规目录", catalog.length + " 条收录条款");
  const list = document.createElement("div");
  list.className = "volumes";
  for (const version of new Set(catalog.map(e => e.version.version_id))) {
    const items = catalog.filter(e => e.version.version_id === version);
    const first = items[0];
    const fullTitle = first.document.title.split("》")[0].replace("《","");
    const b = button("", () => {
      heading(fullTitle, items.length + " 条");
      body.append(button("← 法规目录", catalogView), ...items.map(item => row(item)));
    },"volume");
    b.append(text("small",first.version.version_label),text("strong",fullTitle),text("span",items.length + " 条　↗"));
    list.append(b);
  }
  body.append(list);
}
async function lookup(query, version) {
  const request = ++revision;
  heading(query, "查询中…");
  const params = new URLSearchParams({q:query});
  if (version) params.set("version",version);
  try {
    const result = await read("/api/lookup?" + params);
    if (request !== revision) return;
    const {status,hits,choices} = result.data;
    if (status === "needs_input") {
      heading(query, "请选择法规");
      body.append(...choices.map(c=>button(c.document_title,()=>lookup(query,c.version_id))));
    } else {
      heading(query, hits.length + " 条结果");
      body.append(...hits.map(h=>row(h.evidence)));
      if (!hits.length) body.append(text("p","未找到对应条款，可改用条号或法规名称。"));
    }
  } catch {
    if (request === revision) {
      heading(query,"查询服务暂不可用");
      body.append(button("重试",()=>lookup(query,version)),button("浏览收录原文",catalogView));
    }
  }
}
let liveSession = null;
let askPending = false;
let askError = "";
let allowFollowup = false;
async function sendQuestion(raw) {
  const question = raw.trim();
  if (!question || askPending) return;
  const selected = modelMenu.value || "mock";
  const followup = allowFollowup;
  lastQuestion = question;
  field.value = question;
  askPending = true;
  askError = "";
  liveSession = null;
  askView();
  try {
    const response = await fetch("/api/agent/chat", {
      method: "POST", headers: {"Content-Type":"application/json"},
      body: JSON.stringify({question, selected_model:selected, snapshot_id:snapshot, enable_followup:followup}),
    });
    const data = await response.json();
    if (!response.ok) throw Error(data.error?.message || "会话服务暂不可用。");
    if (data.snapshot_id !== snapshot) throw Error("会话与当前知识库版本不一致。");
    liveSession = data;
  } catch (error) {
    askError = error.message;
  } finally {
    askPending = false;
    if (current === "ask") askView();
  }
}
function showSessionGraph(session, evidence) {
  if (!session.graph?.edges.length) return;
  const titles = new Map(session.graph.nodes.map(node => [node.id, node.name]));
  const graph = document.createElement("details");
  graph.className = "session-graph";
  graph.append(text("summary", "证据图谱 · " + session.graph.edges.length + " 条连线"));
  for (const edge of session.graph.edges) {
    const row = document.createElement("article");
    row.className = "graph-edge";
    const endpoints = document.createElement("div");
    endpoints.className = "graph-endpoints";
    endpoints.append(text("span", titles.get(edge.from) ?? edge.from),
      text("small", edge.relation + " →"), text("span", titles.get(edge.to) ?? edge.to));
    row.append(endpoints, text("small", edge.status === "confirmed" ? "已确认" : "待复核"));
    for (const id of edge.evidence_ids) {
      const item = evidence.get(id);
      if (!item) continue;
      const source = button("核对连线依据 · " + (item.article_no || id), () => inspect(item));
      source.dataset.evidenceId = id;
      row.append(source);
    }
    graph.append(row);
  }
  body.append(graph);
}
function askView() {
  heading("法规问答", "当前选择 · " + (modelMenu.value || "mock"));
  const form = document.createElement("form");
  form.className = "save-note question-form";
  const input = document.createElement("input");
  input.type = "search";
  input.required = true;
  input.maxLength = 2048;
  input.value = lastQuestion;
  input.placeholder = "例如：民航法第34条？";
  input.setAttribute("aria-label","法规问题");
  const submit = text("button", askPending ? "查证中…" : "提问");
  input.disabled = submit.disabled = askPending;
  const option = document.createElement("label");
  option.className = "followup-option";
  const checkbox = document.createElement("input");
  checkbox.type = "checkbox";
  checkbox.checked = allowFollowup;
  checkbox.disabled = askPending;
  checkbox.onchange = () => { allowFollowup = checkbox.checked; };
  option.append(checkbox, "证据不足时补查一次");
  form.append(input, option, submit);
  form.onsubmit = event => { event.preventDefault(); sendQuestion(input.value); };
  body.append(form);
  if (askPending) return;
  if (askError) body.append(text("p", askError), button("重试", () => sendQuestion(lastQuestion)));
  if (liveSession) {
    const evidence = new Map(liveSession.evidence.map(e => [e.evidence_id,e]));
    const modelLabel = liveSession.actual_model + (liveSession.source === "mock" ? "（模拟）" : "");
    const info = text("p", "所选模型 " + liveSession.selected_model + " · 实际模型 " + modelLabel +
      " · 补查 " + (liveSession.followup_count ?? 0) + " 次", "source-meta");
    info.id = "session-summary";
    body.append(info);
    for (const answer of liveSession.answers) {
      const part = document.createElement("article");
      part.className = "law-row";
      part.append(text("small",states[answer.status]), text("h3",answer.subquestion), text("p",answer.text));
      for (const id of answer.evidence_ids) {
        const item = evidence.get(id);
        if (!item) continue;
        const label = answer.status === "supported" ? "核对依据" : "查看候选原文";
        const source = button(label + " · " + (item.article_no || id), () =>
          inspect(item,answer.status === "supported" ? answer.text : ""));
        source.dataset.evidenceId = id;
        part.append(source);
      }
      body.append(part);
    }
    const trace = document.createElement("details");
    trace.append(text("summary","查证过程"), text("p", "运行编号 " + liveSession.run_id +
      " · 快照 " + liveSession.snapshot_id, "source-meta"));
    const events = document.createElement("ol");
    for (const event of liveSession.events) events.append(text("li",event.message));
    trace.append(events);
    body.append(trace);
    showSessionGraph(liveSession, evidence);
  }
  const examples = document.createElement("details");
  examples.open = !liveSession && !askError;
  examples.append(text("summary","试一道问题"));
  const list = document.createElement("div");
  list.className = "question-list";
  for (const q of questions) list.append(button(q.question,()=>sendQuestion(q.question)));
  examples.append(list);
  body.append(examples);
}
function loadTopics() {
  const value = JSON.parse(localStorage.getItem(shelfKey) || "[]");
  if(!Array.isArray(value)) throw Error("invalid notes");
  return value;
}
function persist(topics) { localStorage.setItem(shelfKey,JSON.stringify(topics)); }
function proofView() {
  heading("核对依据",activeSource?.article_no || "");
  if (!activeSource) {
    body.append(text("p","选择要核对的条款，或从回答旁的引用进入。"));
    const select = document.createElement("select");
    select.setAttribute("aria-label","选择条款");
    for (const e of catalog) select.add(new Option(e.document.aliases.at(-1)+" · "+e.article_no,e.evidence_id));
    body.append(select,button("打开原文",()=>inspect(catalog.find(e=>e.evidence_id===select.value))));
    return;
  }
  if(lastClaim) body.append(text("h3","待核对的结论"),text("p",lastClaim));
  const entry = citation(activeSource);
  entry.open = true;
  body.append(entry,button("另选条款",()=>{activeSource=null;lastClaim="";proofView();}));
  const form = document.createElement("form");
  form.className="save-note";
  const input = document.createElement("input");
  input.placeholder="输入或选择专题名";input.required=true;input.maxLength=60;input.setAttribute("aria-label","专题名");
  const choices=document.createElement("datalist");choices.id="topic-names";
  try {for(const t of loadTopics()) choices.append(new Option(t.name));}catch{}
  input.setAttribute("list",choices.id);
  const submit=text("button","保存到专题"),status=text("small","");
  status.setAttribute("role","status");
  form.append(input,choices,submit,status);
  form.onsubmit=event=>{
    event.preventDefault();const name=input.value.trim();if(!name)return;
    try {
      const topics=loadTopics();let t=topics.find(x=>x.name===name);
      if(!t){t={name,notes:[]};topics.push(t);}
      let note=t.notes.find(n=>n.snapshot===snapshot && n.item.evidence_id===activeSource.evidence_id);
      if(!note){note={snapshot,item:activeSource,claims:[]};t.notes.push(note);}
      if(lastClaim&&!note.claims.includes(lastClaim)) note.claims.push(lastClaim);
      persist(topics);status.textContent="已保存至「"+name+"」";
    } catch {status.textContent="保存失败，请检查浏览器存储权限。";}
  };
  body.append(form);
}
function topicsView() {
  heading("我的专题","保存在此浏览器");
  let topics;
  try{topics=loadTopics();}catch{body.append(text("p","专题暂时无法读取。"));return;}
  if(!topics.length){body.append(text("p","核对原文后，可将条款和结论保存到专题。"),button("选一条依据",()=>navigate("proof",true)));return;}
  for (const t of topics) {
    const section=document.createElement("details");section.className="law-row";
    section.append(text("summary",t.name+" · "+t.notes.length+" 条"));
    for (const n of t.notes) {
      section.append(text("h3",n.item.document.aliases.at(-1)+" · "+n.item.article_no));
      for (const claim of n.claims) section.append(text("p",claim));
      section.append(citation(n.item));
    }
    section.append(button("导出学习提纲",()=>{
      const lines=["# "+t.name];
      for(const n of t.notes) lines.push("","## "+n.item.document.title+" "+n.item.article_no,...n.claims,"",n.item.original_text,"",n.item.version.version_label,n.item.version.source_url);
      const url=URL.createObjectURL(new Blob([lines.join("\n")],{type:"text/markdown;charset=utf-8"}));
      const a=document.createElement("a");a.href=url;a.download=t.name.replace(/[\\/:*?"<>|]/g,"_")+".md";a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
    }));
    body.append(section);
  }
}
function navigate(view, reveal=false) {
  revision++;current=view;
  for(const tab of tabs) tab.setAttribute("aria-pressed",String(tab.dataset.view===view));
  const asking=view==="ask";
  field.placeholder=asking?"输入法规问题":"搜索条号或关键词";
  field.setAttribute("aria-label",field.placeholder);field.value=asking?lastQuestion:"";
  if(view==="laws") catalogView();
  field.maxLength=asking ? 2048 : 200;
  if (asking) {
    askView();
    if (!modelsLoaded) loadModels();
  }
  if(view==="proof") proofView();
  if(view==="topics") topicsView();
  if(reveal) byId("reading").scrollIntoView({block:"start"});
}
async function initReader() {
  const [bundle,cases]=await Promise.all([read("/catalog.json"),read("/questions.json")]);
  catalog=sources(bundle);questions=cases;snapshot=bundle.snapshot_id;
  for(const tab of tabs) tab.onclick=()=>navigate(tab.dataset.view,true);
  byId("source-search").onsubmit=event=>{
    event.preventDefault();const q=field.value.trim();if(!q)return;
    if(current==="ask"){sendQuestion(q);}
    else {navigate("laws");field.value=q;lookup(q);}
    byId("reading").scrollIntoView({block:"start"});
  };
  navigate("laws");
}
initReader().catch(()=>{heading("法规资料暂时无法读取");body.append(text("p","请刷新重试。"));});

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

const modelMenu = byId("gateway-model");
const refresh = byId("refresh-models");
const promptField = byId("gateway-question");
const send = byId("gateway-send");
const gatewayStatus = byId("gateway-status");
const reply = byId("gateway-reply");
let sending = false;
let modelsLoaded = false;
const availability = {available: "可用", missing_key: "缺少密钥", unreachable: "服务未连接"};

async function gatewayRequest(path, options, timeout) {
  let response;
  try {
    response = await fetch("/api/gateway" + path, {...options, signal: AbortSignal.timeout(timeout)});
  } catch (error) {
    if (error.name === "TimeoutError") throw Error("请求超时，请检查网关运行状态。");
    throw Error("无法连接模型网关，请检查服务是否启动。");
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
    const {models} = await gatewayRequest("/models", {}, 13000);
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
      ?? available.find(model => model.kind === "mock")?.id ?? available[0]?.id ?? "";
    modelMenu.disabled = !available.length;
    modelsLoaded = true;
    gatewayStatus.textContent = "网关已连接 · " + available.length + " / " + models.length + " 个模型可用";
    if (current === "ask") byId("desk-meta").textContent = "当前选择 · " + (modelMenu.value || "mock");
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
modelMenu.onchange = () => { updateSend(); if (current === "ask") askView(); };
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
    const result = await gatewayRequest("/chat", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({model: selected, messages: [{role: "user", content: question}]})
    }, 195000);
    const info = document.createElement("details");
    info.append(text("summary", "调用详情"),
      text("p", "所选模型 " + selected + " · 实际模型 " + result.actual_model + " · " + result.latency_ms + " ms"),
      text("p", "调用编号 " + result.call_id));
    reply.replaceChildren(text("p", result.content, "gateway-content"), info);
  } catch (error) {
    reply.textContent = selected + " 调用失败 · " + error.message;
  } finally {
    sending = false;
    updateSend();
  }
};
