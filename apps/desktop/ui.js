const el = id => document.getElementById(id);
const textNode = (tag, value) => {
  const node = document.createElement(tag);
  node.textContent = value;
  return node;
};
const states = { supported: "已支持", needs_input: "需用户补充", insufficient: "证据不足" };
function render(session) {
  el("history").textContent = session.question;
  el("model").textContent = "实际模型 · " + session.actual_model + "（模拟）";
  el("events").replaceChildren(...session.events.map(event => textNode("li", event.message)));
  el("answers").replaceChildren(...session.answers.map(answer => {
    const card = document.createElement("article");
    card.append(textNode("h3", answer.subquestion), textNode("p", states[answer.status] + " · " + answer.text));
    for (const id of answer.evidence_ids) {
      const evidence = session.evidence.find(record => record.evidence_id === id);
      const button = textNode("button", evidence ? "查看依据 · " + id : "未找到依据 · " + id);
      button.disabled = !evidence;
      button.onclick = () => el("passage").replaceChildren(
        textNode("strong", evidence.document.title), textNode("p", evidence.version.version_label + " · " + (evidence.locator.paragraph ?? ("第 " + evidence.locator.page + " 页"))),
        textNode("p", evidence.original_text));
      card.append(button);
    }
    return card;
  }));
}
async function init() {
  const response = await fetch("/session.json");
  if (!response.ok) throw new Error("HTTP " + response.status);
  const session = await response.json();
  el("question").textContent = session.question;
  el("run").disabled = false;
  el("run").onclick = () => render(session);
}
init().catch(error => { el("question").textContent = "会话样例加载失败：" + error.message; });
