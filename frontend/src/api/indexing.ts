import { apiClient } from "./client";
import type { IndexResponse, IndexStatusResponse } from "../types/api";

export async function indexDocument(id: string): Promise<IndexResponse> {
  const { data } = await apiClient.post<IndexResponse>(`/documents/${id}/index`);
  return data;
}

export async function getIndexStatus(id: string): Promise<IndexStatusResponse> {
  const { data } = await apiClient.get<IndexStatusResponse>(`/documents/${id}/index-status`);
  return data;
}
