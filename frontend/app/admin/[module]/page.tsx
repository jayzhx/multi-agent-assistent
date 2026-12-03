import type { Metadata } from "next";
import { notFound } from "next/navigation";
import {
  AuditPage,
  KnowledgePage,
  OrdersPage,
  UsersPage,
} from "../../../features/admin/business-pages";
import {
  AgentsPage,
  McpPage,
  SettingsPage,
  ToolsPage,
} from "../../../features/admin/integration-pages";
import { adminModules, isAdminModule } from "../../../features/admin/modules";
import { ProductsPage } from "../../../features/admin/product-import";

const pages = {
  knowledge: KnowledgePage,
  products: ProductsPage,
  users: UsersPage,
  orders: OrdersPage,
  tools: ToolsPage,
  mcp: McpPage,
  agents: AgentsPage,
  settings: SettingsPage,
  audit: AuditPage,
};

type ModulePageProps = { params: Promise<{ module: string }> };

export async function generateMetadata({
  params,
}: ModulePageProps): Promise<Metadata> {
  const { module } = await params;
  return isAdminModule(module) ? { title: adminModules[module].title } : {};
}

export default async function ModulePage({ params }: ModulePageProps) {
  const { module } = await params;
  if (!isAdminModule(module)) notFound();

  const { title, description } = adminModules[module];
  const Page = pages[module];
  return (
    <div className="admin-page-stack">
      <header className="page-header admin-page-header">
        <h1 className="page-title">{title}</h1>
        <p className="page-description">{description}</p>
      </header>
      <Page />
    </div>
  );
}
