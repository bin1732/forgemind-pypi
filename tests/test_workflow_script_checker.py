# Copyright (c) 2026 灵感引擎工坊 (bin1732)
# SPDX-License-Identifier: Apache-2.0

"""工作流脚本检查器:三类判据都要拿合成样本双向验证。

检查器自己错了,门禁就成了摆设 —— 而门禁的判据一旦宽松,红与绿都不再
说明问题。这里把三类判据各钉住一个方向,再加一个反向样本:

- 工作目录在本地不存在 → 只能记"没查",不能报"脚本缺失"。有些作业把
  源码 checkout 到别处,本地没 checkout 过;把"查不到"当成"没有",
  会让检查在本地恒红,真问题反被淹掉。
- 工作目录在、脚本不在 → 必须报出来。
- 工作目录在、脚本也在 → 不许报。
- 脚本引号写坏 → shell 自己的语法检查必须报出来;写对 → 不许报。
"""

import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "scripts"))

import check_workflow_scripts as cws  # noqa: E402


class TestScriptExistsVerification:
    """脚本存在性检查:能不能核对,与核对出来是什么,是两回事"""

    def test_absent_workdir_is_unverified_not_missing(self, tmp_path):
        """工作目录不在 → 不报缺失,只记没查"""
        problems, unverified = cws.check_script_exists(
            "标签", "python scripts/check_thing.py", str(tmp_path / "absent"), tmp_path
        )
        assert problems == [], "无法核对时不能报成缺失"
        assert unverified == 1, "无法核对的条数要记下来"

    def test_present_workdir_with_missing_script_is_reported(self, tmp_path):
        """工作目录在、脚本不在 → 必须报出来"""
        (tmp_path / "scripts").mkdir()
        (tmp_path / "scripts" / "other.py").write_text("", encoding="utf-8")
        problems, unverified = cws.check_script_exists(
            "标签", "python scripts/check_thing.py", str(tmp_path), tmp_path
        )
        assert unverified == 0
        assert len(problems) == 1, f"缺失的脚本没被报出来: {problems}"
        assert "check_thing.py" in problems[0]

    def test_present_script_is_not_reported(self, tmp_path):
        """工作目录在、脚本也在 → 不许报"""
        (tmp_path / "scripts").mkdir()
        (tmp_path / "scripts" / "check_thing.py").write_text("", encoding="utf-8")
        problems, unverified = cws.check_script_exists(
            "标签", "python scripts/check_thing.py", str(tmp_path), tmp_path
        )
        assert problems == []
        assert unverified == 0


class TestShellSyntax:
    """shell 语法检查:引号写坏必须被抓"""

    def test_unterminated_quote_is_caught(self):
        problems = cws.check_shell_syntax("标签", '{\n  echo "### 标题\n  echo ""\n}\n')
        assert problems, "引号没闭合必须报出来"
        assert "语法" in problems[0]

    def test_valid_script_is_not_reported(self):
        assert (
            cws.check_shell_syntax("标签", '{\n  echo "### 标题"\n  echo ""\n}\n') == []
        )

    def test_broken_script_is_caught_through_check_run(self):
        """check_run 也要把语法问题带出来(它是对外的入口)"""
        problems = cws.check_run("标签", '{\n  echo "### 标题\n  echo ""\n}\n')
        assert any("语法" in item for item in problems), problems


