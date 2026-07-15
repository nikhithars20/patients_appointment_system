import { Fragment, useState } from "react";
import { createFileRoute, Link } from "@tanstack/react-router";
import { useQuery } from "@tanstack/react-query";
import {
  Bar, BarChart, CartesianGrid, Cell, Pie, PieChart,
  ResponsiveContainer, Tooltip, XAxis, YAxis,
} from "recharts";
import { fetchPatients, refreshCache, type Patient, type FetchPatientsParams } from "../lib/api";

export const Route = createFileRoute("/")({
  head: () => ({
    meta: [
      { title: "Stance Health — All Patients Analytics" },
      { name: "description", content: "Enterprise-level real-time booking analytics for all patients." },
    ],
  }),
  component: Dashboard,
});

function Dashboard() {
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(50);
  const [search, setSearch] = useState("");
  const [debouncedSearch, setDebouncedSearch] = useState("");
  const [sortBy, setSortBy] = useState("rank");
  const [sortDir, setSortDir] = useState<"asc" | "desc">("asc");
  const [minAppts, setMinAppts] = useState(0);
  const [expanded, setExpanded] = useState<string | null>(null);

  // Debounce search
  const [searchTimeout, setSearchTimeout] = useState<ReturnType<typeof setTimeout> | null>(null);
  const handleSearch = (val: string) => {
    setSearch(val);
    if (searchTimeout) clearTimeout(searchTimeout);
    const t = setTimeout(() => { setDebouncedSearch(val); setPage(1); }, 400);
    setSearchTimeout(t);
  };

  const params: FetchPatientsParams = {
    page, pageSize, search: debouncedSearch, sortBy, sortDir, minAppointments: minAppts,
  };

  const { data, isLoading, isError, error, dataUpdatedAt, refetch } = useQuery({
    queryKey: ["patients", params],
    queryFn: () => fetchPatients(params),
    refetchInterval: 30000,
    staleTime: 10000,
    keepPreviousData: true,
  } as any);

  const patients = data?.patients ?? [];
  const pagination = data?.pagination;
  const summary = data?.summary;

  const distribution = summary?.top10TimeSlots?.map((s) => ({ slot: s.time, count: s.count })) ?? [];

  const toggleSort = (key: string) => {
    if (sortBy === key) setSortDir(sortDir === "asc" ? "desc" : "asc");
    else { setSortBy(key); setSortDir("asc"); }
    setPage(1);
  };

  const handleRefresh = async () => {
    await refreshCache();
    refetch();
  };

  const exportCSV = () => {
    const header = ["Rank", "Patient", "Email", "Phone", "Total Appointments", "Most Popular Time", "Times at Slot"];
    const rows = patients.map((p) => [p.rank, p.patientName, p.email, p.phone, p.totalAppointments, p.mostPopularBookingTime, p.timesBookedAtThatSlot]);
    const csv = [header, ...rows].map((r) => r.map((c) => `"${c}"`).join(",")).join("\n");
    const blob = new Blob([csv], { type: "text/csv" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `patients_page${page}.csv`;
    a.click();
    URL.revokeObjectURL(url);
  };

  if (isError) {
    return (
      <div className="flex min-h-screen flex-col items-center justify-center gap-2 text-sm text-destructive">
        <p>Error: {(error as Error).message}</p>
        <p className="text-muted-foreground">Backend: <code>uvicorn app.main:app --reload --port 8000</code></p>
      </div>
    );
  }

  const lastUpdate = dataUpdatedAt ? new Date(dataUpdatedAt).toLocaleTimeString() : "";

  return (
    <div className="flex min-h-screen flex-col bg-background">
      {/* Header */}
      <header className="flex h-16 items-center gap-3 border-b border-border bg-card px-3 sm:px-5 print:hidden">
        <div className="flex min-w-0 items-center gap-3">
          <div className="relative grid h-9 w-9 shrink-0 place-items-center rounded-md border-2 border-primary bg-card">
            <span className="mt-1 text-[11px] font-bold text-primary">{new Date().getDate()}</span>
            <span className="absolute inset-x-1 top-0 h-1 rounded-t bg-primary" />
          </div>
          <h1 className="truncate font-['Google_Sans'] text-xl font-normal text-foreground sm:text-[22px]">Stance Health Analytics</h1>
        </div>
        <span className="ml-3 rounded-full bg-green-100 px-2 py-0.5 text-[10px] font-medium text-green-700">LIVE</span>
        {lastUpdate && <span className="text-[10px] text-muted-foreground">Updated: {lastUpdate}</span>}
        <div className="ml-auto flex items-center gap-2">
          <div className="hidden items-center gap-2 rounded-full bg-muted px-3 py-2 sm:flex">
            <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" className="text-muted-foreground"><circle cx="11" cy="11" r="7" /><path d="m20 20-3.5-3.5" strokeLinecap="round" /></svg>
            <input type="search" placeholder="Search name, email, phone..." value={search} onChange={(e) => handleSearch(e.target.value)} className="w-64 bg-transparent text-sm outline-none placeholder:text-muted-foreground" />
          </div>
        </div>
      </header>

      <div className="flex flex-1 flex-col md:flex-row">
        {/* Sidebar */}
        <aside className="border-b border-border bg-card px-4 py-4 md:w-72 md:shrink-0 md:border-b-0 md:border-r print:hidden">
          <div className="space-y-4">
            <div>
              <label className="text-xs font-medium text-muted-foreground">Rows per page</label>
              <select value={pageSize} onChange={(e) => { setPageSize(Number(e.target.value)); setPage(1); }} className="mt-1 w-full rounded-lg border border-border bg-card px-3 py-2 text-sm">
                <option value={25}>25</option>
                <option value={50}>50</option>
                <option value={100}>100</option>
                <option value={200}>200</option>
                <option value={500}>500 (All)</option>
              </select>
            </div>
            <div>
              <label className="text-xs font-medium text-muted-foreground">Min appointments</label>
              <input type="number" min={0} value={minAppts} onChange={(e) => { setMinAppts(Number(e.target.value)); setPage(1); }} className="mt-1 w-full rounded-lg border border-border bg-card px-3 py-2 text-sm" />
            </div>
            <button onClick={handleRefresh} className="w-full rounded-lg border border-border bg-card px-3 py-2 text-sm font-medium transition hover:bg-accent">
              Refresh Data
            </button>
            <Link to="/book" className="flex w-full items-center justify-center gap-2 rounded-lg bg-primary px-3 py-2.5 text-sm font-medium text-primary-foreground transition hover:bg-primary/90">
              <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round"><path d="M12 5v14M5 12h14" /></svg>
              Book Appointment
            </Link>
            <Link to="/calendar" className="flex w-full items-center justify-center gap-2 rounded-lg border border-border bg-card px-3 py-2.5 text-sm font-medium text-foreground transition hover:bg-accent">
              <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round"><rect x="3" y="4" width="18" height="18" rx="2" /><path d="M16 2v4M8 2v4M3 10h18" /></svg>
              Appointment Calendar
            </Link>
          </div>

          {summary && (
            <div className="mt-6 rounded-xl border border-border bg-muted/30 p-3 text-xs text-muted-foreground space-y-1">
              <p className="font-medium text-foreground">Database Stats</p>
              <p>Total patients: {summary.totalPatientsInDB?.toLocaleString()}</p>
              <p>Total appointments: {summary.totalAppointmentsInDB?.toLocaleString()}</p>
              <p>Peak time: {summary.overallPeakTime} ({summary.overallPeakTimeCount} bookings)</p>
              <p>Avg appts/patient: {summary.averageAppointments}</p>
              <p>Cache refreshed: {summary.generatedAt ? new Date(summary.generatedAt).toLocaleTimeString() : "—"}</p>
            </div>
          )}
        </aside>

        {/* Main */}
        <main className="flex-1 bg-muted/40 px-4 py-6 sm:px-6">
          {/* Summary cards */}
          {summary && (
            <section className="mb-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
              <StatCard accent="oklch(0.58 0.19 258)" label="Total patients" value={summary.totalPatientsInDB?.toLocaleString() ?? "—"} />
              <StatCard accent="oklch(0.62 0.22 25)" label="Total appointments" value={summary.totalAppointmentsInDB?.toLocaleString() ?? "—"} />
              <StatCard accent="oklch(0.68 0.16 150)" label="Peak time slot" value={summary.overallPeakTime} hint={`${summary.overallPeakTimeCount} bookings`} />
              <StatCard accent="oklch(0.72 0.17 60)" label="Avg per patient" value={summary.averageAppointments?.toString() ?? "—"} />
            </section>
          )}

          {/* Chart */}
          {distribution.length > 0 && (
            <section className="mb-4 rounded-2xl border border-border bg-card p-5 shadow-[0_1px_2px_rgba(60,64,67,0.08)]">
              <div className="mb-4 flex items-center justify-between">
                <h3 className="font-['Google_Sans'] text-base font-medium text-foreground">Top 10 Time Slots (All Patients)</h3>
              </div>
              <div className="h-56 w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={distribution} barCategoryGap={12}>
                    <CartesianGrid strokeDasharray="3 3" stroke="var(--color-border)" vertical={false} />
                    <XAxis dataKey="slot" fontSize={12} tickLine={false} axisLine={false} stroke="var(--color-muted-foreground)" />
                    <YAxis allowDecimals={false} fontSize={12} tickLine={false} axisLine={false} stroke="var(--color-muted-foreground)" />
                    <Tooltip cursor={{ fill: "var(--color-accent)" }} contentStyle={{ background: "var(--color-popover)", border: "1px solid var(--color-border)", borderRadius: 8, fontSize: 12 }} />
                    <Bar dataKey="count" fill="var(--color-primary)" radius={[6, 6, 0, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </section>
          )}

          {/* Toolbar */}
          <div className="mb-3 flex flex-wrap items-center gap-3">
            <h2 className="font-['Google_Sans'] text-lg font-medium text-foreground">All Patients</h2>
            {pagination && <span className="rounded-full bg-accent px-3 py-1 text-xs font-medium text-accent-foreground">{pagination.totalPatients.toLocaleString()} total</span>}
            <div className="ml-auto flex items-center gap-2">
              <button onClick={exportCSV} className="rounded-full border border-border bg-card px-4 py-2 text-xs font-medium text-foreground transition hover:bg-accent">Export CSV</button>
            </div>
          </div>

          {/* Table */}
          <section className="overflow-hidden rounded-2xl border border-border bg-card shadow-[0_1px_2px_rgba(60,64,67,0.08)]">
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead className="bg-muted/60 text-left text-xs uppercase tracking-wide text-muted-foreground">
                  <tr>
                    <Th onClick={() => toggleSort("rank")} active={sortBy === "rank"} dir={sortDir}>Rank</Th>
                    <Th onClick={() => toggleSort("patientName")} active={sortBy === "patientName"} dir={sortDir}>Patient</Th>
                    <Th onClick={() => toggleSort("totalAppointments")} active={sortBy === "totalAppointments"} dir={sortDir}>Total</Th>
                    <Th onClick={() => toggleSort("past1Week")} active={sortBy === "past1Week"} dir={sortDir}>1 Week</Th>
                    <Th onClick={() => toggleSort("past2Months")} active={sortBy === "past2Months"} dir={sortDir}>2 Months</Th>
                    <Th onClick={() => toggleSort("past3Months")} active={sortBy === "past3Months"} dir={sortDir}>3 Months</Th>
                    <Th onClick={() => toggleSort("past6Months")} active={sortBy === "past6Months"} dir={sortDir}>6 Months</Th>
                    <Th onClick={() => toggleSort("mostPopularBookingTime")} active={sortBy === "mostPopularBookingTime"} dir={sortDir}>Popular Time</Th>
                    <Th onClick={() => toggleSort("timesBookedAtThatSlot")} active={sortBy === "timesBookedAtThatSlot"} dir={sortDir}>At Slot</Th>
                  </tr>
                </thead>
                <tbody>
                  {isLoading && !patients.length ? (
                    <tr><td colSpan={10} className="p-10 text-center text-muted-foreground"><div className="mx-auto h-6 w-6 animate-spin rounded-full border-2 border-primary border-t-transparent" /></td></tr>
                  ) : patients.map((p) => {
                    const warn = p.mostPopularBookingTime === "N/A";
                    const isOpen = expanded === p.patientId;
                    return (
                      <Fragment key={p.patientId}>
                        <tr onClick={() => setExpanded(isOpen ? null : p.patientId)} className={`cursor-pointer border-t border-border transition hover:bg-accent/40 ${warn ? "bg-destructive/5" : ""} ${isOpen ? "bg-accent/50" : ""}`}>
                          <td className="px-5 py-3 font-medium text-muted-foreground">#{p.rank}</td>
                          <td className="px-5 py-3"><div className="flex items-center gap-3"><span className="grid h-8 w-8 shrink-0 place-items-center rounded-full text-xs font-medium text-primary-foreground" style={{ background: avatarColor(p.patientName) }}>{initials(p.patientName)}</span><div><span className="block truncate text-foreground">{p.patientName}</span>{p.email && <span className="block truncate text-[11px] text-muted-foreground">{p.email}</span>}</div></div></td>
                          <td className="px-5 py-3 text-foreground font-medium">{p.totalAppointments}</td>
                          <td className="px-5 py-3 text-foreground">{p.past1Week ?? 0}</td>
                          <td className="px-5 py-3 text-foreground">{p.past2Months ?? 0}</td>
                          <td className="px-5 py-3 text-foreground">{p.past3Months ?? 0}</td>
                          <td className="px-5 py-3 text-foreground">{p.past6Months ?? 0}</td>
                          <td className="px-5 py-3">{warn ? <span className="rounded-full bg-destructive/10 px-2.5 py-1 text-xs font-medium text-destructive">N/A</span> : <span className="rounded-full bg-accent px-2.5 py-1 text-xs font-medium text-accent-foreground">{p.mostPopularBookingTime}</span>}</td>
                          <td className="px-5 py-3 text-foreground text-xs">{p.preferredConsultant ?? "N/A"}</td>
                          <td className="px-5 py-3 text-foreground">{p.timesBookedAtThatSlot}</td>
                        </tr>
                        {isOpen && <tr className="border-t border-border bg-muted/30"><td colSpan={10} className="p-6"><PatientDetail patient={p} /></td></tr>}
                      </Fragment>
                    );
                  })}
                </tbody>
              </table>
            </div>

            {/* Pagination */}
            {pagination && pagination.totalPages > 1 && (
              <div className="flex items-center justify-between border-t border-border px-5 py-3">
                <span className="text-xs text-muted-foreground">
                  Page {pagination.page} of {pagination.totalPages} ({pagination.totalPatients.toLocaleString()} patients)
                </span>
                <div className="flex items-center gap-2">
                  <button disabled={!pagination.hasPrev} onClick={() => setPage(page - 1)} className="rounded-lg border border-border px-3 py-1.5 text-xs font-medium disabled:opacity-40 hover:bg-accent">Previous</button>
                  {pagination.totalPages <= 7 ? (
                    Array.from({ length: pagination.totalPages }, (_, i) => i + 1).map((p) => (
                      <button key={p} onClick={() => setPage(p)} className={`grid h-8 w-8 place-items-center rounded-lg text-xs font-medium ${p === page ? "bg-primary text-primary-foreground" : "hover:bg-accent"}`}>{p}</button>
                    ))
                  ) : (
                    <>
                      <button onClick={() => setPage(1)} className={`grid h-8 w-8 place-items-center rounded-lg text-xs font-medium ${1 === page ? "bg-primary text-primary-foreground" : "hover:bg-accent"}`}>1</button>
                      {page > 3 && <span className="text-muted-foreground">...</span>}
                      {[page - 1, page, page + 1].filter((p) => p > 1 && p < pagination.totalPages).map((p) => (
                        <button key={p} onClick={() => setPage(p)} className={`grid h-8 w-8 place-items-center rounded-lg text-xs font-medium ${p === page ? "bg-primary text-primary-foreground" : "hover:bg-accent"}`}>{p}</button>
                      ))}
                      {page < pagination.totalPages - 2 && <span className="text-muted-foreground">...</span>}
                      <button onClick={() => setPage(pagination.totalPages)} className={`grid h-8 w-8 place-items-center rounded-lg text-xs font-medium ${pagination.totalPages === page ? "bg-primary text-primary-foreground" : "hover:bg-accent"}`}>{pagination.totalPages}</button>
                    </>
                  )}
                  <button disabled={!pagination.hasNext} onClick={() => setPage(page + 1)} className="rounded-lg border border-border px-3 py-1.5 text-xs font-medium disabled:opacity-40 hover:bg-accent">Next</button>
                </div>
              </div>
            )}
          </section>
        </main>
      </div>
    </div>
  );
}

function StatCard({ label, value, hint, accent }: { label: string; value: string; hint?: string; accent: string }) {
  return (
    <div className="relative overflow-hidden rounded-2xl border border-border bg-card p-5 shadow-[0_1px_2px_rgba(60,64,67,0.08)]">
      <span className="absolute left-0 top-0 h-full w-1" style={{ background: accent }} />
      <p className="text-xs font-medium uppercase tracking-wide text-muted-foreground">{label}</p>
      <p className="mt-2 font-['Google_Sans'] text-2xl font-medium text-foreground">{value}</p>
      {hint && <p className="mt-1 truncate text-xs text-muted-foreground">{hint}</p>}
    </div>
  );
}

function Th({ children, onClick, active, dir }: { children: React.ReactNode; onClick: () => void; active: boolean; dir: "asc" | "desc" }) {
  return (
    <th onClick={onClick} className="cursor-pointer select-none px-5 py-3 font-medium hover:text-foreground">
      <span className="inline-flex items-center gap-1">{children}{active && <span className="text-[10px]">{dir === "asc" ? "▲" : "▼"}</span>}</span>
    </th>
  );
}

const PIE_COLORS = ["oklch(0.58 0.19 258)", "oklch(0.68 0.16 150)", "oklch(0.72 0.17 60)", "oklch(0.62 0.22 25)", "oklch(0.6 0.18 300)"];

function PatientDetail({ patient }: { patient: Patient }) {
  const slotEntries = Object.entries(patient.allTimeSlots).sort((a, b) => b[1] - a[1]).slice(0, 5);
  const data = slotEntries.length > 0 ? slotEntries.map(([time, count]) => ({ name: time, value: count })) : [{ name: "No data", value: patient.totalAppointments }];

  return (
    <div className="grid gap-6 md:grid-cols-2">
      <div>
        <div className="flex items-center gap-3">
          <span className="grid h-10 w-10 place-items-center rounded-full text-sm font-medium text-primary-foreground" style={{ background: avatarColor(patient.patientName) }}>{initials(patient.patientName)}</span>
          <div>
            <p className="font-['Google_Sans'] text-base font-medium text-foreground">{patient.patientName}</p>
            <p className="text-xs text-muted-foreground">Rank #{patient.rank}</p>
          </div>
        </div>
        <dl className="mt-4 space-y-2 text-sm">
          <Row label="Total appointments" value={patient.totalAppointments.toString()} />
          <Row label="Preferred slot" value={patient.mostPopularBookingTime} />
          <Row label="Bookings at slot" value={patient.timesBookedAtThatSlot.toString()} />
          {patient.email && <Row label="Email" value={patient.email} />}
          {patient.phone && <Row label="Phone" value={patient.phone} />}
        </dl>
      </div>
      <div className="h-56">
        <p className="mb-2 text-xs font-medium text-muted-foreground">Top 5 time slots</p>
        <ResponsiveContainer width="100%" height="100%">
          <PieChart>
            <Pie data={data} dataKey="value" nameKey="name" innerRadius={45} outerRadius={80} paddingAngle={2}>
              {data.map((_, i) => <Cell key={i} fill={PIE_COLORS[i % PIE_COLORS.length]} />)}
            </Pie>
            <Tooltip contentStyle={{ background: "var(--color-popover)", border: "1px solid var(--color-border)", borderRadius: 8, fontSize: 12 }} />
          </PieChart>
        </ResponsiveContainer>
      </div>
    </div>
  );
}

function Row({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex justify-between border-b border-border/60 pb-1">
      <dt className="text-muted-foreground">{label}</dt>
      <dd className="font-medium text-foreground">{value}</dd>
    </div>
  );
}

function initials(name: string) {
  return name.split(" ").map((n) => n[0]).slice(0, 2).join("").toUpperCase();
}

const AVATAR_COLORS = ["oklch(0.58 0.19 258)", "oklch(0.62 0.22 25)", "oklch(0.68 0.16 150)", "oklch(0.72 0.17 60)", "oklch(0.6 0.18 300)", "oklch(0.6 0.15 200)"];

function avatarColor(name: string) {
  let h = 0;
  for (let i = 0; i < name.length; i++) h = (h * 31 + name.charCodeAt(i)) >>> 0;
  return AVATAR_COLORS[h % AVATAR_COLORS.length];
}
