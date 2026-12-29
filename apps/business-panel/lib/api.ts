import { type CardDesign, createApi } from "@fidelizacion/ui";

export const api = createApi("b");

export interface Mfa {
  challenge_id: string;
  expires_at: string;
  totp_secret: string | null;
  totp_uri: string | null;
  code_required: boolean;
}
export interface Challenge {
  challenge_id: string;
  expires_at: string;
  code_required: boolean;
}
export interface Branch {
  id: string;
  name: string;
  public_code: string;
}
export interface Staff {
  id: string;
  role: "owner" | "admin" | "cashier";
  name: string;
  status: "PENDING" | "ACTIVE" | "DISABLED";
  branch_id: string | null;
  login_code: string | null;
}
export interface Device {
  id: string;
  branch_id: string;
  name: string;
  status: string;
}
export interface Program {
  id: string;
  name: string;
  kind: "STAMPS" | "POINTS" | "CASHBACK";
  rule: Record<string, number | null>;
  status: "ACTIVE" | "PAUSED";
  version: number;
  design: CardDesign;
}
export interface Reward {
  id: string;
  name: string;
  cost: number;
}
export interface Zone {
  branch_id: string;
  latitude: number;
  longitude: number;
  within_200: number | null;
  within_300: number | null;
}
export interface ReviewLink {
  branch_id: string;
  url: string;
}
export interface Payment {
  id: string;
  branch_id: string;
  wallet: string;
  amount_cents: number;
  status: string;
  occurred_at: string;
  payer_name: string | null;
  candidates: string[];
}
export interface PaymentRequest {
  id: string;
  customer_id: string;
  amount_cents: number;
  expires_at: string;
  cash: boolean;
}
export interface Service {
  id: string;
  name: string;
  duration_minutes: number;
  price_cents: number;
  deposit_cents: number;
}
export interface Resource {
  id: string;
  branch_id: string;
  name: string;
  service_ids: string[];
}
export interface Booking {
  id: string;
  resource_id: string;
  service_id: string;
  customer_id: string;
  starts_at: string;
  status: string;
}
export interface Promotion {
  id: string;
  title: string;
  body: string;
  segment: string;
  threshold: number;
  status: string;
  scheduled_at: string;
}
