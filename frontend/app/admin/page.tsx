import { ArrowUpRight } from "lucide-react";
import { AdminLink } from "../../features/admin/admin-shell";
import { adminGroups, adminModules } from "../../features/admin/modules";

export default function AdminOverviewPage() {
  return (
    <div className="admin-page-stack">
      <header className="page-header admin-page-header">
        <h1 className="page-title">管理概览</h1>
        <p className="page-description">
          管理平台业务、智能体与集成配置，查询订单及审计记录。
        </p>
      </header>
      {adminGroups.map((group) => (
        <section className="admin-overview-group" key={group.title}>
          <h2 className="section-heading">{group.title}</h2>
          <div className="admin-overview-grid">
            {group.modules.map((key) => {
              const { icon: Icon, title, description } = adminModules[key];
              return (
                <AdminLink
                  className="panel admin-module-card"
                  href={"/admin/" + key}
                  key={key}
                >
                  <div className="admin-module-card-top">
                    <span className="admin-module-icon">
                      <Icon size={19} aria-hidden="true" />
                    </span>
                    <ArrowUpRight size={17} aria-hidden="true" />
                  </div>
                  <h3>{title}</h3>
                  <p>{description}</p>
                </AdminLink>
              );
            })}
          </div>
        </section>
      ))}
    </div>
  );
}