class TestJobGraph:
    """作业之间的引用:指向不存在的东西,会让整个工作流不被执行"""

    @staticmethod
    def _repo(tmp_path: Path, body: str) -> Path:
        wf = tmp_path / ".github" / "workflows"
        wf.mkdir(parents=True)
        (wf / "demo.yml").write_text(body, encoding="utf-8")
        return tmp_path

    def test_missing_needs_is_reported(self, tmp_path, capsys):
        """needs 指向不存在的作业 → 必须报出来"""
        repo = self._repo(
            tmp_path,
            "name: demo\n"
            "on: workflow_dispatch\n"
            "jobs:\n"
            "  a:\n"
            "    needs: 不存在的作业\n"
            "    runs-on: ubuntu-26.04\n"
            "    steps:\n"
            "      - run: echo hi\n",
        )
        assert cws.main(repo) == 1
        assert "不存在" in capsys.readouterr().out

    def test_missing_local_action_is_reported(self, tmp_path, capsys):
        """引用的本地 action 不在仓里 → 必须报出来"""
        repo = self._repo(
            tmp_path,
            "name: demo\n"
            "on: workflow_dispatch\n"
            "jobs:\n"
            "  a:\n"
            "    runs-on: ubuntu-26.04\n"
            "    steps:\n"
            "      - uses: ./.github/actions/没有这个action\n",
        )
        assert cws.main(repo) == 1
        assert "本地 action" in capsys.readouterr().out

    def test_dependency_cycle_is_reported(self, tmp_path, capsys):
        """作业依赖成环 → 必须报出来"""
        repo = self._repo(
            tmp_path,
            "name: demo\n"
            "on: workflow_dispatch\n"
            "jobs:\n"
            "  a:\n"
            "    needs: b\n"
            "    runs-on: ubuntu-26.04\n"
            "    steps:\n"
            "      - run: echo a\n"
            "  b:\n"
            "    needs: a\n"
            "    runs-on: ubuntu-26.04\n"
            "    steps:\n"
            "      - run: echo b\n",
        )
        assert cws.main(repo) == 1
        assert "成环" in capsys.readouterr().out

    def test_sound_workflow_passes(self, tmp_path, capsys):
        """引用都指得到 → 不许报"""
        repo = self._repo(
            tmp_path,
            "name: demo\n"
            "on: workflow_dispatch\n"
            "jobs:\n"
            "  a:\n"
            "    runs-on: ubuntu-26.04\n"
            "    steps:\n"
            "      - uses: actions/checkout@v7\n"
            "      - run: echo a\n"
            "  b:\n"
            "    needs: a\n"
            "    runs-on: ubuntu-26.04\n"
            "    steps:\n"
            "      - uses: actions/checkout@v7\n"
            "      - run: echo b\n",
        )
        assert cws.main(repo) == 0


class TestWorkingDirectorySemantics:
    """工作目录的拼法要按 GitHub 的真实语义:步骤级覆盖作业默认"""

    def test_step_working_directory_overrides_job_default(self, tmp_path):
        """步骤上的 working-directory 是覆盖,不是拼接"""
        (tmp_path / "scripts").mkdir()
        (tmp_path / "scripts" / "x.py").write_text("", encoding="utf-8")
        (tmp_path / "jobdir").mkdir()
        (tmp_path / "jobdir" / "scripts").mkdir()
        (tmp_path / "jobdir" / "scripts" / "y.py").write_text("", encoding="utf-8")
        # 工作目录是 jobdir,脚本写 scripts/y.py → 找得到
        problems, _ = cws.check_script_exists(
            "标签", "python scripts/y.py", "jobdir", tmp_path
        )
        assert problems == [], problems
        # 工作目录是 "."(覆盖),脚本写 scripts/x.py → 也找得到
        problems, _ = cws.check_script_exists(
            "标签", "python scripts/x.py", ".", tmp_path
        )
        assert problems == [], problems

    def test_parent_relative_script_is_verified(self, tmp_path):
        """../scripts/x.py 这种写法要能核对,而不是直接跳过"""
        (tmp_path / "scripts").mkdir()
        (tmp_path / "scripts" / "x.py").write_text("", encoding="utf-8")
        (tmp_path / "sub").mkdir()
        problems, _ = cws.check_script_exists(
            "标签", "python ../scripts/x.py", "sub", tmp_path
        )
        assert problems == [], problems
        problems, _ = cws.check_script_exists(
            "标签", "python ../scripts/没有这个.py", "sub", tmp_path
        )
        assert len(problems) == 1, problems


