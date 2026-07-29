# 评链通

评链通是面向淘宝/天猫、拼多多、京东、抖店多店铺商家的评价、售后风险与商品问题运营中台。

在新电脑恢复项目、同步 GitHub 进度和继续开发，请先阅读 [`NEW_COMPUTER_SYNC.md`](NEW_COMPUTER_SYNC.md)。

平台负责交易，评链通通过官方授权、ERP报表或CSV汇集平台原生评价和售后数据，完成风险识别、任务分派、人工回复、AI归因和主管复盘。系统不依赖站外邀评或好评返现，也不承诺绕过平台规则读取或写入数据。

## 1. 产品边界

当前国内版主线：

```text
平台评价 / 售后退款 / ERP报表
→ CSV导入或官方API同步
→ 规则或DeepSeek识别问题与风险
→ 生成P1/P2任务、负责人和SLA
→ 生成评价回复建议
→ 客服人工确认并记录处理结果
→ 商品问题、店铺风险、趋势和主管报表
```

保留但默认不作为国内平台主线的能力：订单后反馈页、授权买家秀和复购权益接口。这些能力只适用于独立站、小程序、自有私域或企业已经取得合规触达授权的场景。

暂不提供：完整商城、支付、库存、财务、ERP替代、刷评、代写评价、现金买好评、未经授权的数据抓取，以及无人监管的AI自动客服。

## 2. 当前完成情况

### 已经可以使用

- 淘宝、拼多多、京东、抖店原生评价统一池和售后退款池。
- 中英文CSV表头映射、字段校验、幂等导入、错误明细和批次回滚。
- 评分、情绪、问题分类、高风险词及P1/P2识别。
- 风险规则配置，修改规则后可重新分析历史数据。
- 风险任务、负责人、SLA、处理结果和处理历史。
- 评价回复建议及人工确认留痕，不虚构已经自动写回平台。
- DeepSeek分析和明确标识的本地规则兜底。
- 商品/店铺风险排行、问题聚类、近30天趋势和主管结论。
- 三级账号分发、首次登录强制改密、账号停用和数据范围隔离。
- 员工在授权平台范围内新增负责店铺，技术经理查看全局店铺。
- 四平台应用配置、店铺OAuth授权、Token加密、刷新和到期提醒。
- 最近同步任务、授权回调、失败原因和操作审计。
- Docker、Caddy自动HTTPS、健康检查、在线备份和日志轮转。

### 仍需外部资源

- 四个平台的开发者账号、App Key、App Secret和审核通过的接口权限。
- 真实店铺主账号或具备授权权限的子账号配合OAuth授权。
- 订单、评价、售后、退款、商品等读取权限；写回需要额外写权限。
- 公司ERP、OMS、BI或数据仓库接口及字段说明。
- 云服务器、域名、HTTPS和中国大陆服务器所需的ICP备案。
- 真实短信/平台消息触达及真实优惠券、会员或CRM接口。

没有这些资源时，CSV导入、风险识别、任务处理、AI分析、报表、账号分发和授权管理仍可完整演示和内部试用，但不能宣称已经完成平台实时同步。

## 3. 角色与权限

| 角色 | 查看范围 | 管理能力 |
|---|---|---|
| 技术经理 | 全局数据、账号和店铺 | AI、规则、账号分发、平台应用、授权、审计 |
| 运营主管 | 自己及直属团队范围 | 数据接入、分析、回复、任务、下属账号和店铺 |
| 运营专员 | 分配的平台和店铺 | 数据接入、评价回复、任务处理和新增负责店铺 |
| 售后客服 | 分配的平台和店铺 | 评价回复、售后及风险任务处理 |
| 只读领导 | 分配范围内的总览、评价、售后和报表 | 无写入权限 |

账号分发链路：

```text
技术经理创建运营主管或员工账号
→ 可视化选择姓名、角色、平台和店铺
→ 主管继续分发直属专员/客服/只读账号
→ 下载一次性临时账号清单
→ 员工首次登录强制修改密码
→ 员工在授权平台范围内新增自己的店铺
→ 技术经理自动看到全局结果
```

## 4. 本地启动

环境要求：Python 3.10+、Node.js仅用于JavaScript语法检查。

```powershell
cd E:\电商\reputation-mvp
Copy-Item .env.example .env
python integration_server.py
```

