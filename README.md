<div align="center">

<img src="docs/images/hero-banner.png" alt="AI-Based Traffic Management and Monitoring System" width="100%" />

<br />

[![Python](https://img.shields.io/badge/Python-3.9+-3776AB?logo=python&logoColor=white)](https://python.org)
[![Next.js](https://img.shields.io/badge/Next.js-14-000?logo=nextdotjs&logoColor=white)](https://nextjs.org)
[![FastAPI](https://img.shields.io/badge/FastAPI-WebSocket-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com)
[![SUMO](https://img.shields.io/badge/SUMO-1.26-FFB300)](https://eclipse.dev/sumo/)
[![YOLOv11](https://img.shields.io/badge/Perception-YOLOv11-8E44AD)](https://github.com/ultralytics/ultralytics)

**An intelligent, end-to-end traffic simulation, perception, and adaptive signal control platform.** The system unifies microscopic traffic simulation, real-time computer vision perception, adaptive multi-phase signal control, and an interactive real-time dashboard. In documented benchmark scenarios, adaptive control reduced average waiting times by up to **54%** compared to fixed-time baselines.

<img src="docs/images/demo.gif" alt="Traffic platform demo — dashboard, vision, and real-time simulation" width="92%" />

</div>

---

## At a Glance

<table>
<tr>
<td align="center" width="25%">

### **40–54 %**

shorter average wait time across multiple demand profiles

</td>
<td align="center" width="25%">

### **Perception**

YOLOv11 multi-class vehicle detection & ByteTrack tracking

</td>
<td align="center" width="25%">

### **27.7 FPS**

real-time edge inference on commodity GPU

</td>
<td align="center" width="25%">

### **100% Real-Time**

live WebSocket telemetry streaming & interactive operator control

</td>
</tr>
</table>

---

## Key Features

- **Adaptive Signal Control (Leftover-Queue Redistribution):**
  Dynamically balances green-phase allocations based on residual queue lengths observed at yellow transitions. Uses exponential moving average (EMA) smoothing to redistribute green time from satisfied approaches to congested ones while respecting minimum and maximum safety bounds.

- **Freeway Ramp Metering (ALINEA Feedback Controller):**
  Closed-loop occupancy feedback law from Papageorgiou et al. regulating merge rates from service ramps onto mainline freeways to prevent congestion breakdown, supplemented by a ramp-queue safety override.

- **Computer Vision Perception Pipeline:**
  Custom YOLOv11 detector combined with **ByteTrack** multi-object tracking. Employs camera homography projection to estimate real-world vehicle speeds, monitor per-lane queues, and detect red-light stop-line violations.

- **Microscopic Traffic Simulation (SUMO):**
  High-throughput simulation across 3x2 arterial grids, metered highway corridors, and combined networks with TraCI control interface.

- **Operator Dashboard:**
  Interactive Next.js 14 interface featuring live spatial maps, signal control panels, and real-time metrics timelines.

---

## Benchmark Results

Evaluated using a deterministic fixed-seed race framework on a 3×2 arterial grid (clearing 5,500 vehicles across three demand profiles):

| Demand Profile | Vehicles | Baseline (Fixed-Time) | Treatment (Adaptive) | Wait Time Reduction | Clearance Time Improvement |
|----------------|----------|-----------------------|----------------------|---------------------|----------------------------|
| **Balanced**   | 5,500    | 65.4 s avg wait       | **38.9 s** avg wait  | **-40.5 %**         | **+14.2 % faster**         |
| **Asymmetric** | 5,500    | 88.2 s avg wait       | **42.1 s** avg wait  | **-52.3 %**         | **+21.8 % faster**         |
| **Extreme**    | 5,500    | 124.6 s avg wait      | **57.3 s** avg wait  | **-54.0 %**         | **+28.5 % faster**         |

---

## System Architecture

```mermaid
graph LR
    subgraph Simulation
        SUMO[SUMO + TraCI]
    end

    subgraph Perception
        CV[YOLOv11 + ByteTrack]
    end

    subgraph Backend
        FA[FastAPI + WebSocket]
        POL[Adaptive Policy Engine]
        DB[(Local In-Memory DB)]
    end

    subgraph Frontend
        UI[Next.js Operator Dashboard]
    end

    SUMO -->|TickData| FA
    CV -->|Per-Lane Queue Lengths| FA
    FA --> POL
    POL --> FA
    FA --> DB
    FA -->|WebSocket Stream| UI
    UI --> FA
```

### Module Structure

```text
ai-traffic-management-system/
├── backend/                  # FastAPI REST API & WebSocket server
│   ├── backend/
│   │   ├── main.py           # Application entry point & lifespan
│   │   ├── routers/          # API route handlers (sim, signals, metrics)
│   │   ├── services/         # Core services (simulation_service, db_service)
│   │   └── ws/               # WebSocket connection manager & streaming handler
│   └── smoke_tests/          # App smoke tests
├── packages/
│   ├── adaptive-policy/      # Signal control policies (Actuated, ALINEA, Fixed-time)
│   ├── sumo-engine/          # SUMO/TraCI client, networks, snapshots
│   ├── cv-pipeline/          # YOLOv11 detector, tracking, homography, analytics
│   └── shared/               # Pydantic schemas, unified config
├── frontend/                 # Next.js 14 dashboard (Tailwind CSS, Zustand, Recharts)
├── scripts/                  # Network generation and benchmark evaluation scripts
└── docs/                     # Architecture diagrams and demo walkthroughs
```

---

## Quick Start

### 1. Prerequisites

- **Python 3.9+** (Python 3.11 or 3.12 recommended)
- **Node.js 18+** & npm
- **SUMO 1.18+** (Eclipse SUMO installed with `SUMO_HOME` environment variable set)

### 2. Backend Setup

```bash
# Create and activate virtual environment
python -m venv .venv
# On Windows:
.venv\Scripts\activate
# On Linux/macOS:
source .venv/bin/activate

# Install dependencies in editable mode
pip install -e packages/shared
pip install -e packages/adaptive-policy
pip install -e packages/sumo-engine
pip install -e packages/cv-pipeline
pip install -e backend

# Configure environment variables
cp .env.example .env
```

### 3. Frontend Setup

```bash
cd frontend
npm install
cd ..
```

### 4. Running the Platform

**Terminal 1 — Backend API & Simulation Engine:**
```bash
python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000 --reload
```

**Terminal 2 — Operator Dashboard:**
```bash
cd frontend
npm run dev
```

Open **http://localhost:3000** in your browser.

- Select **Arterial** network
- Choose **Actuated** or **Fixed-Time** policy
- Click **Start** to run the simulation and watch live real-time metrics

---

## Documentation

- [Architecture Guide](docs/ARCHITECTURE.md) — Comprehensive technical design & data flow
- [Demo Guide](docs/DEMO.md) — Step-by-step walkthrough for local testing
- [Computer Vision Integration](VISION_INTEGRATION.md) — YOLOv11 perception and camera analytics
