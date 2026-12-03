"""Бізнес-логіка: категорії дат, підготовка даних, зведені таблиці."""
from dataclasses import dataclass

import numpy as np
import pandas as pd

from .config import (
    B_AFTER,
    B_ENDED,
    B_FIRST,
    B_NONE,
    BUCKETS,
    FIRST_YEAR,
    SUMMARY_BUCKETS,
    YEARS,
    today,
)
from .geo import massif_labels, wkt_to_shape


def bucketize(d: pd.Series) -> pd.Series:
    now = today()
    out = pd.Series(B_NONE, index=d.index, dtype="object")
    ok = d.notna()
    out[ok & (d < now)] = B_ENDED
    out[ok & (d >= now) & (d <= pd.Timestamp(FIRST_YEAR, 12, 31))] = B_FIRST
    for y in YEARS:
        out[ok & (d.dt.year == y)] = str(y)
    out[ok & (d.dt.year > YEARS[-1])] = B_AFTER
    return out


def _with_common_columns(raw: pd.DataFrame) -> pd.DataFrame:
    """Контрагент (User_DRRP → User_DZK), площа, дата, категорія."""
    df = raw.copy()
    user = df["User_DRRP"].astype("string").str.strip().replace("", pd.NA)
    user = user.fillna(df["User_DZK"].astype("string").str.strip().replace("", pd.NA))
    df["Контрагент"] = user.fillna("— без користувача —")
    df["Площа, га"] = pd.to_numeric(df["Area_DZK"], errors="coerce").fillna(0)
    df["Дата завершення"] = pd.to_datetime(df["Use_End_Calc"], errors="coerce")
    df["Категорія"] = bucketize(df["Дата завершення"])
    return df


def prepare(raw: pd.DataFrame, koatuu_to_council: dict) -> pd.DataFrame:
    df = _with_common_columns(raw)
    df["Сільська рада"] = df["KOATUU"].astype(str).map(koatuu_to_council)
    df = df.rename(columns={"Cad_Num": "Кадастровий номер", "Owner_DZK": "Власник за ДЗК"})
    # одна ділянка — один раз на контрагента/категорію
    return df.drop_duplicates(["Контрагент", "Кадастровий номер", "Категорія"])


