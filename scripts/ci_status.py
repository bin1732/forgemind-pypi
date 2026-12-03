#!/usr/bin/env python3
# Copyright (c) 2026 灵感引擎工坊 (bin1732)
# SPDX-License-Identifier: Apache-2.0
"""汇总门禁结论:四档门禁,任一档红或缺记录都不算通过。

这一档以前是工作流里的一段内联脚本,有两处要命的地方:

  * 它的 API 调用没给 workflow_id,请求被拼成 /actions/workflows//runs,
    平台回 404 —— 它压根没汇总到任何东西,而 continue-on-error 又把它
    自己的失败吞了,流水线照样显示绿。
  * 它只判"有没有运行记录",不判结论 —— 某一档红着,汇总档照样报绿。
    README 里"任一档红就不算通过"那一行,说的不是代码做的事。

所以"结论怎么算"放在这个文件里:它能单独跑,也能用假数据双向验
(全绿要过、某一档红要拦、缺记录要拦、还在跑要继续等)。

用法:
    python scripts/ci_status.py            # 用环境变量里的上下文跑
    python scripts/ci_status.py --dry-run  # 只打印会问什么,不真的问
"""

from __future__ import annotations

import argparse
import json
import os
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass

# 要汇总的那几档门禁。**与发布前那道关(scripts/gate_check.js)看的必须是
# 同一批** —— 两处各抄一份的话,迟早有一处少抄一档,而少抄的那一档红了
# 没人拦。scripts/check_workflow_scripts.py 会核对这两个清单一致。
GATES: tuple[str, ...] = (
    "ci-security.yml",
    "ci-tests.yml",
    "ci-ui.yml",
    "ci-lint.yml",
)

# 跑完了但不算绿的状态。
NOT_GREEN = ("failure", "cancelled", "skipped", "timed_out", "action_required", "stale")

# 还没跑完的状态(结论为空,状态在这些里)。
PENDING = ("queued", "in_progress", "waiting", "requested", "pending", "")

# 等多久算"这一档压根不会跑"。路径过滤掉的提交不会有运行记录,而汇总档
# 与那几档门禁的路径过滤完全一致 —— 汇总档自己跑起来了,那几档就该有
# 运行记录。所以给一段宽限:宽限过了还没有,就是有问题,不是还没开始。
DEFAULT_GRACE_S = 180
DEFAULT_TIMEOUT_S = 2700
DEFAULT_POLL_S = 30


@dataclass(frozen=True)
class Run:
    """一次工作流运行。字段与平台返回的原始字段同名,便于对照。"""

    workflow: str
    run_id: int
    status: str
    conclusion: str | None
    head_sha: str
    event: str
    url: str = ""


@dataclass(frozen=True)
class Verdict:
    """一档门禁的结论。"""

    workflow: str
    state: str  # success / failed / missing / pending
    detail: str
    run_id: int | None = None

    @property
    def ok(self) -> bool:
        return self.state == "success"


def _workflow_of(payload: Mapping) -> str:
    """从平台返回的运行里取出它属于哪一档工作流(取路径的最后一段)。"""
    path = str(payload.get("path") or "")
    return path.rsplit("/", 1)[-1] if path else ""


def runs_from_payload(payloads: Iterable[Mapping]) -> list[Run]:
    """把平台返回的运行列表转成 Run 列表。"""
    out: list[Run] = []
    for item in payloads:
        out.append(
            Run(
                workflow=_workflow_of(item),
                run_id=int(item.get("id") or 0),
                status=str(item.get("status") or ""),
                conclusion=item.get("conclusion"),
                head_sha=str(item.get("head_sha") or ""),
                event=str(item.get("event") or ""),
                url=str(item.get("html_url") or ""),
            )
        )
    return out


