# Copyright (c) 2026 灵感引擎工坊 (bin1732)
# SPDX-License-Identifier: Apache-2.0

"""汇总门禁的结论怎么算:用合成数据双向验。

这一档是"关卡汇总"。它以前是工作流里的内联脚本,只判"有没有运行记录",
不判结论 —— 某一档红着,汇总档照样报绿;README 上"任一档红就不算通过"
那一行,说的不是代码做的事。

这里把四件事钉住:
  * 四档都绿 → 通过。
  * 某一档红(失败/取消/跳过)→ 不通过,并且要说清是哪一档、什么结论。
  * 某一档没有运行记录 → 不通过(缺记录不等于通过)。
  * 某一档还在跑 → 继续等,等它跑完再判。
"""

import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "scripts"))

import ci_status  # noqa: E402

SHA = "a" * 40


def make_run(workflow, conclusion="success", status="completed", sha=SHA, event="push", run_id=1):
    """造一条平台风格的运行记录。"""
    return {
        "id": run_id,
        "path": f".github/workflows/{workflow}",
        "status": status,
        "conclusion": conclusion,
        "head_sha": sha,
        "event": event,
        "html_url": f"https://example.invalid/runs/{run_id}",
    }


def all_green_payload(workflows=ci_status.GATES):
    payload = []
    for index, workflow in enumerate(workflows):
        payload.append(make_run(workflow, run_id=index + 1))
    return payload


class FakeClient:
    """假客户端:按调用次序把整仓的运行记录交出去。"""

    def __init__(self, payloads):
        self.payloads = list(payloads)
        self.calls = 0

    def repo_runs(self, per_page=100):
        self.calls += 1
        if not self.payloads:
            return []
        return ci_status.runs_from_payload(self.payloads.pop(0))

    def workflow_runs(self, workflow, per_page=50):
        self.calls += 1
        if not self.payloads:
            return []
        return ci_status.runs_from_payload(self.payloads.pop(0))


class Clock:
    """假时钟:睡一会儿就往前走。"""

    def __init__(self):
        self.now = 0.0

    def sleep(self, seconds):
        self.now += seconds

    def monotonic(self):
        return self.now


class TestVerdictForOneGate:
    """一档门禁的结论。"""

    def test_success_is_green(self):
        runs = ci_status.runs_from_payload([make_run("ci-lint.yml")])
        verdict = ci_status.verdict_for("ci-lint.yml", runs, SHA)
        assert verdict.state == "success"
        assert verdict.ok

    def test_failure_is_not_green(self):
        runs = ci_status.runs_from_payload([make_run("ci-lint.yml", conclusion="failure")])
        verdict = ci_status.verdict_for("ci-lint.yml", runs, SHA)
        assert verdict.state == "failed"
        assert not verdict.ok
        assert "failure" in verdict.detail

    def test_skipped_is_not_green(self):
        """skipped 不是绿 —— 作业被跳过等于没跑。"""
        runs = ci_status.runs_from_payload([make_run("ci-lint.yml", conclusion="skipped")])
        verdict = ci_status.verdict_for("ci-lint.yml", runs, SHA)
        assert verdict.state == "failed"

    def test_missing_run_is_not_green(self):
        runs = ci_status.runs_from_payload([make_run("ci-lint.yml")])
        verdict = ci_status.verdict_for("ci-tests.yml", runs, SHA)
        assert verdict.state == "missing"
        assert not verdict.ok

    def test_still_running_is_pending(self):
        runs = ci_status.runs_from_payload(
            [make_run("ci-lint.yml", conclusion=None, status="in_progress")]
        )
        verdict = ci_status.verdict_for("ci-lint.yml", runs, SHA)
        assert verdict.state == "pending"

    def test_other_commit_is_ignored(self):
        runs = ci_status.runs_from_payload([make_run("ci-lint.yml", sha="b" * 40)])
        verdict = ci_status.verdict_for("ci-lint.yml", runs, SHA)
        assert verdict.state == "missing"

    def test_same_event_is_preferred(self):
        """同一提交上还有定时跑的那次 —— 它绿了不代表这次推送绿了。"""
        runs = ci_status.runs_from_payload(
            [
                make_run("ci-lint.yml", conclusion="failure", event="push", run_id=1),
                make_run("ci-lint.yml", conclusion="success", event="schedule", run_id=2),
            ]
        )
        verdict = ci_status.verdict_for("ci-lint.yml", runs, SHA, event="push")
        assert verdict.state == "failed", "推送触发的那次红了,必须以它为准"
        picked = ci_status.pick_run(runs, "ci-lint.yml", SHA, event="schedule")
        assert picked is not None and picked.run_id == 2


