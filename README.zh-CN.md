<p align="center">
  <img src="assets/grits-data-cubes.svg" width="313" alt="GRiTS Data Cubes">
</p>
<h1 align="center">GRiTS Agent</h1>
<p align="center">
  <strong>在本地获取和分析多源遥感时间序列</strong><br>
  <em>面向智能体设计，保留独立运行能力。</em>
</p>
<p align="center">
  <a href="pyproject.toml"><img src="https://img.shields.io/badge/Python-3.12-3776AB?logo=python&amp;logoColor=white" width="95" alt="Python 3.12"></a>
  <a href="#ai-agent"><img src="https://img.shields.io/badge/MCP-read--only-117971" width="99" alt="MCP read-only"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-GRiTS%20NC-355977" width="113" alt="Noncommercial"></a>
</p>

<p align="center"><strong>简体中文</strong> · <a href="README.md">English</a></p>

<p align="center"><a href="#深圳湾多源时间序列">深圳湾</a> · <a href="#六项核心技术">核心技术</a> · <a href="#三种使用方式">用法</a> · <a href="#选择数据工具">工具</a> · <a href="#快速开始">快速开始</a><br><a href="docs/PROJECTS.zh-CN.md">Explorer</a> · <a href="docs/REGIONS.zh-CN.md">区域</a> · <a href="#ai-agent">AI Agent</a> · <a href="docs/specification/README.zh-CN.md">规范</a> · <a href="docs/LICENSING.zh-CN.md">许可</a></p>

