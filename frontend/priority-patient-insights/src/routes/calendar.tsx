import { useState, useEffect } from "react";
import { createFileRoute } from "@tanstack/react-router";
import { useQuery } from "@tanstack/react-query";

const API_BASE = "http://localhost:8000";

type Patient = {
  patientId: string;
  patientName: string;
  consultantName: string;
  attendanceRate: number;
  paidCount: number;
  cancelledCount: number;
  cancellationRate: number;
  paidAmount: number;
  slotTotal: number;
  slotAttended: number;
  slotAttendanceRate: number;
  isSlotCompliant: boolean;
  prediction: string;
  occupancyShare: number;
  shareOfSlot: number;
  futureBookings?: number;
  futureOccupancyShare?: number;
  bookings?: number;
  isCompliance?: boolean;
};
type TopCustomer = { patientId: string; patientName: string; consultantName: string; attendanceRate: number; paidCount: number; cancelledCount: number; paidAmount: number; slotTotal: number; slotAttended: number; slotAttendanceRate: number; bookings: number; prediction: string; isCompliant: boolean };
type CustomerCell = { patients: Patient[]; count: number; totalBookings: number; numerator: number; denominator: number; futureNumerator: number; futureDenominator: number; occupancyPct: number; futureOccupancyPct: number; futureCount: number; topCustomer: TopCustomer | null; scheduled: boolean; freeConsultants: number };
type Row = { time: string; display: string; cells: Record<string, CustomerCell> };

type ConsCustomer = { patientId: string; patientName: string; bookings: number; attendanceRate: number };
type ConsEntry = { consultantId: string; name: string; isFree: boolean; occupancyPct: number; futureOccupancyPct: number; isFutureFree: boolean; customerName: string | null; customers: ConsCustomer[] };
type ConsCell = { freeCount: number; totalCount: number; numerator: number; denominator: number; futureNumerator: number; futureDenominator: number; occupancyPct: number; futureOccupancyPct: number; scheduled: boolean; recommended: { consultantId: string; name: string; occupancyPct: number } | null; consultants: ConsEntry[] };
type ConsRow = { time: string; display: string; cells: Record<string, ConsCell> };

type Day = { date: string; dayName: string; dayShort: string; dayNumber: number };
type GridData = { week: { label: string; days: Day[]; offset: number }; schedule: Row[]; consultantSchedule: ConsRow[]; totalSlots: number; window: number; occurrences: number };
type Center = { centerId: string; name: string };

export const Route = createFileRoute("/calendar")({
  head: () => ({ meta: [{ title: "Calendar — Stance Health" }] }),
  component: CalendarPage,
});

// occupancy colour: full = red, busy = amber, open = green
function occColor(pct: number) {
  if (pct >= 80) return { bg: "#fecaca", fg: "#991b1b" };
  if (pct >= 50) return { bg: "#fef3c7", fg: "#92400e" };
  return { bg: "#dcfce7", fg: "#166534" };
}
function predColor(pred: string) {
  if (pred === "likely") return { bg: "#dcfce7", fg: "#166534", border: "#bbf7d0" };
  if (pred === "uncertain") return { bg: "#fef3c7", fg: "#92400e", border: "#fde68a" };
  return { bg: "#fecaca", fg: "#991b1b", border: "#fecaca" };
}

