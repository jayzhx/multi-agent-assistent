"use client";

import { Form, Input } from "../../components/form";

import { useEffect, useState, type FormEvent } from "react";
import { useRouter } from "next/navigation";
import { LogOut } from "lucide-react";
import { useAuth } from "../auth/auth-provider";
import { api, errorMessage } from "../../lib/api";
import type { AuthPayload } from "../../lib/types";
import { dateTime } from "../../lib/format";
import { Notice, PageHeader, Spinner } from "../../components/ui";
import "./profile.css";

type Feedback = { kind: "success" | "error"; text: string };

export function ProfilePage() {
  const auth = useAuth();
  const router = useRouter();
  const [username, setUsername] = useState(auth.user?.username ?? "");
  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [pending, setPending] = useState<"profile" | "password" | "logout" | null>(null);
  const [profileFeedback, setProfileFeedback] = useState<Feedback | null>(null);
  const [passwordFeedback, setPasswordFeedback] = useState<Feedback | null>(null);
  const [logoutError, setLogoutError] = useState("");
  useEffect(() => { setUsername(auth.user?.username ?? ""); }, [auth.user?.username]);

  async function saveProfile(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (pending) return;
    setPending("profile");
    setProfileFeedback(null);
    try {
      const data = await api<AuthPayload>("/auth/profile", { method: "PATCH", body: JSON.stringify({ username: username.trim() }) });
      if (!data.user) throw new Error("未能读取保存后的个人信息，请重试。");
      auth.setUser(data.user);
      setProfileFeedback({ kind: "success", text: "个人信息已保存。" });
    } catch (error) {
      setProfileFeedback({ kind: "error", text: errorMessage(error) });
    } finally { setPending(null); }
  }

  async function savePassword(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (pending) return;
    if (newPassword !== confirmPassword) {
      setPasswordFeedback({ kind: "error", text: "两次输入的新密码不一致。" });
      return;
    }
    setPending("password");
    setPasswordFeedback(null);
    try {
      const data = await api<{ success: boolean }>("/auth/password", { method: "POST", body: JSON.stringify({ current_password: currentPassword, new_password: newPassword }) });
      if (!data.success) throw new Error("密码修改失败，请重试。");
      setCurrentPassword(""); setNewPassword(""); setConfirmPassword("");
      setPasswordFeedback({ kind: "success", text: "密码已修改。" });
    } catch (error) {
      setPasswordFeedback({ kind: "error", text: errorMessage(error) });
    } finally { setPending(null); }
  }

  async function logout() {
    if (pending) return;
    setPending("logout");
    setLogoutError("");
    try {
      await auth.logout();
      router.replace("/login");
    } catch (error) { setLogoutError(errorMessage(error)); }
    finally { setPending(null); }
  }

  if (!auth.user) return null;
  const busy = pending !== null;
  return (
    <div className="profile-page">
      <PageHeader title="个人信息" />
      <section className="panel profile-section" aria-labelledby="profile-basic-title">
        <h2 id="profile-basic-title">基本信息</h2>
        <div className="profile-info-grid">
          <Form className="stack" onSubmit={saveProfile}>
            <label className="field">用户名
              <Input name="username" autoComplete="username" required maxLength={80} value={username} disabled={busy}
                onChange={event => { setUsername(event.target.value); setProfileFeedback(null); }} />
            </label>
            {profileFeedback && <Notice kind={profileFeedback.kind}>{profileFeedback.text}</Notice>}
            <button className="button primary profile-save" disabled={busy || !username.trim() || username.trim() === auth.user.username}>
              {pending === "profile" ? <Spinner label="正在保存" /> : "保存个人信息"}
            </button>
          </Form>
          <dl className="profile-facts">
            <div><dt>角色</dt><dd>{auth.user.roles === 1 ? "管理员" : "普通用户"}</dd></div>
            <div><dt>账号状态</dt><dd>{auth.user.status === 1 ? "正常" : "已停用"}</dd></div>
            <div><dt>注册时间</dt><dd>{dateTime(auth.user.created_time)}</dd></div>
          </dl>
        </div>
      </section>
      <section className="panel profile-section" aria-labelledby="profile-password-title">
        <h2 id="profile-password-title">修改密码</h2>
        <Form className="stack" onSubmit={savePassword}>
          <div className="profile-password-fields">
            <label className="field">当前密码
              <Input name="current_password" type="password" autoComplete="current-password" required value={currentPassword} disabled={busy}
                onChange={event => { setCurrentPassword(event.target.value); setPasswordFeedback(null); }} />
            </label>
            <label className="field">新密码
              <Input name="new_password" type="password" autoComplete="new-password" required minLength={6} placeholder="至少 6 位" value={newPassword} disabled={busy}
                onChange={event => { setNewPassword(event.target.value); setPasswordFeedback(null); }} />
            </label>
            <label className="field">确认新密码
              <Input name="confirm_password" type="password" autoComplete="new-password" required minLength={6} value={confirmPassword} disabled={busy}
                onChange={event => { setConfirmPassword(event.target.value); setPasswordFeedback(null); }} />
            </label>
          </div>
          {passwordFeedback && <Notice kind={passwordFeedback.kind}>{passwordFeedback.text}</Notice>}
          <button className="button primary profile-save" disabled={busy}>
            {pending === "password" ? <Spinner label="正在修改" /> : "修改密码"}
          </button>
        </Form>
      </section>
      <section className="panel profile-section" aria-labelledby="profile-account-title">
        <div className="profile-account-actions">
          <h2 id="profile-account-title">账号操作</h2>
          <button className="button secondary" type="button" disabled={busy} onClick={() => void logout()}>
            {pending === "logout" ? <Spinner label="正在退出" /> : <><LogOut size={17} aria-hidden="true" />退出登录</>}
          </button>
        </div>
        {logoutError && <Notice>{logoutError}</Notice>}
      </section>
    </div>
  );
}
