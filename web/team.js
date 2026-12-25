const roleNames = {admin:"管理员",operator:"运营",reviewer:"审核员"};
const actions = {
  "/api/login":"登录", "/api/logout":"退出", "/api/password":"修改密码",
  "/api/users":"添加成员", "/api/products":"添加商品", "/api/report":"更新周报",
  "/api/chat":"发送任务", "/api/plans":"提交方案", "/api/questions":"新咨询",
  "/api/copies":"校对文案", "access-denied":"权限拦截"
};

export function openTeam({user,api,html,icon,message}) {
  const admin = user.role==="admin";
  const products = user.products;
  const current = products.find(p=>p.sku===sessionStorage.getItem("cupdesk.sku")) || products[0];
  const context = document.querySelector(".context");
  const local = document.querySelector(".local");
  local.innerHTML = icon("monitor")+"团队工作区";
  const options = products.map(p=>`<option value="${html(p.sku)}" ${p.sku===current.sku?"selected":""}>${html(p.sku)} · ${html(p.name)}</option>`).join("");
  context.innerHTML = `<select aria-label="切换商品">${options}</select>
    <button class="profile" aria-haspopup="dialog">${icon("user")}${html(user.username)}${icon("down")}</button>`;
  function switchTo(key) {
    sessionStorage.setItem("cupdesk.sku",key);
    location.assign(location.pathname);
  }
  context.querySelector("select").onchange = e=>switchTo(e.target.value);
  if (user.role==="reviewer") document.querySelector('nav a[href="/chat"]').remove();

  const dialog = document.createElement("dialog");
  dialog.className = "team";
  dialog.setAttribute("aria-labelledby","team-title");
  dialog.innerHTML = `<div class="team-head"><div>
    <h2 id="team-title">${html(user.username)} <small>${roleNames[user.role]}</small></h2>
    <p>团队成员共享商品资料、会话和业务记录。</p></div>
    <button aria-label="关闭" data-close>${icon("cross")}</button></div>
    <div class="team-tabs">
      <button data-tab="account">我的账号</button>
      ${admin?'<button data-tab="products">商品</button><button data-tab="users">成员</button><button data-tab="audit">操作记录</button>':""}
    </div><p class="team-status" role="status" hidden></p><section></section>`;
  document.body.append(dialog);
  const pane = dialog.querySelector("section");
  const feedback = dialog.querySelector(".team-status");
  let active, loading = false;
  function warn(text) {
    feedback.hidden = false;
    feedback.textContent = text;
  }
  function password(label,name="password") {
    return `<label>${label}<input name="${name}" type="password" minlength="14" maxlength="128" autocomplete="new-password" required></label>`;
  }
  async function show(tab) {
    active = tab;
    feedback.hidden = true;
    dialog.querySelectorAll("[data-tab]").forEach(el=>el.setAttribute("aria-pressed",el.dataset.tab===tab));
    pane.innerHTML = "<p>正在读取…</p>";
    try {
      if (tab==="account") {
        pane.innerHTML = `<form data-action="password">
          <label>当前密码<input type="password" name="password" autocomplete="current-password" maxlength="128" required></label>
          ${password("新密码（至少 14 位）","new_password")}
          <p>修改后，所有设备都需要重新登录。</p>
          <div class="team-actions"><button class="primary">修改密码</button>
          <button type="button" class="secondary" data-logout>退出登录</button></div>
          </form>`;
      } else if (tab==="products") {
        pane.innerHTML = `<form data-action="products">
          <label>SKU<input name="sku" required minlength="3" maxlength="32" pattern="[A-Z0-9][A-Z0-9_\\-]{2,31}" placeholder="CUP-600"></label>
          <label>商品名称<input name="name" required maxlength="54" placeholder="通勤随行杯"></label>
          <label>容量（mL）<input name="capacity_ml" type="number" min="1" max="20000" required></label>
          <label>每日预算上限（EUR）<input name="daily_limit" type="number" min="1" max="99999" required></label>
          <label class="verify"><input name="confirm_care" type="checkbox" required>已核实该款杯身可机洗、杯盖须手洗。</label>
          <p>仅适用于上述清洗要求的德国站随行杯。证据和预算限额创建后锁定，不同规格请使用新 SKU。</p>
          <button class="primary">添加并切换商品</button>
        </form>`;
      } else if (tab==="users") {
        const {items} = await api("users");
        if (tab!==active) return;
        pane.innerHTML = `<form data-action="users">
          <label>新账号<input name="username" minlength="3" maxlength="40" required autocomplete="off" placeholder="英文、数字、点、下划线或短横线"></label>
          ${password("初始密码（至少 14 位）")}
          <label>角色<select name="role"><option value="operator">运营 · 编辑和提交</option><option value="reviewer">审核员 · 审核方案</option><option value="admin">管理员 · 全部权限</option></select></label>
          <button class="primary">添加成员</button></form>
          <div class="team-list">${items.map(i=>`<div><strong>${html(i.username)}</strong><span>${roleNames[i.role]}</span>
            ${i.username===user.username?"当前账号":`<button data-member="${html(i.username)}" data-enable="${i.enabled?0:1}">${i.enabled?"停用":"启用"}</button>`}</div>`).join("")}</div>`;
      } else if (tab==="audit") {
        const {items} = await api("audit");
        if (tab!==active) return;
        pane.innerHTML = `<p>最近 100 条操作 · 浏览器当地时间</p>
          <div class="team-list">${items.map(i=>`<div><span><strong>${html(i.actor)}</strong> · ${html(i.sku)}<br>
            ${html(actions[i.path] || i.path)}</span>
            <time>${new Date(i.event_time*1000).toLocaleString("zh-CN")}</time>
            <code>${i.status}</code></div>`).join("")}</div>`;
      }
    } catch (e) { warn(e.message); }
  }
  context.querySelector("button").onclick = ()=>{
    dialog.showModal();
    show("account");
  };
  dialog.addEventListener("click",async e=>{
    const b=e.target.closest("button");
    if (!b || loading) return;
    if (b.hasAttribute("data-close")) return dialog.close();
    if (b.dataset.tab) return show(b.dataset.tab);
    if (b.type==="submit") return;
  });
  dialog.querySelectorAll(".team-tabs button,.team-head button").forEach(b=>b.type="button");
  pane.addEventListener("click",async e=>{
    const b=e.target.closest("button");
    if (!b || loading) return;
    if (b.dataset.member) e.preventDefault();
    try {
      if (b.hasAttribute("data-logout")) {
        loading=true;
        await api("logout",{});
        sessionStorage.removeItem("cupdesk.sku");
        location.replace("/login");
      } else if (b.dataset.member) {
        loading=true;
        await api("users/"+encodeURIComponent(b.dataset.member)+"/status",{enabled:b.dataset.enable==="1"});
        await show("users");
      }
    } catch (e) { warn(e.message); }
    finally { loading=false; }
  });
  pane.addEventListener("submit",async e=>{
    e.preventDefault();
    if (loading) return;
    loading=true;
    const form=e.target;
    const action=form.dataset.action;
    const data=Object.fromEntries(new FormData(form));
    if (action==="products") {
      data.capacity_ml=Number(data.capacity_ml);
      data.daily_limit=Number(data.daily_limit);
      data.confirm_care=!!data.confirm_care;
    }
    try {
      const result=await api(action,data);
      form.reset();
      if (action==="products") switchTo(result.sku);
      else if (action==="password") location.replace("/login");
      else { await show("users"); message("已添加成员"); }
    } catch (error) { warn(error.message); }
    finally { loading=false; }
  });
  return current.sku;
}
