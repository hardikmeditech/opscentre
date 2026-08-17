import React, { useEffect, useState } from "react";
import api from "@/lib/api";
import { Card, CardContent } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { Link } from "react-router-dom";
import {
  PackageCheck, TruckIcon, FileText, AlertTriangle, Receipt, Wallet,
  Gavel, ShieldCheck, ListChecks, Factory, TrendingUp, ArrowUpRight, Sparkles
} from "lucide-react";
import {
  BarChart, Bar, XAxis, YAxis, Tooltip, ResponsiveContainer, CartesianGrid,
  PieChart, Pie, Cell, Legend, LineChart, Line,
} from "recharts";
import { formatCurrency, formatNumber, STATUS_BADGE } from "@/lib/constants";
import { useAuth } from "@/lib/auth";
import ApprovalQueueWidget from "@/components/ApprovalQueueWidget";

const KPI = ({ label, value, sub, icon: Icon, accent = "slate", testid }) => (
  <Card className="border-slate-200 hover:shadow-md transition-shadow" data-testid={testid}>
    <CardContent className="p-5">
      <div className="flex items-start justify-between">
        <div>
          <div className="text-[11px] uppercase tracking-[0.14em] text-slate-500 font-semibold">{label}</div>
          <div className="text-3xl font-bold text-slate-900 mt-2 font-[Manrope]">{value}</div>
          {sub && <div className="text-xs text-slate-500 mt-1.5">{sub}</div>}
        </div>
        <div className={`h-10 w-10 rounded-lg bg-${accent}-50 text-${accent}-600 flex items-center justify-center`}>
          <Icon className="h-5 w-5" />
        </div>
      </div>
    </CardContent>
  </Card>
);

const COLORS = ["#0f172a", "#3b82f6", "#10b981", "#f59e0b", "#ef4444", "#8b5cf6", "#64748b"];

