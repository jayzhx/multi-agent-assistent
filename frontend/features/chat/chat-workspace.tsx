"use client";

import Link from "next/link";
import { useEffect, useRef, useState, type FormEvent } from "react";
import {
  ArrowDown,
  ArrowUpRight,
  CarFront,
  ChevronDown,
  Hotel,
  MapPinned,
  MessageSquare,
  Plus,
  Send,
  ShieldCheck,
  Sparkles,
  Plane,
} from "lucide-react";
import { useWorkspace } from "./workspace-provider";
import { useAuth } from "../auth/auth-provider";
import { Dialog, Notice, Spinner } from "../../components/ui";
import { ExecutionLog } from "./execution-log";
import { MessageContent } from "./message-content";
import { SessionPicker } from "./session-picker";
import { ResponseFlow } from "./response-flow";

const suggestions = [
  {
    icon: Plane,
    title: "找一班好航班",
    detail: "查询国内航班与改签政策",
    prompt: "我想查询国内航班，请帮我确认需要提供哪些出行信息。",
    color: "blue",
  },
  {
    icon: Hotel,
    title: "住得舒心一点",
    detail: "挑选酒店，安排入住",
    prompt: "帮我推荐适合出行的酒店，请先了解我的目的地、日期和预算。",
    color: "purple",
  },
  {
    icon: CarFront,
    title: "让出发更自由",
    detail: "查询租车与取还车安排",
    prompt: "我想了解租车服务，请帮我规划取车、还车和车型选择。",
    color: "green",
  },
  {
    icon: MapPinned,
    title: "发现城市精彩",
    detail: "咨询本地游与出行体验",
    prompt: "帮我安排一次本地游，请先了解我的目的地和兴趣。",
    color: "orange",
  },
];
export function ChatWorkspace() {
  const workspace = useWorkspace();
  const { user } = useAuth();
  const [draft, setDraft] = useState("");
  const [sessionPickerOpen, setSessionPickerOpen] = useState(false);
  const endRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);
  const followRef = useRef(true);
  const selected = workspace.sessions.find(
    (session) => session.session_id === workspace.sessionId,
  );
  const previousSession = useRef("");
  useEffect(() => {
    if (
      previousSession.current &&
      previousSession.current !== workspace.sessionId
    )
      setDraft("");
    previousSession.current = workspace.sessionId;
    followRef.current = true;
  }, [workspace.sessionId]);
  useEffect(() => {
    if (followRef.current)
      endRef.current?.scrollIntoView({ block: "end", behavior: "instant" });
  }, [workspace.messages, workspace.sending]);
  useEffect(() => {
    const query = new URLSearchParams(window.location.search).get("prompt");
    if (query) {
      setDraft(query);
      window.history.replaceState(null, "", "/");
      inputRef.current?.focus();
    }
  }, []);
  async function submit(event: FormEvent) {
    event.preventDefault();
    const message = draft.trim();
    if (!message || workspace.busy || workspace.loading) return;
    followRef.current = true;
    setDraft("");
    const success = await workspace.send(message);
    if (!success) setDraft(message);
    inputRef.current?.focus();
  }
  const choosePrompt = (prompt: string) => {
    setDraft(prompt);
    inputRef.current?.focus();
  };
  return (
    <div className="chat-layout">
      <section className="chat-primary">
        <header className="chat-page-heading">
          <div>
            <p className="eyebrow">一起，规划下一程</p>
            <h1>出行助手</h1>
          </div>
          <span className="badge neutral">
            <Sparkles size={14} aria-hidden="true" />
            多智能体协同
          </span>
          <button className="button secondary mobile-session-button" onClick={() => setSessionPickerOpen(true)}><MessageSquare size={16} aria-hidden="true" />会话</button>
        </header>
        {workspace.error && (
          <div className="chat-notice">
            <Notice>
              {workspace.error}
              <button
                className="text-button"
                disabled={workspace.busy}
                onClick={() => void workspace.refresh(true)}
              >
                刷新核对结果
              </button>
            </Notice>
          </div>
        )}
        {workspace.pending && (
          <Link href="/actions" className="pending-banner">
            <ShieldCheck size={20} aria-hidden="true" />
            <span>
              <strong>有一项出行操作待你确认</strong>
              <small>核对业务内容后，决定是否执行</small>
            </span>
            <ArrowUpRight size={19} aria-hidden="true" />
          </Link>
        )}
        <div
          className="chat-feed"
          onScroll={(event) => {
            const element = event.currentTarget;
            followRef.current =
              element.scrollHeight - element.scrollTop - element.clientHeight <
              100;
          }}
        >
          {workspace.loading ? (
            <div className="chat-loading">
              <Spinner label="正在读取会话" />
            </div>
          ) : workspace.messages.length === 0 ? (
            <div className="chat-welcome">
              <span className="assistant-symbol">
                <Sparkles size={32} aria-hidden="true" />
              </span>
              <p className="welcome-kicker">你好，{user?.username}</p>
              <h2>下一程，想去哪里？</h2>
              <p className="welcome-description">
                告诉我你的想法，我来协助查询、规划与预订。
                <br className="desktop-only" />
                从出发到抵达，把每个细节安排得更妥当。
              </p>
              <div className="suggestion-grid">
                {suggestions.map(
                  ({ icon: Icon, title, detail, prompt, color }) => (
                    <button
                      className="suggestion-card"
                      key={title}
                      onClick={() => choosePrompt(prompt)}
                      disabled={workspace.busy}
                    >
                      <span className={`service-icon ${color}`}>
                        <Icon size={22} aria-hidden="true" />
                      </span>
                      <span>
                        <strong>{title}</strong>
                        <small>{detail}</small>
                      </span>
                      <ArrowUpRight size={16} aria-hidden="true" />
                    </button>
                  ),
                )}
              </div>
              <button
                className="policy-prompt"
                onClick={() =>
                  choosePrompt(
                    "我想了解出行政策和常见问题，请问你可以帮助解答哪些内容？",
                  )
                }
              >
                也可以问我出行政策与常见问题{" "}
                <ArrowUpRight size={14} aria-hidden="true" />
              </button>
            </div>
          ) : (
            <div className="messages">
              {workspace.messages.map((message, index) => (
                <article
                  className={`message ${message.role} ${message.failed ? "failed" : ""}`}
                  key={`${workspace.sessionId}-${index}`}
                >
                  <div className="message-content">
                    <div className="message-heading">
                      <span className="message-avatar">
                        {message.role === "assistant" ? (
                          <Sparkles size={18} aria-hidden="true" />
                        ) : (
                          user?.username.slice(0, 1)
                        )}
                      </span>
                      <span className="message-author">
                        {message.role === "assistant" ? "旅程助手" : "你"}
                      </span>
                    </div>
                    <div className="message-bubble" aria-busy={message.streaming || undefined}>
                      {message.role === "assistant" && (message.streaming || !!message.steps?.length) && (
                        <ResponseFlow steps={message.steps ?? []} streaming={message.streaming} failed={message.failed} />
                      )}
                      {message.role === "assistant" ? (
                        <>
                          {message.content && <MessageContent content={message.content} />}
                          {message.streaming && <span className="streaming-indicator" role="status">{message.content ? "正在输出…" : "正在处理你的出行请求…"}</span>}
                          {message.failed && <p className="response-interrupted">回复已中断，请刷新核对完整结果。</p>}
                        </>
                      ) : message.content}
                    </div>
                  </div>
                </article>
              ))}
            </div>
          )}
          <div ref={endRef} />
        </div>
        <div className="chat-composer-area">
          <form className="chat-composer" onSubmit={submit}>
            <label className="sr-only" htmlFor="chat-draft">
              发送给出行助手的消息
            </label>
            <textarea
              ref={inputRef}
              id="chat-draft"
              value={draft}
              onChange={(event) => setDraft(event.target.value)}
              onKeyDown={(event) => {
                if (
                  event.key === "Enter" &&
                  !event.shiftKey &&
                  !event.nativeEvent.isComposing
                ) {
                  event.preventDefault();
                  event.currentTarget.form?.requestSubmit();
                }
              }}
              placeholder="说说你的出行计划，或继续追问…"
              rows={3}
              maxLength={12000}
              disabled={workspace.loading || workspace.busy}
            />
            <div className="composer-bottom">
              <span>
                <ShieldCheck size={14} aria-hidden="true" />
                敏感操作将在确认后执行
              </span>
              <button
                className="button primary send-button"
                type="submit"
                aria-label="发送消息"
                disabled={!draft.trim() || workspace.busy || workspace.loading}
              >
                <Send size={18} aria-hidden="true" />
                <span>发送</span>
              </button>
            </div>
          </form>
          <div className="composer-help">
            <span>Enter 发送 · Shift + Enter 换行</span>
            <button
              className="text-button"
              onClick={() => {
                followRef.current = true;
                endRef.current?.scrollIntoView({ block: "end" });
              }}
              aria-label="查看最新消息"
            >
              <ArrowDown size={13} aria-hidden="true" />
              最新消息
            </button>
          </div>
          {!workspace.approvalsEnabled && !workspace.loading && (
            <p className="readonly-hint">
              当前未启用敏感操作确认，可继续咨询和查询。
            </p>
          )}
        </div>
      </section>
      <aside className="conversation-aside" aria-label="会话与执行记录">
        <div className="conversation-aside-heading">
          <h2>我的会话</h2>
          <button
            className="button icon-button secondary"
            aria-label="新建会话"
            title="新建会话"
            disabled={workspace.busy || workspace.loading}
            onClick={() => void workspace.newSession()}
          >
            <Plus size={19} aria-hidden="true" />
          </button>
        </div>
        <SessionPicker />
        <div className="conversation-context">
          <p className="eyebrow">当前会话</p>
          <strong>{selected?.title || "新的出行对话"}</strong>
          <p>查询、预订与确认操作会在本次对话中连续处理。</p>
          <ExecutionLog />
        </div>
        <details className="conversation-help">
          <summary>
            使用小提示
            <ChevronDown size={15} aria-hidden="true" />
          </summary>
          <p>
            提供目的地、日期和人数，会让推荐更准确。批准预订前，请核对旅客、日期与金额。
          </p>
        </details>
      </aside>
      <Dialog open={sessionPickerOpen} title="我的会话" onClose={() => setSessionPickerOpen(false)}><SessionPicker onSelect={() => setSessionPickerOpen(false)} /><ExecutionLog /></Dialog>
    </div>
  );
}
