# 评链通：新电脑同步与接续开发指南

本文用于在新电脑上恢复评链通的代码、开发环境和当前工作进度。代码通过 GitHub 同步；`.env`、数据库、平台密钥和服务器 SSH 私钥属于敏感运行数据，不会进入 GitHub，需要单独安全迁移。

## 1. 当前项目位置

- GitHub：<https://github.com/sayhiquit/reputation-mvp>
- 主分支：`main`
- 本地服务入口：`http://127.0.0.1:4174/pingliantong/`
- 健康检查：`http://127.0.0.1:4174/api/voc/health`
- 当前演示服务器：`http://120.25.226.250/pingliantong/`
- 服务器项目目录：`/opt/reputation-mvp`

## 2. 新电脑需要安装

必需：

1. Git：<https://git-scm.com/download/win>
2. Python 3.10 或更高版本：<https://www.python.org/downloads/>

推荐：

3. Node.js LTS，用于检查前端 JavaScript 语法。
4. Docker Desktop，用于本地容器化验证和部署。
5. VS Code 或 Codex，用于继续开发。

安装完成后，在 PowerShell 检查：

```powershell
git --version
python --version
node --version
docker --version
```

如果 Windows 找不到 `python`，可尝试 `py --version`，并把后文命令中的 `python` 换成 `py`。

## 3. 从 GitHub 下载当前进度

在准备存放项目的目录中执行：

```powershell
git clone https://github.com/sayhiquit/reputation-mvp.git
cd reputation-mvp
git switch main
git pull --ff-only origin main
git status
```

`git status` 显示 `working tree clean`，说明 GitHub 中的代码已经完整同步到新电脑。

如果仓库是私有仓库，GitHub 会要求登录。推荐安装 Git Credential Manager，或通过 GitHub Personal Access Token/SSH Key 登录；不要把 GitHub 密码写进项目文件。

## 4. 创建本地 Python 环境

```powershell
python -m venv .venv
Set-ExecutionPolicy -Scope Process Bypass
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
```

以后重新打开 PowerShell，只需要执行：

```powershell
cd 你的项目目录\reputation-mvp
.\.venv\Scripts\Activate.ps1
```

`.venv` 是本机环境，不应提交到 GitHub。

## 5. 创建本地配置

```powershell
Copy-Item .env.example .env
notepad .env
```

本地首次运行至少检查以下配置：

```text
DATABASE_PATH=新电脑上的绝对路径\reputation_mvp.db
UPLOAD_DIR=新电脑上的绝对路径\uploads
HOST=127.0.0.1
PORT=4174
PUBLIC_BASE_URL=
```

说明：

- 首次启动时，系统会自动创建本地 SQLite 数据库。
- `FEEDBACK_TOKEN_SECRET` 不能使用示例值；系统首次启动会为弱示例值生成随机密钥并写回 `.env`。
- 使用 DeepSeek 时再填写 `DEEPSEEK_API_KEY`。
- 拿到平台应用后再填写对应的 App Key、App Secret；目前没有真实平台资源也能使用 CSV、规则分析、账号权限和模拟联调。
- `.env` 已被 `.gitignore` 排除，禁止通过 GitHub、聊天群或普通文档传递真实密钥。

## 6. 是否迁移旧电脑的数据

GitHub 只同步代码，不同步以下文件：

```text
.env
reputation_mvp.db
uploads/
backups/
deploy/.env.production
SSH 私钥（例如 .pem 文件）
```

如果只需要继续开发，可让新电脑自动创建空数据库，不必迁移。

如果必须保留旧电脑的账号、导入批次、任务、规则和演示数据，应先关闭旧电脑上的服务，然后通过公司批准的加密存储或移动介质复制：

```text
旧电脑的 reputation_mvp.db → 新电脑项目目录
旧电脑的 .env → 新电脑项目目录
旧电脑的 uploads/ → 新电脑项目目录（如需保留上传文件）
```

迁移数据库和 `.env` 时必须成套处理，尤其不要随意更换 `FEEDBACK_TOKEN_SECRET`，否则历史加密 Token 可能无法解密。不要把生产数据库或买家隐私数据上传到 GitHub。

## 7. 启动和验证

启动服务：

```powershell
python integration_server.py
```

浏览器打开：

```text
http://127.0.0.1:4174/pingliantong/
```

另开一个 PowerShell 验证健康状态：

```powershell
Invoke-RestMethod http://127.0.0.1:4174/api/voc/health
```

运行完整检查：

```powershell
python -m py_compile integration_server.py pilot_api.py voc_api.py ai_service.py
node --check app.js
python -m unittest discover -s tests -v
```

也可以用 Docker 启动：

```powershell
docker compose up -d --build
docker compose ps
docker compose logs --tail=100
```

## 8. 当前已经完成的进度

