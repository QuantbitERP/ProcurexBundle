export type Supplier = {
  supplierName: string;
  supplierType: string;
  pan: string;
  gstNo: string;
  gstCategory?: string;
  isMsme: boolean;
  addressLine1: string;
  addressLine2: string;
  city: string;
  state: string;
  country: string;
  postalCode: string;
  email: string;
  contactNo: string;
  password?: string;
  status?: string;
  role?: string;
  access?: string[];
};

const SUPPLIERS_KEY = "procurex.suppliers";
const SESSION_KEY = "procurex.session";
const ROLE_KEY = "procurex.role";

function safeWindow(): Window | null {
  return typeof window !== "undefined" ? window : null;
}

export function setRole(role: string) {
  safeWindow()?.localStorage.setItem(ROLE_KEY, role);
}

export function getRole(): string {
  const role = safeWindow()?.localStorage.getItem(ROLE_KEY);
  if (role) return role;
  return getSession() ? "Supplier" : "Supplier";
}

export function getSuppliers(): Supplier[] {
  const w = safeWindow();
  if (!w) return [];
  try {
    return JSON.parse(w.localStorage.getItem(SUPPLIERS_KEY) ?? "[]");
  } catch {
    return [];
  }
}

export function saveSupplier(s: Supplier) {
  const w = safeWindow();
  if (!w) return;
  const list = getSuppliers().filter((x) => x.email.toLowerCase() !== s.email.toLowerCase());
  list.push(s);
  w.localStorage.setItem(SUPPLIERS_KEY, JSON.stringify(list));
}

export function findSupplier(email: string): Supplier | undefined {
  return getSuppliers().find((s) => s.email.toLowerCase() === email.toLowerCase());
}

export function setSession(email: string) {
  safeWindow()?.localStorage.setItem(SESSION_KEY, email);
}

export function getSession(): string | null {
  return safeWindow()?.localStorage.getItem(SESSION_KEY) ?? null;
}

export async function clearSession() {
  forgetSession();
  try {
    const res = await fetch("/api/method/logout", { method: "POST" });
    if (res.ok) return;
    // The token goes stale if Desk logged in again since this tab loaded. Get the current one and retry.
    const page = await (await fetch("/procurex", { credentials: "include" })).text();
    const token = page.match(/window\.csrf_token="([^"]+)"/)?.[1];
    if (token) {
      await fetch("/api/method/logout", { method: "POST", headers: { "X-Frappe-CSRF-Token": token } });
    }
  } catch (err) {
    console.error("Failed to call backend logout", err);
  }
}

let lastVerifiedTime = 0;
let verifiedUser = "";
const VERIFICATION_CACHE_MS = 5 * 60 * 1000; // 5 minutes session verification cache

/** The user Frappe says is signed in. It changes when someone logs in or out in another tab. */
function frappeUser(): string {
  const match = safeWindow()?.document.cookie.match(/(?:^|;)\s*user_id=([^;]*)/);
  return match ? decodeURIComponent(match[1]) : "";
}

/** Call this immediately after a successful login to prevent syncSession from
 *  making a redundant get_current_supplier call when we already have fresh data. */
export function markSessionVerified() {
  lastVerifiedTime = Date.now();
  verifiedUser = frappeUser();
}

/** True once Frappe's signed-in user is no longer the one this tab checked. */
export function sessionChanged(): boolean {
  return verifiedUser !== "" && frappeUser() !== verifiedUser;
}

function forgetSession() {
  safeWindow()?.localStorage.removeItem(SESSION_KEY);
  safeWindow()?.localStorage.removeItem(ROLE_KEY);
  lastVerifiedTime = 0;
}

/** Frappe's session decides who is signed in, including a login made from Desk. */
export async function syncSession(): Promise<Supplier | null> {
  const email = getSession();
  const cached = email ? findSupplier(email) : undefined;

  if (cached?.access && frappeUser() === verifiedUser && Date.now() - lastVerifiedTime < VERIFICATION_CACHE_MS) {
    return cached;
  }

  try {
    // GET needs no CSRF token, which may be stale if the login happened in another tab
    const res = await fetch("/api/method/procurex.api.get_current_supplier", { credentials: "include" });

    if (res.ok) {
      const supplier: Supplier | undefined = (await res.json()).message;
      if (supplier) {
        saveSupplier(supplier);
        setSession(supplier.email);
        setRole(supplier.role || "Supplier");
        markSessionVerified();
        return supplier;
      }
    }
    if (res.ok || res.status < 500) {
      forgetSession();
      return null;
    }
  } catch (error) {
    console.error("Error syncing session with Frappe", error);
  }
  // Server or network trouble: keep showing what we last knew. The APIs still enforce access.
  return cached ?? null;
}
