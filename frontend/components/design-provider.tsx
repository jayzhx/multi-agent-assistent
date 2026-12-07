"use client";

import { useEffect, useState, type ReactNode } from "react";
import { ConfigProvider, theme } from "antd";
import zhCN from "antd/locale/zh_CN";

export function DesignProvider({ children }: { children: ReactNode }) {
  const [dark, setDark] = useState(false);
  useEffect(() => {
    const root = document.documentElement;
    const sync = () => setDark(root.dataset.theme === "dark");
    sync();
    const observer = new MutationObserver(sync);
    observer.observe(root, { attributes: true, attributeFilter: ["data-theme"] });
    return () => observer.disconnect();
  }, []);
  return <ConfigProvider locale={zhCN} componentSize="large"
    getPopupContainer={trigger => trigger?.closest("dialog") ?? document.body}
    theme={{
      algorithm: dark ? theme.darkAlgorithm : theme.defaultAlgorithm,
      token: {
        colorPrimary: dark ? "#60a5fa" : "#2563eb",
        colorText: dark ? "#f3f4f6" : "#1f2937",
        colorTextSecondary: dark ? "#9ca3af" : "#667085",
        colorBgContainer: dark ? "#191c20" : "#ffffff",
        colorBorder: dark ? "#4b5563" : "#d9dfe8",
        borderRadius: 8,
        borderRadiusLG: 12,
        controlHeight: 40,
        controlHeightLG: 44,
        fontSize: 15,
        fontSizeLG: 16,
        fontFamily: '"Helvetica Neue", Helvetica, "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", Arial, sans-serif',
      },
      components: {
        Form: { labelFontSize: 14, itemMarginBottom: 22, verticalLabelPadding: "0 0 8px" },
        Card: { headerFontSize: 16, headerHeight: 56, bodyPadding: 24 },
        Descriptions: { itemPaddingBottom: 16 },
      },
    }}>{children}</ConfigProvider>;
}
