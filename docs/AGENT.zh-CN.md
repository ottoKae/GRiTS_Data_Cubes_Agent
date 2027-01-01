# 将 GRiTS 接入 AI 助手

[首页](../README.zh-CN.md) · [English](AGENT.md) · [本地工作区](USAGE.zh-CN.md) · [安全说明](../SECURITY.md) · [项目与 Explorer](PROJECTS.zh-CN.md)

## 接入一个客户端

在可信的仓库目录中使用 Python 3.12 安装 MCP 扩展。以下命令假定 AI 客户端可以找到同一环境中的 `grits`。若找不到，将命令里的 `grits mcp` 换成打印出的解释器绝对路径，后接 `-I -B -m grits_agent mcp`。

```sh
python -m pip install ".[agent]"
python -c "import sys; print(sys.executable)"
codex mcp add grits -- grits mcp
codex mcp get grits
```

在新会话中使用。仓库内附 [Codex 技能](../.agents/skills/grits-agent/SKILL.md)。在其他项目中使用时，可把技能安装到该项目的技能目录。MCP 工具也可以独立使用。[Codex MCP 配置](https://developers.openai.com/codex/mcp) · [技能说明](https://developers.openai.com/codex/skills)

其他客户端可以使用同一解释器和参数配置 stdio 服务。客户端的模型理解自然语言并决定调用顺序。服务端使用本地 Python，不需要额外模型密钥，也不内置收费推理服务。客户端自身的计费和数据处理政策仍然适用。

## 试一个问题

> 2017–2025 年深圳湾 S2 样本中，HLS 额外覆盖多少个月？还有哪些缺口？

调用 `shenzhen_coverage`，传入 `start="2017-01"`、`stop="2026-01"`。S2 有 58 个月合格，HLS 有 84 个月合格，其中 53 个月共同合格。HLS 新增 31 个月，合计 89/108，另有 19 个月无合格景。这里使用公开标记，HLS 可能复用 S2 影像。不能据此推断同日覆盖和 NDVI 数值。

| 默认工具 | 能回答的问题 |
| --- | --- |
| `search_products` | 用英文关键词或工具 ID 查格网、单位、数据获取与质控规则。目录不代表本地或线上库存。 |
| `shenzhen_coverage` | 按实测月度合格标记统计，`details=true` 可列出各月情况。 |
| `demo_series`、`demo_overlap` | 2025 年 11、12 月的**模拟**记录、状态和月份交集 |
| `software_plan` | 预览指定 ID 或任务组合的软件版本和命令，不执行安装。 |

`investigate` 提示词引导客户端先选产品、再查询证据。所有工具只读。文件登记、任意路径、程序执行、下单和写入均不作为 MCP 工具开放。

## 可选工作区

只有在获准向 AI 客户端提供结果时，才另行添加带本地工作区的服务。先[登记可信输入](USAGE.zh-CN.md)，将以下路径替换成绝对路径，有空格时加引号。

```sh
codex mcp add grits-local -- /absolute/path/to/python -I -B -m grits_agent --workspace /absolute/path/to/study mcp
```

这个服务另有 `local_catalog`、`query_series`、`local_case` 三个工具。先看覆盖和实际空间范围，获准后再看记录。工具省略源记录编号和原始路径，但坐标、变量名、单位、覆盖、日期和数值可能进入 AI 客户端。单变量的详细结果超过 250 条时需缩小时间范围。详细来源和报错请在本机命令行查看。元数据中不要填写凭据、个人信息或私有路径。

`needs_selection` 表示需要从候选瓦片或轨道中选择，`outside_grid` 表示所选窗口、格元或最近气象节点超出归档范围。`missing_input` 表示缺少登记或输入文件，`outside_sample` 表示超出案例时段，`no_record` 表示无记录，`rejected` 表示已有记录但全部未通过质控，`partial` 表示合格与不可用的记录或月份并存。`pass` 可以含有效零值。ERA5 同时报告应有小时数和缺少的小时数。其他本地时序按返回记录计数，S3 另列未覆盖格元的过境次数。

若工作区包含 `project.yaml`，还可调用只读的 `project_status` 查看已登记的标签月、质控和预算摘要。此工具不返回项目名称和边界。其他已授权的工作区工具仍可能返回位置或数值。项目初始化、下载、更新和导出均可[用普通程序完成](PROJECTS.zh-CN.md)，不需要配置 MCP。

### 用同一个坐标提问

*“请查东经 113.971149°、北纬 22.527422°，从 2025 年 12 月 1 日到 2026 年 1 月 1 日，不含结束日。哪些月份同时有合格的 Landsat 植被指数、校正夜光、地表温度和 2 米气温？请先报告质量统计。”*

先从 `local_catalog` 核对 `landsat.ndvi`、`ntl.a2`、`s3.lst` 和 `era5.t2m`。调用 `query_series` 时设 `window_m=0`，先取 `view="coverage"`，再取 `view="compare"`。缺少归档时说明缺哪一类。地表温度区分昼夜，共同月份仅要求各来源在该月有一条合格记录。建议每次最多请求十天的逐小时明细。[登记方法与取样规则](USAGE.zh-CN.md#一个坐标查四个来源)

### 先查本地缺口

*“下载之前，先查这个位置 2017 至 2025 年的本地数据。各产品还需要检索哪些时段？”*

先检查 `local_catalog` 返回的 `reader_issues`，把 S2/SCL 版本不匹配与数据缺口分开报告，保留现有环境。从 `plannable` 选择变量，缺少的输入也要显式列出。调用 `query_series`，设 `view="plan"`，UTC 日期从 `2017-01-01` 到 `2026-01-01`，不含结束日。分开报告本地登记、待选轨道或瓦片、全部未通过质控的时段和待检索窗口。逐景产品的空月份只提示应核对目录，不能据此断言线上有数据、推算文件数和费用或认定用户批准下载。超过 250 个窗口请分段查询。MCP 无权扫描目录、修改登记或运行建议中的帮助命令。[规划口径](USAGE.zh-CN.md#规划待检索时段)

### 按区域提问

在服务的 Python 环境中安装 [`regions` 扩展](REGIONS.zh-CN.md)，并先由工作区所有者在本地保存所需行政区。通过 `local_catalog` 检查 `regions`、`regional_batches` 和原生归档。

*“用工作区里的 bay 边界，查 2025 年 11 月 14 日的夜光和气温。先说明各自覆盖情况，再按格网报告有效像元数。只查本地。”*

调用 `query_series`，传入 `region="bay"`、`variables=["ntl.a2","era5.t2m"]`、`start="2025-11-14"`、`end="2025-11-15"`。先选 `view="coverage"`，再按需选 `view="records"`。也可用 `bbox=[113.96,22.49,114.01,22.54]` 代替名称。不要同时传点位参数。按格网区分 `total`、`covered`、`valid` 与中位数，注明部分相交或没有节点。工具不接收文件路径，不能写入工作区。

## 在线检索

预览区域任务时，在获得用户同意后，向 `online_plan` 传入 `region` 或 `bbox` 和 `build=true`。说明可能披露的检索范围。边界编辑、确认下载和写库由用户通过命令行或 Python 完成。

*“查深圳湾公开点位东经 113.971149°、北纬 22.527422° 在 2025 年 12 月的本地 A2 夜光和 S3 地表温度。允许向公开目录查询缺口。列出每项的来源、范围和估算 MiB，停在下载之前。”*

只有允许将坐标或格网、日期和产品发送给公开目录时，才启用此工作区服务。以下示例使用独立名称，原有离线服务保持不变。

```sh
codex mcp add grits-online -- /absolute/path/to/python -I -B -m grits_agent --workspace /absolute/path/to/study mcp --online
```

调用 `online_plan`，指定 `variables=["ntl.a2","s3.lst"]`、`start="2025-12-01"` 和 `end="2026-01-01"`。工具先核对本地记录。分开报告传输量未知、仅供参考和查询不完整的情况，说明每个工具实际能执行哪一步。任务编号不代表授权。MCP 无法确认任务、安装软件或下载数据。由用户在[命令行或 Python](USAGE.zh-CN.md#在线检索)中核对并确认。如果未提供此工具，请保留离线规划结果。

预览[七源建库](USAGE.zh-CN.md#自动建库与登记)时使用 `build=true`，窗口宽度为零。例如，“只预览深圳湾这个点在 2025 年 11 月 14 日的 A2 夜光、SLSTR 地表温度和 ERA5 气温。说明每项的空间范围、候选数和限额要求，先不要下载。” 选择 `ntl.a2`、`s3.lst` 和 `era5.t2m`，结束日设为 11 月 15 日。区分三者的空间尺度。ERA5 的 `reference_bytes` 指全球文件，逐小时子集的大小可能未知。用户在 MCP 之外确认并完成建库后，检查 `local_catalog`，再调用 `query_series`，分别报告未覆盖的过境、质控未通过的记录和缺失小时。

仅预览点位产品时，可用 `point_cube=true` 预览 [S1、S2、HLS 或 Landsat 点位建库](USAGE.zh-CN.md#point-cube)。例如，要求“核对深圳湾这个点 2025 年 11 月的 VV、VH 和 HLS NDVI，按轨道列出候选和认证要求，先不要下载”。说明 `reference_bytes` 的含义，传输量未知时保留 `null`。请用户自行确认单项限额。登记成功后，用相同坐标、`window_m=0` 运行 `query_series`，逐源说明合格记录、缺口和共同月份。

## 断开服务

移除服务时按名称执行 `codex mcp remove grits`、`codex mcp remove grits-local` 或 `codex mcp remove grits-online`。这一步不改变数据立方体和 Python 环境。
