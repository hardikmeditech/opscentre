export const ROLE_LABELS = {
  admin: "Owner / Admin",
  dept_head: "Department Head",
  dispatch: "Dispatch Team",
  production: "Production Team",
  procurement: "Procurement Team",
  tender: "Tender Team",
  sales: "Sales Team",
  accounts: "Accounts Team",
  rnd: "R&D Team",
  store: "Store / Factory Team",
  engineer: "Field Engineer",
  staff: "Staff",
};

export const ROLES = Object.keys(ROLE_LABELS);

export const STATUS_BADGE = (status) => {
  const s = (status || "").toLowerCase();
  if (["completed", "approved", "won", "active", "paid", "delivered", "selected", "passed", "submitted", "closed"].some(k => s.includes(k))) {
    return "bg-emerald-50 text-emerald-700 border-emerald-200";
  }
  if (["delayed", "rejected", "lost", "failed", "expired", "inactive", "cancelled"].some(k => s.includes(k))) {
    return "bg-red-50 text-red-700 border-red-200";
  }
  if (["pending", "on hold", "awaiting", "reviewing", "negotiation"].some(k => s.includes(k))) {
    return "bg-amber-50 text-amber-700 border-amber-200";
  }
  if (["in progress", "in transit", "scheduled", "demo planned", "will bid"].some(k => s.includes(k))) {
    return "bg-blue-50 text-blue-700 border-blue-200";
  }
  if (["new", "not started", "received"].some(k => s.includes(k))) {
    return "bg-slate-100 text-slate-700 border-slate-200";
  }
  return "bg-slate-100 text-slate-700 border-slate-200";
};

export const formatCurrency = (n) => {
  if (n == null || n === "") return "—";
  const num = Number(n);
  if (isNaN(num)) return n;
  return new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", maximumFractionDigits: 0 }).format(num);
};

export const formatNumber = (n) => {
  if (n == null || n === "") return "—";
  const num = Number(n);
  if (isNaN(num)) return n;
  return new Intl.NumberFormat("en-IN").format(num);
};
