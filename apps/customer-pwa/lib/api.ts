import { createApi } from "@fidelizacion/ui";

export const api = createApi("c");
export const POLICY_VERSION = "2026-12-borrador";

export interface Business {
  tenant_id: string;
  name: string;
  category: string;
  marketing: boolean;
  location: boolean;
}

export interface Profile {
  id: string;
  phone: string;
  businesses: Business[];
}

export interface Branch {
  id: string;
  name: string;
  branch_token: string;
}

export interface Challenge {
  challenge_id: string;
  expires_at: string;
  code_required: boolean;
}

export interface Booking {
  id: string;
  branch_id: string;
  starts_at: string;
  status: "PENDING_PAYMENT" | "CONFIRMED" | "COMPLETED" | "NO_SHOW" | "CANCELLED" | "EXPIRED";
  deposit_cents: number;
  hold_expires_at: string | null;
}

export interface Notice {
  id: string;
  tenant_id: string;
  kind: string;
  title: string;
  body: string;
  created_at: string;
  read_at: string | null;
}

export const branchesOf = (tenant: string) =>
  api.get<Branch[]>(`/me/businesses/${tenant}/branches`);
export const joinBusiness = (code: string) =>
  api.post<{ tenant_id: string }>("/me/businesses", { branch_code: code });