def build_area_count(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Зведення «контрагент × період»: площа та кількість ділянок."""
    area = df.pivot_table(index="Контрагент", columns="Категорія", values="Площа, га",
                          aggfunc="sum", fill_value=0).reindex(columns=BUCKETS, fill_value=0)
    cnt = df.pivot_table(index="Контрагент", columns="Категорія", values="Кадастровий номер",
                         aggfunc="nunique", fill_value=0).reindex(columns=BUCKETS, fill_value=0)
    area["Разом"] = area.sum(axis=1)
    cnt["Разом"] = df.groupby("Контрагент")["Кадастровий номер"].nunique()
    area = area.sort_values("Разом", ascending=False)
    cnt = cnt.loc[area.index]
    return area, cnt


def prepare_summary(raw: pd.DataFrame, directory: pd.DataFrame) -> pd.DataFrame:
    """Всі ділянки реєстру + ієрархія з довідника, обмежено 6 потрібними категоріями."""
    df = raw.copy()
    df["KOATUU"] = df["KOATUU"].astype(str).str.strip()
    df = _with_common_columns(df)
    df = df[df["Категорія"].isin(SUMMARY_BUCKETS)]

    dir_slim = directory[["KOATUU", "MainOrg", "Farm", "Type", "Відділення", "CouncilName"]].copy()
    dir_slim["KOATUU"] = dir_slim["KOATUU"].astype(str).str.strip()
    dir_slim["Відділення"] = dir_slim["Відділення"].fillna("Інформація відсутня")
    dir_slim["CouncilName"] = dir_slim["CouncilName"].fillna("—")

    return df.merge(dir_slim, on="KOATUU", how="inner")


def build_pivot(summary_df: pd.DataFrame) -> pd.DataFrame:
    pivot = summary_df.pivot_table(
        index=["MainOrg", "Farm", "Type", "Відділення", "CouncilName", "Контрагент"],
        columns="Категорія", values="Площа, га", aggfunc="sum", fill_value=0,
    )
    pivot = pivot.reindex(columns=SUMMARY_BUCKETS, fill_value=0)
    pivot["Разом"] = pivot[SUMMARY_BUCKETS].sum(axis=1)
    return pivot.reset_index()

@dataclass(frozen=True)
class ContractorGeo:
    parcels: pd.DataFrame   # ділянки з геометрією: Кадастровий номер, Площа, Масив, Lat, Lon
    massifs: pd.DataFrame   # Масив, Ділянок, Площа, га (за спаданням площі)
    no_geom_count: int
    no_geom_area: float


def build_contractor_geo(parcels: pd.DataFrame, geoms: pd.DataFrame) -> ContractorGeo:
    """Масиви та центроїди ділянок одного контрагента."""
    df = parcels.copy()
    df["Кадастровий номер"] = df["Cad_Num"].astype(str).str.strip()
    df = df.drop_duplicates("Кадастровий номер")
    df["Площа, га"] = pd.to_numeric(df["Area_DZK"], errors="coerce").fillna(0)

    shapes = {}
    for cad, w in zip(geoms["cadasrNumb"], geoms["WKT"], strict=True):
        g = wkt_to_shape(w)
        if g is not None:
            shapes[str(cad).strip()] = g

    has_geom = df["Кадастровий номер"].isin(shapes)
    no_geom = df[~has_geom]
    df = df[has_geom].copy()
    empty_m = pd.DataFrame(columns=["Масив", "Ділянок", "Площа, га"])
    if df.empty:
        return ContractorGeo(df, empty_m, len(no_geom), float(no_geom["Площа, га"].sum()))

    cads = df["Кадастровий номер"]
    df["Масив"] = cads.map(massif_labels({c: shapes[c] for c in cads}))
    df["Lon"] = cads.map(lambda c: shapes[c].centroid.x)
    df["Lat"] = cads.map(lambda c: shapes[c].centroid.y)

    massifs = (
        df.groupby("Масив")
        .agg(**{"Ділянок": ("Кадастровий номер", "nunique"), "Площа, га": ("Площа, га", "sum")})
        .sort_values("Площа, га", ascending=False)
        .reset_index()
    )
    renum = {old: i + 1 for i, old in enumerate(massifs["Масив"])}  # 1 = найбільший
    massifs["Масив"] = massifs["Масив"].map(renum)
    df["Масив"] = df["Масив"].map(renum)
    return ContractorGeo(df, massifs, len(no_geom), float(no_geom["Площа, га"].sum()))

def filter_by_period(parcels: pd.DataFrame, chosen: list[str]) -> pd.DataFrame:
    """Додає «Дата завершення» / «Категорія» і лишає ділянки обраних періодів."""
    df = parcels.copy()
    df["Дата завершення"] = pd.to_datetime(df["Use_End_Calc"], errors="coerce")
    df["Категорія"] = bucketize(df["Дата завершення"])
    return df[df["Категорія"].isin(chosen)]


def massif_stats(massifs: pd.DataFrame) -> dict[str, float]:
    """Мін/макс/середня (проста) та середня зважена за площею (Σs² / Σs)."""
    m = massifs["Площа, га"]
    total = float(m.sum())
    return {
        "count": len(m),
        "min": float(m.min()),
        "max": float(m.max()),
        "mean": float(m.mean()),
        "weighted": float((m**2).sum() / total) if total > 0 else 0.0,
    }

def distance_stats(areas, dist) -> dict[str, float] | None:
    """Статистика відстаней; NaN (немає маршруту) відкидаються та рахуються окремо."""
    d = np.asarray(dist, dtype=float)
    w = np.asarray(areas, dtype=float)
    ok = np.isfinite(d)
    if not ok.any():
        return None
    d, w = d[ok], w[ok]
    weighted = float(np.average(d, weights=w)) if w.sum() > 0 else float(d.mean())
    return {
        "mean": float(d.mean()), "weighted": weighted,
        "min": float(d.min()), "max": float(d.max()),
        "unreachable": int((~ok).sum()),
    }