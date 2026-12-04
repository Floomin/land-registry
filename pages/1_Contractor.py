"""Сторінка: показники по контрагенту (масивність, відстані дорогами до Бази та Цукрового заводу)."""
import re

import numpy as np
import pandas as pd
import streamlit as st

from land_registry.config import B_NONE, BASE_PRESETS, BUCKETS, PAGE_ICON, SUGAR_PRESETS
from land_registry.domain import (
    build_contractor_geo,
    distance_stats,
    filter_by_period,
    massif_stats,
)
from land_registry.exports import XLSX_MIME, make_slug, to_excel
from land_registry.geo import haversine_km
from land_registry.repository import (
    load_contractor_geoms,
    load_contractor_names,
    load_contractor_parcels,
)
from land_registry.routing import RoutingError, road_distances_km

PERIODS = [b for b in BUCKETS if b != B_NONE]  # впорядковані періоди для слайдера
POINTS = {"base": "База", "sugar": "Цукровий завод"}
PRESETS = {"base": BASE_PRESETS, "sugar": SUGAR_PRESETS}

st.set_page_config(page_title="Показники контрагента", layout="wide", page_icon=PAGE_ICON)
st.title("Показники по контрагенту")

# Клік по карті → поля координат. Робимо ДО створення віджетів (інакше Streamlit не дозволить).


try:
    names = load_contractor_names()
except Exception as e:  # noqa: BLE001
    st.error(f"Помилка підключення до БД: {e}")
    st.stop()


def _get_point(key: str) -> tuple[float, float] | None:
    lat, lon = st.session_state.get(f"{key}_lat"), st.session_state.get(f"{key}_lon")
    return (float(lat), float(lon)) if lat is not None and lon is not None else None


def _apply_preset(key: str) -> None:
    """Callback списку: підставляє координати у поля вводу."""
    choice = st.session_state.get(f"{key}_preset")
    if choice is not None:
        lat, lon = PRESETS[key][choice]
        st.session_state[f"{key}_lat"] = lat
        st.session_state[f"{key}_lon"] = lon


def _point_inputs(key: str) -> None:
    st.subheader(POINTS[key])
    st.selectbox("Готові варіанти", list(PRESETS[key]), index=None,
                 placeholder="Оберіть зі списку або введіть координати нижче",
                 key=f"{key}_preset", on_change=_apply_preset, args=(key,))
    st.number_input("Широта (lat)", value=None, min_value=-90.0, max_value=90.0,
                    step=0.0001, format="%.6f", key=f"{key}_lat")
    st.number_input("Довгота (lon)", value=None, min_value=-180.0, max_value=180.0,
                    step=0.0001, format="%.6f", key=f"{key}_lon")


def _distances(parcels: pd.DataFrame, pt: tuple[float, float]) -> tuple[np.ndarray, str]:
    coords = tuple(map(tuple, parcels[["Lat", "Lon"]].to_numpy().tolist()))
    try:
        return road_distances_km(coords, pt), "дорогами (авто, OSRM)"
    except RoutingError as e:
        st.warning(f"Маршрутизація недоступна ({e}). Показано відстань по прямій.")
        d = haversine_km(parcels["Lat"].to_numpy(), parcels["Lon"].to_numpy(), pt[0], pt[1])
        return d, "по прямій (резерв)"


def _build_xlsx(res: dict) -> bytes:
    ms = res["massif"]
    rows = [
        ("Контрагент", res["name"]), ("Період", res["period"]),
        ("Масивів", ms["count"]), ("Масив мін, га", round(ms["min"], 2)),
        ("Масив макс, га", round(ms["max"], 2)),
        ("Масив середня (проста), га", round(ms["mean"], 2)),
        ("Масив середня (зважена за площею), га", round(ms["weighted"], 2)),
        ("Ділянок з геометрією", len(res["parcels"])),
        ("Без геометрії, діл.", res["no_geom_count"]),
        ("Без геометрії, га", round(res["no_geom_area"], 2)),
    ]
    for item in res["dist"].values():
        s = item["stats"]
        rows.append((f"{item['label']}: метод", item["method"]))
        if s:
            rows += [(f"{item['label']}: середня, км", round(s["mean"], 2)),
                     (f"{item['label']}: середня зважена, км", round(s["weighted"], 2)),
                     (f"{item['label']}: мін, км", round(s["min"], 2)),
                     (f"{item['label']}: макс, км", round(s["max"], 2))]
    summary = pd.DataFrame(rows, columns=["Показник", "Значення"])

    dist_cols = [c for c in res["parcels"].columns if c.startswith("Відстань:")]
    parcels = res["parcels"][["Кадастровий номер", "Масив", "Площа, га", "Дата завершення",
                              "Категорія", "Lat", "Lon", *dist_cols]]
    parcels = parcels.sort_values(["Масив", "Кадастровий номер"])
    return to_excel({"Підсумок": summary, "Масиви": res["massifs"], "Ділянки": parcels})


