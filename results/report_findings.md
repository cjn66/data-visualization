# 十项分析结果

## 01 各区公园数量

深圳最新公园名录中，哪些区的公园条目最多？

筛选最新年名录，统一行政区名称，按区合计经清洗的公园记录。

```python
current = parks.loc[parks["year"].eq(parks["year"].max())]
counts = current.groupby("district").size()
counts.sort_values().plot.barh(ax=ax)
```

![各区公园数量](figures/01_park_districts.png)

2025 年名录合计 1,350 个公园，覆盖 10 个已归属地区，3 条的地区未标明。龙岗区有 233 个，占 17.3%。

## 02 分区公园类型热图

公园类型的构成在各区有什么差别？

以行政区为行、官方公园分类为列矩阵聚合，淡色单元格表示计数较低。

```python
latest_types = pd.crosstab(current["district"], current["park_type"])
sns.heatmap(latest_types, annot=True, fmt="d", ax=ax)
```

![分区公园类型热图](figures/02_park_types.png)

共有 3 类，社区公园最多，有 1,105 条，占当年公园记录 81.9%。

## 03 公园名录年度变化

相比上一年，各区公园名录数量变化了多少？

对同一行政区配对两年记录数，缺少整区记录时按该年名录中的零条计数。差值反映名录变动。

```python
yearly = parks.groupby(["district", "year"]).size().unstack(fill_value=0)
delta = yearly[latest] - yearly[previous]
ax.hlines(yearly.index, yearly[previous], yearly[latest])
```

![公园名录年度变化](figures/03_park_growth.png)

2024 年 1,320 条，2025 年 1,350 条，净变化 +30 条（社区公园 +30）。龙岗区、龙华区、坪山区并列净增最多，各 +5 条。

## 04 不同公园类型的面积

哪些类型的公园典型面积更大？

面积统一为公顷，以箱线图比较分布和中位数。采用对数轴，并为阅读隐藏离群点符号。

```python
areas = current.dropna(subset=["area_ha"])
sns.boxplot(data=areas, x="area_ha", y="park_type", showfliers=False, ax=ax)
ax.set_xscale("log")
```

![不同公园类型的面积](figures/04_park_area.png)

1,350/1,350 条公园记录有有效面积。自然郊野公园的面积中位数最大，为 135.13 公顷；全部有效记录的面积中位数为 0.86 公顷。

## 05 A级景区等级与分区构成

A级景区的评级结构怎样？同一评级下多个地点怎么计数？

沿用主管部门评级口径，将同一评级单位的分列地点合并；同一评级单位保留名录首次列出的分区。

```python
units = rating_units(attractions)
grade_table = pd.crosstab(units["district"], units["grade"])
grade_table.plot.barh(stacked=True, ax=ax)
```

![A级景区等级与分区构成](figures/05_attraction_grade.png)

官方名录列出 20 个地点，对应 17 个评级单位。分级计数为 5A 2 个、4A 10 个、3A 5 个。

## 06 公园与A级景区的区级配比

拥有较多公园的区，也是A级评级单位最多的区吗？

将两张名录按统一行政区合并，每个圆点代表一个已归属区。没有列入某区的记录计为名录零条。

```python
mix = pd.concat([counts, units.groupby("district").size()], axis=1).fillna(0)
ax.scatter(mix.iloc[:, 0], mix.iloc[:, 1])
```

![公园与A级景区的区级配比](figures/06_city_mix.png)

龙岗区公园数最高（233 个），南山区的 A 级评级单位数最高（3 个）。图中对比按条目计数，未按区面积或人口归一。

## 07 旅游点位类别与A级景区覆盖

地图样本由哪些类型组成？多少个A级名录地点具备坐标？

以 OSM 标签归类有名点位，叠加官方景区名录中已核得坐标的位置。各点为同一经纬度坐标系下的地理位置。

```python
counts = points["category"].value_counts()
for category, group in points.groupby("category"):
    ax.scatter(group["longitude"], group["latitude"], label=category, s=12)
```

![旅游点位类别与A级景区覆盖](figures/07_poi_categories.png)

纳入 1,945 个 OSM 点位、6 类，其中公园绿地最多（774 个）。A级地点坐标覆盖 20/20。

## 08 K-means 地理分组

按两个米制坐标划分，样本形成多少个较清晰的地理区组？

将 WGS84 经纬度投影为深圳局部等距投影的米制坐标，对 k=2 至 8 计算轮廓系数，取样本内得分最高的分组。

```python
xy = metres(pois)
labels = KMeans(n_clusters=k, random_state=42, n_init=20).fit_predict(xy)
score = silhouette_score(xy, labels)
```

![K-means 地理分组](figures/08_kmeans.png)

选取 k=2（轮廓系数 0.545），由西到东的区组样本规模为 1233、712。中心点是模型均值坐标。

## 09 DBSCAN 点位密集区

在公里量级的邻域下，地图样本中有哪些密集点群？

以 1,000 米和 5 个邻域点估计密集群，另对 500 至 2,000 米做敏感性检查。邻域为平面距离。

```python
xy = metres(pois)
labels = DBSCAN(eps=1000, min_samples=5).fit_predict(xy)
noise_fraction = (labels == -1).mean()
```

![DBSCAN 点位密集区](figures/09_dbscan.png)

识别 76 个密集区，459 个点为噪声（23.6%）。图中单列点位最多的三个密集区。

## 10 到最近地铁站的空间距离

地图样本中，各类旅游点位离地铁站有多远？

以 OSM 地铁站点为候选，在米制坐标中用最近邻查询估计近似直线距离。以全体旅游点位为统计分母。

```python
distance = nearest_metro(pois, stations)
within_one = distance["nearest_metro_km"].le(1).mean()
median = distance["nearest_metro_km"].median()
```

![到最近地铁站的空间距离](figures/10_metro_access.png)

在 372 个 OSM 地铁站点位置中，为 1,945 个旅游点选出最近站点。距离中位数 1.03 千米，48.8% 的点位距离不超过 1 千米。
