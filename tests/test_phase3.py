"""Phase 3 tests — UI routes for the prompt class library.

Uses FastAPI TestClient to exercise the HTMX endpoints end-to-end
without a browser. Checks status codes, HTML fragments, and that
filesystem writes actually happen.
"""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from engine.api.app import app
from engine.utils.config_loader import config

client = TestClient(app, follow_redirects=True)

PROMPT_BLOCKS = Path(__file__).parent.parent / "prompt-blocks"


class TestLibraryIndex:
    def test_root_redirects_to_library(self) -> None:
        r = client.get("/")
        assert r.status_code == 200
        assert "prompt library" in r.text.lower()

    def test_library_shows_existing_classes(self) -> None:
        r = client.get("/ui/classes/")
        assert r.status_code == 200
        assert "tone-adjuster" in r.text
        assert "summariser" in r.text

    def test_library_shows_class_count(self) -> None:
        r = client.get("/ui/classes/")
        assert r.status_code == 200
        assert "class" in r.text


class TestClassDetail:
    def test_detail_loads(self) -> None:
        r = client.get("/ui/classes/tone-adjuster")
        assert r.status_code == 200
        assert "tone-adjuster" in r.text

    def test_detail_shows_templates(self) -> None:
        r = client.get("/ui/classes/tone-adjuster")
        assert r.status_code == 200
        assert "formal" in r.text
        assert "casual" in r.text

    def test_detail_shows_variables(self) -> None:
        r = client.get("/ui/classes/tone-adjuster")
        assert r.status_code == 200
        assert "content" in r.text
        assert "audience" in r.text

    def test_detail_shows_slot_syntax(self) -> None:
        r = client.get("/ui/classes/tone-adjuster")
        assert r.status_code == 200
        assert "{{" in r.text


class TestNewClassForm:
    def test_new_form_loads(self) -> None:
        r = client.get("/ui/classes/new")
        assert r.status_code == 200
        assert "new class" in r.text
        assert "class name" in r.text.lower()


class TestEditClassForm:
    def test_edit_form_loads(self) -> None:
        r = client.get("/ui/classes/tone-adjuster/edit")
        assert r.status_code == 200
        assert "edit" in r.text
        assert "tone-adjuster" in r.text

    def test_edit_form_prepopulates_meta(self) -> None:
        r = client.get("/ui/classes/tone-adjuster/edit")
        assert r.status_code == 200
        assert "Rewrites text" in r.text


class TestSaveClass:
    def test_create_new_class(self, tmp_path: Path, monkeypatch) -> None:
        monkeypatch.setattr(config, "prompt_blocks_root", tmp_path)

        r = client.post("/ui/classes/save", data={
            "name": "test-class",
            "description": "A test class",
            "tags": "test, example",
            "var_name": ["content"],
            "var_type": ["text"],
            "var_required": ["on"],
            "tmpl_name": ["basic"],
            "tmpl_content": ["Hello {{content}}"],
        })

        assert r.status_code == 200
        assert "test-class" in r.text
        assert (tmp_path / "test-class" / "meta.yaml").exists()
        assert (tmp_path / "test-class" / "basic.md").exists()

    def test_save_writes_correct_template(self, tmp_path: Path, monkeypatch) -> None:
        monkeypatch.setattr(config, "prompt_blocks_root", tmp_path)

        client.post("/ui/classes/save", data={
            "name": "tmpl-test",
            "description": "",
            "tmpl_name": ["detailed"],
            "tmpl_content": ["Summarise {{topic}} in {{words}} words."],
        })

        content = (tmp_path / "tmpl-test" / "detailed.md").read_text()
        assert "{{topic}}" in content
        assert "{{words}}" in content

    def test_save_returns_toast_header(self, tmp_path: Path, monkeypatch) -> None:
        monkeypatch.setattr(config, "prompt_blocks_root", tmp_path)

        r = client.post("/ui/classes/save", data={
            "name": "toast-test",
            "description": "",
            "tmpl_name": ["t1"],
            "tmpl_content": ["hello"],
        })

        assert "HX-Trigger" in r.headers
        assert "showToast" in r.headers["HX-Trigger"]


class TestDeleteClass:
    def test_delete_removes_folder(self, tmp_path: Path, monkeypatch) -> None:
        monkeypatch.setattr(config, "prompt_blocks_root", tmp_path)

        folder = tmp_path / "to-delete"
        folder.mkdir()
        (folder / "meta.yaml").write_text(
            "name: to-delete\ndescription: ''\nvariables: []\ntags: []\n"
        )
        (folder / "basic.md").write_text("Hello")

        r = client.delete("/ui/classes/to-delete")
        assert r.status_code == 200
        assert not folder.exists()

    def test_delete_returns_updated_list(self, tmp_path: Path, monkeypatch) -> None:
        monkeypatch.setattr(config, "prompt_blocks_root", tmp_path)

        folder = tmp_path / "del-test"
        folder.mkdir()
        (folder / "meta.yaml").write_text(
            "name: del-test\ndescription: ''\nvariables: []\ntags: []\n"
        )

        r = client.delete("/ui/classes/del-test")
        assert r.status_code == 200
        assert "class-list" in r.text
        assert "del-test" not in r.text
