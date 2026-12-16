"""从实际分析结果生成带学校答题纸的旅游课设报告。"""

import argparse
import json
from pathlib import Path
import shutil
import subprocess

from pypdf import PdfReader, PdfWriter


ROOT = Path(__file__).resolve().parent
TITLE = "深圳旅游资源空间分析与智能行程规划"
SOURCES = [
    ("深圳市城管和综合执法局，2024 年深圳市公园名录", "https://cgj.sz.gov.cn/zwgk/tjsj/content/post_12224458.html"),
    ("深圳市城管和综合执法局，2025 年深圳市公园名录", "https://cgj.sz.gov.cn/zwgk/tjsj/content/post_12811935.html"),
    ("深圳市文化广电旅游体育局，A级旅游景区一览表", "https://wtl.sz.gov.cn/ggfw/lyl/jqjdylb/"),
    ("深圳市人民政府门户网站，深圳 City Walk 主题线路", "https://www.sz.gov.cn/ztfw/gysy/wyk_183958/content/post_11571458.html"),
    ("Tripadvisor，深圳湾公园游客点评", "https://www.tripadvisor.com/Attraction_Review-g297415-d2630813-Reviews-Shenzhen_Bay_Park-Shenzhen_Guangdong.html"),
    ("Tripadvisor，深圳自然景点点评列表（含莲花山公园）", "https://www.tripadvisor.com/Attractions-g297415-Activities-c57-Shenzhen_Guangdong.html"),
    ("Tripadvisor，深圳公园点评列表（含莲花山公园）", "https://www.tripadvisor.com/Attractions-g297415-Activities-c57-t70-Shenzhen_Guangdong.html"),
    ("Geofabrik，广东省 OpenStreetMap 区域提取", "https://download.geofabrik.de/asia/china/guangdong.html"),
    ("OpenStreetMap，版权与许可", "https://www.openstreetmap.org/copyright"),
    ("高德开放平台，地图 JS API 2.0 安全密钥使用", "https://lbs.gaode.com/api/javascript-api-v2/guide/abc/jscode"),
    ("高德开放平台，地图 JS API 2.0 插件列表", "https://lbs.amap.com/api/javascript-api-v2/guide/abc/plugins-list"),
    ("高德开放平台，地图 JS API 2.0 示例", "https://lbs.amap.com/demo/list/jsapi-v2"),
]

TEX_ESCAPES = dict(zip('&%$#_{}~^\\', [
    r"\&", r"\%", r"\$", r"\#", r"\_", r"\{", r"\}",
    r"\textasciitilde{}", r"\textasciicircum{}", r"\textbackslash{}",
]))

PREAMBLE = r"""
\documentclass[UTF8,a4paper,zihao=-4,fontset=windows]{ctexart}
\usepackage[left=21mm,right=21mm,top=20mm,bottom=18mm,headheight=17pt]{geometry}
\usepackage{graphicx,amsmath,booktabs,tabularx,array,xcolor,fancyhdr,fvextra,xurl}
\definecolor{ink}{HTML}{1D3028}
\definecolor{muted}{HTML}{516158}
\definecolor{green}{HTML}{1D6F4E}
\definecolor{codebg}{HTML}{EDF4ED}
\usepackage[unicode,bookmarksopen,colorlinks,linkcolor=green,urlcolor=green]{hyperref}
\setCJKmonofont{Microsoft YaHei}
\color{ink}
\setlength{\parskip}{6pt}
\setlength{\parindent}{0pt}
\renewcommand{\arraystretch}{1.34}
\linespread{1.16}
\pagestyle{fancy}
\fancyhf{}
\fancyhead[L]{\small\color{muted} 大数据分析与可视化技术}
\fancyhead[R]{\small\color{muted} 深圳旅游信息分析}
\fancyfoot[R]{\small\color{muted} \thepage}
\renewcommand{\headrulewidth}{0.35pt}
\ctexset{section={format={\large\bfseries\color{ink}}},subsection={format={\normalsize\bfseries\color{green}}}}
\DefineVerbatimEnvironment{Snippet}{Verbatim}{fontsize=\small,breaklines=true,framesep=3mm,frame=single,rulecolor=\color{codebg},fillcolor=\color{codebg},xleftmargin=3mm,xrightmargin=3mm}
\newcommand{\eyebrow}[1]{\textcolor{green}{\bfseries\small #1}\par\vspace{2mm}}
\newcommand{\reporttitle}[1]{{\zihao{-2}\bfseries #1}\par\vspace{2mm}}
\newcommand{\pageheading}[1]{{\Large\bfseries #1}\par\vspace{2mm}}
\newcommand{\note}[1]{{\small\color{muted} #1}\par}
\newcommand{\labeltext}[1]{\textcolor{green}{\bfseries #1}\quad}
\begin{document}
"""

