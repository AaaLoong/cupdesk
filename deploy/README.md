# Cupdesk 单机运行手册

适用于一个运营团队、一个 Python 进程、多个德国站随行杯 SKU。管理员维护同一团队的账号和商品。团队共享工作记录与会话，互不信任的商户请使用分开的实例与数据目录。

## 入口与权限

### 公开演示与团队服务

项目展示站使用 `CUPDESK_DEMO=1`，需要设置 HTTPS 来源和已构建的 `CUPDESK_CONSOLE` 目录。无需创建管理员。启动时生成合成资料，按柏林日期更新供新访客使用的初始副本。浏览器通过临时 Cookie 继续操作，商品页和提问回执仅供同一浏览器内演示。闲置 1 小时、重启服务、访客主动重置或容量达到上限后会清理临时数据。请勿填写真实客户信息。演示模式限单进程，每个访客最多 3 个商品，总计最多保留 48 个临时工作区。

下文账号权限、数据持久化和备份说明适用于团队服务。切回团队版时移除演示开关，使用原数据目录和账号重新启动。演示副本不会写回团队库。

本版的 React 工作台在 `frontend/`。在构建机用 Node.js 24 和锁文件生成静态资源，部署时连同 Python 源码一起交付。浏览器只访问同源接口。公开活动页和顾客回执可匿名访问，后台业务与原始数据均要求团队登录。顾客回执的访问码留在链接片段，浏览器通过请求体取答复，不要把回执链接分享给无关人员。

| 功能 | 运营 | 审核员 | 管理员 |
| --- | --- | --- | --- |
| 查阅团队商品、记录和已审核方案 | 是 | 是 | 是 |
| 发布内部任务、生成文案、登记客服答复、录入周报 | 是 | 否 | 是 |
| 提交方案、重试通知 | 是 | 否 | 是 |
| 审核、驳回 | 否 | 是 | 是 |
| 添加商品、管理成员、查询审计 | 否 | 否 | 是 |

管理员可以提交并审核方案。若业务要求双人复核，请分配运营和审核员账号，并限制管理员的日常使用。系统不会自动向渠道投放广告或向顾客发送答复。审批通过后导出的是方案和素材快照。

- 生产入口只提供浏览器工作台。A2A 交接在进程内运行，不公开 JSON-RPC 和 Agent Card。MCP 在进程内通过只读商品工具提供依据。
- 账号密码由 Argon2id 验证。会话使用 Secure、HttpOnly、SameSite=Strict 的主机 Cookie，8 小时后过期。停用成员或修改密码会撤销其会话。审计保存最近 5 万条操作的操作者、路径、SKU、状态码、时间和请求号，不存原始请求体。
- POST 使用 application/json，Origin 必须和 CUPDESK_ORIGIN 完全一致。请求最大 64 KiB。单实例每分钟最多 300 次 POST，5 分钟内同一账号 6 次失败或累计 60 次失败后暂时限制登录。
- 商品注册后 SKU、容量和预算上限固定。只支持已核实杯身可机洗且杯盖须手洗的商品。最多 32 项，含 CUP-450。新商品不会继承示例周报。页面右上角可切换当前 SKU。
- 业务请求用 X-Cupdesk-SKU 指定商品，不传则使用 CUP-450。下载链接使用 sku 查询参数。对话、文案、客服提问和方案提交支持 UUID 格式的 Idempotency-Key。重试须复用同一标识。拒绝审批时须填写原因。

## 初次安装

以 Debian 或 Ubuntu、Python 3.12、systemd、Nginx 为例。下列命令由有部署权限的用户在仓库根目录运行。首次安装前确认目标路径空闲。示例中的域名和证书需要替换。生产数据目录和代码目录必须分开。已有服务升级前先备份全部 SQLite 文件，并在隔离目录恢复验证。新表在控制库上增量创建，不清空原商品和订单。

```sh
sudo useradd --system --home-dir /var/lib/cupdesk --shell /usr/sbin/nologin cupdesk
sudo install -d -m 0755 /opt/cupdesk/releases
sudo install -d -m 0750 -g cupdesk /etc/cupdesk
sudo install -d -m 0700 /etc/cupdesk/tls
sudo install -d -m 0700 -o cupdesk -g cupdesk /var/lib/cupdesk /var/backups/cupdesk
release=/opt/cupdesk/releases/$(git rev-parse --short=12 HEAD)
sudo mkdir "$release"
npm --prefix frontend ci --ignore-scripts --no-audit --no-fund
npm --prefix frontend run build
git archive HEAD cupdesk web tests examples contracts requirements.txt requirements.lock deploy | sudo tar -x -C "$release"
sudo install -d -m 0755 "$release/frontend"
sudo cp -R frontend/dist "$release/frontend/"
sudo cp frontend/LICENSE.shadcn-admin frontend/NOTICE.md "$release/frontend/"
sudo python3.12 -m venv /opt/cupdesk/venv
sudo /opt/cupdesk/venv/bin/python -m pip install --only-binary=:all: --require-hashes -r "$release/requirements.lock"
sudo /opt/cupdesk/venv/bin/python -m pip check
sudo ln -s "$release" /opt/cupdesk/current
sudo install -m 0640 -g cupdesk deploy/service.env.example /etc/cupdesk/service.env
sudoedit /etc/cupdesk/service.env
cd /opt/cupdesk/current
sudo -u cupdesk /opt/cupdesk/venv/bin/python -B -m cupdesk.admin --data /var/lib/cupdesk create admin
```

设置 CUPDESK_ORIGIN 为浏览器实际访问的 HTTPS 来源，例如 `https://shop.example.com`，不含路径或结尾斜杠。初始密码由交互式提示输入，至少 14 位。首次登录后可从右上角修改。忘记密码时在同一路径使用 `reset admin` 代替 `create admin`。不提供网上自助注册或固定初始密码。

