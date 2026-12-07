import { ArrowRight, ArrowUpRight } from "lucide-react";
import { AdminLink } from "../../features/admin/admin-shell";
import { adminGroups, adminModules } from "../../features/admin/modules";

const quickActions = [
  { module: "orders", title: "查询订单", description: "核对订单明细、变更申请与执行记录。", action: "前往订单管理", tone: "blue" },
  { module: "products", title: "导入产品资料", description: "上传 Excel，预校验后批量入库。", action: "导入产品资料", tone: "teal" },
  { module: "audit", title: "查看操作日志", description: "追溯业务操作、配置变更与错误详情。", action: "查看审计日志", tone: "violet" },
] as const;

const moduleDescriptions = {
  products: "导入航班、酒店与租车资料，预校验后批量入库。",
  orders: "查询平台订单，核对业务明细与变更记录。",
  users: "管理账号状态、用户角色与关联订单。",
  agents: "配置智能体提示词、模型与工具绑定。",
  knowledge: "管理知识文档，查看解析进度与城市索引。",
  tools: "查看工具参数，调整绑定关系与审批策略。",
  mcp: "配置外部服务，测试连接并发现、同步工具。",
  settings: "配置模型服务、飞书审批与外部集成。",
  audit: "追踪操作事件，查看变更差异与错误详情。",
};

export default function AdminOverviewPage() {
  return (
    <div className="admin-overview">
      <header className="admin-overview-heading">
        <div><p className="admin-overview-eyebrow">行序 · 管理工作台</p><h1>管理概览</h1>
          <p className="admin-overview-description">从日常业务到智能服务，让每一项管理有序衔接。</p></div>
        <div className="admin-overview-summary"><strong>{Object.keys(adminModules).length}</strong><span>管理模块</span><i aria-hidden="true" /><strong>{adminGroups.length}</strong><span>业务分组</span></div>
      </header>
      <section className="admin-overview-section" aria-labelledby="admin-quick-actions-title">
        <div className="admin-overview-section-heading"><h2 id="admin-quick-actions-title">常用操作</h2><span>快速开始日常工作</span></div>
        <div className="admin-overview-quick-grid">
          {quickActions.map(({ module, title, description, action, tone }) => {
            const Icon = adminModules[module].icon;
            return (
              <AdminLink className={`admin-overview-quick-card overview-tone-${tone}`} href={"/admin/" + module} key={module}>
                <span className="admin-overview-icon"><Icon size={22} aria-hidden="true" /></span>
                <h3>{title}</h3><p>{description}</p>
                <span className="admin-overview-quick-action">{action}<ArrowRight size={16} aria-hidden="true" /></span>
              </AdminLink>
            );
          })}
        </div>
      </section>

      <section className="admin-overview-section" aria-labelledby="admin-modules-title">
        <div className="admin-overview-section-heading">
          <h2 id="admin-modules-title">全部管理模块</h2>
          <span>业务管理 · 智能能力 · 系统管理</span>
        </div>
        <div className="admin-overview-module-grid">
          {adminGroups.flatMap((group, groupIndex) => group.modules.map((key) => {
                const { icon: Icon, title } = adminModules[key];
                return (
                  <AdminLink className={`admin-overview-module overview-tone-${["blue", "teal", "violet"][groupIndex]}`} href={"/admin/" + key} key={key}>
                    <div className="admin-overview-module-top"><span className="admin-overview-icon"><Icon size={20} aria-hidden="true" /></span>
                      <span className="admin-overview-category">{group.title}</span><ArrowUpRight size={17} aria-hidden="true" /></div>
                    <h3>{title}</h3><p>{moduleDescriptions[key]}</p>
                  </AdminLink>
                );
              }))}
        </div>
      </section>
    </div>
  );
}
