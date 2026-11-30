# Architecture Overview

High-level architecture and data flow of the AI Traffic Management & Monitoring System.

## Data Flow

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

## Package Responsibilities

| Package | Role |
|---------|------|
| `sumo-engine` | TraCI client, network topology, snapshot extraction |
| `adaptive-policy` | Leftover-queue actuated control, fixed-time baseline, ALINEA ramp-metering |
| `cv-pipeline` | YOLOv11 detector, ByteTrack multi-object tracking, speed estimation, queue counts, red-light violations |
| `shared` | Pydantic data models, unified configuration, constants |
| `backend` | FastAPI REST & WebSocket streaming server, simulation life-cycle manager |
| `frontend` | Next.js operator dashboard and live map view |

## Runtime Mode

| Mode | Simulation Engine | Perception Source |
|------|-------------------|-------------------|
| **SUMO** | TraCI microscopic simulation | Ground truth telemetry + optional YOLOv11 vision perception pipeline |

## API Surface

- **REST API:** `http://localhost:8000/api` — simulation controls (`/sim`), signals (`/signals`), metrics (`/metrics`)
- **OpenAPI Docs:** `http://localhost:8000/docs` (interactive Swagger UI)
- **WebSocket:** `ws://localhost:8000/ws/traffic` — real-time continuous `TickData` broadcast stream

## Persistence Layer

A lightweight local in-memory storage layer holds recent simulation runs and time-series metrics snapshots for real-time querying without external database dependencies or network overhead.
