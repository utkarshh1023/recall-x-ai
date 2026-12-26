import { useQueryClient } from "@tanstack/react-query";
import { createContext, type ReactNode, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { api, refresh, setToken, whenSignedOut } from "./api";
import type { User } from "./types";

interface Session { access_token: string; user: User }
interface Auth { user: User | null; ready: boolean; signIn: (s: Session) => void; signOut: () => Promise<void>; setUser: (u: User) => void }
const Context = createContext<Auth>(null!);
export const useAuth = () => useContext(Context);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [ready, setReady] = useState(false);
  const cache = useQueryClient();
  const clear = useCallback(() => { setToken(""); setUser(null); cache.clear(); }, [cache]);
  useEffect(() => {
    whenSignedOut(clear);
    refresh().then((u) => { setUser(u); setReady(true); });
  }, [clear]);
  const value = useMemo<Auth>(() => ({
    user, ready, setUser,
    signIn: (s) => { cache.clear(); setToken(s.access_token); setUser(s.user); },
    signOut: async () => { await api.post("/auth/logout").catch(() => {}); clear(); },
  }), [user, ready, cache, clear]);
  return <Context value={value}>{children}</Context>;
}