打开：`http://127.0.0.1:4174/pingliantong/`

系统只保留一个页面入口。访问根地址或旧静态页面地址时，会自动跳转到 `/pingliantong/` 下的对应地址；API地址仍保持 `/api/...`，便于开放平台回调和现有集成继续使用。

健康检查：`http://127.0.0.1:4174/api/voc/health`

本地交接演示账号：

| 角色 | 账号 | 初始密码 |
|---|---|---|
| 技术经理 | `admin` | `admin123` |
| 运营主管 | `ops` | `ops123` |
| 运营专员 | `operator` | `operator123` |
| 售后客服 | `service` | `service123` |
| 只读领导 | `viewer` | `viewer123` |

生产模式只创建一个强制改密的技术经理账号，不创建上述演示账号。交接后应立即修改默认密码。

## 5. 日常操作

1. 技术经理在“账号与分发”创建主管和员工账号。
2. 运营在“数据接入”导入平台评价和售后退款CSV。
3. 系统完成校验、去重、风险分类并生成P1/P2任务。
4. 客服在“评价与回复”生成建议，人工确认平台最终回复。
5. 负责人在“风险任务”推进状态并填写处理结果。
6. 主管在“VOC洞察”和“运营报表”查看商品、店铺和问题趋势。
7. 技术经理在“店铺与授权”处理应用配置、授权到期和同步异常。

样例文件：

- `samples/platform_reviews_sample.csv`
- `samples/after_sales_sample.csv`

管理端也可以直接载入样例。正式导入前应使用脱敏数据，不要在测试群或代码仓库分发买家隐私。

## 6. 平台应用与店铺授权

App Key/App Secret由软件所有方或公司针对每个平台申请一次，不是每家店铺单独申请。每家店铺通过官方OAuth页面登录并授权后，获得独立Token。

推荐流程：

```text
技术经理配置平台App Key/App Secret和公网回调地址
→ 店铺负责人点击“新增授权”
→ 弹出平台官方登录/授权页面
→ 店铺主账号或授权子账号确认
→ 平台回调评链通
→ 系统自动用code换Token
→ 自动识别账号并创建或更新店铺
→ Token加密保存并定时刷新
→ 到期、权限不足或刷新失败时提醒负责人
```

第一阶段建议只申请读取权限：店铺、商品、订单、评价、售后/退款和授权信息。客服回复、评价回复、售后处理和营销触达等写权限应在只读链路稳定后单独评估。

平台环境变量：

| 平台 | 应用标识 | 应用密钥 | 兼容的手工Token变量 |
|---|---|---|---|
| 淘宝/天猫 | `TAOBAO_APP_KEY` | `TAOBAO_APP_SECRET` | `TAOBAO_SESSION` |
| 拼多多 | `PDD_CLIENT_ID` | `PDD_CLIENT_SECRET` | `PDD_ACCESS_TOKEN` |
| 抖店 | `DOUDIAN_APP_KEY` | `DOUDIAN_APP_SECRET` | `DOUDIAN_ACCESS_TOKEN` |
| 京东 | `JD_APP_KEY` | `JD_APP_SECRET` | `JD_ACCESS_TOKEN` |

正式OAuth回调由 `PUBLIC_BASE_URL` 生成，例如：

```text
https://review.example.com/api/integrations/pdd/callback
```

店铺Token使用 `FEEDBACK_TOKEN_SECRET` 派生密钥加密。投入使用后不要随意更换该值，否则历史Token无法解密。

## 7. AI配置

技术经理可在“VOC洞察”配置，也可以直接编辑 `.env`：

```text
DEEPSEEK_API_KEY=你的Key
DEEPSEEK_MODEL=deepseek-chat
DEEPSEEK_ENDPOINT=https://api.deepseek.com/chat/completions
DEEPSEEK_TEMPERATURE=0.2
DEEPSEEK_MAX_TOKENS=900
```

密钥只保存在服务端，不通过接口回显。没有Key或模型请求失败时，系统继续使用可解释规则并返回：

```json
{"provider":"rules-fallback","model":"local-rules","fallback":true}
```

高风险内容始终要求人工确认。公司还需确认评价和售后文本是否允许发送给外部模型；不允许时应提供内网模型地址或本地部署资源。

