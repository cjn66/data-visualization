from __future__ import annotations

import argparse
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import seaborn as sns
from matplotlib import font_manager
from matplotlib.collections import LineCollection
from matplotlib.ticker import MaxNLocator, PercentFormatter

from tourism_analysis import GRADES, cluster_pois, enrich_map_points, load_metro, load_tourism, nearest_attractions, nearest_metro


ROOT = Path(__file__).resolve().parent
INK = "#183639"
TEAL = "#267868"
ORANGE = "#C2693B"
BLUE = "#3C7398"
PALE = "#8CA8A6"
CAT_CN = {"attraction": "旅游景点", "park": "公园", "museum": "博物馆", "viewpoint": "观景点",
          "gallery": "美术馆", "theme_park": "主题公园", "zoo": "动物园", "aquarium": "水族馆",
          "artwork": "艺术装置", "beach": "海滩", "historic": "历史地点", "garden": "花园"}


def style() -> None:
    sns.set_theme(style="whitegrid", palette="colorblind")
    fonts = {item.name for item in font_manager.fontManager.ttflist}
    family = next((name for name in ("Microsoft YaHei", "Noto Sans SC", "SimHei", "Noto Sans CJK SC", "PingFang SC")
                   if name in fonts), "DejaVu Sans")
    plt.rcParams.update({"font.family": family, "axes.unicode_minus": False, "axes.spines.top": False,
                         "axes.spines.right": False, "grid.color": "#E4EBE8", "axes.edgecolor": "#CDD9D5",
                         "figure.facecolor": "white", "axes.facecolor": "white", "axes.titleweight": "bold",
                         "axes.titlesize": 14, "axes.labelsize": 10, "xtick.labelsize": 9, "ytick.labelsize": 9,
                         "text.color": INK, "axes.labelcolor": INK, "savefig.dpi": 165, "legend.fontsize": 9})


def save(figure, directory: Path, stem: str) -> str:
    path = directory / f"{stem}.png"
    figure.savefig(path)
    plt.close(figure)
    return f"figures/{path.name}"


def add(items: list, figure_dir: Path, figure, stem: str, title: str, question: str,
        method: str, finding: str, code: str) -> None:
    items.append({"id": len(items) + 1, "figure": save(figure, figure_dir, stem), "title": title,
                  "question": question, "method": method, "finding": finding, "code": code})


def paint_counts(axis, counts: pd.Series) -> None:
    values = counts.sort_values()
    bars = axis.barh(values.index, values, color=TEAL)
    axis.bar_label(bars, padding=4, fontsize=8)
    axis.margins(x=0.12)
    axis.grid(axis="y", visible=False)
    axis.set(title="最新名录的各区公园数量", xlabel="名录记录数（个）")


def paint_types(axis, table: pd.DataFrame) -> None:
    sns.heatmap(table, annot=True, fmt="d", linewidths=1.5, linecolor="white", cmap="YlGnBu",
                square=False, cbar_kws={"label": "名录记录数（个）"}, ax=axis)
    axis.set(title="各区公园类别构成", xlabel="公园类别", ylabel="")
    axis.tick_params(axis="both", length=0)
    axis.tick_params(axis="y", rotation=0)


def paint_grade(axis, ratings: pd.DataFrame) -> None:
    table = pd.crosstab(ratings["district"], ratings["grade"]).reindex(columns=GRADES, fill_value=0)
    table = table.loc[:, table.sum().gt(0)]
    table = table.loc[table.sum(axis=1).sort_values().index]
    colors = {"5A": ORANGE, "4A": TEAL, "3A": BLUE, "2A": PALE, "1A": "#737B8E"}
    table.plot.barh(stacked=True, color=[colors[column] for column in table], ax=axis, width=0.65)
    axis.set(title="各区官方 A 级景区的评级单位", xlabel="评级单位数（个）", ylabel="")
    axis.xaxis.set_major_locator(MaxNLocator(integer=True))
    axis.grid(axis="y", visible=False)
    axis.legend(loc="lower right", frameon=False, ncol=min(4, len(table.columns)))


def boundary_lines(path: Path) -> list:
    if not path.is_file():
        return []
    features = json.loads(path.read_text(encoding="utf-8-sig"))["features"]
    rings = []
    for feature in features:
        geometry = feature["geometry"]
        if geometry["type"] == "Polygon":
            rings.append(geometry["coordinates"][0])
        elif geometry["type"] == "MultiPolygon":
            rings.extend(polygon[0] for polygon in geometry["coordinates"])
    return rings


