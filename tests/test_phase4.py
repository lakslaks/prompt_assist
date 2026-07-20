"""Phase 4 tests — pipeline builder: writer, form parser, and UI routes."""

from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient

from engine.api.app import app

client = TestClient(app, follow_redirects=True)


# ---------------------------------------------------------------------------
# Pipeline writer
# ---------------------------------------------------------------------------

class TestPipelineWriter:
    def test_save_creates_yaml(self, tmp_path: Path) -> None:
        from engine.core.models import PipelineDefinition, PipelineStep, StepType
        from engine.core.pipeline_writer import save_pipeline

        pipeline = PipelineDefinition(
            name="test-pipe",
            description="A test",
            entry="s1",
            steps=[
                PipelineStep(id="s1", type=StepType.prompt,
                             class_name="tone-adjuster", template="formal"),
            ],
        )
        path = save_pipeline(tmp_path, pipeline)
        assert path.exists()
        assert path.name == "test-pipe.yaml"

    def test_saved_yaml_is_readable(self, tmp_path: Path) -> None:
        from engine.core.models import PipelineDefinition, PipelineStep, StepType
        from engine.core.pipeline_writer import save_pipeline
        from engine.core.project import load_pipeline

        pipeline = PipelineDefinition(
            name="roundtrip",
            entry="s1",
            steps=[
                PipelineStep(id="s1", type=StepType.prompt,
                             class_name="summariser", template="brief",
                             next_step=None),
            ],
        )
        save_pipeline(tmp_path, pipeline)
        loaded = load_pipeline(tmp_path, "roundtrip")
        assert loaded.name == "roundtrip"
        assert loaded.steps[0].class_name == "summariser"

    def test_save_condition_step(self, tmp_path: Path) -> None:
        from engine.core.models import (
            Condition, ConditionOperator, PipelineDefinition, PipelineStep, StepType
        )
        from engine.core.pipeline_writer import save_pipeline
        from engine.core.project import load_pipeline

        pipeline = PipelineDefinition(
            name="cond-pipe",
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
                PipelineStep(id="formal-step", type=StepType.prompt,
                             class_name="tone-adjuster", template="formal"),
                PipelineStep(id="casual-step", type=StepType.prompt,
                             class_name="tone-adjuster", template="casual"),
            ],
        )
        save_pipeline(tmp_path, pipeline)
        loaded = load_pipeline(tmp_path, "cond-pipe")
        gate = loaded.steps[0]
        assert gate.condition.context_key == "tone"
        assert gate.condition.operator == ConditionOperator.eq
        assert gate.on_true == "formal-step"

    def test_save_fork_step(self, tmp_path: Path) -> None:
        from engine.core.models import PipelineDefinition, PipelineStep, StepType
        from engine.core.pipeline_writer import save_pipeline
        from engine.core.project import load_pipeline

        pipeline = PipelineDefinition(
            name="fork-pipe",
            entry="splitter",
            steps=[
                PipelineStep(id="splitter", type=StepType.fork,
                             fork_targets=["branch-a", "branch-b"]),
                PipelineStep(id="branch-a", type=StepType.prompt,
                             class_name="tone-adjuster", template="formal"),
                PipelineStep(id="branch-b", type=StepType.prompt,
                             class_name="tone-adjuster", template="casual"),
            ],
        )
        save_pipeline(tmp_path, pipeline)
        loaded = load_pipeline(tmp_path, "fork-pipe")
        assert loaded.steps[0].fork_targets == ["branch-a", "branch-b"]

    def test_delete_pipeline(self, tmp_path: Path) -> None:
        from engine.core.models import PipelineDefinition
        from engine.core.pipeline_writer import delete_pipeline, save_pipeline

        pipeline = PipelineDefinition(name="to-delete", entry="s1", steps=[])
        save_pipeline(tmp_path, pipeline)
        assert (tmp_path / "pipelines" / "to-delete.yaml").exists()

        result = delete_pipeline(tmp_path, "to-delete")
        assert result is True
        assert not (tmp_path / "pipelines" / "to-delete.yaml").exists()

    def test_delete_nonexistent_returns_false(self, tmp_path: Path) -> None:
        from engine.core.pipeline_writer import delete_pipeline
        assert delete_pipeline(tmp_path, "ghost") is False


# ---------------------------------------------------------------------------
# Form parser
# ---------------------------------------------------------------------------

