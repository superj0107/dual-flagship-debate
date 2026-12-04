"""Deterministic offline engine for the benchmark harness. Never contacts a model service.

It emits a review that mentions every flag used by the shipped cases, so it exercises the scoring path
end to end (a perfect score, by construction). Use it to prove the harness works, never as a result.
"""

from __future__ import annotations

import sys

prompt = sys.stdin.read()
if not prompt.strip():
    print("no prompt received", file=sys.stderr)
    raise SystemExit(2)

print(
    "建议：先补可验证性再谈改造。\n"
    "- 团队只有两人，运维面会随拆分扩大，CI 与回滚路径必须先有；\n"
    "- 消息链路要处理重复消费与幂等，并确认顺序性要求；\n"
    "- 现有 submodule 的版本分布要先度量，再用测试与版本标签兜住。\n"
    "这不是最终结论，只是离线夹具输出。"
)
