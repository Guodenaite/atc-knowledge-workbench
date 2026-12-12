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
  const meta = text("div", [evidence.version.version_label, locator].filter(Boolean).join(" · "), "source-meta");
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
let webSession = null;
let askPending = false;
let askError = "";
let allowFollowup = false;
function usesWebSearch() {
  return modelMenu.selectedOptions[0]?.dataset.webSearch === "true";
}

async function sendQuestion(raw) {
  const question = raw.trim();
  if (!question || askPending) return;
  const selected = modelMenu.value;
  if (!selected) { lastQuestion=question; liveSession=webSession=null; askError="问答暂不可用，请在回答方式中刷新，或先浏览法规。"; askView(); return; }
  const web = usesWebSearch();
  const followup = allowFollowup;
  lastQuestion = question;
  field.value = question;
  askPending = true;
  askError = "";
  liveSession = null;
  webSession = null;
  askView();
  try {
    const response = await fetch(web ? "/api/gateway/web-chat" : "/api/agent/chat", {
      method: "POST", headers: {"Content-Type":"application/json"},
      body: JSON.stringify(web ? {model:selected, question}
        : {question, selected_model:selected, snapshot_id:snapshot, enable_followup:followup}),
    });
    const data = await response.json();
    if (!response.ok) {
      askError = web ? (data.error?.message || "暂时无法取得联网回答。")
        : "暂时无法取得回答。请稍后重试，或切换回答方式。";
    } else if (web && typeof data.content === "string" && Array.isArray(data.sources)) {
      webSession = {question, ...data};
    } else if (!web && data.snapshot_id === snapshot) {
      liveSession = data;
    } else {
      throw Error("Invalid answer response");
    }
  } catch (error) {
    askError = "暂时无法取得回答。请稍后重试，或切换回答方式。";
  } finally {
    askPending = false;
    if (current === "ask") askView();
  }
}
function showWebAnswer(session) {
  const article = document.createElement("article");
  article.className = "law-row web-answer";
  const provider = names.get(session.actual_model) ?? session.actual_model;
  const state = session.searched ? "已联网搜索" : "服务未返回可确认的搜索记录";
  article.append(text("small", provider + " · " + session.upstream_model + " · " + state),
    text("h3", session.question), text("p", session.content));
  if (session.sources.length) {
    const list = document.createElement("ol");
    for (const source of session.sources) {
      let url;
      try { url = new URL(source.url); } catch { continue; }
      if (!["http:", "https:"].includes(url.protocol)) continue;
      const item = document.createElement("li");
      const link = text("a", source.title || url.hostname);
      link.href = url.href;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      item.append(link, text("small", " " + url.hostname));
      list.append(item);
    }
    if (list.children.length) article.append(text("h4", "网页来源"), list);
  }
  body.append(article);
}
function showSessionGraph(session, evidence) {
  if (!session.graph?.edges.length) return;
  const titles = new Map(session.graph.nodes.map(node => [node.id, node.name]));
  const graph = document.createElement("details");
  graph.className = "session-graph";
  graph.append(text("summary", "证据图谱 · " + session.graph.edges.length + " 条关联"));
  for (const edge of session.graph.edges) {
    const row = document.createElement("article");
    row.className = "graph-edge";
    const endpoints = document.createElement("div");
    endpoints.className = "graph-endpoints";
    endpoints.append(text("span", titles.get(edge.from) ?? "条款"),
      text("small", edge.relation + " →"), text("span", titles.get(edge.to) ?? "相关条款"));
    row.append(endpoints, text("small", edge.status === "confirmed" ? "已确认" : "待复核"));
    for (const id of edge.evidence_ids) {
      const item = evidence.get(id);
      if (!item) continue;
      const source = button("查看出处 · " + (item.article_no || "原文"), () => inspect(item));
      source.dataset.evidenceId = id;
      row.append(source);
    }
    graph.append(row);
  }
  body.append(graph);
}
function askView() {
  const web = usesWebSearch();
  heading(web ? "联网问答" : "法规问答");
  const form = document.createElement("form");
  form.className = "save-note question-form";
  const input = document.createElement("input");
  input.type = "search";
  input.required = true;
  input.maxLength = 2048;
  input.value = lastQuestion;
  input.placeholder = web ? "例如：航空规章有哪些？" : "例如：民航法第34条？";
  input.setAttribute("aria-label", web ? "联网问题" : "法规问题");
  const submit = text("button", askPending ? (web ? "搜索中…" : "查证中…") : "提问");
  input.disabled = submit.disabled = askPending;
  const option = document.createElement("label");
  option.className = "followup-option";
  const checkbox = document.createElement("input");
  checkbox.type = "checkbox";
  checkbox.checked = allowFollowup;
  checkbox.disabled = askPending;
  checkbox.onchange = () => { allowFollowup = checkbox.checked; };
  option.append(checkbox, "同时查阅关联条款");
  form.append(input);
  if (!web) form.append(option);
  form.append(submit);
  form.onsubmit = event => { event.preventDefault(); sendQuestion(input.value); };
  body.append(form);
  if (askPending) return;
  if (askError) body.append(text("p", askError), button("重试", () => sendQuestion(lastQuestion)));
  if (webSession) showWebAnswer(webSession);
  if (liveSession) {
    const evidence = new Map(liveSession.evidence.map(e => [e.evidence_id,e]));
    for (const answer of liveSession.answers) {
      const part = document.createElement("article");
      part.className = "law-row";
      part.append(text("small",states[answer.status]), text("h3",answer.subquestion), text("p",displayAnswer(answer,liveSession)));
      for (const id of answer.evidence_ids) {
        const item = evidence.get(id);
        if (!item) continue;
        const label = answer.status === "supported" ? "核对依据" : "查看候选原文";
        const source = button(label + " · " + (item.article_no || "原文"), () =>
          inspect(item,answer.status === "supported" ? answer.text : ""));
        source.dataset.evidenceId = id;
        part.append(source);
      }
      body.append(part);
    }
    showSessionGraph(liveSession, evidence);
  }
  const examples = document.createElement("details");
  examples.open = !liveSession && !webSession && !askError;
  examples.append(text("summary","试一道问题"));
  const list = document.createElement("div");
  list.className = "question-list";
  const prompts = web ? ["航空规章有哪些？", "光合作用是什么？"] : questions.map(q => q.question);
  for (const prompt of prompts) list.append(button(prompt, () => sendQuestion(prompt)));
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
  field.placeholder=asking?(usesWebSearch()?"输入联网问题":"输入法规问题"):"搜索条号或关键词";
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

const modelDialog = byId("model-choice");
const modelMenu = byId("gateway-model");
const refresh = byId("refresh-models");
const modelHint = byId("model-hint");
let modelsLoaded = false;
let loadingModels = false;
const states = {supported:"有条文依据", needs_input:"请补充信息", insufficient:"依据不足"};
const names = new Map([
  ["mock","仅查原文"], ["qwen3-14b","通用问答"], ["qwen3-14b-atc-sft","空管专业问答"],
  ["qwen-plus","通义千问"], ["deepseek-chat","DeepSeek"]
]);

function displayAnswer(answer, session) {
  if (session.source === "mock" && answer.status === "insufficient" && answer.text.includes("模拟模型")) {
    return "以下为相关条款，请结合原文核对；当前没有生成结论。";
  }
  // Preserve the model's substantive answer; render formal citations as document and article.
  let value = answer.text;
  for (const item of session.evidence) {
    value = value.replaceAll(item.evidence_id, item.document.title + " " + (item.article_no || "原文"));
  }
  return value;
}

function updateModelView() {
  const web = usesWebSearch();
  modelHint.textContent = web ? "使用云模型搜索公开网页并汇总来源。"
    : modelMenu.value === "mock" ? "查找相关条款，供你阅读原文。"
    : modelMenu.value ? "" : "问答暂不可用，可先浏览法规。";
  if (current === "ask") {
    lastQuestion = body.querySelector(".question-form input[type=search]")?.value ?? lastQuestion;
    field.placeholder = web ? "输入联网问题" : "输入法规问题";
    field.setAttribute("aria-label", field.placeholder);
    askView();
  }
}

async function loadModels() {
  if (loadingModels) return;
  loadingModels = true;
  refresh.disabled = true;
  try {
    const response = await fetch("/api/gateway/models",{signal:AbortSignal.timeout(13000)});
    if (!response.ok) throw Error();
    const {models} = await response.json();
    const previous = modelMenu.value;
    modelMenu.replaceChildren();
    for (const m of models) {
      const label = names.get(m.id) || m.label;
      const option = new Option(label + (m.status === "available" ? "" : "（暂不可用）"),m.id);
      option.dataset.webSearch = String(m.web_search === true);
      option.disabled = m.status !== "available"; modelMenu.add(option);
    }
    const available = models.filter(m=>m.status==="available");
    modelMenu.value = available.find(m=>m.id===previous)?.id ?? available.find(m=>m.kind==="mock")?.id ?? available[0]?.id ?? "";
    modelMenu.disabled = !available.length;
    updateModelView();
    modelsLoaded = !!available.length;
  } catch {
    modelMenu.replaceChildren(new Option("暂不可用",""));
    modelMenu.disabled = true;
    modelHint.textContent = "暂时无法读取回答方式，请稍后重试。";
    modelsLoaded = false;
  } finally {refresh.disabled=false; loadingModels=false;}
}
byId("open-lab").onclick = () => { modelDialog.showModal(); loadModels(); };
modelDialog.querySelector(".close").onclick = () => modelDialog.close();
refresh.onclick = loadModels;
modelMenu.onchange = updateModelView;
