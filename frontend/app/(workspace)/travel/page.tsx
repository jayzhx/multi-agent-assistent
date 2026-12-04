import type { Metadata } from "next";
import { ChatWorkspace } from "../../../features/chat/chat-workspace";

export const metadata: Metadata = { title: "出行服务 · 行序" };

export default function TravelPage() {
  return <ChatWorkspace />;
}
