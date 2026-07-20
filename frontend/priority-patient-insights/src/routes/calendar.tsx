import { useState, useMemo } from "react";
import { createFileRoute, Link } from "@tanstack/react-router";
import { useQuery } from "@tanstack/react-query";

const API_BASE = "http://localhost:8000";

type CalEvent = {
  id: string; patientId: string; patientName: string; consultantId: string; consultantName: string;
  day: string; dayName: string; timeSlot: string; timeDisplay: string; endTime: string;
  status: string; basePrice: number; surgePrice: number; surgeMultiplier: number;
  isOverlapping: boolean; overlapCount?: number; treatment: string;
  bookedFirst?: boolean; isPriority?: boolean; slotRank?: number; attendancePercent?: number; attendanceSessions?: number;
};
type Overlap = { day: string; timeSlot: string; timeDisplay: string; consultantName: string; patientCount: number; surgeMultiplier: number; patients: string[] };
type Center = { centerId: string; name: string };
type CalendarData = {
  timeline: { startDate: string; endDate: string; totalDays: number };
  events: CalEvent[];
  overlaps: Overlap[];
  summary: { totalAppointments: number; totalOverlapSlots: number; totalPatientsInSurge: number; uniquePatientsInSurge: number; additionalSurgeRevenue: number; surgeMultiplier: number };
};

const COLORS = [
  "#2563eb", "#dc2626", "#d97706", "#059669", "#7c3aed", "#0891b2",
  "#4f46e5", "#be185d", "#0d9488", "#ca8a04", "#9333ea", "#0284c7",
  "#c026d3", "#15803d", "#ea580c", "#4338ca", "#b91c1c", "#047857",
];

const FIRST_BOOKER_COLOR = "#10b981"; // emerald-500 — distinct from all others

export const Route = createFileRoute("/calendar")({
  head: () => ({ meta: [{ title: "Surge Pricing — Overlap Detection" }] }),
  component: CalendarPage,
});

