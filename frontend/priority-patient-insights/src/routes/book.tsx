import { useState, useMemo } from "react";
import { createFileRoute, Link } from "@tanstack/react-router";
import { useQuery } from "@tanstack/react-query";
import { fetchPatients } from "../lib/api";

const API_BASE = "http://localhost:8000";

type Consultant = { consultantId: string; name: string; email: string; phone: string };
type Slot = { time: string; display: string; isPreferred?: boolean; label?: string };
type RequestedSlot = { startTime: string; endTime: string; startDisplay: string; endDisplay: string; priority: number; isRecurring: boolean };
type BookingData = {
  consultantId: string;
  suggestions: Slot[];
  allFreeSlots: { time: string; display: string }[];
  availabilityWindows: { startDisplay: string; endDisplay: string; title: string }[];
  totalFreeSlots: number;
  patientPreferredTime: string | null;
  patientRequestedSlots: RequestedSlot[];
};

export const Route = createFileRoute("/book")({
  head: () => ({
    meta: [
      { title: "Book Appointment — Stance Health" },
      { name: "description", content: "Book an appointment slot with your consultant." },
    ],
  }),
  component: BookingPage,
});

function BookingPage() {
  const [selectedConsultant, setSelectedConsultant] = useState("");
  const [patientSearch, setPatientSearch] = useState("");
  const [selectedPatientId, setSelectedPatientId] = useState("");
  const [selectedPatientName, setSelectedPatientName] = useState("");
  const [showPatientDropdown, setShowPatientDropdown] = useState(false);
  const [selectedSlot, setSelectedSlot] = useState<string | null>(null);
  const [showAllSlots, setShowAllSlots] = useState(false);

  // Fetch consultants
  const { data: consultantsData } = useQuery({
    queryKey: ["consultants"],
    queryFn: async () => {
      const res = await fetch(`${API_BASE}/api/consultants`);
      if (!res.ok) throw new Error("Failed to fetch consultants");
      return res.json() as Promise<{ consultants: Consultant[] }>;
    },
  });

  // Fetch patients for name search
  const { data: patientsData } = useQuery({
    queryKey: ["patients-for-booking", patientSearch],
    queryFn: () => fetchPatients({ page: 1, pageSize: 20, search: patientSearch }),
    enabled: patientSearch.length >= 2,
  });

  // Fetch slots
  const { data: slotsData, isLoading: slotsLoading } = useQuery({
    queryKey: ["booking-slots", selectedConsultant, selectedPatientId],
    queryFn: async () => {
      const params = new URLSearchParams();
      if (selectedPatientId) params.set("patientId", selectedPatientId);
      const res = await fetch(`${API_BASE}/api/booking/slots/${selectedConsultant}?${params}`);
      if (!res.ok) throw new Error("Failed to fetch slots");
      return res.json() as Promise<BookingData>;
    },
    enabled: !!selectedConsultant,
  });

  const consultants = consultantsData?.consultants ?? [];
  const suggestions = slotsData?.suggestions ?? [];
  const allFreeSlots = slotsData?.allFreeSlots ?? [];
  const windows = slotsData?.availabilityWindows ?? [];

  // Deduplicate availability windows for display
  const uniqueWindows = useMemo(() => {
    const seen = new Set<string>();
    return windows.filter((w) => {
      const key = `${w.startDisplay}-${w.endDisplay}`;
      if (seen.has(key)) return false;
      seen.add(key);
      return true;
    }).slice(0, 3);
  }, [windows]);

  const filteredPatients = patientsData?.patients ?? [];

  const handleSelectPatient = (id: string, name: string, preferredConsId: string) => {
    setSelectedPatientId(id);
    setSelectedPatientName(name);
    setPatientSearch(name);
    setShowPatientDropdown(false);
    setSelectedSlot(null);
    // Auto-select the patient's preferred consultant
    if (preferredConsId) {
      setSelectedConsultant(preferredConsId);
    }
  };

  return (
    <div className="flex min-h-screen flex-col bg-background">
      {/* Header */}
      <header className="flex h-16 items-center gap-3 border-b border-border bg-card px-3 sm:px-5">
        <Link to="/" className="grid h-9 w-9 shrink-0 place-items-center rounded-full text-muted-foreground transition hover:bg-accent">
          <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round"><path d="M15 18l-6-6 6-6" /></svg>
        </Link>
        <h1 className="font-['Google_Sans'] text-xl font-normal text-foreground">Book Appointment</h1>
        {selectedPatientName && (
          <span className="ml-3 rounded-full bg-accent px-3 py-1 text-xs font-medium text-accent-foreground">
            Patient: {selectedPatientName}
          </span>
        )}
      </header>

      <div className="flex flex-1 flex-col md:flex-row">
        {/* Sidebar */}
        <aside className="border-b border-border bg-card px-4 py-6 md:w-80 md:shrink-0 md:border-b-0 md:border-r">
          <div className="space-y-5">
            {/* Patient Name Search */}
            <div className="relative">
              <label className="text-xs font-medium text-muted-foreground">Patient Name</label>
              <input
                type="text"
                value={patientSearch}
                onChange={(e) => { setPatientSearch(e.target.value); setShowPatientDropdown(true); setSelectedPatientId(""); setSelectedPatientName(""); }}
                onFocus={() => setShowPatientDropdown(true)}
                placeholder="Type patient name..."
                className="mt-1 w-full rounded-lg border border-border bg-card px-3 py-2.5 text-sm placeholder:text-muted-foreground"
              />
              {showPatientDropdown && filteredPatients.length > 0 && patientSearch.length >= 2 && !selectedPatientName && (
                <div className="absolute z-10 mt-1 w-full rounded-lg border border-border bg-card shadow-lg max-h-48 overflow-y-auto">
                  {filteredPatients.map((p) => (
                    <button
                      key={p.patientId}
                      onClick={() => handleSelectPatient(p.patientId, p.patientName, p.preferredConsultantId ?? "")}
                      className="flex w-full items-center justify-between px-3 py-2 text-left text-sm hover:bg-accent transition"
                    >
                      <div>
                        <span className="text-foreground">{p.patientName}</span>
                        {p.preferredConsultant && p.preferredConsultant !== "N/A" && (
                          <span className="ml-2 text-[10px] text-green-600">→ {p.preferredConsultant}</span>
                        )}
                      </div>
                      <span className="text-[10px] text-muted-foreground">{p.totalAppointments} appts</span>
                    </button>
                  ))}
                </div>
              )}
            </div>

            {/* Consultant Select */}
            <div>
              <label className="text-xs font-medium text-muted-foreground">Select Consultant</label>
              <select
                value={selectedConsultant}
                onChange={(e) => { setSelectedConsultant(e.target.value); setSelectedSlot(null); }}
                className="mt-1 w-full rounded-lg border border-border bg-card px-3 py-2.5 text-sm"
              >
                <option value="">Choose a consultant...</option>
                {consultants.map((c) => (
                  <option key={c.consultantId} value={c.consultantId}>{c.name}</option>
                ))}
              </select>
            </div>

            {/* Compact info */}
            {slotsData && (
              <div className="rounded-xl border border-border bg-muted/30 p-4 space-y-2">
                <div className="flex items-center justify-between">
                  <span className="text-xs text-muted-foreground">Free slots</span>
                  <span className="text-sm font-medium text-foreground">{slotsData.totalFreeSlots}</span>
                </div>
                {slotsData.patientPreferredTime && (
                  <div className="flex items-center justify-between">
                    <span className="text-xs text-muted-foreground">Preferred time</span>
                    <span className="rounded-full bg-green-100 px-2.5 py-0.5 text-xs font-bold text-green-700">{slotsData.patientPreferredTime}</span>
                  </div>
                )}
                {uniqueWindows.length > 0 && (
                  <div className="pt-2 border-t border-border">
                    <span className="text-[10px] font-medium text-muted-foreground uppercase tracking-wide">Working Hours</span>
                    {uniqueWindows.map((w, i) => (
                      <p key={i} className="text-xs text-foreground mt-0.5">{w.startDisplay} — {w.endDisplay}</p>
                    ))}
                  </div>
                )}
              </div>
            )}
          </div>
        </aside>

        {/* Main */}
        <main className="flex-1 px-4 py-6 sm:px-8">
          {!selectedConsultant ? (
            <div className="flex h-64 flex-col items-center justify-center gap-2 text-sm text-muted-foreground">
              <svg width="40" height="40" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.5" className="text-muted-foreground/50"><circle cx="12" cy="12" r="10" /><path d="M12 6v6l4 2" strokeLinecap="round" /></svg>
              <p>Select a patient and consultant to see available slots</p>
            </div>
          ) : slotsLoading ? (
            <div className="flex h-64 items-center justify-center">
              <div className="h-8 w-8 animate-spin rounded-full border-4 border-primary border-t-transparent" />
            </div>
          ) : (
            <div className="space-y-8">
              {/* Patient's Preferred Timing (from their settings) */}
              {slotsData?.patientRequestedSlots && slotsData.patientRequestedSlots.length > 0 && (
                <section className="rounded-2xl border-2 border-blue-200 bg-blue-50 p-5">
                  <div className="flex items-center gap-2 mb-3">
                    <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" className="text-blue-600"><circle cx="12" cy="12" r="10" /><path d="M12 6v6l4 2" strokeLinecap="round" /></svg>
                    <h2 className="font-['Google_Sans'] text-base font-medium text-blue-900">Patient's Preferred Timing</h2>
                    <span className="ml-auto rounded-full bg-blue-100 px-2.5 py-0.5 text-[9px] font-bold text-blue-700">SET BY PATIENT</span>
                  </div>
                  <div className="flex flex-wrap gap-3">
                    {slotsData.patientRequestedSlots.map((rs, i) => (
                      <div key={i} className="rounded-xl border border-blue-200 bg-white px-4 py-3 text-center">
                        <span className="block text-lg font-medium text-blue-900">{rs.startDisplay}</span>
                        {rs.endDisplay && <span className="block text-xs text-blue-600">to {rs.endDisplay}</span>}
                        {rs.isRecurring && <span className="mt-1 block text-[9px] text-blue-500">Recurring</span>}
                      </div>
                    ))}
                  </div>
                </section>
              )}

              {/* Suggested Slots */}
              <section>
                <h2 className="font-['Google_Sans'] text-lg font-medium text-foreground mb-1">Recommended Slots</h2>
                <p className="text-xs text-muted-foreground mb-5">
                  {slotsData?.patientPreferredTime
                    ? `Based on ${selectedPatientName || "patient"}'s booking history — most booked time is highlighted`
                    : "Select a patient to see personalized recommendations"}
                </p>
                <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
                  {suggestions.map((slot, i) => (
                    <button
                      key={slot.time}
                      onClick={() => setSelectedSlot(slot.time)}
                      className={`relative rounded-2xl border-2 p-6 text-left transition ${
                        selectedSlot === slot.time
                          ? "border-primary bg-primary/5 shadow-lg ring-2 ring-primary/20"
                          : slot.isPreferred
                          ? "border-green-500 bg-green-50 shadow-sm"
                          : "border-border hover:border-primary/50 hover:shadow-sm"
                      }`}
                    >
                      {slot.isPreferred && (
                        <span className="absolute -top-2 left-4 rounded-full bg-green-600 px-2.5 py-0.5 text-[9px] font-bold text-white shadow-sm">
                          PREFERRED
                        </span>
                      )}
                      <span className="block text-[10px] font-medium uppercase tracking-wide text-muted-foreground">
                        {i === 0 && slot.isPreferred ? "Recommended" : `Option ${i + 1}`}
                      </span>
                      <span className="mt-3 block font-['Google_Sans'] text-2xl font-medium text-foreground">{slot.display}</span>
                      <span className="mt-2 block text-xs text-muted-foreground">{slot.label}</span>
                      {(slot as any).isSurging && (
                        <span className="mt-2 inline-block rounded-full bg-orange-100 border border-orange-300 px-2.5 py-0.5 text-[10px] font-bold text-orange-700">
                          🔥 2x surge — {(slot as any).demand} booked
                        </span>
                      )}
                      {selectedSlot === slot.time && (
                        <div className="mt-3 flex items-center gap-1 text-xs font-medium text-primary">
                          <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"><path d="M20 6L9 17l-5-5" strokeLinecap="round" strokeLinejoin="round" /></svg>
                          Selected
                        </div>
                      )}
                    </button>
                  ))}
                  {suggestions.length === 0 && (
                    <p className="col-span-4 rounded-xl border border-dashed border-border p-8 text-center text-sm text-muted-foreground">
                      No slots available for this consultant.
                    </p>
                  )}
                </div>
              </section>

              {/* All Free Slots */}
              {allFreeSlots.length > 0 && (
                <section>
                  <button
                    onClick={() => setShowAllSlots(!showAllSlots)}
                    className="flex items-center gap-2 text-sm font-medium text-foreground hover:text-primary transition"
                  >
                    <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" className={`transition ${showAllSlots ? "rotate-90" : ""}`}>
                      <path d="M9 18l6-6-6-6" strokeLinecap="round" strokeLinejoin="round" />
                    </svg>
                    {showAllSlots ? "Hide" : "View"} all {allFreeSlots.length} available slots
                  </button>

                  {showAllSlots && (
                    <div className="mt-4 grid grid-cols-3 gap-2 sm:grid-cols-4 md:grid-cols-6 lg:grid-cols-8">
                      {allFreeSlots.map((slot) => (
                        <button
                          key={slot.time}
                          onClick={() => setSelectedSlot(slot.time)}
                          className={`rounded-xl border px-3 py-2.5 text-center text-xs font-medium transition ${
                            selectedSlot === slot.time
                              ? "border-primary bg-primary text-primary-foreground shadow-sm"
                              : (slot as any).isSurging
                              ? "border-orange-300 bg-orange-50 text-orange-800 hover:bg-orange-100"
                              : "border-border hover:border-primary/50 hover:bg-accent/30 text-foreground"
                          }`}
                        >
                          <span className="block">{slot.display}</span>
                          {(slot as any).isSurging && <span className="block text-[9px] text-orange-600 mt-0.5">2x</span>}
                        </button>
                      ))}
                    </div>
                  )}
                </section>
              )}

              {/* Confirm */}
              {selectedSlot && (
                <section className="rounded-2xl border border-primary/20 bg-primary/5 p-6">
                  <div className="flex items-start justify-between">
                    <div>
                      <h3 className="font-['Google_Sans'] text-base font-medium text-foreground">Confirm Booking</h3>
                      <dl className="mt-3 space-y-1 text-sm">
                        <div className="flex gap-2">
                          <dt className="text-muted-foreground">Time:</dt>
                          <dd className="font-medium text-foreground">{suggestions.find(s => s.time === selectedSlot)?.display || allFreeSlots.find(s => s.time === selectedSlot)?.display}</dd>
                        </div>
                        <div className="flex gap-2">
                          <dt className="text-muted-foreground">Consultant:</dt>
                          <dd className="font-medium text-foreground">{consultants.find(c => c.consultantId === selectedConsultant)?.name}</dd>
                        </div>
                        {selectedPatientName && (
                          <div className="flex gap-2">
                            <dt className="text-muted-foreground">Patient:</dt>
                            <dd className="font-medium text-foreground">{selectedPatientName}</dd>
                          </div>
                        )}
                      </dl>
                    </div>
                    <button className="rounded-full bg-primary px-6 py-2.5 text-sm font-medium text-primary-foreground transition hover:bg-primary/90">
                      Confirm
                    </button>
                  </div>
                </section>
              )}
            </div>
          )}
        </main>
      </div>
    </div>
  );
}
