"""Contract tests for the fail-closed release finalization workflow."""

from __future__ import annotations

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
RELEASE_WORKFLOW = ROOT / ".github" / "workflows" / "release.yml"


def _workflow() -> dict:
    return yaml.safe_load(RELEASE_WORKFLOW.read_text(encoding="utf-8"))


def _ancestors(jobs: dict, name: str) -> set[str]:
    direct = jobs[name].get("needs", [])
    if isinstance(direct, str):
        direct = [direct]
    result = set(direct)
    for dependency in direct:
        result.update(_ancestors(jobs, dependency))
    return result


def test_finalizer_is_the_last_fail_closed_job() -> None:
    jobs = _workflow()["jobs"]

    assert list(jobs)[-1] == "finalize-release"
    assert {"prepare-release", "build", "build-unreal-plugin", "standalone", "publish"} <= _ancestors(
        jobs, "finalize-release"
    )

    condition = jobs["finalize-release"]["if"]
    assert "always()" in condition
    for producer in ("build", "build-unreal-plugin", "standalone"):
        assert "needs.{}.result == 'success'".format(producer) in condition
    assert "needs.publish.result == 'success'" in condition
    assert "needs.prepare-release.outputs.mode == 'recovery'" in condition


def test_release_please_does_not_publish_a_release_before_assets_are_verified() -> None:
    jobs = _workflow()["jobs"]
    release_step = next(
        step for step in jobs["release-please"]["steps"] if "release-please-action" in step.get("uses", "")
    )

    assert release_step["with"]["skip-github-release"] is True
    assert "gh release create" not in "\n".join(
        str(step.get("run", ""))
        for name, job in jobs.items()
        if name != "finalize-release"
        for step in job.get("steps", [])
    )


def test_publish_is_independent_of_the_self_hosted_unreal_runner() -> None:
    publish = _workflow()["jobs"]["publish"]
    needs = publish["needs"]

    assert "build" in needs
    assert "build-unreal-plugin" not in needs
    assert "needs.prepare-release.outputs.publish_pypi == 'true'" in publish["if"]


def test_manual_recovery_uses_the_tagged_commit_and_skips_pypi() -> None:
    jobs = _workflow()["jobs"]
    resolve = next(
        step for step in jobs["prepare-release"]["steps"] if step.get("name") == "Resolve immutable release source"
    )
    plugin_inputs = jobs["build-unreal-plugin"]["with"]

    assert "resolve-source" in resolve["run"]
    assert resolve["env"]["REQUESTED_TAG"] == "${{ github.event.inputs.tag_name || '' }}"
    assert "needs.prepare-release.outputs.publish_pypi == 'true'" in jobs["publish"]["if"]
    assert "needs.publish.result == 'skipped'" in jobs["finalize-release"]["if"]
    assert plugin_inputs["source_sha"] == "${{ needs.prepare-release.outputs.source_sha }}"
    assert plugin_inputs["release_tag"] == "${{ needs.prepare-release.outputs.tag_name }}"
    assert plugin_inputs["require_existing_tag"] == "${{ needs.prepare-release.outputs.mode == 'recovery' }}"


def test_finalizer_verifies_and_uploads_without_clobbering_existing_assets() -> None:
    steps = _workflow()["jobs"]["finalize-release"]["steps"]
    commands = "\n".join(str(step.get("run", "")) for step in steps)

    assert "verify-plugin-archive" in commands
    assert "Expected six Unreal matrix archives" in commands
    assert "plan-assets" in commands
    assert "gh release upload" in commands
    assert "--clobber" not in commands
    assert "gh release edit" in commands
    assert "--draft=false" in commands


def test_release_workflow_has_no_tag_or_release_event_trigger() -> None:
    text = RELEASE_WORKFLOW.read_text(encoding="utf-8")
    trigger_section = text.split("workflow_dispatch:", 1)[0]

    assert 'tags: ["v*"]' not in trigger_section
    assert "  release:" not in trigger_section


def test_prepare_release_outputs_bind_to_step_outputs_not_job_env() -> None:
    jobs = _workflow()["jobs"]
    prepare = jobs["prepare-release"]
    outputs = prepare["outputs"]
    expected_keys = ("mode", "publish_pypi", "should_release", "source_sha", "tag_name", "version")

    for key in expected_keys:
        expr = str(outputs[key])
        assert "env." not in expr, f"prepare-release.outputs.{key} must not reference job env: {expr}"
        assert expr == f"${{{{ steps.resolve.outputs.{key} }}}}"

    resolve = next(step for step in prepare["steps"] if step.get("id") == "resolve")
    assert "$GITHUB_OUTPUT" in resolve["run"]
    for key in expected_keys:
        assert key in resolve["run"]

    export = next(step for step in prepare["steps"] if step.get("name") == "Export release guard")
    assert export["if"] == "steps.resolve.outputs.should_release == 'true'"


def test_recovery_build_jobs_bypass_skipped_release_please() -> None:
    jobs = _workflow()["jobs"]
    expected = (
        "always() && needs.prepare-release.result == 'success' && "
        "needs.prepare-release.outputs.should_release == 'true'"
    )

    for name in ("build", "build-unreal-plugin", "standalone"):
        assert jobs[name]["needs"] == ["prepare-release"]
        assert jobs[name]["if"] == expected


def test_build_job_uses_editable_install_for_module_ownership_tests() -> None:
    steps = _workflow()["jobs"]["build"]["steps"]
    run_tests = next(step for step in steps if step.get("name") == "Run tests")
    assert 'pip install -e ".[dev]"' in run_tests["run"]


def test_standalone_build_step_uses_bash_shell_for_server_name_expansion() -> None:
    steps = _workflow()["jobs"]["standalone"]["steps"]
    build_step = next(step for step in steps if step.get("name") == "Build standalone sidecar")
    assert build_step.get("shell") == "bash"
    assert '"core-bin/$SERVER_NAME"' in build_step["run"]


def test_workflow_dispatch_exposes_opt_in_pypi_backfill_for_recovery() -> None:
    workflow = _workflow()
    triggers = workflow.get("on", workflow.get(True))
    inputs = triggers["workflow_dispatch"]["inputs"]
    assert inputs["publish_pypi"]["type"] == "boolean"
    assert inputs["publish_pypi"]["default"] is False

    resolve = next(step for step in workflow["jobs"]["prepare-release"]["steps"] if step.get("id") == "resolve")
    assert resolve["env"]["PUBLISH_PYPI"] == "${{ github.event.inputs.publish_pypi || false }}"
    assert "--publish-pypi" in resolve["run"]