def _render(res: dict) -> None:
    st.caption(f"Контрагент: {res['name']} · період: {res['period']}")

    st.subheader("Масивність")
    ms = res["massif"]
    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("Масивів", ms["count"])
    c2.metric("Мін, га", f"{ms['min']:,.2f}")
    c3.metric("Макс, га", f"{ms['max']:,.2f}")
    c4.metric("Середня (проста), га", f"{ms['mean']:,.2f}")
    c5.metric("Середня (зважена), га", f"{ms['weighted']:,.2f}")
    st.caption("Зважена середня = Σ(площа масиву²) / Σ(площа масиву): "
               "показує площу масиву, у якому «в середньому» лежить гектар землі.")
    if res["no_geom_count"]:
        st.caption(f"Без геометрії в PARCEL_ (не враховано): {res['no_geom_count']} діл., "
                   f"{res['no_geom_area']:,.2f} га.")
    with st.expander(f"Таблиця масивів ({ms['count']})", expanded=False):
        st.dataframe(res["massifs"].style.format({"Площа, га": "{:,.2f}"}),
                     width="stretch", hide_index=True)

    st.subheader("Відстані")
    if not res["dist"]:
        st.caption("Координати не введено — відстані не розраховувалися.")
    for item in res["dist"].values():
        st.markdown(f"**До: {item['label']}** · {item['method']}")
        s = item["stats"]
        if not s:
            st.warning("Не вдалося побудувати жодного маршруту.")
            continue
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Середня, км", f"{s['mean']:.2f}")
        c2.metric("Середня зважена за площею, км", f"{s['weighted']:.2f}")
        c3.metric("Мін, км", f"{s['min']:.2f}")
        c4.metric("Макс, км", f"{s['max']:.2f}")
        if s["unreachable"]:
            st.caption(f"Ділянок без маршруту (не враховано): {s['unreachable']}.")

    slug = re.sub(r'[\\/*?:"<>|]', "", make_slug(res["name"]))[:60]
    st.download_button("⬇️ Експорт (підсумок, масиви, ділянки)", res["xlsx"],
                       file_name=f"masyvy_{slug}.xlsx", mime=XLSX_MIME)


# ---------- Інтерфейс ----------
name = st.selectbox("Контрагент (почніть вводити назву)", names, index=None,
                    placeholder="Оберіть контрагента")

lo, hi = st.select_slider("Період завершення оренди (діапазон)", options=PERIODS,
                          value=(PERIODS[0], PERIODS[-1]))
with_none = st.checkbox("Включати ділянки без дати завершення", value=True)

st.markdown("**Точки** — оберіть зі списку або введіть координати вручну.")
col_base, col_sugar = st.columns(2)
with col_base:
    _point_inputs("base")
with col_sugar:
    _point_inputs("sugar")

if st.button("Розрахувати", type="primary", disabled=name is None):
    st.session_state.pop("contractor_result", None)
    i0, i1 = PERIODS.index(lo), PERIODS.index(hi)
    chosen = PERIODS[i0:i1 + 1] + ([B_NONE] if with_none else [])
    period_label = f"{lo} — {hi}" + (", без дати" if with_none else "")

    with st.spinner("Розраховую масиви..."):
        raw = filter_by_period(load_contractor_parcels(name), chosen)
        if raw.empty:
            st.warning("Немає ділянок контрагента в обраному періоді.")
            st.stop()
        geo = build_contractor_geo(raw, load_contractor_geoms(name))
    if geo.parcels.empty:
        st.warning("Геометрію ділянок контрагента не знайдено в PARCEL_.")
        st.stop()

    parcels = geo.parcels.copy()
    dist: dict[str, dict] = {}
    for key, label in POINTS.items():
        pt = _get_point(key)
        has_any = st.session_state.get(f"{key}_lat") is not None or \
            st.session_state.get(f"{key}_lon") is not None
        if pt is None:
            if has_any:
                st.warning(f"{label}: введіть і широту, і довготу.")
            continue
        with st.spinner(f"Рахую відстані до: {label}..."):
            d, method = _distances(parcels, pt)
        parcels[f"Відстань: {label}, км"] = d
        dist[key] = {"label": label, "method": method,
                     "stats": distance_stats(parcels["Площа, га"], d)}

    res = {
        "name": name, "period": period_label, "parcels": parcels, "massifs": geo.massifs,
        "massif": massif_stats(geo.massifs), "no_geom_count": geo.no_geom_count,
        "no_geom_area": geo.no_geom_area, "dist": dist,
    }
    res["xlsx"] = _build_xlsx(res)
    st.session_state["contractor_result"] = res

if "contractor_result" in st.session_state:
    _render(st.session_state["contractor_result"])