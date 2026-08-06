import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock


APP_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP_ROOT))
import server  # noqa: E402


def load_setup_module():
    specification = importlib.util.spec_from_file_location("investment_os_setup", APP_ROOT / "scripts" / "setup-local.py")
    assert specification and specification.loader
    module = importlib.util.module_from_spec(specification)
    specification.loader.exec_module(module)
    return module


setup = load_setup_module()


class DistributionTests(unittest.TestCase):
    def test_manifest_declares_safe_local_distribution_contract(self):
        manifest = json.loads((APP_ROOT / "manifest.json").read_text(encoding="utf-8"))

        self.assertEqual(manifest["schema"], "investment-os/distribution-v1")
        self.assertEqual(manifest["entry_points"]["setup"], "scripts/setup-local.py")
        self.assertTrue(manifest["privacy"]["workspace_is_external"])
        self.assertFalse(manifest["privacy"]["copies_credentials"])

    def test_default_openbb_runtime_is_relative_to_app_not_developer_home(self):
        with tempfile.TemporaryDirectory() as temporary:
            paths = server.workspace_paths(Path(temporary))
            config = server.openbb_service_config(paths)

        self.assertEqual(Path(config["python"]), APP_ROOT / ".runtime" / "openbb" / "bin" / "python")
        self.assertNotIn("AI美股/openbb-local", config["python"])

    def test_configure_openbb_preserves_workspace_fields_and_uses_managed_runtime(self):
        with tempfile.TemporaryDirectory() as temporary:
            workspace = Path(temporary) / "workspace"
            workspace.mkdir()
            (workspace / "workspace.yaml").write_text(json.dumps({"format": "investment-os/workspace-v1", "timezone": "Asia/Shanghai"}), encoding="utf-8")
            runtime_python = Path(temporary) / "app" / ".runtime" / "openbb" / "bin" / "python"
            runtime_python.parent.mkdir(parents=True)
            runtime_python.touch()

            setup.configure_openbb(workspace, runtime_python)
            document = json.loads((workspace / "workspace.yaml").read_text(encoding="utf-8"))

        self.assertEqual(document["timezone"], "Asia/Shanghai")
        self.assertEqual(document["services"]["openbb"]["python"], str(runtime_python.resolve()))
        self.assertTrue(document["services"]["openbb"]["managed"])
        self.assertEqual(document["services"]["openbb"]["managed_by"], "investment-os/setup-local.py")

    def test_configure_openbb_preserves_virtual_environment_python_symlink(self):
        with tempfile.TemporaryDirectory() as temporary:
            workspace = Path(temporary) / "workspace"
            workspace.mkdir()
            runtime_python = Path(temporary) / "app" / ".runtime" / "openbb" / "bin" / "python"
            runtime_python.parent.mkdir(parents=True)
            runtime_python.symlink_to(Path(sys.executable))

            setup.configure_openbb(workspace, runtime_python)
            document = json.loads((workspace / "workspace.yaml").read_text(encoding="utf-8"))

        expected_python = runtime_python.parent.resolve() / runtime_python.name
        self.assertEqual(document["services"]["openbb"]["python"], str(expected_python))
        self.assertEqual(document["services"]["openbb"]["cwd"], str(expected_python.parent.parent))

    def test_executable_path_preserves_virtual_environment_python_symlink(self):
        with tempfile.TemporaryDirectory() as temporary:
            runtime_python = Path(temporary) / "openbb" / "bin" / "python"
            runtime_python.parent.mkdir(parents=True)
            runtime_python.symlink_to(Path(sys.executable))

            detected = setup.executable_path(str(runtime_python))

        self.assertEqual(detected, runtime_python.parent.resolve() / runtime_python.name)

    def test_setup_reuses_a_verified_workspace_openbb_runtime_without_installing(self):
        with tempfile.TemporaryDirectory() as temporary:
            workspace = Path(temporary) / "workspace"
            workspace.mkdir()
            existing_python = Path(temporary) / "existing-openbb" / "bin" / "python"
            existing_python.parent.mkdir(parents=True)
            existing_python.touch()
            (workspace / "workspace.yaml").write_text(
                json.dumps({"services": {"openbb": {"python": str(existing_python)}}}), encoding="utf-8"
            )

            with mock.patch.object(setup, "openbb_runtime_check", return_value=(True, "")), mock.patch.object(setup, "running_openbb_python_candidates", return_value=[]):
                detected = setup.find_existing_openbb_runtime(workspace)

        self.assertEqual(detected, {"python": str(existing_python.resolve()), "source": "workspace.yaml"})

    def test_invalid_existing_openbb_configuration_is_not_reused(self):
        with tempfile.TemporaryDirectory() as temporary:
            workspace = Path(temporary) / "workspace"
            workspace.mkdir()
            (workspace / "workspace.yaml").write_text(
                json.dumps({"services": {"openbb": {"python": "/missing/openbb/python"}}}), encoding="utf-8"
            )
            with mock.patch.object(setup, "openbb_runtime_check", return_value=(False, "missing packages")), mock.patch.object(setup, "running_openbb_python_candidates", return_value=[]):
                detected = setup.find_existing_openbb_runtime(workspace)

        self.assertIsNone(detected)

    def test_external_runtime_configuration_is_marked_unmanaged(self):
        with tempfile.TemporaryDirectory() as temporary:
            workspace = Path(temporary) / "workspace"
            workspace.mkdir()
            external_python = Path(temporary) / "external-openbb" / "bin" / "python"
            external_python.parent.mkdir(parents=True)
            external_python.touch()

            setup.configure_openbb(workspace, external_python, managed=False, detected_from="running OpenBB API")
            document = json.loads((workspace / "workspace.yaml").read_text(encoding="utf-8"))

        self.assertFalse(document["services"]["openbb"]["managed"])
        self.assertNotIn("managed_by", document["services"]["openbb"])
        self.assertEqual(document["services"]["openbb"]["detected_from"], "running OpenBB API")

    def test_force_managed_option_is_declared_for_deliberate_non_reuse(self):
        content = (APP_ROOT / "scripts" / "setup-local.py").read_text(encoding="utf-8")

        self.assertIn("--force-managed-openbb", content)
        self.assertIn("else find_existing_openbb_runtime", content)

    def test_running_api_discovery_uses_process_executable_not_shell_split_path(self):
        process_listing = mock.Mock(stdout="123 /Applications/OpenBB Python -m uvicorn openbb_platform_api.main:app\n")
        process_path = mock.Mock(stdout="/Applications/OpenBB Python\n")
        with mock.patch.object(setup.subprocess, "run", side_effect=[process_listing, process_path]) as run:
            candidates = setup.running_openbb_python_candidates()

        self.assertEqual(candidates, ["/Applications/OpenBB Python"])
        self.assertEqual(run.call_args_list[0].args[0], ["ps", "-axo", "pid=,command="])
        self.assertEqual(run.call_args_list[1].args[0], ["ps", "-p", "123", "-o", "comm="])

    def test_openbb_runtime_creation_uses_selected_compatible_python(self):
        with tempfile.TemporaryDirectory() as temporary:
            runtime = Path(temporary) / "openbb"
            expected_python = mock.Mock()
            expected_python.is_file.return_value = False
            with mock.patch.object(setup.subprocess, "run") as run, mock.patch.object(setup, "venv_python", return_value=expected_python):
                run.return_value = mock.Mock(returncode=0)
                setup.create_openbb_runtime(runtime, "/usr/local/bin/python3.11")

        self.assertEqual(run.call_args_list[0].args[0], ["/usr/local/bin/python3.11", "-m", "venv", str(runtime)])

    def test_bootstrap_never_overwrites_existing_checkout_and_has_pinned_ref_option(self):
        content = (APP_ROOT / "scripts" / "bootstrap.sh").read_text(encoding="utf-8")

        self.assertIn('if [ -e "$APP_DIR" ]; then', content)
        self.assertIn('git clone --depth 1 --branch "$REF"', content)
        self.assertIn('exec python3 "$APP_DIR/scripts/setup-local.py"', content)
        self.assertIn("--with-openbb", (APP_ROOT / "docs" / "INSTALL.md").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
