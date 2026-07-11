const state = {
  view: "overview",
  account: "admin",
  platform: "all",
  feedbackFilter: "all",
  aiResult: null,
  aiSampleIndex: 0,
  orders: [
    { id: "O-10021", platform: "淘宝", product: "可折叠收纳置物架", buyer: "林女士", status: "已签收", invite: "已生成", amount: 129 },
    { id: "O-10022", platform: "拼多多", product: "清透防晒乳 SPF50", buyer: "A***7", status: "已签收", invite: "待生成", amount: 59 },
    { id: "O-10023", platform: "抖店", product: "速干防晒冲锋衣", buyer: "山海", status: "已完成", invite: "已发送", amount: 239 },
    { id: "O-10024", platform: "京东", product: "智能恒温电热水壶", buyer: "JD_4271", status: "已签收", invite: "已生成", amount: 189 },
    { id: "O-10025", platform: "微信私域", product: "复购补水面膜套装", buyer: "会员-小周", status: "已完成", invite: "已发送", amount: 99 },
  ],
  feedback: [
    { id: "F-001", platform: "抖店", buyer: "山海", product: "速干防晒冲锋衣", score: 5, type: "satisfied", action: "引导平台评价", text: "尺码建议准确，颜色和直播间一致，愿意晒图。" },
    { id: "F-002", platform: "拼多多", buyer: "A***7", product: "清透防晒乳 SPF50", score: 2, type: "risk", action: "进入售后", text: "味道太冲，想退货，不处理就差评。" },
    { id: "F-003", platform: "淘宝", buyer: "林女士", product: "可折叠收纳置物架", score: 3, type: "service", action: "客服跟进", text: "商品可以，但是物流两天没更新，希望解释。" },
    { id: "F-004", platform: "京东", buyer: "JD_4271", product: "智能恒温电热水壶", score: 4, type: "satisfied", action: "发券复购", text: "客服回复快，发票处理清楚，商品烧水速度不错。" },
  ],
  tickets: [
    { id: "T-2001", platform: "拼多多", buyer: "A***7", product: "清透防晒乳 SPF50", type: "退货退款", status: "待处理", owner: "售后主管", sla: "30分钟内", risk: "高风险", ai: "建议先安抚并引导平台售后入口，禁止承诺好评返现或私下补偿。", logs: ["AI识别为差评风险", "已分派售后主管"] },
    { id: "T-2002", platform: "淘宝", buyer: "林女士", product: "可折叠收纳置物架", type: "物流解释", status: "处理中", owner: "小陈", sla: "2小时内", risk: "中风险", ai: "建议解释物流节点并承诺持续跟进，不承诺具体到达时间。", logs: ["客服已查看物流", "等待快递节点更新"] },
  ],
  ugc: [
    { id: "U-01", platform: "抖店", product: "速干防晒冲锋衣", buyer: "山海", auth: "已授权", quote: "颜色很正，户外穿不闷。" },
    { id: "U-02", platform: "京东", product: "智能恒温电热水壶", buyer: "JD_4271", auth: "已授权", quote: "烧水快，办公室用很方便。" },
    { id: "U-03", platform: "微信私域", product: "复购补水面膜套装", buyer: "会员-小周", auth: "待确认", quote: "回购第三次，适合干皮。" },
    { id: "U-04", platform: "淘宝", product: "可折叠收纳置物架", buyer: "林女士", auth: "待确认", quote: "收纳效果不错，安装简单。" },
  ],
  coupons: [
    { name: "评价返券", rule: "提交反馈后发放 10 元复购券", sent: 86, used: 19 },
    { name: "晒图激励", rule: "授权买家秀后发放 15 元券", sent: 31, used: 8 },
    { name: "售后安抚", rule: "售后解决后发放专属补偿券", sent: 12, used: 4 },
  ],
  products: [
    { name: "速干防晒冲锋衣", platform: "抖店", health: 92, signal: "尺码建议准确，买家秀授权率高", action: "沉淀为直播间尺码话术" },
    { name: "清透防晒乳 SPF50", platform: "拼多多", health: 61, signal: "气味相关负反馈集中", action: "优化详情页预期和售后安抚话术" },
    { name: "可折叠收纳置物架", platform: "淘宝", health: 76, signal: "商品满意但物流解释不足", action: "补充物流异常说明模板" },
    { name: "智能恒温电热水壶", platform: "京东", health: 88, signal: "服务反馈好，发票咨询频繁", action: "把发票效率包装成服务卖点" },
  ],
  channels: [
    { name: "淘宝", status: "connected", text: "MVP模拟订单导入；正式版走淘宝开放平台/服务市场授权。" },
    { name: "拼多多", status: "pending", text: "MVP模拟售后反馈；正式版以开放平台应用权限和审核为准。" },
    { name: "抖店", status: "connected", text: "MVP模拟抖店订单和售后；正式版走抖店开放平台授权。" },
    { name: "京东", status: "expired", text: "MVP模拟京东订单；正式版走京东宙斯开放平台授权。" },
    { name: "微信私域", status: "connected", text: "MVP模拟会员和复购券；正式版接公众号/企微/小程序。" },
  ],
  shopAuthorizations: [
    { shop: "PDD-日化旗舰店01", platform: "拼多多", owner: "运营-小王", supervisor: "王主管", status: "待授权", expires: "未授权", scopes: "订单/售后/客服消息", issue: "需要店铺主账号或有授权权限的子账号完成授权" },
    { shop: "抖店-户外直播店03", platform: "抖店", owner: "运营-小李", supervisor: "李主管", status: "待授权", expires: "未授权", scopes: "订单/售后/飞鸽/评价", issue: "需要开放平台应用与店铺授权 access_token" },
    { shop: "淘宝-家居百货店12", platform: "淘宝", owner: "运营-小陈", supervisor: "陈主管", status: "即将过期", expires: "3天后", scopes: "订单/退款/评价", issue: "需负责人重新授权，避免同步中断" },
    { shop: "京东-小家电自营02", platform: "京东", owner: "运营-小周", supervisor: "周主管", status: "权限不足", expires: "28天后", scopes: "订单/售后", issue: "缺客服消息或评价相关权限" },
  ],
  orgTree: [
    { role: "管理员", name: "总部管理员", scope: "全公司", shops: "全部店铺", desc: "查看所有主管、运营、店铺、授权状态和异常归属。" },
    { role: "主管", name: "王主管", scope: "华东日化组", shops: "PDD-日化旗舰店01 等", desc: "查看手下运营负责店铺，处理风险升级和超时督办。" },
    { role: "运营", name: "运营-小王", scope: "个人负责店铺", shops: "PDD-日化旗舰店01", desc: "发起店铺授权、处理自己负责店铺的问题和AI工单。" },
    { role: "只读观察员", name: "领导", scope: "汇总看板", shops: "仅汇总", desc: "只看数据复盘，不允许修改配置或处理工单。" },
  ],
  importFields: [
    { field: "订单号", source: "order_id", status: "已匹配", desc: "用于串联订单、反馈、工单和优惠券" },
    { field: "平台", source: "platform", status: "已匹配", desc: "淘宝/拼多多/抖店/京东/微信私域" },
    { field: "商品名称", source: "product_name", status: "已匹配", desc: "用于商品健康度和问题聚合" },
    { field: "买家标识", source: "buyer_mask", status: "已脱敏", desc: "只展示脱敏昵称，不落明文手机号" },
    { field: "签收时间", source: "received_at", status: "待确认", desc: "决定触达时间和SLA起点" },
    { field: "售后状态", source: "refund_status", status: "待确认", desc: "避免已退款订单继续触达评价" },
  ],
  importBatches: [
    { id: "B-0708-01", source: "Excel导入", rows: 1260, success: 1218, failed: 42, status: "已完成" },
    { id: "B-0708-02", source: "ERP模拟同步", rows: 320, success: 307, failed: 13, status: "待复核" },
    { id: "B-0707-04", source: "抖店订单样例", rows: 88, success: 88, failed: 0, status: "已完成" },
  ],
  templates: [
    { name: "退货退款规则", channel: "售后知识库", status: "启用", text: "七天无理由范围内引导用户按平台流程申请；过敏、破损、错发必须人工核实。" },
    { name: "物流异常规则", channel: "客服知识库", status: "启用", text: "超过48小时未更新先查询节点并安抚，不承诺具体到达时间。" },
    { name: "评价合规边界", channel: "风控知识库", status: "启用", text: "不得好评返现、删差评、代写评价、私下交易或引导脱离平台。" },
    { name: "发票处理规则", channel: "服务知识库", status: "草稿", text: "企业抬头需填写公司名称和税号，通常1到3个工作日完成。" },
  ],
  slaTasks: [
    { id: "S-001", task: "差评风险处理", owner: "售后主管", platform: "拼多多", deadline: "剩余28分钟", status: "临近超时" },
    { id: "S-002", task: "物流说明回访", owner: "小陈", platform: "淘宝", deadline: "剩余1小时20分", status: "处理中" },
    { id: "S-003", task: "买家秀授权确认", owner: "运营-小许", platform: "京东", deadline: "剩余6小时", status: "待处理" },
    { id: "S-004", task: "评价返券核销复盘", owner: "增长运营", platform: "微信私域", deadline: "今日18:00", status: "待处理" },
  ],
  compliance: [
    { title: "评价引导合规", status: "已覆盖", desc: "只引导满意用户回原平台评价，不承诺现金买好评，不代写评价。" },
    { title: "低分反馈分流", status: "已覆盖", desc: "低分先进入售后处理，避免把不满直接推向公开评价。" },
    { title: "隐私脱敏", status: "待接入", desc: "手机号、地址、真实姓名需要脱敏存储，MVP只展示模拟昵称。" },
    { title: "素材授权", status: "已覆盖", desc: "买家秀必须记录授权状态、授权用途和撤回入口。" },
    { title: "平台接口权限", status: "待申请", desc: "正式版需要按淘宝、拼多多、抖店、京东开放平台审核范围接入。" },
  ],
  roles: [
    { role: "超级管理员", scope: "店铺、渠道、权限、账单", user: "老板/负责人", status: "必需" },
    { role: "运营主管", scope: "反馈、素材、复购券、报表", user: "运营负责人", status: "必需" },
    { role: "售后客服", scope: "售后工单、回访、SLA", user: "客服团队", status: "必需" },
    { role: "只读观察员", scope: "看板、数据导出", user: "领导/顾问", status: "建议" },
  ],
  settings: [
    { title: "多店铺管理", value: "一期支持单商家多店铺配置，避免数据混在一起。" },
    { title: "触达频控", value: "同一订单只触达一次，同一买家7天内最多触达2次。" },
    { title: "券规则开关", value: "支持评价返券、晒图券、售后安抚券三类规则。" },
    { title: "数据保留", value: "反馈和工单建议至少保留12个月，素材授权支持撤回。" },
  ],
  deliveryItems: [
    { title: "可演示MVP", status: "已补齐", desc: "工作台、订单、反馈、售后、素材、复购、洞察、接入、权限、合规均可演示。" },
    { title: "真实店铺授权申请清单", status: "已补齐", desc: "列出试点店铺、平台权限、授权材料、只读验证边界和验收标准。" },
    { title: "接口清单", status: "已补齐", desc: "列出账号权限、平台授权、数据同步、AI回复、工单、复盘等核心API。" },
    { title: "数据库表", status: "已补齐", desc: "列出商家、用户、团队、店铺、授权、订单、售后、消息、工单、AI日志等核心表。" },
    { title: "平台接入路径", status: "已明确", desc: "MVP用Excel/模拟数据，正式版走官方开放平台或ERP中转。" },
  ],
  techItems: [
    { name: "merchant / shop", type: "数据表", desc: "商家、店铺、多渠道归属" },
    { name: "user / team", type: "数据表", desc: "管理员、主管、运营、客服、只读角色和组织关系" },
    { name: "platform_auth", type: "数据表", desc: "平台授权、token状态、过期时间" },
    { name: "order / refund / message", type: "数据表", desc: "订单、售后、客服消息和评价评论主链路" },
    { name: "ticket / sla_log", type: "数据表", desc: "售后工单、处理记录、超时预警" },
    { name: "ai_reply_log / knowledge_rule", type: "数据表", desc: "AI回复记录、知识库、风控规则和采纳状态" },
    { name: "/api/integrations/{platform}/auth-url", type: "接口", desc: "生成平台官方授权跳转链接" },
    { name: "/api/sync/orders", type: "接口", desc: "平台订单同步或CSV导入订单" },
    { name: "/api/ai/reply", type: "接口", desc: "DeepSeek回复建议、风险识别和人工审核判断" },
  ],
  storeMatrix: [
    { store: "PDD-日化旗舰店01", platform: "拼多多", group: "华东日化组", owner: "王主管", products: 386, pending: 24, risk: 7, timeout: 3, rate: "94.2%" },
    { store: "抖店-户外直播店03", platform: "抖店", group: "服饰直播组", owner: "李主管", products: 218, pending: 12, risk: 2, timeout: 1, rate: "96.8%" },
    { store: "淘宝-家居百货店12", platform: "淘宝", group: "家居百货组", owner: "陈主管", products: 542, pending: 31, risk: 5, timeout: 4, rate: "91.5%" },
    { store: "京东-小家电自营02", platform: "京东", group: "家电自营组", owner: "周主管", products: 164, pending: 8, risk: 1, timeout: 0, rate: "98.1%" },
  ],
  opsQueue: [
    { id: "Q-9001", priority: "P0", platform: "拼多多", store: "PDD-日化旗舰店01", item: "防晒乳气味差评风险", owner: "王主管", status: "待人工确认", deadline: "剩余22分钟" },
    { id: "Q-9002", priority: "P1", platform: "淘宝", store: "淘宝-家居百货店12", item: "置物架物流投诉集中", owner: "陈主管", status: "临近超时", deadline: "剩余48分钟" },
    { id: "Q-9003", priority: "P1", platform: "抖店", store: "抖店-户外直播店03", item: "直播间尺码咨询激增", owner: "李主管", status: "AI建议待确认", deadline: "2小时内" },
    { id: "Q-9004", priority: "P2", platform: "京东", store: "京东-小家电自营02", item: "发票咨询重复出现", owner: "周主管", status: "可批量回复", deadline: "今日18:00" },
  ],
  productOps: [
    { product: "清透防晒乳 SPF50", platform: "拼多多", stores: 18, comments: 426, risk: 38, issue: "气味/预期不一致", action: "详情页补说明 + 售后安抚话术" },
    { product: "可折叠收纳置物架", platform: "淘宝", stores: 26, comments: 611, risk: 24, issue: "物流慢/安装疑问", action: "物流模板 + 安装视频入口" },
    { product: "速干防晒冲锋衣", platform: "抖店", stores: 9, comments: 315, risk: 11, issue: "尺码咨询", action: "直播间尺码卡 + AI自动答复" },
    { product: "智能恒温电热水壶", platform: "京东", stores: 7, comments: 188, risk: 6, issue: "发票/售后政策", action: "发票FAQ批量回复" },
  ],
  aiLogs: [
    { id: "AI-001", platform: "拼多多", category: "售后退款", risk: "高风险", provider: "DeepSeek/规则兜底", status: "需人工确认", reply: "建议按平台售后入口提交申请，我们会根据订单情况核实处理。" },
    { id: "AI-002", platform: "京东", category: "发票咨询", risk: "低风险", provider: "DeepSeek/规则兜底", status: "可自动发送", reply: "可以提交企业抬头和税号，通常1到3个工作日处理。" },
  ],
  sampleMessages: [
    { platform: "拼多多", store: "PDD-日化旗舰店01", product: "清透防晒乳 SPF50", message: "味道太冲了，我想退货，不处理我就差评。" },
    { platform: "淘宝", store: "淘宝-家居百货店12", product: "可折叠收纳置物架", message: "物流两天没更新，麻烦帮我看下什么时候能到。" },
    { platform: "抖店", store: "抖店-户外直播店03", product: "速干防晒冲锋衣", message: "我身高168体重58，应该买什么尺码？" },
    { platform: "京东", store: "京东-小家电自营02", product: "智能恒温电热水壶", message: "发票可以开公司抬头吗？多久能开好？" },
  ],
  syncPlan: [
    { platform: "淘宝", order: "待授权", refund: "待授权", comment: "需确认接口权限", message: "需服务市场权限", lastSync: "未同步" },
    { platform: "拼多多", order: "待授权", refund: "待授权", comment: "需应用审核", message: "需客服权限", lastSync: "未同步" },
    { platform: "抖店", order: "待授权", refund: "待授权", comment: "接口可研中", message: "需飞鸽权限", lastSync: "未同步" },
    { platform: "京东", order: "待授权", refund: "待授权", comment: "宙斯权限包", message: "需咚咚能力", lastSync: "未同步" },
  ],
  syncJobs: [],
  modelConfig: {
    provider: "DeepSeek",
    model: "deepseek-chat",
    endpoint: "https://api.deepseek.com/chat/completions",
    temperature: 0.2,
    maxTokens: 300,
    fallback: true,
    highRiskReview: true,
    forbiddenGuard: true,
    logRetention: true,
  },
};