function CalendarPage() {
  const [consultantId, setConsultantId] = useState("");
  const [centerId, setCenterId] = useState("");
  const [division, setDivision] = useState("");
  const [weekOffset, setWeekOffset] = useState(0);
  const [window, setWindow] = useState(14);
  const [view, setView] = useState<"customer" | "consultant">("customer");
  const [timeframe, setTimeframe] = useState<"past" | "future">("past");  // past = last N days, future = next N days
  const [selectedCell, setSelectedCell] = useState<{ time: string; day: string } | null>(null);
  const [selectedRow, setSelectedRow] = useState<string | null>(null);   // time key -> whole-row summary
  const [selectedDay, setSelectedDay] = useState<number | null>(null);   // weekday idx -> whole-day summary
  const [selectedPerson, setSelectedPerson] = useState<{ type: "patient" | "consultant"; id: string; name: string } | null>(null);
  const clearSel = () => { setSelectedCell(null); setSelectedRow(null); setSelectedDay(null); };

  const { data: centersData } = useQuery({ queryKey: ["all-centers"], queryFn: async () => { const r = await fetch(`${API_BASE}/api/all-centers`); return r.json() as Promise<{ centers: Center[] }>; } });
  // Consultant list is scoped to the selected centre + division so the dropdown stays short
  const { data: consultantsData } = useQuery({
    queryKey: ["consultants-grid", centerId, division],
    queryFn: async () => {
      const p = new URLSearchParams();
      if (centerId) p.set("centerId", centerId);
      if (division) p.set("division", division);
      const r = await fetch(`${API_BASE}/api/consultants?${p}`);
      return r.json() as Promise<{ consultants: { consultantId: string; name: string }[] }>;
    },
  });

  const { data, isLoading } = useQuery({
    queryKey: ["weekly-grid", consultantId, centerId, division, weekOffset, window],
    queryFn: async () => {
      const p = new URLSearchParams();
      if (consultantId) p.set("consultantId", consultantId);
      if (centerId) p.set("centerId", centerId);
      if (division) p.set("division", division);
      p.set("weekOffset", weekOffset.toString());
      p.set("window", window.toString());
      const r = await fetch(`${API_BASE}/api/weekly-grid?${p}`);
      return r.json() as Promise<GridData>;
    },
  });

  const centers = centersData?.centers ?? [];
  const consultants = consultantsData?.consultants ?? [];

  // If the selected consultant doesn't work at the newly chosen centre/division,
  // clear the selection so the grid doesn't show an empty result.
  useEffect(() => {
    if (consultantId && consultants.length > 0 &&
        !consultants.some((c) => c.consultantId === consultantId)) {
      setConsultantId("");
    }
  }, [consultants, consultantId]);
  const schedule = data?.schedule ?? [];
  const consSchedule = data?.consultantSchedule ?? [];
  const days = data?.week?.days ?? [];

  // Overall aggregate % per row (a timing across all days) and per day (all timings)
  const fut = timeframe === "future";
  const rowPct: Record<string, number> = {};
  schedule.forEach((r) => {
    let n = 0, den = 0;
    days.forEach((_, i) => { const c = r.cells[String(i)]; n += fut ? c.futureNumerator : c.numerator; den += fut ? c.futureDenominator : c.denominator; });
    rowPct[r.time] = den ? Math.min(Math.round((n / den) * 100), 100) : 0;
  });
  const dayPct: number[] = days.map((_, i) => {
    let n = 0, den = 0;
    schedule.forEach((r) => { const c = r.cells[String(i)]; n += fut ? c.futureNumerator : c.numerator; den += fut ? c.futureDenominator : c.denominator; });
    return den ? Math.min(Math.round((n / den) * 100), 100) : 0;
  });

  const selectedCustomerCell: CustomerCell | null = (() => {
    if (!selectedCell) return null;
    const row = schedule.find((r) => r.time === selectedCell.time);
    return row ? row.cells[selectedCell.day] ?? null : null;
  })();
  const selectedConsCell: ConsCell | null = (() => {
    if (!selectedCell) return null;
    const row = consSchedule.find((r) => r.time === selectedCell.time);
    return row ? row.cells[selectedCell.day] ?? null : null;
  })();

  // ---- Row summary (one time slot across ALL days) ----
  const rowSummary = (() => {
    if (!selectedRow) return null;
    const cRow = schedule.find((r) => r.time === selectedRow);
    const conRow = consSchedule.find((r) => r.time === selectedRow);
    if (!cRow) return null;
    let num = 0, den = 0;
    const patients = new Map<string, { name: string; bookings: number }>();
    // customer -> which days they book THIS slot
    const custDayMap = new Map<string, { name: string; total: number; days: { dayShort: string; bookings: number }[] }>();
    const perDay: { day: string; dayName: string; occ: number; free: number; freeNames: string[]; custs: { name: string; bookings: number }[] }[] = [];
    days.forEach((d, i) => {
      const cell = cRow.cells[String(i)];
      const con = conRow?.cells[String(i)];
      num += fut ? cell.futureNumerator : cell.numerator;
      den += fut ? cell.futureDenominator : cell.denominator;
      cell.patients.forEach((p) => {
        const bk = fut ? (p.futureBookings ?? 0) : (p.bookings ?? 0);
        if (bk <= 0) return;   // only customers active in THIS timeframe
        const e = patients.get(p.patientId) ?? { name: p.patientName, bookings: 0 };
        e.bookings += bk; patients.set(p.patientId, e);
        const cd = custDayMap.get(p.patientId) ?? { name: p.patientName, total: 0, days: [] };
        cd.total += bk;
        cd.days.push({ dayShort: d.dayName.slice(0, 3), bookings: bk });
        custDayMap.set(p.patientId, cd);
      });
      perDay.push({
        day: String(i), dayName: d.dayName,
        occ: fut ? cell.futureOccupancyPct : cell.occupancyPct,
        free: (con?.consultants ?? []).filter((c) => (fut ? c.isFutureFree : c.isFree)).length,
        freeNames: (con?.consultants ?? []).filter((c) => (fut ? c.isFutureFree : c.isFree)).map((c) => c.name),
        custs: cell.patients.filter((p) => (fut ? (p.futureBookings ?? 0) : (p.bookings ?? 0)) > 0).map((p) => ({ name: p.patientName, bookings: fut ? (p.futureBookings ?? 1) : (p.bookings ?? 1) })),
      });
    });
    const custList = [...patients.values()].sort((a, b) => b.bookings - a.bookings);
    const custByDays = [...custDayMap.values()].sort((a, b) => b.total - a.total);
    const freest = [...perDay].sort((a, b) => a.occ - b.occ)[0];
    return { display: cRow.display, occ: den ? Math.min(Math.round((num / den) * 100), 100) : 0, num, den, custList, custByDays, perDay, freest };
  })();

  // ---- Day summary (one weekday across ALL time slots) ----
  const daySummary = (() => {
    if (selectedDay == null) return null;
    let num = 0, den = 0;
    const patients = new Map<string, { name: string; bookings: number }>();
    const perSlot: { time: string; occ: number }[] = [];
    schedule.forEach((r) => {
      const cell = r.cells[String(selectedDay)];
      num += fut ? cell.futureNumerator : cell.numerator;
      den += fut ? cell.futureDenominator : cell.denominator;
      cell.patients.forEach((p) => {
        const bk = fut ? (p.futureBookings ?? 0) : (p.bookings ?? 0);
        if (bk <= 0) return;
        const e = patients.get(p.patientId) ?? { name: p.patientName, bookings: 0 };
        e.bookings += bk; patients.set(p.patientId, e);
      });
      perSlot.push({ time: r.display, occ: fut ? cell.futureOccupancyPct : cell.occupancyPct });
    });
    const custList = [...patients.values()].sort((a, b) => b.bookings - a.bookings);
    return { dayName: days[selectedDay]?.dayName ?? "", occ: den ? Math.min(Math.round((num / den) * 100), 100) : 0, num, den, custList, perSlot };
  })();

  return (
    <div className="flex flex-1 flex-col h-[calc(100vh-56px)]">
      {/* Header — matches Stance Health: clean white bar, pill toggles, right-aligned filters */}
      <header className="flex h-14 items-center gap-4 border-b border-neutral-100 bg-white px-6">
        <h1 className="text-lg font-bold text-neutral-900 tracking-tight">Calendar</h1>

        {/* View toggle — pill shaped like Weekly/Daily on dev.stance.health */}
        <div className="ml-2 flex rounded-full bg-neutral-100 p-0.5">
          <button onClick={() => { setView("customer"); setSelectedCell(null); }} className={`px-4 py-1.5 text-xs font-semibold rounded-full transition ${view === "customer" ? "bg-[#DDFE71] text-[#0d0d0f] shadow-sm" : "text-neutral-600 hover:text-neutral-900"}`}>Customer</button>
          <button onClick={() => { setView("consultant"); setSelectedCell(null); }} className={`px-4 py-1.5 text-xs font-semibold rounded-full transition ${view === "consultant" ? "bg-[#DDFE71] text-[#0d0d0f] shadow-sm" : "text-neutral-600 hover:text-neutral-900"}`}>Consultant</button>
        </div>

        {/* Division toggle — pill */}
        <div className="flex rounded-full bg-neutral-100 p-0.5">
          <button onClick={() => setDivision("")} className={`px-3 py-1.5 text-xs font-semibold rounded-full transition ${!division ? "bg-white text-neutral-900 shadow-sm" : "text-neutral-500 hover:text-neutral-900"}`}>All</button>
          <button onClick={() => setDivision("physio")} className={`px-3 py-1.5 text-xs font-semibold rounded-full transition ${division === "physio" ? "bg-white text-neutral-900 shadow-sm" : "text-neutral-500 hover:text-neutral-900"}`}>Physio</button>
          <button onClick={() => setDivision("snc")} className={`px-3 py-1.5 text-xs font-semibold rounded-full transition ${division === "snc" ? "bg-white text-neutral-900 shadow-sm" : "text-neutral-500 hover:text-neutral-900"}`}>S&C</button>
        </div>

        {/* Week nav */}
        <div className="flex items-center gap-1.5">
          <button onClick={() => { setWeekOffset(weekOffset - 1); setSelectedCell(null); }} className="grid h-7 w-7 place-items-center rounded-full border border-neutral-200 text-neutral-500 hover:bg-neutral-50 text-sm">‹</button>
          <button onClick={() => { setWeekOffset(weekOffset + 1); setSelectedCell(null); }} className="grid h-7 w-7 place-items-center rounded-full border border-neutral-200 text-neutral-500 hover:bg-neutral-50 text-sm">›</button>
          {data && <span className="text-[13px] font-medium text-neutral-700 ml-1">{data.week.label}</span>}
        </div>

        {/* Filters — right */}
        <div className="ml-auto flex items-center gap-2">
          {/* Past / Future toggle */}
          <div className="flex rounded-full bg-neutral-100 p-0.5" title="Switch between last-N-days and next-N-days occupancy">
            <button onClick={() => setTimeframe("past")} className={`flex items-center gap-1 px-3 py-1.5 text-xs font-semibold rounded-full transition ${timeframe === "past" ? "bg-white text-neutral-900 shadow-sm" : "text-neutral-500 hover:text-neutral-900"}`}>← Past</button>
            <button onClick={() => setTimeframe("future")} className={`flex items-center gap-1 px-3 py-1.5 text-xs font-semibold rounded-full transition ${timeframe === "future" ? "bg-[#DDFE71] text-[#0d0d0f] shadow-sm" : "text-neutral-500 hover:text-neutral-900"}`}>Future →</button>
          </div>
          <select value={window} onChange={(e) => setWindow(Number(e.target.value))} className="rounded-full border border-neutral-200 bg-white px-3 py-1.5 text-xs font-medium text-neutral-700 outline-none">
            <option value={14}>{timeframe === "future" ? "next 14 days" : "last 14 days"}</option>
            <option value={30}>{timeframe === "future" ? "next 30 days" : "last 30 days"}</option>
            <option value={60}>{timeframe === "future" ? "next 60 days" : "last 60 days"}</option>
          </select>
          <select value={centerId} onChange={(e) => { setCenterId(e.target.value); setSelectedCell(null); }} className="rounded-full border border-neutral-200 bg-white px-3 py-1.5 text-xs font-medium text-neutral-700 outline-none">
            <option value="">All Centers</option>
            {centers.map((c) => <option key={c.centerId} value={c.centerId}>{c.name}</option>)}
          </select>
          <select value={consultantId} onChange={(e) => { setConsultantId(e.target.value); setSelectedCell(null); }} className="rounded-full border border-neutral-200 bg-white px-3 py-1.5 text-xs font-medium text-neutral-700 outline-none">
            <option value="">All Consultants</option>
            {consultants.map((c) => <option key={c.consultantId} value={c.consultantId}>{c.name}</option>)}
          </select>
        </div>
      </header>

      {isLoading ? (
        <div className="flex flex-1 items-center justify-center"><div className="h-8 w-8 animate-spin rounded-full border-4 border-[#DDFE71] border-t-transparent" /></div>
      ) : (
        <div className="flex flex-1 overflow-hidden min-h-0">
          {/* Grid */}
          <div className="flex-1 overflow-auto min-h-0">
            <table className="w-full border-collapse text-[13px]">
              <thead className="sticky top-0 z-10">
                <tr>
                  <th className="w-24 border-b border-r border-neutral-200 bg-white px-4 py-3 text-left text-xs font-semibold text-neutral-500 tracking-wide">Time</th>
                  {days.map((d, i) => (
                    <th
                      key={d.date}
                      onClick={() => { clearSel(); setSelectedDay(i); }}
                      className={`relative border-b border-r border-neutral-200 px-3 py-3 text-center min-w-[140px] cursor-pointer hover:bg-[#DDFE71]/10 ${selectedDay === i ? "bg-[#DDFE71]/20" : "bg-white"}`}
                      title={`${d.dayName} — ${dayPct[i]}% overall · click for summary`}
                    >
                      <span className="absolute left-1.5 top-1.5 rounded px-1 py-0.5 text-[9px] font-bold" style={{ background: occColor(dayPct[i]).bg, color: occColor(dayPct[i]).fg }}>{dayPct[i]}%</span>
                      <span className="block text-[11px] font-medium text-neutral-500">{d.dayName}</span>
                      <span className="block text-base font-bold text-neutral-900">{d.dayNumber}</span>
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {(view === "customer" ? schedule : consSchedule).map((row) => (
                  <tr key={row.time}>
                    <td
                      onClick={() => { clearSel(); setSelectedRow(row.time); }}
                      className={`relative border-b border-r border-neutral-200 px-3 py-3 whitespace-nowrap align-top cursor-pointer hover:bg-[#DDFE71]/10 ${selectedRow === row.time ? "bg-[#DDFE71]/20" : "bg-white"}`}
                      title={`${row.display} — ${rowPct[row.time]}% overall · click for summary`}
                    >
                      <span className="absolute left-1.5 top-1.5 rounded px-1 py-0.5 text-[9px] font-bold" style={{ background: occColor(rowPct[row.time]).bg, color: occColor(rowPct[row.time]).fg }}>{rowPct[row.time]}%</span>
                      <span className="block mt-4 text-[13px] font-semibold text-neutral-700">{row.display}</span>
                    </td>
                    {days.map((d, dayIdx) => {
                      const dayKey = String(dayIdx);
                      const isSelected = selectedCell?.time === row.time && selectedCell?.day === dayKey;

                      if (view === "customer") {
                        const cell = (row as Row).cells[dayKey];
                        const cOcc = fut ? cell?.futureOccupancyPct : cell?.occupancyPct;
                        const cNum = fut ? cell?.futureNumerator : cell?.numerator;
                        const cCap = fut ? cell?.futureDenominator : cell?.denominator;
                        const booked = cell && cNum > 0;
                        const open = cell && !booked && cCap > 0;
                        const has = booked || open;
                        const oc = booked ? occColor(cOcc) : null;
                        // Past → the compliance top customer; Future → the customer with most future bookings here
                        const futTop = fut
                          ? [...(cell?.patients ?? [])].filter((p) => (p.futureBookings ?? 0) > 0).sort((a, b) => (b.futureBookings ?? 0) - (a.futureBookings ?? 0))[0]
                          : null;
                        const moreCount = fut ? cell.futureCount - 1 : cell.count - 1;
                        return (
                          <td
                            key={d.date}
                            onClick={() => has && setSelectedCell({ time: row.time, day: dayKey })}
                            className={`relative border-b border-r border-neutral-200 px-1.5 py-1.5 align-top min-w-[150px] h-[62px] transition ${has ? "cursor-pointer" : ""} ${isSelected ? "ring-2 ring-[#DDFE71] ring-inset bg-[#DDFE71]/10" : has ? "hover:bg-neutral-50" : ""} ${open ? "bg-[#f0fdf4]" : ""}`}
                          >
                            {booked && oc && (
                              <>
                                <span className="absolute left-1 top-1 rounded px-1 py-0.5 text-[9px] font-bold" style={{ background: oc.bg, color: oc.fg }} title={fut ? "Future occupancy (next N days)" : "Past occupancy (last N days)"}>{fut ? `${cOcc}%→` : `${cOcc}%`}</span>
                                <div className="mt-4 flex flex-col gap-0.5">
                                  {fut ? (
                                    futTop && (
                                      <div className="rounded px-2 py-1 text-[11px] font-semibold truncate flex items-center gap-1 bg-sky-50 text-sky-700" title={`${futTop.patientName} — ${futTop.futureBookings} upcoming booking(s) at this slot`}>
                                        <span className="truncate">{futTop.patientName}{(futTop.futureBookings ?? 0) > 1 ? ` ×${futTop.futureBookings}` : ""}</span>
                                      </div>
                                    )
                                  ) : (
                                    cell.topCustomer && (
                                      <div className="rounded px-2 py-1 text-[11px] font-semibold truncate flex items-center gap-1" style={{ background: predColor(cell.topCustomer.prediction).bg, color: predColor(cell.topCustomer.prediction).fg }} title={`${cell.topCustomer.patientName} — attended ${cell.topCustomer.slotAttended}/${cell.topCustomer.slotTotal} at this slot (${cell.topCustomer.slotAttendanceRate}%) · ₹${cell.topCustomer.paidAmount.toLocaleString()} paid`}>
                                        <span className="truncate">{cell.topCustomer.patientName}{cell.topCustomer.bookings > 1 ? ` ×${cell.topCustomer.bookings}` : ""}</span>
                                      </div>
                                    )
                                  )}
                                  {moreCount > 0 && <span className="text-[10px] font-bold text-neutral-400 px-1">+{moreCount} more</span>}
                                </div>
                              </>
                            )}
                            {open && (
                              <>
                                <span className={`absolute left-1 top-1 rounded px-1 py-0.5 text-[9px] font-bold ${fut ? "bg-sky-50 text-sky-700" : "bg-[#dcfce7] text-[#166534]"}`}>{fut ? "0%→" : "0%"}</span>
                                <div className="mt-4 flex items-center gap-1 text-[11px] font-semibold text-emerald-700">
                                  <span className="h-1.5 w-1.5 rounded-full bg-emerald-500" />
                                  Open · {cell.freeConsultants} free
                                </div>
                              </>
                            )}
                          </td>
                        );
                      } else {
                        const cell = (row as ConsRow).cells[dayKey];
                        const has = cell && cell.scheduled;
                        const cOcc = fut ? cell?.futureOccupancyPct : cell?.occupancyPct;
                        const oc = has ? occColor(cOcc) : null;
                        // free consultants for THIS timeframe (list already sorted future-asc then past-asc)
                        const freeList = (cell?.consultants ?? []).filter((c) => (fut ? c.isFutureFree : c.isFree));
                        const recPick = freeList[0];
                        const recOcc = recPick ? (fut ? recPick.futureOccupancyPct : recPick.occupancyPct) : 0;
                        return (
                          <td
                            key={d.date}
                            onClick={() => has && setSelectedCell({ time: row.time, day: dayKey })}
                            className={`relative border-b border-r border-neutral-200 px-1.5 py-1.5 align-top min-w-[150px] h-[62px] transition ${has ? "cursor-pointer" : ""} ${isSelected ? "ring-2 ring-[#DDFE71] ring-inset bg-[#DDFE71]/10" : has ? "hover:bg-neutral-50" : ""}`}
                          >
                            {has && oc && (
                              <>
                                <span className="absolute left-1 top-1 rounded px-1 py-0.5 text-[9px] font-bold" style={{ background: oc.bg, color: oc.fg }} title={fut ? "Future occupancy (next N days)" : "Past occupancy (last N days)"}>{fut ? `${cOcc}%→` : `${cOcc}%`}</span>
                                <div className="mt-4 flex flex-col gap-0.5">
                                  {recPick ? (
                                    <div className={`rounded px-2 py-1 text-[11px] font-semibold truncate flex items-center gap-1 ${fut ? "bg-sky-50 text-sky-800" : "bg-emerald-50 text-emerald-800"}`} title={`${recPick.name} — ${recOcc}% occupied, most spare capacity`}>
                                      <span className="truncate">{recPick.name}</span>
                                      <span className={`ml-auto ${fut ? "text-sky-600" : "text-emerald-600"}`}>{recOcc}%</span>
                                    </div>
                                  ) : (
                                    <div className="rounded px-2 py-1 text-[11px] font-semibold bg-red-50 text-red-700 text-center">Full</div>
                                  )}
                                  <span className="text-[10px] font-bold text-neutral-400 px-1">{freeList.length}/{cell.totalCount} free</span>
                                </div>
                              </>
                            )}
                          </td>
                        );
                      }
                    })}
                  </tr>
                ))}
                {schedule.length === 0 && (
                  <tr><td colSpan={7} className="p-10 text-center text-neutral-400">No booking data in this window. Try a wider window or a different centre.</td></tr>
                )}
              </tbody>
            </table>
          </div>

          {/* Right panel */}
          {selectedCell && (
            <aside className="w-[340px] shrink-0 border-l border-neutral-200 bg-white flex flex-col min-h-0">
              <div className="px-5 py-4 border-b border-neutral-100 flex items-center justify-between">
                <div>
                  <p className="text-[15px] font-bold text-neutral-900">{(view === "customer" ? schedule : consSchedule).find((r) => r.time === selectedCell.time)?.display}</p>
                  <p className="text-[13px] text-neutral-500">{days[Number(selectedCell.day)]?.dayName}</p>
                </div>
                <button onClick={() => setSelectedCell(null)} className="grid h-7 w-7 place-items-center rounded-full text-neutral-400 hover:bg-neutral-100 text-lg">×</button>
              </div>

              <div className="flex-1 overflow-y-auto min-h-0 p-4">
                {view === "customer" ? (
                  !selectedCustomerCell || selectedCustomerCell.patients.length === 0 ? (
                    <div className="rounded-lg border border-emerald-200 bg-emerald-50 p-4 text-center">
                      <p className="text-2xl font-bold text-emerald-700">Open</p>
                      <p className="text-xs text-emerald-600 mt-1">{selectedCustomerCell?.freeConsultants ?? 0} consultant(s) free — bookable slot</p>
                    </div>
                  ) : (
                    <>
                      {/* BOTH percentages: past (last N days) and future (next N days) */}
                      <div className="mb-4 flex flex-col gap-1">
                        <div className="flex items-baseline gap-2">
                          <span className="text-3xl font-bold text-neutral-900">←{selectedCustomerCell.occupancyPct}%</span>
                          <span className="text-[13px] text-neutral-500">past · {selectedCustomerCell.numerator} ÷ {selectedCustomerCell.denominator}</span>
                        </div>
                        <div className="flex items-baseline gap-2">
                          <span className="text-xl font-bold text-sky-600">{selectedCustomerCell.futureOccupancyPct}%→</span>
                          <span className="text-[13px] text-neutral-500">future · {selectedCustomerCell.futureNumerator} ÷ {selectedCustomerCell.futureDenominator}</span>
                        </div>
                      </div>
                      <div className="space-y-1.5">
                        {selectedCustomerCell.patients.map((p, i) => {
                          const c = predColor(p.prediction);
                          return (
                            <button
                              key={i}
                              onClick={() => setSelectedPerson({ type: "patient", id: p.patientId, name: p.patientName })}
                              className="w-full text-left flex items-center gap-3 rounded-lg px-3 py-2.5 hover:bg-neutral-50 border border-transparent hover:border-neutral-200 transition"
                            >
                              <div className="flex-1 min-w-0">
                                <p className="text-[13px] font-semibold text-neutral-900 truncate">
                                  {p.patientName}{p.bookings && p.bookings > 1 ? ` ×${p.bookings}` : ""}
                                  {(p.futureBookings ?? 0) > 0 && <span className="ml-1 text-[9px] font-bold text-sky-600">· future ×{p.futureBookings}</span>}
                                </p>
                                <p className="text-[11px] text-neutral-500 truncate">{p.consultantName} · {p.cancellationRate}% cancels</p>
                                {/* share of the slot's occupancy: past (bar) + future */}
                                <div className="mt-1.5 flex items-center gap-1.5">
                                  <div className="flex-1 h-1.5 rounded-full bg-neutral-100 overflow-hidden">
                                    <div className="h-full rounded-full" style={{ width: `${p.shareOfSlot}%`, background: c.fg }} />
                                  </div>
                                  <span className="text-[10px] font-bold shrink-0" style={{ color: c.fg }}>←{p.occupancyShare}%</span>
                                  {(p.futureBookings ?? 0) > 0 && <span className="text-[10px] font-bold shrink-0 text-sky-600">{p.futureOccupancyShare}%→</span>}
                                </div>
                              </div>
                              <span className="shrink-0 rounded-full px-2 py-0.5 text-[10px] font-bold self-start" style={{ background: c.bg, color: c.fg }}>
                                {p.isSlotCompliant ? "Compliant" : p.prediction === "unlikely" ? "At Risk" : `${p.slotAttendanceRate}%`}
                              </span>
                            </button>
                          );
                        })}
                      </div>
                    </>
                  )
                ) : (
                  !selectedConsCell || selectedConsCell.totalCount === 0 ? (
                    <p className="text-neutral-400 text-sm">No consultants working this slot.</p>
                  ) : (
                    <>
                      <div className="mb-4 flex flex-col gap-1">
                        <div className="flex items-baseline gap-2">
                          <span className="text-3xl font-bold text-neutral-900">←{selectedConsCell.occupancyPct}%</span>
                          <span className="text-[13px] text-neutral-500">past · {selectedConsCell.numerator} ÷ {selectedConsCell.denominator}</span>
                        </div>
                        <div className="flex items-baseline gap-2">
                          <span className="text-xl font-bold text-sky-600">{selectedConsCell.futureOccupancyPct}%→</span>
                          <span className="text-[13px] text-neutral-500">future · {selectedConsCell.futureNumerator} ÷ {selectedConsCell.futureDenominator}</span>
                        </div>
                      </div>
                      <div className="space-y-1.5">
                        {selectedConsCell.consultants.map((c, i) => (
                          <div key={c.consultantId} className={`rounded-lg border p-3 ${c.isFree ? "border-emerald-200 bg-emerald-50" : "border-neutral-200 bg-neutral-50"}`}>
                            <div className="flex items-center justify-between">
                              <button onClick={() => setSelectedPerson({ type: "consultant", id: c.consultantId, name: c.name })} className="text-sm font-bold text-neutral-800 truncate underline decoration-dotted underline-offset-2 hover:text-[#DDFE71]">{c.name}</button>
                              <div className="flex items-center gap-1 shrink-0">
                                <span className={`text-[9px] font-bold px-2 py-0.5 rounded-full ${c.isFree ? "bg-emerald-200 text-emerald-800" : "bg-red-200 text-red-800"}`}>←{c.isFree ? "FREE" : "FULL"}</span>
                                <span className={`text-[9px] font-bold px-2 py-0.5 rounded-full ${c.isFutureFree ? "bg-sky-100 text-sky-700" : "bg-sky-200 text-sky-900"}`}>{c.isFutureFree ? "FREE" : "FULL"}→</span>
                              </div>
                            </div>
                            <div className="mt-2 flex items-center gap-2">
                              <span className="text-[9px] font-bold text-neutral-400 w-3 shrink-0">←</span>
                              <div className="flex-1 h-2 rounded-full bg-neutral-200 overflow-hidden">
                                <div className="h-full rounded-full" style={{ width: `${c.occupancyPct}%`, background: c.occupancyPct >= 80 ? "#ef4444" : c.occupancyPct >= 50 ? "#f59e0b" : "#22c55e" }} />
                              </div>
                              <span className="text-[11px] font-bold text-neutral-600 w-9 text-right shrink-0">{c.occupancyPct}%</span>
                            </div>
                            <div className="mt-1 flex items-center gap-2">
                              <span className="text-[9px] font-bold text-sky-400 w-3 shrink-0">→</span>
                              <div className="flex-1 h-2 rounded-full bg-neutral-200 overflow-hidden">
                                <div className="h-full rounded-full" style={{ width: `${c.futureOccupancyPct}%`, background: "#0ea5e9" }} />
                              </div>
                              <span className="text-[11px] font-bold text-sky-600 w-9 text-right shrink-0">{c.futureOccupancyPct}%</span>
                            </div>
                            {c.customers.length > 0 && (
                              <div className="mt-2 border-t border-neutral-200 pt-2">
                                <p className="text-[9px] font-bold text-neutral-400 uppercase tracking-wide mb-1">Occupied by</p>
                                <div className="flex flex-wrap gap-1">
                                  {c.customers.map((cu, j) => (
                                    <button key={j} onClick={() => setSelectedPerson({ type: "patient", id: cu.patientId, name: cu.patientName })} className="rounded-full bg-white border border-neutral-200 px-2 py-0.5 text-[10px] text-neutral-600 hover:border-[#DDFE71] hover:text-[#0d0d0f]" title={`${cu.attendanceRate}% attendance — click for info`}>
                                      {cu.patientName}{cu.bookings > 1 ? ` ×${cu.bookings}` : ""}
                                    </button>
                                  ))}
                                </div>
                              </div>
                            )}
                            {i === 0 && c.isFree && <p className="mt-2 text-[9px] font-bold text-emerald-700">RECOMMENDED</p>}
                          </div>
                        ))}
                      </div>
                    </>
                  )
                )}
              </div>
            </aside>
          )}

          {/* Row summary — one time slot across all days */}
          {selectedRow && rowSummary && (
            <aside className="w-[340px] shrink-0 border-l border-neutral-200 bg-white flex flex-col min-h-0">
              <div className="px-5 py-4 border-b border-neutral-100 flex items-center justify-between">
                <div>
                  <p className="text-[15px] font-bold text-neutral-900">{rowSummary.display}</p>
                  <p className="text-[13px] text-neutral-500">All days · {fut ? `next ${window}d` : `last ${window}d`}</p>
                </div>
                <button onClick={clearSel} className="grid h-7 w-7 place-items-center rounded-full text-neutral-400 hover:bg-neutral-100 text-lg">×</button>
              </div>
              <div className="flex-1 overflow-y-auto min-h-0 p-4">
                <div className="mb-4 flex items-baseline gap-2">
                  <span className={`text-3xl font-bold ${fut ? "text-sky-600" : "text-neutral-900"}`}>{fut ? `${rowSummary.occ}%→` : `${rowSummary.occ}%`}</span>
                  <span className="text-[13px] text-neutral-500">{rowSummary.num} bookings ÷ {rowSummary.den} available</span>
                </div>

                {view === "consultant" ? (
                  <>
                    <p className="text-[11px] font-bold text-neutral-400 uppercase tracking-wider mb-2">{fut ? "Future-free" : "Free"} consultants by day (Mon → Sat)</p>
                    <div className="space-y-2">
                      {rowSummary.perDay.map((d) => (
                        <div key={d.day} className="rounded-lg border border-neutral-200 p-3">
                          <div className="flex items-center justify-between mb-1.5">
                            <span className="text-[13px] font-bold text-neutral-900">{d.dayName}</span>
                            <span className="text-[11px] font-bold px-2 py-0.5 rounded-full bg-emerald-100 text-emerald-700">{d.free} free</span>
                          </div>
                          {d.freeNames.length > 0 ? (
                            <div className="flex flex-wrap gap-1">
                              {d.freeNames.map((n, j) => (
                                <span key={j} className="rounded-full bg-emerald-50 border border-emerald-100 px-2 py-0.5 text-[10px] font-medium text-emerald-700">{n}</span>
                              ))}
                            </div>
                          ) : (
                            <p className="text-[11px] text-neutral-400">No free consultants — fully booked</p>
                          )}
                        </div>
                      ))}
                    </div>
                  </>
                ) : (
                  <>
                    <p className="text-[11px] font-bold text-neutral-400 uppercase tracking-wider mb-2">Customers &amp; preferred day(s) at {rowSummary.display}</p>
                    <div className="space-y-1.5">
                      {rowSummary.custByDays.map((c, i) => (
                        <div key={i} className="flex items-center gap-2 rounded-lg border border-neutral-200 px-3 py-2">
                          <div className="flex-1 min-w-0">
                            <p className="text-[13px] font-semibold text-neutral-900 truncate">{c.name}</p>
                            <div className="mt-1 flex flex-wrap gap-1">
                              {c.days.map((d, j) => (
                                <span key={j} className="rounded-full bg-[#DDFE71]/25 px-2 py-0.5 text-[10px] font-semibold text-[#0d0d0f]">{d.dayShort}{d.bookings > 1 ? ` ×${d.bookings}` : ""}</span>
                              ))}
                            </div>
                          </div>
                          <span className="text-[10px] font-bold text-neutral-500 shrink-0">{c.total}x</span>
                        </div>
                      ))}
                    </div>
                  </>
                )}
              </div>
            </aside>
          )}

          {/* Day summary — one weekday across all time slots */}
          {selectedDay != null && daySummary && (
            <aside className="w-[340px] shrink-0 border-l border-neutral-200 bg-white flex flex-col min-h-0">
              <div className="px-5 py-4 border-b border-neutral-100 flex items-center justify-between">
                <div>
                  <p className="text-[15px] font-bold text-neutral-900">{daySummary.dayName}</p>
                  <p className="text-[13px] text-neutral-500">All timings · {fut ? `next ${window}d` : `last ${window}d`}</p>
                </div>
                <button onClick={clearSel} className="grid h-7 w-7 place-items-center rounded-full text-neutral-400 hover:bg-neutral-100 text-lg">×</button>
              </div>
              <div className="flex-1 overflow-y-auto min-h-0 p-4">
                <div className="mb-4 flex items-baseline gap-2">
                  <span className={`text-3xl font-bold ${fut ? "text-sky-600" : "text-neutral-900"}`}>{fut ? `${daySummary.occ}%→` : `${daySummary.occ}%`}</span>
                  <span className="text-[13px] text-neutral-500">{daySummary.num} bookings ÷ {daySummary.den} available</span>
                </div>

                <p className="text-[11px] font-bold text-neutral-400 uppercase tracking-wider mb-2">Occupancy by time</p>
                <div className="space-y-1.5 mb-4">
                  {daySummary.perSlot.map((s) => (
                    <div key={s.time} className="flex items-center gap-2">
                      <span className="w-16 text-[11px] font-semibold text-neutral-700">{s.time}</span>
                      <div className="flex-1 h-2 rounded-full bg-neutral-100 overflow-hidden">
                        <div className="h-full rounded-full" style={{ width: `${s.occ}%`, background: s.occ >= 80 ? "#ef4444" : s.occ >= 50 ? "#f59e0b" : "#22c55e" }} />
                      </div>
                      <span className="text-[11px] font-bold text-neutral-600 w-9 text-right">{s.occ}%</span>
                    </div>
                  ))}
                </div>

              </div>
            </aside>
          )}
        </div>
      )}

      {selectedPerson && (
        <PersonModal person={selectedPerson} window={window} centerId={centerId} onClose={() => setSelectedPerson(null)} />
      )}
    </div>
  );
}

type PatientDetail = { patientName: string; email: string; phone: string; totalAppointments: number; mostPopularBookingTime: string; statusDistribution: Record<string, number>; timeDistribution: Record<string, number> };
type ConsultantInfo = { name: string; designation: string; division: string; window: number; totalBookings: number; distinctPatients: number; busiestSlots: { slot: string; count: number }[]; topCustomers: { patientId: string; patientName: string; bookings: number }[] };

function PersonModal({ person, window, centerId, onClose }: { person: { type: "patient" | "consultant"; id: string; name: string }; window: number; centerId: string; onClose: () => void }) {
  const { data, isLoading } = useQuery({
    queryKey: ["person", person.type, person.id, window, centerId],
    queryFn: async () => {
      if (person.type === "patient") {
        const r = await fetch(`${API_BASE}/api/patients/${person.id}`);
        return r.json() as Promise<PatientDetail>;
      }
      const p = new URLSearchParams({ window: String(window) });
      if (centerId) p.set("centerId", centerId);
      const r = await fetch(`${API_BASE}/api/consultants/${person.id}/info?${p}`);
      return r.json() as Promise<ConsultantInfo>;
    },
    enabled: !!person.id,
  });

  const attendance = (() => {
    if (person.type !== "patient" || !data) return null;
    const sd = (data as PatientDetail).statusDistribution || {};
    const attended = (sd.PAID || 0) + (sd.VISITED || 0) + (sd.COMPLETED || 0);
    const total = Object.values(sd).reduce((a, b) => a + b, 0);
    return total > 0 ? Math.round((attended / total) * 100) : null;
  })();

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4" onClick={onClose}>
      <div className="w-[380px] max-h-[80vh] overflow-y-auto rounded-2xl bg-white shadow-xl" onClick={(e) => e.stopPropagation()}>
        <div className="flex items-start justify-between border-b border-neutral-200 p-4">
          <div className="flex items-center gap-3">
            <span className="grid h-10 w-10 place-items-center rounded-full text-sm font-bold text-white" style={{ background: person.type === "patient" ? "#7c3aed" : "#0ea5e9" }}>
              {person.name.split(" ").map((n) => n[0]).slice(0, 2).join("").toUpperCase()}
            </span>
            <div>
              <p className="text-base font-bold text-neutral-900">{person.name}</p>
              <p className="text-[11px] uppercase tracking-wide text-neutral-400">{person.type === "patient" ? "Customer" : "Consultant"}</p>
            </div>
          </div>
          <button onClick={onClose} className="grid h-7 w-7 place-items-center rounded-full text-neutral-400 hover:bg-neutral-100">✕</button>
        </div>

        <div className="p-4">
          {isLoading ? (
            <div className="flex items-center justify-center py-8"><div className="h-6 w-6 animate-spin rounded-full border-2 border-[#DDFE71] border-t-transparent" /></div>
          ) : !data ? (
            <p className="text-sm text-neutral-400">No info available.</p>
          ) : person.type === "patient" ? (
            (() => {
              const d = data as PatientDetail;
              return (
                <div className="space-y-3">
                  <div className="grid grid-cols-2 gap-2">
                    <Stat label="Total appts" value={String(d.totalAppointments)} />
                    <Stat label="Attendance" value={attendance != null ? `${attendance}%` : "—"} />
                    <Stat label="Top time" value={d.mostPopularBookingTime || "—"} />
                    <Stat label="Phone" value={d.phone || "—"} />
                  </div>
                  {d.email && <p className="text-[12px] text-neutral-500 break-all">{d.email}</p>}
                  {d.statusDistribution && Object.keys(d.statusDistribution).length > 0 && (
                    <div>
                      <p className="text-[10px] font-bold uppercase tracking-wide text-neutral-400 mb-1">Status breakdown</p>
                      <div className="flex flex-wrap gap-1">
                        {Object.entries(d.statusDistribution).map(([s, n]) => (
                          <span key={s} className="rounded-full bg-neutral-100 px-2 py-0.5 text-[10px] font-medium text-neutral-600">{s}: {n}</span>
                        ))}
                      </div>
                    </div>
                  )}
                  <a href="/" className="block text-center text-[11px] font-semibold text-[#0d0d0f] hover:underline">View full profile in Dashboard →</a>
                </div>
              );
            })()
          ) : (
            (() => {
              const d = data as ConsultantInfo;
              return (
                <div className="space-y-3">
                  <div className="flex items-center gap-2">
                    <span className="rounded-full bg-sky-100 px-2 py-0.5 text-[10px] font-bold uppercase text-sky-700">{d.division === "snc" ? "S&C" : "Physio"}</span>
                    {d.designation && <span className="text-[11px] text-neutral-500">{d.designation}</span>}
                  </div>
                  <div className="grid grid-cols-2 gap-2">
                    <Stat label={`Bookings (${d.window}d)`} value={String(d.totalBookings)} />
                    <Stat label="Distinct patients" value={String(d.distinctPatients)} />
                  </div>
                  {d.busiestSlots?.length > 0 && (
                    <div>
                      <p className="text-[10px] font-bold uppercase tracking-wide text-neutral-400 mb-1">Busiest slots</p>
                      <div className="flex flex-wrap gap-1">
                        {d.busiestSlots.map((s) => (
                          <span key={s.slot} className="rounded-full bg-neutral-100 px-2 py-0.5 text-[10px] font-medium text-neutral-600">{s.slot} · {s.count}</span>
                        ))}
                      </div>
                    </div>
                  )}
                  {d.topCustomers?.length > 0 && (
                    <div>
                      <p className="text-[10px] font-bold uppercase tracking-wide text-neutral-400 mb-1">Booked most by</p>
                      <div className="space-y-1">
                        {d.topCustomers.map((cu) => (
                          <div key={cu.patientId} className="flex items-center justify-between rounded-lg bg-neutral-50 px-2.5 py-1.5">
                            <span className="text-[12px] font-medium text-neutral-700 truncate">{cu.patientName}</span>
                            <span className="text-[10px] font-bold text-neutral-500 shrink-0">{cu.bookings}x</span>
                          </div>
                        ))}
                      </div>
                    </div>
                  )}
                </div>
              );
            })()
          )}
        </div>
      </div>
    </div>
  );
}

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-lg border border-neutral-200 p-2.5">
      <p className="text-[10px] font-medium uppercase tracking-wide text-neutral-400">{label}</p>
      <p className="mt-0.5 text-sm font-bold text-neutral-800 truncate">{value}</p>
    </div>
  );
}
