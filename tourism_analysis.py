from __future__ import annotations

import re
import unicodedata
from pathlib import Path

import numpy as np
import pandas as pd
from pyproj import CRS, Transformer
from scipy.spatial import cKDTree
from sklearn.cluster import DBSCAN, KMeans
from sklearn.metrics import silhouette_score
from threadpoolctl import threadpool_limits


DISTRICTS = ("福田", "罗湖", "南山", "盐田", "宝安", "龙岗", "龙华", "坪山", "光明", "大鹏", "深汕")
GRADES = ("5A", "4A", "3A", "2A", "1A")
LOCAL_CRS = CRS.from_proj4("+proj=aeqd +lat_0=22.60 +lon_0=114.08 +datum=WGS84 +units=m +no_defs")
PROJECT = Transformer.from_crs("EPSG:4326", LOCAL_CRS, always_xy=True)
UNPROJECT = Transformer.from_crs(LOCAL_CRS, "EPSG:4326", always_xy=True)


def read_csv(directory: Path, filename: str, required: set[str]) -> pd.DataFrame:
    path = directory / filename
    table = pd.read_csv(path, encoding="utf-8-sig", dtype="string", keep_default_na=True)
    missing = required.difference(table.columns)
    if missing:
        raise ValueError(f"{filename} 缺少列：{'、'.join(sorted(missing))}")
    return table.apply(lambda series: series.str.strip().replace("", pd.NA))


def normalized_district(value: str) -> str:
    if pd.isna(value):
        return "未标明"
    return next((f"{label}区" for label in DISTRICTS[:9] if label in value),
                "大鹏新区" if "大鹏" in value else "深汕特别合作区" if "深汕" in value else value)


def canonical_name(value: str) -> str:
    return re.sub(r"[\s·\-_（）()《》【】\[\]“”\"']", "", unicodedata.normalize("NFKC", value).lower())


def grade_label(value: str) -> str:
    if pd.isna(value):
        return "未标明"
    match = re.search(r"([1-5])\s*A", unicodedata.normalize("NFKC", value).upper())
    if match:
        return f"{match.group(1)}A"
    letters = re.search(r"A{1,5}", value.upper())
    return f"{len(letters.group())}A" if letters else "未标明"


def clean_parks(parks: pd.DataFrame) -> pd.DataFrame:
    parks = parks.dropna(subset=["name", "year"]).copy()
    parks["district"] = parks["district"].map(normalized_district)
    parks["year"] = pd.to_numeric(parks["year"], errors="coerce").astype("Int64")
    parks["park_type"] = parks["park_type"].fillna("未标明")
    if "area_ha" in parks:
        area = pd.to_numeric(parks["area_ha"], errors="coerce")
        parks["area_ha"] = area.where(area.gt(0))
    else:
        parks["area_ha"] = np.nan

    # The same name can identify different parks, even inside one district.
    columns = ["year", "district", "name", "address"] if "address" in parks else ["year", "district", "name"]
    return parks.dropna(subset=["year"]).drop_duplicates(columns).reset_index(drop=True)


def clean_coordinates(table: pd.DataFrame, allow_missing: bool) -> pd.DataFrame:
    table = table.copy()
    for column in ("latitude", "longitude"):
        table[column] = pd.to_numeric(table[column], errors="coerce")
    # Includes the detached Shenshan Cooperation Zone east of Shenzhen's main territory.
    valid = table["longitude"].between(113.5, 115.2) & table["latitude"].between(22.3, 23.25)
    if allow_missing:
        table.loc[~valid, ["latitude", "longitude"]] = np.nan
        return table
    return table.loc[valid].copy()


