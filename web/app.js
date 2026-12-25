"use strict";

const app = document.querySelector("#app");
const notice = document.querySelector("#notice");
const page = location.pathname.split("/").pop() || "chat";
const questionPresets = {
  "清洗方式": "Dürfen Becher und Deckel zusammen in die Spülmaschine?",
  "商品容量": "Wie viel passt in den Becher?",
  "保温时长": "Bleibt mein Kaffee zwölf Stunden heiß?",
};
const statuses = {
  candidate: ["候选稿", "accent"], draft: ["答复草稿", "accent"],
  needs_human_review: ["待人工核实", "pending"], resolved: ["已登记答复", "good"],
  pending_review: ["待审核", "pending"], approved: ["审核通过", "good"],
  rejected: ["已驳回", "danger"], blocked: ["超限拦截", "danger"],
};
const titles = {
  content: ["德语商品文案校对", "核对容量和清洗条件，保存可供广告引用的候选稿。"],
  support: ["商品咨询与交接", "依据已核准的商品资料拟答，未覆盖的问题交给人工核实。"],
  ads: ["搜索广告审核", "为德国通勤人群选择候选素材，核对日预算并完成内部审核。"],
  analytics: ["历史广告分析", "比较两个完整自然周的点击、归因订单和转化率。"],
};
let state;
let selected = new URLSearchParams(location.search).get("record");
let requestKey;
let requestBody;
let noticeTimer;
let busy = false;
let user, sku;