需要迁移本机数据时，在首次写入业务数据前停止旧实例，对原 JSON 制作备份。将副本放到运行账号可读的非公开目录，再执行以下命令。目标业务库包含记录时会拒绝导入。

```sh
sudo -u cupdesk /opt/cupdesk/venv/bin/python -B -m cupdesk.admin --data /var/lib/cupdesk import-json /path/to/workspace.json
```

## 接入 HTTPS

1. 安装与域名匹配的证书和私钥。私钥仅允许 Nginx 主进程读取。使用 Cloudflare Origin CA 时应保持代理开启并使用严格回源校验，普通浏览器直连不会信任该证书。其他场景使用受信任的公共证书。安排到期监测。
2. 复制 nginx.conf.example 并替换其中的域名。如果共享 443，使用已配置的内部 TLS 回源监听地址。应用保持在 127.0.0.1:8790，不需要对外开放。禁用 CDN 对工作台及 API 的缓存，入口负责将 HTTP 跳转至 HTTPS。
3. 启动应用并验证就绪状态，然后接入站点。在切换 DNS 前保存原记录及反向代理配置。

```sh
cd /opt/cupdesk/current
sudo install -m 0644 deploy/cupdesk.service deploy/cupdesk-backup.service deploy/cupdesk-backup.timer /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now cupdesk.service
curl -fsS --retry 10 --retry-connrefused -H 'Host: shop.example.com' http://127.0.0.1:8790/readyz
sudo install -m 0644 deploy/nginx.conf.example /etc/nginx/conf.d/cupdesk.conf
sudoedit /etc/nginx/conf.d/cupdesk.conf
sudo nginx -t && sudo systemctl reload nginx
sudo systemctl enable --now cupdesk-backup.timer
sudo systemctl start cupdesk-backup.service
```

## 验收与运维

| 检查项 | 预期 |
| --- | --- |
| GET /healthz | 进程可响应，200 |
| GET /readyz | 存在启用的管理员且各业务库通过检查，200。不可用时 503 |
| 未登录访问工作台 | 303 到 /login，未登录访问业务 API 返回 401 |
| 已登录提交超限日预算 | 保留 blocked 记录，不发送待审消息 |
| 权限不足 | 403，后端拒绝操作 |
| 退出后再发旧 Cookie | 401 |

通过 `journalctl -u cupdesk` 查看运行错误，使用 `systemctl list-timers cupdesk-backup.timer` 核对计划。自动备份每天 UTC 03:25 附近运行，保留 14 份通过验证的快照。每份目录包括控制库、各 SKU 数据库和 SHA-256 清单。单个数据库内部一致，跨库不保证同一瞬间。配置和私钥不在快照内。备份与在线数据库均含敏感业务数据，应加密保管并另做异机副本。

```sh
cd /opt/cupdesk/current
sudo -u cupdesk /opt/cupdesk/venv/bin/python -B -m cupdesk.maintenance backup --data /var/lib/cupdesk --output /var/backups/cupdesk --keep 14
sudo -u cupdesk /opt/cupdesk/venv/bin/python -B -m cupdesk.maintenance restore --source /var/backups/cupdesk/实际快照目录 --data /var/lib/cupdesk/rehearsal
```

演练目标使用独立空目录。恢复过程核对清单、文件哈希和 SQLite 完整性，并清空恢复库中的登录会话。正式恢复需要先停止写入、保存现场、恢复到新目录，再切换数据目录或替换已停止服务的工作区，保留原目录供回滚。若更改数据路径，同时更新 systemd 的写入白名单和备份命令。

升级时先备份数据，在新的发布目录跑完测试，再以同文件系统的临时符号链接配合 `mv -Tf` 原子切换 current 并重启服务。依赖变化时另建虚拟环境并保留旧环境。若未就绪，回切原链接与依赖版本。变更数据库格式前应单独验证向后兼容性。当前部署面向单机小团队，未提供多机故障切换。

## 可选服务

不开启外部服务即可使用本地意图识别、事实核对和内部审核。启用 OpenAI 必须在服务环境内设置 OPENAI_API_KEY 和对应的 CUPDESK_MODEL、CUPDESK_ROUTER_MODEL 或 CUPDESK_EMBEDDING_MODEL。消息、文稿或检索文本会按所选功能发送给供应商，费用及数据处理范围见根目录说明。

RabbitMQ 同时配置 CUPDESK_AMQP_URL、CUPDESK_REVIEW_QUEUE。持久队列由服务声明，成功发布以 broker 确认为准。应用每 30 秒检查到期任务，失败时退避重试。由于可能重复投递，下游必须按 event_id 去重。上线前用独立测试环境确认消费者和队列权限。各 SKU 的数据库是业务状态依据。

## 回归测试

在仓库根目录激活测试虚拟环境后执行。可选的 CUPDESK_TEST_AMQP_URL 仅指向隔离的测试代理。浏览器测试自行生成临时证书、账号和数据库，使用回环地址，不读取生产凭据。

```sh
python -m unittest discover -s tests -v
python -m pip install playwright==1.66.1
python -m playwright install chromium
PYTHONPATH=. python tests/browser_smoke.py
npm --prefix frontend ci --ignore-scripts
npm --prefix frontend run build
PYTHONPATH=. python tests/business_browser.py
```

更多资料见 [OWASP 会话安全指南](https://cheatsheetseries.owasp.org/cheatsheets/Session_Management_Cheat_Sheet.html)、[Cloudflare Origin CA](https://developers.cloudflare.com/ssl/origin-configuration/origin-ca/) 和 [Nginx HTTPS 上游与代理配置](https://nginx.org/en/docs/http/ngx_http_proxy_module.html)。