def pick_run(runs: Sequence[Run], workflow: str, sha: str, event: str = "") -> Run | None:
    """挑出"这一档在这个提交上的那次运行"。

    同一个提交上可能有不止一次运行(推送触发一次、定时触发一次)。
    优先取事件与当前一致的那次 —— 定时跑的那次即使绿了,也不代表这次
    推送的门禁绿了。
    """
    candidates = [r for r in runs if r.workflow == workflow and r.head_sha == sha]
    if not candidates:
        return None
    if event:
        same_event = [r for r in candidates if r.event == event]
        if same_event:
            candidates = same_event
    return candidates[0]


def verdict_for(workflow: str, runs: Sequence[Run], sha: str, event: str = "") -> Verdict:
    """算一档门禁的结论。"""
    run = pick_run(runs, workflow, sha, event)
    if run is None:
        return Verdict(workflow, "missing", "这个提交上没有运行记录")
    if run.conclusion is None:
        if run.status in PENDING:
            return Verdict(workflow, "pending", f"还在跑(状态 {run.status})", run.run_id)
        return Verdict(workflow, "pending", f"状态未知({run.status})", run.run_id)
    if run.conclusion == "success":
        return Verdict(workflow, "success", "绿", run.run_id)
    return Verdict(workflow, "failed", f"结论是 {run.conclusion}", run.run_id)


def decide(verdicts: Mapping[str, Verdict]) -> tuple[bool, str]:
    """所有门禁都绿才算通过。缺记录与还在跑都算不通过。"""
    bad = [v for v in verdicts.values() if not v.ok]
    if not bad:
        return True, "四档门禁全绿"
    parts = "; ".join(f"{v.workflow}={v.detail}" for v in bad)
    return False, f"门禁没全绿:{parts}"


def render_table(verdicts: Mapping[str, Verdict], sha: str) -> str:
    """汇总面板(Markdown 表格)。"""
    lines = ["### 校验结论", "", "| 工作流 | 结论 |", "| --- | --- |"]
    for workflow in GATES:
        verdict = verdicts.get(workflow)
        if verdict is None:
            lines.append(f"| {workflow} | 没问 |")
        elif verdict.state == "success":
            lines.append(f"| {workflow} | 绿 |")
        elif verdict.state == "pending":
            lines.append(f"| {workflow} | 还在跑 |")
        elif verdict.state == "missing":
            lines.append(f"| {workflow} | 没有运行记录 |")
        else:
            lines.append(f"| {workflow} | 红({verdict.detail}) |")
    lines += ["", f"提交: {sha}"]
    return "\n".join(lines)


class GitHub:
    """只做一件事:把某几档工作流的运行记录取回来。"""

    def __init__(self, token: str, owner: str, repo: str, api_url: str = "https://api.github.com"):
        self.token = token
        self.owner = owner
        self.repo = repo
        self.api_url = api_url.rstrip("/")

    def _get(self, path: str) -> object:
        request = urllib.request.Request(
            f"{self.api_url}{path}",
            headers={
                "Authorization": f"Bearer {self.token}",
                "Accept": "application/vnd.github+json",
                "User-Agent": "forgemind-ci-status",
            },
        )
        with urllib.request.urlopen(request, timeout=60) as response:
            return json.loads(response.read().decode())

    def repo_runs(self, per_page: int = 100) -> list[Run]:
        """整个仓最近的运行(一次调用问全部工作流)。"""
        payload = self._get(f"/repos/{self.owner}/{self.repo}/actions/runs?per_page={per_page}")
        assert isinstance(payload, dict)
        return runs_from_payload(payload.get("workflow_runs") or [])

    def workflow_runs(self, workflow: str, per_page: int = 50) -> list[Run]:
        """某一档工作流的运行记录。"""
        payload = self._get(
            f"/repos/{self.owner}/{self.repo}/actions/workflows/{workflow}/runs?per_page={per_page}"
        )
        assert isinstance(payload, dict)
        return runs_from_payload(payload.get("workflow_runs") or [])