def load_tourism(data_dir: Path) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, dict]:
    parks_raw = read_csv(data_dir, "parks.csv", {"name", "district", "park_type", "year"})
    attractions_raw = read_csv(data_dir, "attractions.csv", {"name", "district", "grade", "latitude", "longitude"})
    pois_raw = read_csv(data_dir, "pois.csv", {"name", "category", "latitude", "longitude"})

    parks = clean_parks(parks_raw)
    attractions = clean_coordinates(attractions_raw.dropna(subset=["name"]), allow_missing=True)
    attractions["district"] = attractions["district"].map(normalized_district)
    attractions["grade"] = attractions["grade"].map(grade_label)
    attractions["name_key"] = attractions["name"].map(canonical_name)
    attractions = attractions.drop_duplicates(["name_key", "district"], keep="first")

    pois = clean_coordinates(pois_raw.dropna(subset=["name", "category"]), allow_missing=False)
    pois["name_key"] = pois["name"].map(canonical_name)
    pois = pois.loc[pois["name_key"].ne("")].copy()
    # Deduplicate identical features without collapsing same-name parks in distant areas.
    coordinate_keys = pois[["latitude", "longitude"]].round(5).rename(columns={"latitude": "lat_key", "longitude": "lon_key"})
    pois = pd.concat([pois, coordinate_keys], axis=1).drop_duplicates(["name_key", "lat_key", "lon_key"])
    pois = pois.drop(columns=["lat_key", "lon_key"]).reset_index(drop=True)

    if "district" not in pois:
        pois["district"] = "未标明"
    else:
        pois["district"] = pois["district"].map(normalized_district)

    if "coordinate_source" not in attractions:
        attractions["coordinate_source"] = pd.NA
    attraction_matches = pois.loc[~pois["name_key"].duplicated(keep=False)].set_index("name_key")
    missing = attractions["latitude"].isna() | attractions["longitude"].isna()
    matched = missing & attractions["name_key"].isin(attraction_matches.index)
    for field in ("latitude", "longitude"):
        attractions.loc[matched, field] = attractions.loc[matched, "name_key"].map(attraction_matches[field])
    attractions.loc[matched, "coordinate_source"] = "OSM 唯一同名点"
    attraction_mapped = attractions["latitude"].notna() & attractions["longitude"].notna()
    attractions.loc[attraction_mapped & attractions["coordinate_source"].isna(), "coordinate_source"] = "景区数据坐标"
    has_poi_link = pd.Series(False, index=attractions.index)
    if "poi_id" in attractions and "poi_id" in pois:
        has_poi_link = attractions["poi_id"].isin(pois["poi_id"])
    reviewed_features = (~has_poi_link & ~matched & attraction_mapped &
                         attractions["coordinate_source"].str.startswith("https://www.openstreetmap.org/", na=False))

    all_points = len(pois)
    if len(parks) < 2 or len(attractions) < 2 or all_points < 10:
        raise ValueError("输入资料不足：至少需要两个公园、两个 A 级景区和十个可用地图点位")
    quality = {
        "park_rows_raw": len(parks_raw), "park_rows_clean": len(parks),
        "park_district_missing": int(parks["district"].eq("未标明").sum()),
        "park_years": {str(year): int(count) for year, count in parks.groupby("year").size().items()},
        "park_geocoded_by_year": {str(year): int(count) for year, count in parks.groupby("year")["latitude"].count().items()}
        if "latitude" in parks else {},
        "attraction_rows_raw": len(attractions_raw), "attraction_rows_clean": len(attractions),
        "attractions_geocoded": int(attraction_mapped.sum()),
        "attractions_reviewed_poi_links": int((has_poi_link & attraction_mapped).sum()),
        "attractions_reviewed_feature_points": int(reviewed_features.sum()),
        "attractions_unique_name_fallback": int(matched.sum()),
        "poi_rows_raw": len(pois_raw), "poi_rows_clean": all_points,
    }
    return parks, attractions.reset_index(drop=True), pois, quality


def metres(coordinates: pd.DataFrame) -> np.ndarray:
    east, north = PROJECT.transform(coordinates["longitude"].to_numpy(dtype=float), coordinates["latitude"].to_numpy(dtype=float))
    return np.column_stack([east, north])