class TestFormParser:
    def test_parse_prompt_step(self) -> None:
        from engine.core.pipeline_writer import parse_steps_from_form
        from engine.core.models import StepType

        steps = parse_steps_from_form({
            "step_id":       ["s1"],
            "step_type":     ["prompt"],
            "step_class":    ["tone-adjuster"],
            "step_template": ["formal"],
            "step_next":     [""],
        })
        assert len(steps) == 1
        assert steps[0].id == "s1"
        assert steps[0].type == StepType.prompt
        assert steps[0].class_name == "tone-adjuster"
        assert steps[0].template == "formal"

    def test_parse_condition_step(self) -> None:
        from engine.core.pipeline_writer import parse_steps_from_form
        from engine.core.models import ConditionOperator, StepType

        steps = parse_steps_from_form({
            "step_id":    ["gate"],
            "step_type":  ["condition"],
            "step_class": [""],
            "step_template": [""],
            "step_next":  [""],
            "cond_key":   ["tone"],
            "cond_op":    ["eq"],
            "cond_val":   ["formal"],
            "cond_true":  ["step-a"],
            "cond_false": ["step-b"],
            "fork_targets": [""],
        })
        assert steps[0].type == StepType.condition
        assert steps[0].condition.context_key == "tone"
        assert steps[0].condition.operator == ConditionOperator.eq
        assert steps[0].on_true == "step-a"

    def test_parse_fork_step(self) -> None:
        from engine.core.pipeline_writer import parse_steps_from_form
        from engine.core.models import StepType

        steps = parse_steps_from_form({
            "step_id":       ["splitter"],
            "step_type":     ["fork"],
            "step_class":    [""],
            "step_template": [""],
            "step_next":     ["merger"],
            "fork_targets":  ["branch-a | branch-b"],
            "cond_key": [""], "cond_op": ["eq"],
            "cond_val": [""], "cond_true": [""], "cond_false": [""],
        })
        assert steps[0].type == StepType.fork
        assert steps[0].fork_targets == ["branch-a", "branch-b"]
        assert steps[0].next_step == "merger"

    def test_empty_step_ids_are_skipped(self) -> None:
        from engine.core.pipeline_writer import parse_steps_from_form
        steps = parse_steps_from_form({
            "step_id": ["", "  ", "real-step"],
            "step_type": ["prompt", "prompt", "prompt"],
            "step_class": ["", "", "summariser"],
            "step_template": ["", "", "brief"],
            "step_next": ["", "", ""],
        })
        assert len(steps) == 1
        assert steps[0].id == "real-step"

    def test_multi_step_linear(self) -> None:
        from engine.core.pipeline_writer import parse_steps_from_form
        steps = parse_steps_from_form({
            "step_id":       ["s1", "s2"],
            "step_type":     ["prompt", "prompt"],
            "step_class":    ["tone-adjuster", "summariser"],
            "step_template": ["formal", "brief"],
            "step_next":     ["s2", ""],
        })
        assert len(steps) == 2
        assert steps[0].next_step == "s2"
        assert steps[1].next_step is None


# ---------------------------------------------------------------------------
# Pipeline UI routes
# ---------------------------------------------------------------------------

class TestPipelineUIRoutes:
    def test_pipeline_index_no_project(self) -> None:
        r = client.get("/ui/pipelines/")
        assert r.status_code == 200
        assert "open project" in r.text.lower()

    def test_pipeline_index_with_project(self, tmp_path: Path) -> None:
        from engine.core.project import ensure_project_structure
        ensure_project_structure(tmp_path)
        r = client.get(f"/ui/pipelines/?project_root={tmp_path}")
        assert r.status_code == 200
        assert "new pipeline" in r.text.lower()

    def test_new_pipeline_form(self, tmp_path: Path) -> None:
        r = client.get(f"/ui/pipelines/new?project_root={tmp_path}")
        assert r.status_code == 200
        assert "pipeline name" in r.text.lower()
        assert "step_id" in r.text

    def test_save_pipeline(self, tmp_path: Path) -> None:
        from engine.core.project import ensure_project_structure
        ensure_project_structure(tmp_path)

        r = client.post(
            f"/ui/pipelines/save?project_root={tmp_path}",
            data={
                "pipeline_name": "my-pipe",
                "pipeline_description": "test",
                "step_id": ["s1"],
                "step_type": ["prompt"],
                "step_class": ["tone-adjuster"],
                "step_template": ["formal"],
                "step_next": [""],
                "cond_key": [""], "cond_op": ["eq"],
                "cond_val": [""], "cond_true": [""], "cond_false": [""],
                "fork_targets": [""],
            },
        )
        assert r.status_code == 200
        assert (tmp_path / "pipelines" / "my-pipe.yaml").exists()
        assert "my-pipe" in r.text

    def test_save_returns_toast(self, tmp_path: Path) -> None:
        from engine.core.project import ensure_project_structure
        ensure_project_structure(tmp_path)

        r = client.post(
            f"/ui/pipelines/save?project_root={tmp_path}",
            data={
                "pipeline_name": "toast-pipe",
                "pipeline_description": "",
                "step_id": ["s1"], "step_type": ["prompt"],
                "step_class": ["summariser"], "step_template": ["brief"],
                "step_next": [""],
                "cond_key": [""], "cond_op": ["eq"],
                "cond_val": [""], "cond_true": [""], "cond_false": [""],
                "fork_targets": [""],
            },
        )
        assert "HX-Trigger" in r.headers
        assert "showToast" in r.headers["HX-Trigger"]

    def test_pipeline_detail(self, tmp_path: Path) -> None:
        from engine.core.models import PipelineDefinition, PipelineStep, StepType
        from engine.core.pipeline_writer import save_pipeline

        pipeline = PipelineDefinition(
            name="view-me",
            entry="s1",
            steps=[PipelineStep(id="s1", type=StepType.prompt,
                                class_name="summariser", template="brief")],
        )
        save_pipeline(tmp_path, pipeline)

        r = client.get(f"/ui/pipelines/view-me?project_root={tmp_path}")
        assert r.status_code == 200
        assert "view-me" in r.text
        assert "summariser" in r.text

    def test_delete_pipeline_route(self, tmp_path: Path) -> None:
        from engine.core.models import PipelineDefinition
        from engine.core.pipeline_writer import save_pipeline

        save_pipeline(tmp_path, PipelineDefinition(name="del-me", entry="s1", steps=[]))

        r = client.delete(f"/ui/pipelines/del-me?project_root={tmp_path}")
        assert r.status_code == 200
        assert not (tmp_path / "pipelines" / "del-me.yaml").exists()
        assert "pipeline-list" in r.text