export default function DashboardPage() {
  const [kpis, setKpis] = useState(null);
  const [alerts, setAlerts] = useState([]);
  const [loading, setLoading] = useState(true);
  const { user } = useAuth();

  // One-shot dashboard fetch on mount; `api` is a stable module import.
  useEffect(() => {
    let mounted = true;
    Promise.all([api.get("/dashboard/kpis"), api.get("/dashboard/alerts")])
      .then(([k, a]) => {
        if (!mounted) return;
        setKpis(k.data);
        setAlerts(a.data.alerts || []);
      })
      .finally(() => mounted && setLoading(false));
    return () => { mounted = false; };
  }, []);

  if (loading) {
    return (
      <div className="p-4 sm:p-6 lg:p-8 space-y-6">
        <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
          {[1, 2, 3, 4, 5, 6, 7, 8].map((i) => (
            <Skeleton key={i} className="h-28" />
          ))}
        </div>
      </div>
    );
  }

  if (!kpis) return null;

  const stageData = Object.entries(kpis.sales_pipeline?.by_stage || {}).map(([k, v]) => ({ name: k, value: v }));
  const expTrend = kpis.expense_trend || [];
  const personData = kpis.tasks_by_person || [];

  return (
    <div className="p-4 sm:p-6 lg:p-8 space-y-6" data-testid="dashboard-page">
      {/* Header */}
      <div className="flex items-end justify-between gap-4 flex-wrap">
        <div>
          <div className="text-xs uppercase tracking-[0.18em] text-slate-500 font-semibold">Owner Console</div>
          <h1 className="text-2xl md:text-3xl font-bold text-slate-900 mt-1">Hello, {user?.name?.split(" ")[0]}</h1>
          <p className="text-sm text-slate-500 mt-1">Here's what's happening across HARDIK MEDITECH today.</p>
        </div>
        <div className="flex items-center gap-2">
          <Link to="/ai-report">
            <Button className="bg-slate-900 hover:bg-slate-800" data-testid="generate-ai-report-cta">
              <Sparkles className="h-4 w-4 mr-2 text-amber-300" /> Generate AI Weekly Report
            </Button>
          </Link>
        </div>
      </div>

      {/* KPI Grid */}
      <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
        <KPI label="Active POs" value={kpis.po.active} sub={`${kpis.po.total} total · ${kpis.po.delayed} delayed`} icon={FileText} accent="blue" testid="kpi-po-active" />
        <KPI label="Dispatch Pending" value={kpis.dispatch_pending} sub="Awaiting delivery" icon={TruckIcon} accent="amber" testid="kpi-dispatch-pending" />
        <KPI label="Installation Pending" value={kpis.installation_pending} sub="Field engineer queue" icon={PackageCheck} accent="violet" testid="kpi-installation-pending" />
        <KPI label="Production Stock" value={formatNumber(kpis.production_stock)} sub="Units in inventory" icon={Factory} accent="emerald" testid="kpi-stock" />
        <KPI label="Monthly Expenses" value={formatCurrency(kpis.monthly_expenses)} sub="This month" icon={Receipt} accent="rose" testid="kpi-monthly-expenses" />
        <KPI label="Sales Pipeline" value={formatCurrency(kpis.sales_pipeline.value)} sub="Open leads value" icon={TrendingUp} accent="emerald" testid="kpi-sales-pipeline" />
        <KPI label="Open Tenders" value={kpis.tenders.open} sub={`${kpis.tenders.bidding} actively bidding`} icon={Gavel} accent="blue" testid="kpi-tenders" />
        <KPI label="Pending Tasks" value={kpis.tasks.pending} sub={`${kpis.tasks.delayed} delayed`} icon={ListChecks} accent="amber" testid="kpi-tasks" />
      </div>

      {/* Alerts + Cert + Sales Pipeline */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        <Card className="border-slate-200 lg:col-span-2" data-testid="alerts-card">
          <CardContent className="p-5">
            <div className="flex items-center justify-between mb-4">
              <div>
                <div className="text-xs uppercase tracking-wider text-slate-500 font-semibold">Critical Alerts</div>
                <div className="text-base font-semibold text-slate-900 mt-0.5">Needs your attention</div>
              </div>
              <Badge variant="outline" className="border-red-200 text-red-600 bg-red-50">{alerts.length}</Badge>
            </div>
            <div className="space-y-2 max-h-80 overflow-y-auto scrollbar-thin">
              {alerts.length === 0 && (
                <div className="text-sm text-slate-500 py-8 text-center">All clear. No critical alerts.</div>
              )}
              {alerts.map((a, idx) => (
                <Link
                  key={`${a.module}-${a.record_id}-${a.type}-${idx}`}
                  to={`/m/${a.module}`}
                  className="block p-3 rounded-md border border-slate-200 hover:bg-slate-50 transition-colors"
                  data-testid={`alert-row-${idx}`}
                >
                  <div className="flex items-start gap-3">
                    <AlertTriangle className={`h-4 w-4 mt-0.5 ${a.severity === "danger" ? "text-red-500" : "text-amber-500"}`} />
                    <div className="flex-1 min-w-0">
                      <div className="text-sm font-medium text-slate-900 truncate">{a.title}</div>
                      <div className="text-xs text-slate-500 truncate">{a.subtitle}</div>
                    </div>
                    <ArrowUpRight className="h-4 w-4 text-slate-400" />
                  </div>
                </Link>
              ))}
            </div>
          </CardContent>
        </Card>

        <Card className="border-slate-200" data-testid="certificate-card">
          <CardContent className="p-5">
            <div className="flex items-center gap-2 mb-3">
              <ShieldCheck className="h-4 w-4 text-blue-600" />
              <div className="text-xs uppercase tracking-wider text-slate-500 font-semibold">Certificates & PBG</div>
            </div>
            <div className="mt-4">
              <div className="text-[10px] uppercase tracking-wider text-slate-400 font-semibold mb-2">Certificate Expiry</div>
              <div className="space-y-2">
                {[
                  { l: "Already Expired", v: kpis.certificates.expired, c: "bg-red-500" },
                  { l: "Within 30 days", v: kpis.certificates.in_30d, c: "bg-amber-500" },
                  { l: "Within 60 days", v: kpis.certificates.in_60d, c: "bg-yellow-400" },
                  { l: "Within 90 days", v: kpis.certificates.in_90d, c: "bg-emerald-500" },
                ].map((b) => (
                  <div key={b.l} className="flex items-center justify-between">
                    <div className="flex items-center gap-2">
                      <span className={`h-2 w-2 rounded-full ${b.c}`} />
                      <span className="text-sm text-slate-700">{b.l}</span>
                    </div>
                    <span className="text-sm font-bold text-slate-900">{b.v}</span>
                  </div>
                ))}
              </div>
            </div>
            {kpis.pbg && (
              <div className="mt-4 pt-4 border-t border-slate-100">
                <div className="text-[10px] uppercase tracking-wider text-slate-400 font-semibold mb-2">PBG (Bank Guarantee) Expiry</div>
                <div className="space-y-2">
                  {[
                    { l: "Already Expired", v: kpis.pbg.expired, c: "bg-red-500" },
                    { l: "Within 30 days", v: kpis.pbg.in_30d, c: "bg-amber-500" },
                    { l: "Within 60 days", v: kpis.pbg.in_60d, c: "bg-yellow-400" },
                  ].map((b) => (
                    <div key={b.l} className="flex items-center justify-between">
                      <div className="flex items-center gap-2">
                        <span className={`h-2 w-2 rounded-full ${b.c}`} />
                        <span className="text-sm text-slate-700">{b.l}</span>
                      </div>
                      <span className="text-sm font-bold text-slate-900">{b.v}</span>
                    </div>
                  ))}
                </div>
              </div>
            )}
            <Link to="/m/certificates" className="block mt-4 text-xs font-semibold text-blue-600 hover:text-blue-700">
              View certificate registry →
            </Link>
          </CardContent>
        </Card>
      </div>

      {/* Charts */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        <Card className="border-slate-200 lg:col-span-2" data-testid="expense-trend-card">
          <CardContent className="p-5">
            <div className="text-xs uppercase tracking-wider text-slate-500 font-semibold mb-1">Expense Trend</div>
            <div className="text-base font-semibold text-slate-900 mb-4">Last 6 months</div>
            <div style={{ width: "100%", height: 260 }}>
              <ResponsiveContainer>
                <LineChart data={expTrend.length ? expTrend : [{ month: "—", amount: 0 }]}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                  <XAxis dataKey="month" stroke="#94a3b8" fontSize={11} />
                  <YAxis stroke="#94a3b8" fontSize={11} tickFormatter={(v) => `₹${Math.round(v / 1000)}K`} />
                  <Tooltip
                    contentStyle={{ borderRadius: 8, border: "1px solid #e2e8f0", fontSize: 12 }}
                    formatter={(v) => [formatCurrency(v), "Amount"]}
                  />
                  <Line type="monotone" dataKey="amount" stroke="#0f172a" strokeWidth={2.5} dot={{ r: 4, fill: "#0f172a" }} />
                </LineChart>
              </ResponsiveContainer>
            </div>
          </CardContent>
        </Card>

        <Card className="border-slate-200" data-testid="pipeline-stage-card">
          <CardContent className="p-5">
            <div className="text-xs uppercase tracking-wider text-slate-500 font-semibold mb-1">Sales Pipeline</div>
            <div className="text-base font-semibold text-slate-900 mb-4">By stage</div>
            <div style={{ width: "100%", height: 240 }}>
              <ResponsiveContainer>
                <PieChart>
                  <Pie
                    data={stageData.length ? stageData : [{ name: "No data", value: 1 }]}
                    cx="50%" cy="50%" innerRadius={48} outerRadius={80} dataKey="value" paddingAngle={2}
                  >
                    {stageData.map((entry, i) => (
                      <Cell key={entry.name || `stage-${i}`} fill={COLORS[i % COLORS.length]} />
                    ))}
                  </Pie>
                  <Tooltip contentStyle={{ borderRadius: 8, border: "1px solid #e2e8f0", fontSize: 12 }} />
                  <Legend wrapperStyle={{ fontSize: 11 }} />
                </PieChart>
              </ResponsiveContainer>
            </div>
          </CardContent>
        </Card>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <ApprovalQueueWidget />
        <Card className="border-slate-200" data-testid="task-person-card">
          <CardContent className="p-5">
            <div className="text-xs uppercase tracking-wider text-slate-500 font-semibold mb-1">Pending Tasks</div>
            <div className="text-base font-semibold text-slate-900 mb-4">By person</div>
            <div style={{ width: "100%", height: 260 }}>
              <ResponsiveContainer>
                <BarChart data={personData.length ? personData : [{ person: "—", count: 0 }]} layout="vertical">
                  <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" horizontal={false} />
                  <XAxis type="number" stroke="#94a3b8" fontSize={11} />
                  <YAxis dataKey="person" type="category" stroke="#94a3b8" fontSize={11} width={120} />
                  <Tooltip contentStyle={{ borderRadius: 8, border: "1px solid #e2e8f0", fontSize: 12 }} />
                  <Bar dataKey="count" fill="#0f172a" radius={[0, 4, 4, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </CardContent>
        </Card>

        <Card className="border-slate-200" data-testid="department-card">
          <CardContent className="p-5">
            <div className="text-xs uppercase tracking-wider text-slate-500 font-semibold mb-1">Department Load</div>
            <div className="text-base font-semibold text-slate-900 mb-4">All tasks by department</div>
            <div style={{ width: "100%", height: 260 }}>
              <ResponsiveContainer>
                <BarChart data={kpis.departments.length ? kpis.departments : [{ department: "—", count: 0 }]}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                  <XAxis dataKey="department" stroke="#94a3b8" fontSize={11} />
                  <YAxis stroke="#94a3b8" fontSize={11} />
                  <Tooltip contentStyle={{ borderRadius: 8, border: "1px solid #e2e8f0", fontSize: 12 }} />
                  <Bar dataKey="count" fill="#3b82f6" radius={[4, 4, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
