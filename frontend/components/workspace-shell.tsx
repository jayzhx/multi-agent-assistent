"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useRef, useState, type ReactNode } from "react";
import {
  CheckCheck,
  ChevronRight,
  Compass,
  LogOut,
  Menu,
  MessageSquare,
  PanelLeftClose,
  Ticket,
  X,
} from "lucide-react";
import { useAuth } from "../features/auth/auth-provider";
import { useWorkspace } from "../features/chat/workspace-provider";
import { Notice, Spinner } from "./ui";
import { errorMessage } from "../lib/api";

const links = [
  { href: "/", label: "出行助手", icon: MessageSquare },
  { href: "/orders", label: "我的订单", icon: Ticket },
  { href: "/actions", label: "待确认操作", icon: CheckCheck },
];
export function WorkspaceShell({ children }: { children: ReactNode }) {
  const auth = useAuth();
  const workspace = useWorkspace();
  const router = useRouter();
  const pathname = usePathname();
  const [navOpen, setNavOpen] = useState(false);
  const [isMobile, setIsMobile] = useState(false);
  const sidebarRef = useRef<HTMLElement>(null);
  const menuRef = useRef<HTMLButtonElement>(null);
  const [logoutError, setLogoutError] = useState("");
  const [loggingOut, setLoggingOut] = useState(false);
  useEffect(() => {
    if (!auth.loading && !auth.user && !auth.error) router.replace("/login");
  }, [auth.loading, auth.user, auth.error, router]);
  useEffect(() => {
    setNavOpen(false);
  }, [pathname]);
  useEffect(() => {
    const media = window.matchMedia('(max-width: 767px)');
    const sync = () => { setIsMobile(media.matches); if (!media.matches) setNavOpen(false); };
    sync(); media.addEventListener('change', sync);
    return () => media.removeEventListener('change', sync);
  }, []);
  useEffect(() => {
    if (!navOpen || !isMobile) return;
    const sidebar = sidebarRef.current;
    sidebar?.querySelector<HTMLElement>('a,button')?.focus();
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') { setNavOpen(false); event.preventDefault(); }
      if (event.key !== 'Tab' || !sidebar) return;
      const controls = Array.from(sidebar.querySelectorAll<HTMLElement>('a[href],button:not(:disabled)'));
      const first = controls[0]; const last = controls.at(-1);
      if (event.shiftKey && document.activeElement === first) { last?.focus(); event.preventDefault(); }
      if (!event.shiftKey && document.activeElement === last) { first?.focus(); event.preventDefault(); }
    };
    document.addEventListener('keydown', onKey);
    return () => { document.removeEventListener('keydown', onKey); menuRef.current?.focus(); };
  }, [navOpen, isMobile]);
  async function logout() {
    setLoggingOut(true);
    setLogoutError("");
    try {
      await auth.logout();
      router.replace("/login");
    } catch (error) {
      setLogoutError(errorMessage(error));
    } finally {
      setLoggingOut(false);
    }
  }
  if (auth.loading)
    return (
      <main className="boot-state">
        <Compass size={36} aria-hidden="true" />
        <Spinner label="正在恢复你的出行工作台" />
      </main>
    );
  if (!auth.user)
    return (
      <main className="boot-state">
        {auth.error ? (
          <>
            <Notice>{auth.error}</Notice>
            <div className="button-row">
              <button
                className="button secondary"
                onClick={() => void auth.restore()}
              >
                重新检查
              </button>
              <Link className="button primary" href="/login">
                前往登录
              </Link>
            </div>
          </>
        ) : (
          <Spinner label="正在前往登录" />
        )}
      </main>
    );
  const currentLabel =
    links.find((item) =>
      item.href === "/" ? pathname === "/" : pathname.startsWith(item.href),
    )?.label ?? "出行工作台";
  return (
    <div className="workspace">
      <a className="skip-link" href="#main-content">
        跳转到主要内容
      </a>
      {navOpen && (
        <button
          className="nav-scrim"
          aria-label="关闭导航"
          onClick={() => setNavOpen(false)}
        />
      )}
      <aside ref={sidebarRef} inert={isMobile && !navOpen} className={`workspace-sidebar ${navOpen ? "is-open" : ""}`}>
        <Link className="brand" href="/">
          <span className="brand-mark">
            <Compass size={25} aria-hidden="true" />
          </span>
          <span>
            旅程<span className="brand-sub">TRAVELFLOW AI</span>
          </span>
        </Link>
        <button
          className="mobile-nav-close button icon-button"
          onClick={() => setNavOpen(false)}
          aria-label="关闭导航"
        >
          <X size={20} aria-hidden="true" />
        </button>
        <p className="nav-caption">我的工作台</p>
        <nav className="workspace-nav" aria-label="工作台导航">
          {links.map(({ href, label, icon: Icon }) => {
            const active =
              href === "/" ? pathname === "/" : pathname.startsWith(href);
            return (
              <Link
                key={href}
                href={href}
                aria-current={active ? "page" : undefined}
                className={active ? "active" : ""}
              >
                <Icon size={20} aria-hidden="true" />
                <span>{label}</span>
                {href === "/actions" && workspace.pending && (
                  <span className="nav-count" aria-label="当前会话有待确认操作">
                    1
                  </span>
                )}
                {active && (
                  <ChevronRight
                    size={15}
                    className="nav-chevron"
                    aria-hidden="true"
                  />
                )}
              </Link>
            );
          })}
        </nav>
        <div className="sidebar-note">
          <span className="sidebar-note-icon">
            <Compass size={22} aria-hidden="true" />
          </span>
          <strong>你的专属出行助手</strong>
          <p>把繁琐交给协同，让每次出行更从容。</p>
          <span>航班 · 酒店 · 租车 · 本地游</span>
        </div>
        <div className="sidebar-account">
          <span className="avatar">
            {auth.user.username.slice(0, 1).toUpperCase()}
          </span>
          <div>
            <strong>{auth.user.username}</strong>
            <span>个人工作台</span>
          </div>
          <button
            className="button icon-button"
            aria-label="退出登录"
            title="退出登录"
            disabled={loggingOut || workspace.busy}
            onClick={() => void logout()}
          >
            <LogOut size={18} aria-hidden="true" />
          </button>
        </div>
      </aside>
      <div className="workspace-body" inert={isMobile && navOpen}>
        <header className="workspace-topbar">
          <div className="topbar-breadcrumb">
            <button
              ref={menuRef}
              className="button icon-button mobile-nav-trigger"
              aria-label="展开导航"
              aria-expanded={navOpen}
              onClick={() => setNavOpen(true)}
            >
              <Menu size={20} aria-hidden="true" />
            </button>
            <PanelLeftClose
              size={17}
              className="desktop-only"
              aria-hidden="true"
            />
            <span>个人工作台</span>
            <ChevronRight size={14} aria-hidden="true" />
            <strong>{currentLabel}</strong>
          </div>
          <span className="topbar-label">
            <span className="status-dot" aria-hidden="true" />
            AI 协同出行
          </span>
        </header>
        <main
          id="main-content"
          className={`workspace-main ${pathname === "/" ? "chat-main" : ""}`}
          tabIndex={-1}
        >
          {logoutError && <Notice>{logoutError}</Notice>}
          {children}
        </main>
        <footer className="workspace-footer">
          <span>旅程 TravelFlow AI</span>
          <span>重要预订和变更请核对实际处理结果</span>
        </footer>
      </div>
    </div>
  );
}
