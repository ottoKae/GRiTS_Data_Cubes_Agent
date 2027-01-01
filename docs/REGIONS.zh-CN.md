# 区域建库

[首页](../README.zh-CN.md) · [English](REGIONS.md) · [登记本地数据](USAGE.zh-CN.md#原生格网) · [AI 接入](AGENT.zh-CN.md) · [项目与 Explorer](PROJECTS.zh-CN.md)

同一条边界在一套格网上可能包含数百个像元，在另一套格网上可能连一个节点都选不到。GRiTS 让各来源共用 WGS84 边界，分别保留空间位置、单位、UTC 时间标签和质量掩膜。

## 先做一次离线规划

建议新建 Python 3.12 环境。保存边界、在空工作区规划和打开区域库，只需安装 `regions`。若要读取七类本地归档，将下面的 `[regions]` 换成 `[regions,native,landsat,ntl,s3]`。已有源码时可在仓库根目录执行 `python -m pip install ".[regions,native,landsat,ntl,s3]"`。安装需要联网，规划可以离线运行。

```sh
python -m pip install "grits-data-cubes-agent[regions] @ https://github.com/ottoKae/GRiTS_Data_Cubes_Agent/archive/refs/heads/main.zip"
grits init districts
grits --workspace districts region add bay --bbox 113.96 22.49 114.01 22.54
grits --workspace districts query --region bay --start 2025-11-14 --end 2025-11-15 --variables ntl.a2 s3.lst era5.t2m --plan
```

深圳湾这个矩形里，`target_centres` 对夜光为 144，对 S3 为 25，分属两个 1° 格网，对 ERA5 为 1。这些数字来自边界和格网几何关系。空工作区会报告 `missing_input` 和 `remote_checked=false`。示例查询 UTC 11 月 14 日，结束日 11 月 15 日不计入。

## 选矩形、行政区或多边形

每次查询选择 `--bbox 西 南 东 北`、`--geojson 文件` 或已经保存的 `--region 名称` 之一。下面的文件名、属性字段和取值请按自己的本地边界替换。

```sh
grits --workspace districts region add zone --geojson boundary.geojson
grits --workspace districts region add district --geojson districts.geojson --field code --admin 440305
grits --workspace districts region list
```

* 使用不超过 32 MiB 的 UTF-8 GeoJSON，坐标为 WGS84 经度、纬度。可传 Polygon、MultiPolygon、Feature 或 FeatureCollection。环必须闭合，保留孔洞和离岛。没有指定筛选条件时合并所有面。
* `--admin` 按字符串或整数属性精确匹配一条记录，默认查找 `name` 字段。同名行政区请用唯一代码。边界文件及其版本由使用者提供，程序不会在线猜测地名。边界变更时另存新名称。程序会丢弃原始属性，请另存来源说明和许可。
* 在 Python 中用 `db.bbox(west, south, east, north)` 或 `db.geojson(path_or_dict, field="code", admin="440305")` 选区，再用 `db.add_region(name, geometry)` 保存。`db.region(name)` 读回边界。名称是本地别名，区域编号来自规范化后的几何形状，包含孔洞。
* 跨越日期变更线或跨度超过 180° 时先拆分范围。点位窗口、单点库、站点表格、S5P 轨道和深圳湾公开的月度标记不能用来生成区域栅格。

## 从已有归档建库

先安装对应的[原生读取器](USAGE.zh-CN.md#原生格网)。把大写路径替换为实际位置，仅登记已有来源。S2 还要登记匹配的 SCL 质量归档。原始文件保留在原处。

```sh
grits --workspace districts catalog add ntl A2_BATCH
grits --workspace districts catalog add s3 SLSTR_BATCH
grits --workspace districts catalog add era5 ERA5_ROOT
```

```sh
grits --workspace districts query --region bay --start 2025-11-14 --end 2025-11-15 --variables ntl.a2 s3.lst era5.t2m --coverage
grits --workspace districts query --region bay --start 2025-11-14 --end 2025-11-15 --variables ntl.a2 s3.lst era5.t2m --build
grits --workspace districts query --region bay --start 2025-11-14 --end 2025-11-15 --variables ntl.a2 s3.lst era5.t2m
grits --workspace districts catalog list
```

`--coverage` 查看覆盖。单独使用 `--build` 会离线提取选区并建库，Python 接口为 `db.build_region(area, start, end, variables)`。没有可登记的时间标签时返回 `no_data`。即使整批已登记，仍要查看 `series` 中每个变量的状态。质控未通过的观测保留时间与掩膜。

GRiTS 把各源格网中心转为 WGS84 坐标，选取面内及边界上的中心点。各来源保持原分辨率，按像元中心等权统计，不按面积或相交比例加权。用 `grids[grid_id].scope` 判断该网格包含完整选区（`region`）还是仅与选区部分相交（`grid_intersection`）。

| 来源 | 区域时序和质控 |
| --- | --- |
| S1 | 每次选择一个瓦片和一条轨道。按月读取成对的 VV/VH，单位为 dB。在线 RTC 各条带需原生格网对齐，先对线性功率取中位数，再转为 dB。 |
| S2 | 逐景计算 10 米 NDVI。按光谱像元中心选取 20 米 SCL 类别，允许 4、5、6 类。 |
| HLS | 月度 30 米 NDVI。检查有效观测数和来源标志。在线合成至少需要三对通过筛选的观测。 |
| Landsat | Collection 2 逐景检查像元及饱和标志。L2 的 30 米红光和 NDVI 与 MSS L1 的 60 米红光 DN 分开。 |
| 夜光 | Black Marble 的 15″ 格网。A1、A2 按日，A3 按月，A4 按年。使用对应产品的质控规则和时间边界。 |
| S3 | 按生产工具的 0.01° 格网读取 SLSTR 地表温度，单位为 K。各次过境、白天与夜间分开，保留未覆盖及未通过质控的记录。 |
| ERA5 | 在 0.25° 节点上读取逐小时近地面变量，另计缺失小时。小区域内可能没有节点，即使按点查询能找到近邻。 |

每条记录中的 `total` 是该网格在选区内的中心总数，`covered` 是观测足迹及对应昼夜阶段覆盖的数量，`valid` 是通过质控的数量。只有 `5 × valid ≥ 4 × total` 时才返回有效值的中位数。举例来说，10 个中心里 8 个有效就能出值，7 个有效则返回 `null`。有效零值保留为零。跨网格时分别报告结果，不对各网格中位数再求平均。`--compare` 统计各源至少有一条合格记录的共同月份，无法据此推断全区覆盖或同日观测。

## 打开建库结果

每批核验通过的结果写入 `.grits/areas/JOB_ID/`。`registration.json` 保存区域编号和校验信息。`catalog.parquet` 把变量、UTC 标签和格网对应到 Zarr v3 的 `group` 和从 0 编号的 `index`。组内 `value`、`valid`、`covered` 的维度为 `(time, y, x)`，另存 `inside(y, x)`、坐标与来源信息。无效值为 NaN。完成前面的示例建库后即可运行下列脚本。

```python
from pathlib import Path
import pyarrow.parquet as pq
import xarray as xr
from grits_agent import GRiTS

db = GRiTS("districts")
area = db.region("bay")
args = area, "2025-11-14", "2025-11-15", ["ntl.a2", "s3.lst", "era5.t2m"]
region_id = db.coverage(*args)["aoi"]["region_id"]
for entry in db.inventory().get("regional_batches", []):
    if entry["region_id"] != region_id:
        continue
    root = Path("districts/.grits/areas") / entry["job_id"]
    rows = pq.read_table(root / "catalog.parquet").to_pylist()
    for row in rows:
        if row["variable"] not in args[3] or not args[1] <= row["date"] < args[2]:
            continue
        with xr.open_zarr(root / "cube.zarr", group=row["group"],
                          consolidated=False, chunks=None) as ds:
            layer = ds.isel(time=row["index"])
            assert int(layer.valid.sum()) == row["valid"]
            print(row["variable"], row["date"], row["value"], row["unit"],
                  row["valid"], row["total"], ds.attrs["grid"]["crs"])
```

查询时复用对应边界已经登记的结果，其他时段继续读取原生归档。完全相同的离线批次可以重跑。更新时选择新增日期或变量，冲突记录会被拒绝。不同处理版本建议使用独立工作区。区域库、点位库与表格分别管理。

## 预览并确认一项下载

使用前先阅读[位置披露和传输说明](../SECURITY.md)。检索可能向外部目录发送外接矩形或格网位置、日期和产品。多边形顶点清单和行政区属性留在本机。`--online` 单独使用仅预览目录元数据，加上 `--build` 才会生成可供确认的区域建库任务。

```sh
grits --workspace districts query --region bay --start 2025-11-14 --end 2025-11-15 --variables ntl.a2 s3.lst era5.t2m --online --build
```

核对候选数量、瓦片和轨道、参考大小及限额，按[原生工具安装步骤](USAGE.zh-CN.md#自动建库与登记)准备所需环境。把 `JOB_ID` 换成刚审核的一项任务编号，把 `MIB` 换成批准的正整数限额。每次登记后重新规划。外接矩形相同但多边形变化，也需要重新核对任务。

```sh
grits --workspace districts query --region bay --start 2025-11-14 --end 2025-11-15 --variables ntl.a2 s3.lst era5.t2m --online --build --confirm JOB_ID --max-mib MIB
```

* S1、S2、HLS、Landsat 在上限内按块读取 COG。外接矩形可能检索到多边形以外的影像，统计只使用选区内的中心。S1 和 HLS 须按完整 UTC 历月建库。按提示指定 `--tile` 和 `--track`。
* 夜光下载对应瓦片的完整文件，S3 下载对应格网的核心文件。ERA5 请求覆盖目标节点的矩形子集。请为原始文件、核验后的原生库和区域子集预留空间。查看 `regional.status` 与 `regional.batch`。若原生登记后裁切失败，可从已登记的格网离线重建。
* 一次预览最多检索 64 个目录窗口。大区域或长时段请拆分。每次矩形读取连同候选边缘最多容纳 8,388,608 个格元，逐月 COG 合成还对当月堆叠的样本总数应用同一上限。MiB 限制约束产品传输量，元数据和磁盘用量另计。详见[预算说明](USAGE.zh-CN.md#自动建库与登记)。
* Python 先用 `db.online_plan(*args, build=True)`，确认后用 `db.handoff(*args, build=True, job_id=reviewed_id, max_mib=approved_limit)`。MCP 按配置只读查询或预览，不能打开任意边界文件、保存区域或执行建库。