const viewTitles = {
  overview: "智能工作台",
  aiReply: "AI回复工作台",
  orders: "订单触达",
  feedback: "用户反馈",
  returns: "售后工单",
  ugc: "买家秀素材",
  coupons: "复购激励",
  insights: "AI反馈洞察",
  channels: "平台接入",
  imports: "数据导入",
  templates: "AI知识库/风控",
  modelConfig: "模型配置",
  sla: "任务SLA",
  compliance: "合规授权",
  settings: "账号权限",
  delivery: "交付清单",
  roadmap: "AI客服扩展",
};

const demoAccounts = {
  admin: {
    name: "管理员-总部",
    role: "超级管理员",
    desc: "全量权限，可查看日常处理、主管看板、系统配置和项目交付。",
    views: "all",
  },
  ops: {
    name: "运营主管-华东日化组",
    role: "运营主管",
    desc: "可查看所负责店铺组的数据、异常、素材、复购和复盘。",
    views: ["overview", "aiReply", "returns", "imports", "insights", "feedback", "sla", "ugc", "coupons"],
  },
  service: {
    name: "售后客服-拼多多组",
    role: "售后客服",
    desc: "只处理工作台、待处理工单和消息反馈，不显示系统配置。",
    views: ["overview", "aiReply", "returns", "feedback"],
  },
  viewer: {
    name: "只读观察员-领导",
    role: "只读观察员",
    desc: "只查看总控台和运营复盘，不允许处理、分派或修改配置。",
    views: ["overview", "insights"],
    readonly: true,
  },
};

