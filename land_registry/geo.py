"""Робота з геометрією: WKT (STAsText) -> GeoJSON через shapely."""
import json

import numpy as np
from shapely import STRtree, make_valid
from shapely import wkt as shapely_wkt
from shapely.errors import GEOSException
from shapely.geometry import mapping as shapely_mapping
from shapely.geometry.base import BaseGeometry

from .config import EARTH_R_KM, MIN_SHARED_DEG, TOUCH_TOL_DEG


def wkt_to_geojson(wkt_str: str | None) -> str | None:
    """SQL Server STAsText() -> GeoJSON string (STAsGeoJSON() недоступний на цьому сервері)."""
    if not wkt_str:
        return None
    try:
        return json.dumps(shapely_mapping(shapely_wkt.loads(wkt_str)))
    except Exception:  # noqa: BLE001
        return None


def bounds_of_geojson(geoms: list[dict]) -> list[list[float]] | None:
    lats: list[float] = []
    lons: list[float] = []

    def walk(coords):
        if not coords:
            return
        if isinstance(coords[0], (int, float)):
            lons.append(coords[0])
            lats.append(coords[1])
        else:
            for c in coords:
                walk(c)

    for g in geoms:
        walk(g.get("coordinates", []))
    if not lats:
        return None
    return [[min(lats), min(lons)], [max(lats), max(lons)]]

def wkt_to_shape(wkt_str: str | None) -> BaseGeometry | None:
    """WKT -> валідна shapely-геометрія (x = lon, y = lat)."""
    if not wkt_str:
        return None
    try:
        g = shapely_wkt.loads(wkt_str)
    except Exception:  # noqa: BLE001
        return None
    if g.is_empty:
        return None
    return g if g.is_valid else make_valid(g)


def massif_labels(shapes: dict[str, BaseGeometry]) -> dict[str, int]:
    """Масиви = компоненти зв'язності ділянок зі спільною межею (≥ MIN_SHARED_DEG).

    Довжину спільної межі оцінюємо як площа(буфер(A) ∩ B) / допуск: смужка завширшки
    TOUCH_TOL_DEG уздовж спільної межі. Дотик лише кутом дає ~0 і не об'єднує.
    """
    ids = list(shapes)
    geoms = np.asarray([shapes[i] for i in ids], dtype=object)
    parent = list(range(len(ids)))

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    tree = STRtree(geoms)
    left, right = tree.query(geoms, predicate="dwithin", distance=TOUCH_TOL_DEG)
    for i, j in zip(left.tolist(), right.tolist(), strict=True):
        if i >= j:
            continue
        ri, rj = find(i), find(j)
        if ri == rj:
            continue
        try:
            strip = geoms[i].buffer(TOUCH_TOL_DEG, quad_segs=2).intersection(geoms[j]).area
        except GEOSException:  # зламана геометрія — пропускаємо пару
            continue
        if strip / TOUCH_TOL_DEG >= MIN_SHARED_DEG:
            parent[ri] = rj
    return {ids[i]: find(i) for i in range(len(ids))}


def haversine_km(lat1, lon1, lat2, lon2):
    """Відстань по прямій, км (приймає числа та numpy-масиви)."""
    p1, p2 = np.radians(lat1), np.radians(lat2)
    dphi = p2 - p1
    dl = np.radians(lon2) - np.radians(lon1)
    a = np.sin(dphi / 2) ** 2 + np.cos(p1) * np.cos(p2) * np.sin(dl / 2) ** 2
    return 2 * EARTH_R_KM * np.arcsin(np.sqrt(a))