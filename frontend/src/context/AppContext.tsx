import React, { createContext, useContext, useEffect, useState } from "react";
import { api } from "../api/client";
import type { AuthStatus, RepositorySummary } from "../api/types";

interface AppContextValue {
  auth: AuthStatus | null;
  repositories: RepositorySummary[];
  selectedRepoId: string | null;
  setSelectedRepoId: (id: string | null) => void;
  loadingContext: boolean;
  refreshAuth: () => Promise<void>;
  refreshRepositories: () => Promise<void>;
}

const AppContext = createContext<AppContextValue | null>(null);

export function AppProvider({ children }: { children: React.ReactNode }) {
  const [auth, setAuth] = useState<AuthStatus | null>(null);
  const [repositories, setRepositories] = useState<RepositorySummary[]>([]);
  const [selectedRepoId, setSelectedRepoIdState] = useState<string | null>(
    localStorage.getItem("maintaineros_selected_repo")
  );
  const [loadingContext, setLoadingContext] = useState(true);

  const setSelectedRepoId = (id: string | null) => {
    setSelectedRepoIdState(id);
    if (id) localStorage.setItem("maintaineros_selected_repo", id);
    else localStorage.removeItem("maintaineros_selected_repo");
  };

  const refreshAuth = async () => {
    try {
      const status = await api.getAuthStatus();
      setAuth(status);
    } catch {
      setAuth({ authenticated: false, oauth_configured: false, user: null });
    }
  };

  const refreshRepositories = async () => {
    try {
      const res = await api.listRepositories(1, 50);
      setRepositories(res.items);
      if (res.items.length > 0 && (!selectedRepoId || !res.items.some((r) => r.id === selectedRepoId))) {
        setSelectedRepoId(res.items[0].id);
      }
    } catch {
      setRepositories([]);
    }
  };

  useEffect(() => {
    (async () => {
      setLoadingContext(true);
      await Promise.all([refreshAuth(), refreshRepositories()]);
      setLoadingContext(false);
    })();
  }, []);

  return (
    <AppContext.Provider
      value={{
        auth,
        repositories,
        selectedRepoId,
        setSelectedRepoId,
        loadingContext,
        refreshAuth,
        refreshRepositories,
      }}
    >
      {children}
    </AppContext.Provider>
  );
}

export function useAppContext() {
  const ctx = useContext(AppContext);
  if (!ctx) throw new Error("useAppContext must be used inside AppProvider");
  return ctx;
}