def paint_categories(axis, points: pd.DataFrame, attractions: pd.DataFrame, boundaries: list) -> None:
    category = points["category"].replace(CAT_CN)
    for index, (label, count) in enumerate(category.value_counts().items()):
        selected = points.loc[category.eq(label)]
        axis.scatter(selected["longitude"], selected["latitude"], s=12, alpha=0.65,
                     linewidths=0, label=f"{label} · {count}", color=sns.color_palette("colorblind", 12)[index % 12])
    anchors = attractions.dropna(subset=["longitude", "latitude"])
    axis.scatter(anchors["longitude"], anchors["latitude"], marker="*", s=55, facecolors="white",
                 edgecolors=INK, linewidths=0.9, label=f"A 级名录地点 · {len(anchors)}", zorder=4)
    map_axis(axis, "旅游点位类别与可定位的 A 级景区", boundaries)
    axis.legend(loc="upper left", ncol=2, frameon=True, facecolor="white", framealpha=0.91, fontsize=8)


def map_axis(axis, title, boundaries: list) -> None:
    west, south, width, height = axis.dataLim.bounds
    if np.isfinite([west, south, width, height]).all():
        horizontal_pad, vertical_pad = max(width * 0.06, 0.03), max(height * 0.09, 0.025)
        axis.set(xlim=(west - horizontal_pad, west + width + horizontal_pad),
                 ylim=(south - vertical_pad, south + height + vertical_pad))
    if boundaries:
        axis.add_collection(LineCollection(boundaries, color="#ACBFC0", linewidths=0.5, zorder=0.5, alpha=0.75), autolim=False)
    axis.set_aspect(1 / np.cos(np.deg2rad(22.60)), adjustable="box")
    axis.set(title=title, xlabel="东经（°）", ylabel="北纬（°）")
    axis.margins(0.06)
    axis.ticklabel_format(style="plain", useOffset=False)


def paint_kmeans(axis, points: pd.DataFrame, centers: pd.DataFrame, boundaries: list) -> None:
    palette = sns.color_palette("colorblind", len(centers))
    for cluster, group in points.groupby("cluster_kmeans"):
        axis.scatter(group["longitude"], group["latitude"], s=14, alpha=0.7, linewidths=0,
                     color=palette[cluster], label=f"区组 {cluster + 1} · {len(group)}")
    axis.scatter(centers["longitude"], centers["latitude"], marker="X", facecolors="white", edgecolors=INK, s=60, label="空间中心", zorder=5)
    map_axis(axis, "K-means 地理分组", boundaries)
    axis.legend(loc="upper left", frameon=False, fontsize=8, ncol=2)


def paint_dbscan(axis, points: pd.DataFrame, boundaries: list) -> None:
    noise = points.loc[points["cluster_dbscan"].eq(-1)]
    axis.scatter(noise["longitude"], noise["latitude"], s=12, color="#B4BFBC", label=f"离散点 · {len(noise)}", linewidths=0, alpha=0.7)
    secondary = points.loc[points["cluster_dbscan"].ge(3)]
    if len(secondary):
        axis.scatter(secondary["longitude"], secondary["latitude"], s=14, color=PALE, label="其他点群", linewidths=0, alpha=0.8)
    for cluster, color in enumerate((TEAL, ORANGE, BLUE)):
        group = points.loc[points["cluster_dbscan"].eq(cluster)]
        if len(group):
            axis.scatter(group["longitude"], group["latitude"], s=18, color=color, linewidths=0, alpha=0.85,
                         label=f"第 {cluster + 1} 大群 · {len(group)}")
    map_axis(axis, "DBSCAN 点位密集区及离散点", boundaries)
    axis.legend(frameon=True, framealpha=0.89, loc="lower left", fontsize=7.5, ncol=2)


def period_series(parks: pd.DataFrame) -> tuple[int, pd.DataFrame]:
    latest = int(parks["year"].max())
    yearly = parks.groupby(["district", "year"]).size().unstack(fill_value=0)
    return latest, yearly.sort_values(latest, ascending=False)


