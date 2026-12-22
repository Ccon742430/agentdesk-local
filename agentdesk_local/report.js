"use strict";
const $ = id => document.getElementById(id);
const data = JSON.parse($("data").textContent);
const agents = data.agents;
const children = new Map();
for (const a of agents) {
  if (!children.has(a.parent)) children.set(a.parent, []);
  children.get(a.parent).push(a);
}
// 根任务按组内最近活动排序。栈遍历可容纳很深的任务树。
const recency = new Map();
for (const a of agents) {
  const recent = Math.min(recency.get(a.root) ?? Infinity, a.age ?? Infinity);
  recency.set(a.root, recent);
}
const roots = (children.get(null) || []).sort((a,b) => recency.get(a.id) - recency.get(b.id));
const order = [];
const stack = roots.map(a => [a, 0]).reverse();
while (stack.length) {
  const [a, depth] = stack.pop();
  order.push([a, depth]);
  const nested = children.get(a.id) || [];
  for (let i = nested.length - 1; i >= 0; i--) stack.push([nested[i], depth + 1]);
}
let zh = navigator.language.startsWith("zh");
let selected = order[0]?.[0];
let filter = "all";
const t = (en, cn) => zh ? cn : en;
const words = {
  main:["Main session","主会话"],assistant:["Assistant","助手"],worker:["Worker","执行助手"],
  reviewer:["Reviewer","审查助手"],explorer:["Explorer","探索助手"],
  unknown:["Unknown","未知"],active:["Active","活跃"],ended:["Ended","已结束"],
  failed:["Failed","失败"],stale:["Stale","待核实"],stopped:["Stopped","已中断"],
  read:["Read only","只读"],limited:["Scoped write","限域写入"],full:["Full write","不限写入"],
  open:["Allowed","允许"],restricted:["Restricted","受限"],never:["Never","不请求"],
  "on-request":["On request","按需请求"],"on-failure":["On failure","失败时请求"],
  untrusted:["Untrusted","不受信任时"],"unless-trusted":["Unless trusted","不受信任时"],
  all:["All","全部"],flagged:["Review","需关注"],
  history_unavailable:["History unavailable. Turn states are unknown.","历史库不可用，轮次状态标为未知。"],
  edges_unavailable:["Incomplete parent links. Overlap checks are off.","父子关系缺失或有歧义，已停用同目录判断。"],
  broken_tree:["Some relationships are incomplete. Affected groups are excluded from overlap checks.","部分任务缺少父节点或存在循环，相关组已从同目录判断中排除。"]
};
const word = key => t(...(words[key] || words.unknown));
function el(tag, text, style) {
  const e = document.createElement(tag);
  if (style) e.className = style;
  if (text !== undefined) e.textContent = text;
  return e;
}
function age(value) {
  if (value === null) return "—";
  const [n,unit] = value < 60 ? [value,"s"] : value < 3600 ? [value/60,"m"] :
    value < 86400 ? [value/3600,"h"] : [value/86400,"d"];
  return Math.floor(n) + (zh ? ({s:" 秒",m:" 分",h:" 时",d:" 天"})[unit] : unit);
}
function details(a) {
  const box = $("details");
  box.replaceChildren();
  if (!a) {
    box.append(el("p", t("No session selected.", "没有选中的会话。")));
    return;
  }
  box.append(el("div", t("Session","会话") + "  /  " + a.id, "kicker"),
    el("h2", a.name || word(a.role)), el("div", word(a.state) + "  ·  " + word(a.role), "tag"));
  const fields = el("dl");
  for (const [title, value] of [
    [t("Workspace","工作区"),a.workspace || "—"],
    [t("Parent","父会话"),a.parent || "—"],
    [t("File access","文件权限"),word(a.fs)],
    [t("Network","网络"),word(a.net)],
    [t("Approval","审批"),word(a.approval)],
    [t("Age at capture","距采样时间"),age(a.age)]
  ]) {
    const line = el("div");
    line.append(el("dt", title),el("dd", value));
    fields.append(line);
  }
  box.append(fields);
  for (const flag of a.flags) {
    const [title, body] = {
      overlap:[t("Possible write overlap","同目录可能有写入重叠"),
        t("Separate groups share a working directory and each policy allows some writes. Check their writable paths and assigned files.",
          "多个独立组使用同一工作目录，且各自策略允许写入。请核对实际可写路径和分工，确认是否涉及同一文件。")],
      scope:[t("Check review scope","核对审查权限"),
        t("This review or exploration role has unrestricted file access.","这名审查或探索助手可跨目录写入，请确认其工作范围。")],
      stale:[t("Check for progress","核实进度"),
        t("The turn is marked in progress, with no activity for over ten minutes.","记录为进行中，超过十分钟没有更新。请回原会话确认。")],
      failed:[t("Last turn failed","最近一轮失败"),
        t("Check what completed before retrying the task.","请回原会话核对已完成的步骤，再决定是否重试。")]
    }[flag];
    const card = el("div",undefined,"flag");
    card.append(el("h3",title),el("p",body));
    if (flag === "overlap") {
      const refs = el("div",undefined,"refs");
      for (const peer of agents.filter(x => x.workspace === a.workspace && x.root !== a.root && x.flags.includes("overlap"))) {
        const button = el("button", "↗ " + peer.id);
        button.onclick = () => {
          $("search").value = "";
          filter = "all";
          selected = peer;
          render();
          const target = document.querySelector(".row[aria-pressed=true]");
          target?.focus({preventScroll:true});
          target?.scrollIntoView({block:"center"});
        };
        refs.append(button);
      }
      card.append(refs);
    }
    box.append(card);
  }
}
function drawList() {
  const term = $("search").value.trim().toLowerCase();
  const hits = order.filter(([a]) =>
    (filter === "all" || (filter === "active" ? a.state === "active" : a.flags.length)) &&
    [a.name, a.id, a.workspace, word(a.role)].join(" ").toLowerCase().includes(term)
  );
  if (!hits.some(([a]) => a === selected)) selected = hits[0]?.[0];
  const list = $("list");
  list.replaceChildren();
  const fragment = document.createDocumentFragment();
  for (const [a,depth] of hits) {
    const row = el("button",undefined,"row " + (depth ? "child" : "root"));
    const title = el("span",undefined,"identity");
    title.style.marginLeft = Math.min(Math.max(depth - 1,0),3) * 12 + "px";
    title.append(el("span", a.id, "code"),el("span", a.name || word(a.role), "label"));
    if (a.flags.length) title.append(el("span","!","alert-dot"));
    row.append(title,el("span",word(a.state),"state " + a.state),el("span",word(a.fs)),el("span",age(a.age),"age"));
    row.setAttribute("aria-pressed", a === selected);
    row.onclick = () => {
      list.querySelector("[aria-pressed=true]")?.setAttribute("aria-pressed","false");
      row.setAttribute("aria-pressed","true");
      selected = a;
      details(a);
      if (innerWidth <= 860) $("details").scrollIntoView({block:"nearest"});
    };
    fragment.append(row);
  }
  if (!hits.length) fragment.append(el("p", t("No matching sessions.","没有匹配的会话。"),"empty"));
  list.append(fragment);
  $("count").textContent = hits.length + " / " + agents.length + t(" sessions   ·   !  Needs review"," 个会话   ·   !  需要关注");
  details(selected);
}
function render() {
  document.documentElement.lang = zh ? "zh-CN" : "en";
  $("badge").textContent = data.demo ? t("DEMO","演示") : data.names ? t("PRIVATE","含名称") : t("LOCAL","本地");
  $("language").textContent = t("中文","English");
  $("eyebrow").textContent = t("Codex  /  Offline snapshot","Codex  /  离线快照");
  $("title").textContent = t("Session tree","会话任务树");
  $("warnings").textContent = data.warnings.map(word).join(" ");
  $("metrics").replaceChildren();
  for (const [n, label] of [[roots.length,t("Groups","会话组")],
      [agents.filter(a => a.state === "active").length,word("active")],
      [agents.filter(a => a.flags.length).length,t("To review","需关注")]]) {
    const stat = el("div",undefined,"stat");
    stat.append(el("b",n),el("small",label));
    $("metrics").append(stat);
  }
  $("filters").replaceChildren();
  for (const key of ["all","active","flagged"]) {
    const button = el("button",word(key));
    button.setAttribute("aria-pressed", key === filter);
    button.onclick = () => {
      filter = key;
      for (const btn of $("filters").children) btn.setAttribute("aria-pressed",btn === button);
      drawList();
    };
    $("filters").append(button);
  }
  $("search").placeholder = t("Search name, ID, W01…","搜索名称、编号、W01…");
  $("search").setAttribute("aria-label",$("search").placeholder);
  $("columns").replaceChildren(...[t("Session","会话"),t("Status","状态"),t("Files","文件权限"),t("Age","距采样")].map(x => el("span",x)));
  $("note").textContent = t("Activity reflects the last recorded turn. Select a session to inspect its recorded permissions. This report cannot control agents.",
    "活跃度取自最近一轮的记录。选择会话可查看当时的权限。此报告无法控制助手或更改授权。");
  $("privacy").textContent = data.demo ? t("Synthetic example  /  No local sessions loaded","虚构示例  /  未加载本地会话") :
    data.names ? t("Contains local labels. Keep this report private.","含本地名称，请妥善保管。") :
    t("Labels, paths and original IDs omitted","已省略名称、路径和原始编号");
  $("snapshot").textContent = new Date(data.at * 1000).toISOString().slice(0,19).replace("T"," ") + " UTC";
  drawList();
}
$("language").onclick = () => { zh = !zh; render(); };
$("search").oninput = drawList;
render();
