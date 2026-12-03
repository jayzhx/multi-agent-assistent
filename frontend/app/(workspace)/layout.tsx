import type { ReactNode } from "react";
import { WorkspaceProvider } from "../../features/chat/workspace-provider";
import { WorkspaceShell } from "../../components/workspace-shell";
import { ChatPanelProvider } from "../../features/chat/chat-panel-provider";
import "../../features/chat/chat-layout.css";
export default function UserLayout({ children }: { children: ReactNode }) {
  return (
    <WorkspaceProvider>
      <ChatPanelProvider><WorkspaceShell>{children}</WorkspaceShell></ChatPanelProvider>
    </WorkspaceProvider>
  );
}