function currentAccount() {
  return demoAccounts[state.account] || demoAccounts.admin;
}

function accountViews(account = currentAccount()) {
  if (account.views === "all") return Object.keys(viewTitles);
  return account.views;
}

const platformClass = {
  淘宝: "taobao",
  拼多多: "pdd",
  抖店: "douyin",
  京东: "jd",
  微信私域: "wechat",
};

const integrationMap = {
  淘宝: "taobao",
  拼多多: "pdd",
  抖店: "douyin",
  京东: "jd",
};

const roadmap = [
  { title: "AI客服接入", desc: "在口碑售后闭环稳定后，接入AI客服处理催发货、售后规则、评价引导等问题。", status: "第二阶段" },
  { title: "会话转工单", desc: "把客服会话中的差评风险、退货退款、物流异常自动转入售后工单。", status: "第二阶段" },
  { title: "客服质检", desc: "检测客服是否漏回、超时、违规承诺、诱导评价或情绪处理不当。", status: "第三阶段" },
  { title: "智能复购推荐", desc: "基于反馈和购买历史推荐复购商品、搭配商品和会员权益。", status: "第三阶段" },
];

const insightRules = [
  "物流更新慢影响中低评分，建议把物流时效和异常说明加入反馈页与客服话术。",
  "防晒乳的气味问题出现频次高，建议优化详情页预期管理，并准备退货安抚方案。",
  "冲锋衣尺码建议带来正向反馈，可沉淀为商品卖点和直播间话术。",
  "发票处理效率被用户提及，适合沉淀成售后服务亮点。",
];

const sampleCsv = `platform,product,buyer,status,amount
拼多多,清透防晒乳 SPF50,PDD_1021,已签收,59
淘宝,可折叠收纳置物架,TB_5588,已完成,129
抖店,速干防晒冲锋衣,DY_7712,已签收,239
京东,智能恒温电热水壶,JD_8890,已完成,189`;

function $(selector) {
  return document.querySelector(selector);
}

function $all(selector) {
  return Array.from(document.querySelectorAll(selector));
}

function visibleByPlatform(items) {
  if (state.platform === "all") return items;
  return items.filter((item) => item.platform === state.platform || item.name === state.platform);
}

function pill(text, cls = "ok") {
  return `<span class="pill ${cls}">${text}</span>`;
}

function authStatusClass(status) {
  if (["已授权", "已接入", "queued", "created", "success"].includes(status)) return "ok";
  if (["即将过期", "权限不足", "待配置", "blocked", "pending_config", "manual_required"].includes(status)) return "warn";
  return "pending";
}

function platformPill(platform) {
  return pill(platform, platformClass[platform] || "ok");
}

function feedbackTypePill(type) {
  const map = { satisfied: ["满意", "satisfied"], risk: ["差评风险", "risk"], service: ["售后跟进", "service"] };
  const [label, cls] = map[type] || ["普通反馈", "ok"];
  return pill(label, cls);
}

function riskPill(risk) {
  const cls = risk === "高风险" ? "danger" : risk === "中风险" ? "warn" : "ok";
  return pill(risk || "低风险", cls);
}

function saveLocalState() {
  localStorage.setItem("reputation-mvp-data", JSON.stringify({
    orders: state.orders,
    tickets: state.tickets,
    feedback: state.feedback,
    aiLogs: state.aiLogs,
    importBatches: state.importBatches,
    modelConfig: state.modelConfig,
  }));
}

function loadLocalState() {
  try {
    const saved = JSON.parse(localStorage.getItem("reputation-mvp-data") || "{}");
    ["orders", "tickets", "feedback", "aiLogs", "importBatches"].forEach((key) => {
      if (Array.isArray(saved[key])) state[key] = saved[key];
    });
    if (saved.modelConfig && typeof saved.modelConfig === "object") {
      state.modelConfig = { ...state.modelConfig, ...saved.modelConfig };
    }
  } catch (error) {
    localStorage.removeItem("reputation-mvp-data");
  }
}

function toast(message) {
  const el = $("#toast");
  el.textContent = message;
  el.classList.add("show");
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => el.classList.remove("show"), 1800);
}

function canOperate() {
  if (!currentAccount().readonly) return true;
  toast("当前为只读账号，仅可查看数据");
  renderAccountAccess();
  return false;
}

function renderMetrics(target = "overview-metrics") {
  const feedback = visibleByPlatform(state.feedback);
  const satisfied = feedback.filter((item) => item.type === "satisfied").length;
  const risk = feedback.filter((item) => item.type === "risk").length;
  const tickets = visibleByPlatform(state.tickets).filter((item) => item.status !== "已解决").length;
  const ugc = visibleByPlatform(state.ugc).filter((item) => item.auth === "已授权").length;
  const metrics = [
    { label: "反馈提交", value: feedback.length, note: "订单完成后触达结果" },
    { label: "满意反馈", value: satisfied, note: "可引导回平台评价" },
    { label: "风险反馈", value: risk, note: "优先进入售后处理" },
    { label: "授权素材", value: ugc, note: "可用于私域与详情页" },
  ];
  if (target === "insight-metrics") {
    metrics[2] = { label: "未结工单", value: tickets, note: "售后SLA需跟进" };
  }
  $(`#${target}`).innerHTML = metrics.map((item) => `
    <article class="metric-card">
      <div class="metric-label">${item.label}</div>
      <div class="metric-value">${item.value}</div>
      <div class="metric-note">${item.note}</div>
    </article>
  `).join("");
}

function renderSmartDesk() {
  const visibleFeedback = visibleByPlatform(state.feedback);
  const visibleTickets = visibleByPlatform(state.tickets);
  const riskCount = visibleFeedback.filter((item) => item.type === "risk").length;
  const serviceCount = visibleFeedback.filter((item) => item.type === "service").length;
  const pendingTickets = visibleTickets.filter((item) => item.status !== "已解决").length;
  const autoReplyCount = visibleFeedback.filter((item) => item.type === "satisfied" || item.type === "service").length;
  const urgentTasks = state.slaTasks.filter((item) => item.status === "临近超时").length;
  const connectedChannels = state.channels.filter((item) => item.status === "connected").length;
  const authWarnings = state.shopAuthorizations.filter((item) => item.status !== "已授权").length;
  const manualCount = riskCount + pendingTickets;

  $("#next-action-title").textContent = manualCount ? `${manualCount} 条待人工确认` : "暂无高风险待办";
  $("#next-action-desc").textContent = manualCount
    ? "AI已完成自动分诊，差评、退款、投诉类事项需要人工确认后处理。"
    : "当前低风险事项已自动处理，可刷新数据或查看运营复盘。";

  $("#smart-grid").innerHTML = [
    { label: "已自动同步", value: `${connectedChannels}/5`, note: "平台数据自动进来", cls: "ok" },
    { label: "AI已处理", value: autoReplyCount, note: "低风险不用人工管", cls: "ok" },
    { label: "人工确认", value: manualCount, note: "高风险事项", cls: manualCount ? "danger" : "ok" },
    { label: "授权提醒", value: authWarnings, note: "过期/缺权限/待授权", cls: authWarnings ? "warn" : "ok" },
  ].map((item) => `
    <article class="smart-card ${item.cls}">
      <span>${item.label}</span>
      <strong>${item.value}</strong>
      <p>${item.note}</p>
    </article>
  `).join("");

  $("#smart-flow").innerHTML = [
    ["1", "数据同步", "自动获取订单、售后、评价和客服消息"],
    ["2", "AI分诊", `${manualCount} 条高风险事项进入人工队列`],
    ["3", "人工处理", "按建议回复、转售后或升级主管"],
    ["4", "运营复盘", `重点问题：${serviceCount ? "物流解释" : "商品体验"}`],
  ].map(([num, title, desc]) => `
    <article class="flow-step">
      <b>${num}</b>
      <div><strong>${title}</strong><span>${desc}</span></div>
    </article>
  `).join("");
}

function renderOpsTables() {
  $("#ops-queue").innerHTML = state.opsQueue.map((item) => `
    <div class="table-row ops-row">
      <div><strong>${item.id}</strong><span>${platformPill(item.platform)} ${item.store}</span></div>
      <div><strong>${item.item}</strong><span>负责人：${item.owner}</span></div>
      <div>${pill(item.priority, item.priority === "P0" ? "danger" : item.priority === "P1" ? "warn" : "ok")}</div>
      <div><strong>${item.deadline}</strong><span>${item.status}</span></div>
      <button class="secondary" data-queue="${item.id}">处理</button>
    </div>
  `).join("");

  $("#store-matrix").innerHTML = state.storeMatrix.map((item) => `
    <div class="table-row store-row">
      <div><strong>${item.store}</strong><span>${platformPill(item.platform)} ${item.group}</span></div>
      <div><strong>${item.owner}</strong><span>${item.products} 个商品</span></div>
      <div><strong>${item.pending}</strong><span>待处理</span></div>
      <div>${pill(`${item.risk} 风险`, item.risk >= 5 ? "danger" : item.risk >= 2 ? "warn" : "ok")}</div>
      <div><strong>${item.rate}</strong><span>按时率</span></div>
    </div>
  `).join("");

  $("#product-ops-table").innerHTML = state.productOps.map((item) => `
    <div class="table-row product-row">
      <div><strong>${item.product}</strong><span>${platformPill(item.platform)} 覆盖 ${item.stores} 店</span></div>
      <div><strong>${item.issue}</strong><span>${item.comments} 条评价/反馈，${item.risk} 条风险</span></div>
      <div><strong>${item.action}</strong><span>建议动作</span></div>
      <button class="secondary" data-product-action="${item.product}">生成方案</button>
    </div>
  `).join("");

  $all("[data-queue]").forEach((button) => {
    button.addEventListener("click", () => {
      if (!canOperate()) return;
      const task = state.opsQueue.find((item) => item.id === button.dataset.queue);
      if (task) task.status = "处理中";
      toast(`${button.dataset.queue} 已进入处理`);
      renderAll();
    });
  });

  $all("[data-product-action]").forEach((button) => {
    button.addEventListener("click", () => {
      if (!canOperate()) return;
      toast("已生成商品处理方案：话术、详情页建议、售后动作已汇总");
    });
  });
}

