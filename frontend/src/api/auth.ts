import { apiClient } from "./client";
import type { LoginRequest, RegisterRequest, TokenResponse, UserResponse } from "../types/api";

export async function register(body: RegisterRequest): Promise<UserResponse> {
  const { data } = await apiClient.post<UserResponse>("/auth/register", body);
  return data;
}

export async function login(body: LoginRequest): Promise<TokenResponse> {
  const { data } = await apiClient.post<TokenResponse>("/auth/login", body);
  return data;
}

export async function getCurrentUser(): Promise<UserResponse> {
  const { data } = await apiClient.get<UserResponse>("/auth/me");
  return data;
}
