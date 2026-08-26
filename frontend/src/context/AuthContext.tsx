import { createContext, useCallback, useEffect, useState, type ReactNode } from "react";
import * as authApi from "../api/auth";
import { AUTH_EXPIRED_EVENT, ApiError } from "../api/client";
import { clearToken, getToken, setToken } from "../lib/token";
import type { UserResponse } from "../types/api";

interface AuthContextValue {
  user: UserResponse | null;
  isAuthenticated: boolean;
  /** True only while the initial "do I already have a valid session"
   * check is running on first load — pages should show a loading state
   * rather than bouncing straight to /login while this is true. */
  isInitializing: boolean;
  login: (email: string, password: string) => Promise<void>;
  register: (email: string, password: string) => Promise<void>;
  logout: () => void;
  refreshUser: () => Promise<void>;
}

// eslint-disable-next-line react-refresh/only-export-components
export const AuthContext = createContext<AuthContextValue | undefined>(undefined);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<UserResponse | null>(null);
  const [isInitializing, setIsInitializing] = useState(true);

  const refreshUser = useCallback(async () => {
    const current = await authApi.getCurrentUser();
    setUser(current);
  }, []);

  useEffect(() => {
    let cancelled = false;

    async function restoreSession() {
      if (!getToken()) {
        setIsInitializing(false);
        return;
      }
      try {
        const current = await authApi.getCurrentUser();
        if (!cancelled) setUser(current);
      } catch {
        // Token was present but invalid/expired — clearToken() already ran
        // inside the client's response interceptor for a 401; nothing
        // further to do here beyond not setting a user.
      } finally {
        if (!cancelled) setIsInitializing(false);
      }
    }

    restoreSession();
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    function handleAuthExpired() {
      setUser(null);
    }
    window.addEventListener(AUTH_EXPIRED_EVENT, handleAuthExpired);
    return () => window.removeEventListener(AUTH_EXPIRED_EVENT, handleAuthExpired);
  }, []);

  const login = useCallback(async (email: string, password: string) => {
    const token = await authApi.login({ email, password });
    setToken(token.access_token);
    const current = await authApi.getCurrentUser();
    setUser(current);
  }, []);

  const register = useCallback(async (email: string, password: string) => {
    await authApi.register({ email, password });
    // Registration deliberately does not log the user in automatically —
    // matches the backend's own design (POST /auth/register never issues
    // a token; see backend/app/api/v1/auth.py). The caller navigates to
    // /login after a successful register.
  }, []);

  const logout = useCallback(() => {
    clearToken();
    setUser(null);
  }, []);

  const value: AuthContextValue = {
    user,
    isAuthenticated: user !== null,
    isInitializing,
    login,
    register,
    logout,
    refreshUser,
  };

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function isApiError(err: unknown): err is ApiError {
  return err instanceof ApiError;
}