const html = value => String(value ?? "").replace(/[&<>"']/g, char =>
  ({"&":"&amp;", "<":"&lt;", ">":"&gt;", '"':"&quot;", "'":"&#39;"})[char]);
const icon = name => `<svg class="icon" aria-hidden="true"><use href="#ico-${name}"></use></svg>`;
const id = value => `<code>${html(value)}</code>`;
const tag = status => `<span class="badge ${statuses[status][1]}">${statuses[status][0]}</span>`;
const stamp = date => new Intl.DateTimeFormat("zh-CN", {
  month:"2-digit", day:"2-digit", hour:"2-digit", minute:"2-digit", hour12:false
}).format(new Date(date));
const current = (rows, field) => rows.find(row => row[field] === selected) || rows[0];

function message(text, error=false) {
  clearTimeout(noticeTimer);
  notice.textContent = text;
  notice.hidden = false;
  notice.classList.toggle("error", error);
  noticeTimer = setTimeout(() => { notice.hidden = true; }, error ? 6500 : 3000);
}

async function api(path, body, key) {
  const headers = {"Content-Type":"application/json"};
  if (sku) headers["X-Cupdesk-SKU"] = sku;
  if (key) headers["Idempotency-Key"] = key;
  const options = body ? {method:"POST", headers, body:JSON.stringify(body)} : {headers};
  let response;
  try {
    response = await fetch("/api/" + path, options);
  } catch {
    throw Error("无法连接工作台，请检查网络后重试。");
  }
  if (response.status === 401) {
    location.replace("/login");
    throw Error("会话已结束，请重新登录。");
  }
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw Error(data.error || "操作未完成，请刷新工作区并重试。");
  return data;
}

function heading(title, glyph, side="") {
  return `<div class="card-head"><h3>${icon(glyph)}${title}</h3>${side}</div>`;
}

function action(text, glyph, kind="primary", extra="") {
  return `<button class="${kind}" type="submit" ${extra}>${icon(glyph)}${text}</button>`;
}

function facts() {
  const vol = state.facts["FACT-VOL"].capacity_ml;
  const care = state.facts["FACT-CARE"];
  return `<article class="card proof">
    ${heading("商品资料", "book", id(state.product.sku))}
    <dl class="reference">
      <div><dt>${icon("package")}容量</dt><dd>${vol} mL</dd><dd>${id("FACT-VOL")}</dd></div>
      <div><dt>${icon("check")}杯身</dt><dd>${html(care.body)}</dd><dd>${id("FACT-CARE")}</dd></div>
      <div><dt>${icon("alert")}杯盖</dt><dd>${html(care.lid)}</dd><dd>${id("FACT-CARE")}</dd></div>
    </dl>
    <p class="tip">${icon("bulb")}保温时长尚无资料支持。商品描述及答复应避免作出时长承诺。</p>
  </article>`;
}

function historyList(title, rows, key, label) {
  if (!rows.length) return "";
  const active = current(rows, key);
  return `<section class="card history-panel">
    ${heading(title,"clock",id(rows.length))}
    ${rows.map(row=>`<button type="button" class="history-row" data-view="${html(row[key])}"
          aria-pressed="${row === active}">
        <span>${id(row[key])}</span><span class="row-text">${html(label(row))}</span>
        ${tag(row.status)}<time>${stamp(row.created_at)}</time>${icon("right")}
      </button>`).join("")}
  </section>`;
}

function contentPage() {
  const item = current(state.copies, "copy_id");
  const original = item?.original_de || state.original;
  const result = item ? `<article class="card revision output" id="output">
    ${heading("修订文案","spark",tag(item.status))}
    <div class="copy">
      <h4 lang="de">${html(item.title_de)}</h4>
      <p lang="de">${html(item.description_de)}</p>
          <p class="translation">${state.facts["FACT-VOL"].capacity_ml} mL ${html(state.product.name)}。杯身可机洗，杯盖须手洗。</p>
      <p class="tip">${icon("check")}${html(item.reason)}</p>
    </div>
    <div class="actions">
      <button type="button" class="secondary" data-copy="${item.copy_id}">${icon("copy")}复制文案</button>
      <a class="primary" href="/ads?copy=${encodeURIComponent(item.copy_id)}">用于广告方案${icon("arrow")}</a>
    </div>
  </article>` : facts();
  return `<div class="pair work-pair">
    <form class="card work-form" data-submit="copies">
      ${heading("德语原稿","content",`<small>${state.model ? "OpenAI" : "商品规则"}</small>`)}
      <div class="fields">
        <label>商品清洗说明<textarea name="original_de" lang="de" required minlength="2"
          maxlength="800" rows="3">${html(original)}</textarea></label>
        ${state.model ? '<p class="help">将原稿和清洗依据发送给已配置的模型。</p>' :
          `<fieldset><legend>表达风格</legend><div class="choice">
            <label><input type="radio" name="tone" value="standard" ${item?.tone!=="compact"?"checked":""}>标准说明</label>
            <label><input type="radio" name="tone" value="compact" ${item?.tone==="compact"?"checked":""}>精简短句</label>
          </div></fieldset>`}
      </div>
      <div class="actions">${action("生成候选稿","spark")}<span class="help">保留历史版本</span></div>
    </form>
    ${result}
  </div>${historyList("素材记录",state.copies,"copy_id",i=>i.original_de)}`;
}

function supportPage() {
  const ticket=current(state.tickets,"ticket_id");
  let result=facts();
  if (ticket) {
    result=`<article class="card output" id="output">
      ${heading("处理结果","chat",tag(ticket.status))}
      <div class="fields">
        <blockquote>${html(ticket.question)}</blockquote>
        ${ticket.answer_de?`<p class="german" lang="de">${html(ticket.answer_de)}</p>`:""}
        <p class="help">${ticket.status==="resolved" ? "人工登记的回复，仅保存在工作区。" : html(ticket.explanation)}</p>
        ${ticket.fact_ids.length?`<p class="sources">${ticket.retrieval==="vector"?"语义匹配":"相关资料"} ${ticket.fact_ids.map(id).join(" ")}</p>`:""}
        ${ticket.status==="needs_human_review"?`<form data-submit="resolve" data-id="${ticket.ticket_id}">
          <label>人工核实后的德语答复<textarea name="answer_de" lang="de" rows="3" required
              minlength="2" maxlength="1500" placeholder="请输入已核实的答复"></textarea></label>
          ${action("登记答复","save")}
        </form>`:`<button type="button" class="secondary" data-copy="${ticket.ticket_id}">${icon("copy")}复制答复</button>`}
      </div>
    </article>`;
  }
  return `<div class="pair work-pair">
    <form class="card work-form" data-submit="questions">
      ${heading("顾客问题","support")}
      <div class="fields">
        <label>咨询内容<textarea name="question" required minlength="2" maxlength="600" rows="4"
            placeholder="输入中文或德语问题">${ticket?"":html(questionPresets["清洗方式"])}</textarea></label>
        <div class="chips">${Object.keys(questionPresets).map(name=>
          `<button type="button" data-preset="${name}">${name}</button>`).join("")}</div>
        <p class="help">根据容量和清洗资料拟答。其他问题自动进入人工核实列表。</p>
        ${state.embedding?'<p class="help">已启用语义检索。补查时会将问题和必要的商品资料发送至 OpenAI。</p>':""}
      </div>
      <div class="actions">${action("查询并拟答","doc")}<span class="help">不会发送给顾客</span></div>
    </form>${result}
  </div>${historyList("咨询记录",state.tickets,"ticket_id",t=>t.question)}`;
}

function planResult(plan) {
  if (!plan) return `<article class="card output">
    ${heading("审核条件","wallet",id("EUR"))}
    <div class="fields"><p class="limit-title"><strong>€${state.budget.daily_limit}</strong> / 天</p>
    <p>日预算在限额内的方案进入人工审核。超出限额的方案将被拦截，不产生审核事件。</p>
    <p class="tip">${icon("bulb")}审核通过后可导出方案与对应文案，广告不会自动发布。</p></div>
  </article>`;
  const copy=state.copies.find(c=>c.copy_id===plan.copy_id);
  let controls="";
  if (plan.status==="pending_review") {
    if (plan.delivery==="ready") {
      controls=user.role==="operator" ? '<p class="help">等待审核员或管理员确认。</p>' : `<form data-submit="review" data-id="${plan.plan_id}">
        <label>审核意见<input type="text" maxlength="500" name="note" placeholder="驳回时需填写原因"></label>
        <div class="buttons">
        ${action("审核通过","check","primary",'name="decision" value="approved"')}
        ${action("驳回","cross","secondary",'name="decision" value="rejected"')}</div>
      </form>`;
    } else {
      controls=`<p>审核通知尚未送达，原方案已保存。</p>
        <form data-submit="retry" data-id="${plan.plan_id}">${action("重试通知","arrow")}</form>`;
    }
  } else if (plan.status==="approved") {
    controls=`<a class="primary" href="/api/plans/${plan.plan_id}/export${sku?"?sku="+encodeURIComponent(sku):""}" download>${icon("export")}导出已审核方案</a>`;
  }
  return `<article class="card output" id="output">
    ${heading("方案详情","file",tag(plan.status))}
    <div class="fields">
      <div class="budget-label">${id(plan.plan_id)} <strong>€${plan.daily_budget}</strong> / 天</div>
      <p class="help">${id(plan.copy_id)} · ${html(plan.audience)}</p>
      <blockquote lang="de">${html(copy.title_de)}<br>${html(copy.description_de)}</blockquote>
      ${plan.reason?`<p class="warning-text">${html(plan.reason)}</p>`:""}
      ${plan.decision_note?`<p>审核意见　${html(plan.decision_note)}</p>`:""}
      ${controls}
      <details class="trace"><summary>任务与通知 ${icon("down")}</summary>
        <p>方案判定已完成 · ${html(plan.task_id)}</p>
        <p>${plan.event ? `${html(plan.transport==="local"?"本地审核":"RabbitMQ")} · ${id(plan.event.event_id)}`:"超限方案无待审事件"}</p>
        <p>审核只在工作区生效，不触发渠道投递。</p>
      </details>
    </div></article>`;
}

function adsPage() {
  const plan=current(state.plans,"plan_id");
  const source=new URLSearchParams(location.search).get("copy");
  const copy=state.copies.find(x=>x.copy_id===source)||state.copies[0];
  if (!copy) return `<article class="card empty">
    <span class="tile">${icon("file")}</span>
    <h2>先准备一份德语候选稿</h2>
    <p>每份广告方案都需要引用已保存的文案版本。</p>
    <a href="/content" class="primary">前往内容创作${icon("arrow")}</a>
  </article>`;
  return `<div class="pair work-pair">
    <form class="card work-form" data-submit="plans">
      ${heading("新建方案","ads","<small>Google Ads · 搜索广告</small>")}
      <div class="fields">
        <label>候选素材<select name="copy_id">${state.copies.map(row=>
          `<option value="${row.copy_id}" ${row===copy?"selected":""}>${row.copy_id} · ${stamp(row.created_at)}</option>`).join("")}
        </select></label>
        <p class="help" id="ad-copy" lang="de">${html(copy.description_de)}</p>
        <label>日预算（EUR）<input type="number" name="daily_budget" min="1" max="99999" required step="1" value="${state.budget.daily_budget}"></label>
        <p id="budget-help" class="help">每日上限 €${state.budget.daily_limit} · 德国通勤人群</p>
      </div>
      <div class="actions">${action("核对并提交","wallet")}<span class="help">仅供内部审核</span></div>
    </form>${planResult(plan)}
  </div>${historyList("方案记录",state.plans,"plan_id",p=>`${p.copy_id} · €${p.daily_budget} / 天`)}`;
}

const pct = value => value==null ? "—" : Number(value.toFixed(2))+"%";
const delta = (value, unit) => value==null ? "无可比分母" :
    value===0 ? "持平" : (value>0?"+":"")+value+unit;
function analyticsPage() {
  const m=state.report;
  const [a,b]=m.weeks;
  function metric(label,glyph,before,after,change,unit) {
    const style=change==null||change===0?"flat":change>0?"good":"danger";
    return `<article class="card metric"><h3>${icon(glyph)}${label}</h3>
      <div class="values"><div><strong>${after}</strong>
      <span class="badge ${style}">${delta(change,unit)}</span></div></div>
      <p>前期 ${before}</p></article>`;
  }
  const rows=[["前期","previous",a],["本期","current",b]].map(([label,key,w])=>`
    <div class="counts"><strong>${label}</strong>
    <label>点击数<input name="${key}_clicks" type="number" required min="0" step="1" max="1000000000" value="${w.clicks}"></label>
    <label>归因订单数<input name="${key}_orders" type="number" required min="0" step="1" max="1000000000" value="${w.attributed_orders}"></label></div>`).join("");
  const text=m.cvr_pp==null ? "有一周没有点击，转化率不可计算。":
    (m.click_change>0 && m.order_change===0 && m.cvr_pp<0 ?
      "转化率下降抵消了新增点击，两周的归因订单数持平。" :
      `两周归因订单相差 ${Math.abs(m.order_change)} 笔，转化率相差 ${Math.abs(m.cvr_pp)} 个百分点。`);
  return `<section class="section-head">
      <h2>周度对比</h2>${id(state.product.sku)}
      <span class="badge ${m.source==="workspace"?"good":"pending"}">${m.source==="example"?"示例数据":m.source==="empty"?"尚未录入":"已保存"}</span>
      <span class="meta">${icon("calendar")}${a.start} 至 ${b.end}</span>
    </section>
    <div class="metrics">
      ${metric("点击数","cursor",a.clicks,b.clicks,m.click_change,"%")}
      ${metric("归因订单数","bag",a.attributed_orders,b.attributed_orders,m.order_change," 笔")}
      ${metric("点击转化率","percent",pct(a.cvr),pct(b.cvr),m.cvr_pp," 个百分点")}
    </div>
    <div class="pair work-pair">
      <form data-submit="report" class="card work-form">
        ${heading("周数据","calendar")}
        <div class="fields">
          <label>前期起始日（周一）<input type="date" name="start" value="${a.start}" required></label>
          ${rows}
          <p class="help">连续两个完整自然周，须结束 7 天归因观察窗。保存会更新该商品的报表。</p>
        </div>
        <div class="actions">${action("保存并复算","analytics")}</div>
      </form>
      <article class="card output" id="output">
        ${heading("转化率复算","bulb")}
        <div class="fields">
          ${[a,b].map((w,i)=>`<div class="calc"><p>${i?"本期":"前期"} · ${w.start} 至 ${w.end}</p>
            <strong>${w.clicks?w.attributed_orders+" ÷ "+w.clicks+" = "+pct(w.cvr):"无点击 · 不可计算"}</strong></div>`).join("")}
          <p>${text}</p>
          <p class="help">按柏林当地点击周分组，点击后 7 天内的订单按最后一次广告点击归属并去重。仅凭汇总量无法确定原因。</p>
          <p class="tip">${icon("alert")}仅分析历史广告，数据不计入新方案。</p>
        </div>
      </article>
    </div>`;
}

function render() {
  const [title,lead]=titles[page];
  const link=document.querySelector('nav a[href="/'+page+'"]');
  link.setAttribute("aria-current","page");
  document.title=title+" · Cupdesk";
  document.querySelector("#current").textContent=link.textContent;
  const screens={content:contentPage,support:supportPage,ads:adsPage,analytics:analyticsPage};
  app.innerHTML=`<header class="hero"><div class="product">${icon("package")}${html(state.product.sku)}
    <span>${state.facts["FACT-VOL"].capacity_ml} mL ${html(state.product.name)}</span></div>
    <h1>${title}</h1><p>${lead}</p><div class="art" aria-hidden="true"></div>
    </header>${screens[page]()}`;
  if (user.role==="reviewer") {
    app.querySelectorAll('form:not([data-submit="review"])').forEach(form=>{
      form.querySelectorAll("button,input,textarea,select").forEach(el=>el.disabled=true);
    });
  }
}

async function load() {
  state=await api("state");
  render();
}

function showOutput() {
  const output=document.getElementById("output");
  if (!output) return;
  const bounds=output.getBoundingClientRect();
  if (bounds.top < 0 || bounds.top > window.innerHeight * .6)
    output.scrollIntoView({block:"start"});
}

app.addEventListener("keydown",event=>{
  if (event.key==="Enter" && event.target.name==="note") event.preventDefault();
});

app.addEventListener("submit",async event=>{
  if (page==="chat") return;
  event.preventDefault();
  if (busy) return;
  const form=event.target;
  const button=event.submitter;
  const data=Object.fromEntries(new FormData(form));
  const kind=form.dataset.submit;
  let path=kind;
  let body=data;
  let key;
  if (kind==="resolve") path="questions/"+form.dataset.id+"/resolve";
  if (["copies","questions","plans"].includes(kind)) {
    if (kind==="plans") body.daily_budget=Number(data.daily_budget);
    const fingerprint=kind+JSON.stringify(body);
    if (fingerprint!==requestBody) requestKey=crypto.randomUUID();
    requestBody=fingerprint;
    key=requestKey;
  }
  if (kind==="retry" || kind==="review") {
    path="plans/"+form.dataset.id+"/"+kind;
    if (kind==="review") {
      if (!button?.value) return;
      body.decision=button.value;
      if (body.decision==="rejected" && !data.note.trim()) {
        message("驳回时请填写审核意见。",true);
        form.elements.note.focus();
        return;
      }
    }
  }
  if (kind==="report") {
    const counts=prefix=>({clicks:Number(data[prefix+"_clicks"]),attributed_orders:Number(data[prefix+"_orders"])});
    body={start:data.start,previous:counts("previous"),current:counts("current")};
  }
  busy=true;
  const saved=button?.innerHTML;
  if (button) { button.disabled=true; button.textContent="处理中…"; }
  try {
    const row=await api(path,body,key);
    selected=row.plan_id||row.ticket_id||row.copy_id;
    await load();
    requestBody=null;
    const confirmations={copies:"候选稿已保存",questions:"咨询记录已保存",resolve:"已登记人工答复",
      report:"周数据已保存，指标已复算",plans:"方案判定已完成",retry:"审核通知已送达",review:"已保存审核结果"};
    const failed=row.delivery==="retry";
    message(failed ? "通知未送达，方案已保留，可稍后重试。" : confirmations[kind], failed);
    if (kind==="report") document.querySelector(".metrics").scrollIntoView({block:"center"});
    else showOutput();
  } catch(error) {
    message(error.message,true);
  } finally {
    busy=false;
    if (button) {button.disabled=false;button.innerHTML=saved;}
  }
});

app.addEventListener("click",async event=>{
  const button=event.target.closest("button");
  if (!button||busy) return;
  if (button.dataset.view) {
    selected=button.dataset.view;
    render();
    showOutput();
  }
  if (button.dataset.preset) {
    const input=app.querySelector('[name="question"]');
    input.value=questionPresets[button.dataset.preset];
    input.focus();
  }
  if (button.dataset.copy) {
    const row=current(page==="content"?state.copies:state.tickets,page==="content"?"copy_id":"ticket_id");
    const text=row.answer_de || row.title_de+"\n"+row.description_de;
    try { await navigator.clipboard.writeText(text); message("已复制到剪贴板"); }
    catch { message("无法访问剪贴板，请选择原文复制。",true); }
  }
  if (button.dataset.reload) location.reload();
});

app.addEventListener("input",event=>{
  const field=event.target;
  if (field.name==="copy_id") {
    document.getElementById("ad-copy").textContent=state.copies.find(x=>x.copy_id===field.value).description_de;
  }
  if (field.name==="daily_budget") {
    const limit=state.budget.daily_limit;
    const el=document.getElementById("budget-help");
    const excess=Number(field.value)-limit;
    el.textContent=excess>0 ? `已超出 €${excess}，提交后将被拦截。` : `每日上限 €${limit} · 德国通勤人群`;
    el.classList.toggle("warning-text",excess>0);
  }
});

async function boot() {
  user = await api("session");
  if (!user.local) {
    const {openTeam} = await import("./team.js");
    sku = openTeam({user,api,html,icon,message});
    if (user.role==="reviewer" && page==="chat") {
      location.replace("/ads");
      return;
    }
  }
  if (page==="chat") {
    document.querySelector('nav a[href="/chat"]').setAttribute("aria-current","page");
    document.querySelector("#current").textContent="运营助手";
    document.title="运营助手 · Cupdesk";
    const {startChat} = await import("./chat.js");
    await startChat({app,api,html,icon,stamp,message});
  } else {
    await load();
  }
}

if (location.protocol==="file:") {
  app.innerHTML='<article class="card empty"><h1>打开 Cupdesk</h1><p>运行项目根目录的 start.cmd，启动本地工作区。</p><a class="primary" href="content.html">查看离线预览</a></article>';
} else {
  boot().catch(error=>{
    app.innerHTML=`<article class="card empty"><h2>工作区加载失败</h2><p>${html(error.message)}</p>
        <button class="secondary" data-reload="true" type="button">重新加载</button></article>`;
  });
}