function renderOverview() {
  renderSmartDesk();
  renderOpsTables();
  renderMetrics();
  $("#todo-list").innerHTML = [
    ["差评风险", "拼多多用户反馈“再不处理就差评”，需售后主管 30 分钟内处理。", "danger"],
    ["评价引导", "抖店冲锋衣用户 5 星满意，可引导回抖店完成平台评价。", "ok"],
    ["素材授权", "京东热水壶用户已授权买家秀，可进入素材库待运营使用。", "ok"],
    ["物流解释", "淘宝置物架用户因物流慢给 3 星，需补充物流说明。", "warn"],
  ].map(([title, desc, cls]) => `
    <article class="list-card">
      <div class="row"><strong>${title}</strong>${pill("待办", cls)}</div>
      <p>${desc}</p>
    </article>
  `).join("");

  const funnel = [
    ["订单完成", 100],
    ["触达用户", 82],
    ["提交反馈", 41],
    ["满意评价", 23],
    ["复购转化", 9],
  ];
  $("#growth-funnel").innerHTML = funnel.map(([name, value]) => `
    <div class="funnel-row">
      <strong>${name}</strong>
      <div class="bar-track"><div class="bar-fill" style="width:${value}%"></div></div>
      <span>${value}%</span>
    </div>
  `).join("");
}

function renderOrders() {
  $("#order-table").innerHTML = visibleByPlatform(state.orders).map((item) => `
    <div class="table-row">
      <div><strong>${item.id}</strong><span>${platformPill(item.platform)} ${item.buyer}</span></div>
      <div><strong>${item.product}</strong><span>订单金额 ￥${item.amount}</span></div>
      <div><strong>${item.status}</strong><span>触达方式：包裹卡/短信/企微</span></div>
      <div>${pill(item.invite, item.invite === "待生成" ? "pending" : "done")}</div>
      <button class="secondary" data-invite="${item.id}">生成链接</button>
    </div>
  `).join("");

  $all("[data-invite]").forEach((button) => {
    button.addEventListener("click", () => {
      if (!canOperate()) return;
      const order = state.orders.find((item) => item.id === button.dataset.invite);
      order.invite = "已生成";
      toast(`已为 ${order.id} 生成反馈链接`);
      renderAll();
    });
  });
}

function renderFeedback() {
  const data = visibleByPlatform(state.feedback).filter((item) => state.feedbackFilter === "all" || item.type === state.feedbackFilter);
  $("#feedback-list").innerHTML = data.map((item) => `
    <article class="list-card">
      <div class="row">
        <strong>${item.buyer} · ${item.product}</strong>
        <span>${platformPill(item.platform)} ${feedbackTypePill(item.type)}</span>
      </div>
      <p>${"★".repeat(item.score)}${"☆".repeat(5 - item.score)} · ${item.text}</p>
      <p>系统动作：${item.action}</p>
      <div class="action-row">
        <button class="mini" data-feedback-action="guide" data-feedback-id="${item.id}">引导评价</button>
        <button class="mini" data-feedback-action="ticket" data-feedback-id="${item.id}">生成工单</button>
        <button class="mini" data-feedback-action="ugc" data-feedback-id="${item.id}">加入素材</button>
        <button class="mini" data-feedback-action="coupon" data-feedback-id="${item.id}">发券</button>
      </div>
    </article>
  `).join("");

  $all("[data-feedback-action]").forEach((button) => {
    button.addEventListener("click", () => {
      if (!canOperate()) return;
      handleFeedbackAction(button.dataset.feedbackId, button.dataset.feedbackAction);
    });
  });
}

function renderTickets() {
  const statusList = ["待处理", "处理中", "待主管确认", "已解决"];
  $("#ticket-kanban").innerHTML = statusList.map((status) => {
    const count = state.tickets.filter((item) => item.status === status).length;
    const urgent = state.tickets.filter((item) => item.status === status && item.risk === "高风险").length;
    return `
      <article class="kanban-card">
        <span>${status}</span>
        <strong>${count}</strong>
        <p>${urgent ? `${urgent} 条高风险` : "按SLA推进"}</p>
      </article>
    `;
  }).join("");

  $("#ticket-table").innerHTML = visibleByPlatform(state.tickets).map((item) => `
    <div class="table-row">
      <div><strong>${item.id}</strong><span>${platformPill(item.platform)} ${item.buyer}</span></div>
      <div><strong>${item.type}</strong><span>${item.product}</span></div>
      <div><strong>${item.owner}</strong><span>SLA：${item.sla} · ${item.ai || "等待AI建议"}</span></div>
      <div>${riskPill(item.risk)} ${pill(item.status, item.status === "待处理" ? "danger" : item.status === "处理中" ? "warn" : "ok")}</div>
      <button class="secondary" data-ticket="${item.id}">推进</button>
    </div>
  `).join("");

  $("#ticket-rule-list").innerHTML = [
    "高风险：差评、投诉、退款、过敏、假货、平台介入，必须人工确认。",
    "中风险：物流异常、反复催单、商品疑问，可由客服确认后发送AI建议。",
    "低风险：发票、尺码、基础售后政策，可沉淀为自动回复模板。",
    "每次推进都应记录处理人、时间、AI建议和最终回复，正式版进入操作日志。",
  ].map((text) => `<article class="list-card"><strong>规则</strong><p>${text}</p></article>`).join("");

  $all("[data-ticket]").forEach((button) => {
    button.addEventListener("click", () => {
      if (!canOperate()) return;
      const ticket = state.tickets.find((item) => item.id === button.dataset.ticket);
      const flow = ["待处理", "处理中", "待主管确认", "已解决"];
      ticket.status = flow[Math.min(flow.indexOf(ticket.status) + 1, flow.length - 1)] || "处理中";
      ticket.logs = [...(ticket.logs || []), `状态推进为：${ticket.status}`];
      toast(`工单 ${ticket.id} 已更新为：${ticket.status}`);
      saveLocalState();
      renderAll();
    });
  });
}

function renderUgc() {
  $("#ugc-grid").innerHTML = visibleByPlatform(state.ugc).map((item) => `
    <article class="ugc-card">
      <div class="ugc-photo">买家秀</div>
      <div class="row">
        <strong>${item.product}</strong>
        ${platformPill(item.platform)}
      </div>
      <p>${item.quote}</p>
      <p>${pill(item.auth, item.auth === "已授权" ? "ok" : "pending")}</p>
    </article>
  `).join("");
}

function renderCoupons() {
  $("#coupon-list").innerHTML = state.coupons.map((item) => `
    <article class="list-card">
      <div class="row"><strong>${item.name}</strong>${pill(`已发 ${item.sent}`, "ok")}</div>
      <p>${item.rule}</p>
      <p>使用 ${item.used} 张，模拟复购转化率 ${Math.round((item.used / item.sent) * 100)}%</p>
    </article>
  `).join("");

  $("#rule-list").innerHTML = [
    "满意用户：引导回原平台评价，完成后可领复购券。",
    "不满意用户：先进入售后，不直接引导公开评价。",
    "买家秀授权：明确用途，可用于私域、详情页和直播间素材。",
    "售后解决：根据处理结果发放安抚券或会员积分。",
  ].map((text) => `<article class="list-card"><strong>规则</strong><p>${text}</p></article>`).join("");
}

function renderInsights() {
  renderMetrics("insight-metrics");
  $("#insight-list").innerHTML = insightRules.map((text) => `
    <article class="list-card">
      <div class="row"><strong>AI摘要</strong>${pill("建议动作", "ok")}</div>
      <p>${text}</p>
    </article>
  `).join("");

  const issues = [
    ["物流慢", 72],
    ["气味问题", 58],
    ["尺码咨询", 46],
    ["发票咨询", 31],
    ["包装破损", 19],
  ];
  $("#issue-bars").innerHTML = issues.map(([name, value]) => `
    <div class="bar-row">
      <strong>${name}</strong>
      <div class="bar-track"><div class="bar-fill" style="width:${value}%"></div></div>
      <span>${value}</span>
    </div>
  `).join("");

  $("#product-health-grid").innerHTML = state.products.map((item) => {
    const level = item.health >= 85 ? "ok" : item.health >= 70 ? "warn" : "danger";
    return `
      <article class="health-card">
        <div class="row">
          <strong>${item.name}</strong>
          ${pill(`${item.health}分`, level)}
        </div>
        <p>${platformPill(item.platform)} ${item.signal}</p>
        <div class="health-bar"><span style="width:${item.health}%"></span></div>
        <p><strong>建议：</strong>${item.action}</p>
      </article>
    `;
  }).join("");

  const workload = [
    ["售后主管", state.tickets.filter((item) => item.owner === "售后主管").length + 6],
    ["小陈", state.tickets.filter((item) => item.owner === "小陈").length + 4],
    ["王主管", 7],
    ["增长运营", 4],
  ];
  const aiAccepted = state.aiLogs.filter((item) => item.status !== "需人工确认").length;
  $("#insight-list").insertAdjacentHTML("beforeend", `
    <article class="list-card">
      <div class="row"><strong>AI采纳率</strong>${pill(`${Math.round((aiAccepted / Math.max(state.aiLogs.length, 1)) * 100)}%`, "ok")}</div>
      <p>DeepSeek/规则兜底共生成 ${state.aiLogs.length} 条回复建议，高风险消息仍进入人工确认。</p>
    </article>
    <article class="list-card">
      <div class="row"><strong>客服工作量</strong>${pill("可导出", "pending")}</div>
      <p>${workload.map(([name, value]) => `${name} ${value}单`).join("；")}</p>
    </article>
  `);
}

