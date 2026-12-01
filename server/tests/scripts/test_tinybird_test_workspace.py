from pathlib import Path

import httpx2
import pytest
from pytest_mock import MockerFixture
from typer.testing import CliRunner

from scripts import tinybird_test_workspace as workspace_script

runner = CliRunner()


@pytest.fixture(autouse=True)
def workspace_api(mocker: MockerFixture) -> None:
    mocker.patch.object(
        workspace_script,
        "request",
        return_value=httpx2.Response(
            200, json={"user_token": "user-token", "admin_token": "admin-token"}
        ),
    )
    mocker.patch.object(
        workspace_script,
        "create_workspace",
        return_value=("workspace-id", "workspace-token"),
    )
    mocker.patch.object(workspace_script, "deploy_schema")
    mocker.patch.object(workspace_script, "wait_for_ingestion")


class TestMain:
    def test_stdout(self) -> None:
        result = runner.invoke(workspace_script.cli, [])

        assert result.exit_code == 0
        assert result.stdout == "workspace-token\n"

    def test_token_file_is_published_after_readiness(
        self, tmp_path: Path, mocker: MockerFixture
    ) -> None:
        token_file = tmp_path / "tinybird-token"

        def check_unpublished(*args: object) -> None:
            assert not token_file.exists()

        wait_for_ingestion = mocker.patch.object(
            workspace_script, "wait_for_ingestion", side_effect=check_unpublished
        )

        result = runner.invoke(workspace_script.cli, ["--token-file", str(token_file)])

        assert result.exit_code == 0
        wait_for_ingestion.assert_called_once()
        assert token_file.read_text() == "workspace-token"
        assert result.stdout == ""

    def test_preparation_failure_is_published(
        self, tmp_path: Path, mocker: MockerFixture
    ) -> None:
        token_file = tmp_path / "tinybird-token"
        mocker.patch.object(
            workspace_script, "deploy_schema", side_effect=RuntimeError("deploy failed")
        )

        result = runner.invoke(workspace_script.cli, ["--token-file", str(token_file)])

        assert result.exit_code != 0
        assert not token_file.exists()
        assert token_file.with_suffix(".error").read_text() == "RuntimeError"

    def test_existing_workspace_is_reused_without_deploying(
        self, mocker: MockerFixture
    ) -> None:
        find_workspace_token = mocker.patch.object(
            workspace_script, "find_workspace_token", return_value="existing-token"
        )
        create_workspace = mocker.patch.object(workspace_script, "create_workspace")
        deploy_schema = mocker.patch.object(workspace_script, "deploy_schema")

        result = runner.invoke(
            workspace_script.cli, ["--workspace-name", "polar_test", "--existing"]
        )

        assert result.exit_code == 0
        assert result.stdout == "existing-token\n"
        assert find_workspace_token.call_args.args[2] == "polar_test"
        create_workspace.assert_not_called()
        deploy_schema.assert_not_called()

    def test_existing_requires_workspace_name(self) -> None:
        result = runner.invoke(workspace_script.cli, ["--existing"])

        assert result.exit_code != 0


class TestFindWorkspaceToken:
    @pytest.fixture(autouse=True)
    def workspaces(self, mocker: MockerFixture) -> None:
        mocker.patch.object(
            workspace_script,
            "request",
            return_value=httpx2.Response(
                200,
                json={
                    "workspaces": [
                        {"name": "other", "token": "other-token"},
                        {"name": "polar_test", "token": "polar-token"},
                    ]
                },
            ),
        )

    def test_found(self) -> None:
        token = workspace_script.find_workspace_token(
            "http://tinybird", {"user_token": "user-token"}, "polar_test"
        )

        assert token == "polar-token"

    def test_missing(self) -> None:
        with pytest.raises(RuntimeError, match="missing"):
            workspace_script.find_workspace_token(
                "http://tinybird", {"user_token": "user-token"}, "missing"
            )
