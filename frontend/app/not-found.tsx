import Link from "next/link";
export default function NotFound() {
  return (
    <main className="boot-state">
      <p className="eyebrow">404</p>
      <h1>没有找到这个页面</h1>
      <p className="muted">地址可能已变更，请返回工作台继续。</p>
      <Link href="/" className="button primary">
        返回工作台
      </Link>
    </main>
  );
}
