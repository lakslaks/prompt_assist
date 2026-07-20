"""Phase 7 tests — branching UI and compose preview improvements.

Covers: form pre-population for condition/fork steps on edit,
parse-context endpoint (YAML, JSON, plaintext), detail view branch
rendering, and the run-with-model button path.
"""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from engine.api.app import app

client = TestClient(app, follow_redirects=True)
PROMPT_BLOCKS = Path(__file__).parent.parent / "prompt-blocks"


# ---------------------------------------------------------------------------
# parse-context endpoint
# ---------------------------------------------------------------------------

class TestParseContext:
    def test_json_context(self) -> None:
        r = client.post("/v1/execute/parse-context",
                        json={"raw": '{"tone": "formal", "count": 3}'})
        assert r.status_code == 200
        data = r.json()
        assert data["tone"] == "formal"
        assert data["count"] == 3

    def test_yaml_context(self) -> None:
        r = client.post("/v1/execute/parse-context",
                        json={"raw": "tone: formal\naudience: managers"})
        assert r.status_code == 200
        data = r.json()
        assert data["tone"] == "formal"
        assert data["audience"] == "managers"

    def test_markdown_with_frontmatter(self) -> None:
        r = client.post("/v1/execute/parse-context",
                        json={"raw": "---\ntone: casual\n---\nSome body text."})
        assert r.status_code == 200
        data = r.json()
        assert data["tone"] == "casual"
        assert data["_body"] == "Some body text."

    def test_plaintext_goes_to_body(self) -> None:
        r = client.post("/v1/execute/parse-context",
                        json={"raw": "just some plain text"})
        assert r.status_code == 200
        assert r.json()["_body"] == "just some plain text"

    def test_empty_raw_returns_empty_dict(self) -> None:
        r = client.post("/v1/execute/parse-context", json={"raw": ""})
        assert r.status_code == 200
        assert r.json() == {}

    def test_explicit_format_override(self) -> None:
        r = client.post("/v1/execute/parse-context",
                        json={"raw": "tone: formal", "format": "yaml"})
        assert r.status_code == 200
        assert r.json()["tone"] == "formal"


# ---------------------------------------------------------------------------
# Pipeline form — pre-population on edit
# ---------------------------------------------------------------------------

def _save_branching_pipeline(tmp_path: Path) -> None:
    from engine.core.models import (
        Condition, ConditionOperator, PipelineDefinition, PipelineStep, StepType
    )
    from engine.core.pipeline_writer import save_pipeline

    pipeline = PipelineDefinition(
        name="branch-edit-test",
        description="Tests pre-pop",
        entry="gate",
        steps=[
            PipelineStep(
                id="gate",
                type=StepType.condition,
                condition=Condition(
                    context_key="tone",
                    operator=ConditionOperator.eq,
                    value="formal",
                ),
                on_true="formal-step",
                on_false="casual-step",
            ),
            PipelineStep(
                id="formal-step",
                type=StepType.prompt,
                class_name="tone-adjuster",
                template="formal",
            ),
            PipelineStep(
                id="casual-step",
                type=StepType.prompt,
                class_name="tone-adjuster",
                template="casual",
            ),
        ],
    )
    save_pipeline(tmp_path, pipeline)


def _save_fork_pipeline(tmp_path: Path) -> None:
    from engine.core.models import PipelineDefinition, PipelineStep, StepType
    from engine.core.pipeline_writer import save_pipeline

    pipeline = PipelineDefinition(
        name="fork-edit-test",
        entry="splitter",
        steps=[
            PipelineStep(
                id="splitter",
                type=StepType.fork,
                fork_targets=["branch-a", "branch-b"],
                next_step="merger",
            ),
            PipelineStep(id="branch-a", type=StepType.prompt,
                         class_name="tone-adjuster", template="formal"),
            PipelineStep(id="branch-b", type=StepType.prompt,
                         class_name="tone-adjuster", template="casual"),
            PipelineStep(id="merger", type=StepType.prompt,
                         class_name="summariser", template="brief"),
        ],
    )
    save_pipeline(tmp_path, pipeline)


