import { apiClient } from "./client";
import type { SearchRequest, SearchResponse } from "../types/api";

export async function search(body: SearchRequest): Promise<SearchResponse> {
  const { data } = await apiClient.post<SearchResponse>("/search", body);
  return data;
}
