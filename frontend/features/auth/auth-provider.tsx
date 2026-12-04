"use client";

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { api, errorMessage, LOGIN_EXPIRED_MESSAGE } from "../../lib/api";
import type { AuthPayload, AuthUser } from "../../lib/types";

type AuthContextValue = {
  user: AuthUser | null;
  loading: boolean;
  error: string;
  restore: () => Promise<void>;
  setUser: (user: AuthUser | null) => void;
  logout: () => Promise<void>;
};
const AuthContext = createContext<AuthContextValue | null>(null);
export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, updateUser] = useState<AuthUser | null>(null);
  const revision = useRef(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const restore = useCallback(async () => {
    const requestVersion = ++revision.current;
    setLoading(true);
    setError("");
    try {
      const data = await api<AuthPayload>("/auth/me");
      if (requestVersion === revision.current)
        updateUser(data.authenticated ? (data.user ?? null) : null);
    } catch (error) {
      if (requestVersion === revision.current) setError(errorMessage(error));
    } finally {
      if (requestVersion === revision.current) setLoading(false);
    }
  }, []);
  const setUser = useCallback((nextUser: AuthUser | null) => {
    revision.current += 1;
    updateUser(nextUser);
    setLoading(false);
    setError("");
  }, []);
  useEffect(() => {
    void restore();
    const expire = () => {
      setUser(null);
      setError(LOGIN_EXPIRED_MESSAGE);
    };
    window.addEventListener("travel:unauthorized", expire);
    return () => {
      revision.current += 1;
      window.removeEventListener("travel:unauthorized", expire);
    };
  }, [restore, setUser]);
  async function logout() {
    await api("/auth/logout", { method: "POST" });
    setUser(null);
    setError("");
  }
  return (
    <AuthContext.Provider
      value={{ user, loading, error, restore, setUser, logout }}
    >
      {children}
    </AuthContext.Provider>
  );
}
export function useAuth() {
  const value = useContext(AuthContext);
  if (!value) throw new Error("认证上下文未初始化");
  return value;
}