## 8. 主要API

### 登录与账号

- `POST /api/auth/login`
- `POST /api/auth/logout`
- `GET /api/auth/me`
- `POST /api/auth/change-password`
- `POST /api/voc/users`
- `POST /api/voc/users/{id}`
- `POST /api/voc/users/bulk`
- `POST /api/voc/users/{id}/reset-password`
- `POST /api/voc/users/{id}/delete`

账号重置由服务端生成一次性临时密码，立即注销该账号现有会话，并要求下次登录修改。删除采用安全删除：账号不再显示且不能登录，但保留历史任务、处理记录和审计链路；存在下级账号时必须先转移或删除下级。

### 评价、售后与风险

- `GET /api/voc/snapshot`
- `POST /api/voc/import/reviews`
- `POST /api/voc/import/after-sales`
- `POST /api/voc/import-batches/{id}/rollback`
- `POST /api/voc/reviews/{id}/suggest`
- `POST /api/voc/reviews/{id}/reply`
- `POST /api/voc/cases/{id}`
- `POST /api/voc/rules`
- `POST /api/voc/rules/{id}`
- `GET /api/voc/export.csv`

### AI

- `GET /api/voc/ai/status`
- `POST /api/voc/ai/config`
- `POST /api/voc/ai/analyze`

### 店铺、授权与同步

- `GET /api/shops`
- `POST /api/shops`
- `POST /api/shops/bulk`
- `POST /api/shops/{id}`
- `GET /api/shops/authorizations`
- `GET /api/integrations/status`
- `POST /api/integrations/{platform}/config`
- `POST /api/integrations/{platform}/auth-url`
- `POST /api/integrations/{platform}/account-auth-url`
- `GET /api/integrations/{platform}/callback`
- `POST /api/integrations/{platform}/refresh-token`
- `POST /api/integrations/{platform}/manual-token`
- `GET /api/sync/jobs`

### 运行状态

- `GET /api/voc/health`

## 9. 测试与验收

```powershell
python -m py_compile integration_server.py pilot_api.py voc_api.py ai_service.py
node --check app.js
python -m unittest discover -s tests -v
```

技术经理交付、演示验收、模拟平台联调、角色权限、部署恢复、正式联调前置条件和抖店只读联调验收标准见 `DELIVERY.md`。

没有平台Key时，可由技术经理在“店铺与授权”点击“一键生成演示数据”或平台卡片中的“模拟联调”。模拟数据会明确标识，不访问真实平台，也不会计入真实同步成功。

当前26项自动化测试覆盖：

- 中文表头、数据权限、导入幂等和回滚。
- AI兜底、自定义风险规则和回复记录。
- 账号层级、批量分发、首次改密和越权拦截。
- 登录失败限流。
- 店铺新增和批量导入。
- OAuth state、授权码换Token、Token加密和自动刷新退避。
- 无平台配置时不生成无效授权记录。
- 授权失败可诊断且不泄露授权码。
- 平台应用密钥不通过接口回显。
- 评价入口不按评分过滤，未接真实券时禁止假发放。
- 模拟平台同步、重复数据幂等和部分失败记录。

内部试点验收建议：先选择一个平台和5至10家低风险店铺，只做读取验证。确认授权、订单/售后样例、权限范围、Token刷新、失败日志和重新授权均可定位后，再申请写入能力。

## 10. 云服务器部署

推荐环境：Ubuntu 24.04 LTS、2核4GB、40GB系统盘。安全组仅开放 `22`、`80`、`443`，域名A记录指向服务器公网IPv4。中国大陆服务器通常需要先完成ICP备案。

安装Docker Engine和Compose插件，将项目上传到服务器后执行：

```bash
cd reputation-mvp/deploy
chmod +x deploy.sh backup.sh
./deploy.sh review.example.com
```

脚本首次运行会生成生产技术经理初始密码和店铺Token加密密钥。Caddy自动申请和续签HTTPS证书，应用的4174端口不直接暴露公网。

生产配置保存在 `deploy/.env.production`，文件权限应保持为 `600`，不得提交到代码仓库或发送到群聊。

检查：

```bash
curl -fsS https://review.example.com/api/voc/health
docker compose --env-file .env.production -f compose.prod.yml ps
docker compose --env-file .env.production -f compose.prod.yml logs --tail=100
```