function CalendarPage() {
  const [centerId, setCenterId] = useState("");
  const [consultantId, setConsultantId] = useState("");
  const [selectedCol, setSelectedCol] = useState<string | null>(null);

  const { data: centersData } = useQuery({ queryKey: ["centers"], queryFn: async () => { const r = await fetch(`${API_BASE}/api/centers`); return r.json() as Promise<{ centers: Center[] }>; } });
  const { data: consultantsData } = useQuery({ queryKey: ["consultants-cal"], queryFn: async () => { const r = await fetch(`${API_BASE}/api/consultants`); return r.json() as Promise<{ consultants: { consultantId: string; name: string }[] }>; } });
  const { data: calData, isLoading } = useQuery({ queryKey: ["calendar-overlaps", centerId, consultantId], queryFn: async () => { const p = new URLSearchParams(); if (centerId) p.set("centerId", centerId); if (consultantId) p.set("consultantId", consultantId); const r = await fetch(`${API_BASE}/api/calendar/weekly?${p}`); return r.json() as Promise<CalendarData>; } });

  const centers = centersData?.centers ?? [];
  const consultants = consultantsData?.consultants ?? [];
  const events = calData?.events ?? [];
  const overlaps = calData?.overlaps ?? [];
  const summary = calData?.summary;

  const patients = useMemo(() => {
    const counts = new Map<string, { name: string; count: number }>();
    for (const e of events) {
      const ex = counts.get(e.patientId);
      if (ex) ex.count++; else counts.set(e.patientId, { name: e.patientName, count: 1 });
    }
    return Array.from(counts.entries())
      .map(([id, { name, count }], i) => ({ id, name, count, color: COLORS[i % COLORS.length] }))
      .sort((a, b) => b.count - a.count);
  }, [events]);

  const columns = useMemo(() => {
    const cols = overlaps.map((o) => ({
      key: `${o.day}_${o.timeSlot}`,
      day: o.day,
      timeSlot: o.timeSlot,
      timeDisplay: o.timeDisplay,
      consultant: o.consultantName,
      patientCount: o.patientCount,
    }));
    cols.sort((a, b) => a.key.localeCompare(b.key));
    return cols;
  }, [overlaps]);

  const matrix = useMemo(() => {
    const m = new Map<string, Set<string>>();
    for (const e of events) {
      const colKey = `${e.day}_${e.timeSlot}`;
      if (!m.has(colKey)) m.set(colKey, new Set());
      m.get(colKey)!.add(e.patientId);
    }
    return m;
  }, [events]);

  // Who booked first per slot
  const firstBookerPerSlot = useMemo(() => {
    const m = new Map<string, string>();
    for (const e of events) {
      if (e.bookedFirst) m.set(`${e.day}_${e.timeSlot}`, e.patientId);
    }
    return m;
  }, [events]);

  const selectedDetail = useMemo(() => {
    if (!selectedCol) return null;
    const col = columns.find((c) => c.key === selectedCol);
    const patientsInSlot = events.filter((e) => `${e.day}_${e.timeSlot}` === selectedCol);
    return { col, events: patientsInSlot };
  }, [selectedCol, columns, events]);

  return (
    <div className="flex min-h-screen flex-col bg-[#fafafa]">
      {/* Header */}
      <header className="flex h-16 items-center gap-4 border-b border-neutral-200 bg-white px-6 shadow-sm">
        <Link to="/" className="grid h-9 w-9 shrink-0 place-items-center rounded-full text-neutral-500 hover:bg-neutral-100 transition">
          <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round"><path d="M15 18l-6-6 6-6" /></svg>
        </Link>
        <h1 className="text-xl font-semibold text-neutral-900">Surge Pricing</h1>
        {summary && (
          <div className="ml-4 flex items-center gap-3">
            <span className="text-sm text-neutral-500">{summary.totalAppointments.toLocaleString()} appts</span>
            <span className="rounded-full bg-red-50 border border-red-200 px-3 py-1 text-xs font-semibold text-red-700">{summary.totalOverlapSlots} overlaps</span>
            <span className="rounded-full bg-emerald-50 border border-emerald-200 px-3 py-1 text-xs font-semibold text-emerald-700">+₹{summary.additionalSurgeRevenue.toLocaleString()}</span>
          </div>
        )}
        <div className="ml-auto flex items-center gap-3">
          <select value={centerId} onChange={(e) => setCenterId(e.target.value)} className="rounded-lg border border-neutral-200 bg-white px-3 py-2 text-sm text-neutral-700">
            <option value="">All Centers</option>
            {centers.map((c) => <option key={c.centerId} value={c.centerId}>{c.name}</option>)}
          </select>
          <select value={consultantId} onChange={(e) => setConsultantId(e.target.value)} className="rounded-lg border border-neutral-200 bg-white px-3 py-2 text-sm text-neutral-700">
            <option value="">All Consultants</option>
            {consultants.map((c) => <option key={c.consultantId} value={c.consultantId}>{c.name}</option>)}
          </select>
        </div>
      </header>

      {isLoading ? (
        <div className="flex flex-1 items-center justify-center"><div className="h-10 w-10 animate-spin rounded-full border-4 border-blue-500 border-t-transparent" /></div>
      ) : events.length === 0 ? (
        <div className="flex flex-1 items-center justify-center text-base text-neutral-400">No overlaps found</div>
      ) : (
        <div className="flex flex-1 overflow-hidden">
          {/* Matrix */}
          <div className="flex-1 overflow-auto">
            <div style={{ minWidth: columns.length * 52 + 220 }}>
              {/* Column headers */}
              <div className="sticky top-0 z-10 flex border-b border-neutral-200 bg-white">
                <div className="sticky left-0 z-20 w-[220px] shrink-0 border-r border-neutral-200 bg-white flex items-end px-4 pb-3">
                  <span className="text-xs font-semibold text-neutral-400 uppercase tracking-wide">Patients</span>
                </div>
                {columns.map((col) => (
                  <button
                    key={col.key}
                    onClick={() => setSelectedCol(selectedCol === col.key ? null : col.key)}
                    className={`w-[52px] shrink-0 border-r border-neutral-100 py-2 px-0.5 text-center transition ${selectedCol === col.key ? "bg-blue-50" : "hover:bg-neutral-50"}`}
                  >
                    <span className="block text-[10px] text-neutral-400">{col.day.slice(5)}</span>
                    <span className="block text-xs font-semibold text-neutral-700 mt-0.5">{col.timeDisplay.split(" ")[0]}</span>
                    <span className="block text-[9px] text-neutral-400">{col.timeDisplay.split(" ")[1]}</span>
                  </button>
                ))}
              </div>

              {/* Patient rows */}
              {patients.map((patient) => (
                <div key={patient.id} className="flex border-b border-neutral-100 hover:bg-neutral-50/50 transition">
                  <div className="sticky left-0 z-10 w-[220px] shrink-0 border-r border-neutral-200 bg-white flex items-center gap-2.5 px-4 py-2">
                    <span className="h-3.5 w-3.5 shrink-0 rounded-[2px]" style={{ background: patient.color }} />
                    <span className="text-sm text-neutral-800 truncate">{patient.name}</span>
                    <span className="ml-auto text-xs text-neutral-400 font-medium">{patient.count}</span>
                  </div>
                  {columns.map((col) => {
                    const isBooked = matrix.get(col.key)?.has(patient.id);
                    const isFirstBooker = firstBookerPerSlot.get(col.key) === patient.id;
                    return (
                      <div key={col.key} className={`w-[52px] h-[34px] shrink-0 border-r border-neutral-50 flex items-center justify-center ${selectedCol === col.key ? "bg-blue-50/40" : ""}`}>
                        {isBooked && (
                          <div
                            className="h-[22px] w-[40px] rounded-[3px]"
                            style={{ background: isFirstBooker ? FIRST_BOOKER_COLOR : patient.color }}
                            title={`${patient.name}${isFirstBooker ? " (Booked First)" : ""} · ${col.timeDisplay} · ${col.day}`}
                          />
                        )}
                      </div>
                    );
                  })}
                </div>
              ))}
            </div>
          </div>

          {/* Right panel */}
          <aside className="w-[320px] shrink-0 border-l border-neutral-200 bg-white overflow-y-auto p-5">
            {selectedDetail && selectedDetail.col ? (
              <div>
                {/* Slot header */}
                <div className="rounded-xl bg-neutral-50 border border-neutral-200 p-4 mb-4">
                  <p className="text-lg font-semibold text-neutral-900">{selectedDetail.col.timeDisplay}</p>
                  <p className="text-sm text-neutral-500 mt-0.5">{new Date(selectedDetail.col.day + "T00:00:00").toLocaleDateString("en-IN", { weekday: "long", day: "numeric", month: "short", year: "numeric" })}</p>
                  <p className="text-sm text-neutral-500">{selectedDetail.col.consultant}</p>
                  <div className="mt-3 flex items-center gap-2">
                    <span className="rounded-full bg-red-100 px-2.5 py-0.5 text-[11px] font-bold text-red-700">{selectedDetail.col.patientCount} patients</span>
                    <span className="rounded-full bg-red-100 px-2.5 py-0.5 text-[11px] font-bold text-red-700">3x surge</span>
                  </div>
                </div>

                {/* Compliance: Who booked first */}
                <div className="mb-4">
                  <p className="text-xs font-bold text-neutral-400 uppercase tracking-wider mb-2">Compliance — First Booker</p>
                  {(() => {
                    const firstEv = selectedDetail.events.find((e) => e.bookedFirst);
                    if (!firstEv) return <p className="text-xs text-neutral-400">No booking data available</p>;
                    return (
                      <div className="rounded-xl border-2 border-emerald-300 bg-emerald-50 p-3">
                        <div className="flex items-center gap-2">
                          <span className="h-3.5 w-3.5 rounded-[2px]" style={{ background: FIRST_BOOKER_COLOR }} />
                          <span className="text-sm font-semibold text-emerald-900">{firstEv.patientName}</span>
                          <span className="ml-auto text-[9px] font-bold text-emerald-700 bg-emerald-100 px-2 py-0.5 rounded-full">BOOKED FIRST</span>
                        </div>
                        <p className="text-xs text-emerald-700 mt-1.5">This patient actually booked the slot first. They have the legitimate claim.</p>
                        <p className="text-sm font-semibold text-emerald-800 mt-2">₹{firstEv.basePrice} (original price)</p>
                      </div>
                    );
                  })()}
                </div>

                {/* Priority ranking */}
                <p className="text-xs font-bold text-neutral-400 uppercase tracking-wider mb-2">Slot Priority (by attendance)</p>
                <div className="space-y-2">
                  {[...selectedDetail.events].sort((a, b) => (a.slotRank || 99) - (b.slotRank || 99)).map((ev) => {
                    const pColor = ev.bookedFirst ? FIRST_BOOKER_COLOR : (patients.find((p) => p.id === ev.patientId)?.color || "#888");
                    const isPri = ev.isPriority === true;
                    return (
                      <div key={ev.id} className={`rounded-xl border p-3 ${isPri ? "border-blue-200 bg-blue-50" : "border-neutral-200 bg-white"}`}>
                        <div className="flex items-center gap-2">
                          <span className="h-3 w-3 shrink-0 rounded-[2px]" style={{ background: pColor }} />
                          <span className="text-sm font-medium text-neutral-800">{ev.patientName}</span>
                          {ev.bookedFirst && <span className="text-[8px] font-bold text-emerald-600 bg-emerald-100 px-1.5 py-0.5 rounded-full ml-auto">1st</span>}
                          {isPri && !ev.bookedFirst && <span className="text-[8px] font-bold text-blue-600 bg-blue-100 px-1.5 py-0.5 rounded-full ml-auto">PRIORITY</span>}
                        </div>
                        <div className="mt-2 flex items-center gap-2">
                          <div className="flex-1 h-2 rounded-full bg-neutral-100 overflow-hidden">
                            <div className="h-full rounded-full" style={{ width: `${ev.attendancePercent || 0}%`, background: pColor }} />
                          </div>
                          <span className="text-xs font-bold text-neutral-700 w-10 text-right">{ev.attendancePercent || 0}%</span>
                        </div>
                        <div className="mt-1.5 flex items-center justify-between text-xs text-neutral-500">
                          <span>{ev.attendanceSessions || 0} sessions · {ev.treatment || "Session"}</span>
                          {isPri ? (
                            <span className="font-bold text-neutral-800">₹{ev.basePrice}</span>
                          ) : (
                            <span className="font-bold text-red-600">₹{ev.surgePrice} <span className="text-neutral-400 line-through font-normal">₹{ev.basePrice}</span></span>
                          )}
                        </div>
                      </div>
                    );
                  })}
                </div>
              </div>
            ) : (
              <div className="mt-8">
                <div className="rounded-xl bg-neutral-50 border border-neutral-200 p-5">
                  <h3 className="text-sm font-semibold text-neutral-700 mb-3">How it works</h3>
                  <div className="space-y-2.5 text-[13px] text-neutral-500 leading-relaxed">
                    <p>Each column = a time slot with <span className="font-semibold text-neutral-700">3+ patients</span> wanting the same consultant.</p>
                    <p><span className="inline-block h-2.5 w-2.5 rounded-[2px] mr-1.5" style={{ background: FIRST_BOOKER_COLOR }} />= patient who booked first (compliance)</p>
                    <p>Priority patient (most sessions) gets normal price. Others pay <span className="font-bold text-red-600">3x</span>.</p>
                  </div>
                </div>
              </div>
            )}
          </aside>
        </div>
      )}
    </div>
  );
}
