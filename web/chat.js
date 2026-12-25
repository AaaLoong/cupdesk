const examples = [
  ["content", "德语文案与预算审核", "生成一版精简的德语清洗文案，用它提交日预算 35 欧元的广告方案。"],
  ["support", "顾客咨询", "帮我回复顾客：杯身和杯盖可以一起放进洗碗机吗？"],
  ["analytics", "周报复盘", "比较两周的点击量、归因订单和转化率，解释变化。"],
  ["spark", "多任务协作", "写一版德语文案，回复顾客能否保温 12 小时，提交 35 欧元的投放方案，再复盘两周转化。"],
];

const agents = {
  content: "内容创作", support: "客户服务", ads: "广告投放", analytics: "数据分析"
};
const statuses = {
  draft: ["答复草稿","accent"], candidate: ["候选稿","accent"],
  needs_human_review: ["待人工核实","pending"], pending_review: ["待审核","pending"],
  blocked: ["超限拦截","danger"], clarify: ["待补充","pending"],
  error: ["未完成","danger"], skipped: ["未提交","flat"],
  report: ["周度对比","good"], info: ["查询结果","flat"]
};

export async function startChat({app, api, html, icon, stamp, message}) {
  const config = await api("chat");
  const query = new URLSearchParams(location.search);
  let session = null;
  let sending = false;
  let lastRequest;
  app.classList.add("chat-workspace");
  app.innerHTML = `
    <div id="chat-head"></div>
    <div class="turns" aria-live="polite" aria-relevant="additions"></div>
    <div class="compose-wrap">
      <form class="composer">
        <textarea name="message" aria-label="运营任务" rows="2" maxlength="600" required
          placeholder="试试写一版德语文案，再用它提交 35 欧元的广告方案"></textarea>
        <div class="composer-footer">
          <span class="router-mode">${icon("layers")}${config.router_model?"OpenAI 意图识别":"本地意图识别"}</span>
          <span class="key-hint">Enter 发送 · Shift + Enter 换行</span>
          <button type="submit" class="primary" disabled>发送
            <svg viewBox="0 0 24 24" class="icon" aria-hidden="true"><path d="m3 11 18-8-8 18-2-8-8-2Zm8 2L21 3"/></svg>
          </button>
        </div>
        <div class="send-error" role="alert" hidden></div>
      </form>
      ${config.router_model||config.model||config.embedding?`<p class="model-note">${config.router_model?"已启用模型分类，消息将发送至 OpenAI。":""}${config.model?"文案校对将使用 OpenAI。":""}${config.embedding?"语义补查时会将咨询问题和必要的商品资料发送至 OpenAI。":""}</p>`:""}
    </div>
    <section id="starters">
      <div class="section-head">
        <h2>常用任务</h2>
        <span class="meta">点击填入，发送前可编辑</span>
      </div>
      <div class="examples">
        ${examples.map(([name,title,prompt],index)=>`
          <button type="button" data-example="${index}" class="card prompt-card ${name}">
            <span class="tile">${icon(name)}</span>
            <span class="prompt-text"><strong>${title}</strong><span>${html(prompt)}</span></span>
            <span class="insert">${icon("arrow")}</span>
          </button>`).join("")}
      </div>
      <div class="recent"></div>
    </section>
    <dialog id="sessions" aria-labelledby="sessions-title">
      <div class="session-header">
        <h2 id="sessions-title">历史对话</h2>
        <button type="button" data-dismiss aria-label="关闭历史对话">${icon("cross")}</button>
      </div>
      <div class="threads"></div>
    </dialog>`;

  const head=app.querySelector("#chat-head");
  const starters=app.querySelector("#starters");
  const turns=app.querySelector(".turns");
  const form=app.querySelector("form");
  const input=form.elements.message;
  const button=form.querySelector("button");
  const error=form.querySelector(".send-error");
  const dialog=app.querySelector("dialog");

  function threadList(rows) {
    return rows.map(row=>`<a class="thread-link" href="/chat?thread=${encodeURIComponent(row.id)}">
      ${icon("chat")}<span>${html(row.title)}</span><small>${row.count} 轮</small>
      <time>${stamp(row.updated_at)}</time>${icon("right")}</a>`).join("");
  }
  function refreshHeader() {
    app.classList.toggle("in-chat",Boolean(session));
    starters.hidden=Boolean(session);
    if (!session) {
      head.innerHTML=`<header class="hero welcome">
        <div class="product">${icon("package")}${html(config.product.sku)} <span>${config.capacity_ml} mL ${html(config.product.name)}</span></div>
        <h1>德国站运营助手</h1>
        <p>描述工作目标，助手将分配任务并汇总处理结果。</p>
        <div class="art" aria-hidden="true"></div>
      </header>`;
      app.querySelector(".recent").innerHTML=config.threads.length?`
        <div class="section-head"><h2>最近对话</h2>
          <button type="button" class="see-all" data-history>全部对话 ${icon("right")}</button>
        </div>
        <div class="card">${threadList(config.threads.slice(0,3))}</div>`:"";
    } else {
      head.innerHTML=`<header class="thread-bar">
        <div class="thread-title"><span class="tile">${icon("spark")}</span>
        <div><h1>${html(session.title)}</h1><p>${html(config.product.sku)} · 德国市场</p></div>
        </div>
        <button type="button" class="secondary" data-history>${icon("clock")}历史对话</button>
        <a class="primary" href="/chat?new=1">${icon("chat")}新对话</a>
      </header>`;
      input.placeholder="继续提问，或补充素材和预算…";
    }
  }

  function resultCard(row) {
    const [label,style]=statuses[row.status];
    const url="/"+row.agent+(row.ref?"?record="+encodeURIComponent(row.ref):"");
    return `<article class="agent-result ${row.agent}">
      <header>${icon(row.agent)}<strong>${agents[row.agent]}</strong><span class="badge ${style}">${label}</span></header>
      <p>${html(row.text)}</p>
      <footer>
        ${row.ref?`<code>${html(row.ref)}</code>`:""}
        ${row.retrieval==="vector"?'<span class="help">语义匹配</span>':""}
        ${(row.facts||[]).map(f=>`<code>${html(f)}</code>`).join("")}
        <a href="${url}">${row.ref?"查看记录":"进入"+agents[row.agent]}${icon("arrow")}</a>
      </footer>
    </article>`;
  }

  function addTurn(turn) {
    const article=document.createElement("section");
    article.className="exchange";
    article.innerHTML=`<p class="user-text">${html(turn.message)}</p>
      <div class="reply-label"><span class="tile">${icon("spark")}</span><strong>运营助手</strong>
      <span>${turn.source==="local_fallback"?"模型不可用，已切换本地识别":turn.source==="openai"?"OpenAI 识别":"本地识别"}</span>
      <time>${stamp(turn.created_at)}</time></div>
      <p class="reply-summary">${html(turn.summary)}</p>
      <div class="agent-results">${turn.results.map(resultCard).join("")}</div>`;
    turns.appendChild(article);
  }

  function resize() {
    input.style.height="auto";
    input.style.height=Math.min(input.scrollHeight,144)+"px";
    button.disabled=sending||!input.value.trim();
  }

  app.addEventListener("click",async e=>{
    const target=e.target.closest("button");
    if (!target || sending) return;
    if (target.hasAttribute("data-example")) {
      input.value=examples[Number(target.dataset.example)][2];
      resize();
      input.focus();
    }
    if (target.hasAttribute("data-dismiss")) dialog.close();
    if (target.hasAttribute("data-history")) {
      try {
        const list=await api("chat");
        dialog.querySelector(".threads").innerHTML=threadList(list.threads)||"<p>暂无对话记录</p>";
        dialog.showModal();
      } catch (failure) {
        message(failure.message,true);
      }
    }
  });
  input.addEventListener("input",resize);
  input.addEventListener("keydown",e=>{
    if (e.key==="Enter" && !e.shiftKey && !e.isComposing && e.keyCode!==229) {
      e.preventDefault();
      if (!button.disabled) form.requestSubmit();
    }
  });
  form.addEventListener("submit",async e=>{
    e.preventDefault();
    const text=input.value.trim();
    if (!text||sending) return;
    if (lastRequest?.text!==text) lastRequest={text,key:crypto.randomUUID()};
    error.hidden=true;
    sending=true;
    button.disabled=true;
    input.readOnly=true;
    const label=button.innerHTML;
    button.textContent="处理中…";
    try {
      const response=await api("chat",{message:text,conversation_id:session?.id||null}, lastRequest.key);
      lastRequest=null;
      if (!session) {
        session={id:response.conversation_id,title:text.slice(0,42)};
        history.replaceState(null,"","/chat?thread="+encodeURIComponent(session.id));
        refreshHeader();
      }
      addTurn(response.turn);
      input.value="";
      turns.lastElementChild.scrollIntoView({block:"start"});
      input.focus({preventScroll:true});
    } catch (failure) {
      error.textContent=failure.message;
      error.hidden=false;
    } finally {
      sending=false;
      input.readOnly=false;
      button.innerHTML=label;
      resize();
    }
  });

  if (query.has("thread")) {
    const id=query.get("thread");
    if (config.threads.some(t=>t.id===id)) {
      session=await api("chat/"+encodeURIComponent(id));
      session.turns.forEach(addTurn);
    } else message("未找到这段对话，已返回首页。",true);
  }
  refreshHeader();
  resize();
  if (session) turns.lastElementChild?.scrollIntoView({block:"start"});
}
