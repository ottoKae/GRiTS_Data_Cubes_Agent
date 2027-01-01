# GRiTS Project 与 Explorer

[首页](../README.zh-CN.md) · [English](PROJECTS.md) · [区域格网](REGIONS.zh-CN.md) · [产品与访问方式](USAGE.zh-CN.md#在线检索)

一个项目对应一个本地工作区，保存研究区、UTC 时段、变量和累计产品传输预算。直接在终端运行命令，或在普通 Python 程序中导入 `Project` 即可。两种方式都不需要大模型、MCP、云端 Agent 或常驻服务。

## 交互式 Explorer

在 Python 3.12 环境安装 `.[regions]` 后启动本机网页。命令行和普通 Python 脚本也可独立运行。三个入口共用项目、质控和产品额度。

```sh
grits explorer grits-projects --lang zh
```

浏览器会自动打开。第一个目录用于保存新项目，省略时默认为当前目录下的 `grits-projects`。用 `--catalog-root 路径` 添加只读目录，可重复使用。用 `--no-open` 只打印本机会话链接，`--port` 可指定端口。保持启动窗口打开，完成后按 Ctrl+C 停止。

### 本机数据

* 用**添加本机目录**选择受信任的项目、原生归档或其上一级目录。目录选择器需要 Tk，无法打开时用 `--catalog-root`。只检查所选位置和直接子目录。已经识别为完整归档的目录只列一次。
* 项目与已登记的命名区域支持地图、播放、时序、质控月历和 CSV。点位立方体按原始坐标列出观测。首次试用可在空目录里生成五年模拟数据。
* 选中原生归档，按目录时段、瓦片或轨道选择数据，再框选小区域**离线建库**。原始文件留在原处。S2 需要配套的 SCL。目录条数只表示元数据条目，质控结果以实际读取为准。用 `[native]` 读取 S1 和 S2，Landsat、NTL 和 S3 分别使用对应扩展。
* 用**沿用选区下载**创建独立项目。要给已有项目补齐空缺，将它放在可写目录或其直接子目录内，在有剩余额度的项目上点击**查询项目缺口**。模拟项目只支持离线浏览。

### 下载数据

1. 在经纬网或当前项目预览上框选，输入 WGS84 四至，或导入 GeoJSON 多边形。在多要素文件中可选择一个行政区。底图只辅助定位。打开**在线底图**会向 [OpenStreetMap](https://www.openstreetmap.org/copyright) 请求当前视野的瓦片。
2. 勾选数据源和变量。界面中的起止日都包含在内，程序将截至日加一天作为项目的排他结束日。S1 和 HLS 按完整自然月下载。必要时展开格网与轨道设置。
3. 填入项目累计下载上限，点击**查询在线目录**。外部服务将收到检索范围或瓦片、日期和产品。核对候选数、格网与日期。分块读取的字节数在下载前可能未知。交互界面按小范围请求设计，超过 128 个初始分块时请缩小范围或改用下方脚本。
4. 按提示准备独立工具，例如 `grits install s2 --apply`。若启动时加了 `--allow-install`，可在网页中另行确认安装固定版本的软件。软件流量单独计算。下载 NTL 或 S3 前还要在当前 Python 环境安装相应的读取扩展。账户认证在本机完成，参见[数据源与访问方式](USAGE.zh-CN.md#在线检索)。
5. 选中任务，填写本次合计上限，点击**核对下载**，确认后再下载并建库。预览有效期为 30 分钟，确认只能使用一次。下载会重新核对目录和项目额度。多项任务可在当前项完成后停止，已经登记的结果可继续使用。

完成后点击**查看数据立方体**。关闭网页不会取消正在运行的任务。保留终端可让任务继续，重开后刷新本机目录。下载异常时先核对项目回执和预留额度。项目数据与凭据的处理见[安全说明](../SECURITY.md#interactive-explorer)。

## 打开第一张地图

使用 Python 3.12。在仓库根目录运行 `python -m pip install ".[regions]"`，也可以按[首页步骤](../README.zh-CN.md#快速开始)安装。下面的命令用空目录离线创建五年模拟项目，展示 S2、HLS 和 S1 的时序、空缺和质量控制。模拟项目与真实项目分开存放。

```sh
grits project demo field
grits project status field
grits explore field --lang zh
grits project series field --variable s2.ndvi --csv field/ndvi.csv
```

选择变量，必要时选择格网或轨道。点击曲线或按左右方向键浏览，地图、有效数量与中位数随之更新。点击下方色块可查看某个月份，包括没有记录的月份。变量旁的 CSV 按钮导出当前序列，命令行导出各格网的逐条观测。两种导出都保留格网标识、坐标参考系、间距及其单位（度或米）。没有桌面环境时运行 `grits explore field --no-open --lang zh` 或 `grits project report field --output field/grits-explorer.html --lang zh`，随后用浏览器打开文件。报告是快照，每次更新后需重新生成，显式指定的文件名不能重复。

## 一次配置研究区

新项目可以先试深圳湾的一个 WGS84 小矩形，按西、南、东、北输入。例子覆盖 2025 年 11 月，包含起日，不含结束日。此步不会访问外部服务。

```sh
grits project init bay --bbox 113.9702 22.5269 113.9723 22.5280 --start 2025-11-01 --end 2025-12-01 --sources s2 hls --tile 49QHE --budget-mib 100
grits project plan bay
```

可将矩形选项替换为 `--geojson zone.geojson` 或 `--geojson districts.geojson --field code --admin 001`。工作区已经有命名区域时可用 `--region bay`。导入后只保留几何。要指定变量，将 `--sources` 及其列表换成 `--variables s2.ndvi s1.vv`。S1 如需指定瓦片与轨道，可使用 `--tile 49QHE --track 49QHE_ASCENDING_TK11`。S1 和 HLS 下载使用完整的 UTC 月。

| 来源 | 默认变量 | 原生时间与空间支持 |
| --- | --- | --- |
| `s1` | `s1.vv s1.vh` | 逐月 RTC，按轨道分开 |
| `s2` | `s2.ndvi` | L2A 逐景，使用 SCL |
| `hls` | `hls.ndvi` | 反射率月合成 |
| `landsat` | `landsat.ndvi` | Collection 2 L2 逐景 |
| `ntl` | `ntl.a2` | 逐日辐亮度，10° 文件瓦片 |
| `s3` | `s3.lst` | 按过境和昼夜区分地表温度，1° 源格网 |
| `era5` | `era5.t2m` | 逐小时节点，2 米气温 |

单点和窗口查询继续使用 [`grits query`](USAGE.zh-CN.md)。系列包含 12 个工具，目前项目级建库覆盖表中的 7 类来源。能够检索、能够读取、能够下载需要分别判断。

## 用程序下载数据

**1. 检查工具和认证。** 先用 `grits install s2` 查看版本，再用 `grits install s2 --apply` 将该工具安装到独立环境。只安装选中的来源。S2 使用公开 HTTPS 资源，S1、HLS 和 Black Marble 需要 Earthdata 访问权限。NTL 与 S3 区域读取还需安装对应的读取扩展。详见[工具、认证与额度](USAGE.zh-CN.md)和[区域建库](REGIONS.zh-CN.md)。凭据不要写进 YAML、提示词、脚本或日志。

**2. 检索元数据。** 确认可以向公共目录服务发送矩形范围或格网位置、日期和产品后再联网。程序会保存本地预览。检查来源、范围、日期、候选数、工具状态、体积依据和最低限额。分别查看 `incomplete_jobs` 和 `jobs_for_review`。检索不完整时，预计总量保留为空，整景参考体积与实际按需读取量可能相差很大。

```sh
grits project plan bay --online
```

**3. 确认具体任务。** 将 `JOB_ID` 换成刚审核的标识。示例限制本次调用最多传输 32 MiB。程序重新核对本地库存、工具版本、边界和候选数据，执行后核验 Zarr v3 与 Parquet，并在本地登记。登记或配置变化后需重新预览。程序不会自动批准任务。

```sh
grits project download bay --confirm JOB_ID --max-mib 32
grits project status bay
grits explore bay --lang zh
```

**普通 Python。** Notebook、批处理程序和[独立脚本](../examples/project_download.py)都可以打开相同的项目。允许披露检索参数后再运行在线预览，逐项审核后单独调用下载。

```python
from grits_agent import Project

p = Project("bay")
preview = p.plan(online=True)
for job in preview["jobs"]:
    print(job.get("job_id"), job["source"], job["status"], job.get("estimated_bytes"))
    print(job["scope"], job.get("minimum_mib"), job.get("next"))
```

```python
approved_id = input("Reviewed job ID: ").strip()
receipt = p.download(approved_id, max_mib=32)
print(receipt["budget"])
print(p.series("s2.ndvi")[:1])
print(p.report())
```

也可以在仓库根目录运行示例。第一行只检查本地，后两行分别预览和确认。对同一个任务选择一种执行方式即可。

```sh
python examples/project_download.py bay
python examples/project_download.py bay --online
python examples/project_download.py bay --confirm JOB_ID --max-mib 32
```

## 续建、更新与复核

已有归档时，在项目工作区按[区域建库说明](REGIONS.zh-CN.md#从已有归档建库)用 `grits --workspace bay catalog add …` 登记各输入目录。原始归档保留原位，另建选定区域的子集。Windows 建议使用较短的本地路径，尤其是原生产品建库任务。

```sh
grits project build bay
grits project update bay --end 2026-01-01
grits project status bay
grits project series bay --csv bay/observations.csv
```

等价的 Python 方法为 `p.build()`、`p.update(end="2026-01-01")`、`p.status()` 和 `p.series(csv_path="bay/observations.csv")`。若要完全用 Python **新建**项目，可用下面的构造方式。

```python
from grits_agent import GRiTS, Project

p = Project.create(
    "bay-python", GRiTS.bbox(113.9702, 22.5269, 113.9723, 22.5280),
    "2025-11-01", "2025-12-01", sources=["s2", "hls"], tile="49QHE", budget_mib=100
)
print(p.plan()["tasks"])
```

* `plan` 同时检查本地输入和已登记结果。`status` 仅统计已登记结果。上次联网预览带有时间戳，可能已过期。
* `build` 从核验通过的本地检查点续建。`update` 重新扫描归档，包括迟到记录，还可延长结束日期。新时段可以为空。两条命令都不会下载数据。若相同观测的数值发生冲突，先检查来源版本并分项目保存。
* 任务按产品、时间和空间分区。S3 与 ERA5 按月分段，其余按自然年分段。大范围拆成小区块。来源格网、轨道、处理版本、昼夜和空间分区分别保留。不能将分区中位数平均后当作全区中位数。
* Explorer 保留全部时间标签。同一变量使用统一色阶。大项目只嵌入部分日期的地图，并可按固定步长抽取原生像元预览，底层数组仍保留原分辨率。无记录或质控未通过的时段留空。有任一格网得到合格值，该标签月计一次。小时完整性需对照 `labelled_hours` 与 `expected_hours`。年合成产品每个产品年只有一个时间标签。
* `project.yaml` 中的 `budget_mib` 默认为零。如需调整，明确修改后重新预览。多个独立 ID 可以共用一次 `--max-mib` 或 `p.download(ids, max_mib=...)` 上限。后续任务过期或失败时，已成功的任务仍保留，重试前刷新计划。`.grits/` 下的账本在传输前预留额度，完成后按可核验的字节数或工具预留量结算。无法核实用量时保留预留额度。只能批准整数 MiB。预算覆盖本工作区的产品传输，含直接确认的查询。元数据、软件安装、磁盘空间、独立工具命令和付费情况另行管理。
* `project.yaml`、整个 `.grits/`、CSV 和 HTML 报告可能包含位置与数值，请一起备份并妥善保管。离线快照内嵌地图信息。详见[安全与隐私](../SECURITY.md)。
