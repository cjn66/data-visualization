"""深圳旅游信息看板与旅行规划师。"""

import json
from pathlib import Path

import altair as alt
import pandas as pd
import pydeck as pdk
import streamlit as st

from amap_local import MapService, load_credentials
from travel_services import Place, haversine_km, offline_itinerary



ROOT = Path(__file__).resolve().parent
MAP_DATA = ROOT / "results" / "attractions_clean.csv"
REQUIRED = ["name", "district", "category", "grade", "longitude", "latitude", "source"]
PALETTE = ["#167653", "#DD9F32", "#526D99", "#9B554C", "#665984", "#477E80", "#927B51", "#777C71"]

STYLE = """
<style>
.block-container {max-width: 1320px; padding-top: 2.8rem; padding-bottom: 3rem;}
[data-testid="stSidebar"] {border-right: 1px solid #e2e9df;}
.tourism-hero {background: #123c30; color: #fffdf3; padding: 2.25rem 2.6rem;
  border-radius: 1rem; margin-bottom: 1rem; border-left: .45rem solid #b9d86d;}
.tourism-hero p {margin: 0; color: #d8e7db; font-size: 1rem;}
.tourism-hero h1 {margin: .3rem 0 .6rem 0; padding: 0; color: #fffdf3;
  font-size: clamp(1.65rem, 3.8vw, 3rem); letter-spacing: -.035em;}
.tourism-title-tag {letter-spacing: .14em; color: #c5e26e; font-size: .82rem;}
[data-testid="stMetric"] {border-top: 2px solid #7fab82; padding-top: .6rem;}
@media (max-width: 640px) {.tourism-hero{padding:1.25rem 1rem;} .block-container{padding-top:2rem;}}
</style>
"""


@st.cache_data(show_spinner=False)
def read_attractions(path, modification_time):
    del modification_time
    frame = pd.read_csv(path, encoding="utf-8-sig")
    missing = set(REQUIRED) - set(frame)
    if missing:
        raise ValueError("数据缺少必要字段。请重新运行分析脚本。")
    for name in ("longitude", "latitude"):
        frame[name] = pd.to_numeric(frame[name], errors="coerce")
    for name in ("name", "district", "category", "grade", "source"):
        frame[name] = frame[name].astype("string").fillna("未记录").str.strip().replace("", "未记录")
    frame.insert(0, "view_id", [f"P{i}" for i in range(1, len(frame) + 1)])
    return frame


def filter_places(frame, districts, categories, keyword):
    rows = frame[frame["district"].isin(districts) & frame["category"].isin(categories)]
    if keyword.strip():
        rows = rows[rows["name"].str.contains(keyword.strip(), regex=False, case=False, na=False)]
    return rows


def located_rows(frame):
    return frame[frame["longitude"].between(113, 115) & frame["latitude"].between(22, 23)]


def geographic_chart(mapped, color_by):
    color = {"类别": "category", "行政区": "district", "K-Means": "cluster_kmeans", "DBSCAN": "cluster_dbscan"}[color_by]
    points = mapped.copy()
    legend = alt.Legend(title=color_by, orient="bottom", columns=4, labelLimit=135)
    cluster_field = color if color.startswith("cluster") else None
    if cluster_field:
        points[color] = points[color].map(lambda n: "未分配" if pd.isna(n) else "离群点" if int(n) == -1 else f"簇 {int(n)}")
    if color == "cluster_dbscan" and points[color].nunique() > 8:
        largest = points.loc[points[color].ne("离群点"), color].value_counts().head(6).index
        points["density_group"] = points[color].where(points[color].isin([*largest, "离群点"]), "其他簇")
        color = "density_group"
    x_range = [float(points["longitude"].min() - .014), float(points["longitude"].max() + .014)]
    y_range = [float(points["latitude"].min() - .012), float(points["latitude"].max() + .012)]
    return (
        alt.Chart(points[list(dict.fromkeys(["name", "district", "category", "grade", "longitude", "latitude", color] + ([cluster_field] if cluster_field else [])))])
        .mark_circle(size=48, opacity=.75, stroke="white", strokeWidth=.55)
        .encode(
            x=alt.X("longitude:Q", title="东经（°）", scale=alt.Scale(domain=x_range, zero=False)),
            y=alt.Y("latitude:Q", title="北纬（°）", scale=alt.Scale(domain=y_range, zero=False)),
            color=alt.Color(f"{color}:N", legend=legend, scale=alt.Scale(range=PALETTE) if points[color].nunique() <= len(PALETTE) else alt.Scale(scheme="tableau20")),
            tooltip=[alt.Tooltip(f"{field}:N", title=label) for field, label in [("name", "地点"), ("district", "区"), ("category", "类别"), ("grade", "等级")]]
                    + ([alt.Tooltip(f"{cluster_field}:N", title="空间簇")] if cluster_field else []),
        ).properties(height=435).interactive()
    )