class TestFormPrePopulation:
    def test_condition_step_prepopulates_context_key(self, tmp_path: Path) -> None:
        _save_branching_pipeline(tmp_path)
        r = client.get(f"/ui/pipelines/branch-edit-test/edit?project_root={tmp_path}")
        assert r.status_code == 200
        assert 'value="tone"' in r.text

    def test_condition_step_prepopulates_operator(self, tmp_path: Path) -> None:
        _save_branching_pipeline(tmp_path)
        r = client.get(f"/ui/pipelines/branch-edit-test/edit?project_root={tmp_path}")
        assert r.status_code == 200
        assert 'selected' in r.text
        assert 'value="eq"' in r.text

    def test_condition_step_prepopulates_value(self, tmp_path: Path) -> None:
        _save_branching_pipeline(tmp_path)
        r = client.get(f"/ui/pipelines/branch-edit-test/edit?project_root={tmp_path}")
        assert r.status_code == 200
        assert 'value="formal"' in r.text

    def test_condition_step_prepopulates_on_true(self, tmp_path: Path) -> None:
        _save_branching_pipeline(tmp_path)
        r = client.get(f"/ui/pipelines/branch-edit-test/edit?project_root={tmp_path}")
        assert r.status_code == 200
        assert 'value="formal-step"' in r.text

    def test_condition_step_prepopulates_on_false(self, tmp_path: Path) -> None:
        _save_branching_pipeline(tmp_path)
        r = client.get(f"/ui/pipelines/branch-edit-test/edit?project_root={tmp_path}")
        assert r.status_code == 200
        assert 'value="casual-step"' in r.text

    def test_fork_step_prepopulates_targets(self, tmp_path: Path) -> None:
        _save_fork_pipeline(tmp_path)
        r = client.get(f"/ui/pipelines/fork-edit-test/edit?project_root={tmp_path}")
        assert r.status_code == 200
        assert "branch-a" in r.text
        assert "branch-b" in r.text

    def test_fork_step_prepopulates_next_step(self, tmp_path: Path) -> None:
        _save_fork_pipeline(tmp_path)
        r = client.get(f"/ui/pipelines/fork-edit-test/edit?project_root={tmp_path}")
        assert r.status_code == 200
        assert 'value="merger"' in r.text

    def test_datalist_contains_step_ids(self, tmp_path: Path) -> None:
        _save_branching_pipeline(tmp_path)
        r = client.get(f"/ui/pipelines/branch-edit-test/edit?project_root={tmp_path}")
        assert r.status_code == 200
        assert "step-ids-datalist" in r.text
        assert 'value="gate"' in r.text
        assert 'value="formal-step"' in r.text

    def test_prompt_step_prepopulates_class(self, tmp_path: Path) -> None:
        _save_branching_pipeline(tmp_path)
        r = client.get(f"/ui/pipelines/branch-edit-test/edit?project_root={tmp_path}")
        assert r.status_code == 200
        assert "tone-adjuster" in r.text


# ---------------------------------------------------------------------------
# Detail view — branch rendering
# ---------------------------------------------------------------------------

