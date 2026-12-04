/* 所有内容均为本地设计样例，原型不调用业务接口。 */
const icons = {
  overview: '<rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/><rect x="14" y="14" width="7" height="7" rx="1.5"/>',
  knowledge: '<path d="M12 7v14M3 4c3-1 6 0 9 2 3-2 6-3 9-2v15c-3-1-6 0-9 2-3-2-6-3-9-2z"/>',
  products: '<path d="m12 3 9 5v9l-9 5-9-5V8zM3 8l9 5 9-5M12 13v9M7 5.8l9 5"/>',
  users: '<path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2M22 21v-2a4 4 0 0 0-3-3.9M16 3.1a4 4 0 0 1 0 7.8"/><circle cx="9" cy="7" r="4"/>',
  orders: '<rect x="5" y="4" width="14" height="18" rx="2"/><rect x="9" y="2" width="6" height="4" rx="1"/><path d="M9 11h6M9 15h6M9 19h4"/>',
  tools: '<path d="M14.7 6.3a5 5 0 0 0-6.4 6.4L2 19l3 3 6.3-6.3a5 5 0 0 0 6.4-6.4l-3 3-3-3z"/>',
  mcp: '<path d="M8 3v5M16 3v5M6 8h12v4a6 6 0 0 1-12 0zM12 18v4"/>',
  agents: '<rect x="4" y="7" width="16" height="14" rx="3"/><path d="M12 3v4M2 11v5M22 11v5M8 17h8"/><circle cx="8.5" cy="12" r=".5"/><circle cx="15.5" cy="12" r=".5"/>',
  settings: '<path d="m9 3-.5 2-2 .9-1.9-.6-2 3.4 1.4 1.6v2.4l-1.4 1.6 2 3.4 1.9-.6 2 .9L9 21h4l.5-2 2-.9 1.9.6 2-3.4-1.4-1.6v-2.4l1.4-1.6-2-3.4-1.9.6-2-.9L13 3z"/><circle cx="11" cy="12" r="3"/>',
  audit: '<path d="M8 3H5a2 2 0 0 0-2 2v11h4M8 3h11a2 2 0 0 1 2 2v16l-3-2-3 2-3-2-4 2V3M12 7h5M12 11h5M12 15h3"/>',
  search: '<circle cx="10.5" cy="10.5" r="6.5"/><path d="m16 16 5 5"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
  refresh: '<path d="M20 7v5h-5M4 17v-5h5"/><path d="M6 7a7 7 0 0 1 12-1l2 3M4 15l2 3a7 7 0 0 0 12-1"/>',
  arrow: '<path d="M5 12h14m-5-5 5 5-5 5"/>',
  chevron: '<path d="m9 5 7 7-7 7"/>',
  left: '<path d="m15 5-7 7 7 7"/>',
  sort: '<path d="M8 4v16m-4-4 4 4 4-4M16 20V4m-4 4 4-4 4 4"/>',
  grid: '<rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/><rect x="14" y="14" width="7" height="7" rx="1"/>',
  list: '<path d="M8 6h13M8 12h13M8 18h13M3 6h.01M3 12h.01M3 18h.01"/>',
  help: '<circle cx="12" cy="12" r="9"/><path d="M9.1 9a3 3 0 0 1 5.8 1c0 2-3 2-3 4M12 17h.01"/>',
  close: '<path d="m6 6 12 12M6 18 18 6"/>',
  menu: '<path d="M4 6h16M4 12h16M4 18h16"/>',
  shield: '<path d="m12 2 8 4v6c0 5-8 10-8 10S4 17 4 12V6zM8 12l3 3 5-6"/>',
  check: '<path d="m5 12 4 4L19 6"/>',
  file: '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8zM14 2v6h6M8 13h8M8 17h6"/>',
  empty: '<path d="m3 8 4-5h10l4 5v12H3zM3 9h5l2 4h4l2-4h5"/>',
  upload: '<path d="M12 16V3m-5 5 5-5 5 5M4 16v5h16v-5"/>',
  download: '<path d="M12 3v13m-5-5 5 5 5-5M4 17v4h16v-4"/>',
  globe: '<circle cx="12" cy="12" r="9"/><ellipse cx="12" cy="12" rx="4" ry="9"/><path d="M3 12h18"/>',
  key: '<circle cx="8" cy="8" r="5"/><path d="m12 12 9 9m-4-4 3-3m-7-1 3-3"/>',
  spark: '<path d="m12 3 2.5 6.5L21 12l-6.5 2.5L12 21l-2.5-6.5L3 12l6.5-2.5z"/>',
  clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
};
const icon = (name, className = '') => `<svg class="${className}" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${icons[name] || icons.file}</svg>`;
const escapeHtml = value => String(value ?? '').replace(/[&<>"']/g, character => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[character]);
const badge = (label, tone = '') => `<span class="badge ${tone}">${tone === 'success' || tone === 'warning' || tone === 'danger' ? '<span class="tiny-dot"></span>' : ''}${escapeHtml(label)}</span>`;
const identity = (name, subtitle, index = 0) => `<div class="identity"><span class="row-avatar tone-${index % 4}" aria-hidden="true">${escapeHtml(name.slice(0, 1).toUpperCase())}</span><div><strong>${escapeHtml(name)}</strong><small>${escapeHtml(subtitle)}</small></div></div>`;
const groups = [{ title: '工作空间', pages: ['overview'] }, { title: '业务与内容', pages: ['knowledge', 'products', 'users', 'orders'] }, { title: '能力与集成', pages: ['tools', 'mcp', 'agents'] }, { title: '系统治理', pages: ['settings', 'audit'] }];
const designs = {
  a: { title: '清爽工作台', brand: 'VERCEL INSPIRED', summary: '清晰、轻量、秩序感。让管理操作回到内容本身。', layout: '紧凑侧栏 + 轻量指标卡 + 集中式筛选与表格。页面保持充分可用宽度，减少多层大卡片嵌套。', suitable: '适合兼顾内容管理和日常运营，建议作为默认方向。', colors: ['#171717', '#666666', '#ebebeb', '#fafafa', '#ffffff'], density: '标准密度 / 65px 表格行高 / 216px 侧栏' },
  b: { title: '紧凑控制台', brand: 'LINEAR INSPIRED', summary: '深色、精确、效率优先。为高频管理操作提供更高的信息密度。', layout: '窄侧栏 + 单行状态带 + 紧凑表格。摘要不再占据大卡片，优先展示数据、连接状态和操作。', suitable: '适合工具、MCP、智能体与审计等技术运维场景。', colors: ['#0f1011', '#151617', '#292b30', '#5e6ad2', '#f7f8f8'], density: '紧凑密度 / 54px 表格行高 / 204px 侧栏' },
  c: { title: '柔和内容台', brand: 'NOTION INSPIRED', summary: '温和、有层次、更易阅读。以暖灰纸面和淡色资源卡片建立亲和感。', layout: '暖灰侧栏 + 页面图标 + 淡色摘要。知识库、智能体使用带封面的内容卡片；数据管理保留表格。', suitable: '适合知识内容维护与较低频的配置管理，阅读节奏更舒展。', colors: ['#37352f', '#5645d4', '#e6e0f5', '#f6f5f4', '#ffffff'], density: '舒展密度 / 69px 表格行高 / 228px 侧栏' },
};
const pages = {
  overview: { title: '管理概览', english: 'WORKSPACE OVERVIEW', description: '从内容到执行，在一个工作空间掌握平台运行情况。', action: '管理知识库', actionIcon: 'knowledge', tab: ['平台概况'], metrics: [['知识库', '6', '82 份文档', 'knowledge'], ['平台用户', '8', '6 个活跃账号', 'users'], ['待处理订单', '2', '需要人工跟进', 'orders'], ['智能体', '4', '已启用 3 个', 'agents']] },
  knowledge: { title: '知识库管理', english: 'KNOWLEDGE BASE', description: '集中管理出行资料，让智能体回答有据可依。', action: '新建知识库', tab: ['全部知识库', '已启用', '已停用'], count: 6, resource: true, metrics: [['知识库总数', '6', '统一管理共享资料', 'knowledge'], ['文档总数', '82', '覆盖航班、酒店与出行政策', 'file'], ['已完成索引', '79', '3 份文档处理中', 'check']], columns: ['知识库名称', '文档', '绑定智能体', '状态', '更新时间'], rows: [
    { name: '企业差旅政策', subtitle: '差旅制度与报销规范', description: '让每一次出行安排，都符合团队的差旅标准。', id: 'KB-001', documents: 18, binding: '行程规划助手', status: '已启用', date: '2026-12-04 09:30', meta: '政策 · 通用', kind: 'knowledge' },
    { name: '城市出行指南', subtitle: '目的地交通与实用信息', description: '覆盖主要目的地的交通、住宿与当地出行建议。', id: 'KB-002', documents: 24, binding: '出行主助手', status: '已启用', date: '2026-12-04 08:45', meta: '目的地 · 城市', kind: 'globe' },
    { name: '航班与退改规则', subtitle: '航班预订与退改签说明', description: '汇集航司规则、行李政策及常见退改签问题。', id: 'KB-003', documents: 12, binding: '航班助手', status: '已启用', date: '2026-12-03 17:20', meta: '航班 · 规则', kind: 'file' },
    { name: '酒店服务手册', subtitle: '酒店设施与入住须知', description: '查询合作酒店信息、入住要求和服务说明。', id: 'KB-004', documents: 16, binding: '酒店助手', status: '已启用', date: '2026-12-03 15:10', meta: '酒店 · 服务', kind: 'products' },
    { name: '用车服务指南', subtitle: '车型、用车范围与费用', description: '车辆预订、接送机安排以及常用用车规则。', id: 'KB-005', documents: 8, binding: '出行主助手', status: '已启用', date: '2026-12-02 14:35', meta: '用车 · 规则', kind: 'globe' },
    { name: '历史资料归档', subtitle: '已结束项目的参考资料', description: '留存历史制度与旧版文档，不参与当前检索。', id: 'KB-006', documents: 4, binding: '未绑定', status: '已停用', date: '2026-12-01 11:00', meta: '归档 · 只读', kind: 'file' },
  ] },
  users: { title: '用户管理', english: 'PEOPLE & ACCESS', description: '管理平台账号、角色权限，查看用户与关联订单。', action: '', tab: ['全部用户', '已启用', '已停用'], count: 8, metrics: [['平台用户', '8', '所有已注册账号', 'users'], ['启用账号', '6', '可正常访问平台', 'check'], ['管理员', '2', '拥有后台管理权限', 'shield']], columns: ['用户', '用户 ID', '账号状态', '角色', '创建时间'], rows: [
    { name: '林知远', subtitle: 'lin.zhiyuan', id: 'USR-001', status: '已启用', role: '管理员', date: '2026-12-04 09:20' },
    { name: '陈若宁', subtitle: 'chen.ruoning', id: 'USR-002', status: '已启用', role: '管理员', date: '2026-12-03 16:35' },
    { name: '周以安', subtitle: 'zhou.yian', id: 'USR-003', status: '已启用', role: '普通用户', date: '2026-12-03 14:08' },
    { name: '许闻溪', subtitle: 'xu.wenxi', id: 'USR-004', status: '已启用', role: '普通用户', date: '2026-12-02 11:42' },
    { name: '沈书言', subtitle: 'shen.shuyan', id: 'USR-005', status: '已停用', role: '普通用户', date: '2026-12-02 10:16' },
    { name: '宋清和', subtitle: 'song.qinghe', id: 'USR-006', status: '已启用', role: '普通用户', date: '2026-12-01 17:50' },
    { name: '陆景行', subtitle: 'lu.jingxing', id: 'USR-007', status: '已启用', role: '普通用户', date: '2026-12-01 15:30' },
    { name: '江亦舟', subtitle: 'jiang.yizhou', id: 'USR-008', status: '已停用', role: '普通用户', date: '2026-12-01 09:10' },
  ] },
  orders: { title: '订单管理', english: 'ORDERS & OPERATIONS', description: '统一查看航班、酒店和用车订单，跟进审批与执行状态。', action: '', tab: ['全部订单', '待审批', '已确认', '已取消'], count: 6, metrics: [['平台订单', '6', '覆盖三类出行业务', 'orders'], ['待审批', '2', '等待审批结果', 'clock'], ['已确认', '3', '供应商已确认', 'check']], columns: ['订单', '用户', '业务类型', '订单金额', '订单状态', '创建时间'], rows: [
    { name: '上海 → 北京', subtitle: 'ORD-20261204-001', id: 'ORD-20261204-001', user: '林知远', type: '航班', amount: 1280, status: '待审批', date: '2026-12-04 09:30' },
    { name: '杭州西溪酒店 · 2 晚', subtitle: 'ORD-20261204-002', id: 'ORD-20261204-002', user: '周以安', type: '酒店', amount: 1580, status: '已确认', date: '2026-12-04 09:15' },
    { name: '上海虹桥 · 接机', subtitle: 'ORD-20261203-003', id: 'ORD-20261203-003', user: '许闻溪', type: '租车', amount: 260, status: '已确认', date: '2026-12-03 16:40' },
    { name: '深圳 → 成都', subtitle: 'ORD-20261203-004', id: 'ORD-20261203-004', user: '陈若宁', type: '航班', amount: 980, status: '待审批', date: '2026-12-03 14:20' },
    { name: '北京国贸酒店 · 1 晚', subtitle: 'ORD-20261202-005', id: 'ORD-20261202-005', user: '宋清和', type: '酒店', amount: 760, status: '已确认', date: '2026-12-02 11:05' },
    { name: '广州白云 · 送机', subtitle: 'ORD-20261202-006', id: 'ORD-20261202-006', user: '林知远', type: '租车', amount: 190, status: '已取消', date: '2026-12-02 10:15' },
  ] },
  tools: { title: '工具管理', english: 'TOOLS & CAPABILITIES', description: '管理内置与 MCP 工具，统一查看能力、绑定和审批策略。', action: '', tab: ['全部工具', '内置工具', 'MCP 工具'], count: 6, metrics: [['工具总数', '6', '已注册可用能力', 'tools'], ['已启用', '5', '已授权智能体调用', 'check'], ['需要审批', '2', '执行前需人工确认', 'shield']], columns: ['工具名称', '来源', '绑定智能体', '审批策略', '状态'], rows: [
    { name: '航班搜索', subtitle: 'search_flights', id: 'TL-001', source: '内置工具', binding: '航班助手', policy: '自动执行', status: '已启用', description: '检索航班时刻、价格与余票信息。' },
    { name: '酒店搜索', subtitle: 'search_hotels', id: 'TL-002', source: '内置工具', binding: '酒店助手', policy: '自动执行', status: '已启用', description: '按城市、日期和预算查询酒店。' },
    { name: '创建预订', subtitle: 'create_booking', id: 'TL-003', source: '内置工具', binding: '出行主助手', policy: '人工审批', status: '已启用', description: '提交航班、酒店或用车预订。' },
    { name: '知识检索', subtitle: 'search_knowledge', id: 'TL-004', source: '内置工具', binding: '全部智能体', policy: '自动执行', status: '已启用', description: '从已索引资料中检索相关内容。' },
    { name: '飞书审批', subtitle: 'feishu_approval', id: 'TL-005', source: 'MCP 工具', binding: '出行主助手', policy: '人工审批', status: '已启用', description: '发起企业飞书审批流程。' },
    { name: '目的地天气', subtitle: 'destination_weather', id: 'TL-006', source: 'MCP 工具', binding: '未绑定', policy: '自动执行', status: '已停用', description: '查询目的地的天气与出行提示。' },
  ] },
  mcp: { title: 'MCP 服务', english: 'CONNECTIONS & MCP', description: '连接外部能力，检查服务状态并发现可用工具。', action: '新增连接', tab: ['全部连接', '连接正常', '需要检查'], count: 3, resource: true, metrics: [['服务连接', '3', '已配置的外部服务', 'mcp'], ['连接正常', '2', '示例检查结果', 'check'], ['需要检查', '1', '凭据已过期', 'help']], columns: ['服务名称', '传输协议', '可用工具', '连接状态', '最近检查'], rows: [
    { name: '飞书服务', subtitle: 'feishu-mcp', id: 'MCP-001', description: '审批、消息与组织信息，为出行流程提供企业协作能力。', protocol: 'Streamable HTTP', documents: 5, binding: '出行主助手', status: '连接正常', date: '2026-12-04 09:30', meta: 'Streamable HTTP', kind: 'mcp' },
    { name: '出行数据服务', subtitle: 'travel-data', id: 'MCP-002', description: '连接航班、酒店及目的地服务，补充实时出行信息。', protocol: 'Streamable HTTP', documents: 8, binding: '航班助手', status: '连接正常', date: '2026-12-04 09:28', meta: 'Streamable HTTP', kind: 'globe' },
    { name: '天气服务', subtitle: 'weather-mcp', id: 'MCP-003', description: '提供目的地天气与预警。请更新凭据后重新测试连接。', protocol: 'SSE', documents: 2, binding: '未绑定', status: '需要检查', date: '2026-12-04 09:25', meta: 'SSE · 凭据过期', kind: 'globe' },
  ] },
  agents: { title: '智能体管理', english: 'AGENTS & ORCHESTRATION', description: '为出行团队配置专业助手，连接模型、知识与工具。', action: '', tab: ['全部智能体', '主助手', '业务子助手'], count: 4, resource: true, metrics: [['智能体总数', '4', '1 个主助手 · 3 个子助手', 'agents'], ['已启用', '3', '可参与会话与任务', 'check'], ['已停用', '1', '保留配置，暂停调用', 'clock']], columns: ['智能体', '类型', '模型服务', '绑定工具', '状态'], rows: [
    { name: '出行主助手', subtitle: 'travel-coordinator', id: 'AG-001', description: '理解出行需求，协调专业助手，串联完整预订流程。', category: '主助手', model: '默认模型服务', documents: 6, binding: '3 个知识库', status: '已启用', meta: '主助手 · 协调编排', kind: 'spark' },
    { name: '航班助手', subtitle: 'flight-assistant', id: 'AG-002', description: '搜索合适航班，解读票规并协助处理预订与退改。', category: '业务子助手', model: '默认模型服务', documents: 3, binding: '2 个知识库', status: '已启用', meta: '业务子助手 · 航班', kind: 'agents' },
    { name: '酒店助手', subtitle: 'hotel-assistant', id: 'AG-003', description: '结合目的地、预算与差旅政策，匹配合适住宿。', category: '业务子助手', model: '默认模型服务', documents: 2, binding: '2 个知识库', status: '已启用', meta: '业务子助手 · 酒店', kind: 'agents' },
    { name: '用车助手', subtitle: 'car-assistant', id: 'AG-004', description: '处理接送机与城市用车需求，提供车型和费用建议。', category: '业务子助手', model: '默认模型服务', documents: 2, binding: '1 个知识库', status: '已停用', meta: '业务子助手 · 用车', kind: 'agents' },
  ] },
  settings: { title: '系统配置', english: 'SETTINGS & INTEGRATIONS', description: '集中管理模型服务、企业审批与外部集成配置。', action: '新增配置', tab: ['模型服务', '飞书审批', '外部集成'] },
  audit: { title: '审计日志', english: 'AUDIT & GOVERNANCE', description: '追踪平台关键操作，查看变更记录与执行结果。', action: '', tab: ['全部事件', '执行成功', '执行失败'], count: 6, metrics: [['审计事件', '6', '本次示例数据', 'audit'], ['执行成功', '5', '操作已完成', 'check'], ['执行失败', '1', '建议查看错误详情', 'help']], columns: ['事件', '操作者', '对象类型', '执行结果', '发生时间'], rows: [
    { name: '更新知识库配置', subtitle: 'knowledge.update', id: 'EVT-006', user: '林知远', type: '知识库', status: '执行成功', date: '2026-12-04 09:32' },
    { name: '上传差旅政策文档', subtitle: 'document.upload', id: 'EVT-005', user: '陈若宁', type: '文档', status: '执行成功', date: '2026-12-04 09:25' },
    { name: '测试天气服务连接', subtitle: 'mcp.test', id: 'EVT-004', user: '林知远', type: 'MCP 服务', status: '执行失败', date: '2026-12-04 09:20', error: '示例错误：凭据已过期。请更新连接凭据后重新测试。' },
    { name: '调整工具审批策略', subtitle: 'tool.update', id: 'EVT-003', user: '陈若宁', type: '工具', status: '执行成功', date: '2026-12-04 09:10' },
    { name: '更新用户角色', subtitle: 'user.update', id: 'EVT-002', user: '林知远', type: '用户', status: '执行成功', date: '2026-12-03 17:45' },
    { name: '更新智能体提示词', subtitle: 'agent.update', id: 'EVT-001', user: '林知远', type: '智能体', status: '执行成功', date: '2026-12-03 16:30' },
  ] },
  products: { title: '产品管理', english: 'PRODUCT IMPORT', description: '导入航班、酒店与租车资料，先校验，再确认入库。', action: '', tab: ['批量导入'] },
};
const params = new URLSearchParams(location.search);
const state = { design: Object.hasOwn(designs, params.get('design')) ? params.get('design') : 'a', page: Object.hasOwn(pages, params.get('page')) ? params.get('page') : 'users', tab: 0, query: '', status: '', role: '', empty: false, view: '', sort: false, number: 1 };
const pageSize = 6;
let toastTimer;
const getView = () => state.view || (state.design === 'b' ? 'list' : 'grid');
const toneFor = status => ['已启用', '已确认', '连接正常', '执行成功'].includes(status) ? 'success' : ['待审批', '需要检查'].includes(status) ? 'warning' : status === '执行失败' ? 'danger' : '';
const filteredRows = () => {
  let rows = [...(pages[state.page].rows || [])];
  const currentTab = pages[state.page].tab[state.tab];
  if (state.tab > 0) rows = rows.filter(row => [row.status, row.source, row.category].includes(currentTab));
  if (state.query) rows = rows.filter(row => Object.values(row).some(value => String(value).toLowerCase().includes(state.query.toLowerCase())));
  if (state.status) rows = rows.filter(row => row.status === state.status);
  if (state.role) rows = rows.filter(row => row.role === state.role);
  if (state.sort) rows.sort((first, second) => first.name.localeCompare(second.name, 'zh-CN'));
  return state.empty ? [] : rows;
};
function updateUrl() {
  const url = new URL(location.href);
  url.searchParams.set('design', state.design);
  url.searchParams.set('page', state.page);
  history.replaceState(null, '', url);
}
function renderNavigation() {
  document.getElementById('navigation').innerHTML = groups.map(group => `<div class="nav-group"><div class="nav-group-label">${group.title}</div>${group.pages.map(key => `<a href="?design=${state.design}&page=${key}" class="nav-link" data-page="${key}" ${state.page === key ? 'aria-current="page"' : ''}>${icon(key)}<span>${pages[key].title}</span>${pages[key].count ? `<span class="nav-count">${pages[key].count.toString().padStart(2, '0')}</span>` : ''}</a>`).join('')}</div>`).join('');
}
function metricCards() {
  const metrics = pages[state.page].metrics;
  return !metrics ? '' : `<section class="metric-grid ${metrics.length === 4 ? 'four' : ''}" aria-label="${pages[state.page].title}示例摘要">${metrics.map(([label, value, description, name]) => `<div class="metric-card"><div><p class="metric-label">${label}</p><div class="metric-line"><strong class="metric-value">${value}</strong><span class="metric-description">${description}</span></div></div><span class="metric-icon">${icon(name)}</span></div>`).join('')}</section>`;
}
function pageHeader() {
  const page = pages[state.page];
  return `<header class="page-header"><div class="title-group"><span class="page-icon">${icon(state.page)}</span><div><span class="eyebrow">${page.english}</span><h1>${page.title}${page.count ? `<span class="title-count">${page.count}</span>` : ''}</h1><p class="page-description">${page.description}</p></div></div><div class="header-actions">${state.page !== 'products' ? `<button class="button ${page.action ? '' : 'ghost'}" data-action="refresh">${icon('refresh')}<span>刷新数据</span></button>` : ''}${page.action ? `<button class="button primary" data-action="${state.page === 'overview' ? 'go-knowledge' : 'create'}">${icon(page.actionIcon || 'plus')}${page.action}</button>` : `<button class="button" data-action="empty" aria-pressed="${state.empty}">${icon(state.empty ? 'list' : 'empty')}<span>${state.empty ? '恢复示例' : '查看空状态'}</span></button>`}</div></header>`;
}
function panelTabs() {
  const page = pages[state.page];
  return `<div class="panel-tabs" role="group" aria-label="${page.title}分类">${page.tab.map((tab, index) => { const count = !page.rows ? 0 : index === 0 ? page.rows.length : page.rows.filter(row => [row.status, row.source, row.category].includes(tab)).length; return `<button class="panel-tab" data-tab="${index}" aria-pressed="${state.tab === index}">${tab}${count ? `<span class="tab-count">${count}</span>` : ''}</button>`; }).join('')}</div>`;
}
function filterToolbar() {
  const page = pages[state.page];
  const statuses = [...new Set(page.rows.map(row => row.status))];
  return `<div class="panel-toolbar"><form class="filter-form" id="filter-form" role="search" aria-label="筛选${page.title}"><label class="search-field">${icon('search')}<span class="sr-only">搜索${page.title}</span><input type="search" name="query" placeholder="${state.page === 'users' ? '搜索用户姓名、账号或 ID…' : '搜索名称、关键词或 ID…'}" value="${escapeHtml(state.query)}" autocomplete="off" /></label><label class="select-field"><span class="sr-only">状态</span><select name="status" aria-label="状态"><option value="">全部状态</option>${statuses.map(status => `<option ${state.status === status ? 'selected' : ''}>${status}</option>`).join('')}</select></label>${state.page === 'users' ? `<label class="select-field"><span class="sr-only">角色</span><select name="role" aria-label="角色"><option value="">全部角色</option>${['管理员', '普通用户'].map(role => `<option ${state.role === role ? 'selected' : ''}>${role}</option>`).join('')}</select></label>` : ''}<button class="button" type="submit">${icon('search')}<span>查询</span></button></form><div class="toolbar-actions">${page.resource ? `<button class="button ghost compact" data-action="empty" aria-pressed="${state.empty}">${state.empty ? '恢复示例' : '空状态'}</button><div class="view-switch" role="group" aria-label="展示方式"><button type="button" class="icon-button" data-view="grid" aria-label="卡片视图" aria-pressed="${getView() === 'grid'}">${icon('grid')}</button><button type="button" class="icon-button" data-view="list" aria-label="列表视图" aria-pressed="${getView() === 'list'}">${icon('list')}</button></div>` : `<button class="button ghost compact" data-action="reset">重置筛选</button>`}</div></div>`;
}
function rowValues(row, index) {
  const status = badge(row.status, toneFor(row.status));
  const name = identity(row.name, row.subtitle, index);
  const date = `<span class="date-time">${escapeHtml(row.date)}</span>`;
  if (state.page === 'users') return [name, `<span class="mono secondary-text">${row.id}</span>`, status, badge(row.role, row.role === '管理员' ? 'purple' : ''), date];
  if (state.page === 'knowledge') return [name, `<span class="secondary-text">${row.documents} 份文档</span>`, `<span class="secondary-text">${row.binding}</span>`, status, date];
  if (state.page === 'orders') return [name, escapeHtml(row.user), badge(row.type), `<span class="mono">${new Intl.NumberFormat('zh-CN', { style: 'currency', currency: 'CNY' }).format(row.amount)}</span>`, status, date];
  if (state.page === 'tools') return [name, badge(row.source), `<span class="secondary-text">${row.binding}</span>`, badge(row.policy, row.policy === '人工审批' ? 'warning' : ''), status];
  if (state.page === 'mcp') return [name, `<span class="mono secondary-text">${row.protocol}</span>`, `${row.documents} 个工具`, status, date];
  if (state.page === 'agents') return [name, badge(row.category, row.category === '主助手' ? 'purple' : ''), `<span class="secondary-text">${row.model}</span>`, `${row.documents} 个工具`, status];
  return [name, escapeHtml(row.user), badge(row.type), status, date];
}
function tableView(rows) {
  const page = pages[state.page];
  return `<div class="table-scroll" tabindex="0" role="region" aria-label="${page.title}示例表格，可横向滚动"><table><caption class="sr-only">${page.title}示例数据</caption><thead><tr>${page.columns.map((column, index) => `<th scope="col" ${index === 0 ? `aria-sort="${state.sort ? 'ascending' : 'none'}"` : ''}>${index === 0 ? `<button class="sort-button" data-action="sort" aria-label="按名称${state.sort ? '恢复默认顺序' : '升序排列'}">${column}${icon('sort')}</button>` : column}</th>`).join('')}<th scope="col">操作</th></tr></thead><tbody>${rows.map((row, index) => `<tr>${rowValues(row, index).map(value => `<td>${value}</td>`).join('')}<td><button class="row-link" data-detail="${row.id}" aria-label="查看${escapeHtml(row.name)}详情">详情 ${icon('arrow')}</button></td></tr>`).join('')}</tbody></table></div>`;
}
function gridView(rows) {
  return `<div class="resource-grid">${rows.map(row => `<article class="resource-card"><div class="resource-cover">${icon(row.kind)}<span>${state.page === 'knowledge' ? 'KNOWLEDGE' : state.page.toUpperCase()}</span></div><div class="resource-body"><div class="resource-card-top"><span class="resource-icon">${icon(row.kind)}</span>${badge(row.status, toneFor(row.status))}</div><h2>${escapeHtml(row.name)}</h2><p class="resource-description">${escapeHtml(row.description)}</p><div class="resource-meta">${icon(state.page === 'knowledge' ? 'file' : 'tools')}<span>${row.documents} ${state.page === 'knowledge' ? '份文档' : '个工具'}</span><span>·</span><span>${escapeHtml(state.design === 'c' ? row.meta : row.binding)}</span><button class="row-link" data-detail="${row.id}" aria-label="查看${escapeHtml(row.name)}详情">管理 ${icon('arrow')}</button></div></div></article>`).join('')}</div>`;
}
function emptyView() {
  const filtered = state.query || state.status || state.role || state.tab;
  return `<div class="empty-state"><div class="empty-icon">${icon(filtered ? 'search' : 'empty')}</div><h2>${filtered ? '没有找到匹配的结果' : `这里还没有${pages[state.page].title.replace('管理', '').replace('审计日志', '操作记录')}`}</h2><p>${filtered ? '试试其他关键词，或清除筛选条件后重新查看。' : '内容会在这里有序呈现。从第一条记录开始建立你的工作空间。'}</p><button class="button ${pages[state.page].action && !filtered ? 'primary' : ''}" data-action="${pages[state.page].action && !filtered ? 'create' : 'reset'}">${icon(filtered ? 'refresh' : 'plus')}${filtered ? '清除筛选条件' : pages[state.page].action || '显示示例数据'}</button></div>`;
}
function tableFooter(total) {
  const maxPage = Math.max(1, Math.ceil(total / pageSize));
  return `<div class="table-footer"><span class="secondary-text">${total ? `显示 ${(state.number - 1) * pageSize + 1}–${Math.min(state.number * pageSize, total)} 条` : '暂无记录'}<span aria-hidden="true"> / </span>共 ${total} 条记录</span><div class="pagination"><span class="total-label">每页 ${pageSize} 条</span><button class="icon-button" data-pagination="-1" aria-label="上一页" ${state.number <= 1 ? 'disabled' : ''}>${icon('left')}</button><span class="page-number">${state.number}</span><span>/ ${maxPage}</span><button class="icon-button" data-pagination="1" aria-label="下一页" ${state.number >= maxPage ? 'disabled' : ''}>${icon('chevron')}</button></div></div>`;
}
function usersSupplement() {
  return `<div class="lower-grid"><section class="small-panel"><div class="small-panel-heading"><h2>角色与权限</h2><span>示例角色分布</span></div><div class="role-list"><div class="role-item">${icon('shield')}管理员<strong>2</strong></div><div class="role-item">${icon('users')}普通用户<strong>6</strong></div></div></section><section class="small-panel"><div class="small-panel-heading"><h2>最近账户动态</h2><span>12 月 4 日</span></div><div class="activity-line"><span class="tiny-dot"></span><span>林知远的账号已启用</span><time>09:20</time></div><div class="activity-line"><span class="tiny-dot"></span><span>陈若宁被设为管理员</span><time>09:05</time></div></section></div>`;
}
function listPage() {
  const rows = filteredRows();
  const paginated = rows.slice((state.number - 1) * pageSize, state.number * pageSize);
  const callouts = { knowledge: ['knowledge', '让资料成为可用的知识', '上传文档后，在详情中查看解析与索引状态。'], mcp: ['mcp', '连接状态以最近一次检查为准', '请在详情中测试连接、发现工具或更新凭据。'], agents: ['agents', '从一个清晰的职责开始', '在详情中调整提示词、模型、工具与知识库绑定。'], tools: ['shield', '让自动化保持可控', '涉及下单等关键操作的工具，建议保留人工审批。'], orders: ['orders', '每一步执行都有记录', '打开订单详情可查看变更申请与供应商执行记录。'], audit: ['shield', '为每次变更保留上下文', '查看事件详情，定位操作者、目标对象与错误原因。'] };
  const note = callouts[state.page];
  return `<section class="content-panel" aria-label="${pages[state.page].title}内容">${panelTabs()}${filterToolbar()}${rows.length ? pages[state.page].resource && getView() === 'grid' ? gridView(paginated) : tableView(paginated) : emptyView()}${tableFooter(rows.length)}</section>${state.page === 'users' ? usersSupplement() : `<div class="page-callout">${icon(note[0])}<span><strong>${note[1]}</strong> <span>${note[2]}</span></span></div>`}`;
}
function overviewPage() {
  return `<div class="overview-grid"><section class="small-panel"><div class="section-heading"><h2>待办与关注</h2><span>示例工作清单</span></div>${[['orders', '2 笔订单等待审批', '查看订单状态与当前审批进度', 'orders'], ['file', '3 份文档正在建立索引', '查看文档解析与向量索引状态', 'knowledge'], ['mcp', '1 个服务连接需要检查', '天气服务凭据过期，建议重新配置', 'mcp']].map(([name, title, text, page]) => `<div class="task-row"><span class="task-icon">${icon(name)}</span><div><strong>${title}</strong><small>${text}</small></div><button class="button compact" data-page="${page}">处理 ${icon('arrow')}</button></div>`).join('')}</section><section class="small-panel"><div class="section-heading"><h2>服务检查</h2><span>示例快照 · 09:30</span></div>${[['默认模型服务', '连接正常'], ['飞书审批', '连接正常'], ['出行数据服务', '连接正常'], ['天气服务', '需要检查']].map(([title, status]) => `<div class="service-row"><span>${title}</span>${badge(status, toneFor(status))}</div>`).join('')}</section></div><div style="margin-top:26px" class="section-heading"><h2>工作空间</h2><span>从常用模块开始</span></div><div class="quick-links">${['knowledge', 'products', 'users', 'tools', 'mcp', 'agents'].map(page => `<button class="quick-card" data-page="${page}">${icon(page)}<span><strong>${pages[page].title}</strong><small>${({ knowledge: '文档、检索与共享知识', products: '导入并校验出行产品', users: '账号与角色权限', tools: '工具能力与审批策略', mcp: '服务连接与工具发现', agents: '提示词、模型与绑定' })[page]}</small></span></button>`).join('')}</div>`;
}
function productsPage() {
  return `<div class="import-layout"><section class="content-panel import-panel"><h2>导入产品资料</h2><div class="import-steps"><span class="import-step active"><span class="step-number">1</span>选择文件</span><span class="import-step"><span class="step-number">2</span>预校验</span><span class="import-step"><span class="step-number">3</span>确认入库</span></div>${state.empty ? `<div class="empty-state"><div class="empty-icon">${icon('products')}</div><h2>准备好你的产品资料</h2><p>使用标准 Excel 模板，分表填写航班、酒店与租车资料。</p><button class="button" data-action="empty">${icon('refresh')}返回上传区</button></div>` : `<div class="upload-area">${icon('upload')}<strong>选择要导入的产品 Excel</strong><p>先预览校验结果，确认后再写入产品库</p><button class="button primary" data-action="import">${icon('plus')}选择 Excel 文件</button></div>`}<div class="page-callout">${icon('shield')}<span>预校验阶段不会写入产品数据，已有产品编码将按规则更新。</span></div></section><section class="content-panel import-panel"><h2>开始前，准备好这些</h2><ul class="import-notes"><li>使用标准模板，保留表头与工作表名称</li><li>按航班、酒店、租车分别填写</li><li>产品编码用于识别新增或更新</li><li>修正校验问题后，再确认入库</li></ul><div class="template-link">${icon('file')}<div>产品导入模板<small>Excel · 航班 / 酒店 / 租车</small></div><a class="icon-button" href="../product-import-template.xlsx" download aria-label="下载现有产品导入模板">${icon('download')}</a></div><div class="drawer-note">原型展示现有导入流程的布局。模板链接指向项目现有文件，其余操作仅演示。</div></section></div>`;
}
function settingsPage() {
  const configurations = [
    { title: '模型服务', icon: 'spark', description: '统一配置智能体使用的模型、访问地址与凭据。', rows: [['默认模型服务', '用于出行主助手及业务子助手', '已启用'], ['备用模型服务', '为特定任务保留的备选配置', '已停用']] },
    { title: '飞书审批', icon: 'shield', description: '将关键出行业务接入企业审批流程。', rows: [['差旅预订审批', '已配置审批定义与申请人字段', '已启用']] },
    { title: '外部集成', icon: 'mcp', description: '集中维护外部服务的地址、配置与访问凭据。', rows: [['出行供应商', '航班、酒店及租车供应商服务', '已启用'], ['通知服务', '预订进展与执行结果通知', '已启用']] },
  ];
  const config = configurations[state.tab];
  return `<section class="content-panel"><div class="settings-layout"><nav class="settings-nav" aria-label="配置类别">${configurations.map((item, index) => `<button data-tab="${index}" aria-pressed="${state.tab === index}">${icon(item.icon)}${item.title}</button>`).join('')}</nav><div class="settings-body"><h2>${config.title}</h2><p class="settings-description">${config.description}</p>${config.rows.map(([title, description, status]) => `<div class="config-row"><span class="resource-icon">${icon(config.icon)}</span><div><strong>${title}</strong><p>${description}</p></div>${badge(status, toneFor(status))}<button class="button compact" data-config="${title}">配置 ${icon('arrow')}</button></div>`).join('')}<div class="page-callout">${icon('key')}<span>访问密钥保存后不回显。编辑时留空可保留现有凭据。</span></div></div></div></section>`;
}
function render(focusMain = false) {
  document.documentElement.dataset.design = state.design;
  document.title = `${designs[state.design].title} · ${pages[state.page].title} · 行序设计提案`;
  document.querySelectorAll('.design-switch button').forEach(button => button.setAttribute('aria-pressed', String(button.dataset.design === state.design)));
  document.getElementById('breadcrumb-name').textContent = pages[state.page].title;
  document.getElementById('breadcrumb-icon').innerHTML = icon(state.page);
  document.getElementById('design-credit').textContent = `${state.design.toUpperCase()} / ${designs[state.design].brand}`;
  renderNavigation();
  const main = document.getElementById('main');
  main.innerHTML = `${pageHeader()}${metricCards()}${state.page === 'overview' ? overviewPage() : state.page === 'products' ? productsPage() : state.page === 'settings' ? settingsPage() : listPage()}`;
  updateUrl();
  if (focusMain) main.focus({ preventScroll: true });
}
function navigate(page) {
  if (!Object.hasOwn(pages, page)) return;
  Object.assign(state, { page, tab: 0, query: '', status: '', role: '', empty: false, view: '', number: 1, sort: false });
  setMenu(false);
  render(true);
  window.scrollTo({ top: 0 });
}
function setMenu(open) {
  const isMobile = window.matchMedia('(max-width:760px)').matches;
  document.getElementById('sidebar').classList.toggle('is-open', open);
  document.getElementById('sidebar').inert = !open && isMobile;
  document.querySelector('.main-shell').inert = open && isMobile;
  document.querySelector('.studio-bar').inert = open && isMobile;
  if (open && isMobile) {
    document.getElementById('sidebar').setAttribute('role', 'dialog');
    document.getElementById('sidebar').setAttribute('aria-modal', 'true');
  } else {
    document.getElementById('sidebar').removeAttribute('role');
    document.getElementById('sidebar').removeAttribute('aria-modal');
  }
  document.getElementById('menu-scrim').classList.toggle('is-open', open);
  document.getElementById('open-menu').setAttribute('aria-expanded', String(open));
  if (open) document.getElementById('close-menu').focus();
}
function showToast(message) {
  clearTimeout(toastTimer);
  const toast = document.getElementById('toast');
  const dialog = document.getElementById('detail-dialog');
  (dialog.open ? dialog : document.body).append(toast);
  toast.hidden = false;
  toast.textContent = message;
  toastTimer = setTimeout(() => { toast.hidden = true; }, 4500);
}
function openDialog(content) {
  document.getElementById('dialog-content').innerHTML = content;
  const dialog = document.getElementById('detail-dialog');
  if (!dialog.open) dialog.showModal();
}
function detailFields(row) {
  const fields = [['记录 ID', row.id], ['状态', row.status], ['角色', row.role], ['业务类型', row.type], ['模型服务', row.model], ['审批策略', row.policy], ['绑定智能体', row.binding], ['文档数', row.documents && state.page === 'knowledge' ? `${row.documents} 份` : ''], ['绑定工具', row.documents && state.page !== 'knowledge' ? `${row.documents} 个` : ''], ['创建 / 更新时间', row.date], ['错误原因', row.error]];
  return fields.filter(([, value]) => value).map(([label, value]) => `<div class="detail-field"><dt>${label}</dt><dd>${label === '状态' ? badge(value, toneFor(value)) : escapeHtml(value)}</dd></div>`).join('');
}
function showDetail(id) {
  const row = pages[state.page].rows.find(item => item.id === id);
  if (!row) return;
  openDialog(`<h2 id="dialog-title">${state.page === 'users' ? '用户详情' : `${pages[state.page].title.replace('管理', '')}详情`}</h2><p class="drawer-intro">在当前页面查看上下文，不打断正在进行的管理工作。</p><div class="detail-identity"><span class="row-avatar">${escapeHtml(row.name[0])}</span><div><strong>${escapeHtml(row.name)}</strong><small>${escapeHtml(row.subtitle)}</small></div></div>${row.description ? `<p class="drawer-intro">${escapeHtml(row.description)}</p>` : ''}<dl class="detail-fields">${detailFields(row)}</dl>${state.page === 'users' ? `<div class="design-note"><h3>关联订单</h3><p>上海 → 北京 · 航班预订</p><p>ORD-DEMO-001 ${badge('待审批', 'warning')}</p></div>` : ''}<div class="drawer-note">这是交互设计原型，当前记录为示例数据。正式实现将沿用现有接口、权限校验和业务逻辑。</div>`);
}
function showCreate() {
  const title = pages[state.page].action;
  const label = state.page === 'knowledge' ? '知识库名称' : state.page === 'mcp' ? '连接名称' : '配置名称';
  openDialog(`<h2 id="dialog-title">${title}</h2><p class="drawer-intro">用清晰的分组和必要字段完成配置。</p><form class="drawer-form" id="preview-form"><label class="form-field">${label}<input name="name" required maxlength="80" placeholder="请输入${label}" /></label>${state.page === 'mcp' ? '<label class="form-field">服务 URL<input name="url" type="url" required placeholder="https://example.com/mcp" /></label><label class="form-field">传输协议<select name="protocol"><option>Streamable HTTP</option><option>SSE</option></select></label>' : '<label class="form-field">描述<textarea name="description" placeholder="简要说明用途与适用范围"></textarea></label>'}<div class="drawer-note">此表单仅演示布局、焦点与输入校验，不会创建资源或提交数据。</div><div class="drawer-actions"><button class="button primary" type="submit">预览提交反馈</button><button class="button" type="button" data-action="close">取消</button></div></form>`);
}
function showAbout() {
  const design = designs[state.design];
  openDialog(`<h2 id="dialog-title">${state.design.toUpperCase()} · ${design.title}</h2><p class="drawer-intro">${design.summary}</p><div class="swatch-row" aria-label="方案配色">${design.colors.map(color => `<span class="swatch" style="background:${color}" title="${color}"></span>`).join('')}</div><div class="design-note"><h3>信息编排</h3><p>${design.layout}</p></div><div class="design-note"><h3>适用场景</h3><p>${design.suitable}</p></div><div class="design-note"><h3>桌面基础规格</h3><p>${design.density}</p><p>系统中文字体 · 4/8px 间距体系 · 键盘焦点 · 按需详情抽屉</p></div><div class="design-note"><h3>如何比较</h3><p>顶部切换 A / B / C；左侧查看全部 10 个模块。可以搜索、筛选、翻页、切换卡片与表格、查看空状态和详情。URL 保留所选方案与页面，刷新后仍可继续查看。</p></div><div class="drawer-note">参考 awesome-design-md 的本地品牌分析快照，以及 ui-ux-pro-max 的后台信息密度与可访问性规则。品牌字体不可用时采用系统字体，尺寸已针对管理端适配；不是官方品牌规范。</div>`);
}
document.addEventListener('click', event => {
  const button = event.target.closest('button, a[data-page]');
  if (!button || button.disabled) return;
  if (button.dataset.design) {
    state.design = button.dataset.design;
    state.view = '';
    render();
    return;
  }
  if (button.dataset.page) { event.preventDefault(); navigate(button.dataset.page); return; }
  if (button.dataset.tab !== undefined) { state.tab = Number(button.dataset.tab); state.number = 1; render(); return; }
  if (button.dataset.view) { state.view = button.dataset.view; render(); return; }
  if (button.dataset.detail) { showDetail(button.dataset.detail); return; }
  if (button.dataset.pagination) { state.number += Number(button.dataset.pagination); render(); return; }
  if (button.dataset.config) {
    openDialog(`<h2 id="dialog-title">${escapeHtml(button.dataset.config)}</h2><p class="drawer-intro">将配置集中放在抽屉中，减少页面上长期展开的表单。</p><form class="drawer-form" id="preview-form"><label class="form-field">配置名称<input value="${escapeHtml(button.dataset.config)}" name="name" required /></label><label class="form-field">服务 URL<input type="url" name="url" placeholder="https://example.com/api" /></label><label class="form-field">新访问密钥<input type="password" name="secret" placeholder="留空保留现有凭据" autocomplete="new-password" /></label><div class="drawer-note">原型不会读取或保存密钥，请勿填写真实凭据。</div><div class="drawer-actions"><button class="button primary" type="submit">预览保存反馈</button><button class="button" type="button" data-action="close">取消</button></div></form>`);
    return;
  }
  switch (button.dataset.action) {
    case 'refresh': showToast('原型已重新展示本地示例，未请求业务接口。'); render(); break;
    case 'empty': state.empty = !state.empty; state.number = 1; render(); break;
    case 'reset': Object.assign(state, { query: '', status: '', role: '', empty: false, tab: 0, number: 1 }); render(); break;
    case 'sort': state.sort = !state.sort; state.number = 1; render(); break;
    case 'go-knowledge': navigate('knowledge'); break;
    case 'create': showCreate(); break;
    case 'close': document.getElementById('detail-dialog').close(); break;
    case 'import': openDialog('<h2 id="dialog-title">产品预校验</h2><p class="drawer-intro">产品导入的下一步布局示例。</p><div class="import-steps"><span class="import-step">1 选择文件</span><span class="import-step active">2 预校验</span><span class="import-step">3 确认入库</span></div><div class="page-callout">' + icon('check') + '<span>示例校验结果 · 尚未写入数据库</span></div><dl class="detail-fields"><div class="detail-field"><dt>预计新增</dt><dd>24 条产品</dd></div><div class="detail-field"><dt>预计更新</dt><dd>6 条产品</dd></div><div class="detail-field"><dt>按业务分类</dt><dd>航班 12 · 酒店 10 · 租车 8</dd></div></dl><div class="drawer-note">这里只演示流程。正式上传、校验与入库保持现有实现。</div>'); break;
  }
});
document.addEventListener('submit', event => {
  if (event.target.id === 'filter-form') {
    event.preventDefault();
    const form = new FormData(event.target);
    Object.assign(state, { query: String(form.get('query') || '').trim(), status: String(form.get('status') || ''), role: String(form.get('role') || ''), number: 1, empty: false });
    render();
  }
  if (event.target.id === 'preview-form') { event.preventDefault(); showToast('已展示提交反馈。此为设计原型，数据未保存。'); }
});
document.getElementById('about-button').addEventListener('click', showAbout);
document.getElementById('help-button').innerHTML = icon('help');
document.getElementById('help-button').addEventListener('click', showAbout);
document.getElementById('open-menu').innerHTML = icon('menu');
document.getElementById('open-menu').addEventListener('click', () => setMenu(true));
document.getElementById('close-menu').addEventListener('click', () => { setMenu(false); document.getElementById('open-menu').focus(); });
document.getElementById('menu-scrim').addEventListener('click', () => setMenu(false));
document.getElementById('close-dialog').innerHTML = icon('close');
document.getElementById('close-dialog').addEventListener('click', () => document.getElementById('detail-dialog').close());
document.addEventListener('keydown', event => {
  if (!document.getElementById('sidebar').classList.contains('is-open')) return;
  if (event.key === 'Escape') { setMenu(false); document.getElementById('open-menu').focus(); }
  if (event.key === 'Tab') {
    const controls = [...document.getElementById('sidebar').querySelectorAll('button, a[href]')].filter(control => control.getClientRects().length);
    const first = controls[0];
    const last = controls[controls.length - 1];
    if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last.focus(); }
    if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first.focus(); }
  }
});
const mobileQuery = window.matchMedia('(max-width:760px)');
mobileQuery.addEventListener('change', () => setMenu(false));
setMenu(false);
render();
