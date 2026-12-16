# SmartSeat - Project Handover Document

## 1. Executive Summary

SmartSeat has been redesigned from a generic interface into a SaaS-grade Examination Seating Management System. The application includes full C allocation engine integration, a Python fallback engine, SQLite persistence, and an interactive graphical examination hall workspace.

---

## 2. Key Changes & Enhancements

### Frontend (React + TypeScript + Vite + Tailwind CSS)
1. **Design System & Application Shell:**
   - **Dark Navy Sidebar:** Spanning full viewport height with brand graduation cap icon, section links (Overview, Students, Examinations, Halls, Generate Seating, Reports), active blue pill indicator, live engine status pill, and bottom administrator profile with avatar.
   - **Top Header:** Clean horizontal header with global search bar, notification center with drop-down panel, administrator profile menu, and live engine diagnostics trigger.
   - **No Orphan Seating Charts Item:** Unified graphical examination room layout inside the Generate Seating workspace.
2. **Overview Section:**
   - Welcome hero with high-angle university examination hall perspective visual asset.
   - 6 live KPI cards calculated from real database records (Students, Exams, Halls, Allocated Seats, Conflicts, Saved Arrangements).
   - Upcoming examinations schedule with real countdown dates.
   - Hall directory tab strip with capacity and saved arrangement preview.
3. **Students Section:**
   - Directory with live search by name or registration number.
   - Department and section filters.
   - Full CRUD modal dialogs with validation against duplicate registration numbers.
   - CSV batch import and CSV export.
4. **Examinations Section:**
   - Session timetable management with course codes, date, start/end times, and cohort targets.
   - Validation ensuring end time follows start time.
   - Direct launch link to Generate Seating for any exam.
5. **Examination Halls Section:**
   - Dedicated hall directory showing physical seats, blocked seats, available seats, allocated seats, and occupancy percentage.
   - Add/Edit hall dimension controls.
   - Interactive Blocked-Seat matrix configurator modal (click desks to mark aisles or broken chairs).
   - *Adheres to strict requirement:* No duplicate large graphical seating chart in Halls; focused purely on venue management.
6. **Generate Seating Workspace (Centerpiece):**
   - **Left:** Examination selector, Hall selector, C Engine vs Python Fallback switcher, constraint checklist, and capacity pre-flight check.
   - **Center:** Large graphical examination room with interactive desks, row/column indicators, blackboard podium header, and distinct states (Occupied: Green, Available: Neutral Grey, Blocked: Red, Conflict: Amber).
   - **Right:** Seat state legend, Selected desk detail inspector, and real-time Allocation metrics.
   - Unassigned examinees modal for valid partial allocations.
   - Export CSV and Print Seating Plan actions.
7. **Reports Section:**
   - Audit dashboard with Hall utilisation progress bars, department cohort allocation charts, and full audit table.

### Backend & DSA Engine (C + Python Flask + SQLite)
1. **Integrated REST API Client (`src/services/api.ts`) & Vite Proxy (`vite.config.ts`):**
   - Frontend operations for authentication, students CRUD + CSV import/export, examinations CRUD, halls CRUD, seating generation, manual move/swap, saving/deleting arrangements, engine status/preference, and summary reports communicate directly with Flask `/api/*` endpoints via Vite proxy or `VITE_API_BASE_URL`.
   - Core browser `localStorage` fallback was removed; backend unavailability renders explicit error states and retry controls.
2. **C Engine (`backend/c_engine/seat_engine.c` + `backend/algorithms/c_engine.py`):**
   - High-performance C99 allocation engine using tab-delimited stdin parsing (`MAX_STUDENTS=4096`, `STR_LEN=128`), orthogonal neighbor adjacency validation, greedy multi-queue section interleaving, and JSON-escaped stdout (`"student_name"`, `"conflict_reason"`).
   - Compiled Linux binary (`backend/c_engine/seat_engine`) verified alongside existing Windows binary (`backend/c_engine/seat_engine.exe`).
3. **Engine Dispatcher (`backend/algorithms/engine.py`):**
   - Supports `auto`, `c_engine` (strict execution; surfaces error if missing/failing), and `python_fallback` (`GreedyAllocator`), reporting `requested_engine`, `effective_engine`, `fallback_used`, and `fallback_reason`.
4. **SQLite Schema, Migrations & Validation (`backend/database.py`, `models.py`, `validation.py`):**
   - Non-destructive `ALTER TABLE` column migrations plus idempotent initial seeding (`188` students, `8` examinations, `6` halls, `1` initial saved arrangement) only when tables are empty.
   - Server-side allocation validation and orthogonal conflict recomputation (`validate_and_recompute_allocations`) on generate, save, and move/swap.
5. **Automated Test Suite (`backend/tests/`):**
   - Covers `SeatGraph`, `ConflictChecker`, validators, `GreedyAllocator`, compiled C binary execution (188 students, long names, special chars), engine dispatcher modes (`auto` / `c_engine` strict / `python_fallback`), additive SQLite migrations, idempotent seeding, CRUD models, and Flask route tests (`test_api.py`).

---

## 3. Verification Results

| Component | Status | Verification Detail |
|---|---|---|
| C Engine Compilation (`build_c.sh`) | PASSED | Compiled `backend/c_engine/seat_engine` via GCC (`-O3 -std=c99 -Wall -Wextra`) with 0 warnings. |
| Frontend Typecheck (`tsc --noEmit`) | PASSED | Verified TypeScript strict compilation with 0 errors. |
| Frontend Production Build (`npm run build`) | PASSED | Vite 8 + React 19 + Tailwind v4 compiled cleanly with 0 errors. |
| Non-Flask Python & C Engine Tests | PASSED | `24` tests in `backend/tests/` passed (`SeatGraph`, validators, allocation, compiled C binary, dispatcher modes, SQLite migrations & models on temp DBs). |
| Flask HTTP Endpoint Tests (`test_api.py`) | SKIPPED IN CONTAINER | Flask is not installed in the Linux build container (`skipped=4` -> run on Windows after `pip install -r backend/requirements.txt`). |
| Live Browser-to-Flask E2E | UNVERIFIED IN CONTAINER | Requires running both Flask and Vite dev servers locally on Windows (`run_app.bat`). |

---

## 4. How to Run on Windows 11

### Prerequisites
- Node.js (v18+) and npm
- Python 3.10+ with `pip`
- (Optional for recompiling C binary) GCC via MSYS2 or MinGW-w64

### Launch Instructions
1. Open the project root folder in PowerShell or Command Prompt.
2. Execute:
   ```cmd
   run_app.bat
   ```
   This compiles `seat_engine.exe` (if GCC is installed), installs `backend\requirements.txt`, launches Flask on port `5000`, and starts Vite on port `3000` (proxying `/api` to `http://127.0.0.1:5000`).
3. Verify the full Flask + HTTP test suite on Windows:
   ```cmd
   python -m unittest discover -s backend/tests -v
   ```
4. Open `http://localhost:3000` in your browser. *(Note: Static Netlify deployment hosts only the built React frontend unless `VITE_API_BASE_URL` points to a hosted Flask backend with matching `CORS_ORIGIN`.)*
