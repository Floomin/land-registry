"""Константи та налаштування застосунку."""
import os
from datetime import date
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

ROOT = Path(__file__).resolve().parent.parent
PAGE_ICON = str(ROOT / "UPI.png") if (ROOT / "UPI.png").exists() else "🌾"

TABLE = os.getenv("DB_TABLE", "[dbo].[LandRegistryData]")

# ---------- Періоди завершення оренди ----------
FIRST_YEAR = 2026  # "до 31.12.26", далі по одному року
YEARS = list(range(FIRST_YEAR + 1, FIRST_YEAR + 5))  # 2027..2030
B_ENDED = "Закінчились"
B_FIRST = f"До 31.12.{FIRST_YEAR}"
B_AFTER = f"Після {YEARS[-1]}"
B_NONE = "Без дати"
BUCKETS = [B_ENDED, B_FIRST, *map(str, YEARS), B_AFTER, B_NONE]
SUMMARY_BUCKETS = [B_ENDED, B_FIRST, *map(str, YEARS)]  # без "Після 2030" і "Без дати"

ALL = "— Всі —"
SUGGEST_N = 10


def today():
    """Поточна дата (обчислюється при кожному виклику, а не при імпорті)."""
    import pandas as pd

    return pd.Timestamp(date.today())


# ---------- Excel-стилі зведеної таблиці ----------
LEVEL_STYLES = {
    0: {"fill": "1F4E78", "font_color": "FFFFFF", "bold": True, "size": 12},
    1: {"fill": "2E75B6", "font_color": "FFFFFF", "bold": True, "size": 11},
    2: {"fill": "9DC3E6", "font_color": "000000", "bold": True, "size": 11},
    3: {"fill": "DDEBF7", "font_color": "000000", "bold": True, "size": 10},
    4: {"fill": None, "font_color": "000000", "bold": False, "size": 10},
}

# ---------- Карта ----------
CATEGORY_COLORS = {
    B_ENDED: "#e41a1c",
    B_FIRST: "#ff7f00",
    "2027": "#ffe600",
    "2028": "#4daf4a",
    "2029": "#377eb8",
    "2030": "#984ea3",
    B_AFTER: "#f781bf",
    B_NONE: "#999999",
}
FIELD_COLOR = "#8e24aa"  # фіолетовий контур полів
GOOGLE_SAT_URL = "https://mt1.google.com/vt/lyrs=y&hl=uk&gl=ua&x={x}&y={y}&z={z}"
FIELD_TABLES = {
    "Зоря Поділля ТОВ ПК": ("[dbo].[FIELD_84]", "Name"),
    "Поділля ПК ПрАТ": ("[dbo].[FIELD_PKP]", "field_name_old"),
}

PARCEL_COLS = [
    "Кадастровий номер", "Площа, га", "Власник за ДЗК",
    "Сільська рада", "Дата завершення", "Категорія",
]

# ---------- Масивність / відстані ----------
TOUCH_TOL_DEG = 2e-6    # допуск «дотику» меж, градуси (~0.2 м)
MIN_SHARED_DEG = 1e-5   # мінімальна довжина спільної межі, градуси (~1 м)
EARTH_R_KM = 6371.0088

# ---------- Маршрутизація (відстані дорогами) ----------
# Публічний демо-сервер OSRM — лише для невеликих обсягів. Для постійної роботи
# підніміть власний OSRM (extract України) і вкажіть його в .env.
OSRM_URL = os.getenv("OSRM_URL", "https://router.project-osrm.org").rstrip("/")

# ---------- Готові точки (lat, lon) для сторінки контрагента ----------
BASE_PRESETS = {
    "с. Крикливець (Бригада філія Заболотне)": (48.312194, 28.982333),
    "с. Джугастра (Бригада філія Городківка)": (48.323917, 28.636028),
    "с. Довжок (Бригада філія Довжок)": (48.217361, 28.544333),
    "с. Клембівка (Бригада філія Клембівка)": (48.393194, 28.420278),
    "м. Гайсин (Бригада філія Кунянська)": (48.819583, 29.400306),
    "с. Кіблич (Бригада філія Маломочульска)": (48.727333, 29.560556),
    "с. Вища Кропивна (Бригада філія Немирівська)": (48.904167, 29.142222),
    "с. Новофастів (Бригада філія Погребищенська)": (49.581667, 29.438139),
}
SUGAR_PRESETS = {
    "м. Гайсин": (48.791222, 29.382250),
    "с. Городківка": (48.368972, 28.711250),
}