def district_growth(axis, series: pd.DataFrame, previous: int, latest: int) -> None:
    plotted = series.sort_values(latest)
    ypos = np.arange(len(plotted))
    start, end = plotted[previous], plotted[latest]
    axis.hlines(ypos, start, end, color="#A7C2BC", linewidth=2)
    axis.scatter(start, ypos, s=40, edgecolors=TEAL, facecolors="white", label=f"{previous} 年", zorder=2)
    axis.scatter(end, ypos, s=38, color=TEAL, label=f"{latest} 年", zorder=3, marker="D")
    axis.set(yticks=ypos, yticklabels=plotted.index, xlabel="名录记录数（个）", title="各区公园数量的年度变化")
    axis.grid(axis="y", visible=False)
    axis.legend(loc="lower right", frameon=False)


def rating_units(attractions: pd.DataFrame) -> pd.DataFrame:
    units = attractions.copy()
    parent = units["rated_entity"].fillna(units["name"]) if "rated_entity" in units else units["name"]
    units["rating_unit"] = parent
    return units.loc[units["grade"].isin(GRADES)].drop_duplicates(["rating_unit", "grade"])


def plot_outputs(parks, attractions, points, stations, centers, scores, density, metrics, boundaries, figure_dir):
    items = []
    latest, yearly = period_series(parks)
    current = parks.loc[parks["year"].eq(latest)]
    counts = yearly[latest]
    counts = counts.loc[counts.gt(0)]
    total, leader = int(counts.sum()), counts.idxmax()
    named_regions = int((counts.index != "未标明").sum())
    unknown_regions = int(counts.get("未标明", 0))
    latest_types = pd.crosstab(current["district"], current["park_type"]).reindex(counts.index)
    grade_units = rating_units(attractions)
    grade_counts = grade_units["grade"].value_counts().reindex(GRADES).dropna().astype(int)
    grade_summary = "、".join(f"{label} {count} 个" for label, count in grade_counts.items())
    mapped = attractions.dropna(subset=["latitude", "longitude"])

    fig, axis = plt.subplots(figsize=(9.4, 4.6), layout="constrained")
    paint_counts(axis, counts)
    add(items, figure_dir, fig, "01_park_districts", "各区公园数量", "深圳最新公园名录中，哪些区的公园条目最多？",
        "筛选最新年名录，统一行政区名称，按区合计经清洗的公园记录。",
        f"{latest} 年名录合计 {total:,} 个公园，覆盖 {named_regions} 个已归属地区，{unknown_regions} 条的地区未标明。{leader}有 {counts.max()} 个，占 {counts.max() / total:.1%}。",
        'current = parks.loc[parks["year"].eq(parks["year"].max())]\ncounts = current.groupby("district").size()\ncounts.sort_values().plot.barh(ax=ax)')

    fig, axis = plt.subplots(figsize=(9.4, 5.3), layout="constrained")
    paint_types(axis, latest_types)
    major_type, type_total = latest_types.sum().idxmax(), int(latest_types.sum().max())
    add(items, figure_dir, fig, "02_park_types", "分区公园类型热图", "公园类型的构成在各区有什么差别？",
        "以行政区为行、官方公园分类为列矩阵聚合，淡色单元格表示计数较低。",
        f"共有 {len(latest_types.columns)} 类，{major_type}最多，有 {type_total:,} 条，占当年公园记录 {type_total / total:.1%}。",
        'latest_types = pd.crosstab(current["district"], current["park_type"])\nsns.heatmap(latest_types, annot=True, fmt="d", ax=ax)')

    fig, axis = plt.subplots(figsize=(9.4, 4.8), layout="constrained")
    if len(yearly.columns) < 2:
        raise ValueError("现有公园名录年份少于两个，无法完成年度变化分析")
    previous = int(yearly.columns[-2])
    district_growth(axis, yearly, previous, latest)
    delta = yearly[latest] - yearly[previous]
    overall = int(delta.sum())
    leaders = "、".join(delta.index[delta.eq(delta.max())])
    type_year = parks.groupby(["park_type", "year"]).size().unstack(fill_value=0)
    type_change = type_year[latest] - type_year[previous]
    type_text = "、".join(f"{kind} {change:+d}" for kind, change in type_change.items() if change)
    add(items, figure_dir, fig, "03_park_growth", "公园名录年度变化", "相比上一年，各区公园名录数量变化了多少？",
        "对同一行政区配对两年记录数，缺少整区记录时按该年名录中的零条计数。差值反映名录变动。",
        f"{previous} 年 {int(yearly[previous].sum()):,} 条，{latest} 年 {total:,} 条，净变化 {overall:+d} 条（{type_text}）。{leaders}并列净增最多，各 {delta.max():+d} 条。",
        'yearly = parks.groupby(["district", "year"]).size().unstack(fill_value=0)\ndelta = yearly[latest] - yearly[previous]\nax.hlines(yearly.index, yearly[previous], yearly[latest])')

    fig, axis = plt.subplots(figsize=(9.4, 4.5), layout="constrained")
    areas = current.dropna(subset=["area_ha"])
    ordered = areas.groupby("park_type")["area_ha"].median().sort_values(ascending=False)
    if len(ordered) < 1:
        raise ValueError("公园名录没有可用的正面积")
    sns.boxplot(data=areas, x="area_ha", y="park_type", order=ordered.index, color="#76AC9C", ax=axis,
                showfliers=False, width=0.48)
    axis.set(xscale="log", title="不同类别公园面积的分布", xlabel="面积（公顷，对数坐标）", ylabel="")
    add(items, figure_dir, fig, "04_park_area", "不同公园类型的面积", "哪些类型的公园典型面积更大？",
        "面积统一为公顷，以箱线图比较分布和中位数。采用对数轴，并为阅读隐藏离群点符号。",
        f"{len(areas):,}/{total:,} 条公园记录有有效面积。{ordered.index[0]}的面积中位数最大，为 {ordered.iloc[0]:,.2f} 公顷；全部有效记录的面积中位数为 {areas['area_ha'].median():,.2f} 公顷。",
        'areas = current.dropna(subset=["area_ha"])\nsns.boxplot(data=areas, x="area_ha", y="park_type", showfliers=False, ax=ax)\nax.set_xscale("log")')

    fig, axis = plt.subplots(figsize=(9.4, 4.8), layout="constrained")
    paint_grade(axis, grade_units)
    add(items, figure_dir, fig, "05_attraction_grade", "A级景区等级与分区构成", "A级景区的评级结构怎样？同一评级下多个地点怎么计数？",
        "沿用主管部门评级口径，将同一评级单位的分列地点合并；同一评级单位保留名录首次列出的分区。",
        f"官方名录列出 {len(attractions)} 个地点，对应 {len(grade_units)} 个评级单位。分级计数为 {grade_summary}。",
        'units = rating_units(attractions)\ngrade_table = pd.crosstab(units["district"], units["grade"])\ngrade_table.plot.barh(stacked=True, ax=ax)')

    fig, axis = plt.subplots(figsize=(9.4, 4.5), layout="constrained")
    known_counts = counts.drop(index="未标明", errors="ignore")
    mix = pd.concat([known_counts.rename("park_count"), grade_units.groupby("district").size().rename("rating_count")], axis=1).fillna(0)
    axis.scatter(mix["park_count"], mix["rating_count"], s=56, color=TEAL, alpha=0.83)
    for level, (_, row) in enumerate(mix.sort_values(["rating_count", "park_count"]).iterrows()):
        axis.annotate(row.name, (row["park_count"], row["rating_count"]), xytext=(3, (9, -12)[level % 2]),
                      textcoords="offset points", fontsize=7.5)
    axis.margins(x=0.13, y=0.18)
    axis.set(title="各区公园数与 A 级评级单位数", xlabel=f"{latest} 年公园名录（个）", ylabel="A级评级单位（个）")
    leader_rating = mix["rating_count"].idxmax()
    add(items, figure_dir, fig, "06_city_mix", "公园与A级景区的区级配比", "拥有较多公园的区，也是A级评级单位最多的区吗？",
        "将两张名录按统一行政区合并，每个圆点代表一个已归属区。没有列入某区的记录计为名录零条。",
        f"{leader}公园数最高（{counts.max()} 个），{leader_rating}的 A 级评级单位数最高（{int(mix.loc[leader_rating, 'rating_count'])} 个）。图中对比按条目计数，未按区面积或人口归一。",
        'mix = pd.concat([counts, units.groupby("district").size()], axis=1).fillna(0)\nax.scatter(mix.iloc[:, 0], mix.iloc[:, 1])')

    fig, axis = plt.subplots(figsize=(10.2, 4.5), layout="constrained")
    paint_categories(axis, points, attractions, boundaries)
    poi_counts = points["category"].replace(CAT_CN).value_counts()
    add(items, figure_dir, fig, "07_poi_categories", "旅游点位类别与A级景区覆盖", "地图样本由哪些类型组成？多少个A级名录地点具备坐标？",
        "以 OSM 标签归类有名点位，叠加官方景区名录中已核得坐标的位置。各点为同一经纬度坐标系下的地理位置。",
        f"纳入 {len(points):,} 个 OSM 点位、{len(poi_counts)} 类，其中{poi_counts.index[0]}最多（{poi_counts.iloc[0]:,} 个）。A级地点坐标覆盖 {len(mapped)}/{len(attractions)}。",
        'counts = points["category"].value_counts()\nfor category, group in points.groupby("category"):\n    ax.scatter(group["longitude"], group["latitude"], label=category, s=12)')

    fig, axes = plt.subplots(1, 2, figsize=(12.7, 4.6), gridspec_kw={"width_ratios": [2, 1]}, layout="constrained")
    paint_kmeans(axes[0], points, centers, boundaries)
    axes[1].plot(scores["k"], scores["silhouette"], color=TEAL, marker="o", linewidth=1.75)
    axes[1].axvline(metrics["kmeans_k"], color=ORANGE, ls="--", linewidth=1.3)
    axes[1].set(xticks=scores["k"], title="候选分组数的轮廓系数", xlabel="分组数 k", ylabel="轮廓系数")
    sizes = "、".join(str(count) for count in metrics["kmeans_sizes"].values())
    add(items, figure_dir, fig, "08_kmeans", "K-means 地理分组", "按两个米制坐标划分，样本形成多少个较清晰的地理区组？",
        "将 WGS84 经纬度投影为深圳局部等距投影的米制坐标，对 k=2 至 8 计算轮廓系数，取样本内得分最高的分组。",
        f"选取 k={metrics['kmeans_k']}（轮廓系数 {metrics['kmeans_silhouette']:.3f}），由西到东的区组样本规模为 {sizes}。中心点是模型均值坐标。",
        'xy = metres(pois)\nlabels = KMeans(n_clusters=k, random_state=42, n_init=20).fit_predict(xy)\nscore = silhouette_score(xy, labels)')

    fig, axes = plt.subplots(1, 2, figsize=(12.7, 4.7), gridspec_kw={"width_ratios": [2, 1]}, layout="constrained")
    paint_dbscan(axes[0], points, boundaries)
    axis = axes[1]
    axis.plot(density["radius_m"], density["noise_fraction"], color=TEAL, marker="o", label="噪声点占比")
    axis.axvline(metrics["dbscan_radius_m"], color=ORANGE, ls="--", linewidth=1.3)
    axis.yaxis.set_major_formatter(PercentFormatter(1.0))
    axis.set(title="邻域半径的敏感性检查", xlabel="邻域半径（米）", ylabel="噪声点占比")
    for row in density.itertuples():
        axis.annotate(f"{row.clusters} 群", (row.radius_m, row.noise_fraction), xytext=(3, 5), textcoords="offset points", fontsize=7.5)
    axis.margins(y=0.19)
    add(items, figure_dir, fig, "09_dbscan", "DBSCAN 点位密集区", "在公里量级的邻域下，地图样本中有哪些密集点群？",
        "以 1,000 米和 5 个邻域点估计密集群，另对 500 至 2,000 米做敏感性检查。邻域为平面距离。",
        f"识别 {metrics['dbscan_clusters']} 个密集区，{metrics['dbscan_noise_count']} 个点为噪声（{metrics['dbscan_noise_fraction']:.1%}）。图中单列点位最多的三个密集区。",
        'xy = metres(pois)\nlabels = DBSCAN(eps=1000, min_samples=5).fit_predict(xy)\nnoise_fraction = (labels == -1).mean()')

    fig, axis = plt.subplots(figsize=(9.4, 5), layout="constrained")
    distance = points.dropna(subset=["nearest_metro_km"]).copy()
    distance["type_label"] = distance["category"].replace(CAT_CN)
    top_types = distance["type_label"].value_counts().head(8).index
    plotting = distance.loc[distance["type_label"].isin(top_types)]
    order = plotting.groupby("type_label")["nearest_metro_km"].median().sort_values().index
    sns.boxplot(data=plotting, x="nearest_metro_km", y="type_label", order=order,
                showfliers=False, color="#90B7CB", ax=axis, width=0.6)
    axis.axvline(1, color=ORANGE, ls="--", linewidth=1.4)
    axis.set(title="旅游点位到最近地铁站的距离", xlabel="近似直线距离（千米，非线性刻度）", ylabel="")
    axis.set_xscale("symlog", linthresh=0.25)
    axis.set_xticks([0, 0.25, 0.5, 1, 2, 5, 10, 20, 30], ["0", "0.25", "0.5", "1", "2", "5", "10", "20", "30"])
    axis.set_xlim(left=0)
    within_one = float(distance["nearest_metro_km"].le(1).mean())
    median_metro = float(distance["nearest_metro_km"].median())
    add(items, figure_dir, fig, "10_metro_access", "到最近地铁站的空间距离", "地图样本中，各类旅游点位离地铁站有多远？",
        "以 OSM 地铁站点为候选，在米制坐标中用最近邻查询估计近似直线距离。以全体旅游点位为统计分母。",
        f"在 {len(stations):,} 个 OSM 地铁站点位置中，为 {len(distance):,} 个旅游点选出最近站点。距离中位数 {median_metro:.2f} 千米，{within_one:.1%} 的点位距离不超过 1 千米。",
        'distance = nearest_metro(pois, stations)\nwithin_one = distance["nearest_metro_km"].le(1).mean()\nmedian = distance["nearest_metro_km"].median()')

    overview, axes = plt.subplots(2, 2, figsize=(14.2, 9.7), layout="constrained")
    paint_counts(axes[0, 0], counts)
    paint_grade(axes[0, 1], grade_units)
    paint_kmeans(axes[1, 0], points, centers, boundaries)
    paint_dbscan(axes[1, 1], points, boundaries)
    overview.suptitle("深圳旅游资源名录与地图样本", fontsize=20, fontweight="bold")
    extra_metrics = {"park_latest_year": latest, "park_latest_count": total, "park_previous_year": previous,
                     "park_previous_count": int(yearly[previous].sum()), "park_net_change": overall,
                     "parks_by_district": {str(key): int(value) for key, value in counts.items()},
                     "grade_units": len(grade_units), "grade_units_by_level": grade_counts.to_dict(),
                     "poi_category_counts": {str(key): int(value) for key, value in poi_counts.items()},
                     "nearest_metro_median_km": median_metro, "nearest_metro_within_1km": within_one}
    return items, save(overview, figure_dir, "00_overview"), extra_metrics


