# Materials Query Agent MVP

自然语言材料查询助手。支持 3 类过滤条件：`elements_include`、`band_gap_min` / `band_gap_max`、`crystal_system`，以及 `limit`。

数值指标（`total_matched`、`sampled_count`、`returned_count`、`band_gap_mean`、`band_gap_values`、`most_stable_formula`、`most_stable_formation_energy`）全部由 Python 根据查询结果计算。LLM 只用于参数解析，以及可选的一句话摘要润色；润色结果会做数字/化学式校验，失败则回退到确定性模板。

未配置 `MP_API_KEY`、API 超时、429、5xx 或 0 条结果时，系统会降级处理，不会抛出未捕获异常。

## Requirements

- Python >= 3.10
- pydantic >= 2

## Setup

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

`.env` 中的密钥均为可选：

- `MP_API_KEY`：Materials Project API key。留空则使用 `data/fallback_sample.json` 离线演示数据。
- `OPENAI_API_KEY` / `OPENAI_BASE_URL` / `OPENAI_MODEL`：OpenAI 兼容接口。留空则使用规则解析器。

不要把真实密钥提交到仓库。

## Run the app (primary)

FastAPI + native Endfield HTML/CSS/JS（等高线背景、空心水印、无整页刷新的面板切换与动效）：

```bash
uvicorn server:app --host 127.0.0.1 --port 8000
```

打开 <http://127.0.0.1:8000/>。静态资源在 `web/`，技能等高线等素材 vendored 自 [endfield-ui-skill](https://github.com/hhikr/endfield-ui-skill)（无游戏素材）。支持结果导出 CSV / JSON。`MP_API_KEY` / `OPENAI_*` 从环境变量读取。

可选遗留 Streamlit 入口：`streamlit run app.py`（或 `streamlit_app.py`）。

默认示例查询：

```text
找带隙 1.0-1.5 eV、含锂的立方晶系材料
```

离线模式下，该查询会命中演示缓存中的含锂立方材料，并展示摘要、带隙直方图和材料表。

侧边栏可查看当前数据源（`MP API` 或离线缓存）、`allow_fallback_on_error` 开关、解析后的 query JSON、warnings，以及 `parser_ms` / `mp_ms` / `total_ms`。

## Run tests

```bash
pytest -v
```

测试覆盖 schema 修复、解析重试与规则回退、MP 客户端降级/重试/统计，以及摘要反幻觉校验。

## Offline smoke check

```bash
python - <<'PY'
from agent.parser import parse_natural_query
from agent.summarizer import summarize_results
from tools.mp_client import search_materials

text = "找带隙 1.0-1.5 eV、含锂的立方晶系材料"
parsed = parse_natural_query(text)
result = search_materials(parsed.query, api_key=None)
summary = summarize_results(result.stats)
print(parsed.query.model_dump())
print(result.source, result.stats.model_dump())
print(summary)
assert result.records
assert result.stats.band_gap_values
assert str(result.stats.total_matched) in summary
assert result.stats.most_stable_formula in summary
PY
```

## Project layout

```text
app.py
agent/          schema, parser, summarizer, JSON logging
tools/          Materials Project REST client + fallback cache
data/           fallback_sample.json, eval_queries.json
tests/          pytest suite
```

## Notes

- 在线查询直接调用 Materials Project Summary REST API（`httpx` + `X-API-KEY`），不依赖 `mp-api` / `pymatgen`。
- 有 API key 且请求失败时，默认返回空结果；只有打开 `allow_fallback_on_error` 才会改用离线缓存。
- `data/fallback_sample.json` 是演示用样本，部分带隙为便于离线演示而整理，不应当作权威实验值。
- 每个阶段（`parser`、`mp_client`、`summarizer`）都会输出一行结构化 JSON 日志，且不会记录 API key。

## Evaluation

评测集：data/eval_queries.json（20 条，中英各半，覆盖 3 类过滤条件组合）。

| 指标 | 结果 |
|---|---|
| 条件解析正确率 | **20 / 20** |
| 端到端成功率 | **20 / 20** |

- **条件解析正确率** = LLM 解析出的参数与人工标注的期望值完全一致
- **端到端成功** = 解析正确，且 Materials Project API 返回了非空结果

运行：python run_eval.py，结果写到 data/eval_report.md。
