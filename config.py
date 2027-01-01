"""Local configuration. Environment variables override .env values."""
import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / ".env")
NVIDIA_API_KEY = os.getenv("NVIDIA_API_KEY", "").strip()
NVIDIA_MODEL = os.getenv("NVIDIA_MODEL", "nvidia/nemotron-3-nano-omni-30b-a3b-reasoning")
NVIDIA_BASE_URL = "https://integrate.api.nvidia.com/v1"
DEFAULT_CURRENCY = os.getenv("DEFAULT_CURRENCY", "INR").upper()
DB_PATH = Path(os.getenv("EXPENSE_DB_PATH", str(ROOT / "expenses.db")))
