"use client";

import { createContext, useContext, useEffect, useState, type ReactNode } from "react";

type ChatPanelState = {
  open: boolean;
  isDocked: boolean;
  toggle: () => void;
  close: () => void;
};
const ChatPanelContext = createContext<ChatPanelState | null>(null);
const preferenceKey = "travelflow:travel-panel";

function preserveReadingPosition() {
  const feed = document.getElementById("chat-feed");
  if (!feed) return () => {};
  const bounds = feed.getBoundingClientRect();
  const atBottom = feed.scrollHeight - feed.scrollTop - feed.clientHeight < 100;
  const anchor = Array.from(feed.querySelectorAll<HTMLElement>(".message-markdown > *, .message.user"))
    .find(element => { const rect = element.getBoundingClientRect(); return rect.bottom > bounds.top && rect.top < bounds.bottom; });
  const offset = anchor ? anchor.getBoundingClientRect().top - bounds.top : 0;
  return () => {
    if (!feed.isConnected) return;
    if (atBottom) feed.scrollTop = feed.scrollHeight;
    else if (anchor?.isConnected) feed.scrollTop += anchor.getBoundingClientRect().top - feed.getBoundingClientRect().top - offset;
  };
}

export function ChatPanelProvider({ children }: { children: ReactNode }) {
  const [open, setOpen] = useState(false);
  const [isDocked, setDocked] = useState(false);
  useEffect(() => {
    const media = window.matchMedia("(min-width: 1100px)");
    let initiallyOpen = media.matches;
    try {
      initiallyOpen = media.matches && sessionStorage.getItem(preferenceKey) !== "closed";
    } catch { /* 浏览器禁用存储时，仍可正常展开和收起。 */ }
    setDocked(media.matches);
    setOpen(initiallyOpen);
    const resize = () => {
      setDocked(media.matches);
      setOpen(false);
    };
    media.addEventListener("change", resize);
    return () => media.removeEventListener("change", resize);
  }, []);

  function changeVisibility(next: boolean) {
    // 分栏重排时保持当前段落；原本在底部时继续跟随最新内容。
    const restorePosition = isDocked ? preserveReadingPosition() : undefined;
    setOpen(next);
    if (restorePosition) window.requestAnimationFrame(restorePosition);
    // 仅记住桌面界面的开关，不存储会话或订单内容。
    if (isDocked) {
      try { sessionStorage.setItem(preferenceKey, next ? "open" : "closed"); }
      catch { /* 存储不可用不影响当前页面操作。 */ }
    }
  }
  return <ChatPanelContext.Provider value={{ open, isDocked,
    toggle: () => changeVisibility(!open), close: () => changeVisibility(false) }}>
    {children}
  </ChatPanelContext.Provider>;
}

export function useChatPanel() {
  const value = useContext(ChatPanelContext);
  if (!value) throw new Error("出行辅助栏状态未初始化");
  return value;
}