function renderChannels() {
  $("#channel-grid").innerHTML = state.channels.map((item) => `
    <article class="channel-card">
      <div class="row">
        <strong>${item.name}</strong>
        ${pill(item.status === "connected" ? "可同步" : item.status === "expired" ? "需处理" : "待接入", item.status)}
      </div>
      <p>${item.text}</p>
      <button class="secondary" data-channel="${item.name}">${integrationMap[item.name] ? "检查同步条件" : "配置接入"}</button>
    </article>
  `).join("");

  $all("[data-channel]").forEach((button) => {
    button.addEventListener("click", async () => {
      if (!canOperate()) return;
      const channel = state.channels.find((item) => item.name === button.dataset.channel);
      const platform = integrationMap[channel.name];
      if (!platform) {
        channel.status = "connected";
        toast(`${channel.name} 已完成模拟接入`);
        renderAll();
        return;
      }

      button.disabled = true;
      button.textContent = "检查中";
      try {
        const response = await fetch(`/api/sync/${platform}/orders`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ job_type: "orders" }),
        });
        const result = await response.json();
        if (result.ok) {
          channel.status = "connected";
          channel.text = "已具备应用密钥和授权 token，可进入真实同步调试。";
          toast(`${channel.name} 已具备同步条件`);
        } else {
          channel.status = "pending";
          channel.text = result.message || "平台接口未通过，请检查应用密钥、商家授权或接口权限。";
          toast(`${channel.name} 还缺接入条件`);
        }
        await refreshIntegrationState(false);
      } catch (error) {
        channel.status = "pending";
        channel.text = "本地接入服务未启动或接口请求失败。";
        toast(`${channel.name} 接入测试失败`);
      }
      renderAll();
    });
  });

  $("#authorization-table").innerHTML = state.shopAuthorizations.map((item) => {
    return `
      <div class="table-row auth-row">
        <div><strong>${item.shop}</strong><span>${platformPill(item.platform)} ${item.scopes}</span></div>
        <div><strong>负责人：${item.owner}</strong><span>主管：${item.supervisor}</span></div>
        <div><strong>${item.expires}</strong><span>${item.issue}</span></div>
        <div>${pill(item.status, authStatusClass(item.status))}</div>
        <button class="secondary" data-auth-shop="${item.shop_id || item.shop}">${item.status === "已授权" ? "刷新授权" : "生成授权链接"}</button>
      </div>
    `;
  }).join("");

  $all("[data-auth-shop]").forEach((button) => {
    button.addEventListener("click", async () => {
      if (!canOperate()) return;
      const item = state.shopAuthorizations.find((shop) => String(shop.shop_id || shop.shop) === button.dataset.authShop);
      const platform = integrationMap[item.platform];
      if (!platform) {
        toast(`${item.platform} 暂无官方开放平台授权配置`);
        return;
      }
      button.disabled = true;
      button.textContent = "生成中";
      try {
        const response = await fetch(`/api/integrations/${platform}/auth-url`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ shop_id: item.shop_id, actor: currentAccount().name }),
        });
        const result = await response.json();
        if (result.ok && result.auth_url) {
          window.open(result.auth_url, "_blank", "noopener,noreferrer");
          toast(`${item.platform}授权链接已生成，请用有权限账号确认`);
        } else {
          toast(result.message || "暂不能生成真实授权链接");
        }
        await refreshIntegrationState(false);
      } catch (error) {
        toast("授权接口请求失败，请确认本地服务已启动");
      }
      renderAll();
    });
  });
}

function renderImports() {
  const syncTable = state.syncPlan.map((item) => `
    <div class="table-row import-row">
      <div><strong>${item.platform}</strong><span>最近同步：${item.lastSync}</span></div>
      <div><strong>订单 ${item.order} · 售后 ${item.refund}</strong><span>评价：${item.comment} · 消息：${item.message}</span></div>
      <div>${pill(item.order === "已接入" ? "已接入" : "待授权", item.order === "已接入" ? "ok" : "pending")}</div>
    </div>
  `).join("");

  $("#import-table").innerHTML = state.importFields.map((item) => `
    <div class="table-row import-row">
      <div><strong>${item.field}</strong><span>系统字段：${item.source}</span></div>
      <div><strong>${item.desc}</strong><span>导入前必须校验</span></div>
      <div>${pill(item.status, item.status === "待确认" ? "pending" : item.status === "已脱敏" ? "warn" : "ok")}</div>
    </div>
  `).join("") + syncTable;

  $("#batch-list").innerHTML = state.importBatches.map((item) => {
    const rate = Math.round((item.success / item.rows) * 100);
    return `
      <article class="list-card">
        <div class="row"><strong>${item.id} · ${item.source}</strong>${pill(item.status, item.failed ? "warn" : "ok")}</div>
        <p>总数 ${item.rows} 条，成功 ${item.success} 条，失败 ${item.failed} 条。</p>
        <div class="health-bar"><span style="width:${rate}%"></span></div>
      </article>
    `;
  }).join("");
}

function renderSyncJobs() {
  const target = $("#sync-job-table");
  if (!target) return;
  if (!state.syncJobs.length) {
    target.innerHTML = `
      <article class="list-card">
        <div class="row"><strong>暂无同步任务</strong>${pill("待触发", "pending")}</div>
        <p>点击平台卡片的“检查同步条件”或店铺行的“生成授权链接”后，后端会记录任务日志。</p>
      </article>
    `;
    return;
  }
  target.innerHTML = state.syncJobs.slice(0, 8).map((item) => `
    <div class="table-row sync-job-row">
      <div><strong>${item.id} · ${item.platform_key}</strong><span>${item.shop_name || "未绑定店铺"} · ${item.job_type}</span></div>
      <div><strong>${item.message}</strong><span>${item.created_at}</span></div>
      <div>${pill(item.status, authStatusClass(item.status))}</div>
    </div>
  `).join("");
}

function renderTemplates() {
  $("#template-list").innerHTML = state.templates.map((item) => `
    <article class="list-card">
      <div class="row"><strong>${item.name}</strong>${pill(item.status, item.status === "草稿" ? "pending" : "ok")}</div>
      <p>${item.channel}：${item.text}</p>
    </article>
  `).join("");

  $("#touch-rule-list").innerHTML = [
    ["强制人工审核", "差评、投诉、平台介入、过敏、假货、退款赔付类消息不允许全自动发送。"],
    ["禁止词检测", "好评返现、删差评、加微信、私下转账、保证退款、保证当天到必须拦截。"],
    ["知识库优先", "AI回复必须先引用店铺售后规则、商品FAQ、物流规则和平台合规边界。"],
    ["留痕审计", "每条AI建议需要记录模型、提示词版本、采纳状态、客服操作和最终回复。"],
  ].map(([title, text]) => `<article class="list-card"><strong>${title}</strong><p>${text}</p></article>`).join("");
}

function renderModelConfig() {
  const config = state.modelConfig;
  $("#model-name").value = config.model;
  $("#model-endpoint").value = config.endpoint;
  $("#model-temperature").value = config.temperature;
  $("#model-max-tokens").value = config.maxTokens;
  $("#model-api-key").value = "";

  $("#model-provider-grid").innerHTML = [
    { name: "DeepSeek", status: "当前默认", desc: "适合中文电商客服，成本较低，优先用于MVP。" },
    { name: "规则兜底", status: config.fallback ? "已启用" : "关闭", desc: "DeepSeek未配置或请求失败时，仍能生成可演示回复。" },
    { name: "人工审核", status: config.highRiskReview ? "已启用" : "关闭", desc: "差评、退款、投诉、平台介入类消息不自动发送。" },
    { name: "违规词拦截", status: config.forbiddenGuard ? "已启用" : "关闭", desc: "拦截好评返现、删差评、加微信、保证退款等话术。" },
  ].map((item) => `
    <article class="model-card">
      <div class="row"><strong>${item.name}</strong>${pill(item.status, item.status === "关闭" ? "danger" : "ok")}</div>
      <p>${item.desc}</p>
    </article>
  `).join("");

  $("#model-policy-list").innerHTML = [
    ["规则兜底", "fallback", "DeepSeek未配置、超时或报错时，使用本地电商客服规则生成回复。"],
    ["高风险人工确认", "highRiskReview", "差评、投诉、退款、假货、过敏、平台介入类消息进入人工确认。"],
    ["违规词拦截", "forbiddenGuard", "检测好评返现、删差评、加微信、私下转账、保证退款等风险话术。"],
    ["回复留痕", "logRetention", "记录模型、风险等级、AI建议、客服采纳状态和最终工单动作。"],
  ].map(([title, key, desc]) => `
    <label class="policy-item">
      <input type="checkbox" data-model-policy="${key}" ${config[key] ? "checked" : ""} />
      <span><strong>${title}</strong><small>${desc}</small></span>
    </label>
  `).join("");

  $all("[data-model-policy]").forEach((input) => {
    input.addEventListener("change", () => {
      state.modelConfig[input.dataset.modelPolicy] = input.checked;
      saveLocalState();
      renderModelConfig();
    });
  });
}

