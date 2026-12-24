from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import Mock
import pytest

from tests.test_git_deployment import URL, git_env, make_install
from backend.database.models import GithubModRecord
from backend.managers.mgr_download import DownloadManager, TaskStatus


@pytest.mark.parametrize("mode", ["resume","cancel","modified","tracking","updated"])
def test_pause_and_continue_git_choice_without_downloading_again(git_env, mode, monkeypatch):
    manager, root = git_env
    archive = root / "git-task-test"
    archive.mkdir()
    GithubModRecord.create(repo_url=URL, owner="team", repo_name="mod", target_branch="main")
    entries = {f"wrapper/{name}/About/About.xml":
               f"<ModMetaData><name>Test {name}</name><packageId>test.{name}</packageId></ModMetaData>"
               for name in ("blue","red")}
    request, task, resolved = make_install(manager, archive, entries=entries)
    request.install.move_target_dir = str(root / "mods")
    request.tracking = {"target_branch":"main"}
    task.on_post_download = lambda t: manager._handle_install(t, request, resolved)
    task.metadata["temporary_dir"] = str(archive)
    downloads = object.__new__(DownloadManager)
    downloads.tasks = {task.task_id:task}
    downloads._emit_progress = Mock()
    monkeypatch.setattr(manager, "_resolve_artifact", Mock(return_value=resolved))
    downloads._download_worker(task, lambda:None)
    assert task.status == TaskStatus.PAUSED, task.error_msg
    assert Path(task.dest_path).is_file()
    prompt, = downloads.pending_choices()
    assert set(prompt["candidates"]) == {"blue","red"}
    assert {item["package_id"] for item in prompt["details"]} == {"test.blue","test.red"}
    choice = prompt["choice_id"]
    for token, value in [("stale", "blue"), (choice, "unknown")]:
        with pytest.raises(ValueError):
            downloads.resume_choice(task.task_id, token, value)
    assert task.status == TaskStatus.PAUSED
    target = root / "mods" / "_GH_mod"
    assert not target.exists()
    if mode == "cancel":
        downloads.cancel_task(task.task_id)
        assert task.status == TaskStatus.CANCELLED and not archive.exists()
        return
    if mode == "modified":
        Path(task.dest_path).write_bytes(b"changed")
    if mode == "tracking":
        GithubModRecord.update(target_branch="other").execute()
    if mode == "updated":
        from copy import deepcopy
        next_artifact = deepcopy(resolved)
        next_artifact.version = "other"
        manager._resolve_artifact.return_value = next_artifact
    with ThreadPoolExecutor(max_workers=1) as pool:
        downloads.executor = pool
        downloads.resume_choice(task.task_id, choice, "red")
        task._future.result(timeout=10)
    assert not archive.exists()
    assert not downloads.pending_choices()
    if mode == "resume":
        assert task.status == TaskStatus.COMPLETED, task.error_msg
        assert "test.red" in (target / "About" / "About.xml").read_text()
        assert request.install.source_subpath == "red"
    else:
        assert task.status == (TaskStatus.CANCELLED if mode == "tracking" else TaskStatus.ERROR)
        assert not target.exists()
