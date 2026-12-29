const LONGEST = 60_000;

let streak = 0;
let quietUntil = 0;

export function noteResponse(status: number, retryAfter: string | null, now = Date.now()) {
  if (status !== 429 && status !== 503) {
    if (status > 0 && status < 500) streak = 0;
    return;
  }
  streak += 1;
  const asked = Number(retryAfter) * 1000 || 0;
  const wait = Math.min(LONGEST, Math.max(asked, 1000 * 2 ** streak));
  quietUntil = Math.max(quietUntil, now + wait);
}

export const mayPoll = (now = Date.now()) => now >= quietUntil;
export const spread = (delay: number, chance = Math.random()) => delay * (0.85 + 0.3 * chance);
