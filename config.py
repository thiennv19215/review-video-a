"""Configuration loader for the AI Video Review & TikTok Policy Checker."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()


@dataclass(frozen=True)
class Settings:
    gemini_api_key: str = os.getenv("GEMINI_API_KEY", "").strip()
    gemini_model: str = os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip()
    telegram_bot_token: str = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    allowed_user_ids: set[int] = field(default_factory=set)
    data_dir: Path = Path(os.getenv("DATA_DIR", "./data")).resolve()
    max_frames_extract: int = int(os.getenv("MAX_FRAMES_EXTRACT", "8"))
    advanced_vision: bool = False
    ratio_threshold: float = 15.0

    @classmethod
    def load(cls) -> "Settings":
        load_dotenv(override=True)
        raw_ids = os.getenv("ALLOWED_TELEGRAM_USER_IDS", "").strip()
        allowed: set[int] = set()
        if raw_ids:
            for item in raw_ids.split(","):
                item = item.strip()
                if item.isdigit():
                    allowed.add(int(item))
        data_dir = Path(os.getenv("DATA_DIR", "./data")).resolve()
        data_dir.mkdir(parents=True, exist_ok=True)
        return cls(
            advanced_vision=os.getenv("ADVANCED_VISION", "0").strip() == "1",
            ratio_threshold=float(os.getenv("RATIO_THRESHOLD_PCT", "15")),
            gemini_api_key=os.getenv("GEMINI_API_KEY", "").strip(),
            gemini_model=os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip(),
            telegram_bot_token=os.getenv("TELEGRAM_BOT_TOKEN", "").strip(),
            allowed_user_ids=allowed,
            data_dir=data_dir,
            max_frames_extract=int(os.getenv("MAX_FRAMES_EXTRACT", "8")),
        )
