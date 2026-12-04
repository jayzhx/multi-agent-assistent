"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState, type FormEvent } from "react";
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
          <p>
            {admin
              ? "管理出行服务、订单与平台配置。"
              : "查询航班、酒店与租车，管理出行订单。"}
          </p>
        </div>
      </section>
      <section className="auth-form-area">
        <div className="auth-form-card">
          <h1>{admin ? "登录管理后台" : register ? "创建账号" : "登录行序"}</h1>
          {admin && <p className="muted">请使用具有管理员权限的账号登录。</p>}
          {loading ? (
            <Spinner label="正在恢复登录状态" />
          ) : user && !admin ? (
            <Spinner label="正在进入工作台" />
          ) : (
            <>
              <form onSubmit={submit} className="stack auth-form">
                <label className="field">
                  用户名
                  <input
                    name="username"
                    autoComplete="username"
                    required
                    maxLength={80}
                    placeholder="请输入用户名"
                  />
                </label>
                <label className="field">
                  密码
                  <input
                    name="password"
                    type="password"
                    autoComplete={
                      register ? "new-password" : "current-password"
                    }
                    required
                    minLength={register ? 6 : undefined}
                    placeholder={register ? "至少 6 位密码" : "请输入密码"}
                  />
                </label>
                {(error || authError || accessError) && <Notice>{error || authError || accessError}</Notice>}
                <button className="button primary auth-submit" disabled={busy}>
                  {busy ? (
                    <Spinner label="正在提交" />
                  ) : (
                    admin ? "登录管理后台" : register ? "创建账号" : "登录"
                  )}
                </button>
              </form>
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