DATA_METHODS = r"""
\clearpage
\pdfbookmark[0]{数据与方法}{method}
\eyebrow{数据与方法}
\pageheading{名录、地图要素与空间测度}
\begin{tabularx}{\textwidth}{@{}p{29mm}XX@{}}
\toprule
数据 & 观察单位 & 用途 \\
\midrule
公园名录 & 年份内一条公园登记记录 & 按行政区和类型比较规模、面积与两年变化 \\
A级景区名录 & 地点与评级主体 & 区分子景点、评级单位和评定等级 \\
开放地图 & 旅游点、公园代表点、地铁站点和区界 & 地理分布、空间聚类与最近地铁的直线距离 \\
高德在线查询 & 用户在网页中发起的地点或路线查询 & 地点搜索、附近餐饮与步行或驾车路线 \\
\bottomrule
\end{tabularx}

\subsection*{表格合并、缺失和尺度转换}
合并 2024 和 2025 年名录，统一公园类别、行政区名、日期和面积单位。对同年份记录检查去重键，对未知行政区保留独立标识。A级景区名录以评级主体聚合，保留旅游度假区的子景点明细。公园按规范化名称和行政区匹配点位，A级景区通过逐条核对链接到 OSM 要素。匹配失败的记录保留空坐标。空间图和测距仅使用具有有效坐标的记录。

\subsection*{两种空间聚类}
将经纬度转换为以米为单位的局部投影坐标，再计算欧氏距离。K-Means 最小化各地点到所属簇中心的平方距离和，在候选簇数中用轮廓系数比较分组。
\[
    J=\sum_{i=1}^{n}\lVert x_i-\mu_{c_i}\rVert_2^2,\qquad
    s_i=\frac{b_i-a_i}{\max(a_i,b_i)}.
\]
其中 $a_i$ 为同簇平均距离，$b_i$ 为最近其他簇的平均距离。DBSCAN 以给定搜索半径和最少邻域样本识别局部集聚。未分配点作为噪声单列，并对不同半径的簇数与噪声比例做比较。

\subsection*{地铁邻近度}
为每个旅游点搜索最近的地铁站点，按类别统计距离的分布和指定距离以内的比例。直线距离只用于衡量空间邻近。入口位置、步行道路和交通方式需另查实时路线。
"""

