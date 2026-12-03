"""Відстані дорогами (авто) через OSRM Table API."""
import time

import numpy as np
import requests
import streamlit as st

from .config import OSRM_URL

BATCH = 99  # публічний OSRM: до 100 координат у table-запиті (включно з пунктом призначення)


class RoutingError(RuntimeError):
    """Сервіс маршрутизації недоступний або повернув помилку."""


def _table(dest: tuple[float, float], batch: list[tuple[float, float]]) -> list[float | None]:
    """Відстані (м) від кожної точки batch до dest. OSRM приймає lon,lat."""
    coords = ";".join(f"{lon:.6f},{lat:.6f}" for lat, lon in (dest, *batch))
    url = f"{OSRM_URL}/table/v1/driving/{coords}"
    params = {"destinations": "0", "annotations": "distance"}
    last = "невідома помилка"
    for attempt in range(3):
        try:
            r = requests.get(url, params=params, timeout=30)
            if r.status_code in (429, 500, 502, 503, 504):
                last = f"HTTP {r.status_code}"
                time.sleep(1.5 * (attempt + 1))
                continue
            r.raise_for_status()
            data = r.json()
            break
        except requests.RequestException as e:
            last = str(e)
            time.sleep(1.5 * (attempt + 1))
    else:
        raise RoutingError(last)
    if data.get("code") != "Ok":
        raise RoutingError(data.get("message") or data.get("code"))
    return [row[0] for row in data["distances"][1:]]  # рядок 0 — сам пункт призначення


@st.cache_data(ttl=86400, show_spinner=False)
def road_distances_km(coords: tuple[tuple[float, float], ...], dest: tuple[float, float]) -> np.ndarray:
    """Відстань дорогами (км) від кожної точки (lat, lon) до dest. NaN — маршруту немає.

    Точки округлюються до 3 знаків (~100 м) і дедуплікуються — менше запитів.
    Напрям: від ділянки до пункту призначення (вивіз врожаю).
    """
    arr = np.round(np.asarray(coords, dtype=float), 3)
    uniq, inv = np.unique(arr, axis=0, return_inverse=True)
    out = np.empty(len(uniq))
    for s in range(0, len(uniq), BATCH):
        batch = [(float(a), float(b)) for a, b in uniq[s:s + BATCH]]
        out[s:s + len(batch)] = np.array(_table(dest, batch), dtype=float) / 1000
        time.sleep(0.2)  # не навантажуємо публічний сервер
    return out[inv.ravel()]