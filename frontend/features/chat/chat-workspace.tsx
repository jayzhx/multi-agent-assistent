"use client";

import { Form, TextArea } from "../../components/form";

import Link from "next/link";
import { useEffect, useRef, useState, type FormEvent } from "react";
import {
  ArrowDown,
  ArrowUpRight,
  CarFront,
  Hotel,
  MapPinned,
  MessageSquare,
  Send,
  ShieldCheck,
  Plane,
} from "lucide-react";
import { useWorkspace } from "./workspace-provider";
import { useAuth } from "../auth/auth-provider";
import { Dialog, Notice, Spinner } from "../../components/ui";
import { MessageContent } from "./message-content";
import { ResponseFlow } from "./response-flow";
import { AssistantName } from "./assistant-name";
import { useChatPanel } from "./chat-panel-provider";
import { TravelSidebar } from "./travel-sidebar";
import { useTravelPlanner } from "../travel-planning/use-travel-planner";
import { BookingDraftForm, TravelResults } from "./travel-booking";
import { latestDraftLocations } from "../../lib/booking";
import type { BookingAction } from "../../lib/types";

const suggestions = [
  {
    icon: Plane,
    title: "查询航班与高铁",
    detail: "查询国内航班、高铁火车与改签政策",
    prompt: "我想查询国内航班或高铁火车，请帮我确认需要提供哪些出行信息。",
  },
  {
    icon: Hotel,
    title: "查询酒店",
    detail: "挑选酒店，安排入住",
    prompt: "帮我推荐适合出行的酒店，请先了解我的目的地、日期和预算。",
  },
  {
    icon: CarFront,
    title: "查询租车",
    detail: "查询租车与取还车安排",
    prompt: "我想了解租车服务，请帮我规划取车、还车和车型选择。",
  },
  {
    icon: MapPinned,
    title: "目的地咨询",
    detail: "咨询本地游与出行体验",
    prompt: "我想咨询本地游建议，请先了解我的目的地和兴趣。",
  },
];
export function ChatWorkspace() {
  const workspace = useWorkspace();
  const { user } = useAuth();
  const panel = useChatPanel();
  const travelPlanner = useTravelPlanner(user?.id, workspace.sessionId);
  const [draft, setDraft] = useState("");
  const [now, setNow] = useState(() => Date.now());
  const latestDrafts = latestDraftLocations(workspace.messages);
  const endRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);
  const followRef = useRef(true);
  const previousSession = useRef("");
  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now()), 5000);
    return () => window.clearInterval(timer);
  }, []);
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
      window.history.replaceState(null, "", window.location.pathname);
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
  function sendAction(message: string, action: BookingAction) {
    followRef.current = true;
    return workspace.send(message, action);
  }
  const bookingBlocked = workspace.busy || !workspace.pendingReady || !!workspace.pending;
  return (
    <div className={`chat-layout ${workspace.messages.length === 0 ? "is-empty" : ""} ${panel.open && panel.isDocked ? "has-travel-panel" : ""}`}>
      <section className="chat-primary">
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
              <small>可继续查询订单或待审批内容，核对后再决定是否执行</small>
            </span>
            <ArrowUpRight size={19} aria-hidden="true" />
          </Link>
        )}
        <div
          id="chat-feed"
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
              <h2>查询出行信息</h2>
              <p className="welcome-description">
                输入出发地、目的地和日期，查询航班、高铁火车、酒店或租车。
              </p>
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
                          <MessageSquare size={18} aria-hidden="true" />
                        ) : (
                          user?.username.slice(0, 1)
                        )}
                      </span>
                      {message.role === "assistant" ? <AssistantName running={!!message.streaming && !message.failed} />
                        : <span className="message-author">你</span>}
                    </div>
                    <div className="message-bubble" aria-busy={message.streaming || undefined}>
                      {message.role === "assistant" && (message.streaming || !!message.steps?.length || message.startedAt != null) && (
                        <ResponseFlow steps={message.steps ?? []} streaming={message.streaming} failed={message.failed}
                          startedAt={message.startedAt} completedAt={message.completedAt} />
                      )}
                      {message.role === "assistant" ? (
                        <>
                          {message.content && <MessageContent content={message.content} />}
                          {message.result_sets?.map(result => <TravelResults key={result.search_id} result={result}
                            blocked={bookingBlocked || !!message.failed} now={now} onAction={sendAction} onRefine={choosePrompt} />)}
                          {message.booking_drafts?.map(draft => latestDrafts.get(draft.draft_id)?.draft === draft && latestDrafts.get(draft.draft_id)?.messageIndex === index && (
                            <BookingDraftForm key={`${draft.draft_id}-${draft.revision}`} draft={draft}
                              blocked={bookingBlocked || !!message.failed} approvalsEnabled={workspace.approvalsEnabled}
                              now={now} onAction={sendAction} onRefine={choosePrompt} />
                          ))}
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
          <Form className="chat-composer" onSubmit={submit}>
            <label className="sr-only" htmlFor="chat-draft">
              发送给出行助手的消息
            </label>
            <TextArea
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
              placeholder="输入出行需求，例如：明天从上海到北京的航班"
              rows={3}
              maxLength={12000}
              disabled={workspace.loading || workspace.busy}
            />
            <div className="composer-bottom">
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
          </Form>
          {workspace.messages.length === 0 && !workspace.loading && (
            <div className="chat-quick-start">
            <div className="suggestion-grid" aria-label="出行需求快捷入口">
              {suggestions.map(({ icon: Icon, title, detail, prompt }) => (
                <button className="suggestion-card" key={title} title={detail}
                  onClick={() => choosePrompt(prompt)} disabled={workspace.busy}>
                  <Icon size={17} aria-hidden="true" />
                  <strong>{title}</strong>
                </button>
              ))}
            </div>
            <button className="policy-prompt" onClick={() => choosePrompt("我想了解出行政策和常见问题，请问你可以帮助解答哪些内容？")}>
              出行政策与常见问题<ArrowUpRight size={14} aria-hidden="true" />
            </button>
            </div>
          )}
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
      <div id="travel-panel-region" className="travel-panel-region" hidden={!panel.open}>
        {panel.open && (panel.isDocked
          ? <TravelSidebar showHeading={false} planner={travelPlanner} />
          : <Dialog open title="出行辅助" className="travel-panel-dialog" onClose={panel.close}>
              <TravelSidebar showHeading={false} planner={travelPlanner} />
            </Dialog>)}
      </div>
    </div>
  );
}
