<p align="center">
  <img src="assets/grits-data-cubes.svg" width="313" alt="GRiTS Data Cubes">
</p>
<h1 align="center">GRiTS Agent</h1>
<p align="center">
  <strong>一次安装，按位置和时间查询多源遥感数据</strong><br>
  <em>Gridded Time Series · Python · CLI · MCP</em>
</p>
<p align="center">
  <a href="pyproject.toml"><img src="https://img.shields.io/badge/Python-3.12-3776AB?logo=python&amp;logoColor=white" width="95" alt="Python 3.12"></a>
  <a href="#ai-agent"><img src="https://img.shields.io/badge/MCP-read--only-117971" width="99" alt="MCP read-only"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-GRiTS%20NC-355977" width="113" alt="Noncommercial"></a>
</p>

<p align="center"><strong>简体中文</strong> · <a href="README.md">English</a></p>

<p align="center"><a href="#深圳湾多源时间序列">深圳湾</a> · <a href="#选择数据工具">12 个工具</a> · <a href="#快速开始">快速开始</a> · <a href="docs/REGIONS.zh-CN.md">区域建库</a><br><a href="#ai-agent">AI Agent</a> · <a href="docs/specification/README.zh-CN.md">规范</a> · <a href="docs/LICENSING.zh-CN.md">非商业许可</a></p>

🛰️ **找工具**　从 12 个独立维护的项目中选择产品，在同一条命令行里按需安装。<br>
📦 **查时序**　按坐标、矩形、行政区或多边形查询本地立方体。<br>
🔎 **七源建库**　先核对本地缺口和线上数据，再逐项确认传输上限。Agent 在本地建库，核验通过后自动登记。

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

```mermaid
flowchart TD
    A["AI 助手"] -->|"只读 MCP"| G["GRiTS Agent"]
    B["Python 或命令行"] --> G
    G --> P["已验证的版本清单"]
    G --> Q["点或区域 · 日期 · 变量"]
    P -. "按需安装或更新" .-> R["各数据源工具"]
    R --> C["点位、原生格网与区域子集"]
    Q --> F["格网与质量检查"]
    F --> D["本地空时段"]
    D -. "按需联网" .-> O["目录查询与数据量估算"]
    O -. "确认任务与限额" .-> R
    C -->|"核验并登记"| L[("本地时序立方体")]
    L -->|"按格网读取"| F
    F --> V["按源返回时序"]
    V --> M["比较共同合格的 UTC 月份"]
    classDef hub fill:#ffede0,stroke:#d96916,color:#5b2d00,stroke-width:2px
    classDef read fill:#e6f5f4,stroke:#14857d,color:#114640
    classDef build fill:#eaf2fc,stroke:#426ba6,color:#172f56
    class G,O hub
    class Q,F,V,M,D read
    class P,R,L,C build
```

**统一入口，独立发版。** 每个工具仍在自己的仓库维护，Agent 通过[版本清单](src/grits_agent/versions.json)选用已验证的提交。虚线表示需要用户确认的步骤。MCP 可以展示计划，用户在命令行或 Python 中确认单项任务及限额。核验通过的新库与原有归档可一起查询。

| 任务 | 当前能力 |
| --- | --- |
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

建议使用独立的 Python 3.12 环境。基础客户端没有第三方运行时依赖。首次安装需要联网，下面的查询和安装预览均可离线运行。

```sh
python -m pip install "grits-data-cubes-agent @ https://github.com/ottoKae/GRiTS_Data_Cubes_Agent/archive/refs/heads/main.zip"
grits shenzhen
grits tools temperature
grits install --profile optical
```

最后一条命令只预览安装方案。需要安装某个工具并检查帮助时，再手动执行以下命令。数据访问、额度和订单由各工具管理。

```sh
grits install hls --apply
grits run hls -- --help
```

## 脚本示例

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

**先预览一天的数据。** 可以新建空工作区，也可以沿用已有登记的工作区。下面的查询会向公开目录发送坐标或所在格网、产品和待查时段，只读取元数据。

```sh
grits init study
grits --workspace study query --lon 113.971149 --lat 22.527422 --start 2025-11-14 --end 2025-11-15 --variables ntl.a2 s3.lst era5.t2m --online --build
```

逐项核对空间范围。夜光取 10° 瓦片，S3 按 1° 单元建库，ERA5 取逐小时子集。ERA5 的全球文件大小仅供参考。[核对限额并确认单项建库](docs/USAGE.zh-CN.md#自动建库与登记)

**同一坐标，七源联合规划。** S1、HLS 需要完整的 UTC 日历月，S2、Landsat 保留逐景时间。示例指定了瓦片和 S1 轨道。

```sh
grits --workspace study query --lon 113.971149 --lat 22.527422 --start 2025-11-01 --end 2025-12-01 --variables s1.vv s1.vh s2.ndvi hls.ndvi landsat.red landsat.ndvi ntl.a2 s3.lst era5.t2m --tile 49QHE --track 49QHE_ASCENDING_TK11 --online --build
```

任务返回 `status=registered` 后，去掉 `--online --build` 即可离线查时序。用 `--compare` 比较共同合格的月份。未通过质控的记录保留空值。[点位质控规则](docs/USAGE.zh-CN.md#point-cube) · [从已有下载离线建库](docs/USAGE.zh-CN.md#自动建库与登记)

## AI Agent

可以向支持 MCP 的助手提问，*“深圳湾案例中，HLS 比 S2 多覆盖了几个月？请列出共同覆盖和缺口。”* 助手调用 `shenzhen_coverage` 实时复算，得到 **HLS 新增 31 个月**、共同合格 53 个月、两者均未合格 19 个月。

```sh
python -m pip install "grits-data-cubes-agent[agent] @ https://github.com/ottoKae/GRiTS_Data_Cubes_Agent/archive/refs/heads/main.zip"
codex mcp add grits -- grits mcp
```

AI 客户端负责理解问题，GRiTS 提供只读工具和查询提示词。[联网规划](docs/AGENT.zh-CN.md#在线检索)需单独开启。默认只开放随包附带的产品信息、公开合格标记和模拟案例。请让客户端能在 PATH 中找到该环境，或[配置解释器绝对路径](docs/AGENT.zh-CN.md)。[Codex 技能](.agents/skills/grits-agent/SKILL.md) 若显式连接了工作区，还可问“按已保存的 bay 边界，先列出各来源的有效像元和覆盖情况”。

## 文档与引用

[本地查询](docs/USAGE.zh-CN.md) · [AI 接入](docs/AGENT.zh-CN.md) · [数据规范](docs/specification/README.zh-CN.md) · [引用](CITATION.cff) · [版本记录](CHANGELOG.md) · [安全说明](SECURITY.md)

按 [GRiTS 非商业软件许可 1.0](LICENSE)，独立非商业科研、教学和个人学习可以免费使用。**禁止商用及有偿交付。** 历史授权和第三方条款继续有效，数据来源请分别引用。[许可说明](docs/LICENSING.zh-CN.md) · [署名](NOTICE.md)
