import { ArrowUpRight } from "lucide-react";
import { AdminLink } from "../../features/admin/admin-shell";
import { adminGroups, adminModules } from "../../features/admin/modules";

const quickActions = [
  { module: "orders", title: "查询订单", description: "核对业务明细、变更申请与执行记录。" },
  { module: "products", title: "导入产品资料", description: "上传 Excel，预校验后批量导入。" },
  { module: "audit", title: "查看操作日志", description: "追溯业务操作、配置变更与错误详情。" },
] as const;

export default function AdminOverviewPage() {
  return (
    <div className="admin-page-stack admin-home">
      <header className="page-header admin-page-header">
        <h1 className="page-title">管理概览</h1>
        <p className="page-description">
          处理出行业务，维护平台资料与服务配置。
        </p>
      </header>
      <section className="admin-home-section" aria-labelledby="admin-quick-actions-title">
        <h2 className="section-heading" id="admin-quick-actions-title">常用操作</h2>
        <div className="admin-home-quick-grid">
          {quickActions.map(({ module, title, description }) => {
            const Icon = adminModules[module].icon;
            return (
              <AdminLink className="admin-home-quick-link" href={"/admin/" + module} key={module}>
                <div className="admin-home-quick-heading">
                  <Icon size={19} aria-hidden="true" />
                  <h3>{title}</h3>
                  <ArrowUpRight size={16} aria-hidden="true" />
                </div>
                <p>{description}</p>
              </AdminLink>
            );
          })}
        </div>
      </section>

      <section className="admin-home-section" aria-labelledby="admin-modules-title">
        <div className="admin-home-section-heading">
          <h2 className="section-heading" id="admin-modules-title">全部管理模块</h2>
          <span>{Object.keys(adminModules).length} 个模块</span>
        </div>
        <div className="admin-home-groups">
          {adminGroups.map((group) => (
            <section className="admin-home-group" key={group.title} aria-label={group.title}>
              <header className="admin-home-group-heading">
                <h3>{group.title}</h3>
                <span>{group.modules.length} 项</span>
              </header>
              {group.modules.map((key) => {
                const { icon: Icon, title, description } = adminModules[key];
                return (
                  <AdminLink className="admin-home-module" href={"/admin/" + key} key={key}>
                    <Icon size={18} aria-hidden="true" />
                    <div>
                      <h4>{title}</h4>
                      <p>{description}</p>
                    </div>
                    <ArrowUpRight size={15} aria-hidden="true" />
                  </AdminLink>
                );
              })}
            </section>
          ))}
        </div>
      </section>
    </div>
  );
}
