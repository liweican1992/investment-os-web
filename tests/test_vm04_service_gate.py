import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path


APP_ROOT = Path(__file__).resolve().parents[1]
SERVICE_SCRIPT = APP_ROOT / "scripts" / "vm04-investment-os-service.sh"


class Vm04ServiceGateTests(unittest.TestCase):
    def make_fixture(self, temporary: str):
        root = Path(temporary)
        app_root = root / "app"
        runtime_dir = root / "runtime"
        backup_dir = root / "backups"
        (app_root / "scripts").mkdir(parents=True)
        (app_root / "tests").mkdir()
        for name in ("server.py", "analysis_executor.py", "requirements-codex-sdk.txt"):
            shutil.copy2(APP_ROOT / name, app_root / name)
        for name in (
            "test_codex_sdk_executor.py",
            "test_analysis_executor.py",
            "test_fake_analysis_executor.py",
        ):
            shutil.copy2(APP_ROOT / "tests" / name, app_root / "tests" / name)
        service_copy = app_root / "scripts" / SERVICE_SCRIPT.name
        shutil.copy2(SERVICE_SCRIPT, service_copy)

        contract_log = root / "sdk-contract.log"
        fake_python = root / "python311"
        fake_python.write_text(
            "#!/bin/sh\n"
            "if [ -n \"${COMPANY_API_KEY:-}\" ] || [ -n \"${OPENAI_API_KEY:-}\" ]; then\n"
            "  printf 'credential-present\\n' >> \"$INVESTMENT_OS_CONTRACT_LOG\"\n"
            "  exit 19\n"
            "fi\n"
            "if [ \"$1\" = \"-c\" ]; then\n"
            "  case \"$*\" in\n"
            "    *sys.version_info*) printf '3.11.16\\n' ;;\n"
            "    *openai_codex.__version__*) printf '0.147.0\\n' ;;\n"
            "    *) exit 0 ;;\n"
            "  esac\n"
            "  exit 0\n"
            "fi\n"
            "case \"$*\" in\n"
            "  *tests/test_codex_sdk_executor.py*|*tests/test_analysis_executor.py*|*tests/test_fake_analysis_executor.py*)\n"
            "    printf '%s\\n' \"$1\" >> \"$INVESTMENT_OS_CONTRACT_LOG\"\n"
            "    exit 0\n"
            "    ;;\n"
            "  *) exit 23 ;;\n"
            "esac\n",
            encoding="utf-8",
        )
        fake_python.chmod(0o700)
        runtime_dir.mkdir()
        candidate_marker = runtime_dir / "m3-candidate-validation.env"
        candidate_marker.write_text(
            "status=passed\n"
            f"python={fake_python}\n"
            "python_version=3.11.16\n"
            "sdk_version=0.147.0\n",
            encoding="utf-8",
        )

        environment = os.environ.copy()
        environment.update({
            "INVESTMENT_OS_SERVICE_APP_ROOT": str(app_root),
            "INVESTMENT_OS_SERVICE_RUNTIME_DIR": str(runtime_dir),
            "INVESTMENT_OS_SERVICE_BACKUP_DIR": str(backup_dir),
            "INVESTMENT_OS_SERVICE_PYTHON_311": str(fake_python),
            "INVESTMENT_OS_SERVICE_PYTHON_39": str(fake_python),
            "INVESTMENT_OS_SERVICE_WORKSPACE": str(root / "workspace"),
            "INVESTMENT_OS_SERVICE_SCRIPT": str(service_copy),
            "INVESTMENT_OS_SERVICE_HOST": "127.0.0.1",
            "INVESTMENT_OS_SERVICE_PORT": "18766",
            "INVESTMENT_OS_CONTRACT_LOG": str(contract_log),
        })
        environment.update({
            "COMPANY_API_KEY": "company-sentinel",
            "OPENAI_API_KEY": "openai-sentinel",
        })
        return app_root, runtime_dir, environment, service_copy, contract_log

    @staticmethod
    def run_service(service_copy: Path, environment: dict[str, str], *arguments: str):
        return subprocess.run(
            ["bash", str(service_copy), *arguments],
            cwd=str(service_copy.parents[2]),
            env=environment,
            capture_output=True,
            text=True,
            check=False,
        )

    def test_validate_sdk_contract_is_keyless_and_local(self):
        with tempfile.TemporaryDirectory() as temporary:
            _app_root, runtime_dir, environment, service_copy, contract_log = self.make_fixture(temporary)
            result = self.run_service(service_copy, environment, "validate-sdk-contract")

            self.assertEqual(result.returncode, 0, result.stderr)
            marker = runtime_dir / "m3-sdk-validation.env"
            marker_text = marker.read_text(encoding="utf-8")
            self.assertIn("scope=per-user-sdk-contract", marker_text)
            self.assertIn("python_version=3.11.16", marker_text)
            self.assertIn("sdk_version=0.147.0", marker_text)
            self.assertIn("network=not-used", marker_text)
            self.assertIn("key=not-required", marker_text)
            self.assertNotIn("credential-present", contract_log.read_text(encoding="utf-8"))
            self.assertEqual(
                contract_log.read_text(encoding="utf-8").splitlines(),
                [
                    "tests/test_codex_sdk_executor.py",
                    "tests/test_analysis_executor.py",
                    "tests/test_fake_analysis_executor.py",
                ],
            )

    def test_manual_sdk_marker_command_is_removed(self):
        with tempfile.TemporaryDirectory() as temporary:
            _app_root, _runtime_dir, environment, service_copy, _contract_log = self.make_fixture(temporary)
            result = self.run_service(service_copy, environment, "mark-sdk-validated", "passed")

            self.assertNotEqual(result.returncode, 0)
            self.assertIn("用法:", result.stderr)

    def test_sdk_marker_missing_or_version_mismatch_rejects_switch(self):
        with tempfile.TemporaryDirectory() as temporary:
            _app_root, runtime_dir, environment, service_copy, _contract_log = self.make_fixture(temporary)
            self.assertEqual(self.run_service(service_copy, environment, "mark-shadow-validated", "passed").returncode, 0)
            self.assertEqual(self.run_service(service_copy, environment, "validate-sdk-contract").returncode, 0)
            self.assertEqual(self.run_service(service_copy, environment, "backup-m3").returncode, 0)

            sdk_marker = runtime_dir / "m3-sdk-validation.env"
            sdk_marker.unlink()
            missing_marker = self.run_service(service_copy, environment, "switch-to-py311")
            self.assertNotEqual(missing_marker.returncode, 0)
            self.assertIn("SDK 用户上下文合约", missing_marker.stderr)

            self.assertEqual(self.run_service(service_copy, environment, "validate-sdk-contract").returncode, 0)
            marker_lines = sdk_marker.read_text(encoding="utf-8").splitlines()
            sdk_marker.write_text(
                "\n".join("code_fingerprint=stale" if line.startswith("code_fingerprint=") else line for line in marker_lines) + "\n",
                encoding="utf-8",
            )
            stale_fingerprint = self.run_service(service_copy, environment, "switch-to-py311")
            self.assertNotEqual(stale_fingerprint.returncode, 0)
            self.assertIn("SDK 用户上下文合约", stale_fingerprint.stderr)

            self.assertEqual(self.run_service(service_copy, environment, "validate-sdk-contract").returncode, 0)
            marker_lines = sdk_marker.read_text(encoding="utf-8").splitlines()
            sdk_marker.write_text(
                "\n".join("sdk_version=9.9.9" if line.startswith("sdk_version=") else line for line in marker_lines) + "\n",
                encoding="utf-8",
            )
            wrong_version = self.run_service(service_copy, environment, "switch-to-py311")
            self.assertNotEqual(wrong_version.returncode, 0)
            self.assertIn("SDK 用户上下文合约", wrong_version.stderr)

    def test_code_change_and_missing_backup_archive_reject_switch_locally(self):
        with tempfile.TemporaryDirectory() as temporary:
            app_root, runtime_dir, environment, service_copy, _contract_log = self.make_fixture(temporary)
            self.assertEqual(self.run_service(service_copy, environment, "mark-shadow-validated", "passed").returncode, 0)
            self.assertEqual(self.run_service(service_copy, environment, "validate-sdk-contract").returncode, 0)
            self.assertEqual(self.run_service(service_copy, environment, "backup-m3").returncode, 0)

            backup_marker = runtime_dir / "m3-backup.env"
            archive = next(
                line.split("=", 1)[1]
                for line in backup_marker.read_text(encoding="utf-8").splitlines()
                if line.startswith("archive=")
            )
            Path(archive).unlink()
            missing_archive = self.run_service(service_copy, environment, "switch-to-py311")
            self.assertNotEqual(missing_archive.returncode, 0)
            self.assertIn("M3 备份", missing_archive.stderr)
            self.assertFalse((runtime_dir / "runtime-profile.env").exists())

            self.assertEqual(self.run_service(service_copy, environment, "backup-m3").returncode, 0)
            (app_root / "server.py").write_text(
                (app_root / "server.py").read_text(encoding="utf-8") + "\n# changed after gate\n",
                encoding="utf-8",
            )
            changed_code = self.run_service(service_copy, environment, "switch-to-py311")
            self.assertNotEqual(changed_code.returncode, 0)
            self.assertIn("影子", changed_code.stderr)
            self.assertFalse((runtime_dir / "runtime-profile.env").exists())


if __name__ == "__main__":
    unittest.main()
