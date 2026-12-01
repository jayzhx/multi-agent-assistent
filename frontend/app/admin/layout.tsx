import type { Metadata } from "next";
import type { ReactNode } from "react";
import { AdminShell } from "../../features/admin/admin-shell";
import "../../features/admin/admin.css";

export const metadata: Metadata = {
  title: {
    default: "管理后台 · AI 出行服务平台",
    template: "%s · AI 出行服务平台",
  },
};

export default function AdminLayout({ children }: { children: ReactNode }) {
  return <AdminShell>{children}</AdminShell>;
}
