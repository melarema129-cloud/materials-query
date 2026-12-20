"""跑 data/eval_queries.json 的评估：逐条比较 LLM 解析结果与期望值

输出：
  1. 每条的对错明细
  2. 统计：解析正确率 / 端到端成功率
  3. 结果写进 data/eval_report.md
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv

load_dotenv(ROOT / ".env")

from agent.parser import parse_natural_query
from tools.mp_client import search_materials

EVAL_PATH = ROOT / "data" / "eval_queries.json"


def check_parse(got: dict, exp: dict) -> tuple[bool, list[str]]:
    """比较解析出来的 query 和期望值，返回 (是否全对, 差异列表)"""
    diffs = []
    exp_el = sorted(exp.get("expected_elements") or [])
    got_el = sorted(got.get("elements_include") or [])
    if exp_el != got_el:
        diffs.append(f"elements 期望{exp_el} 得到{got_el}")
    for k, ek in (("band_gap_min", "expected_band_gap_min"),
                  ("band_gap_max", "expected_band_gap_max")):
        e = exp.get(ek)
        g = got.get(k)
        if e is None and g is not None:
            diffs.append(f"{k} 期望None 得到{g}")
        elif e is not None:
            if g is None or abs(float(g) - float(e)) > 1e-6:
                diffs.append(f"{k} 期望{e} 得到{g}")
    exp_cs = exp.get("expected_crystal_system")
    got_cs = got.get("crystal_system")
    if exp_cs is not None:
        if not got_cs or str(got_cs).lower() != str(exp_cs).lower():
            diffs.append(f"crystal_system 期望{exp_cs} 得到{got_cs}")
    return len(diffs) == 0, diffs


def main():
    queries = json.loads(EVAL_PATH.read_text(encoding="utf-8"))
    results = []
    parse_ok = 0
    e2e_ok = 0

    for q in queries:
        qid = q["id"]
        text = q["query"]
        p = parse_natural_query(text)
        got = p.query.model_dump()
        ok, diffs = check_parse(got, q)

        r = search_materials(p.query, request_id=qid)
        returned = r.stats.returned_count
        total = r.stats.total_matched
        got_records = returned > 0

        if ok:
            parse_ok += 1
        e2e = ok and got_records
        if e2e:
            e2e_ok += 1

        results.append({
            "id": qid, "query": text, "parse_ok": ok, "diffs": diffs,
            "source": r.source, "returned": returned, "total": total,
            "e2e": e2e,
        })
        status = "OK " if ok else "BAD"
        print(f"[{qid}] {status} | 返回{returned}/{total} | {text[:30]}")
        if diffs:
            for d in diffs:
                print(f"       {d}")

    n = len(queries)
    print()
    print(f"解析正确: {parse_ok}/{n} ({parse_ok/n*100:.0f}%)")
    print(f"端到端正确: {e2e_ok}/{n} ({e2e_ok/n*100:.0f}%)")

    # 写报告
    lines = ["# 评测结果", "",
             f"- 测试集：`data/eval_queries.json`（{n} 条）",
             f"- 条件解析正确率：**{parse_ok}/{n}**",
             f"- 端到端成功率：**{e2e_ok}/{n}**", "",
             "| ID | 解析 | 返回条数 | 匹配总数 | 问题 |",
             "|---|---|---|---|---|"]
    for r in results:
        problem = "；".join(r["diffs"]) if r["diffs"] else ""
        lines.append(
            f"| {r['id']} | {'✅' if r['parse_ok'] else '❌'} | "
            f"{r['returned']} | {r['total']} | {problem} |")
    lines.append("")
    lines.append("> 解析正确率 = LLM 解析出的参数与期望完全一致；"
                 "端到端成功 = 解析正确且返回了结果。")
    (ROOT / "data" / "eval_report.md").write_text("\n".join(lines), encoding="utf-8")
    print("报告已写到 data/eval_report.md")


if __name__ == "__main__":
    main()
