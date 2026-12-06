"use client";
import { useRef, useState } from "react";
import { MessageSquare, Plus, Trash2 } from "lucide-react";
import { useWorkspace } from "./workspace-provider";
import { dateTime } from "../../lib/format";
import type { ChatSession } from "../../lib/types";
import { Dialog, Notice } from "../../components/ui";

export function SessionPicker({ onSelect }: { onSelect?: () => void }) {
  const workspace = useWorkspace();
  const [selectedSession, setSelectedSession] = useState<ChatSession | null>(null);
  const [deleting, setDeleting] = useState(false);
  const [deleteFailed, setDeleteFailed] = useState(false);
  const locked = useRef(false);
  const disabled = workspace.busy || workspace.loading || deleting;

  function closeConfirmation() {
    if (!locked.current) setSelectedSession(null);
  }

  async function confirmDelete() {
    if (!selectedSession || locked.current || workspace.busy || workspace.loading) return;
    locked.current = true;
    setDeleting(true);
    setDeleteFailed(false);
    try {
      if (await workspace.deleteSession(selectedSession.session_id)) setSelectedSession(null);
      else setDeleteFailed(true);
    } finally {
      locked.current = false;
      setDeleting(false);
    }
  }

  return <>
    <button className="button secondary new-chat-button" disabled={disabled} onClick={() => { void workspace.newSession().then(onSelect); }}><Plus size={17} aria-hidden="true" />开启新的对话</button>
    <div className="session-list">{workspace.sessions.length ? workspace.sessions.map((session) => <div className="session-row" key={session.session_id}>
      <button className={`session-item ${session.session_id === workspace.sessionId ? 'active' : ''}`} aria-current={session.session_id === workspace.sessionId ? 'true' : undefined} disabled={disabled} onClick={() => { void workspace.activate(session.session_id).then(onSelect); }}><MessageSquare size={17} aria-hidden="true" /><span><strong>{session.title || '新的出行对话'}</strong><small>{dateTime(session.updated_time, true)} · {session.message_count} 条记录</small></span></button>
      <button type="button" className="session-delete" disabled={disabled} aria-label={`删除会话：${session.title || '新的出行对话'}`} title="删除会话" onClick={() => { setDeleteFailed(false); setSelectedSession(session); }}><Trash2 size={15} aria-hidden="true" /></button>
    </div>) : <p className="sidebar-empty">你的出行对话会保存在这里。</p>}</div>
    {selectedSession && <Dialog open title="删除会话" onClose={closeConfirmation}>
      <p className="dialog-copy">确定删除会话“{selectedSession.title || '新的出行对话'}”吗？删除后，聊天记录将无法恢复。</p>
      {deleteFailed && <Notice>{workspace.error || "删除失败，请稍后重试。"}</Notice>}
      <div className="card-actions">
        <button type="button" className="button secondary" disabled={deleting} onClick={closeConfirmation} autoFocus>取消</button>
        <button type="button" className="button danger" disabled={disabled} onClick={() => void confirmDelete()}>{deleting ? "正在删除…" : "确认删除"}</button>
      </div>
    </Dialog>}
  </>;
}