class TestPublishTriggerIsBranchLimited:
    """发布那条工作流的 push 触发必须限定分支"""

    def _workflow(self, push_block: str) -> dict:
        return {
            "on": {"push": push_block},
            "permissions": {"contents": "write"},
            "jobs": {"ship": {"runs-on": "ubuntu-26.04", "steps": []}},
        }

    def test_missing_branch_filter_is_reported(self, tmp_path):
        """没有分支过滤要报出来 —— 推到任何分支都会发布"""
        path = tmp_path / "ship.yml"
        problems = cws.check_publish_trigger_is_branch_limited(
            path, self._workflow({"paths-ignore": ["releases/**"]})
        )
        assert len(problems) == 1, problems
        assert "分支" in problems[0]

    def test_branch_filter_is_accepted(self, tmp_path):
        """有限定分支就不报"""
        path = tmp_path / "ship.yml"
        problems = cws.check_publish_trigger_is_branch_limited(
            path, self._workflow({"branches": ["main"], "paths-ignore": ["releases/**"]})
        )
        assert problems == [], problems

    def test_workflow_without_write_permission_is_not_judged(self, tmp_path):
        """只读的工作流(校验类)用不着限定分支"""
        path = tmp_path / "ci-lint.yml"
        data = self._workflow({"paths-ignore": ["releases/**"]})
        data["permissions"] = {"contents": "read"}
        problems = cws.check_publish_trigger_is_branch_limited(path, data)
        assert problems == [], problems

    def test_repository_workflows_satisfy_the_rule(self):
        """仓里的发布工作流真的要限定了"""
        import yaml

        root = Path(__file__).resolve().parent.parent / ".github/workflows"
        for path in sorted(root.glob("*.yml")):
            data = yaml.safe_load(path.read_text(encoding="utf-8"))
            problems = cws.check_publish_trigger_is_branch_limited(path, data)
            assert problems == [], f"{path.name}: {problems}"


class TestReleaseJobsAreRepoGuarded:
    """发布面相关的作业必须带仓库守卫,而且都指向同一个仓。

    少了守卫,镜像仓(公开仓的拷贝)会把发布那套流程原样再跑一遍:
    多平台那档白烧 macOS 配额(实测在镜像里排队 15 分钟被平台取消),
    验证那档拿镜像仓的提交去对公开仓的清单,报出来的是假红。
    """

    def _ship(self, **overrides) -> dict:
        data = {
            "name": "ship",
            "permissions": {"contents": "write"},
            "on": {"push": {"branches": ["main"]}},
            "jobs": {
                "publish": {
                    "if": "always() && github.repository == 'owner/pub'",
                    "runs-on": "ubuntu-26.04",
                    "steps": [{"run": "echo hi"}],
                }
            },
        }
        data.update(overrides)
        return data

    def _verify(self, condition: str | None) -> dict:
        job = {"runs-on": "ubuntu-26.04", "steps": [{"run": "echo hi"}]}
        if condition is not None:
            job["if"] = condition
        return {
            "name": "verify",
            "permissions": {"contents": "read"},
            "on": {"workflow_run": {"workflows": ["ship"], "types": ["completed"]}},
            "jobs": {"check": job},
        }

    def test_guarded_workflows_pass(self):
        problems = cws.check_release_jobs_are_repo_guarded(
            [("ship.yml", self._ship()), ("verify.yml", self._verify("github.repository == 'owner/pub'"))]
        )
        assert problems == [], problems

    def test_unguarded_job_is_reported(self):
        """少了守卫 → 必须报出来"""
        problems = cws.check_release_jobs_are_repo_guarded(
            [("ship.yml", self._ship()), ("verify.yml", self._verify(None))]
        )
        assert len(problems) == 1, problems
        assert "verify.yml" in problems[0]
        assert "仓库守卫" in problems[0]

    def test_different_repositories_are_reported(self):
        """两个发布面 → 必须报出来"""
        problems = cws.check_release_jobs_are_repo_guarded(
            [("ship.yml", self._ship()), ("verify.yml", self._verify("github.repository == 'owner/other'"))]
        )
        assert problems, problems
        assert "不同的仓" in problems[0] or "不一致" in problems[0]

    def test_two_publishers_are_reported(self):
        """两个带 contents: write 的工作流 → 必须报出来"""
        second = self._ship()
        second["jobs"]["publish"]["if"] = "github.repository == 'owner/other'"
        problems = cws.check_release_jobs_are_repo_guarded(
            [("ship.yml", self._ship()), ("ship2.yml", second)]
        )
        assert problems, problems
        assert "contents: write" in problems[0]

    def test_workflow_outside_release_surface_is_not_judged(self):
        """跟发布面无关的工作流不受这条判据管"""
        other = {
            "name": "ci",
            "permissions": {"contents": "read"},
            "on": {"push": {"branches": ["main"]}},
            "jobs": {"test": {"runs-on": "ubuntu-26.04", "steps": [{"run": "echo hi"}]}},
        }
        problems = cws.check_release_jobs_are_repo_guarded(
            [("ship.yml", self._ship()), ("ci.yml", other)]
        )
        assert problems == [], problems

    def test_repository_workflows_satisfy_the_rule(self):
        """仓里真的都带守卫 —— 这条判据不是空转"""
        import yaml

        root = Path(__file__).resolve().parent.parent / ".github/workflows"
        workflows = []
        for path in sorted(root.glob("*.yml")):
            workflows.append((path.name, yaml.safe_load(path.read_text(encoding="utf-8"))))
        problems = cws.check_release_jobs_are_repo_guarded(workflows)
        assert problems == [], problems


