"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState, type FormEvent } from "react";
import {
  ArrowRight,
  Compass,
  Plane,
  ShieldCheck,
  Sparkles,
} from "lucide-react";
import { useAuth } from "./auth-provider";
import { api, errorMessage } from "../../lib/api";
import type { AuthPayload } from "../../lib/types";
import { Notice, Spinner } from "../../components/ui";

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
          ...(register
            ? {
                passenger_id:
                  String(form.get("passenger_id") ?? "").trim() || undefined,
              }
            : {}),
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
      <section className="auth-story">
        <Link href="/" className="brand">
          <span className="brand-mark">
            <Compass size={25} aria-hidden="true" />
          </span>
          <span>
            旅程<span className="brand-sub">TRAVELFLOW AI</span>
          </span>
        </Link>
        <div className="auth-story-content">
          <span className="eyebrow light">{admin ? "让管理，井然有序" : "让出行，回归轻松"}</span>
          <h1>
            每一段旅程，
            <br />
            {admin ? "都有好保障。" : "都有好帮手。"}
          </h1>
          <p>
            {admin
              ? "从业务运营到智能体协同。统一管理出行服务、平台配置与每一次服务记录。"
              : "从一句想法到一份出行安排。让 AI 助手协同处理航班、酒店、租车与本地游。"}
          </p>
          <div className="auth-route">
            <span className="route-point" />
            <span className="route-line" />
            <Plane size={28} aria-hidden="true" />
            <span className="route-line" />
            <span className="route-point end" />
          </div>
          <div className="auth-benefits">
            <span>
              <Sparkles size={18} aria-hidden="true" />
              {admin ? "业务与智能体，统一管理" : "自然对话，连续规划"}
            </span>
            <span>
              <ShieldCheck size={18} aria-hidden="true" />
              {admin ? "权限与审计，全程守护" : "敏感操作，由你确认"}
            </span>
          </div>
        </div>
        <p className="auth-caption">{admin ? "每一次安心出发，背后都有妥善管理。" : "你的出行计划，值得被妥善安排。"}</p>
      </section>
      <section className="auth-form-area">
        <div className="auth-form-card">
          <p className="eyebrow">{admin ? "管理员入口" : register ? "开启新的旅程" : "欢迎回来"}</p>
          <h2>{admin ? "登录管理后台" : register ? "创建你的账号" : "登录出行工作台"}</h2>
          <p className="muted">
            {admin
              ? "请使用具有管理员权限的账号登录。"
              : register
              ? "保存你的对话、订单与每一次出行安排。"
              : "继续对话，查看订单，安心出发。"}
          </p>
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
                {register && (
                  <label className="field">
                    乘机人编号 <span className="optional">选填</span>
                    <input
                      name="passenger_id"
                      autoComplete="off"
                      placeholder="已有编号可填写，否则自动分配"
                    />
                    <small>用于关联已有出行记录，不是身份证号。</small>
                  </label>
                )}
                {(error || authError || accessError) && <Notice>{error || authError || accessError}</Notice>}
                <button className="button primary auth-submit" disabled={busy}>
                  {busy ? (
                    <Spinner label="正在提交" />
                  ) : (
                    <>
                      {admin ? "登录管理后台" : register ? "创建账号" : "登录"}
                      <ArrowRight size={18} aria-hidden="true" />
                    </>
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
          <p className="auth-footnote">
            <ShieldCheck size={15} aria-hidden="true" />
              {admin ? "仅限授权管理员访问" : "登录后可继续管理个人出行"}
          </p>
        </div>
      </section>
    </main>
  );
}
