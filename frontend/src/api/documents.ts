import { apiClient } from "./client";
import type { DocumentListResponse, DocumentResponse } from "../types/api";

export async function uploadDocument(file: File, onProgress?: (percent: number) => void): Promise<DocumentResponse> {
  const form = new FormData();
  form.append("file", file);
  const { data } = await apiClient.post<DocumentResponse>("/documents", form, {
    headers: { "Content-Type": "multipart/form-data" },
    onUploadProgress: (event) => {
      if (onProgress && event.total) {
        onProgress(Math.round((event.loaded / event.total) * 100));
      }
    },
  });
  return data;
}

export async function listDocuments(limit = 100, offset = 0): Promise<DocumentListResponse> {
  const { data } = await apiClient.get<DocumentListResponse>("/documents", { params: { limit, offset } });
  return data;
}

export async function getDocument(id: string): Promise<DocumentResponse> {
  const { data } = await apiClient.get<DocumentResponse>(`/documents/${id}`);
  return data;
}

export async function deleteDocument(id: string): Promise<void> {
  await apiClient.delete(`/documents/${id}`);
}

/** Returns a same-origin-authenticated Blob URL for viewing/downloading the
 * original file — the download endpoint requires the same Bearer token as
 * every other API call, so a plain <a href> to the backend URL would 401;
 * fetching via apiClient (which attaches the token) and building an object
 * URL is what makes an <iframe>/<a download> actually work. */
export async function fetchDocumentBlobUrl(id: string): Promise<string> {
  const { data } = await apiClient.get(`/documents/${id}/download`, { responseType: "blob" });
  return URL.createObjectURL(data as Blob);
}