- 多平台评价、售后数据统一管理界面。
- CSV 表头映射、字段校验、幂等导入、错误明细和批次回滚。
- 差评、售后和商品问题识别，P1/P2 风险任务及 SLA。
- DeepSeek 分析接口和本地规则兜底。
- 评价回复建议、人工确认、处理记录和审计留痕。
- 商品、店铺、问题趋势和主管报表。
- 技术经理、运营主管、运营专员、售后客服、只读领导权限。
- 账号创建、分发、停用、安全删除、重置密码和首次改密。
- 员工按授权平台维护店铺，技术经理查看全局店铺。
- 四平台应用配置、OAuth 授权入口、Token 加密、刷新和到期提醒骨架。
- 模拟平台同步、同步失败场景、去重和回滚验证。
- Docker、Caddy、健康检查、备份和生产部署脚本。
- 当前自动化测试覆盖 26 项核心场景。

## 9. 当前未完成和外部卡点

以下能力不能仅靠修改代码完成：

1. 抖店、淘宝、拼多多、京东开放平台应用审核和接口权限。
2. App Key、App Secret、真实店铺 OAuth 授权及店铺级 Token。
3. 订单、评价、售后、退款、商品等真实接口的字段联调。
4. 正式域名、DNS、HTTPS 和必要的 ICP 备案。
5. 公司 ERP、OMS、BI、CRM、优惠券或会员系统接口。

目前公开 IP 页面用于功能演示；真实平台 OAuth 通常需要正式 HTTPS 回调地址。没有平台 Key 时，可以继续使用 CSV 导入和“模拟联调”，但不能把模拟数据称为真实平台同步。

## 10. 下一阶段建议顺序

1. 向公司确认是否已有抖店开放平台应用、ERP 或服务市场软件授权。
2. 优先复用公司已有应用或 ERP 数据接口，避免重复申请资质。
3. 没有现成资源时，准备公司主体、软著、系统说明和测试店铺，申请一个抖店商家自研应用。
4. 先完成一个抖店测试店铺的只读授权和少量数据同步。
5. 验证 Token 刷新、分页、增量游标、幂等、限流和失败重试。
6. 抖店链路稳定后，再复制适配淘宝、拼多多和京东。
7. 数据规模扩大后，将 SQLite 迁移到 PostgreSQL/MySQL，并增加任务队列和监控告警。

## 11. 日常同步代码

开始工作前：

```powershell
git switch main
git pull --ff-only origin main
git status
```

完成一批改动并通过测试后：

```powershell
git status
git diff --check
git add -A
git commit -m "说明本次完成的功能"
git push origin main
```

如果两台电脑都改过同一批文件，不要直接覆盖。先在当前电脑提交自己的改动，再执行：

```powershell
git pull --rebase origin main
```

解决冲突并重新测试后再推送。不要使用 `git reset --hard` 清除不确定来源的改动。

## 12. 在新电脑上更新演示服务器

服务器信息：

```text
公网 IP：120.25.226.250
项目目录：/opt/reputation-mvp
```

SSH 私钥不会存入仓库，新电脑需要从阿里云控制台重新配置登录凭据，或通过公司批准的安全方式迁移私钥。

连接示例：

```powershell
ssh -i "新电脑上的私钥绝对路径.pem" root@120.25.226.250
```

进入服务器后，先确认目录是否为 Git 仓库：

```bash
cd /opt/reputation-mvp
git status
```

如果能够正常显示 Git 状态，可以执行：

```bash
git pull --ff-only origin main
docker compose up -d --build
docker compose ps
curl -fsS http://127.0.0.1:4174/api/voc/health
```

如果服务器目录不是 Git 仓库，应继续使用现有的文件上传/部署方式，不能直接执行 `git pull`。无论采用哪种方式，更新前都要备份数据库，并保留服务器上的 `.env` 或 `deploy/.env.production`，禁止使用 GitHub 中的示例配置覆盖生产配置。

## 13. 故障快速检查

本地打不开：

```powershell
Get-NetTCPConnection -LocalPort 4174 -ErrorAction SilentlyContinue
Invoke-RestMethod http://127.0.0.1:4174/api/voc/health
```

GitHub 拉取失败：

```powershell
git remote -v
git status
git ls-remote origin
```

依赖缺失：

```powershell
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

数据库异常时不要直接删除数据库。先停止服务并备份 `reputation_mvp.db`，再根据日志定位问题。

## 14. 接续开发时应先阅读

1. `README.md`：产品方向、功能、接口、部署和资源要求。
2. `DELIVERY.md`：技术交付、验收范围、已知限制和正式联调标准。
3. `NEW_COMPUTER_SYNC.md`：本机恢复、GitHub 同步和工作接续流程。

每次接手前建议执行：

```powershell
git status
git log -5 --oneline
python -m unittest discover -s tests -v
```

这样可以先确认当前代码版本、最近完成内容和测试状态，再继续修改。