class TestTestWorkflowsActuallyRunTests:
    """声称要跑测试的作业,必须真的有跑测试的步骤。

    活证据:2026-11-01 那次重构把"完整规模重并发测试"的执行步骤一起
    删掉了,那条流水线从那天起每次 7 秒报绿,一个用例都没跑。
    """

    def _workflow(self, name: str, job: str, steps: list[dict]) -> tuple[str, dict]:
        return (
            f"{name}.yml",
            {
                "name": name,
                "jobs": {job: {"runs-on": "ubuntu-26.04", "steps": steps}},
            },
        )

    def test_claiming_tests_without_running_them_is_reported(self):
        problems = cws.check_test_workflows_actually_run_tests(
            [self._workflow("heavy-full", "heavy-full", [{"run": "echo hi"}])]
        )
        assert len(problems) == 1, problems
        assert "heavy-full" in problems[0]
        assert "没跑" in problems[0]

    def test_running_pytest_is_accepted(self):
        problems = cws.check_test_workflows_actually_run_tests(
            [self._workflow("heavy-full", "heavy-full", [{"run": "python -m pytest tests/ -m heavy"}])]
        )
        assert problems == [], problems

    def test_running_jest_is_accepted(self):
        problems = cws.check_test_workflows_actually_run_tests(
            [self._workflow("ForgeMind Desktop UI", "test-ui", [{"run": "npx jest --ci"}])]
        )
        assert problems == [], problems

    def test_workflow_without_test_claim_is_not_judged(self):
        problems = cws.check_test_workflows_actually_run_tests(
            [self._workflow("ship", "publish", [{"run": "echo hi"}])]
        )
        assert problems == [], problems

    def test_repository_workflows_satisfy_the_rule(self):
        """仓里真的都跑上了 —— 这条判据不是空转"""
        import yaml

        root = Path(__file__).resolve().parent.parent / ".github/workflows"
        workflows = []
        for path in sorted(root.glob("*.yml")):
            workflows.append((path.name, yaml.safe_load(path.read_text(encoding="utf-8"))))
        problems = cws.check_test_workflows_actually_run_tests(workflows)
        assert problems == [], problems


