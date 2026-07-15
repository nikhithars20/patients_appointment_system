# Frontend Prompt — Priority Patients Dashboard

Use the following prompt to build the frontend with any AI coding tool or hand it to a developer:

---

## Prompt

> Build a **React dashboard** (using Next.js or Vite + React) that displays a "Priority Patients Report" for a healthcare clinic management system. The dashboard consumes a JSON data file and presents booking analytics.
>
> ### Data Source
> The backend generates a JSON file (`frequent_patients.json`) with this structure:
> ```json
> [
>   {
>     "rank": 1,
>     "patientName": "Malavika Rakesh",
>     "totalAppointments": 287,
>     "mostPopularBookingTime": "10:30",
>     "timesBookedAtThatSlot": 45
>   }
> ]
> ```
>
> ### Pages / Sections Required
>
> **1. Summary Cards (top of page)**
> - Total patients analyzed: 20
> - Highest appointment count (show patient name + count)
> - Overall most popular time slot across all 20 patients
> - Average appointments per priority patient
>
> **2. Patient Table**
> - Columns: Rank, Patient Name, Total Appointments, Most Popular Booking Time, Times at That Slot
> - Sortable by any column
> - Search/filter by patient name
> - Highlight rows where time is "N/A" in a warning color
>
> **3. Time Slot Distribution Chart**
> - Bar chart or heatmap showing which time slots are most popular across all 20 patients
> - X-axis: time slots (e.g., 09:00, 09:30, 10:00, ...)
> - Y-axis: number of patients who prefer that slot
>
> **4. Individual Patient Detail (click a row to expand)**
> - Show patient name, email, phone
> - Pie chart or bar chart of their personal time distribution
> - Appointment trend (if historical data available)
>
> ### Design Requirements
> - Use **Tailwind CSS** for styling
> - Use **Recharts** or **Chart.js** for visualizations
> - Responsive design (mobile-friendly)
> - Color scheme: clean healthcare aesthetic (whites, light blues, greens)
> - Dark mode toggle (optional)
> - Use a card-based layout with subtle shadows
>
> ### Technical Requirements
> - TypeScript
> - Load data from a static JSON file (or API endpoint at `/api/patients`)
> - Components: `SummaryCards`, `PatientTable`, `TimeDistributionChart`, `PatientDetail`
> - State management: React context or Zustand (keep it simple)
> - Add loading states and empty states
>
> ### API Endpoint (optional, for live data)
> If building with an API:
> ```
> GET /api/priority-patients
> Response: { patients: [...], summary: { totalAnalyzed, peakTime, avgAppointments } }
> ```
>
> ### Bonus Features
> - Export table as CSV
> - Print-friendly view
> - Date range selector to filter the analysis period
> - Refresh button to re-run the Python script and reload data

---

## Quick Start Command (if using Vite)

```bash
npm create vite@latest priority-patients-dashboard -- --template react-ts
cd priority-patients-dashboard
npm install tailwindcss @tailwindcss/vite recharts
npm run dev
```

---

## Alternative: Simple HTML Version Prompt

> Build a **single-page HTML dashboard** (no framework) using:
> - Vanilla JavaScript
> - Tailwind CSS via CDN
> - Chart.js via CDN
>
> Load data from `frequent_patients.json` using fetch().
> Display a table of the top 20 patients with their name, appointment count, and most popular booking time.
> Add a bar chart showing the time slot distribution.
> Make it responsive and print-friendly.
