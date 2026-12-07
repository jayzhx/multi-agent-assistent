import type { Metadata } from "next";
import type { ReactNode } from "react";
import { AntdRegistry } from "@ant-design/nextjs-registry";
import { DesignProvider } from "../components/design-provider";
import "./globals.css";
import "./theme.css";
import "./components.css";
import "../components/select.css";
import { AuthProvider } from "../features/auth/auth-provider";
import { restoreTheme } from "../lib/theme";

export const metadata: Metadata = {
  title: "行序 · 出行服务",
  description: "查询航班、高铁火车、酒店与租车，管理出行订单。",
  icons: { icon: "/brand-mark.png" },
};

export default function RootLayout({
  children,
}: Readonly<{
  children: ReactNode;
}>) {
  return (
    <html lang="zh-CN" suppressHydrationWarning>
      <head>
        <script dangerouslySetInnerHTML={{ __html: `(${restoreTheme.toString()})();` }} />
      </head>
      <body>
        <AntdRegistry><DesignProvider><AuthProvider>{children}</AuthProvider></DesignProvider></AntdRegistry>
      </body>
    </html>
  );
}
