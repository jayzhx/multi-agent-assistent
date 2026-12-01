import type { ReactNode } from "react";
import { WorkspaceProvider } from "../../features/chat/workspace-provider";
import { WorkspaceShell } from "../../components/workspace-shell";
export default function UserLayout({ children }: { children: ReactNode }) {
  return (
    <WorkspaceProvider>
      <WorkspaceShell>{children}</WorkspaceShell>
    </WorkspaceProvider>
  );
}
