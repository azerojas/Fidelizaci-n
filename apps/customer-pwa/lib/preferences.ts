const CURRENT = "fid-current";

export function currentBusiness(): string | null {
  try {
    return localStorage.getItem(CURRENT);
  } catch {
    return null;
  }
}

export function setCurrentBusiness(tenant: string | null) {
  try {
    if (tenant) localStorage.setItem(CURRENT, tenant);
    else localStorage.removeItem(CURRENT);
  } catch {
    return;
  }
}
