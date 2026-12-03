"use client";
import { MessageSquare, Plus } from "lucide-react";
import { useWorkspace } from "./workspace-provider";
import { dateTime } from "../../lib/format";

export function SessionPicker({ onSelect }: { onSelect?: () => void }) {
  const workspace = useWorkspace();
  return <><button className="button secondary new-chat-button" disabled={workspace.busy || workspace.loading} onClick={() => { void workspace.newSession().then(onSelect); }}><Plus size={17} aria-hidden="true" />开启新的对话</button><div className="session-list">{workspace.sessions.length ? workspace.sessions.map((session) => <button key={session.session_id} className={`session-item ${session.session_id === workspace.sessionId ? 'active' : ''}`} aria-current={session.session_id === workspace.sessionId ? 'true' : undefined} disabled={workspace.busy || workspace.loading} onClick={() => { void workspace.activate(session.session_id).then(onSelect); }}><MessageSquare size={17} aria-hidden="true" /><span><strong>{session.title || '新的出行对话'}</strong><small>{dateTime(session.updated_time, true)} · {session.message_count} 条记录</small></span></button>) : <p className="sidebar-empty">你的出行对话会保存在这里。</p>}</div></>;
}
