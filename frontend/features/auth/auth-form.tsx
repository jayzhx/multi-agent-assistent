"use client";

import { Form, FormItem, Input } from "../../components/form";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState, type FormEvent } from "react";
import { ArrowRight, CarFront, ClipboardList, Hotel, LayoutGrid, Plane, Settings2, ShieldCheck, Sparkles } from "lucide-react";
import { useAuth } from "./auth-provider";
import { api, errorMessage } from "../../lib/api";
import type { AuthPayload } from "../../lib/types";
import { Notice, Spinner } from "../../components/ui";
import { ThemeToggle } from "../../components/theme-toggle";
import { Brand } from "../../components/brand";

export function AuthForm({
  mode,
  accessError = "",
}: {
  mode: "login" | "register" | "admin";
  accessError?: string;
}) {
  const { user, loading, error: authError, setUser, restore } = useAuth();
  const router = useRouter();
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const register = mode === "register";
  const admin = mode === "admin";
  const JourneyIcon = admin ? ShieldCheck : Plane;
  const services = admin
    ? [
        { icon: LayoutGrid, title: "产品资源", description: "航班、酒店与租车" },
        { icon: ClipboardList, title: "订单服务", description: "订单查询与管理" },
        { icon: Settings2, title: "平台配置", description: "服务与权限配置" },
      ]
    : [
        { icon: Plane, title: "航班查询", description: "找到合适的航程" },
        { icon: Hotel, title: "酒店预订", description: "住进旅途的舒适" },
        { icon: CarFront, title: "租车出行", description: "自由探索目的地" },
      ];
  useEffect(() => {
    if (user && !admin) router.replace("/");
  }, [user, router, admin]);
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    const form = new FormData(event.currentTarget);
    setBusy(true);
    setError("");
    try {
      const data = await api<AuthPayload>(`/auth/${register ? "register" : "login"}`, {
        method: "POST",
        body: JSON.stringify({
          username: String(form.get("username")).trim(),
          password: String(form.get("password")),
        }),
      });
      if (!data.user) throw new Error("未能读取登录信息，请重试。");
      setUser(data.user);
      if (!admin) router.replace("/");
    } catch (error) {
      setError(errorMessage(error));
    } finally {
      setBusy(false);
    }
  }
  return (
    <main className="auth-page">
      <ThemeToggle className="auth-theme-toggle" />
      <section className="auth-story">
        <Link href="/" className="brand">
          <Brand />
        </Link>
        <div className="auth-story-content">
          <span className="auth-eyebrow">
            <span />{admin ? "行序 · 管理工作台" : "行序 · 让出行更简单"}
          </span>
          <h2>
            {admin ? "让出行服务，" : "每一次出行，"}<br />
            <span>{admin ? "运转得井然有序。" : "都有序抵达。"}</span>
          </h2>
          <p className="auth-story-description">
            {admin
              ? "连接资源、订单与服务，在一个工作台中，让日常管理更清晰，让业务协作更从容。"
              : "从一张机票到一晚好眠，再到沿途的自由探索。把繁琐的安排交给行序，把时间留给沿途的风景。"}
          </p>
          <div className="auth-journey">
            <div className="auth-journey-heading">
              <span><Sparkles size={16} aria-hidden="true" />{admin ? "有条理，更高效" : "好旅程，从容开启"}</span>
              <span className="auth-journey-label">{admin ? "管理协同示意" : "出行服务示意"}</span>
            </div>
            <div className="auth-journey-route" aria-hidden="true">
              <span className="auth-route-dot" />
              <span className="auth-route-line" />
              <span className="auth-route-symbol"><JourneyIcon size={28} strokeWidth={1.5} /></span>
              <span className="auth-route-line" />
              <span className="auth-route-dot destination" />
            </div>
            <div className="auth-services">
              {services.map(({ icon: Icon, title, description }) => (
                <div className="auth-service" key={title}>
                  <span className="auth-service-icon"><Icon size={20} strokeWidth={1.6} aria-hidden="true" /></span>
                  <strong>{title}</strong>
                  <span>{description}</span>
                </div>
              ))}
            </div>
            <div className="auth-journey-caption">
              <span>{admin ? "资源有序，服务有方" : "从出发到抵达，一站安排"}</span>
              <ArrowRight size={16} aria-hidden="true" />
            </div>
          </div>
        </div>
        <p className="auth-story-footer">
          <ShieldCheck size={16} aria-hidden="true" />
          {admin ? "专注日常运营，让每一份服务有序衔接。" : "少一点繁琐安排，多一点出发的期待。"}
        </p>
      </section>
      <section className="auth-form-area">
        <div className="auth-form-card">
          <p className="auth-form-kicker">{admin ? "ADMIN WORKSPACE" : register ? "START YOUR JOURNEY" : "WELCOME BACK"}</p>
          <h1>{admin ? "登录管理后台" : register ? "创建账号" : "登录行序"}</h1>
          <p className="muted">{admin ? "请使用具有管理员权限的账号登录。" : register ? "开启新旅程，从拥有一个行序账号开始。" : "欢迎回来，继续安排你的下一程。"}</p>
          {loading ? (
            <Spinner label="正在恢复登录状态" />
          ) : user && !admin ? (
            <Spinner label="正在进入工作台" />
          ) : (
            <>
              <Form onSubmit={submit} className="stack auth-form">
                <FormItem label="用户名" htmlFor="auth-username" required>
                  <Input
                    name="username"
                    id="auth-username"
                    autoComplete="username"
                    required
                    maxLength={80}
                    placeholder="请输入用户名"
                  />
                </FormItem>
                <FormItem label="密码" htmlFor="auth-password" required>
                  <Input
                    name="password"
                    id="auth-password"
                    type="password"
                    autoComplete={
                      register ? "new-password" : "current-password"
                    }
                    required
                    minLength={register ? 6 : undefined}
                    placeholder={register ? "至少 6 位密码" : "请输入密码"}
                  />
                </FormItem>
                {(error || authError || accessError) && <Notice>{error || authError || accessError}</Notice>}
                <button className="button primary auth-submit" disabled={busy}>
                  {busy ? (
                    <Spinner label="正在提交" />
                  ) : (
                    <>{admin ? "登录管理后台" : register ? "创建账号" : "登录"}<ArrowRight size={17} aria-hidden="true" /></>
                  )}
                </button>
              </Form>
              <p className="auth-switch">
                {admin ? "个人出行服务" : register ? "已有账号？" : "还没有账号？"}
                <Link href={admin ? "/" : register ? "/login" : "/register"}>
                  {admin ? "返回用户工作台" : register ? "立即登录" : "创建账号"}
                </Link>
              </p>
              {(authError || (admin && accessError)) && (
                <button className="text-button" onClick={() => void restore()}>
                  {admin ? "重新验证" : "重新检查连接"}
                </button>
              )}
            </>
          )}
        </div>
      </section>
    </main>
  );
}