def main() -> None:
    parser = argparse.ArgumentParser(description="生成深圳旅游信息课设的清洗数据、图表和空间聚类结果。")
    parser.add_argument("--data", type=Path, default=ROOT / "data")
    parser.add_argument("--results", type=Path, default=ROOT / "results")
    args = parser.parse_args()

    parks, attractions, pois, quality = load_tourism(args.data)
    stations = load_metro(args.data)
    quality["metro_point_rows"] = len(stations)
    boundaries = boundary_lines(args.data / "districts.geojson")
    pois, centers, scores, density, metrics = cluster_pois(pois)
    pois = nearest_attractions(pois, attractions)
    pois = nearest_metro(pois, stations)
    points = enrich_map_points(pois, attractions)

    style()
    figure_dir = args.results / "figures"
    figure_dir.mkdir(parents=True, exist_ok=True)
    items, overview, extra_metrics = plot_outputs(parks, attractions, points, stations, centers, scores, density, metrics, boundaries, figure_dir)

    points.to_csv(args.results / "attractions_clean.csv", index=False, encoding="utf-8-sig")
    attractions.drop(columns="name_key").to_csv(args.results / "a_grade_clean.csv", index=False, encoding="utf-8-sig")
    parks.to_csv(args.results / "parks_clean.csv", index=False, encoding="utf-8-sig")
    centers.to_csv(args.results / "kmeans_centers.csv", index=False, encoding="utf-8-sig")
    scores.to_csv(args.results / "kmeans_scores.csv", index=False, encoding="utf-8-sig")
    density.to_csv(args.results / "dbscan_sensitivity.csv", index=False, encoding="utf-8-sig")
    summary = {"overview": overview, "quality": quality, "metrics": {**metrics, **extra_metrics}, "analyses": items}
    (args.results / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    report = ["# 十项分析结果", ""]
    for item in items:
        report.extend([f"## {item['id']:02d} {item['title']}", "", item["question"], "", item["method"], "",
                       "```python", item["code"], "```", "", f"![{item['title']}]({item['figure']})", "", item["finding"], ""])
    (args.results / "report_findings.md").write_text("\n".join(report), encoding="utf-8")
    print(f"已保存 {len(items)} 项分析、综合图和清洗数据到 {args.results.resolve()}")


if __name__ == "__main__":
    main()