def cluster_pois(pois: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame, dict]:
    pois = pois.copy()
    xy = metres(pois)
    trials = []
    fitted = []
    with threadpool_limits(limits=2):
        for k in range(2, min(9, len(xy))):
            model = KMeans(n_clusters=k, random_state=42, n_init=20)
            labels = model.fit_predict(xy)
            score = silhouette_score(xy, labels, sample_size=min(len(xy), 3500), random_state=42)
            trials.append((k, score))
            fitted.append(model)

    scores = pd.DataFrame(trials, columns=["k", "silhouette"])
    best = fitted[int(scores["silhouette"].idxmax())]
    # Sort west to east so displayed identifiers follow their positions on the map.
    center_order = np.argsort(best.cluster_centers_[:, 0])
    stable_ids = np.argsort(center_order)
    pois["cluster_kmeans"] = stable_ids[best.labels_]
    center_x, center_y = best.cluster_centers_[center_order].T
    center_lon, center_lat = UNPROJECT.transform(center_x, center_y)
    centers = pd.DataFrame({"cluster_kmeans": np.arange(best.n_clusters), "longitude": center_lon, "latitude": center_lat})

    density_range = (500, 750, 1000, 1250, 1500, 2000)
    selected_eps, min_samples = 1000, 5
    density_diagnostics = []
    for eps in density_range:
        labels = DBSCAN(eps=eps, min_samples=min_samples).fit_predict(xy)
        group_count = len(set(labels) - {-1})
        density_diagnostics.append((eps, group_count, float((labels == -1).mean())))
        if eps == selected_eps:
            # Relabel by size to make route exploration groups easier to identify.
            group_order = pd.Series(labels[labels >= 0]).value_counts().index.tolist()
            stable_groups = {label: position for position, label in enumerate(group_order)}
            pois["cluster_dbscan"] = pd.Series(labels).map(stable_groups).fillna(-1).astype(int)

    sensitivity = pd.DataFrame(density_diagnostics, columns=["radius_m", "clusters", "noise_fraction"])
    selected = sensitivity.loc[sensitivity["radius_m"].eq(selected_eps)].iloc[0]
    metrics = {
        "kmeans_k": int(best.n_clusters), "kmeans_silhouette": float(scores["silhouette"].max()),
        "kmeans_sizes": {str(key): int(value) for key, value in pois["cluster_kmeans"].value_counts().sort_index().items()},
        "dbscan_radius_m": selected_eps, "dbscan_min_samples": min_samples,
        "dbscan_clusters": int(selected["clusters"]), "dbscan_noise_fraction": float(selected["noise_fraction"]),
        "dbscan_noise_count": int(pois["cluster_dbscan"].eq(-1).sum()),
        "dbscan_sizes": {str(key): int(value) for key, value in pois["cluster_dbscan"].value_counts().sort_index().items()},
    }
    return pois, centers, scores, sensitivity, metrics


def nearest_attractions(pois: pd.DataFrame, attractions: pd.DataFrame) -> pd.DataFrame:
    output = pois.copy()
    mapped = attractions.dropna(subset=["latitude", "longitude"]).reset_index(drop=True)
    # If a POI is itself an A-grade attraction, select the nearest other anchor.
    if len(mapped) < 2:
        output["nearest_attraction"] = pd.NA
        output["nearest_attraction_km"] = np.nan
        return output

    distances, indices = cKDTree(metres(mapped)).query(metres(pois), k=2)
    source_is_anchor = output["name_key"].to_numpy() == mapped["name_key"].to_numpy()[indices[:, 0]]
    if "poi_id" in mapped and "poi_id" in output:
        source_is_anchor |= output["poi_id"].fillna("").to_numpy() == mapped["poi_id"].fillna("").to_numpy()[indices[:, 0]]
    choice = source_is_anchor.astype(int)
    rows = np.arange(len(output))
    output["nearest_attraction"] = mapped["name"].to_numpy()[indices[rows, choice]]
    output["nearest_attraction_km"] = distances[rows, choice] / 1000
    return output


def load_metro(data_dir: Path) -> pd.DataFrame:
    stations = read_csv(data_dir, "metro.csv", {"name", "latitude", "longitude"}).dropna(subset=["name"])
    stations = clean_coordinates(stations, allow_missing=False).drop_duplicates(["name", "latitude", "longitude"])
    if stations.empty:
        raise ValueError("没有可用于计算最近地铁站的点位")
    return stations.reset_index(drop=True)


def nearest_metro(pois: pd.DataFrame, stations: pd.DataFrame) -> pd.DataFrame:
    output = pois.copy()
    distance, position = cKDTree(metres(stations)).query(metres(pois), k=1)
    output["nearest_metro"] = stations["name"].to_numpy()[position]
    output["nearest_metro_km"] = distance / 1000
    return output


def enrich_map_points(pois: pd.DataFrame, attractions: pd.DataFrame) -> pd.DataFrame:
    fields = ["name_key", "grade", "district"]
    unique = attractions.loc[~attractions["name_key"].duplicated(keep=False), fields]
    points = pois.merge(unique, on="name_key", how="left", suffixes=("", "_catalog"), validate="m:1")
    if "poi_id" in points and "poi_id" in attractions:
        links = attractions.dropna(subset=["poi_id"]).drop_duplicates("poi_id", keep=False).set_index("poi_id")
        points["grade"] = points["poi_id"].map(links["grade"]).fillna(points["grade"])
        points["district_catalog"] = points["poi_id"].map(links["district"]).fillna(points["district_catalog"])
    points["district"] = points["district"].mask(points["district"].eq("未标明") & points["district_catalog"].notna(),
                                                points["district_catalog"])
    points["grade"] = points["grade"].replace("未标明", pd.NA)
    points["source"] = "OpenStreetMap"
    return points.drop(columns=["name_key", "district_catalog"])