function renderAiReply() {
  const result = state.aiResult;
  $("#ai-result").innerHTML = result ? `
    <article class="list-card">
      <div class="row"><strong>${result.category}</strong>${riskPill(result.risk_level)} ${pill(result.provider || "AI", result.provider === "deepseek" ? "ok" : "pending")}</div>
      <p>${result.reply}</p>
      <p>审核要求：${result.review_required ? "需要人工确认" : "可自动发送"}；违规词：${(result.forbidden_hits || []).join("、") || "无"}</p>
    </article>
  ` : `
    <article class="list-card">
      <div class="row"><strong>等待生成</strong>${pill("DeepSeek", "pending")}</div>
      <p>输入用户消息后生成回复建议，系统会同步判断风险等级、问题类型、违规词和是否需要人工确认。</p>
    </article>
  `;

  $("#ai-log-table").innerHTML = state.aiLogs.map((item) => `
    <div class="table-row">
      <div><strong>${item.id}</strong><span>${platformPill(item.platform)} ${item.category}</span></div>
      <div><strong>${item.reply}</strong><span>${item.provider}</span></div>
      <div><strong>${item.status}</strong><span>质检结果</span></div>
      <div>${riskPill(item.risk)}</div>
      <button class="secondary" data-ai-log="${item.id}">入工单</button>
    </div>
  `).join("");

  $all("[data-ai-log]").forEach((button) => {
    button.addEventListener("click", () => {
      if (!canOperate()) return;
      const log = state.aiLogs.find((item) => item.id === button.dataset.aiLog);
      state.tickets.unshift({
        id: `T-${2000 + state.tickets.length + 1}`,
        platform: log.platform,
        buyer: "AI识别客户",
        product: "待关联商品",
        type: log.category,
        status: "待处理",
        owner: "售后主管",
        sla: log.risk === "高风险" ? "30分钟内" : "2小时内",
        risk: log.risk,
        ai: log.reply,
        logs: ["由AI质检记录生成"],
      });
      toast(`${log.id} 已生成工单`);
      saveLocalState();
      renderAll();
    });
  });
}

function renderSla() {
  const total = state.slaTasks.length;
  const urgent = state.slaTasks.filter((item) => item.status === "临近超时").length;
  const pending = state.slaTasks.filter((item) => item.status === "待处理").length;
  const assigned = state.slaTasks.filter((item) => item.owner !== "未分配").length;
  $("#sla-metrics").innerHTML = [
    { label: "任务总数", value: total, note: "今日需跟进事项" },
    { label: "临近超时", value: urgent, note: "优先提醒负责人" },
    { label: "待处理", value: pending, note: "需要分派或处理" },
    { label: "已分派", value: assigned, note: "负责人明确" },
  ].map((item) => `
    <article class="metric-card">
      <div class="metric-label">${item.label}</div>
      <div class="metric-value">${item.value}</div>
      <div class="metric-note">${item.note}</div>
    </article>
  `).join("");

  $("#sla-table").innerHTML = state.slaTasks.map((item) => `
    <div class="table-row">
      <div><strong>${item.id}</strong><span>${platformPill(item.platform)}</span></div>
      <div><strong>${item.task}</strong><span>负责人：${item.owner}</span></div>
      <div><strong>${item.deadline}</strong><span>SLA倒计时</span></div>
      <div>${pill(item.status, item.status === "临近超时" ? "danger" : item.status === "处理中" ? "warn" : "pending")}</div>
      <button class="secondary" data-sla="${item.id}">处理</button>
    </div>
  `).join("");

  $all("[data-sla]").forEach((button) => {
    button.addEventListener("click", () => {
      if (!canOperate()) return;
      const task = state.slaTasks.find((item) => item.id === button.dataset.sla);
      task.status = "处理中";
      toast(`${task.id} 已进入处理中`);
      renderAll();
    });
  });
}

function renderCompliance() {
  $("#compliance-list").innerHTML = state.compliance.map((item) => `
    <article class="list-card">
      <div class="row"><strong>${item.title}</strong>${pill(item.status, item.status === "待申请" || item.status === "待接入" ? "pending" : "ok")}</div>
      <p>${item.desc}</p>
    </article>
  `).join("");

  $("#risk-boundary-list").innerHTML = [
    "不替用户写评价，不抓取或篡改平台评价。",
    "不承诺现金买好评，不把优惠券和指定好评内容绑定。",
    "不保存明文敏感信息，手机号、地址、姓名必须脱敏或加密。",
    "不绕过平台规则接入，正式版必须走官方授权或合规ERP中转。",
  ].map((text) => `<article class="list-card"><strong>边界</strong><p>${text}</p></article>`).join("");
}

function renderSettings() {
  $("#role-table").innerHTML = state.roles.map((item) => `
    <div class="table-row role-row">
      <div><strong>${item.role}</strong><span>${item.user}</span></div>
      <div><strong>${item.scope}</strong><span>权限范围</span></div>
      <div>${pill(item.status, item.status === "必需" ? "ok" : "pending")}</div>
    </div>
  `).join("");

  $("#setting-list").innerHTML = state.orgTree.map((item) => `
    <article class="list-card">
      <div class="row"><strong>${item.role} · ${item.name}</strong>${pill(item.scope, "ok")}</div>
      <p>可看范围：${item.shops}。${item.desc}</p>
    </article>
  `).join("");
}

function renderDelivery() {
  $("#delivery-list").innerHTML = state.deliveryItems.map((item) => `
    <article class="list-card">
      <div class="row"><strong>${item.title}</strong>${pill(item.status, item.status === "生成中" ? "pending" : "ok")}</div>
      <p>${item.desc}</p>
    </article>
  `).join("");

  $("#tech-table").innerHTML = state.techItems.map((item) => `
    <div class="table-row tech-row">
      <div><strong>${item.name}</strong><span>${item.type}</span></div>
      <div><strong>${item.desc}</strong><span>正式开发必备</span></div>
      <div>${pill("一期", "ok")}</div>
    </div>
  `).join("");
}

function renderRoadmap() {
  $("#roadmap-grid").innerHTML = roadmap.map((item) => `
    <article class="roadmap-card">
      <div class="row"><strong>${item.title}</strong>${pill(item.status, "pending")}</div>
      <p>${item.desc}</p>
    </article>
  `).join("");
}

function renderAccountAccess() {
  const account = currentAccount();
  const allowed = new Set(accountViews(account));
  if (!allowed.has(state.view)) state.view = "overview";

  $("#current-role").textContent = account.role;
  $("#current-role-desc").textContent = account.desc;
  const switcher = $("#account-switch");
  if (switcher) switcher.value = state.account;

  $all(".nav-item").forEach((button) => {
    const visible = allowed.has(button.dataset.view);
    button.hidden = !visible;
  });

  $all(".nav-group").forEach((group) => {
    const visibleItems = Array.from(group.querySelectorAll(".nav-item")).filter((item) => !item.hidden);
    group.hidden = visibleItems.length === 0;
  });

  $all(".nav-advanced").forEach((details) => {
    const visibleGroups = Array.from(details.querySelectorAll(".nav-group")).filter((group) => !group.hidden);
    details.hidden = visibleGroups.length === 0;
    if (details.hidden) details.open = false;
  });

  const actionSelectors = [
    "#simulate-feedback",
    "#smart-run",
    "#smart-run-panel",
    "#smart-sync",
    "#smart-triage",
    "#smart-reply",
    "#start-work",
    "#reset-scope",
    "#batch-assign",
    "#import-orders",
    "#send-invites",
    "#add-ticket",
    "#issue-coupon",
    "#validate-import",
    "#import-csv",
    "#load-sample-csv",
    "#clear-local-data",
    "#generate-ai-reply",
    "#approve-ai-reply",
    "#load-sample-message",
    "#save-model-config",
    "#reset-model-config",
    "#test-model-status",
    "#save-template",
    "#dispatch-task",
    "#run-compliance",
    "[data-queue]",
    "[data-product-action]",
    "[data-invite]",
    "[data-ticket]",
    "[data-feedback-action]",
    "[data-channel]",
    "[data-auth-shop]",
    "[data-sla]",
    "[data-ai-log]",
    "[data-admin-action]",
  ];

  $all(actionSelectors.join(",")).forEach((el) => {
    el.disabled = Boolean(account.readonly);
    el.title = account.readonly ? "只读账号不可操作" : "";
  });
}

function renderView() {
  renderAccountAccess();
  $all(".nav-item").forEach((button) => button.classList.toggle("active", button.dataset.view === state.view));
  $all(".view").forEach((view) => view.classList.remove("active"));
  $(`#${state.view}-view`).classList.add("active");
  $("#page-title").textContent = viewTitles[state.view];
}

