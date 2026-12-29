import type { CardDesign } from "./design.ts";
import { balanceText } from "./format.ts";

export interface Reward {
  id: string;
  name: string;
  cost: number;
  available: boolean;
}

export interface CardData {
  account_id: string;
  tenant_id: string;
  program_name: string;
  kind: "STAMPS" | "POINTS" | "CASHBACK";
  balance: number;
  rewards: Reward[];
  design?: CardDesign;
  logo_id?: string | null;
}

export const MAX_SLOTS = 15;

export function nextGoal(card: CardData): Reward | undefined {
  const sorted = [...card.rewards].sort((a, b) => a.cost - b.cost);
  return sorted.find((reward) => reward.cost > card.balance) ?? sorted.at(-1);
}

export function missingFor(card: CardData): number {
  const goal = nextGoal(card);
  return goal ? Math.max(goal.cost - card.balance, 0) : 0;
}

export function progressText(card: CardData): string {
  const goal = nextGoal(card);
  if (!goal) return `Tienes ${balanceText(card.kind, card.balance)}`;
  const missing = missingFor(card);
  if (missing === 0) return `Completaste tu tarjeta. Tienes ${goal.name}.`;
  const verb = missing === 1 && card.kind !== "CASHBACK" ? "Te falta" : "Te faltan";
  return `${verb} ${balanceText(card.kind, missing)} para ${goal.name}`;
}

export function extraStamps(card: CardData): number {
  const goal = nextGoal(card);
  return card.kind === "STAMPS" && goal ? Math.max(card.balance - goal.cost, 0) : 0;
}