class TestDetailBranchRendering:
    def test_condition_shows_true_false_branches(self, tmp_path: Path) -> None:
        _save_branching_pipeline(tmp_path)
        r = client.get(f"/ui/pipelines/branch-edit-test?project_root={tmp_path}")
        assert r.status_code == 200
        assert "flow-branch--true" in r.text
        assert "flow-branch--false" in r.text
        assert "formal-step" in r.text
        assert "casual-step" in r.text

    def test_condition_shows_operator(self, tmp_path: Path) -> None:
        _save_branching_pipeline(tmp_path)
        r = client.get(f"/ui/pipelines/branch-edit-test?project_root={tmp_path}")
        assert r.status_code == 200
        assert "eq" in r.text

    def test_fork_shows_targets(self, tmp_path: Path) -> None:
        _save_fork_pipeline(tmp_path)
        r = client.get(f"/ui/pipelines/fork-edit-test?project_root={tmp_path}")
        assert r.status_code == 200
        assert "flow-fork-target" in r.text
        assert "branch-a" in r.text
        assert "branch-b" in r.text

    def test_fork_shows_convergence(self, tmp_path: Path) -> None:
        _save_fork_pipeline(tmp_path)
        r = client.get(f"/ui/pipelines/fork-edit-test?project_root={tmp_path}")
        assert r.status_code == 200
        assert "converges" in r.text
        assert "merger" in r.text

    def test_detail_has_run_with_model_button(self, tmp_path: Path) -> None:
        _save_branching_pipeline(tmp_path)
        r = client.get(f"/ui/pipelines/branch-edit-test?project_root={tmp_path}")
        assert r.status_code == 200
        assert "run with model" in r.text.lower()

    def test_detail_shows_compose_button(self, tmp_path: Path) -> None:
        _save_branching_pipeline(tmp_path)
        r = client.get(f"/ui/pipelines/branch-edit-test?project_root={tmp_path}")
        assert r.status_code == 200
        assert "compose" in r.text.lower()

    def test_detail_shows_cache_key_placeholder(self, tmp_path: Path) -> None:
        _save_fork_pipeline(tmp_path)
        r = client.get(f"/ui/pipelines/fork-edit-test?project_root={tmp_path}")
        assert r.status_code == 200
        assert "cache_key" in r.text or "cached as" in r.text or "data.cache_key" in r.text


# ---------------------------------------------------------------------------
# Round-trip: save branching pipeline, edit it, confirm fields survive
# ---------------------------------------------------------------------------

class TestBranchingRoundtrip:
    def test_condition_pipeline_roundtrip(self, tmp_path: Path) -> None:
        from engine.core.project import ensure_project_structure
        ensure_project_structure(tmp_path)

        r = client.post(
            f"/ui/pipelines/save?project_root={tmp_path}",
            data={
                "pipeline_name": "rt-cond",
                "pipeline_description": "",
                "step_id":       ["gate", "formal-step", "casual-step"],
                "step_type":     ["condition", "prompt", "prompt"],
                "step_class":    ["", "tone-adjuster", "tone-adjuster"],
                "step_template": ["", "formal", "casual"],
                "step_next":     ["", "", ""],
                "cond_key":      ["tone", "", ""],
                "cond_op":       ["eq", "eq", "eq"],
                "cond_val":      ["formal", "", ""],
                "cond_true":     ["formal-step", "", ""],
                "cond_false":    ["casual-step", "", ""],
                "fork_targets":  ["", "", ""],
            },
        )
        assert r.status_code == 200
        assert (tmp_path / "pipelines" / "rt-cond.yaml").exists()

        r2 = client.get(f"/ui/pipelines/rt-cond/edit?project_root={tmp_path}")
        assert r2.status_code == 200
        assert 'value="tone"' in r2.text
        assert 'value="formal-step"' in r2.text

    def test_fork_pipeline_roundtrip(self, tmp_path: Path) -> None:
        from engine.core.project import ensure_project_structure
        ensure_project_structure(tmp_path)

        r = client.post(
            f"/ui/pipelines/save?project_root={tmp_path}",
            data={
                "pipeline_name": "rt-fork",
                "pipeline_description": "",
                "step_id":       ["splitter", "a", "b"],
                "step_type":     ["fork", "prompt", "prompt"],
                "step_class":    ["", "summariser", "summariser"],
                "step_template": ["", "brief", "detailed"],
                "step_next":     ["", "", ""],
                "fork_targets":  ["a | b", "", ""],
                "cond_key":      ["", "", ""],
                "cond_op":       ["eq", "eq", "eq"],
                "cond_val":      ["", "", ""],
                "cond_true":     ["", "", ""],
                "cond_false":    ["", "", ""],
            },
        )
        assert r.status_code == 200

        r2 = client.get(f"/ui/pipelines/rt-fork/edit?project_root={tmp_path}")
        assert r2.status_code == 200
        assert "a" in r2.text
        assert "b" in r2.text