APP_PAGE = r"""
\clearpage
\pdfbookmark[0]{应用与复现}{implementation}
\eyebrow{应用与复现}
\pageheading{交互看板与行程规划}
\labeltext{看板与离线行程} 使用 Streamlit 按行政区、类别或名称筛选资源，支持 CSV 导出，并展示 City Walk 线路和游客点评摘要。行程按直线距离依次选择尚未安排的最近景点，再按天组织。名录筛选和多日行程可离线运行。

\labeltext{高德 Web 地图} 使用高德地图 JS API 2.0 在线查询地点、附近餐饮及步行和驾车路线。Web 端 JS Key 用于加载地图，安全密钥由主程序启动的本机代理保管。

\subsection*{高德路线实测}
2026 年 12 月 16 日以莲花山公园至关山月美术馆为例。两点直线距离 0.78 公里，接口返回步行 1.38 公里、约 19 分钟，驾车 2.04 公里、约 11 分钟。步行较直线多约 600 米。时长为查询时的预估。地点搜索和周边餐饮查询也已通过实测。

\begin{center}
\includegraphics[width=\textwidth]{data/amap_route_demo.png}\par
{\small 图 11\quad 高德地图 JS API 返回的步行路线及分段指引}
\end{center}

\labeltext{本地复现}
\begin{Snippet}
python -m pip install -r requirements.txt
python run_analysis.py
python -m streamlit run app.py --server.address 127.0.0.1
\end{Snippet}
"""


def tex(text):
    return "".join(TEX_ESCAPES.get(char, char) for char in str(text))


def overview(summary):
    quality = summary["quality"]
    a = summary["analyses"]
    stats = "\n\n".join(
        rf"\labeltext{{{label}}}{tex(a[i]['finding'])}"
        for label, i in [("名录变化", 2), ("空间聚类", 8), ("地铁邻近", 9)]
    )
    return rf"""
\pdfbookmark[0]{{摘要}}{{abstract}}
\eyebrow{{课程项目报告}}
\reporttitle{{{TITLE}}}
{{\large 旅游信息分析应用\quad 课程选题 8}}\par\vspace{{3mm}}
\section*{{摘要}}
本项目以深圳为研究范围，比较公园、A级景区与社区地图旅游兴趣点的类型和地理分布，并将结果用于旅行规划。清洗流程汇合两个年份的公园名录与旅游景区评级记录，对开放地图点位执行空间聚类和最近地铁距离计算。分析结果通过 10 项图表展示。交互看板可筛选和定位旅游资源，以最近邻算法在本地编排多日行程，并在高德 Web 端地图中查询地点、附近餐饮及步行和驾车路线。

{stats}

\vspace{{2mm}}
\noindent\labeltext{{分析数据规模}}\par\smallskip
\noindent
\begin{{tabularx}}{{\textwidth}}{{@{{}}Xr@{{}}}}
\toprule
数据范围 & 记录数 \\
\midrule
两年官方公园名录 & {quality['park_rows_clean']:,} \\
A级旅游景区名录地点 & {quality['attraction_rows_clean']:,} \\
本地 OSM 旅游兴趣点 & {quality['poi_rows_clean']:,} \\
本地 OSM 地铁站点 & {quality['metro_point_rows']:,} \\
\bottomrule
\end{{tabularx}}

\vspace{{3mm}}
\note{{坐标覆盖　A级景区地点 {quality['attractions_geocoded']}/{quality['attraction_rows_clean']}；两年公园名录分别匹配 {quality['park_geocoded_by_year']['2024']} 条和 {quality['park_geocoded_by_year']['2025']} 条。}}
\note{{关键词　深圳旅游，资源分布，空间聚类，地铁邻近，交互式看板}}
"""


def figure_path(path):
    name = Path(path).name
    figure = Path("results/figures") / name
    if not (ROOT / figure).is_file():
        raise FileNotFoundError(figure)
    return figure.as_posix()


