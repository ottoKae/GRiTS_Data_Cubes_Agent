# GRiTS 数据立方体规范 v0.1

[系列总览](../../README.zh-CN.md) · [English](README.md) · [JSON Schema](../../src/grits_agent/cube.schema.json) · [12 份产品描述](../../src/grits_agent/tools.json)

**工作草案。** 产品描述说明一个数据集合如何组织地点、时间和测量值。Schema 校验单份描述。目录为每个工具列出一份代表性描述，具体产品变体和本机库存仍需单独核对。

[查看 README 中的调用架构](../../README.zh-CN.md#grits-agent-如何工作)

## 一份描述需要哪些信息

每份描述包含 `version`、`id`、`repository` 和 `access`，并记录以下七类信息。

| 字段 | 产品描述必填 | 读取具体归档时核实 |
| --- | --- | --- |
| `spatial` | 空间参考与观测范围 | 栅格核对坐标系、仿射变换、轴顺序、形状、中心或边界。站点、激光足迹和条带保留原始几何、标识及已知的定位不确定性。 |
| `temporal` | 时间尺度与计时基准 | 时间戳或区间、日历和时区。同时保留观测时间和筛选或合成标签。 |
| `variables` | 至少一个变量名及其单位 | 波段顺序、数据类型、填充值、缩放系数、偏移量、解码单位和处理顺序。 |
| `quality` | 筛选条件和缺失值约定 | 掩膜、标志位定义、合格数量、分母和剔除原因。 |
| `provenance` | 产品和来源标识 | 集合版本、场景或 granule ID、处理版本、选择参数和已有的校验值。 |
| `storage` | 存储形式 | 在选取窗口前核对目录、索引键、分组、分块和完成标记。 |
| `update` | 更新键与版本策略 | 替换时核实来源版本，记录修订过程，检查写入是否完整、有无重复键。 |

产品描述帮助选型。实际坐标、数值和来源记录由归档提供。Schema 只能检查字段结构，无法据此认证数据完整性、物理量纲或空间配准。现有数据立方体无需增加额外文件。

## 多源对照的步骤

1. 在声明的空间参考中定位样区或点位。对北向上的栅格，按从零起算的 `(行、列、高、宽)` 记录窗口，按西、南、东、北顺序记录外缘。四条边都相符才能称为同一空间范围。
2. 保留各自的时间轴。查询使用左闭右开区间 `[start, end)`，请求服务时按接口转换端点。地面相机保留站点地方标准时，年度嵌入保留整年时间范围。
3. 先做产品质控再汇总。需要共用像元时，说明位置集合如何构造。即使结果为空，也报告通过数量和分母。
4. 明确匹配规则，例如相同场景 ID、区间重叠、带容差的最近时刻。返回原始标识、时间和偏差。发生重采样时记录方法。
5. 保留各自的数据形式。可以用 MGRS 瓦片检索激光足迹，结果仍为足迹。0.25° 气温节点可提供区域背景，不能解释成 10 米样区测量。

## 校验目录

在仓库根目录使用 Python 3.12 和开发依赖运行。

```sh
python -m pip install ".[dev]"
python examples/series.py --find temperature
```

```python
import json
from pathlib import Path
from jsonschema import Draft202012Validator

folder = Path("src/grits_agent")
schema = json.loads((folder / "cube.schema.json").read_text(encoding="utf-8"))
profiles = json.loads((folder / "tools.json").read_text(encoding="utf-8"))
Draft202012Validator.check_schema(schema)
validator = Draft202012Validator(schema)
for profile in profiles:
    validator.validate(profile)
print(len(profiles))
```

[离线测试](../../tests/test_series_guide.py)还检查 ID 唯一性、双语项目链接、示例窗口与缺口处理。[深圳湾案例](../SHENZHEN.zh-CN.md)包括九类时序及三项补充覆盖核查。账户条件和使用条款请查各项目及数据提供方。

## 审核工具更新

**各仓库独立发布，Agent 统一维护兼容清单。** 数据源仓库负责数据发现、认证、建库、格式版本、质控和各自的测试。Agent 维护查询接口、读取器和 [versions.json](../../src/grits_agent/versions.json)。工具升级、Agent 采纳和数据重建是三个独立决定。

在 Agent 仓库根目录运行[检查脚本](../../scripts/providers.py)。使用 Python 3.12 和 Git，无需安装其他生产工具。第一条检查同级目录中的独立仓库，只读各仓库已经提交的 HEAD。后两条联网查看公开 main，分别检查全部工具和两个指定工具。

```sh
python scripts/providers.py --root ..
python scripts/providers.py --github
python scripts/providers.py --github ntl s3
```

本地目录与仓库名不一致时，可加 `--checkout ntl=PATH_TO_CHECKOUT`，每个工具指定一次。路径相对于当前工作目录。`metadata_modified=true` 表示存在未提交的包元数据，版本比较仍使用已提交内容。请勿公开本地检查结果。

脚本读取完整提交号及对应的项目元数据，支持 40 位和 64 位提交号。HLS 和 NTL 的动态版本按源码中的字面量读取，全程不导入生产工具。结果逐库列出。

| 状态 | 维护动作 |
| --- | --- |
| `pinned` | 仍指向相同提交。 |
| `revision_changed` | 版本号相同，检查提交差异。本地历史完整时，`readme_only=true` 表示只改了首页，可保留原固定版本。 |
| `version_changed` | 对照发行说明、数据格式与迁移要求，评估是否采纳。 |
| `review_contract` | 核对包名、Python 约束、命令、依赖组和版本。先解决接口变化。 |
| `unavailable` | 未能验证，检查网络、工作树和版本来源。保留现有清单。 |

决定采纳后，**一次只选择一个已审核的公开提交**。下面以 NTL 为例，将 `FULL_COMMIT` 替换为核实过的完整提交号。在干净的 Agent 分支操作，使用独立测试环境。

```sh
python scripts/providers.py --github --prepare ntl@FULL_COMMIT
git diff -- src/grits_agent/versions.json pyproject.toml
python -m pip install ".[dev,agent]"
python -m pytest -q -p no:cacheprovider tests/test_client.py tests/test_planning.py tests/test_updates.py tests/test_mcp.py
```

`--prepare` 再次核对远端 main 和接口，仅修改本地 Agent 清单及相应的直接读取依赖。远端已移动时需重审。脚本不会修改其他仓库、提交、推送或发布。元数据一致只说明可以进入测试。

在独立环境验证该工具的安装和命令，重跑受影响的生产端微型样本、原生读取和回归测试。对照旧立方体的空间参考、单位、时间标签、质量规则及缺测口径。若涉及格式迁移，另写迁移说明并单独验证。通过 Agent 的 PR 和兼容性检查后，再让用户[按需更新](../USAGE.zh-CN.md#更新已安装的工具)。回退时恢复已验证的 Agent 版本及其清单，保留原数据。

## 新增独立工具

1. 在新工具自己的仓库维护生产代码、安装包、许可和质量验证。记录一个通过测试且可公开下载的提交。
2. 在 [tools.json](../../src/grits_agent/tools.json) 增加一份通过 Schema 的产品说明，再在 [versions.json](../../src/grits_agent/versions.json) 用相同 ID 登记包名、版本、完整提交、Python 约束、安装所需的可选依赖组和可执行命令。同步双语导航和工具数。CLI、MCP 与 Python 共用目录。
3. 先在空环境执行安装预览、安装和帮助命令。需要时再把 ID 加入 [任务组合](../../src/grits_agent/manager.py)。现有用户更新 Agent 后即可选择这个工具，无需手动连接另一套 MCP 服务。
4. 新数据可以先通过 [表格约定](../USAGE.zh-CN.md#接入表格) 使用。增加直接读取原生格式的能力时，再添加读取函数和生产端写出的微型测试。复核网格原点、单位、时间边界、有效值与缺失规则，分别声明实测和模拟验证的范围。
