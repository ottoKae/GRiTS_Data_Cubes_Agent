# 查询本地数据立方体

[首页](../README.zh-CN.md) · [English](USAGE.md) · [AI 接入](AGENT.zh-CN.md) · [深圳湾方法](SHENZHEN.zh-CN.md) · [区域建库](REGIONS.zh-CN.md) · [项目与 Explorer](PROJECTS.zh-CN.md)

## 选择工具

用 Python 3.12 安装一次[客户端](../README.zh-CN.md#快速开始)。前四条命令可离线执行。第五条下载软件和依赖，最后一条查看 S2 自带帮助。

```sh
grits tools
grits tools temperature
grits tools --source s2
grits install --profile optical
grits install s1 s2 --apply
grits run s2 -- --help
```

可以选择具体 ID，也可以从 `optical`、`thermal`、`urban`、`radar`、`forest`、`atmosphere`、`phenology` 中选择一组，或用 `all` 查看全部。执行前请核对[固定版本清单](../src/grits_agent/versions.json)、运行环境和许可。工具提供多个命令时，请指定其中一个，例如 `grits run --command lidar-grits lidar -- --help`。

安装计划列出各工具的可选依赖组。AEF 和 NTL 使用 `download`，PS 使用 `quad` 和 `scenes`，ERA5 使用 `spatial`，S5P 使用 `export`，PhenoCam 使用 `earthdata`。这些依赖包含 AEF 点位与格网命令需要的空间处理库。安装不会登录数据服务。

每个工具使用当前 Python 解释器，在 `~/.grits/providers/ID/` 下建立独立环境。目录名由完整提交号和所选依赖组组成，例如 `COMMIT+download`。如已安装旧版基础包，再次执行 `grits install aef --apply` 即可为 AEF 建立完整环境，原目录会保留。重复安装时，客户端先核对版本和命令文件，再复用已有环境。源码提交固定，间接依赖由 pip 在安装时解析。若安装中断，请先检查并移开对应的未完成目录后重试。实际执行工具可能使用账户、写文件或产生费用。

## 更新已安装的工具

每个数据源独立发布。Agent 随包提供一份[已审核的版本清单](../src/grits_agent/versions.json)。先在原 Python 环境更新 Agent，包名后保留自己使用的可选依赖，例如 `[agent,landsat,ntl,s3,era5]`。下例最后一行才安装生产工具，请先看预览。

```sh
python -m pip install --upgrade "grits-data-cubes-agent @ https://github.com/ottoKae/GRiTS_Data_Cubes_Agent/archive/refs/heads/main.zip"
grits update
grits update --profile thermal
grits update --profile thermal --apply
```

`grits update` 和 Python 的 `GRiTS.updates()` 离线比对本机环境名、安装标记、命令文件和清单，既不启动工具，也不查远端。可指定工具 ID 或任务组合，默认检查全部。

| 状态 | 执行 `--apply` 时的行为 |
| --- | --- |
| `current` | 沿用匹配环境。`grits run` 启动命令前还会核对实际包版本。 |
| `change_required` | 按清单的提交号和依赖组新建环境，保留旧环境。 |
| `not_installed` | 跳过。首次使用时执行 `grits install ID --apply`。 |
| `incomplete` | 在更新所选工具前停止。检查目标目录，确认安装未完成后移开该目录再重试。 |

更新跟随 Agent 固定的提交，可能选中较早版本。各仓库分支、其他 Python 环境和数据立方体均保持原样。为便于复现，请保留 Agent 提交号、安装计划及依赖版本。使用相同可选依赖重新安装旧版 Agent，可重新选用当时的工具清单。[维护者如何审核工具更新](specification/README.zh-CN.md#审核工具更新)

**单独检查历史归档兼容性。** S2 和 SCL 配对时，`catalog list` 的 `reader_issues` 和 `query --plan` 会用 `reader_version_mismatch` 列出 Zarr、Xarray、numcodecs 中不匹配的依赖及所需版本、已装版本。空值表示未安装或无法安全展示。先核对 SCL 生产记录，再选用原有环境或独立的兼容环境。原读取器仍会验证绑定关系与文件完整性。版本不符的输入不会生成检索建议。

## 规划待检索时段

在已初始化的空工作区就能预览深圳湾同一坐标的九年请求。公开案例中的 S2 和 HLS 月度标记不参与本地覆盖判断。

```sh
grits init study-plan
grits --workspace study-plan query --lon 113.971149 --lat 22.527422 --start 2017-01-01 --end 2026-01-01 --variables landsat.ndvi ntl.a2 s3.lst era5.t2m --plan
```

空工作区中，四个变量都会提示 `missing_input` 和 `check_registration`。`basis=request_only` 表示仅按请求规划。108 个月、3,287 天和 78,888 小时是请求时段的日历长度。线上实际有多少数据，需另查目录。

**先核对已有数据。** 将下列路径替换为实际位置。识别命令只检查指定归档，或用 `--children` 检查直接子项，按原生元数据特征或表头列出候选。它不会自动登记或递归搜索。识别 Parquet 元数据需要 `pyarrow`。核对版本后显式登记，有[多个批次](#一个坐标查四个来源)时一并指定，再重跑上面的查询。

```sh
grits catalog discover ARCHIVE
grits catalog discover DATA_FOLDER --children
grits --workspace study-plan catalog add ntl A2_BATCH
grits --workspace study-plan catalog list
```

`catalog list` 分别列出已登记输入、本地可查的 `variables` 和全部支持规划的 `plannable`。Python 中对应 `GRiTS.discover(path)`、`client.inventory()` 和 `client.acquisition_plan(point, start, end, variables)`。省略变量列表只检查本地已有变量。需要补齐的其他变量请显式列出。

| 检查尺度 | 空时段代表什么 |
| --- | --- |
| ERA5 每小时，A1/A2 每天 | 本地没有对应 UTC 小时或日期标签。 |
| S1 和 HLS 月标签 | 请求区间内没有相应的月初标签。 |
| A3 整月，A4 整年 | 完整日历周期内没有标签。首尾不足整月或整年的部分不判缺口，解释读数时仍要看合成的实际起止时间。 |
| S2、Landsat、S3 和 S5P 逐景或逐次过境 | 请求覆盖的该月时段内，本地在此位置没有记录。按月列出待查窗口，不推算缺少几景。 |

`accepted_bins` 中至少有一个合格值，含有效零值。`qc_only_bins` 有记录但全部未通过质控。只有 `empty_bins` 会进入待查范围。`pass` 只描述返回记录的质控结果。即使所有记录合格，也可能存在空时段。表格和明确标记为模拟的序列不生成检索建议。遇到多个候选轨道、输入不可用或缺少 SCL 时，应先解决选择和登记问题。`outside_grid` 需要复核瓦片、轨道与窗口，此时不计算时间缺口，也不生成检索建议。

`searches` 合并产品与时段相同的请求，时间采用 UTC 左闭右开区间。每项给出工具版本、访问条件和帮助命令。下载前需另查来源目录，核对日期约定、范围、账户权限、数据量和费用，再决定是否授权。离线规划过程不联网、不运行生产工具、不估算费用、不写数据。生产工具完成新批次后，可在新工作区登记需要的批次组合，再次核查。

## 在线检索

**给出坐标、UTC 日期和变量名。** `--plan` 保持离线。`--online` 先核对同一工作区登记的本地数据，再向公开目录发送产品和缺少的时段。部分服务还会收到坐标或所在格网。点位查询时使用零宽度窗口。[区域检索](REGIONS.zh-CN.md)可传矩形或已保存边界，外部目录可能收到检索范围。敏感地点可只做离线检查。查询公开元数据无需账户。

```sh
grits init study
grits --workspace study catalog list
grits --workspace study query --lon 113.971149 --lat 22.527422 --start 2025-12-01 --end 2026-01-01 --variables ntl.a2 s3.lst era5.t2m --online
```

已有立方体时，请[先登记归档](#规划待检索时段)。空工作区只检查请求范围，无法判断其他目录里是否已有文件。仅有质控未通过记录的时段、表格、明确标记为模拟的序列和读取异常的输入都会跳过。对于 NTL、S3、ERA5、S5P，坐标在已登记格网外时可另查新地点，标记为 `outside_registered_grid`。按景产品在当月请求范围内只要有记录，就不会逐景寻找其他漏景。

### 如何读计划

`series` 给出本地证据，`searches` 列出检索时段、访问要求与工具版本，`jobs` 逐项报告在线结果。相同产品和时段合并检索，例如同一 Landsat 产品的红光和 NDVI。S1 和 HLS 按年拆分，避免把不同年份的月份交叉组合。下表说明默认交接操作。需要自动建库时可选[七源建库与登记](#自动建库与登记)。

| 工具 | 公开目录与大小口径 | 确认一次后执行的操作 |
| --- | --- | --- |
| NTL | [NASA CMR](https://cmr.earthdata.nasa.gov/search/site/docs/search/api.html)，VNP46A1–A4 的 002 集合，原生 10° 瓦片 HDF5 文件 | 由 NTL 使用本机 netrc 认证，通过 Earthdata Cloud 在字节上限内下载清单文件 |
| S3 | [Planetary Computer](https://planetarycomputer.microsoft.com/docs/quickstarts/reading-stac/)，与 1° 格网相交的 NTC 产品，每个产品 5 个核心文件 | 重新建立清单，核对名称、大小和校验值，再按上限下载 |
| S1 | NASA CMR，覆盖该点的 OPERA RTC 突发影像，统计 VV 与 VH 两个 TIFF | 用 `doctor` 预检月合成配置。整瓦片处理可能需要更多突发影像 |
| S2 | [Earth Search](https://earth-search.aws.element84.com/v1/collections/sentinel-2-c1-l2a)，红光、近红外和 SCL | 离线预检光谱流程。读取器仍需单独发布并绑定的 SCL 质量层 |
| HLS | NASA CMR，L30 和 S30 v2 完整颗粒 | 检索一个瓦片的场景。只取部分波段时传输量可能更小 |
| Landsat | Planetary Computer，C2 L2 或 MSS L1，仅参考整景目标波段和 QA 的解码大小 | 获取格网元数据，冻结瓦片清单。传输量取决于 COG 分段读取和压缩率 |
| ERA5 | [NCAR GDEX](https://gdex.ucar.edu/datasets/d633000/)，全球逐月地表文件，小时数按文件覆盖时段统计 | 为点位周围的小范围规划 NCSS 子集。全球文件大小仅作参考 |
| S5P | [Copernicus Data Space](https://documentation.dataspace.copernicus.eu/APIs/OData.html)，OFFL NO₂ L2 过境记录，即使查到零条也标记为 `reference_only` | 使用本机 Earth Engine 项目查询 [L3 清单](https://developers.google.com/earth-engine/datasets/catalog/COPERNICUS_S5P_OFFL_L3_NO2)，会使用项目配额。查看 `plan/plan.json` 和独立的原生计划编号 |

* `candidates` 是目录条目数，`distinct_dates` 按条目起始日期去重。ERA5 请看各变量的 `candidate_hours`。文件仅覆盖部分请求时，请缩短时段或减少变量。目录命中不能保证像元通过质控。`no_matches` 只表示本次时段和筛选条件下未找到匹配项。`incomplete` 表示查询不完整，不给数量或确认编号。一次最多查询 64 个时段，每次分页检索最多取 64 页，超出时请缩短日期范围。
* 卫星产品的 `candidate_bins` 和 `unmatched_bins` 沿用本地的时间单位。`unmatched_windows` 列出前 12 段没有目录候选的时段，`additional_windows` 给出其余段数。S5P 的 L2 过境记录不能用来判定 L3 缺口。
* `known_bytes` 只合计有大小信息的目标文件。总量未知或未发起查询时，`estimated_bytes` 为 `null`。单列的 `reference_bytes` 不计入传输量。估算不含协议开销、重试、建库空间和费用。`estimated_cost` 保留为空。
* 瓦片重叠时，`tile_options` 分别列出候选数量和字节数。选定瓦片后才给出对应的总量估算，例如加上 `--tile 49QHE` 再查。S1 和 Landsat 的默认交接操作需要 MGRS 瓦片。S1 有多条轨道时，按返回的方向和相对轨道号指定例如 `--track 49QHE_ASCENDING_TK11`。请核对瓦片能覆盖选点。整瓦片任务的范围可能大于点位检索。S1 与 HLS 交接前需要完整的末月。

### 逐项确认

先检查 `source`、`revision`、日期、格网、`size_basis`、`action` 和可用的 `provider_args`，确认访问权限和费用。普通在线查询可调用本地读取器核对库存，不会安装软件或下载产品。需要时[单独安装对应工具](#选择工具)。决定执行后，在同一个查询后追加 `--confirm JOB_ID`，填入已审阅任务的编号。若 `action=download`，还需用 `--max-mib` 指定本人接受的正整数上限，至少达到 `minimum_mib`。1 MiB 等于 1,048,576 字节。上限约束当前任务的产品传输，每个任务单独计量。

以下命令替换两个占位符后**可能下载真实文件**。仅对上例中已核对的 NTL 或 S3 任务使用。

```sh
grits --workspace study query --lon 113.971149 --lat 22.527422 --start 2025-12-01 --end 2026-01-01 --variables ntl.a2 s3.lst era5.t2m --online --confirm JOB_ID --max-mib LIMIT
```

默认的六类规划操作省略 `--max-mib`。`prepared` 表示原生规划或预检步骤完成。请先检查产物和 `after_review` 中的后续参数，再在任务目录中通过 `grits run ID -- ...` 手动调用对应工具。后续步骤不会自动执行。S5P 下载还要使用原生计划编号。

Agent 会重新核对工作区、本地证据、参数、工具版本与当前文件清单。任务若有变化，需要重新确认。程序不会执行保存的 JSON。每项任务在 `.grits/requests/JOB_ID/` 下新建私有目录，保留审阅信息、步骤日志和成功回执。目录已存在时拒绝重复执行。中断后先核实已传输的文件和原工具的续传规则。对已完成的夜光或 S3 下载，使用下节的离线建库命令。

```python
from grits_agent import GRiTS

db = GRiTS("study")
point = db.point(113.971149, 22.527422)
variables = ["ntl.a2", "s3.lst", "era5.t2m"]
plan = db.online_plan(point, "2025-12-01", "2026-01-01", variables)
for job in plan["jobs"]:
    print(job["source"], job["status"], job["estimated_bytes"], job.get("job_id"))
```

人工核对后，Python 调用方可在同一组参数上用 `db.handoff(..., job_id=reviewed_id, max_mib=approved_limit)` 确认一次限量下载。请勿将确认写入无人值守循环。[可选的 MCP 工具](AGENT.zh-CN.md#在线检索)仅返回计划。

## 自动建库与登记

**按区域建库**　见[矩形、行政区和 GeoJSON 操作指南](REGIONS.zh-CN.md)。区域选项替代经纬度参数。单独使用 `--build` 可从已登记的原生格网离线建库。以下示例按点选择。

用 `--online --build` 预览点位时序或格网归档，窗口宽度保持为 0。**坐标用于选择格网。** 格网批次可以覆盖选点以外的区域。Agent 保留各工具写出的 Zarr v3、Parquet 目录和来源记录。

| 任务 | 空间与时间范围 | 登记前核验 |
| --- | --- | --- |
| 夜光 · `ntl.a1` 至 `ntl.a4` | Black Marble 原生 10° 瓦片，间距 15″。A1 和 A2 按日，A3 按月，A4 按年。合成产品请给出完整周期。 | 用 HDF5 逐帧复核，检查目录和时间标签。需 [Earthdata Login](https://urs.earthdata.nasa.gov/) 和本机 [netrc](https://urs.earthdata.nasa.gov/documentation/for_users/data_access/curl_and_wget) 认证。 |
| 地表温度 · `s3.lst` | 与 1° 单元相交的每个 SLSTR NTC 产品取 5 个核心文件。保留原生观测和 0.01° 地表温度格网，单位 K。 | 匹配清单与校验值，再按过境复核。区分未覆盖与质控未通过。 |
| ERA5 · `era5.` 后接 `t2m`、`d2m`、`u10`、`v10`、`sp` 或 `msl` | 从 NCAR GDEX NCSS 取 0.25° 原生格网子集，逐个 UTC 小时读取最近节点。 | 逐变量核对源文件、产物清单和小时轴。缺少小时则停止登记，已有记录中的非有限值保留为空。 |

**1. 先预览一天。** 使用已初始化、支持硬链接的私有工作区。Windows 建议采用短路径，S3 含 `cube` 的批次路径最多 158 个 UTF-16 代码单元。预留原始文件、临时文件及成品的磁盘空间。

```sh
grits --workspace study query --lon 113.971149 --lat 22.527422 --start 2025-11-14 --end 2025-11-15 --variables ntl.a2 s3.lst era5.t2m --online --build
```

选择一个 `build_native_cube` 任务。夜光和 ERA5 在跨年时拆分。ERA5 单线程逐变量请求，每次最多一个月，每个成功的 NCSS 请求预留至少一分钟。`reference_bytes` 是全球月文件大小，子集传输量在下载前未知。只有源文件覆盖全部所需小时才会生成任务编号。

**2. 按需安装工具。** 例如 `grits install era5 --apply` 会下载软件并安装到独立环境。夜光和 S3 的工具编号为 `ntl`、`s3`。基础客户端缺少可选读取依赖时，会复用相应工具环境。

**3. 逐项确认。** 先核对权限、范围、磁盘、额度和费用，再替换 `JOB_ID` 和 `MIB`。**下面的命令会传输产品数据。** 保留预览时的全部参数。本地库存或线上清单变化后需要重新预览。

```sh
grits --workspace study query --lon 113.971149 --lat 22.527422 --start 2025-11-14 --end 2025-11-15 --variables ntl.a2 s3.lst era5.t2m --online --build --confirm JOB_ID --max-mib MIB
```

限额为不小于 `minimum_mib` 的整数。夜光报告传输字节数 `transferred_bytes`，S3 报告产品请求预留量 `reserved_bytes`。ERA5 的 `transferred_bytes` 统计本次任务累计写入的产品数据块，最低限额为 2 MiB，其中预留一个 1 MiB 数据块，因此可能提前停止。目录请求、登录、协议开销、磁盘用量和其他任务另计。

**4. 离线读取。** 只有 `status=registered` 表示已核验并登记。可查询原坐标或覆盖范围内的其他格点。去掉 `--coverage` 看读数，换成 `--compare` 比较共同合格月份。即使登记成功，具体像元也可能未通过质控。

```sh
grits --workspace study catalog list
grits --workspace study query --lon 113.971149 --lat 22.527422 --start 2025-11-14 --end 2025-11-15 --variables ntl.a2 s3.lst era5.t2m --coverage
```

七源联合规划请使用完整的 UTC 日历月，并选择一条 S1 轨道。四类[点位产品](#point-cube)对应 `build_point_cube`，仅在原坐标读取。S5P 保留独立的清单流程。

```sh
grits --workspace study query --lon 113.971149 --lat 22.527422 --start 2025-11-01 --end 2025-12-01 --variables s1.vv s1.vh s2.ndvi hls.ndvi landsat.red landsat.ndvi ntl.a2 s3.lst era5.t2m --tile 49QHE --track 49QHE_ASCENDING_TK11 --online --build
```

**从已有下载离线建库。** 对已完成下载的 Agent 夜光或 S3 任务，以及已有可核验本地子集或成品的 ERA5 计划，执行 `grits --workspace study catalog build JOB_ID` 或 `db.build(job_id)`。保留原清单、原始文件、工具回执和对应的软件版本。旧夜光任务须在同一个日历年内。此命令不会下载或续传，文件不全时请另行核对。

每项任务保存在 `.grits/requests/JOB_ID/`。夜光和 S3 写入 `cube/`，ERA5 写入 `data/`。`receipt.json` 记录交接结果，`registration.json` 记录核验结果及摘要。通过核验才会写入 `.grits/batches/` 索引。对已登记任务重复运行 `catalog build` 会复查摘要。新增批次保留手工登记，请勿重复登记相同观测。

Python 中给 `db.online_plan(...)` 和 `db.handoff(..., job_id=reviewed_id, max_mib=approved_limit)` 都传入 `build=True`。登记后调用 `db.timeseries(...)`。仅预览点位产品时可继续用 `point_cube=True`，两个选项互斥。

<a id="point-cube"></a>

## 点位立方体

只需查询**一个 WGS84 坐标**时，保持默认窗口宽度为 0。各产品读取包含该坐标的原生像元。即使分辨率相同，像元边界和观测时间也可能不同。需要面状窗口或整瓦片时，沿用上一节的独立工具流程。

**1. 先预览，不取像元。** 公开目录会收到点位、日期和产品选择。以下日期按 UTC 计算，包含起日，不含止日。S1 和 HLS 要求完整自然月。示例选定一个瓦片和一条 S1 轨道。可先省略 `--track` 查看候选轨道。

```sh
grits init study
grits --workspace study query --lon 113.971149 --lat 22.527422 --start 2025-11-01 --end 2025-12-01 --variables s1.vv s1.vh s2.ndvi hls.ndvi landsat.red landsat.ndvi --tile 49QHE --track 49QHE_ASCENDING_TK11 --online --point-cube
```

选一个 `action=build_point_cube` 的任务，核对 `source`、日期、`tile`、`track`、`bands`、`asset_count`、`requires` 和 `revision`。Landsat 使用原始景格网，无需选瓦片。S2 或 HLS 若有多个重叠瓦片，选定其中一个。目录命中仍可能遇到云遮挡。

**2. 确认一项传输。** 只安装选中的工具。例如，`grits install hls --apply` 会在独立环境中安装 HLS 软件。S1 和 HLS 使用 [NASA Earthdata Login](https://urs.earthdata.nasa.gov/)，在本机为 `urs.earthdata.nasa.gov` 配置 [netrc](https://urs.earthdata.nasa.gov/documentation/for_users/data_access/curl_and_wget)。可用 `~/.netrc`，或通过 `NETRC` 指定本地绝对路径。Windows 也支持 `_netrc`。S2 使用公开 HTTPS，Landsat 工具申请 [Planetary Computer 临时访问权限](https://planetarycomputer.microsoft.com/docs/concepts/sas/)。请勿在对话或命令中填写凭据。

用刚核对的编号替换 `JOB_ID`，用可接受的正整数上限替换 `MIB`。**下面的命令会下载产品数据。** 其他任务需分别核对。目录或本地库存变化后，可能需要重新预览。

```sh
grits --workspace study query --lon 113.971149 --lat 22.527422 --start 2025-11-01 --end 2025-12-01 --variables s1.vv s1.vh s2.ndvi hls.ndvi landsat.red landsat.ndvi --tile 49QHE --track 49QHE_ASCENDING_TK11 --online --point-cube --confirm JOB_ID --max-mib MIB
```

程序按需读取覆盖该点的 GeoTIFF 压缩块。`estimated_bytes=null` 表示事先无法确定分块传输量。`reference_bytes` 对应目录资产或解码后的参考大小。同一任务内的产品字节段共用一个上限，包括 TIFF 内部文件头和质量层。目录、登录、签名、网络协议开销及新的尝试另计。程序不会自动重试，也不会改为整文件下载。多次任务的累计量需另行记录。

| 输出 | 像元、时间和质控规则 |
| --- | --- |
| `s1.vv`、`s1.vh` | OPERA RTC，30 米。同轨 VV 和 VH 均为有限正值时才保留。各极化先取当月各突发影像线性功率中位数，再转 dB。 |
| `s2.ndvi` | L2A 逐景，10 米。按目录参数校准 B04 和 B08，排除填充值和负反射率。覆盖该点的 20 米 SCL 必须为 4、5 或 6。 |
| `hls.ndvi` | L30 和 S30，30 米。排除填充值和 Fmask 第 1、2、3 位标记。每月至少 3 对合格观测，用红光 B04 和近红外（L30 的 B05 或 S30 的 B8A）各自的月中位数计算 NDVI。 |
| `landsat.red`、`landsat.ndvi` | Collection 2 L2 逐景，30 米。排除填充值、QA_PIXEL 第 0–5 位标记和 QA_RADSAT 非零像元。反射率需在 [0, 1] 内。 |
| `landsat.mss_red_dn` | MSS L1 逐景，60 米。单列红光 DN，排除填充值和 QA_RADSAT 非零像元。 |

NDVI 要求分母为正，月合成用该月 UTC 首日作标签。点位计算保留源产品像元，与重采样后的瓦片镶嵌结果可能有差异。

**3. 登记后离线查询。** 看到 `status=registered` 后，去掉联网参数即可读取。登记两个及以上来源后，可比较共同合格月份。最后一条命令会检查示例的 6 个变量，未登记的输入仍显示为缺少。

```sh
grits --workspace study catalog list
grits --workspace study query --lon 113.971149 --lat 22.527422 --start 2025-11-01 --end 2025-12-01 --coverage
grits --workspace study query --lon 113.971149 --lat 22.527422 --start 2025-11-01 --end 2025-12-01 --variables s1.vv s1.vh s2.ndvi hls.ndvi landsat.red landsat.ndvi --tile 49QHE --track 49QHE_ASCENDING_TK11 --compare
```

去掉 `--coverage` 可查看数值和 `cells`。请使用完全相同的坐标。未通过质控时保留观测记录，返回 `value=null`。这四类产品按月检查缺口。当月已有一景仍可能缺少其他日期，可缩小日期范围核对逐景记录。

每项任务独立写入 Zarr v3，路径为 `.grits/requests/JOB_ID/cube.zarr`。变量按 `(time, lat, lon)` 排列，空间维各长 1，保留单位和 `_valid` 掩膜。`observations` 组存放原始像元值与观测时间。根属性记录场景编号、像元格网、校准参数、质控规则、版本及序列。月合成另存观测总数和参与合成的数量。逐数组回读验证后，Agent 才在 `.grits/points/` 下登记。离线查询核对摘要后读取元数据中的序列。请将工作区保存在支持硬链接的私有本地文件系统中。

传输中止后，到 `.grits/requests/` 检查私有的 `review.json` 和 `transfer.json`。失败的尝试单独保留，不会登记。先核对剩余额度，再决定是否重新确认。各次成功的立方体独立保存，查询时合并展示，原有原生归档登记保持不变。请避免在同一工作区重复登记相同观测。

Python 在 `db.online_plan(...)` 和 `db.handoff(..., job_id=reviewed_id, max_mib=approved_limit)` 中都传入 `point_cube=True`。登记后直接调用 `db.timeseries(...)` 或 `db.compare(...)`。MCP 只提供预览和读取。

## 接入表格

创建 `samples` 文件夹，在其中保存以下**模拟**内容为 `series.csv`。只需基础客户端即可运行。

```csv
variable,lon,lat,window_m,date,unit,support,valid,total,value,id
s1.vv,5,-2,90,2024-01-01,dB,monthly,4,9,,a
s1.vv,5,-2,90,2024-02-01,dB,monthly,8,9,0.0,b
s2.ndvi,5,-2,90,2024-02-08,1,scene,81,81,-0.3,c
```

```sh
grits init study
grits --workspace study catalog add table samples
grits --workspace study catalog list
grits --workspace study query --lon 5 --lat -2 --window-m 90 --start 2024-01-01 --end 2024-03-01 --variables s1.vv s2.ndvi --compare
```

只有 2024 年 2 月共同合格。1 月的雷达记录未通过质控，光学没有记录，2 月雷达的有效零值被保留。将 `--compare` 改成 `--coverage` 可查看数量，去掉这两个选项可查看记录。对应的 Python 方法为 `compare`、`coverage` 和 `timeseries`。

* 变量名以工具 ID 和点号开头。经度、纬度使用 WGS84，方形窗口用米表示完整边长。按表中声明的中心和宽度精确匹配，不搜索邻近地点。
* 日期使用 ISO 格式的 UTC 标签，含起点，不含终点。同日记录用 ID 区分。同地同变量的单位和观测尺度必须一致。
* `valid`、`total` 为整数计数。空值记录表示来源已判为不合格。报告数值时要求值有限且有效数量大于零。表格保留原生产端的质控阈值。
* 每个工作区的 `.grits/` 保存本地路径，每类输入可有一条手工登记，并可追加独立的自动登记批次。请保持该目录私有，仅登记可信且稳定的输入。多个版本或同名变量有冲突时另建工作区。每个表格或案例文件不超过 32 MiB。

如只给坐标和日期，可省略 `--variables`。程序会尝试当前已登记的所有可查询变量。对上表还需传入精确的窗口宽度 90 米。原生投影栅格默认取包含点的单格。S1、S2 只在空间匹配唯一时自动选瓦片。多瓦片或多轨道时返回 `needs_selection` 和候选项，传入 `--tile` 或 `--track` 后重新查询。`outside_grid` 表示所选投影格网未覆盖完整窗口。

## 一个坐标查四个来源

准备好各工具已经写出的**本地归档**，把下面的四个目录占位符换成实际路径。读取器直接在原位置选取像元，可按需安装。只读 ERA5 地表分析数据时，无需另装下载客户端。

```sh
python -m pip install "grits-data-cubes-agent[landsat,ntl,s3,era5] @ https://github.com/ottoKae/GRiTS_Data_Cubes_Agent/archive/refs/heads/main.zip"
grits init cubes
grits --workspace cubes catalog add landsat TILE_DIRECTORY
grits --workspace cubes catalog add ntl A2_BATCH
grits --workspace cubes catalog add s3 SLSTR_BATCH
grits --workspace cubes catalog add era5 ERA5_ROOT
grits --workspace cubes catalog list
grits --workspace cubes query --lon 113.971149 --lat 22.527422 --start 2025-12-01 --end 2026-01-01 --variables landsat.ndvi ntl.a2 s3.lst era5.t2m --coverage
```

先用 `catalog list` 确认本地能查哪些变量。省略 `--variables` 及其后的列表可以查询全部已登记变量。未指定宽度时，同一个 WGS84 坐标在各来源分别选中一个格元或格点。示例坐标对应的 ERA5 节点为东经 114°、北纬 22.5°。时间按 UTC 标签选择，包含开始日期，不含结束日期。这里读取自己的归档，公开深圳湾案例另有取样日历，安装包不含原生立方体。

| 输入 | 登记位置 | 变量与时间口径 |
| --- | --- | --- |
| `landsat` | 单个 MGRS 瓦片目录，可含 `tm-l2/30m.zarr`、`etm-l2/30m.zarr`、`oli-l2/30m.zarr` 或 `mss-l1/60m.zarr`。也可登记其中一个 Zarr。保留旁边的提交清单和所引用的来源记录，建库结束后读取。 | `landsat.red` 为 L2 红光反射率，`landsat.ndvi` 为 L2 植被指数，均按景、无量纲。`landsat.mss_red_dn` 单独返回 MSS L1 中心像元的红光 DN。 |
| `ntl` | NTL-GRiTS 原生 v3 批次，包含 `catalog.parquet` 和 `hNNvNN/cube.zarr`，每批对应一种 VNP46 Collection 002 产品。 | `ntl.a1` 日观测、`ntl.a2` 日校正、`ntl.a3` 月合成、`ntl.a4` 年合成，辐亮度单位为 nW cm⁻² sr⁻¹。用 `period_start` 和 `period_end_exclusive` 核对实际覆盖期。 |
| `s3` | S3-GRiTS LST v2 批次，含 `catalog.parquet` 和 `cube.zarr`。 | `s3.lst` 为 0.01° 目标格元上的地表温度，单位 K。按过境开始时间筛选，保留昼夜、卫星及可用的不确定度（K）。像元采样时刻可能与过境开始时间不同。 |
| `era5` | ERA5-GRiTS 根目录，需含 `catalog.parquet` 和位于该根目录内的地表分析数据。 | `era5.t2m` 气温、`era5.d2m` 露点温度（K），`era5.u10`、`era5.v10` 风速分量（m s⁻¹），`era5.sp` 地面气压、`era5.msl` 海平面气压（Pa），均为逐小时分析值。 |

手工登记多个夜光、S3 或 ERA5 批次时，在**首次登记**用 `--also` 列出其他批次。Python 可用 `db.add("ntl", first, also=[second])`。同一位置的周期、过境或 ERA5 小时重复，格网不兼容或 S3 实测与模拟批次混用时，程序会提示检查。

```sh
grits --workspace cubes catalog add ntl A2_2024 --also A2_2025 --also A3_2025
grits --workspace cubes catalog add s3 PASS_BATCH_1 --also PASS_BATCH_2
grits --workspace cubes catalog add era5 ERA5_2024 --also ERA5_2025
```

```python
from grits_agent import GRiTS

db = GRiTS("cubes")
point = db.point(113.971149, 22.527422)
dates = ("2025-12-01", "2026-01-01")
variables = ["landsat.ndvi", "ntl.a2", "s3.lst", "era5.t2m"]

print(db.coverage(point, *dates, variables)["series"])
print(db.compare(point, *dates, variables))
for key, series in db.timeseries(point, *dates, variables)["series"].items():
    print(key, series["status"], series.get("unit"), series.get("records", [])[:2])
```

### 怎样理解返回结果

* **Landsat。** 存储顺序为列、行。所需测量波段和两个 QA 波段都必须存在且有效，要求 `QA_RADSAT = 0`。L2 要求 `QA_PIXEL` 第 0–5 位均为零，先应用比例系数和偏移量，保留 [0, 1] 内的反射率。近红外与红光之和为正时逐像元计算 NDVI，再取窗口中位数。MSS 用第 0 位排除填充值，DN 不保证无云，也不能当作反射率。[USGS 质量标志](https://www.usgs.gov/landsat-missions/landsat-collection-2-quality-assessment-bands)
* **夜光。** 取包含坐标的 15″ 原生像元。A1、A2 要求辐亮度有限且非负，夜间、确定晴空、云掩膜质量中等及以上，排除阴影、卷云和冰雪。A1 还要求 `QF_DNB = 0`。A2 仅取直接反演值，强制质量标志和积雪标志均须为零。A3、A4 取无雪全角度合成，要求质量标志为零，观测数为正且不为填充值。按产品标签筛选，年合成只计入标签所在的月份。[NASA Black Marble](https://viirsland.gsfc.nasa.gov/Products/NASA/BlackMarble.html)
* **SLSTR。** `uncovered` 单列没有覆盖该格元的过境次数。已覆盖但未通过原工具有效掩膜的记录保留空值。解释前检查 `synthetic`、昼夜标记 `phase` 和不确定度 `uncertainty_k`。
* **ERA5。** 先在全球 0.25° 格网上选最近节点，再核对当前归档是否包含该节点。等距时优先选全球行号较小、再列号较小的节点。`expected_hours` 是查询区间的总小时数，`missing_hours` 统计缺少时间戳的小时。已有时间戳但值非有限时计入不合格。重复小时会报错。缺失时段不插值。

`--coverage` 只返回覆盖统计。`--compare` 按 UTC 标签比较合格月份，`shared` 为交集，`union` 为并集。每个来源当月只需一个合格标签就能计入交集，因此观测日期可能不同，小时记录也可能不完整。从月中开始可能排除标在月初的合成值。S3 地表温度和 ERA5 的 2 米气温应分别解读。

## 原生格网

在本仓库根目录为客户端环境安装可选读取器。选项 `native` 包含固定版本的 S1/S2 读取器和 HLS 栅格依赖，`s5p` 添加 S5P 库。各工具通过 `grits install` 创建的命令行环境单独维护。下方仅登记自己持有的数据，按实际位置替换路径。

```sh
python -m pip install ".[native,s5p]"
grits init cubes
grits --workspace cubes catalog add s1 S1_ROOT
grits --workspace cubes catalog add s2 S2_ROOT
grits --workspace cubes catalog add scl SCL_ROOT
grits --workspace cubes catalog add hls HLS_monthly.zarr
grits --workspace cubes catalog add s5p DATA/catalog/PLAN_ID.parquet
grits --workspace cubes catalog list
```

S1、S2 和 SCL 使用各自的目录根路径。配对归档迁移过时，先登记 `s2`，再在登记 `scl` 的命令后追加 `--old-roots OLD_S2 OLD_SCL`。两条旧路径必须逐字匹配 `companion.json` 的绑定信息。Zarr、Xarray 和 numcodecs 应与写入端版本一致。读取器会检查绑定与文件完整性。

```sh
grits --workspace cubes query --lon 113.971149 --lat 22.527422 --window-m 270 --tile 49QHE --track 49QHE_ASCENDING_TK11 --start 2025-12-01 --end 2026-01-01 --variables s1.vv s1.vh s2.ndvi --coverage
```

| 变量 | 参考格网与质量规则 | 时间和单位 |
| --- | --- | --- |
| `s1.vv`、`s1.vh` | 指定 MGRS 瓦片和一个月度轨道，使用配对掩膜和有限值 | 首日标注历月，dB |
| `s2.ndvi` | 10 米红光和近红外，配对 20 米 SCL。最近邻取类别 4、5、6。应用各波段比例与偏移，排除无效值、负反射率，要求两波段之和大于零 | UTC 逐景，无量纲 |
| `hls.ndvi` | 30 米月合成，含 NDVI、valid_obs、data_source。核对有效观测阈值、来源标志和 NDVI 范围 | 原有月合成，无量纲 |
| `s5p.no2` | OFFL 对流层柱浓度。无论指定多宽都读取中心所在的一个 0.01° 格元。可登记数据目录中的清单文件或含 catalog.parquet 的目录。保留有效零值和负值 | 按次过境，mol m⁻² |

S1、S2、HLS 和 Landsat L2 的窗口宽度为零时选中包含点的格元。其他宽度必须在所选每种格网上对应奇数个像元，每边至多 101 个。窗口以选中的格元为中心，跨越瓦片时停止。比较前核对返回的实际外边界。有效像元至少达到 80% 时才报告中位数。HLS 月度立方体和案例中按月汇总的逐景中位数采用不同口径。

```python
from grits_agent import GRiTS

db = GRiTS("cubes")
point = db.point(113.971149, 22.527422, 270)
variables = ["s2.ndvi", "hls.ndvi"]
print(db.compare(point, "2017-01-01", "2026-01-01", variables, tile="49QHE"))
```

交集和并集均按查询区间内的合格时间标签计算。从月中开始可能排除标在当月一日的月度结果。输入缺失时不计算多源交集。

## 案例汇总文件

```sh
grits series --demo
grits series --demo --month 2025-12
grits series --input EXPORTS --overlap s2 hls
grits --workspace study catalog add case EXPORTS
grits --workspace study series --local --overlap s1 s2 ntl s3 era5 hls s5p
```

前两条命令使用模拟数据。其他命令需要可信的本地导出文件，详见[案例方法](SHENZHEN.zh-CN.md#运行案例)。已安装的 `grits shenzhen` 仅使用两组公开标记。

| 文件 | 固定案例的输入 |
| --- | --- |
| `fine.json`、`landsat.json`、`context.json` | 三个[示例导出程序](../examples/shenzhen_bay)的结果 |
| `extra-qc.json` | 数组 `l30`、`s30`、`s5p`，记录含 `sensor`、UTC 日期 `day`、`accepted`、`value`。HLS 至少 65/81 个像元合格，S5P 用每月 1–5 日的单格值，单位为 mol m⁻²。未通过时填 null。 |
| `planet.json` | 2025 选景的 `date`、`pixels` 和 `usable`，可用比例至少 80% |
| `lidar.json` | GEDI02_A、ATL08 或 GLAH14 下存放 `year` 和 `scene_rows`，每行首项为带时区的时间戳，按 UTC 日期去重 |
| `phenocam.json` | 站点快照含 `snapshot`、`records`、`valid`、`scene_n`。核查后为零也属于结果。 |

可用 `grits_agent.series.synthetic()` 查看结构。程序按月汇总 HLS 逐景中位数，并将 S5P 窗口中位数转为 µmol m⁻²。复算这些物理量需要相应的本地导出文件。