def collect_verdicts(
    client: GitHub,
    sha: str,
    event: str = "",
    workflows: Sequence[str] = GATES,
) -> dict[str, Verdict]:
    """问一次,算出各档当前的结论。

    先用"整个仓的运行"一次问完(一次调用);某一档在里头找不到,再单独
    问那一档 —— 仓里跑得多的时候,最近的 100 条里可能挤掉了我们要找的
    那一条。
    """
    runs = client.repo_runs()
    verdicts: dict[str, Verdict] = {}
    for workflow in workflows:
        verdict = verdict_for(workflow, runs, sha, event)
        if verdict.state == "missing":
            verdict = verdict_for(workflow, client.workflow_runs(workflow), sha, event)
        verdicts[workflow] = verdict
    return verdicts


def wait_for_verdicts(
    client: GitHub,
    sha: str,
    event: str = "",
    workflows: Sequence[str] = GATES,
    timeout_s: int = DEFAULT_TIMEOUT_S,
    grace_s: int = DEFAULT_GRACE_S,
    poll_s: int = DEFAULT_POLL_S,
    sleep: Callable[[float], None] = time.sleep,
    monotonic: Callable[[], float] = time.monotonic,
    log: Callable[[str], None] = print,
) -> dict[str, Verdict]:
    """等到各档都跑完,再给结论。

    宽限期过了还没有运行记录,就不是"还没开始",而是这一档压根没被触发
    —— 那要报出来,不能当成正常。
    """
    started = monotonic()
    deadline = started + timeout_s
    verdicts: dict[str, Verdict] = {}
    while True:
        verdicts = collect_verdicts(client, sha, event, workflows)
        log("门禁状态:" + " ".join(f"{k}={v.state}" for k, v in verdicts.items()))
        if all(v.state in ("success", "failed") for v in verdicts.values()):
            return verdicts
        if all(v.state == "missing" for v in verdicts.values()):
            # 全都没有:等过了宽限就是"这次提交不触发它们"。
            if monotonic() - started > grace_s:
                return verdicts
        if monotonic() >= deadline:
            return verdicts
        sleep(poll_s)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="汇总门禁结论")
    parser.add_argument("--dry-run", action="store_true", help="只打印要问什么,不真的问")
    args = parser.parse_args(argv)

    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_PAT") or ""
    repository = os.environ.get("GITHUB_REPOSITORY", "")
    sha = os.environ.get("GITHUB_SHA", "")
    event = os.environ.get("GITHUB_EVENT_NAME", "")
    summary_path = os.environ.get("GITHUB_STEP_SUMMARY", "")

    if args.dry_run:
        print("要汇总的门禁:" + ", ".join(GATES))
        return 0

    if not token or not repository or not sha:
        print("缺少上下文:GITHUB_TOKEN / GITHUB_REPOSITORY / GITHUB_SHA 至少要有一个是空的")
        return 2
    owner, _, repo = repository.partition("/")
    client = GitHub(token, owner, repo, os.environ.get("GITHUB_API_URL", "https://api.github.com"))

    timeout_s = int(os.environ.get("CI_STATUS_TIMEOUT_S", DEFAULT_TIMEOUT_S))
    grace_s = int(os.environ.get("CI_STATUS_GRACE_S", DEFAULT_GRACE_S))
    poll_s = int(os.environ.get("CI_STATUS_POLL_S", DEFAULT_POLL_S))

    verdicts = wait_for_verdicts(
        client,
        sha,
        event=event,
        timeout_s=timeout_s,
        grace_s=grace_s,
        poll_s=poll_s,
    )
    ok, reason = decide(verdicts)
    table = render_table(verdicts, sha)
    if summary_path:
        with open(summary_path, "a", encoding="utf-8") as handle:
            handle.write(table + "\n")
    print(table)
    if not ok:
        print("FAIL:" + reason)
        return 1
    print("OK:" + reason)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
