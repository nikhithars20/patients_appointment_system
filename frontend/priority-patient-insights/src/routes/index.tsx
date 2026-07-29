import { Fragment, useState, useMemo } from "react";
import { createFileRoute } from "@tanstack/react-router";
import { useQuery } from "@tanstack/react-query";
import { Bar, BarChart, ResponsiveContainer, XAxis, YAxis, Tooltip } from "recharts";
import { fetchPatients, fetchDashboardCenters, refreshCache, type Patient, type FetchPatientsParams } from "../lib/api";

const API_BASE = "http://localhost:8000";

export const Route = createFileRoute("/")({
  head: () => ({ meta: [{ title: "Dashboard — Stance Health" }] }),
  component: Dashboard,
});

function Dashboard() {
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(50);
  const [search, setSearch] = useState("");
  const [debouncedSearch, setDebouncedSearch] = useState("");
  const [sortBy, setSortBy] = useState("rank");
  const [sortDir, setSortDir] = useState<"asc" | "desc">("asc");
  const [expandedPatient, setExpandedPatient] = useState<string | null>(null);
  const [centerId, setCenterId] = useState("");

  const { data: centers } = useQuery({
    queryKey: ["dashboard-centers"],
    queryFn: fetchDashboardCenters,
    staleTime: Infinity,
  });

  const [searchTimeout, setSearchTimeout] = useState<ReturnType<typeof setTimeout> | null>(null);
  const handleSearch = (val: string) => {
    setSearch(val);
    if (searchTimeout) clearTimeout(searchTimeout);
    const t = setTimeout(() => { setDebouncedSearch(val); setPage(1); }, 400);
    setSearchTimeout(t);
  };

  const params: FetchPatientsParams = { page, pageSize, search: debouncedSearch, sortBy, sortDir, centerId };
  const { data, isLoading, dataUpdatedAt } = useQuery({
    queryKey: ["patients", params],
    queryFn: () => fetchPatients(params),
    refetchInterval: 30000,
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

  const exportCSV = () => {
    const header = ["Rank", "Patient", "Email", "Total", "1 Week", "2 Months", "3 Months", "6 Months", "Popular Time"];
    const rows = patients.map((p) => [p.rank, p.patientName, p.email, p.totalAppointments, p.past1Week, p.past2Months, p.past3Months, p.past6Months, p.mostPopularBookingTime]);
    const csv = [header, ...rows].map((r) => r.map((c) => `"${c}"`).join(",")).join("\n");
    const blob = new Blob([csv], { type: "text/csv" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a"); a.href = url; a.download = "patients.csv"; a.click();
    URL.revokeObjectURL(url);
  };

  const lastUpdate = dataUpdatedAt ? new Date(dataUpdatedAt).toLocaleTimeString() : "";

  if (isLoading && !patients.length) {
    return <div className="flex flex-1 items-center justify-center"><div className="h-8 w-8 animate-spin rounded-full border-4 border-[#DDFE71] border-t-transparent" /></div>;
  }

  return (
    <div className="flex flex-1 flex-col">
      {/* Header */}
      <header className="flex h-16 items-center justify-between border-b border-neutral-200 bg-white px-6">
        <div className="flex items-center gap-3">
          <h1 className="text-xl font-bold text-neutral-900">Dashboard</h1>
          <span className="rounded-full bg-[#DDFE71] px-2.5 py-0.5 text-[10px] font-bold text-[#0d0d0f]">LIVE</span>
          <span className="text-xs text-neutral-400">Updated: {lastUpdate}</span>
        </div>
        <div className="flex items-center gap-3">
          <div className="flex items-center gap-1 rounded-lg border border-neutral-200 bg-white px-3 py-2">
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" className="text-neutral-400"><circle cx="11" cy="11" r="7" /><path d="m20 20-3.5-3.5" strokeLinecap="round" /></svg>
            <input type="search" placeholder="Search name, email, phone..." value={search} onChange={(e) => handleSearch(e.target.value)} className="w-52 bg-transparent text-sm outline-none placeholder:text-neutral-400" />
          </div>
          <div className="relative">
            <select
              value={centerId}
              onChange={(e) => { setCenterId(e.target.value); setPage(1); setExpandedPatient(null); }}
              className="appearance-none rounded-lg border border-neutral-200 bg-white py-2 pl-3 pr-8 text-sm font-medium text-neutral-700 outline-none hover:bg-neutral-50 focus:border-[#DDFE71]"
            >
              <option value="">All Centres</option>
              {(centers ?? []).map((c) => (
                <option key={c.id} value={c.id}>{c.name.replace("Stance Health ", "")}</option>
              ))}
            </select>
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" className="pointer-events-none absolute right-2.5 top-1/2 -translate-y-1/2 text-neutral-400"><path d="m6 9 6 6 6-6" strokeLinecap="round" strokeLinejoin="round" /></svg>
          </div>
          <div className="grid h-9 w-9 place-items-center rounded-full bg-[#7c3aed] text-xs font-bold text-white">NR</div>
        </div>
      </header>

      <div className="flex-1 overflow-auto p-6">
        {/* Monthly Stats */}
        {summary && (
          <section className="mb-6">
            <h2 className="text-lg font-bold text-neutral-900 mb-4">Monthly Stats</h2>
            <div className="grid grid-cols-4 gap-4">
              <StatCard label="Total Patients" value={summary.totalPatientsInDB?.toLocaleString() ?? "0"} />
              <StatCard label="Total Appointments" value={summary.totalAppointmentsInDB?.toLocaleString() ?? "0"} />
              <StatCard label="Peak Time Slot" value={summary.overallPeakTime} sub={`${summary.overallPeakTimeCount} bookings`} />
              <StatCard label="Avg Per Patient" value={summary.averageAppointments?.toString() ?? "0"} />
            </div>
          </section>
        )}

        {/* Top Time Slots Chart */}
        {distribution.length > 0 && (
          <section className="mb-6 rounded-xl border border-neutral-200 bg-white p-5">
            <h3 className="text-sm font-bold text-neutral-900 mb-4">Top 10 Time Slots (All Patients)</h3>
            <div className="h-52">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={distribution} barCategoryGap={8}>
                  <XAxis dataKey="slot" fontSize={11} tickLine={false} axisLine={false} stroke="#a3a3a3" />
                  <YAxis allowDecimals={false} fontSize={11} tickLine={false} axisLine={false} stroke="#a3a3a3" />
                  <Tooltip contentStyle={{ border: "1px solid #e5e5e5", borderRadius: 8, fontSize: 12 }} />
                  <Bar dataKey="count" fill="#86efac" radius={[4, 4, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </section>
        )}

        {/* Patient Table */}
        <section className="rounded-xl border border-neutral-200 bg-white">
          <div className="flex items-center justify-between border-b border-neutral-200 px-5 py-3">
            <div className="flex items-center gap-3">
              <h3 className="text-sm font-bold text-neutral-900">All Patients</h3>
              {pagination && <span className="rounded-full bg-neutral-100 px-2.5 py-0.5 text-[11px] font-semibold text-neutral-600">{pagination.totalPatients.toLocaleString()} total</span>}
            </div>
            <button onClick={exportCSV} className="rounded-lg border border-neutral-200 px-3 py-1.5 text-xs font-medium text-neutral-700 hover:bg-neutral-50">Export CSV</button>
          </div>

          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-neutral-100 bg-neutral-50 text-left text-[11px] font-semibold uppercase tracking-wide text-neutral-500">
                  <Th onClick={() => toggleSort("rank")} active={sortBy === "rank"} dir={sortDir}>Rank</Th>
                  <Th onClick={() => toggleSort("patientName")} active={sortBy === "patientName"} dir={sortDir}>Patient</Th>
                  <Th onClick={() => toggleSort("totalAppointments")} active={sortBy === "totalAppointments"} dir={sortDir}>Total</Th>
                  <Th onClick={() => toggleSort("past1Week")} active={sortBy === "past1Week"} dir={sortDir}>1 Week</Th>
                  <Th onClick={() => toggleSort("past2Months")} active={sortBy === "past2Months"} dir={sortDir}>2 Months</Th>
                  <Th onClick={() => toggleSort("past3Months")} active={sortBy === "past3Months"} dir={sortDir}>3 Months</Th>
                  <Th onClick={() => toggleSort("past6Months")} active={sortBy === "past6Months"} dir={sortDir}>6 Months</Th>
                  <Th onClick={() => toggleSort("mostPopularBookingTime")} active={sortBy === "mostPopularBookingTime"} dir={sortDir}>Popular Time</Th>
                  <th className="px-4 py-3 text-xs">Consultant</th>
                  <Th onClick={() => toggleSort("timesBookedAtThatSlot")} active={sortBy === "timesBookedAtThatSlot"} dir={sortDir}>At Slot</Th>
                </tr>
              </thead>
              <tbody>
                {patients.map((p) => (
                  <Fragment key={p.patientId}>
                    <tr onClick={() => setExpandedPatient(expandedPatient === p.patientId ? null : p.patientId)} className="border-b border-neutral-50 hover:bg-neutral-50/50 transition cursor-pointer">
                      <td className="px-4 py-3 text-xs text-neutral-500 font-medium">#{p.rank}</td>
                      <td className="px-4 py-3">
                        <div className="flex items-center gap-2.5">
                          <span className="grid h-8 w-8 shrink-0 place-items-center rounded-full text-[10px] font-bold text-white" style={{ background: avatarColor(p.patientName) }}>{initials(p.patientName)}</span>
                          <div>
                            <span className="block text-sm font-medium text-neutral-800">{p.patientName}</span>
                            {p.email && <span className="block text-[11px] text-neutral-400">{p.email}</span>}
                          </div>
                        </div>
                      </td>
                      <td className="px-4 py-3 font-semibold text-neutral-800">{p.totalAppointments}</td>
                      <td className="px-4 py-3 text-neutral-600">{p.past1Week ?? 0}</td>
                      <td className="px-4 py-3 text-neutral-600">{p.past2Months ?? 0}</td>
                      <td className="px-4 py-3 text-neutral-600">{p.past3Months ?? 0}</td>
                      <td className="px-4 py-3 text-neutral-600">{p.past6Months ?? 0}</td>
                      <td className="px-4 py-3"><span className="rounded-full bg-[#DDFE71]/25 px-2 py-0.5 text-[11px] font-semibold text-[#0d0d0f]">{p.mostPopularBookingTime}</span></td>
                      <td className="px-4 py-3 text-xs text-neutral-600">{p.preferredConsultant ?? "—"}</td>
                      <td className="px-4 py-3 text-neutral-600">{p.timesBookedAtThatSlot}</td>
                    </tr>
                    {expandedPatient === p.patientId && (
                      <tr className="border-b border-neutral-200 bg-neutral-50">
                        <td colSpan={10} className="p-4">
                          <PatientHeatmap patientId={p.patientId} patientName={p.patientName} />
                        </td>
                      </tr>
                    )}
                  </Fragment>
                ))}
              </tbody>
            </table>
          </div>

          {/* Pagination */}
          {pagination && pagination.totalPages > 1 && (
            <div className="flex items-center justify-between border-t border-neutral-200 px-5 py-3">
              <span className="text-xs text-neutral-500">Page {pagination.page} of {pagination.totalPages}</span>
              <div className="flex items-center gap-2">
                <button disabled={!pagination.hasPrev} onClick={() => setPage(page - 1)} className="rounded-md border border-neutral-200 px-3 py-1 text-xs font-medium disabled:opacity-40 hover:bg-neutral-50">Previous</button>
                <button disabled={!pagination.hasNext} onClick={() => setPage(page + 1)} className="rounded-md border border-neutral-200 px-3 py-1 text-xs font-medium disabled:opacity-40 hover:bg-neutral-50">Next</button>
              </div>
            </div>
          )}
        </section>
      </div>
    </div>
  );
}

function StatCard({ label, value, sub }: { label: string; value: string; sub?: string }) {
  return (
    <div className="rounded-xl border border-neutral-200 bg-white p-5">
      <p className="text-xs font-medium text-neutral-500 uppercase tracking-wide">{label}</p>
      <p className="mt-2 text-2xl font-bold text-neutral-900">{value}</p>
      {sub && <p className="mt-0.5 text-xs text-neutral-400">{sub}</p>}
    </div>
  );
}

function Th({ children, onClick, active, dir }: { children: React.ReactNode; onClick: () => void; active: boolean; dir: "asc" | "desc" }) {
  return (
    <th onClick={onClick} className="cursor-pointer select-none px-4 py-3 hover:text-neutral-800">
      <span className="inline-flex items-center gap-1">{children}{active && <span className="text-[9px]">{dir === "asc" ? "▲" : "▼"}</span>}</span>
    </th>
  );
}

function initials(name: string) { return name.split(" ").map((n) => n[0]).slice(0, 2).join("").toUpperCase(); }
const COLORS = ["#3b82f6", "#ef4444", "#f59e0b", "#10b981", "#8b5cf6", "#06b6d4", "#ec4899", "#6366f1"];
function avatarColor(name: string) { let h = 0; for (let i = 0; i < name.length; i++) h = (h * 31 + name.charCodeAt(i)) >>> 0; return COLORS[h % COLORS.length]; }

type PatternCell = { total: number; attended: number; rate: number };
type PatternRow = { timeSlot: string; timeDisplay: string; cells: Record<string, PatternCell> };
type PatternData = { days: string[]; pattern: PatternRow[]; totalAppointments: number; totalAttended: number; preferredTimings?: string[] };

function PatientHeatmap({ patientId, patientName }: { patientId: string; patientName: string }) {
  const { data, isLoading } = useQuery({
    queryKey: ["patient-pattern", patientId],
    queryFn: async () => {
      const r = await fetch(`${API_BASE}/api/patients/${patientId}/pattern`);
      return r.json() as Promise<PatternData>;
    },
  });

  if (isLoading) return <div className="flex items-center justify-center py-6"><div className="h-5 w-5 animate-spin rounded-full border-2 border-[#DDFE71] border-t-transparent" /></div>;
  if (!data || !data.pattern.length) return <p className="text-sm text-neutral-400 py-4">No attendance data for this patient.</p>;

  const overallRate = data.totalAppointments > 0 ? Math.round(data.totalAttended / data.totalAppointments * 100) : 0;
  const preferredTimings = data.preferredTimings || [];

  return (
    <div>
      <div className="flex items-center gap-4 mb-3 flex-wrap">
        <h4 className="text-sm font-bold text-neutral-800">{patientName} — Attendance Pattern</h4>
        <span className="text-xs text-neutral-500">{data.totalAttended}/{data.totalAppointments} attended ({overallRate}%)</span>
        {preferredTimings.length > 0 && (
          <div className="flex items-center gap-2">
            <span className="text-xs text-neutral-500">Preferred:</span>
            {preferredTimings.map((t, i) => (
              <span key={i} className="rounded-full bg-[#DDFE71]/25 border border-[#DDFE71]/50 px-2.5 py-0.5 text-[11px] font-bold text-[#0d0d0f]">{t}</span>
            ))}
          </div>
        )}
        <a href="/calendar" className="ml-auto text-[11px] font-semibold text-[#0d0d0f] hover:underline">View in Calendar →</a>
      </div>
      {preferredTimings.length > 0 && (
        <p className="text-[11px] text-neutral-500 mb-3">If booked at preferred timing → patient becomes <span className="font-bold text-emerald-700">compliance</span></p>
      )}
      <div className="overflow-x-auto">
        <table className="border-collapse text-xs">
          <thead>
            <tr>
              <th className="px-2 py-1.5 text-left font-semibold text-neutral-500 border-b border-neutral-200">Day</th>
              {data.pattern.map((row) => <th key={row.timeSlot} className="px-2 py-1.5 text-center font-semibold text-neutral-500 border-b border-neutral-200 whitespace-nowrap">{row.timeDisplay}</th>)}
            </tr>
          </thead>
          <tbody>
            {data.days.map((day) => (
              <tr key={day}>
                <td className="px-2 py-1.5 font-semibold text-neutral-600 border-b border-neutral-100 whitespace-nowrap">{day.slice(0, 3)}</td>
                {data.pattern.map((row) => {
                  const cell = row.cells[day];
                  const rate = cell?.rate ?? 0;
                  const total = cell?.total ?? 0;
                  return (
                    <td key={row.timeSlot} className="px-1 py-1 border-b border-neutral-100 text-center" title={`${cell?.attended}/${total} attended`}>
                      {total > 0 ? (
                        <div
                          className="h-7 min-w-[40px] rounded-md flex items-center justify-center text-[10px] font-bold"
                          style={{
                            background: rate >= 70 ? "#dcfce7" : rate >= 40 ? "#fef3c7" : "#fecaca",
                            color: rate >= 70 ? "#166534" : rate >= 40 ? "#92400e" : "#991b1b",
                          }}
                        >
                          {rate}%
                        </div>
                      ) : (
                        <span className="text-neutral-200">—</span>
                      )}
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
