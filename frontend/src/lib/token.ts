/**
 * Access-token storage. Deliberately the only place in the frontend that
 * touches localStorage for auth — never read/write the token anywhere
 * else, and never console.log it or pass it to any analytics/error
 * reporting call.
 */
const TOKEN_KEY = "documind_access_token";

export function getToken(): string | null {
  return localStorage.getItem(TOKEN_KEY);
}

export function setToken(token: string): void {
  localStorage.setItem(TOKEN_KEY, token);
}

export function clearToken(): void {
  localStorage.removeItem(TOKEN_KEY);
}
