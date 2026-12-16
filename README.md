# SmartSeat - Examination Seating Management System

SmartSeat is an examination seating management system designed for college and university examination administration. It combines a modern web dashboard with a deterministic seating allocation engine implemented in C (compiled via GCC) and supported by a Python fallback.

Live Demo: https://smartseatingarrangement.netlify.app

---

## Key Features

- **Modern Administrative Dashboard:** Dark navy full-height sidebar, sticky top header, global search, and clean SaaS design.
- **Interactive Seating Workspace:** Graphical room visualisation with individually rendered desks, rows, columns, and color-coded states (Occupied: Green, Available: Grey, Blocked: Red, Conflict: Amber).
- **C-Powered Allocation Engine:** Implements Bipartite Graph Coloring heuristics and greedy interleaved section allocation in `backend/c_engine/seat_engine.c`.
- **Python Fallback Engine:** Pure Python fallback executing identical constraint checking and partial-allocation rules.
- **Complete vs. Valid Partial Allocations:** Differentiates between fully seated cohorts and valid partial arrangements when venue capacity is reached.
- **Full Entity Management:** Complete CRUD for Students (with CSV import/export), Examinations, and Halls (with interactive blocked-desk matrix configurator).
- **Comprehensive Reports:** Real-time hall utilisation metrics, department distribution breakdowns, and print/export audit rosters.

---

## Tech Stack

- **Frontend:** React 19, TypeScript, Vite 8, Tailwind CSS v4, Lucide React icons
- **Backend:** Python 3, Flask, SQLite3
- **C Engine:** C99, compiled with GCC `-O3`
- **Testing:** Python `unittest` suite

---

## Directory Structure

```
├── backend/
│   ├── algorithms/
│   │   ├── backtracking.py       # Backtracking solver fallback
│   │   ├── c_engine.py           # Subprocess wrapper for C binary
│   │   ├── conflict_checker.py   # Orthogonal neighbor validation
│   │   ├── engine.py             # Unified dispatcher
│   │   ├── greedy_allocation.py  # Python greedy allocator
│   │   ├── seat_graph.py         # Undirected graph representation
│   │   └── student_index.py      # Section bucket partitioning
│   ├── c_engine/
│   │   └── seat_engine.c         # High-performance C allocation engine
│   ├── routes/                   # Flask blueprints (auth, students, exams, halls, seating, reports, engine)
│   ├── tests/                    # Backend unit & integration test suite
│   ├── app.py                    # Flask API server & CORS/session setup
│   ├── config.py                 # OS-aware binary path, DB, engine, and CORS settings
│   ├── database.py               # SQLite schema, additive migrations & idempotent seeding
│   ├── models.py                 # SQLite data access models
│   ├── seed_data.py              # Canonical departments & default academic seed cohort
│   ├── validation.py             # Entity validators & server-side conflict recomputation
│   └── requirements.txt          # Python dependencies
├── src/
│   ├── components/               # Sidebar, Header, SeatGrid, Modal, Toast, EngineModal, Login, Register
│   ├── sections/                 # Overview, Students, Exams, Halls, Generate, Reports
│   ├── services/api.ts           # Central Flask REST API client (VITE_API_BASE_URL / /api proxy)
│   ├── types/                    # TypeScript interfaces
│   ├── App.tsx                   # Main dashboard shell & backend synchronization
│   └── index.css                 # Tailwind typography and print styles
├── build_c.bat                   # Windows GCC compiler batch script
├── build_c.sh                    # Linux/macOS GCC build script
├── run_app.bat                   # Windows 11 full-stack launcher
├── VIVA_GUIDE.md                 # Viva voce questions & DSA explanations
└── SMARTSEAT_HANDOVER.md         # Handover document with verification results
```

---

## Architecture & Engine Modes

- **Single Source of Truth:** The React frontend (`src/services/api.ts`) calls the Flask REST API (`/api/*`) backed by SQLite (`backend/smartseat.sqlite`). No browser `localStorage` fallback is used for core application data; failed backend requests surface explicit error banners and retry actions.
- **Database Initialization:** On startup, `init_db()` applies non-destructive `ALTER TABLE` migrations if needed, and `seed_default_data()` idempotently populates the default academic dataset only when `students`, `examinations`, and `halls` are all empty.
- **Engine Dispatcher (`backend/algorithms/engine.py`):**
  - `auto` *(default)*: Attempts compiled C engine (`seat_engine.exe` on Windows, `seat_engine` on Linux/macOS) and falls back safely to Python `GreedyAllocator` if unavailable, reporting `fallback_used` and `fallback_reason`.
  - `c_engine`: Strictly requires the compiled C binary and returns an error if the binary is missing or fails execution.
  - `python_fallback`: Executes the pure Python `GreedyAllocator` directly.
- **Static Hosting Note (Netlify):** The Netlify URL hosts only the compiled static React SPA. Full-stack operation requires running the Flask + SQLite + C engine backend (locally or on a Python host) and setting `VITE_API_BASE_URL` on the frontend build alongside `CORS_ORIGIN` on Flask.

---

## Quick Start (Windows 11)

To compile the C engine, install Python dependencies, and launch both Flask (port 5000) and Vite (port 3000) on Windows:

```cmd
run_app.bat
```

Or step-by-step:

### 1. Compile C Seating Engine
```cmd
build_c.bat
```
*(Linux/macOS equivalent: `bash build_c.sh`)*

### 2. Install & Start Flask Backend
```cmd
python -m pip install -r backend\requirements.txt
python -m backend.app
```

### 3. Start Vite Frontend (Dev Proxy `/api` -> `http://127.0.0.1:5000`)
```cmd
npm install
npm run dev
```
Open [http://localhost:3000](http://localhost:3000) in your browser.

### 4. Run Backend Tests & Frontend Build
```cmd
python -m unittest discover -s backend/tests -v
npx tsc --noEmit
npm run build
```
