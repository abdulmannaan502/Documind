import axios from "axios";
import { API_BASE_URL } from "./client";
import type { ReadyResponse } from "../types/api";

/** /health and /ready are unauthenticated and outside the /api/v1 prefix
 * boundary used for authenticated calls conceptually, but /ready in this
 * backend does live under /api/v1 — a plain axios call (no interceptors,
 * no token) is used here since these checks must work even when the user
 * is logged out. */
export async function checkReady(): Promise<ReadyResponse> {
  const { data } = await axios.get<ReadyResponse>(`${API_BASE_URL}/api/v1/ready`);
  return data;
}