证书失败时检查域名A记录、云安全组、服务器防火墙，以及80/443端口是否被占用。

## 11. 备份与升级

本地SQLite在线备份：

```powershell
python scripts\backup_database.py
```

生产服务器手动备份：

```bash
cd reputation-mvp/deploy
./backup.sh
```

建议每天2:15执行：

```cron
15 2 * * * cd /opt/reputation-mvp/deploy && ./backup.sh >> /var/log/reputation-backup.log 2>&1
```

升级前先备份：

```bash
./backup.sh
docker compose --env-file .env.production -f compose.prod.yml up -d --build
```

不要删除 `reputation-data`、`caddy-data` 卷，不要随意更换 `FEEDBACK_TOKEN_SECRET`。

## 12. 公司需要提供的最小试点资源

1. 一个平台和5家低风险店铺。
2. 一个月脱敏评价CSV。
3. 一个月脱敏售后/退款CSV。
4. 对应平台的开发者应用、App Key和App Secret。
5. 可配合授权的店铺主账号或授权子账号。
6. 订单、评价、售后、退款和商品读取权限。
7. DeepSeek Key，或确认暂时使用规则兜底。
8. 一台可运行Docker的测试服务器，或允许先在局域网试跑。
9. 品牌、部门、主管、员工和店铺归属清单。
10. 真实P1关键词、P1/P2 SLA、默认负责人和数据保留规则。

## 13. 安全与合规

- 不刷评、不代写评价、不要求删除差评，不将权益绑定五星好评。
- 所有用户都可自愿返回平台评价，不能按高低分做选择性引导。
- 图片/视频必须保存授权范围、时间和撤回状态。
- 买家昵称、手机号、地址、订单号等敏感信息应最小化、脱敏和限权。
- 平台Token加密保存，应用密钥和AI密钥不回显。
- 高风险回复、售后处理和平台写入必须保留人工确认及审计日志。
- 平台接口必须使用官方开放平台、服务市场或明确授权，不使用违规爬虫替代。
- 商家终止合作后应支持数据导出、删除和备份保留策略。

## 14. 后续路线

优先级从高到低：

1. 使用公司真实脱敏数据校准风险规则和AI分类准确率。
2. 选择一个平台完成只读OAuth和订单/售后/评价同步样板。
3. 增加数据质量、定时报告、告警通知和备份恢复界面。
4. 根据真实业务量评估将SQLite迁移到PostgreSQL/MySQL，并增加队列、监控和多实例部署。
5. 对接真实ERP、优惠券、会员或CRM系统。
6. 取得客服消息权限后，再建设知识库、置信度、人工接管和质检完备的AI客服模块。

## 15. 项目结构

```text
reputation-mvp/
├─ index.html / app.js / styles.css / voc.css / admin.css
├─ integration_server.py       # HTTP服务、店铺授权和平台适配
├─ pilot_api.py                # 登录、权限和可选订单后反馈能力
├─ voc_api.py                  # 评价、售后、风险任务和报表
├─ ai_service.py               # DeepSeek与规则兜底
├─ feedback.html               # 可选的自有渠道反馈页
├─ oauth-connecting.html       # OAuth弹窗过渡页
├─ application.html            # 开放平台申请用产品介绍页
├─ privacy.html                # 公开隐私政策
├─ terms.html                  # 公开用户服务协议
├─ public.css                  # 公开资料页样式
├─ tests/                      # 自动化测试
├─ samples/                    # CSV样例
├─ scripts/                    # 环境检查和本地备份
├─ deploy/                     # Caddy、Compose、部署和生产备份脚本
├─ Dockerfile / docker-compose.yml
├─ .env.example
├─ DELIVERY.md                # 技术交付、验收和正式联调说明
└─ README.md                   # 项目使用与部署说明
```

## 16. 项目状态摘要

评链通已经完成多平台评价与售后数据统一管理、差评风险识别、任务分派、AI商品问题分析、账号权限和店铺授权等核心能力。当前版本无需平台接口即可通过CSV和模拟联调完成内部业务闭环。正式实时同步的前置条件包括开放平台应用、真实店铺授权、只读接口权限、域名和HTTPS；计划优先以一个抖店测试店铺完成只读验证，稳定后再扩展其他平台及写入能力。
