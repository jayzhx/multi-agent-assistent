"use client";

import {
  ArrowLeft,
  ChevronDown,
  CircleAlert,
  Compass,
  LayoutGrid,
  Menu,
} from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  createContext,
  useContext,
  useEffect,
  useRef,
  useState,
  type ComponentProps,
  type ReactNode,
} from "react";
import { adminGroups, adminModules, isAdminModule } from "./modules";
import { api, errorMessage } from "../../lib/api";
import { useAuth } from "../auth/auth-provider";
import { AuthForm } from "../auth/auth-form";
import { ThemeToggle } from "../../components/theme-toggle";

const registerDraft = createContext<(form: string, dirty: boolean) => void>(
  () => {},
);
const confirmLeaving = createContext<() => boolean>(() => true);
export function useAdminCanLeave() { return useContext(confirmLeaving); }
type DraftValues = Record<string, string | boolean | File[]>;
const draftMemory = createContext<Map<string, DraftValues>>(new Map());
export function useAdminDraftMemory() { return useContext(draftMemory); }

export function useAdminDraft(form: string) {
  const markDraft = useContext(registerDraft);
  useEffect(() => () => markDraft(form, false), [form, markDraft]);
  return (dirty = true) => markDraft(form, dirty);
}

export function AdminLink({
  href,
  ...props
}: Omit<ComponentProps<typeof Link>, "onNavigate">) {
  const pathname = usePathname();
  const canLeave = useContext(confirmLeaving);
  return (
    <Link
      {...props}
      href={href}
      onNavigate={(event) => {
        if (href !== pathname && !canLeave()) event.preventDefault();
      }}
    />
  );
}

export function AdminShell({ children }: { children: ReactNode }) {
  const { user, loading: authLoading } = useAuth();
  const [access, setAccess] = useState({ loading: true, allowed: false, error: "" });
  useEffect(() => {
    if (authLoading) return;
    if (!user) {
      setAccess({ loading: false, allowed: false, error: "" });
      return;
    }
    const controller = new AbortController();
    setAccess({ loading: true, allowed: false, error: "" });
    api("/admin/me", { signal: controller.signal }).then(() => {
      if (!controller.signal.aborted) setAccess({ loading: false, allowed: true, error: "" });
    }).catch(error => {
      if (!controller.signal.aborted) setAccess({ loading: false, allowed: false, error: errorMessage(error) });
    });
    return () => controller.abort();
  }, [authLoading, user]);
  const pathname = usePathname();
  const segment = pathname.split("/")[2];
  const module = isAdminModule(segment) ? adminModules[segment] : undefined;
  const [openPath, setOpenPath] = useState<string | null>(null);
  const navOpen = openPath === pathname;
  const dirtyForms = useRef(new Set<string>());
  const drafts = useRef(new Map<string, DraftValues>());
  const trackDraft = useRef((form: string, dirty: boolean) => {
    if (dirty) dirtyForms.current.add(form);
    else dirtyForms.current.delete(form);
  }).current;

  function canLeave() {
    if (dirtyForms.current.size === 0) return true;
    const discard = window.confirm("此模块有未保存的草稿。离开后将丢失这些内容，是否继续？");
    if (discard) { dirtyForms.current.clear(); drafts.current.clear(); }
    return discard;
  }

  useEffect(() => {
    function handleUnload(event: BeforeUnloadEvent) {
      if (dirtyForms.current.size === 0) return;
      event.preventDefault();
      event.returnValue = true;
    }

    window.addEventListener("beforeunload", handleUnload);
    // 支持 Navigation API 的浏览器在历史导航前确认，避免后退直接丢弃草稿。
    const navigation = (window as Window & { navigation?: EventTarget }).navigation;
    const handleNavigate = (event: Event) => {
      const navigationEvent = event as Event & { navigationType?: string };
      if (navigationEvent.navigationType === 'traverse' && event.cancelable && !canLeave()) event.preventDefault();
    };
    navigation?.addEventListener('navigate', handleNavigate);
    return () => { window.removeEventListener("beforeunload", handleUnload); navigation?.removeEventListener('navigate', handleNavigate); };
  }, []);

  if (access.loading || authLoading) return <main className="admin-content"><p role="status">正在验证管理员权限…</p></main>;
  if (!access.allowed) return <AuthForm mode="admin" accessError={user ? access.error : ""} />;

  return (
    <draftMemory.Provider value={drafts.current}><registerDraft.Provider value={trackDraft}>
      <confirmLeaving.Provider value={canLeave}>
        <div className="admin-shell">
          <a className="admin-skip-link" href="#admin-content">
            跳转到管理内容
          </a>
          <aside className="admin-sidebar">
            <div className="admin-sidebar-header">
              <AdminLink href="/admin" className="admin-brand">
                <span className="admin-brand-icon">
                  <Compass size={21} aria-hidden="true" />
                </span>
                <span>
                  <strong>AI 出行服务平台</strong>
                  <small>管理后台</small>
                </span>
              </AdminLink>
              <button
                className="admin-menu-button"
                type="button"
                aria-expanded={navOpen}
                aria-controls="admin-navigation"
                onClick={() => setOpenPath(navOpen ? null : pathname)}
              >
                <Menu size={18} aria-hidden="true" />
                <span>菜单</span>
                <ChevronDown size={15} aria-hidden="true" />
              </button>
            </div>
            <nav
              className={navOpen ? "admin-nav admin-nav-open" : "admin-nav"}
              id="admin-navigation"
              aria-label="管理后台导航"
            >
              <AdminLink
                className="admin-nav-link"
                href="/admin"
                aria-current={pathname === "/admin" ? "page" : undefined}
              >
                <LayoutGrid size={18} aria-hidden="true" />
                管理概览
              </AdminLink>
              {adminGroups.map((group) => (
                <div className="admin-nav-group" key={group.title}>
                  <p>{group.title}</p>
                  {group.modules.map((key) => {
                    const { icon: Icon, title } = adminModules[key];
                    const href = "/admin/" + key;
                    return (
                      <AdminLink
                        className="admin-nav-link"
                        href={href}
                        key={key}
                        aria-current={pathname === href ? "page" : undefined}
                      >
                        <Icon size={18} aria-hidden="true" />
                        {title}
                      </AdminLink>
                    );
                  })}
                </div>
              ))}
              <div className="admin-nav-footer">
                <AdminLink className="admin-nav-link" href="/">
                  <ArrowLeft size={18} aria-hidden="true" />
                  返回用户工作台
                </AdminLink>
              </div>
            </nav>
          </aside>
          <div className="admin-main">
            <div className="admin-topbar">
              <div className="admin-topbar-inner">
                <p className="admin-breadcrumb">
                  {module ? (
                    <>
                      <AdminLink href="/admin">管理后台</AdminLink>
                      <span aria-hidden="true">/</span>
                      {module.title}
                    </>
                  ) : (
                    "管理后台"
                  )}
                </p>
                <div className="admin-topbar-actions"><span className="badge success admin-preview-badge">
                  <CircleAlert size={15} aria-hidden="true" />
                  管理员 · {user?.username}
                </span>
                <ThemeToggle /></div>
              </div>
            </div>
            <main className="admin-content" id="admin-content" tabIndex={-1}>
              {children}
            </main>
          </div>
        </div>
      </confirmLeaving.Provider>
    </registerDraft.Provider></draftMemory.Provider>
  );
}