function renderAll() {
  renderView();
  renderOverview();
  renderAiReply();
  renderOrders();
  renderFeedback();
  renderTickets();
  renderUgc();
  renderCoupons();
  renderInsights();
  renderChannels();
  renderImports();
  renderSyncJobs();
  renderTemplates();
  renderModelConfig();
  renderSla();
  renderCompliance();
  renderSettings();
  renderDelivery();
  renderRoadmap();
  renderAccountAccess();
}

function addFeedback(sample) {
  state.feedback.unshift(sample);
  if (sample.type === "risk" || sample.type === "service") {
    state.tickets.unshift({
      id: `T-${2000 + state.tickets.length + 1}`,
      platform: sample.platform,
      buyer: sample.buyer,
      product: sample.product,
      type: sample.type === "risk" ? "差评风险处理" : "售后跟进",
      status: "待处理",
      owner: "售后主管",
      sla: sample.type === "risk" ? "30分钟内" : "2小时内",
    });
  }
}

function handleFeedbackAction(feedbackId, action) {
  if (!canOperate()) return;
  const item = state.feedback.find((feedbackItem) => feedbackItem.id === feedbackId);
  if (!item) return;

  if (action === "guide") {
    item.action = "已生成平台评价引导";
    toast(`已为 ${item.buyer} 生成回 ${item.platform} 评价引导`);
  }

  if (action === "ticket") {
    state.tickets.unshift({
      id: `T-${2000 + state.tickets.length + 1}`,
      platform: item.platform,
      buyer: item.buyer,
      product: item.product,
      type: item.type === "risk" ? "差评风险处理" : "反馈跟进",
      status: "待处理",
      owner: "售后主管",
      sla: item.type === "risk" ? "30分钟内" : "2小时内",
    });
    item.action = "已生成售后工单";
    toast(`已把 ${item.id} 转为售后工单`);
  }

  if (action === "ugc") {
    state.ugc.unshift({
      id: `U-${state.ugc.length + 1}`,
      platform: item.platform,
      product: item.product,
      buyer: item.buyer,
      auth: item.score >= 4 ? "已授权" : "待确认",
      quote: item.text,
    });
    item.action = "已加入素材库";
    toast("已加入买家秀素材库");
  }

  if (action === "coupon") {
    state.coupons[0].sent += 1;
    item.action = "已发放复购券";
    toast("已发放评价返券");
  }

  renderAll();
}

function smartSync() {
  if (!canOperate()) return;
  state.orders.unshift(
    { id: `O-${10100 + state.orders.length}`, platform: "拼多多", product: "清透防晒乳 SPF50", buyer: "PDD_新买家", status: "已签收", invite: "平台同步", amount: 59 },
    { id: `O-${10101 + state.orders.length}`, platform: "抖店", product: "速干防晒冲锋衣", buyer: "直播间新客", status: "已完成", invite: "平台同步", amount: 239 },
  );
  state.importBatches.unshift({ id: `B-AUTO-${state.importBatches.length + 1}`, source: "平台自动同步", rows: 186, success: 186, failed: 0, status: "已完成" });
  state.channels.forEach((item) => {
    if (item.name === "拼多多" || item.name === "京东") item.status = "connected";
  });
  toast("已自动同步平台订单、售后和新消息");
  renderAll();
}

function smartTriage() {
  if (!canOperate()) return;
  state.feedback.forEach((item) => {
    if (item.type === "satisfied") item.action = "AI建议：自动感谢并引导真实评价";
    if (item.type === "service") item.action = "AI建议：生成物流解释话术，客服确认";
    if (item.type === "risk") item.action = "AI判定高风险，已转人工工单";
  });
  state.slaTasks.forEach((item) => {
    if (item.status === "待处理") item.status = "处理中";
  });
  toast("AI已完成消息分诊：低风险自动处理，高风险转人工");
  renderAll();
}

function smartReply() {
  if (!canOperate()) return;
  state.feedback.forEach((item) => {
    if (item.type === "satisfied") item.action = "已自动回复感谢话术";
    if (item.type === "service") item.action = "已生成回复建议，等待客服确认";
  });
  state.coupons[0].sent += 3;
  toast("低风险消息已处理，风险消息保留给人工确认");
  renderAll();
}

function smartReport() {
  state.view = "insights";
  toast("已生成运营复盘：差评风险、客服工作量、商品问题已汇总");
  renderAll();
}

function smartRun() {
  if (!canOperate()) return;
  smartSync();
  smartTriage();
  smartReply();
  state.view = "overview";
  toast("今日一键处理完成，高风险事项已留给人工确认");
  renderAll();
}

async function refreshAiStatus() {
  try {
    const response = await fetch("/api/ai/status");
    const result = await response.json();
    const sourceText = result.secret_source === "runtime" ? "管理员已录入，待调用验证" : result.secret_source === "env" ? "环境变量已配置，待调用验证" : "未配置";
    const text = result.ready ? `${result.provider} · ${result.model} · ${sourceText}` : "DeepSeek未配置，使用规则兜底";
    $("#ai-provider-status").textContent = text;
    const modelStatus = $("#model-status-text");
    if (modelStatus) modelStatus.textContent = text;
  } catch (error) {
    $("#ai-provider-status").textContent = "AI服务未启动";
    const modelStatus = $("#model-status-text");
    if (modelStatus) modelStatus.textContent = "AI服务未启动";
  }
}

async function refreshIntegrationState(shouldRender = true) {
  try {
    const [authResponse, jobsResponse] = await Promise.all([
      fetch("/api/shops/authorizations"),
      fetch("/api/sync/jobs"),
    ]);
    const authResult = await authResponse.json();
    const jobsResult = await jobsResponse.json();
    if (authResult.ok) {
      state.shopAuthorizations = authResult.authorizations;
      const authByPlatform = new Map();
      state.shopAuthorizations.forEach((item) => {
        if (!authByPlatform.has(item.platform)) authByPlatform.set(item.platform, []);
        authByPlatform.get(item.platform).push(item);
      });
      state.channels = state.channels.map((channel) => {
        const records = authByPlatform.get(channel.name);
        if (!records || !integrationMap[channel.name]) return channel;
        const authorized = records.some((item) => item.status === "已授权");
        const needsConfig = records.some((item) => item.status === "待配置" || item.status === "权限不足");
        const status = authorized ? "connected" : needsConfig ? "expired" : "pending";
        const issue = records.map((item) => `${item.shop}：${item.issue}`).join("；");
        return {
          ...channel,
          status,
          text: authorized ? "已具备正式同步条件，可继续验证订单/售后/评价/消息接口。" : issue,
        };
      });
      state.syncPlan = state.syncPlan.map((plan) => {
        const records = authByPlatform.get(plan.platform);
        if (!records) return plan;
        const authorized = records.some((item) => item.status === "已授权");
        const first = records[0];
        return {
          ...plan,
          order: authorized ? "已接入" : first.status,
          refund: authorized ? "已接入" : first.status,
          comment: authorized ? "待接口验证" : first.issue,
          message: authorized ? "待接口验证" : first.issue,
          lastSync: first.last_checked_at || "未同步",
        };
      });
    }
    if (jobsResult.ok) {
      state.syncJobs = jobsResult.jobs || [];
    }
    if (shouldRender) renderAll();
  } catch (error) {
    if (shouldRender) {
      toast("后端接入状态未刷新，请确认本地服务已启动");
    }
  }
}

async function saveModelConfig() {
  if (!canOperate()) return;
  state.modelConfig.model = $("#model-name").value;
  state.modelConfig.endpoint = $("#model-endpoint").value;
  state.modelConfig.temperature = Number($("#model-temperature").value || 0.2);
  state.modelConfig.maxTokens = Number($("#model-max-tokens").value || 300);
  saveLocalState();
  try {
    const apiKey = $("#model-api-key").value.trim();
    const response = await fetch("/api/ai/config", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        api_key: apiKey,
        model: state.modelConfig.model,
        endpoint: state.modelConfig.endpoint,
        temperature: state.modelConfig.temperature,
        max_tokens: state.modelConfig.maxTokens,
      }),
    });
    const result = await response.json();
    $("#model-api-key").value = "";
    toast(result.ready ? "模型配置已保存，Key已录入待验证" : "模型参数已保存，API Key仍未配置");
    refreshAiStatus();
  } catch (error) {
    toast("本地AI配置接口未启动，已保存页面演示配置");
  }
  renderAll();
}

function resetModelConfig() {
  if (!canOperate()) return;
  state.modelConfig = {
    provider: "DeepSeek",
    model: "deepseek-chat",
    endpoint: "https://api.deepseek.com/chat/completions",
    temperature: 0.2,
    maxTokens: 300,
    fallback: true,
    highRiskReview: true,
    forbiddenGuard: true,
    logRetention: true,
  };
  saveLocalState();
  toast("模型配置已恢复默认");
  renderAll();
}

