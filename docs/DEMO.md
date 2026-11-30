# Demo guide

Run the platform locally with minimum setup.

## Quick Start

1. Install [SUMO](https://eclipse.dev/sumo/) and set `SUMO_HOME`.
2. Follow [Quick start](../README.md#quick-start).

```bash
# Terminal 1 — backend
source .venv/bin/activate
python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000 --reload

# Terminal 2 — frontend
cd frontend && npm run dev
```

Open **http://localhost:3000** → select **Arterial** network → **Actuated** policy → **Start**. You should see the grid and metrics update in real-time.

## Troubleshooting

| Issue | Fix |
|-------|-----|
| `SUMO_HOME` not set | Export path to your SUMO install before starting the backend |
| Simulation fails to start | Run `python scripts/generate_network.py` once |
| WebSocket disconnected | Ensure backend is on port 8000; frontend defaults to `localhost:8000` |
