# 深圳旅游课设数据与复现说明

课设使用深圳市主管部门的名录、OpenStreetMap 的地图样本，以及供应用查询的官方行程和公开点评摘要。仓库自带冻结的 CSV 与行政区轮廓，分析可以离线重跑。

## 数据来源与内容

| 文件 | 内容和计数口径 | 来源 |
| --- | --- | --- |
| `raw/parks_2024.xls`、`raw/parks_2025.xls`、`parks.csv` | 2024 年 1,320 条和 2025 年 1,350 条公园记录。每行对应一份年度名录中的一个条目，面积单位为公顷。 | [2024 年深圳市公园名录](https://cgj.sz.gov.cn/zwgk/tjsj/content/post_12224458.html) · [2025 年深圳市公园名录](https://cgj.sz.gov.cn/zwgk/tjsj/content/post_12811935.html) |
| `raw/attractions.html`、`attractions.csv` | 官方表列出 20 个地点和 17 个评级单位。`rated_entity` 表示评级单位，`name` 表示名录列出的实际地点。华侨城旅游度假区的四个分列地点合为一个 5A 评级单位。 | [深圳市 A 级旅游景区一览表](https://wtl.sz.gov.cn/ggfw/lyl/jqjdylb/) |
| `raw/attraction_coordinate_review.csv` | A 级景区坐标对应清单。包含 OSM 要素 ID 或面内代表点、来源链接及匹配理由。 | [OpenStreetMap](https://www.openstreetmap.org/) |
| `pois.csv` | 1,945 个有名称的旅游地图点位，分为六类。点要素保留原坐标，面要素取面内代表点。 | [Geofabrik 广东 OSM 提取](https://download.geofabrik.de/asia/china/guangdong.html) |
| `metro.csv` | 372 个具有地铁站标签且有名称的 OSM 站点位置，用于最近地铁的直线距离。 | [Geofabrik 广东 OSM 提取](https://download.geofabrik.de/asia/china/guangdong.html) |
| `districts.geojson` | 深圳主体市域十个行政片区的 OSM 边界轮廓。每个要素有行政区名称及来源链接。 | [OSM 深圳市边界关系](https://www.openstreetmap.org/relation/3464353) |
| `citywalk.csv` | 五条官方主题线路各取三个站点，保留顺序和出处，供应用规划时参考。 | 逐条来源见表内链接 |
| `visitor_reviews.csv` | 两个公园的六条公开游客点评人工摘要，保留日期、主题和出处。人工选取的点评用于辅助行程设计。 | 逐条来源见表内链接 |
| `amap_route_demo.png` | 2026 年 12 月 16 日在看板中查询的步行路线截图。莲花山公园至关山月美术馆，约 1.38 公里、19 分钟。 | [高德地图 JS API 2.0 路线规划](https://lbs.amap.com/api/javascript-api-v2/guide/services/navigation) |

OSM 数据 © OpenStreetMap 贡献者，按 ODbL 1.0 许可使用。逐点或逐边界的 OSM 来源可通过对应的 `source_url` 核对。 [OpenStreetMap 版权与许可](https://www.openstreetmap.org/copyright) · [Geofabrik 数据与许可](https://www.geofabrik.de/en/data/download.html)

## 清洗、关联和统计范围

- 公园区属优先取地址中的区名，其次取管理部门名称。两年各有三条无法明确归区，绘图时保留为「未标明」。光明森林公园跨区，按原表中的拟设主入口归入光明区。2024 年的「自然公园」归并到「自然郊野公园」，原分类保留在 `park_type_original`。公园记录按年度统计，年度增量表示名录净变化。
- 公园坐标按标准化后同名、同区的唯一 OSM 公园绿地点匹配。2024 年匹配 309 条，2025 年匹配 310 条。没有唯一对应点时保留空坐标。地理坐标覆盖和名录计数是不同的数据项。
- 20 个 A 级景区地点均附有坐标和来源，其中 15 个关联冻结的 OSM 旅游点位 ID，5 个取相应 OSM 面要素的代表点。对于景区范围较大或使用区内地标定位的情况，`coordinate_kind` 和 `coordinate_note` 说明代表点含义。评级分区按官方地点地址统计。
- OSM 按深圳主体市界裁剪，导出有名称、有相关类别标签的公开点位。相同规范名称、类别且位置近邻的记录优先保留面的代表点。OSM 点位数量反映当前提取样本及地图覆盖。深汕特别合作区的水底山在市级官方景区名录中，保留在景区表；主体市界的 OSM 聚类和地铁距离以深圳主体市域样本为范围。
- 位置保留 WGS84 经纬度。聚类与最近邻计算使用以北纬 22.60°、东经 114.08° 为中心的局部方位等距投影，以米为单位。K-means 在 2 到 8 组中按轮廓系数选组数。DBSCAN 主图半径为 1,000 米，最少邻域点数为 5，并比较 500 到 2,000 米的半径变化。邻近距离为近似直线距离，实际线路和预计到达时间以路线服务为准。
- `citywalk.csv` 和 `visitor_reviews.csv` 为应用补充数据。六条点评是单条人工摘要组成的示例，样本缺乏代表性。固定的十项统计和模型使用名录及 OSM 空间数据。

## 复现路径

在项目根目录安装依赖并用随包冻结数据生成 `results/` 内的 10 项分析、综合图和清洗数据。

```powershell
python -m pip install -r requirements.txt
python run_analysis.py
```

从冻结的市政原表和现有 OSM 点位重建名录和地图关联。读取 `.xls` 需要 `xlrd`，解析 HTML 表需要 `lxml`，均已列入主依赖。

```powershell
python data/prepare_official.py
python run_analysis.py
```

若要从完整 OSM 原档重建点位和轮廓，另装支持 OSM PBF 的 GDAL 环境及 Python 依赖，准备 Geofabrik 的广东 PBF。`prepare_osm.py` 从原档裁剪并写出 `pois.csv`、`metro.csv` 和 `districts.geojson`。以下命令使用独立目录，可比较不同快照的结果。

```powershell
python -m pip install pyogrio 'shapely>=2' geopandas
python data/prepare_osm.py 'D:/data/guangdong-latest.osm.pbf' --output 'data/rebuilt'
python data/prepare_official.py --pois 'data/rebuilt/pois.csv' --output 'data/rebuilt'
python run_analysis.py --data 'data/rebuilt' --results 'results/rebuilt'
```

本项目的原档于北京时间 2026 年 12 月 11 日获取，PBF 内部复制时间为 2026 年 12 月 10 日 21:21:06 UTC，大小 176,857,608 字节，SHA-256 为 `5712257691199e65951b39a7f961fe5ba0c1b48ec9ebb2fe20e1711201e0c47d`。Geofabrik 的 `latest` 文件持续更新，重新提取时应记录版本，并复核坐标清单中的 OSM 要素。复现实验结果以随包的冻结 CSV 和 GeoJSON 为准。 [Geofabrik 广东快照下载页](https://download.geofabrik.de/asia/china/guangdong.html)

## 结果核对

`results/summary.json` 记录各表规模、十项分析及模型参数。`attractions_reviewed_poi_links` 是通过 POI ID 核定的 15 处景区，`attractions_reviewed_feature_points` 是取 OSM 要素代表点的另外 5 处，`attractions_unique_name_fallback` 记录分析时因缺坐标转用同名匹配的数量，本版为 0。

冻结样本有 2,670 条公园年度记录、20 个官方景区地点、17 个评级单位、1,945 个 OSM 旅游点位和 372 个地铁站点位置。K-means 选取两组，轮廓系数约 0.545。DBSCAN 在主图参数下识别 76 群和 459 个离散点。旅游点至最近地铁站的近似直线距离中位数为 1.03 千米，48.8% 在 1 千米以内。
