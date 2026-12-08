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
  services: { title: "空中交通服务，如何区分？", articles: [
    ["KGZ-2022-005-001", "空中交通服务", "空中交通服务包括空中交通管制服务、飞行情报服务和告警服务。"],
    ["KGZ-2022-006-001", "管制服务的三种分类", "管制服务又分为机场管制、进近管制和区域管制。"]
  ] },
  management: { title: "空中交通管理涵盖哪些工作？", articles: [
    ["KGZ-2022-004-001", "管理范围", "空中交通管理包括空中交通服务、空中交通流量管理和空域管理。"]
  ] }
};
async function initReader() {
  const extracts = await read("/extracts.json");
  const buttons = document.querySelectorAll("[data-issue]");
  function show(id) {
    const topic = topics[id];
    byId("reader-title").textContent = topic.title;
    byId("answers").replaceChildren(...topic.articles.map(([key, heading, body]) =>
      answerRow(heading, body, [extracts.evidence.find(e => e.evidence_id === key)])));
    for (const button of buttons) {
      if (button.dataset.issue === id) button.setAttribute("aria-current", "page");
      else button.removeAttribute("aria-current");
    }
  }
  for (const button of buttons) button.onclick = () => show(button.dataset.issue);
  show("services");
}
initReader().catch(err => byId("answers").textContent = "本地节选载入失败：" + err.message);
const lab = byId("lab");
byId("open-lab").onclick = () => lab.showModal();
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
