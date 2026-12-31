# 查询本地数据立方体

[首页](../README.zh-CN.md) · [English](USAGE.md) · [AI 接入](AGENT.zh-CN.md) · [深圳湾方法](SHENZHEN.zh-CN.md)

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
* 每个工作区的 `.grits/` 保存本地路径，每类输入一条登记。请保持该目录私有，仅登记可信且稳定的输入。多个版本或同名变量有冲突时另建工作区。每个表格或案例文件不超过 32 MiB。

如只给坐标和日期，可省略 `--variables`。程序会尝试当前已登记的所有可查询变量。对上表还需传入精确的窗口宽度 90 米。原生投影栅格默认取包含点的单格。S1、S2 只在空间匹配唯一时自动选瓦片。多瓦片或多轨道时返回 `needs_selection` 和候选项，传入 `--tile` 或 `--track` 后重新查询。`outside_grid` 表示所选投影格网未覆盖完整窗口。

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

投影栅格宽度为零时选中包含点的格元。其他宽度必须在所选每种格网上对应奇数个像元，每边至多 101 个。窗口以选中的格元为中心，跨越瓦片时停止。比较前核对返回的实际外边界。有效像元至少达到 80% 时才报告中位数。HLS 月度立方体和案例中按月汇总的逐景中位数采用不同口径。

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
