import { apiClient } from "./client";
import type { AskRequest, AskResponse } from "../types/api";

export async function ask(body: AskRequest): Promise<AskResponse> {
  const { data } = await apiClient.post<AskResponse>("/ask", body);
  return data;
}