def analysis_page(item):
    i = int(item["id"])
    source = {
        1: "2025 年深圳市公园名录。",
        2: "2025 年深圳市公园名录。",
        3: "2024 和 2025 年深圳市公园名录。",
        4: "2025 年深圳市公园名录。",
        5: "深圳市 A 级旅游景区名录。",
        6: "深圳市公园名录和 A 级旅游景区名录。",
        7: "深圳市 A 级旅游景区名录与 OpenStreetMap。",
        8: "OpenStreetMap 深圳旅游兴趣点和行政区边界。",
        9: "OpenStreetMap 深圳旅游兴趣点和行政区边界。",
        10: "OpenStreetMap 深圳旅游兴趣点和地铁站点。",
    }[i]
    return rf"""
\clearpage
\pdfbookmark[1]{{{tex(item['title'])}}}{{analysis{i}}}
\eyebrow{{分析 {i:02d}}}
\pageheading{{{tex(item['title'])}}}
\labeltext{{分析目的}} {tex(item['question'])}

\labeltext{{计算方法}} {tex(item['method'])}

\begin{{Snippet}}
{item['code'].rstrip()}
\end{{Snippet}}
\begin{{center}}
\includegraphics[width=\textwidth,height=103mm,keepaspectratio]{{{figure_path(item['figure'])}}}\par
{{\small 图 {i}\quad {tex(item['title'])}}}
\end{{center}}
\labeltext{{结果解读}} {tex(item['finding'])}

\note{{数据来源　{source}}}
"""


def synthesis(summary):
    return rf"""
\clearpage
\pdfbookmark[0]{{综合展示与结论}}{{summary}}
\eyebrow{{综合展示}}
\pageheading{{行政区构成与旅游点位空间聚类}}
\begin{{center}}
\includegraphics[width=\textwidth,height=130mm,keepaspectratio]{{{figure_path(summary['overview'])}}}
\end{{center}}

\subsection*{{研究结论}}
公园名录反映两年登记规模与类别结构。地图兴趣点的聚集结果适合缩小候选范围，地铁直线距离适合初步筛选交通候选点。实际出行路线将在用户选定起点、终点和交通方式后查询。

\subsection*{{适用范围}}
公园名录的两次快照可受登记和类别调整影响。社区地图的标注覆盖随地区和类别而变，站点与旅游面状地点可能采用代表点。数据用于解释资源布局和出行选择，游客量、消费需求及服务质量需要独立数据验证。
"""


def references():
    links = "\n".join(rf"\item {tex(name)}\\\url{{{url}}}" for name, url in SOURCES)
    return rf"""
\clearpage
\eyebrow{{数据与接口出处}}
\pageheading{{查证链接}}
\begingroup\small
\setlength{{\parskip}}{{2pt}}
\begin{{enumerate}}
\setlength{{\itemsep}}{{3pt}}
\setlength{{\parsep}}{{0pt}}
{links}
\end{{enumerate}}
\endgroup
\note{{开放地图数据 © OpenStreetMap contributors。冻结版本、区域筛选和坐标来源见源码包的数据说明。}}
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cover", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    project_summary = json.loads((ROOT / "results/summary.json").read_text(encoding="utf-8"))
    items = project_summary["analyses"]
    if [item["id"] for item in items] != list(range(1, 11)):
        raise ValueError("需要依次生成完整的 10 项分析。")
    if len(PdfReader(args.cover).pages) != 1:
        raise ValueError("学校答题纸须为一页 PDF。")
    build = ROOT / ".build"
    build.mkdir(exist_ok=True)
    source = build / "report_body.tex"
    source.write_text("\n".join([PREAMBLE, overview(project_summary), DATA_METHODS,
                                  *(analysis_page(item) for item in items), synthesis(project_summary),
                                  APP_PAGE, references(), r"\end{document}"]), encoding="utf-8")
    engine = shutil.which("xelatex")
    if engine is None:
        raise RuntimeError("需要可用的 XeLaTeX 与 ctexart。")
    for _ in range(2):
        out = subprocess.run([engine, "-interaction=nonstopmode", "-halt-on-error", "-output-directory=.build",
                              source.relative_to(ROOT).as_posix()], cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        if out.returncode:
            raise RuntimeError(out.stdout.decode("utf-8", errors="replace")[-8000:])
    writer = PdfWriter()
    writer.append(args.cover, import_outline=False)
    writer.append(build / "report_body.pdf")
    writer.add_metadata({"/Title": TITLE, "/Subject": "旅游信息分析应用"})
    with args.output.open("wb") as dest:
        writer.write(dest)


if __name__ == "__main__":
    main()