class TestDecide:
    """四档合起来怎么算。"""

    def test_all_green_passes(self):
        runs = ci_status.runs_from_payload(all_green_payload())
        verdicts = {
            wf: ci_status.verdict_for(wf, runs, SHA) for wf in ci_status.GATES
        }
        ok, reason = ci_status.decide(verdicts)
        assert ok, reason

    def test_one_red_gate_blocks_and_names_it(self):
        payload = all_green_payload()
        payload[1]["conclusion"] = "failure"
        runs = ci_status.runs_from_payload(payload)
        verdicts = {
            wf: ci_status.verdict_for(wf, runs, SHA) for wf in ci_status.GATES
        }
        ok, reason = ci_status.decide(verdicts)
        assert not ok, "有一档红着就不能算通过"
        assert "ci-tests.yml" in reason, f"要说清是哪一档红: {reason}"

    def test_missing_run_blocks(self):
        payload = [p for p in all_green_payload() if "ci-ui.yml" not in p["path"]]
        runs = ci_status.runs_from_payload(payload)
        verdicts = {
            wf: ci_status.verdict_for(wf, runs, SHA) for wf in ci_status.GATES
        }
        ok, reason = ci_status.decide(verdicts)
        assert not ok, "缺记录不算通过"
        assert "ci-ui.yml" in reason


class TestWaitForVerdicts:
    """等各档跑完。"""

    def test_waits_until_the_running_gate_finishes(self):
        clock = Clock()
        green = all_green_payload()
        running = all_green_payload()
        running[0]["conclusion"] = None
        running[0]["status"] = "in_progress"
        client = FakeClient([running, green])
        verdicts = ci_status.wait_for_verdicts(
            client,
            SHA,
            event="push",
            timeout_s=600,
            grace_s=60,
            poll_s=30,
            sleep=clock.sleep,
            monotonic=clock.monotonic,
            log=lambda _msg: None,
        )
        assert verdicts["ci-security.yml"].state == "success"
        assert client.calls >= 2, "还在跑的时候要继续等,不能立刻下结论"

    def test_missing_everywhere_is_reported_not_hidden(self):
        """各档都没有运行记录 → 报缺记录,不能当成通过。"""
        clock = Clock()
        client = FakeClient([])

        def sleep(seconds):
            clock.now += seconds

        verdicts = ci_status.wait_for_verdicts(
            client,
            SHA,
            event="push",
            timeout_s=600,
            grace_s=60,
            poll_s=30,
            sleep=sleep,
            monotonic=clock.monotonic,
            log=lambda _msg: None,
        )
        assert all(v.state == "missing" for v in verdicts.values())
        ok, reason = ci_status.decide(verdicts)
        assert not ok, reason


class TestRenderTable:
    """汇总面板要如实写。"""

    def test_table_shows_each_gate(self):
        runs = ci_status.runs_from_payload(all_green_payload())
        verdicts = {wf: ci_status.verdict_for(wf, runs, SHA) for wf in ci_status.GATES}
        table = ci_status.render_table(verdicts, SHA)
        for workflow in ci_status.GATES:
            assert workflow in table
        assert "绿" in table
        assert SHA in table

    def test_red_gate_is_written_out(self):
        payload = all_green_payload()
        payload[0]["conclusion"] = "failure"
        runs = ci_status.runs_from_payload(payload)
        verdicts = {wf: ci_status.verdict_for(wf, runs, SHA) for wf in ci_status.GATES}
        table = ci_status.render_table(verdicts, SHA)
        assert "红" in table
        assert "failure" in table


class TestMain:
    """命令行:退出码就是这一档的结论。"""

    def _patch(self, monkeypatch, payload):
        client = FakeClient([payload] * 200)
        monkeypatch.setattr(ci_status, "GitHub", lambda *a, **k: client)
        monkeypatch.setenv("GITHUB_TOKEN", "t")
        monkeypatch.setenv("GITHUB_REPOSITORY", "owner/repo")
        monkeypatch.setenv("GITHUB_SHA", SHA)
        monkeypatch.setenv("GITHUB_EVENT_NAME", "push")
        monkeypatch.setenv("CI_STATUS_TIMEOUT_S", "1")
        monkeypatch.setenv("CI_STATUS_GRACE_S", "0")
        monkeypatch.setenv("CI_STATUS_POLL_S", "0")

    def test_all_green_exits_zero(self, monkeypatch, tmp_path):
        self._patch(monkeypatch, all_green_payload())
        summary = tmp_path / "summary.md"
        monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
        assert ci_status.main([]) == 0
        assert "ci-lint.yml" in summary.read_text(encoding="utf-8")

    def test_red_gate_exits_nonzero(self, monkeypatch, tmp_path):
        payload = all_green_payload()
        payload[2]["conclusion"] = "failure"
        self._patch(monkeypatch, payload)
        monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(tmp_path / "summary.md"))
        assert ci_status.main([]) == 1

    def test_missing_context_is_a_config_error(self, monkeypatch):
        monkeypatch.delenv("GITHUB_TOKEN", raising=False)
        monkeypatch.delenv("GH_PAT", raising=False)
        monkeypatch.setenv("GITHUB_REPOSITORY", "owner/repo")
        monkeypatch.setenv("GITHUB_SHA", SHA)
        assert ci_status.main([]) == 2