class TestConcurrencyGroupsAreNotShared:
    """两个工作流共用一个并发组,必然有一个被取消"""

    def test_shared_group_is_reported(self):
        """共用一组 → 必须报出来"""
        problems = cws.check_concurrency_groups_are_not_shared(
            [("verify.yml", "post-ship-${{ github.ref }}"),
             ("verify-live.yml", "post-ship-${{ github.ref }}")]
        )
        assert len(problems) == 1, problems
        assert "verify.yml" in problems[0] and "verify-live.yml" in problems[0]

    def test_distinct_groups_are_not_reported(self):
        """各用各的组 → 不许报"""
        problems = cws.check_concurrency_groups_are_not_shared(
            [("verify.yml", "verify-${{ github.ref }}"),
             ("verify-live.yml", "verify-live-${{ github.ref }}")]
        )
        assert problems == [], problems

    def test_same_literal_prefix_is_reported(self):
        """字面前缀相同 → 运行时可能落进同一组,必须报出来"""
        problems = cws.check_concurrency_groups_are_not_shared(
            [("verify.yml", "post-ship-${{ github.ref }}"),
             ("verify-live.yml", "post-ship-${{ github.ref_name }}")]
        )
        assert len(problems) == 1, problems
        assert "前缀" in problems[0]

    def test_prefix_helper(self):
        """前缀取的是第一个表达式之前的字面量"""
        assert cws.concurrency_group_prefix("verify-${{ github.ref }}") == "verify-"
        assert cws.concurrency_group_prefix("plain-group") == "plain-group"
        assert cws.concurrency_group_prefix("${{ github.ref }}") == ""

    def test_single_workflow_with_group_is_not_reported(self):
        """只有一个工作流声明了组 → 不许报"""
        problems = cws.check_concurrency_groups_are_not_shared(
            [("ship.yml", "ship-${{ github.ref }}")]
        )
        assert problems == [], problems

    def test_workflow_without_concurrency_block_has_no_group(self):
        """没声明并发组 → 取不到组,不参与判据"""
        assert cws.collect_concurrency_group({"jobs": {}}) is None
        assert cws.collect_concurrency_group({"concurrency": {}}) is None
        assert cws.collect_concurrency_group({"concurrency": {"group": "  "}}) is None
        assert cws.collect_concurrency_group({"concurrency": {"group": "x"}}) == "x"

    def test_repository_workflows_use_distinct_groups(self):
        """仓里的工作流真的各用各的组"""
        import yaml

        root = Path(__file__).resolve().parent.parent / ".github/workflows"
        groups = []
        for path in sorted(root.glob("*.yml")):
            data = yaml.safe_load(path.read_text(encoding="utf-8"))
            group = cws.collect_concurrency_group(data)
            if group is not None:
                groups.append((path.name, group))
        problems = cws.check_concurrency_groups_are_not_shared(groups)
        assert problems == [], problems

    def test_the_three_post_publish_verifications_are_separate(self):
        """三个发布后验证必须各有各的并发组 —— 这正是被取消过的那个坑"""
        import yaml

        root = Path(__file__).resolve().parent.parent / ".github/workflows"
        post_publish = []
        for name in ("verify.yml", "verify-live.yml", "verify-desktop.yml"):
            data = yaml.safe_load((root / name).read_text(encoding="utf-8"))
            # YAML 1.1 把键 on 解析成布尔 True,所以两种写法都得试。
            on = data.get("on")
            if not isinstance(on, dict):
                on = data.get(True) if isinstance(data.get(True), dict) else {}
            if "workflow_run" in on:
                post_publish.append((name, cws.collect_concurrency_group(data)))
        assert len(post_publish) == 3, f"发布后验证的工作流数不对: {post_publish}"
        for name, group in post_publish:
            assert group, f"{name} 没有声明并发组"
        groups = [g for _, g in post_publish]
        assert len(set(groups)) == len(groups), f"这几个工作流共用并发组: {post_publish}"


