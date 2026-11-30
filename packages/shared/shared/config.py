"""Environment-based configuration loader."""

from __future__ import annotations

import os
from functools import lru_cache

from dotenv import load_dotenv

load_dotenv()


class Settings:
    """Application settings loaded from environment variables."""

    # SUMO
    sumo_home: str = os.getenv("SUMO_HOME", "")
    sumo_binary: str = os.getenv("SUMO_BINARY", "sumo-gui")

    # Backend
    backend_host: str = os.getenv("BACKEND_HOST", "0.0.0.0")
    backend_port: int = int(os.getenv("BACKEND_PORT", "8000"))

    # Simulation
    sim_tick_rate: int = int(os.getenv("SIM_TICK_RATE", "10"))
    cv_frame_interval: int = int(os.getenv("CV_FRAME_INTERVAL", "10"))


@lru_cache
def get_settings() -> Settings:
    return Settings()
