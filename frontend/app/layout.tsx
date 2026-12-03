import type { Metadata } from "next";
import type { ReactNode } from "react";
import "./globals.css";
import "./theme.css";
import { AuthProvider } from "../features/auth/auth-provider";
import { restoreTheme } from "../lib/theme";

export const metadata: Metadata = {
  title: "旅程 · AI 出行工作台",
  description: "多智能体协同的航班、酒店、租车与本地游出行服务平台",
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
        <AuthProvider>{children}</AuthProvider>
      </body>
    </html>
  );
}
