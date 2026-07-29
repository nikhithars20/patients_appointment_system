const API_BASE = "http://localhost:8000";

export type Patient = {
  rank: number;
  patientId: string;
  patientName: string;
  email: string;
  phone: string;
  totalAppointments: number;
  mostPopularBookingTime: string;
  timesBookedAtThatSlot: number;
  allTimeSlots: Record<string, number>;
  preferredConsultant: string;
  preferredConsultantId: string;
  consultantVisits: number;
  past1Week: number;
  past2Months: number;
  past3Months: number;
  past6Months: number;
};

export type TimeSlot = {
  time: string;
  count: number;
};

export type Summary = {
  totalPatientsInDB: number;
  totalAppointmentsInDB: number;
  overallPeakTime: string;
  overallPeakTimeCount: number;
  averageAppointments: number;
  top10TimeSlots: TimeSlot[];
  generatedAt: string;
  totalPatientsAnalyzed?: number;
};

export type Pagination = {
  page: number;
  pageSize: number;
  totalPatients: number;
  totalPages: number;
  hasNext: boolean;
  hasPrev: boolean;
};

export type PaginatedResponse = {
  patients: Patient[];
  pagination: Pagination;
  summary: Summary;
};

export type PriorityPatientsResponse = {
  patients: Patient[];
  summary: Summary;
};

export type PatientDetail = {
  patientId: string;
  patientName: string;
  email: string;
  phone: string;
  totalAppointments: number;
  timeDistribution: Record<string, number>;
  statusDistribution: Record<string, number>;
  mostPopularBookingTime: string;
};

export type FetchPatientsParams = {
  page?: number;
  pageSize?: number;
  search?: string;
  sortBy?: string;
  sortDir?: "asc" | "desc";
  minAppointments?: number;
  centerId?: string;
};

export type Center = { id: string; name: string };

export async function fetchPatients(params: FetchPatientsParams = {}): Promise<PaginatedResponse> {
  const query = new URLSearchParams();
  if (params.page) query.set("page", params.page.toString());
  if (params.pageSize) query.set("pageSize", params.pageSize.toString());
  if (params.search) query.set("search", params.search);
  if (params.sortBy) query.set("sortBy", params.sortBy);
  if (params.sortDir) query.set("sortDir", params.sortDir);
  if (params.minAppointments) query.set("minAppointments", params.minAppointments.toString());
  if (params.centerId) query.set("centerId", params.centerId);

  const res = await fetch(`${API_BASE}/api/patients?${query.toString()}`);
  if (!res.ok) throw new Error(`API error: ${res.status}`);
  return res.json();
}

export async function fetchDashboardCenters(): Promise<Center[]> {
  const res = await fetch(`${API_BASE}/api/dashboard-centers`);
  if (!res.ok) throw new Error(`API error: ${res.status}`);
  const data = await res.json();
  return data.centers ?? [];
}

// Legacy — kept for backwards compat
export async function fetchPriorityPatients(limit = 20): Promise<PriorityPatientsResponse> {
  const res = await fetch(`${API_BASE}/api/priority-patients?limit=${limit}`);
  if (!res.ok) throw new Error(`API error: ${res.status}`);
  return res.json();
}

export async function fetchPatientDetail(patientId: string): Promise<PatientDetail> {
  const res = await fetch(`${API_BASE}/api/patients/${patientId}`);
  if (!res.ok) throw new Error(`API error: ${res.status}`);
  return res.json();
}

export async function refreshCache(): Promise<void> {
  const res = await fetch(`${API_BASE}/api/cache/refresh`, { method: "POST" });
  if (!res.ok) throw new Error(`API error: ${res.status}`);
}