class TestSummaryGateContract:
    """汇总档的契约:四条都要双向验 —— 破坏哪一条都要报出来。

    活证据(公开仓 bin1732/forgemind-pypi,2026-11-28):汇总档的内联脚本
    没给 workflow_id,请求 404,什么也没汇总;continue-on-error 又把它自己
    的失败吞掉,流水线照样绿。它还只判"有没有运行记录",不判结论。
    """

    GATES = ("ci-security.yml", "ci-tests.yml", "ci-ui.yml", "ci-lint.yml")
    IGNORE = ["ci-status.json", "releases/**", "pypi/**"]

    def _tree(self, tmp_path, summary_extra="", gate_ignore=None, gates_js=None):
        """造一棵工作流树:四档门禁 + 一个汇总档。"""
        import yaml

        workflows_dir = tmp_path / ".github" / "workflows"
        workflows_dir.mkdir(parents=True)
        scripts_dir = tmp_path / "scripts"
        scripts_dir.mkdir()

        ignore = gate_ignore if gate_ignore is not None else self.IGNORE
        for gate in self.GATES:
            body = (
                "name: " + gate + "\n"
                "'on':\n"
                "  push:\n"
                "    branches: [main]\n"
                "    paths-ignore:\n"
                + "".join(f"    - {item}\n" for item in ignore)
                + "jobs:\n"
                "  job:\n"
                "    runs-on: ubuntu-26.04\n"
                "    steps:\n"
                "    - run: echo hi\n"
            )
            (workflows_dir / gate).write_text(body, encoding="utf-8")

        summary = (
            "name: summary\n"
            "'on':\n"
            "  push:\n"
            "    branches: [main]\n"
            "    paths-ignore:\n"
            + "".join(f"    - {item}\n" for item in self.IGNORE)
            + "permissions:\n"
            "  contents: read\n"
            "  actions: read\n"
            "jobs:\n"
            "  ci-status:\n"
            "    runs-on: ubuntu-26.04\n"
            + summary_extra
            + "    steps:\n"
            "    - uses: actions/checkout@v7\n"
            "    - run: python scripts/ci_status.py\n"
        )
        (workflows_dir / "ci-status.yml").write_text(summary, encoding="utf-8")

        gates_literal = ", ".join(f'"{g}"' for g in self.GATES)
        (scripts_dir / "ci_status.py").write_text(
            f"GATES = ({gates_literal},)\n", encoding="utf-8"
        )
        js_gates = gates_js if gates_js is not None else list(self.GATES)
        (scripts_dir / "gate_check.js").write_text(
            "const GATES = [" + ", ".join(f"'{g}'" for g in js_gates) + "];\n",
            encoding="utf-8",
        )

        workflows = []
        for path in sorted(workflows_dir.glob("*.yml")):
            workflows.append((path.name, yaml.safe_load(path.read_text(encoding="utf-8"))))
        return workflows

    def test_consistent_tree_has_no_problems(self, tmp_path):
        workflows = self._tree(tmp_path)
        gates = list(self.GATES)
        problems = cws.check_summary_gate_contract(workflows, tmp_path, gates)
        assert problems == [], problems
        assert cws.check_publish_gate_watches_same_gates(tmp_path, gates) == []

    def test_mismatched_path_filter_is_reported(self, tmp_path):
        """路径过滤不一致 —— 汇总档会在门禁没跑的时候跑起来(假红)。"""
        workflows = self._tree(tmp_path, gate_ignore=["ci-status.json", "releases/**"])
        problems = cws.check_summary_gate_contract(workflows, tmp_path, list(self.GATES))
        assert problems, "路径过滤不一致必须报出来"
        assert any("路径过滤不一致" in item for item in problems), problems

    def test_continue_on_error_is_reported(self, tmp_path):
        """汇总档吞掉自己的失败 —— 流水线会显示绿,而它压根没汇总成。"""
        workflows = self._tree(tmp_path, summary_extra="    continue-on-error: true\n")
        problems = cws.check_summary_gate_contract(workflows, tmp_path, list(self.GATES))
        assert any("continue-on-error" in item for item in problems), problems

    def test_missing_actions_permission_is_reported(self, tmp_path):
        workflows = self._tree(tmp_path)
        for name, data in workflows:
            if name == "ci-status.yml":
                data["permissions"] = {"contents": "read"}
        problems = cws.check_summary_gate_contract(workflows, tmp_path, list(self.GATES))
        assert any("actions: read" in item for item in problems), problems

    def test_missing_summary_script_is_reported(self, tmp_path):
        """汇总档不跑那个可测的脚本 —— 结论逻辑就退回没人测的内联写法。"""
        workflows = self._tree(tmp_path)
        for name, data in workflows:
            if name == "ci-status.yml":
                for job in (data.get("jobs") or {}).values():
                    job["steps"] = [
                        step
                        for step in job.get("steps") or []
                        if "ci_status.py" not in str(step.get("run", ""))
                    ]
        problems = cws.check_summary_gate_contract(workflows, tmp_path, list(self.GATES))
        assert any("ci_status.py" in item for item in problems), problems

    def test_missing_checkout_is_reported(self, tmp_path):
        workflows = self._tree(tmp_path)
        for name, data in workflows:
            if name == "ci-status.yml":
                for job in (data.get("jobs") or {}).values():
                    job["steps"] = [
                        step
                        for step in job.get("steps") or []
                        if "actions/checkout" not in str(step.get("uses", ""))
                    ]
        problems = cws.check_summary_gate_contract(workflows, tmp_path, list(self.GATES))
        assert any("检出代码" in item for item in problems), problems

    def test_publish_gate_watching_a_different_set_is_reported(self, tmp_path):
        """发布前那道关与汇总档看的不是同一批门禁 —— 少看的那一档红了没人拦。"""
        self._tree(tmp_path)
        problems = cws.check_publish_gate_watches_same_gates(
            tmp_path, list(self.GATES) + ["ci-extra.yml"]
        )
        assert problems, "两边看的门禁不一样必须报出来"
        assert "同一批" in problems[0]

    def test_real_repo_passes_the_contract(self):
        """真仓要过这一关 —— 判据自己也在被检查的那棵树里。"""
        assert cws.main(repo_root=REPO) == 0