async function generateAiReply() {
  if (!canOperate()) return;
  const payload = {
    platform: $("#ai-platform").value,
    store: $("#ai-store").value,
    product: $("#ai-product").value,
    message: $("#ai-message").value,
  };
  $("#generate-ai-reply").disabled = true;
  $("#generate-ai-reply").textContent = "生成中";
  try {
    const response = await fetch("/api/ai/reply", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const result = await response.json();
    state.aiResult = result;
    state.aiLogs.unshift({
      id: `AI-${String(state.aiLogs.length + 1).padStart(3, "0")}`,
      platform: payload.platform,
      category: result.category || "普通咨询",
      risk: result.risk_level || "低风险",
      provider: result.provider || "DeepSeek",
      status: result.review_required ? "需人工确认" : "可自动发送",
      reply: result.reply || "未生成回复",
    });
    saveLocalState();
    toast(result.provider === "deepseek" ? "DeepSeek已生成回复建议" : "已使用本地规则生成回复");
  } catch (error) {
    toast("AI回复服务请求失败");
  }
  $("#generate-ai-reply").disabled = false;
  $("#generate-ai-reply").textContent = "生成回复建议";
  renderAll();
}

function approveAiReply() {
  if (!canOperate()) return;
  if (!state.aiResult) {
    toast("请先生成AI回复建议");
    return;
  }
  state.tickets.unshift({
    id: `T-${2000 + state.tickets.length + 1}`,
    platform: $("#ai-platform").value,
    buyer: "AI识别客户",
    product: $("#ai-product").value,
    type: state.aiResult.category || "AI回复确认",
    status: state.aiResult.review_required ? "待处理" : "待主管确认",
    owner: state.aiResult.review_required ? "售后主管" : "客服组",
    sla: state.aiResult.risk_level === "高风险" ? "30分钟内" : "2小时内",
    risk: state.aiResult.risk_level || "低风险",
    ai: state.aiResult.reply,
    logs: ["AI回复建议已确认", `模型：${state.aiResult.provider || "DeepSeek"}`],
  });
  saveLocalState();
  toast("AI回复建议已进入工单流转");
  state.view = "returns";
  renderAll();
}

function loadSampleMessage() {
  const sample = state.sampleMessages[state.aiSampleIndex % state.sampleMessages.length];
  state.aiSampleIndex += 1;
  $("#ai-platform").value = sample.platform;
  $("#ai-store").value = sample.store;
  $("#ai-product").value = sample.product;
  $("#ai-message").value = sample.message;
  toast("已载入AI回复样例");
}

async function importCsvOrders() {
  if (!canOperate()) return;
  try {
    const response = await fetch("/api/imports/csv", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ csv: $("#csv-input").value }),
    });
    const result = await response.json();
    if (!result.ok) {
      toast(result.message || "CSV导入失败");
      return;
    }
    state.orders = [...result.rows, ...state.orders];
    state.importBatches.unshift({
      id: `B-CSV-${state.importBatches.length + 1}`,
      source: "CSV导入",
      rows: result.count,
      success: result.count,
      failed: 0,
      status: "已完成",
    });
    saveLocalState();
    toast(`已导入 ${result.count} 条订单`);
    renderAll();
  } catch (error) {
    toast("CSV导入接口请求失败");
  }
}

function bindEvents() {
  const bindClick = (id, handler) => {
    const el = $(`#${id}`);
    if (el) el.addEventListener("click", handler);
  };

  $all(".nav-item").forEach((button) => {
    button.addEventListener("click", () => {
      state.view = button.dataset.view;
      renderAll();
    });
  });

  $all("[data-jump]").forEach((button) => {
    button.addEventListener("click", () => {
      state.view = button.dataset.jump;
      renderAll();
    });
  });

  $("#account-switch").addEventListener("change", (event) => {
    state.account = event.target.value;
    const allowed = new Set(accountViews());
    if (!allowed.has(state.view)) state.view = "overview";
    toast(`已切换到：${currentAccount().name}`);
    renderAll();
  });

  $("#platform-filter").addEventListener("change", (event) => {
    state.platform = event.target.value;
    renderAll();
  });

  $("#feedback-filter").addEventListener("click", (event) => {
    const button = event.target.closest("[data-feedback-filter]");
    if (!button) return;
    state.feedbackFilter = button.dataset.feedbackFilter;
    $all("[data-feedback-filter]").forEach((item) => item.classList.toggle("active", item === button));
    renderFeedback();
  });

  $("#simulate-feedback").addEventListener("click", () => {
    if (!canOperate()) return;
    const samples = [
      { platform: "淘宝", buyer: "新买家-01", product: "可折叠收纳置物架", score: 5, type: "satisfied", action: "引导平台评价", text: "安装简单，收纳效果好，可以晒图。" },
      { platform: "拼多多", buyer: "B***2", product: "清透防晒乳 SPF50", score: 2, type: "risk", action: "进入售后", text: "味道不喜欢，想退货。" },
      { platform: "京东", buyer: "JD_9981", product: "智能恒温电热水壶", score: 4, type: "satisfied", action: "发券复购", text: "烧水快，发票也开得快。" },
    ];
    addFeedback(samples[Math.floor(Math.random() * samples.length)]);
    toast("已模拟一条收货反馈");
    saveLocalState();
    renderAll();
  });

  bindClick("smart-sync", smartSync);
  bindClick("smart-triage", smartTriage);
  bindClick("smart-reply", smartReply);
  bindClick("smart-report", smartReport);
  bindClick("smart-run", smartRun);
  bindClick("smart-run-panel", smartRun);
  bindClick("generate-ai-reply", generateAiReply);
  bindClick("approve-ai-reply", approveAiReply);
  bindClick("load-sample-message", loadSampleMessage);
  bindClick("save-model-config", saveModelConfig);
  bindClick("reset-model-config", resetModelConfig);
  bindClick("test-model-status", () => {
    refreshAiStatus();
    toast("已检测模型服务状态");
  });

  const secretInput = $("#model-api-key");
  ["copy", "cut", "contextmenu"].forEach((eventName) => {
    secretInput.addEventListener(eventName, (event) => event.preventDefault());
  });
  bindClick("start-work", () => {
    if (!canOperate()) return;
    state.view = "returns";
    toast("已进入待处理工单");
    renderAll();
  });
  bindClick("reset-scope", () => {
    if (!canOperate()) return;
    toast("经营范围已重置为全部平台、全部店铺组");
  });
  bindClick("batch-assign", () => {
    if (!canOperate()) return;
    state.opsQueue.forEach((item) => {
      if (item.status !== "处理中") item.status = "已分派";
    });
    toast("异常队列已按负责人批量分派");
    saveLocalState();
    renderAll();
  });

  $("#import-orders").addEventListener("click", () => {
    if (!canOperate()) return;
    state.orders.unshift({ id: `O-${10030 + state.orders.length}`, platform: "抖店", product: "新款遮阳帽", buyer: "直播间买家", status: "已签收", invite: "待生成", amount: 79 });
    toast("已模拟导入一批订单");
    saveLocalState();
    renderAll();
  });

  $("#send-invites").addEventListener("click", () => {
    if (!canOperate()) return;
    state.orders.forEach((item) => { if (item.status !== "待付款") item.invite = "已发送"; });
    toast("已批量生成并发送反馈链接");
    saveLocalState();
    renderAll();
  });

  $("#load-sample-csv").addEventListener("click", () => {
    if (!canOperate()) return;
    $("#csv-input").value = sampleCsv;
    toast("已载入CSV样例");
  });

  $("#import-csv").addEventListener("click", importCsvOrders);

  $("#clear-local-data").addEventListener("click", () => {
    if (!canOperate()) return;
    localStorage.removeItem("reputation-mvp-data");
    toast("演示缓存已清空，刷新后恢复初始数据");
  });

  $("#add-ticket").addEventListener("click", () => {
    if (!canOperate()) return;
    state.tickets.unshift({ id: `T-${2000 + state.tickets.length + 1}`, platform: "微信私域", buyer: "会员-演示", product: "复购补水面膜套装", type: "人工新建", status: "待处理", owner: "未分配", sla: "4小时内", risk: "中风险", ai: "等待客服补充问题描述后生成建议", logs: ["人工新建"] });
    toast("已新增售后工单");
    saveLocalState();
    renderAll();
  });

  $("#issue-coupon").addEventListener("click", () => {
    if (!canOperate()) return;
    state.coupons[0].sent += 10;
    toast("已模拟发放10张评价返券");
    saveLocalState();
    renderAll();
  });

  $("#validate-import").addEventListener("click", () => {
    if (!canOperate()) return;
    state.importFields.forEach((item) => {
      if (item.status === "待确认") item.status = "已匹配";
    });
    state.importBatches.unshift({ id: `B-0708-0${state.importBatches.length + 1}`, source: "字段校验模拟", rows: 50, success: 50, failed: 0, status: "已完成" });
    toast("导入字段已校验通过");
    saveLocalState();
    renderAll();
  });

  $("#save-template").addEventListener("click", () => {
    if (!canOperate()) return;
    state.templates.forEach((item) => {
      if (item.status === "草稿") item.status = "启用";
    });
    toast("触达模板已保存并启用");
    saveLocalState();
    renderAll();
  });

  $("#dispatch-task").addEventListener("click", () => {
    if (!canOperate()) return;
    state.slaTasks.forEach((item) => {
      if (item.status === "待处理") item.status = "处理中";
    });
    toast("待处理任务已分派");
    saveLocalState();
    renderAll();
  });

  $("#run-compliance").addEventListener("click", () => {
    if (!canOperate()) return;
    state.compliance.forEach((item) => {
      if (item.status === "待接入") item.status = "已覆盖";
    });
    toast("合规自检已完成，平台权限仍需正式申请");
    saveLocalState();
    renderAll();
  });
}

loadLocalState();
bindEvents();
renderAll();
refreshAiStatus();
refreshIntegrationState();
