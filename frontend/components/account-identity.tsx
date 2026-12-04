import { ChevronRight } from "lucide-react";

export function AccountIdentity({ username }: { username: string }) {
  return (
    <>
      <span className="account-avatar" aria-hidden="true">{username.slice(0, 1).toUpperCase()}</span>
      <span className="account-copy">
        <strong>{username}</strong>
        <span>个人工作空间</span>
      </span>
      <ChevronRight className="account-arrow" size={16} aria-hidden="true" />
    </>
  );
}
