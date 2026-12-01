"use client";
import { Notice } from "../components/ui";
export default function ErrorPage({ reset }: { reset: () => void }) {
  return (
    <main className="boot-state">
      <Notice>页面暂时无法显示，请重新加载。</Notice>
      <button className="button primary" onClick={reset}>
        重新加载
      </button>
    </main>
  );
}