🤖 **用一句话查时序。** 告诉 AI 助手地点、时段和变量，查询已授权的本地数据，或开启在线检索来规划下载。<br>
🛰️ **在本地建库。** 在 [Explorer](docs/PROJECTS.zh-CN.md#交互式-explorer)、Python 或命令行确认任务和下载上限，按需从 7 类来源获取数据。<br>
📈 **快速分析变化。** 按点位、矩形、行政区或多边形提取时序，核对质量，导出 CSV。全流程都可独立于 AI 运行。

## 深圳湾多源时间序列

**12 个工具看深圳湾。** Landsat 记录了 1973 至 2025 年间的岸线变化。沿着图中的十字往下看，2017–2025 年的 108 个月里，S2 样本有 58 个月通过筛选，HLS 又覆盖了 31 个月。两者合计有 **89 个月**可读到 NDVI。

<p align="center">
  <a href="assets/shenzhen-series.zh-CN.png">
    <picture>
      <source media="(max-width: 600px)" srcset="assets/shenzhen-series-mobile.zh-CN.png">
      <img src="assets/shenzhen-series.zh-CN.png" width="100%" alt="深圳湾 Landsat 岸线与八组跨年时序。S2 和 HLS 合计覆盖 89 个月。下方列出 23 景 PlanetScope 选片、GEDI 与 ATL08 观测日。图幅内没有匹配的 PhenoCam 站点。">
    </picture>
  </a>
</p>

**图例**　十字标记 270 米见方样区。两行 NDVI 使用同一刻度，分别统计。HLS 也使用 Sentinel-2 影像。末四行在各自格网上取每月 1–5 日的数据。轴下的叉号表示未通过筛选，空心圆表示样本无记录。

**覆盖核查**　11 个工具提供了观测值、再分析数据或样本统计。下方按月列出 2025 年的 PlanetScope 选景数和 2021 年的激光雷达观测天数。PhenoCam 在 15.36 公里图幅内没有匹配站点。

[12 项核对结果](docs/SHENZHEN.zh-CN.md) · [样区三图对照](docs/SHENZHEN.zh-CN.md#固定样区的三种时间尺度) · [离线 Notebook](examples/shenzhen_bay.ipynb) · [查看大图](assets/shenzhen-series.zh-CN.png)

USGS Landsat、NASA OPERA、HLS、Black Marble 和激光雷达产品，Planet Labs 选景与 PhenoCam Network 站点目录。图中使用经处理的 Copernicus Sentinel 2017–2025 年数据与 Copernicus 气候变化服务信息。AlphaEarth Foundations 卫星嵌入数据由 Google 与 Google DeepMind 制作。[来源与署名](docs/SHENZHEN.zh-CN.md#署名)

## GRiTS Agent 如何工作

### 为什么要做 GRiTS

在地图上框选深圳湾很直观。要追踪同一片区域九年的植被变化，还得反复查找影像、定位像元、筛除云和无效观测。换一套数据或请同事复算时，这些选择都得有据可查。

GRiTS（Gridded Time Series）按格网和时间组织同一位置的历次观测。研究人员可以在地图上检查结果，脚本和智能体可以直接读取带有单位、质量标志和来源的记录，无需模拟鼠标操作。

### 六项核心技术

1. **按需数据传输**　先查本地缺口，再按需检索在线目录。S1、S2、HLS 和 Landsat 可以按块读取云优化 GeoTIFF（COG），夜光产品按瓦片下载。
2. **分块计算**　按产品把研究区和时段拆成任务。中断后可以[复用已核验的分块](docs/PROJECTS.zh-CN.md#续建更新与复核)，继续处理剩余部分。
3. **内存管理**　限制单次读取的格元数和逐月合成时堆叠的样本数。超限时提示拆分任务，避免一次载入整段影像。
4. **格网化时序组织**　同一个研究区在各产品的[参考格网](#数据立方体结构)上分别取样。区域立方体按 `time × y × x` 组织数据，保留各自的空间尺度和时间标签。
5. **质量控制**　分别记录观测覆盖和有效性，区分未覆盖、未通过质控和有效零值。[查看深圳湾的筛选规则](#数据质量与时间序列)
6. **元数据管理**　[区域索引](docs/REGIONS.zh-CN.md#打开建库结果)用 Parquet 记录变量、格网和时间在 Zarr v3 中的位置，结合单位、来源和校验信息追溯结果。

### 三种使用方式

| 设计维度 | 🖥️ Human | 🐍 Pro&shy;gram&shy;ming | 🤖 AI Agent |
| --- | --- | --- | --- |
| 使用入口 | [Ex&shy;plorer](docs/PROJECTS.zh-CN.md#交互式-explorer) | [Python](#脚本示例) / [CLI](#快速开始) | 自然语言、[MCP](#ai-agent) |
| 主要优势 | 直观交互 | 精确控制、批量处理 | 理解需求、辅助规划 |
| 典型任务 | 地图框选、时序浏览 | 批量建库、科研实验 | 数据发现、覆盖查询 |
| 依赖 LLM | 否 | 否 | 是 |
| 底层数据 | 共享 | 共享 | 按授权访问 |

在 Explorer 框选研究区，再用 Python 批量提取时序，全程都不需要大语言模型（LLM）。授权后，AI 助手可通过只读 MCP 查询同一项目的覆盖与质量。下载仍由用户确认。

### 从项目到本地立方体

```mermaid
flowchart TD
    U["Explorer · Python · 命令行"] --> P["GRiTS Project<br/>project.yaml"]
    P --> F["检查本地覆盖与质量"]
    F --> B["本地建库或增量更新"]
    F -. "主动联网" .-> O["目录检索与估算"]
    O -. "确认任务与上限" .-> R["独立产品工具<br/>下载与建库"]
    B --> L[("已核验的本地立方体<br/>Zarr v3 · Parquet")]
    R --> L
    L --> Q["按格网和时间读取"]
    Q --> E["Explorer<br/>地图与时序"]
    Q --> V["Python · CSV"]
    A["可选 AI 助手"] -->|"只读 MCP"| Q
    classDef hub fill:#ffede0,stroke:#d96916,color:#5b2d00,stroke-width:2px
    classDef read fill:#e6f5f4,stroke:#14857d,color:#114640
    classDef build fill:#eaf2fc,stroke:#426ba6,color:#172f56
    class P,E hub
    class U,F,Q,V read
    class O,R,B,L,A build
```

**一个项目，多个独立工具。** 在 `project.yaml` 中保存研究区、UTC 时段、变量和预算。图中两条虚线分别表示选择联网检索和确认数据传输。12 个工具各自维护，按需安装，客户端按[已测版本](src/grits_agent/versions.json)调用。

| 任务 | 当前能力 |
| --- | --- |
| [管理项目](docs/PROJECTS.zh-CN.md) | 保存区域，管理累计预算，按核验结果断点续建，在本地浏览器查看地图并导出时序 |
| 管理工具 | 12 个工具、7 组任务组合，各用独立环境。运行 `grits update` [预览更新](docs/USAGE.zh-CN.md#更新已安装的工具) |
| 检查缺口 | 对 19 个变量[核对本地库存](docs/USAGE.zh-CN.md#规划待检索时段)，按需[在线检索空时段](docs/USAGE.zh-CN.md#在线检索) |
| [建立区域时序](docs/REGIONS.zh-CN.md) | 7 类来源共用一条边界，分别保留各自格网。按时间和格网读取有效像元数、中位数和质量掩膜 |
| 建立点位时序 | [S1、S2、HLS、Landsat](docs/USAGE.zh-CN.md#point-cube) 按原生像元建库，科学波段与质量层共用单项上限。按原坐标读取 Zarr v3 时序 |
| 建立格网归档 | [NTL、S3、ERA5](docs/USAGE.zh-CN.md#自动建库与登记) 调用各自工具写入 Zarr v3 和 Parquet，核验后自动登记。可继续查询覆盖范围内的其他格点 |
| 复算深圳湾案例 | S2 和 HLS 各 108 个月的合格标记，无需账户、影像和 AI 模型 |
| 直接读取 8 类归档 | S1 的 VV/VH、配对 SCL 的 S2 NDVI、HLS NDVI、S5P OFFL 对流层 NO₂、Landsat 红光与 NDVI、夜光 A1–A4 辐亮度、S3 地表温度、ERA5 逐小时近地面变量 |
| 接入其他时序 | 登记一份[小型表格](docs/USAGE.zh-CN.md#接入表格)，声明单位、空间范围、有效数量和日期 |

[审核工具更新](docs/specification/README.zh-CN.md#审核工具更新) · [新增工具](docs/specification/README.zh-CN.md#新增独立工具) · [原 S1/S2 读取器存档](https://github.com/ottoKae/GRiTS-Resolver)

## 选择数据工具

12 个项目可独立使用。先选观测量，再看时间粒度、格网和获取条件。点击名称进入对应项目的中文说明。

[数据立方体规范 v0.1 草案](docs/specification/README.zh-CN.md) · [机器可读目录](src/grits_agent/tools.json)

[地表影像](#地表影像) · [温度与环境](#温度与环境) · [物候、高度与嵌入](#物候高度与嵌入)

### 地表影像

| 任务与工具 | 数据、格网与获取方式 |
| --- | --- |
| [S1-GRiTS](https://github.com/ottoKae/S1-GRiTS/blob/main/README.zh-CN.md)<br>雷达观测 | OPERA RTC-S1 按 MGRS 瓦片和轨道组织，读取单景或月合成 VV、VH。ASF 公开获取，Zarr 归档。 |
| [S2-GRiTS](https://github.com/ottoKae/S2-GRiTS/blob/main/README.zh-CN.md)<br>多光谱单景 | Sentinel-2 L2A 按 MGRS 瓦片组织。10、20、60 m 各层分别写入 Zarr，保留 SCL。Earth Search 免登录。 |
| [LandSat-GRiTS](https://github.com/ottoKae/LandSat-GRiTS/blob/main/README.zh-CN.md)<br>跨年代对照 | 按 MGRS 范围归档 Landsat 逐景 Zarr。区分 60 m MSS L1 与 30 m 多光谱 L2。可用 Planetary Computer，部分 AWS 路线按请求计费。 |
| [HLS-GRiTS](https://github.com/ottoKae/HLS-GRiTS/blob/main/README.zh-CN.md)<br>光学协调 | NASA HLS 将 Landsat L30 和 Sentinel-2 S30 协调到 30 m。按 MGRS 瓦片查看单景或月合成，输出 GeoTIFF、Zarr。需 Earthdata Login。 |
| [PS-GRiTS](https://github.com/ottoKae/PS-GRiTS/blob/main/README.md)<br>PlanetScope | PSScene 按景保存 TIFF，Basemap 按期和原生 Quad 建库。在线检索需 Planet 账户与 API 密钥，下载受授权和额度限制。 |

### 温度与环境

| 任务与工具 | 数据、格网与获取方式 |
| --- | --- |
| [S3-GRiTS](https://github.com/ottoKae/S3-GRiTS/blob/main/README.zh-CN.md)<br>地表温度 | Sentinel-3 SLSTR 约 1 km 条带按过境保存。原生记录进 Parquet，0.01° 目标格进 Zarr。可从 Planetary Computer 匿名取件。 |
| [ERA5-GRiTS](https://github.com/ottoKae/ERA5-GRiTS/blob/main/README.md)<br>逐小时气象 | NSF NCAR GDEX 的 ERA5 再分析。保留 0.25° 格点，按 UTC 小时读取 2 m 气温、风场等，Zarr 归档。无需 CDS 账户。 |
| [NTL-GRiTS](https://github.com/ottoKae/NTL-GRiTS/blob/main/README.zh-CN.md)<br>夜间灯光 | NASA Black Marble A1–A4 按原生 15″ 格网保存到 Zarr。区分日观测、日校正、月合成和年合成。下载需 Earthdata Login。 |
| [S5P-GRiTS](https://github.com/ottoKae/S5P-GRiTS/blob/main/README.zh-CN.md)<br>大气成分与云 | Sentinel-5P L3 按过境写入 Zarr，在 1° 窗口内以 0.01° 采样。可取 NO₂、SO₂、CO、吸收性气溶胶指数和云分数。需获授权的 Earth Engine 项目。 |

### 物候、高度与嵌入

| 任务与工具 | 数据、格网与获取方式 |
| --- | --- |
| [PhenoCam-GRiTS](https://github.com/ottoKae/PhenoCam-GRiTS/blob/main/README.zh-CN.md)<br>地面物候 | 按站点、相机视场和 ROI 读取逐日绿度表，关联照片与掩膜。Network 免登录，ORNL 的受保护文件需 Earthdata Login。 |
| [LiDAR-GRiTS](https://github.com/ottoKae/LiDAR-GRiTS/blob/main/README.zh-CN.md)<br>冠层与地形 | 用 MGRS 选区，按年将 GEDI 足迹、ATL08 沿轨分段、GLAS 观测点分别存入 GeoParquet。CMR 公开检索，下载需 Earthdata Login。 |
| [AEF-GRiTS](https://github.com/ottoKae/AEF-GRiTS/blob/main/README.zh-CN.md)<br>地表特征 | Google Satellite Embedding V1 每年每个原生 UTM 10 m 像元有 64 个分量。点存 Parquet，格网存 Zarr 或 GeoTIFF。在线获取需获授权的 Earth Engine 项目。 |

## 数据立方体结构

一条栅格观测由时间标签和参考格网上的行列位置确定，轨道、波段等维度随产品保留。站点、激光足迹和气象节点使用各自的观测几何。同一个坐标可以选取多源观测，实际覆盖面积仍有差异。

| 格网参考 | 深圳湾中心点对应的空间范围 | 时间标签 |
| --- | --- | --- |
| S1 · MGRS 49QHE，升轨 11 | 30 米格网，9 × 9 像元 | 历月 |
| S2 · 同一 MGRS 样区 | 10 米格网，27 × 27 像元，SCL 为 20 米 | UTC 逐景 |
| HLS · 同一方形样区 | 30 米格网，9 × 9 像元 | 案例按景统计，原生读取器按月读取 |
| S5P · 0.01° L3 格网 | 包含中心点的一个格元 | UTC 逐次过境 |
| Landsat · MGRS 49QHE | L2 为 30 米，MSS L1 为 60 米 | 逐景，MSS 红光 DN 单列 |
| 夜光 · Black Marble 15″ 原生格网 | h29v06，第 1793 行、第 953 列，从 0 编号 | A1/A2 按日、A3 按月、A4 按年 |
| S3 · SLSTR 0.01° 目标格网 | 东经 113.97–113.98°，北纬 22.52–22.53° | 按过境开始时间，保留昼夜标记 |
| ERA5 · 0.25° 格网 | 最近格点为东经 114°、北纬 22.5° | UTC 逐小时 |

**区域的目标格网沿用各来源的参考格网。** 同一边界会选出不同数量的像元中心或气象节点。每个格网分别存储 `time × y × x` 数据和掩膜，Parquet 索引指向对应的 Zarr v3 分组和时间位置。

## 数据质量与时间序列

深圳湾光学样区每景至少有 80% 的像元通过相应的质量筛选才计入。S2 需要 729 个像元中的至少 584 个，HLS 需要 81 个中的至少 65 个。公开月历统计每月至少有一景合格的月份。HLS 月度立方体另有合成规则，结果可能不同。

缺少输入、当期无记录、已有记录但未通过质控分开报告。有效零值保留为零。同月合格不代表同日观测，S2 与 HLS 还可能共享原始影像。[样本与质控口径](docs/SHENZHEN.zh-CN.md)

## 快速开始

**打开五年时序演示。** 建议新建 Python 3.12 环境。安装 `regions` 扩展后，演示可离线运行，无需大模型、MCP 服务或数据账户。

```sh
python -m pip install "grits-data-cubes-agent[regions] @ https://github.com/ottoKae/GRiTS_Data_Cubes_Agent/archive/refs/heads/main.zip"
grits project demo field
grits explorer --catalog-root field --lang zh
```

在**本机数据**里播放五年**模拟观测**，切换格网或导出时间序列。在**下载数据**里框选范围或载入 GeoJSON，查询在线目录，确认任务和限额后建库。[Explorer 设置与数据访问](docs/PROJECTS.zh-CN.md#交互式-explorer)

运行 `grits explore field --lang zh` 可生成独立离线快照，运行 `grits shenzhen` 可复算已发布的深圳湾月度合格标记。

**创建自己的项目。** 下面以深圳湾小矩形为例，保存边界、UTC 时段和 100 MiB 累计上限，然后离线检查库存。

```sh
grits project init bay --bbox 113.9702 22.5269 113.9723 22.5280 --start 2025-11-01 --end 2025-12-01 --sources s2 hls --tile 49QHE --budget-mib 100
grits project plan bay
```

**不用 AI 也能下载。** 确认可以向公共目录服务发送检索范围、日期和产品后，运行 `grits project plan bay --online` 查看元数据。按[下载指南](docs/PROJECTS.zh-CN.md#用程序下载数据)安装所选工具，用命令行或 Python 确认任务及限额。数据源的账户和使用要求仍然适用。

## 脚本示例

**用普通 Python 读演示项目。** 在 `field` 上一级目录运行。每行保留原始单位、格网标识、有效与覆盖数量，未通过的观测值为空。

```python
from grits_agent import Project

project = Project("field")
print(project.status()["series"]["s2.ndvi"])
rows = project.series("s2.ndvi")
print(rows[0]["stamp"], rows[0]["value"], rows[0]["valid"])
```

**模拟结果**　60 个月中，55 个月通过质控，3 个月未通过，2 个月没有记录。因此 `rows` 有 58 条记录，其中 3 条的 `value` 为 `None`。

[Python 下载脚本](examples/project_download.py) · [复用归档、更新项目与导出结果](docs/PROJECTS.zh-CN.md)

**复算深圳湾覆盖月份**。[公开标记表](src/grits_agent/shenzhen.csv)仅包含月份和两组是否合格的标记。

```python
from grits_agent import GRiTS

client = GRiTS()
counts = client.shenzhen()
print(counts["both"], counts["s2_only"], counts["hls_only"], counts["neither"])
# 53 5 31 19
print(counts["any_pass"], counts["expected"])
# 89 108
```

**一个坐标查四条时序。** [登记自己的本地立方体](docs/USAGE.zh-CN.md#一个坐标查四个来源)后，可同时查看 Landsat 植被指数、夜光、地表温度和 2 米气温。命令沿用深圳湾的坐标，安装包中该地点的实测数据仅含上面的两组月度合格标记。

```sh
grits --workspace cubes query --lon 113.971149 --lat 22.527422 --start 2025-12-01 --end 2026-01-01 --variables landsat.ndvi ntl.a2 s3.lst era5.t2m --coverage
```

查询包含 12 月 1 日，不含下一年 1 月 1 日。把 `--coverage` 换成 `--plan` 检查缺口，换成 `--compare` 对比共同合格的月份，去掉它则查看逐条记录。省略 `--variables` 及其变量列表可查询全部已登记变量。[对照 S2 和 HLS](docs/USAGE.zh-CN.md#原生格网)

**一个区域查三类来源。** 安装 [`regions` 扩展](docs/REGIONS.zh-CN.md) 后，在新工作区试运行下面的离线计划。边界按西、南、东、北输入。

```sh
grits init districts
grits --workspace districts region add bay --bbox 113.96 22.49 114.01 22.54
grits --workspace districts query --region bay --start 2025-11-14 --end 2025-11-15 --variables ntl.a2 s3.lst era5.t2m --plan
```

此范围内有 144 个夜光像元中心、25 个 S3 格元中心和 1 个 ERA5 节点。这些是格网计数，观测是否存在、是否合格需另查。[选行政区、用 GeoJSON 建库并打开结果](docs/REGIONS.zh-CN.md)

更多用法见[点位建库](docs/USAGE.zh-CN.md)与[原生格网下载](docs/REGIONS.zh-CN.md)。

## AI Agent

可选模块。安装 `agent` 扩展后可使用自然语言查询。显式接入项目后可调用 `project_status`。下载由用户在 Explorer、Python 或命令行中确认，MCP 保持只读。

可以向支持 MCP 的助手提问，*“深圳湾案例中，除了 S2 已经合格的月份，HLS 又补充了几个月？两者共同合格和均未合格的月份各有多少？”* 助手调用 `shenzhen_coverage` 复算公开标记，得到 **HLS 新增 31 个月**、共同合格 53 个月、两者均未合格 19 个月。

```sh
python -m pip install "grits-data-cubes-agent[agent] @ https://github.com/ottoKae/GRiTS_Data_Cubes_Agent/archive/refs/heads/main.zip"
codex mcp add grits -- grits mcp
```

AI 客户端负责理解问题，GRiTS 提供只读工具和查询提示词。默认只开放随包附带的产品信息、公开合格标记和模拟案例。[联网规划](docs/AGENT.zh-CN.md#在线检索)需单独开启。显式连接工作区后，还可问“按已保存的 bay 边界，列出各来源的有效像元数和覆盖情况”。

[配置客户端与解释器路径](docs/AGENT.zh-CN.md) · [Codex 技能](.agents/skills/grits-agent/SKILL.md)

## 文档与引用

[本地查询](docs/USAGE.zh-CN.md) · [AI 接入](docs/AGENT.zh-CN.md) · [数据规范](docs/specification/README.zh-CN.md) · [引用](CITATION.cff) · [版本记录](CHANGELOG.md) · [安全说明](SECURITY.md)

按 [GRiTS 非商业软件许可 1.0](LICENSE)，独立非商业科研、教学和个人学习可以免费使用。**禁止商用及有偿交付。** 历史授权和第三方条款继续有效，数据来源请分别引用。[许可说明](docs/LICENSING.zh-CN.md) · [署名](NOTICE.md)