def summary_bar(rows, field, label, maximum=None):
    counts = rows[field].value_counts().rename_axis("item").reset_index(name="count")
    if maximum:
        counts = counts.head(maximum)
    return (
        alt.Chart(counts).mark_bar(color="#287B58", cornerRadiusEnd=4)
        .encode(x=alt.X("count:Q", title="地点数"), y=alt.Y("item:N", title=None, sort="-x", axis=alt.Axis(labelOverlap=False)),
                tooltip=[alt.Tooltip("item:N", title=label), alt.Tooltip("count:Q", title="地点数")])
        .properties(height=max(170, 23 * len(counts)))
    )


def tiled_map(mapped):
    categories = sorted(mapped.category.unique())
    colors = {category: [int(hex_code[i:i + 2], 16) for i in (1, 3, 5)] + [200]
              for category, hex_code in zip(categories, (PALETTE * (len(categories) // len(PALETTE) + 1)))}
    points = mapped[["longitude", "latitude", "name", "district", "category"]].copy()
    points["fill"] = points["category"].map(colors)
    coords = points[["longitude", "latitude"]].to_numpy()
    view = pdk.data_utils.compute_view(coords) if len(points) > 1 else pdk.ViewState(
        longitude=float(coords[0, 0]), latitude=float(coords[0, 1]), zoom=13,
    )
    if view.zoom > 15:
        view.zoom = 15
    layer = pdk.Layer("ScatterplotLayer", points, get_position="[longitude, latitude]", get_fill_color="fill",
                      get_radius=90, radius_min_pixels=4, radius_max_pixels=10, pickable=True)
    return pdk.Deck(layers=[layer], initial_view_state=view, map_provider="carto", map_style="light",
                    tooltip={"text": "{name}\n{district} · {category}"})


def overview(filtered, full):
    if filtered.empty:
        st.info("没有符合筛选条件的地点，调整行政区、类别或搜索词即可继续查看。")
        return
    mapped = located_rows(filtered)
    cols = st.columns(4)
    cols[0].metric("筛选后的地点", f"{len(filtered):,}")
    distances = pd.to_numeric(filtered["nearest_metro_km"], errors="coerce").dropna()
    cols[1].metric("距地铁站 1 公里内", f"{distances.le(1).mean():.1%}" if len(distances) else "—",
                   help="按筛选范围内有距离记录的点位计算直线距离占比。")
    cols[2].metric("行政区", filtered.loc[filtered.district.ne("未记录"), "district"].nunique())
    cols[3].metric("数据类别", filtered.category.nunique())
    left, right = st.columns([1.9, 1])
    with left:
        st.subheader("地点空间分布")
        if mapped.empty:
            st.info("当前筛选下没有已核对坐标。地点仍可在下方列表查看。")
        else:
            view = st.radio("地图图层", ["空间散点", "在线底图"], horizontal=True)
            if view == "在线底图":
                st.pydeck_chart(tiled_map(mapped), height=455)
                st.caption("分色表示地点类别。底图 © OpenStreetMap contributors © CARTO。")
            else:
                options = ["类别", "行政区"]
                options.extend(label for label, col in [("K-Means", "cluster_kmeans"), ("DBSCAN", "cluster_dbscan")] if col in mapped and mapped[col].notna().any())
                color_by = st.radio("按什么着色", options, horizontal=True)
                st.altair_chart(geographic_chart(mapped, color_by), width="stretch")
                st.caption("拖动查看不同区域，滚轮缩放，悬停查看地点。坐标为 WGS84。")
    with right:
        st.subheader("按行政区统计")
        st.altair_chart(summary_bar(filtered, "district", "行政区"), width="stretch")
        st.subheader("按类别统计")
        st.altair_chart(summary_bar(filtered, "category", "类别", maximum=8), width="stretch")
    st.subheader("地点清单")
    shown = filtered[["name", "district", "category", "grade", "nearest_metro", "nearest_metro_km", "source"]].rename(
        columns={"name":"地点", "district":"行政区", "category":"类别", "grade":"景区等级", "nearest_metro":"最近地铁站",
                 "nearest_metro_km":"距地铁直线（公里）", "source":"数据来源"})
    st.dataframe(shown, hide_index=True, width="stretch", height=315)
    st.download_button("下载当前筛选结果", filtered.to_csv(index=False).encode("utf-8-sig"), "深圳旅游筛选结果.csv", "text/csv")
    st.caption(f"项目快照共收录 {len(full):,} 条，行政区和类别以项目数据说明为准。")


def analysis_gallery():
    with st.expander("十项分析图与结论"):
        results = ROOT / "results"
        summary = json.loads((results / "summary.json").read_text(encoding="utf-8"))
        analyses = summary["analyses"]
        selected = st.selectbox("选择研究问题", analyses, format_func=lambda item: item["title"])
        st.write(selected["question"])
        st.image(str(results / selected["figure"]), width="stretch")
        st.write(selected["finding"])
        st.caption("图集使用完整研究样本。上方地图和指标随筛选条件更新。")


def place_dictionary(frame):
    return {row.view_id: Place(row.view_id, row.name, row.district, row.category, row.longitude, row.latitude)
            for row in located_rows(frame).itertuples(index=False)}


def official_tab():
    st.subheader("深圳市官方名录")
    catalogs = {"公园名录": "parks_clean.csv", "A级旅游景区名录": "a_grade_clean.csv"}
    kind = st.radio("选择名录", list(catalogs), horizontal=True)
    file = ROOT / "results" / catalogs[kind]
    if not file.is_file():
        st.info("重新运行分析后，可在这里查看清洗后的官方名录。")
        return
    data = pd.read_csv(file, encoding="utf-8-sig")
    name = next((name for name in ("name", "park_name", "spot_name") if name in data), None)
    if name is None:
        st.dataframe(data, width="stretch", hide_index=True, height=420)
        return
    if "year" in data:
        year = st.radio("名录年份", sorted(data["year"].unique(), reverse=True), horizontal=True)
        data = data[data["year"].eq(year)]
    district_options = sorted(data["district"].dropna().unique()) if "district" in data else []
    col1, col2 = st.columns(2)
    district = col1.selectbox("名录行政区", ["全部"] + district_options)
    query = col2.text_input("筛选名录名称", placeholder="输入公园或景区名称").strip()
    if district != "全部":
        data = data[data["district"].eq(district)]
    if query:
        data = data[data[name].astype("string").str.contains(query, na=False, regex=False)]
    st.metric("名录记录数", len(data))
    translated = {"year": "年份", "name": "地点", "park_name": "公园", "district": "区", "category": "类别", "grade": "A级等级",
                  "park_type": "公园类型", "area_ha": "面积（公顷）", "area_m2": "面积（平方米）", "address": "地址", "rated_entity": "评定主体", "source": "来源"}
    visible = [c for c in translated if c in data]
    st.dataframe(data[visible].rename(columns=translated), width="stretch", hide_index=True, height=405)
    st.caption("公园以名录年份计。同一评定主体的A级景区子地点可在清单中逐行查看。")


def place_format(places, pid):
    place = places[pid]
    return f"{place.name} · {place.district}"


def _default_places(places):
    ids = list(places)
    landmarks = ("莲花山公园", "关山月美术馆", "深圳博物馆历史民俗馆", "深圳中心公园", "笔架山公园")
    prioritized = [pid for name in landmarks for pid in ids if places[pid].name == name]
    return list(dict.fromkeys(prioritized + ids))[:3]


def travel_notes(places):
    st.subheader("深圳 City Walk 主题线路")
    routes = pd.read_csv(ROOT / "data" / "citywalk.csv")
    selected = st.selectbox("选择文旅主题", routes["主题线路"], index=3)
    route = routes.loc[routes["主题线路"].eq(selected)].iloc[0]
    stops = route[["推荐站点一", "推荐站点二", "推荐站点三"]].tolist()
    st.write(" → ".join(stops))
    st.caption("每条线路节选 3 个官方推荐站点，可按自己的时间选取其中几站。")
    st.link_button("查看深圳市文旅局完整线路", route["来源"])
    matched = []
    for name in stops:
        found = [pid for pid, place in places.items() if place.name == name]
        if len(found) == 1:
            matched.append(found[0])
    if matched:
        st.caption("当前筛选范围内可唯一匹配的站点：" + "、".join(places[pid].name for pid in matched))
        if st.button("用这些站点规划行程", key="add_theme"):
            st.session_state["trip_stops"] = matched
            st.success("已载入这条线路。打开「行程规划」即可调整天数和站点。")
    else:
        st.info("当前地点筛选下未找到唯一对应的站点。")
    st.divider()
    st.subheader("游客点评摘记")
    reviews = pd.read_csv(ROOT / "data" / "visitor_reviews.csv")
    choice = st.radio("浏览点评地点", reviews["地点"].unique(), horizontal=True)
    notes = reviews.loc[reviews["地点"].eq(choice), ["评论发布日", "主题", "人工摘要", "来源"]]
    st.dataframe(notes, width="stretch", hide_index=True,
                 column_config={"来源": st.column_config.LinkColumn("出处", display_text="查看原文"),
                                "人工摘要": st.column_config.TextColumn("点评要点", width="large")})
    st.caption("6 则公开点评由项目人工选取、归纳并标注主题。每一行对应一次游客观察。")


def itinerary_tab(places):
    if not places:
        st.info("当前筛选范围没有可用于行程的地点。")
        return
    st.subheader("组合游览行程")
    saved_stops = st.session_state.get("trip_stops")
    if saved_stops is None:
        st.session_state["trip_stops"] = _default_places(places)
    elif any(pid not in places for pid in saved_stops):
        st.session_state["trip_stops"] = [pid for pid in saved_stops if pid in places] or _default_places(places)
    selected = st.multiselect("选择想去的地点", list(places), key="trip_stops",
                              format_func=lambda pid: place_format(places, pid), max_selections=8)
    if not selected:
        st.info("先选择至少一个地点。")
        return
    days = st.selectbox("天数", range(1, min(3, len(selected)) + 1))
    plan = offline_itinerary([places[pid] for pid in selected], days)
    st.caption("从第一站出发，每次选择直线距离最近的下一站。可在「高德地图」中按行程顺序查询分段路程。")
    export = []
    for day, stops in enumerate(plan, 1):
        st.markdown(f"**第 {day} 天**")
        current = []
        previous = None
        for position, stop in enumerate(stops, 1):
            place = places[stop["id"]]
            distance = round(haversine_km(previous.coordinate, place.coordinate), 2) if previous else None
            current.append({"顺序": position, "地点": place.name, "行政区": place.district,
                            "距上一站直线（公里）": distance, "安排理由": stop["reason"]})
            previous = place
        export.extend({"日期序号": day, **row} for row in current)
        displayed = pd.DataFrame(current)
        displayed["距上一站直线（公里）"] = displayed["距上一站直线（公里）"].map(lambda km: "—" if pd.isna(km) else f"{km:.2f}")
        st.dataframe(displayed, hide_index=True, width="stretch")
    st.download_button("下载行程清单", pd.DataFrame(export).to_csv(index=False).encode("utf-8-sig"), "深圳行程.csv", "text/csv")
    return [stop["id"] for day in plan for stop in day]


@st.cache_resource(max_entries=1, show_spinner=False, on_release=lambda service: service.close())
def local_map_service(credentials):
    return MapService(credentials)


def route_example():
    st.markdown("**莲花山公园 → 关山月美术馆**")
    st.caption("2026 年 12 月 16 日高德查询留存。示例采用两个地点的代表点，实际出发时可选择合适的入口。")
    first, second, third = st.columns(3)
    first.metric("直线距离", "0.78 公里")
    second.metric("步行约 19 分钟", "1.38 公里")
    third.metric("驾车约 11 分钟", "2.04 公里")
    st.image(str(ROOT / "data" / "amap_route_demo.png"), width="stretch")


def amap_tab(places, itinerary, credentials):
    st.subheader("高德地图")
    if not credentials:
        st.info("在本机配置高德 Web 端 Key 和安全密钥后，刷新页面即可启用地图。配置方法见项目 README。")
        route_example()
        return
    if not places:
        st.info("请调整左侧筛选条件，至少保留一个地点。")
        return
    preferred = itinerary or _default_places(places)
    ids = preferred + [pid for pid in places if pid not in preferred]
    left, right = st.columns(2)
    start_id = left.selectbox("起点", ids, format_func=lambda pid: place_format(places, pid))
    stops = [places[start_id]]
    if len(ids) > 1:
        end_ids = [pid for pid in ids if pid != start_id]
        if start_id in preferred[:-1]:
            next_stop = preferred[preferred.index(start_id) + 1]
            end_ids.remove(next_stop)
            end_ids.insert(0, next_stop)
        end_id = right.selectbox("终点", end_ids, format_func=lambda pid: place_format(places, pid))
        stops.append(places[end_id])
        straight = haversine_km(stops[0].coordinate, stops[1].coordinate)
        st.caption(f"两点直线距离 {straight:.2f} 公里。行程站点排在选项前列，可查询道路里程和预计用时。")
    else:
        st.caption("当前只有一个站点，可以搜索附近餐饮。选择更多地点后可查询路线。")
    try:
        service = local_map_service(credentials)
    except OSError:
        st.warning("本机地图服务未能启动，请检查回环网络访问权限。")
        route_example()
        return
    st.iframe(service.map_url(stops), height=665, alt="高德地图、步行与驾车路线、地点和周边餐饮")
    with st.expander("查看已保存的步行路线示例"):
        route_example()


def main():
    st.set_page_config(page_title="深圳旅行规划师", page_icon="🌿", layout="wide")
    st.markdown(STYLE, unsafe_allow_html=True)
    st.markdown('<div class="tourism-hero"><div class="tourism-title-tag">深圳旅游信息分析</div>'
                '<h1>深圳旅行规划师</h1><p>浏览景区与公园，组合出游行程，查询实际路线与周边设施。</p></div>', unsafe_allow_html=True)
    if not MAP_DATA.is_file():
        st.error("项目缺少看板数据。请先运行 python run_analysis.py。")
        st.stop()
    full = read_attractions(MAP_DATA, MAP_DATA.stat().st_mtime_ns)
    with st.sidebar:
        st.header("筛选地点")
        districts = sorted(full.district.unique())
        categories = sorted(full.category.unique())
        chosen_districts = st.multiselect("行政区", districts, default=districts)
        chosen_categories = st.multiselect("地点类别", categories, default=categories)
        keyword = st.text_input("搜索地点", placeholder="输入景区、公园或地标名称")
        credentials = load_credentials(ROOT)
        st.caption("高德地图 · 本机已配置" if credentials else "高德地图 · 待配置")
    filtered = filter_places(full, chosen_districts, chosen_categories, keyword)
    places = place_dictionary(filtered)
    explore, official, notes, planning, online = st.tabs(
        ["旅游看板", "官方名录", "文旅线路与点评", "行程规划", "高德地图"],
        key="workspace", on_change="rerun", bind="query-params",
    )
    with explore:
        overview(filtered, full)
        analysis_gallery()
    with official:
        official_tab()
    with notes:
        travel_notes(places)
    with planning:
        itinerary = itinerary_tab(places) or []
    if online.open:
        with online:
            amap_tab(places, itinerary, credentials)


if __name__ == "__main__":
    main()
