import { useState, useMemo } from "react";
import { createFileRoute, Link } from "@tanstack/react-router";
import { useQuery } from "@tanstack/react-query";

const API_BASE = "http://localhost:8000";

type CalEvent = {
  id: string; patientId: string; patientName: string; consultantId: string; consultantName: string;
  day: string; dayName: string; timeSlot: string; timeDisplay: string; endTime: string;
  status: string; basePrice: number; surgePrice: number; surgeMultiplier: number;
  isOverlapping: boolean; overlapCount?: number; treatment: string;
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
  "#4285f4", "#ea4335", "#fbbc04", "#34a853", "#ff6d01", "#46bdc6",
  "#7baaf7", "#f07b72", "#fdd663", "#57bb8a", "#ff9e80", "#78d9e0",
  "#a142f4", "#e91e63", "#00bcd4", "#8bc34a", "#ff5722", "#607d8b",
  "#9c27b0", "#3f51b5", "#009688", "#cddc39", "#795548", "#f44336",
];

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

  // Patients sorted by attendance (most bookings = priority)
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

  // Top 4 priority patients (highest attendance = most likely to attend again)
  const priorityPatientIds = useMemo(() => new Set(patients.slice(0, 4).map((p) => p.id)), [patients]);

  // Time columns (X-axis)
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

  // Matrix lookup
  const matrix = useMemo(() => {
    const m = new Map<string, Set<string>>();
    for (const e of events) {
      const colKey = `${e.day}_${e.timeSlot}`;
      if (!m.has(colKey)) m.set(colKey, new Set());
      m.get(colKey)!.add(e.patientId);
    }
    return m;
  }, [events]);

  // Selected column detail
  const selectedDetail = useMemo(() => {
    if (!selectedCol) return null;
    const col = columns.find((c) => c.key === selectedCol);
    const patientsInSlot = events.filter((e) => `${e.day}_${e.timeSlot}` === selectedCol);
    return { col, events: patientsInSlot };
  }, [selectedCol, columns, events]);

  return (
    <div className="flex min-h-screen flex-col bg-background">
      {/* Header */}
      <header className="flex h-16 items-center gap-4 border-b border-border bg-card px-6">
        <Link to="/" className="grid h-9 w-9 shrink-0 place-items-center rounded-full text-muted-foreground hover:bg-accent">
          <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round"><path d="M15 18l-6-6 6-6" /></svg>
        </Link>
        <h1 className="font-['Google_Sans'] text-xl font-normal text-foreground">Overlap Detection & Surge Pricing</h1>
        {summary && (
          <div className="ml-4 flex items-center gap-3">
            <span className="text-sm text-muted-foreground">{summary.totalAppointments.toLocaleString()} appointments</span>
            <span className="rounded-full bg-red-100 px-3 py-1 text-xs font-semibold text-red-700">{summary.totalOverlapSlots} surge slots</span>
            <span className="rounded-full bg-green-100 px-3 py-1 text-xs font-semibold text-green-700">₹{summary.additionalSurgeRevenue.toLocaleString()} revenue</span>
          </div>
        )}
        <div className="ml-auto flex items-center gap-3">
          <select value={centerId} onChange={(e) => setCenterId(e.target.value)} className="rounded-lg border border-border bg-card px-3 py-2 text-sm">
            <option value="">All Centers</option>
            {centers.map((c) => <option key={c.centerId} value={c.centerId}>{c.name}</option>)}
          </select>
          <select value={consultantId} onChange={(e) => setConsultantId(e.target.value)} className="rounded-lg border border-border bg-card px-3 py-2 text-sm">
            <option value="">All Consultants</option>
            {consultants.map((c) => <option key={c.consultantId} value={c.consultantId}>{c.name}</option>)}
          </select>
        </div>
      </header>

      {isLoading ? (
        <div className="flex flex-1 items-center justify-center"><div className="h-10 w-10 animate-spin rounded-full border-4 border-primary border-t-transparent" /></div>
      ) : events.length === 0 ? (
        <div className="flex flex-1 items-center justify-center text-base text-muted-foreground">No overlaps found with current filters</div>
      ) : (
        <div className="flex flex-1 overflow-hidden">
          {/* Matrix grid */}
          <div className="flex-1 overflow-auto">
            <div style={{ minWidth: columns.length * 56 + 240 }}>
              {/* Column headers (X-axis: date + time) */}
              <div className="sticky top-0 z-10 flex border-b-2 border-border bg-card shadow-sm">
                <div className="sticky left-0 z-20 w-[240px] shrink-0 border-r border-border bg-card flex items-end px-4 pb-2">
                  <span className="text-xs font-semibold text-muted-foreground uppercase tracking-wider">Patients ({patients.length})</span>
                </div>
                {columns.map((col) => (
                  <button
                    key={col.key}
                    onClick={() => setSelectedCol(selectedCol === col.key ? null : col.key)}
                    className={`w-[56px] shrink-0 border-r border-border/40 py-2 px-1 text-center transition hover:bg-accent/50 ${selectedCol === col.key ? "bg-blue-50 border-blue-300" : ""}`}
                  >
                    <span className="block text-[9px] text-muted-foreground font-medium">{col.day.slice(5)}</span>
                    <span className="block text-[11px] font-semibold text-foreground mt-0.5">{col.timeDisplay.split(" ")[0]}</span>
                    <span className="block text-[8px] text-muted-foreground">{col.timeDisplay.split(" ")[1]}</span>
                  </button>
                ))}
              </div>

              {/* Patient rows (Y-axis) */}
              {patients.map((patient) => {
                const isPriority = priorityPatientIds.has(patient.id);
                return (
                  <div key={patient.id} className={`flex border-b border-border/20 ${isPriority ? "bg-amber-50/50" : "hover:bg-accent/5"}`}>
                    <div className="sticky left-0 z-10 w-[240px] shrink-0 border-r border-border bg-card flex items-center gap-3 px-4 py-2">
                      {isPriority && <span className="text-amber-500 text-sm">★</span>}
                      <span className="h-3.5 w-3.5 shrink-0 rounded-sm" style={{ background: patient.color }} />
                      <span className="text-sm text-foreground truncate">{patient.name}</span>
                      <span className="ml-auto text-xs text-muted-foreground font-medium">{patient.count}</span>
                    </div>
                    {columns.map((col) => {
                      const isBooked = matrix.get(col.key)?.has(patient.id);
                      const colCount = matrix.get(col.key)?.size || 0;
                      return (
                        <div key={col.key} className={`w-[56px] h-[36px] shrink-0 border-r border-border/10 flex items-stretch p-[2px] ${selectedCol === col.key ? "bg-blue-50/30" : ""}`}>
                          {isBooked && (
                            <div
                              className="flex-1 rounded-[3px] border-l-[3px]"
                              style={{
                                background: `${patient.color}22`,
                                borderLeftColor: patient.color,
                              }}
                              title={`${patient.name} · ${col.timeDisplay} · ${col.day} · ${colCount} in slot`}
                            />
                          )}
                        </div>
                      );
                    })}
                  </div>
                );
              })}
            </div>
          </div>

          {/* Right panel */}
          <aside className="w-80 shrink-0 border-l border-border bg-card overflow-y-auto p-5">
            {/* Selected slot detail — per-slot priority */}
            {selectedDetail && selectedDetail.col ? (
              <div>
                <h3 className="text-xs font-semibold text-muted-foreground uppercase tracking-wider mb-3">Selected Slot</h3>
                <div className="rounded-lg bg-muted/30 border border-border p-4 mb-3">
                  <p className="text-lg font-semibold text-foreground">{selectedDetail.col.timeDisplay}</p>
                  <p className="text-sm text-muted-foreground mt-0.5">{selectedDetail.col.day}</p>
                  <p className="text-sm text-muted-foreground">{selectedDetail.col.consultant}</p>
                  <div className="mt-3 rounded-md bg-red-50 border border-red-200 px-3 py-2">
                    <p className="text-sm font-semibold text-red-700">{selectedDetail.col.patientCount} patients in this slot</p>
                  </div>
                </div>
                <p className="text-[10px] font-semibold text-muted-foreground uppercase tracking-wider mb-2">Priority Ranking (this slot)</p>
                <div className="space-y-2">
                  {[...selectedDetail.events].sort((a, b) => ((a as any).slotRank || 99) - ((b as any).slotRank || 99)).map((ev) => {
                    const pColor = patients.find((p) => p.id === ev.patientId)?.color || "#888";
                    const isPri = (ev as any).isPriority === true;
                    return (
                      <div key={ev.id} className={`rounded-lg border p-3 ${isPri ? "border-green-300 bg-green-50" : "border-red-200 bg-red-50/50"}`}>
                        <div className="flex items-center gap-2">
                          {isPri ? <span className="text-green-600 text-[10px] font-bold">★ PRIORITY</span> : <span className="text-red-500 text-[10px] font-semibold">SURGE 3x</span>}
                        </div>
                        <div className="flex items-center gap-2 mt-1">
                          <span className="h-3 w-3 shrink-0 rounded-sm" style={{ background: pColor }} />
                          <span className="text-sm font-medium text-foreground">{ev.patientName}</span>
                        </div>
                        <div className="mt-1.5 flex items-center justify-between text-xs text-muted-foreground">
                          <span>{ev.consultantName}</span>
                          <span>{ev.treatment || "Session"}</span>
                        </div>
                        <div className="mt-2 flex items-center justify-between">
                          {isPri ? (
                            <span className="text-base font-bold text-green-700">₹{ev.basePrice}</span>
                          ) : (
                            <><span className="text-xs text-muted-foreground line-through">₹{ev.basePrice}</span><span className="text-base font-bold text-red-600">₹{ev.surgePrice}</span></>
                          )}
                        </div>
                        {isPri && <p className="mt-1 text-[10px] text-green-700">Highest attendance → normal price</p>}
                      </div>
                    );
                  })}
                </div>
              </div>
            ) : (
              <div>
                <h3 className="text-xs font-semibold text-muted-foreground uppercase tracking-wider mb-3">How it works</h3>
                <div className="space-y-3 text-sm text-muted-foreground">
                  <p>Each column = a time slot where <span className="font-medium text-foreground">3+ patients</span> booked the same consultant.</p>
                  <p>For each slot, the patient with the <span className="font-medium text-green-700">highest attendance</span> gets priority (normal price).</p>
                  <p>Others pay <span className="font-bold text-red-600">3x surge</span>.</p>
                  <p className="text-xs mt-4">Click any column header →</p>
                </div>
              </div>
            )}
          </aside>
        </div>
      )}
    </div>
  );
}
