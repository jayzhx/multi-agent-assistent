import type { Metadata } from "next";
import type { ReactNode } from "react";
import { AdminShell } from "../../features/admin/admin-shell";
import "../../features/admin/admin.css";
import "../../features/admin/admin-content.css";
import "../../features/admin/admin-overview.css";

export const metadata: Metadata = {
  title: {
    default: "行序管理后台",
    template: "%s · 行序管理后台",
  },
};

export default function AdminLayout({ children }: { children: ReactNode }) {
  return <AdminShell>{children}</AdminShell>;
}
