import importlib.machinery
import importlib.util
import json
import os
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
PYV_BIN = REPO_ROOT / "bin" / "pyv"
INSTALL_SH = REPO_ROOT / "install.sh"


def load_pyv_module():
    loader = importlib.machinery.SourceFileLoader("pyv_cli", str(PYV_BIN))
    spec = importlib.util.spec_from_loader("pyv_cli", loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


pyv = load_pyv_module()


FAKE_UV_SCRIPT = """#!{python}
import json
import os
import sys
from pathlib import Path

log_file = Path(os.environ["FAKE_UV_LOG"])
mode = os.environ.get("FAKE_UV_MODE", "ok")
args = sys.argv[1:]

with log_file.open("a", encoding="utf-8") as fh:
    fh.write(json.dumps(args) + "\\n")

if args and args[0] == "venv":
    venv_path = Path(args[-1])
    bin_dir = venv_path / "bin"
    bin_dir.mkdir(parents=True, exist_ok=True)
    py_exe = bin_dir / "python"
    if not py_exe.exists():
        os.symlink(sys.executable, py_exe)
    sys.exit(0)

if args[:2] == ["pip", "install"]:
    is_offline = "--offline" in args
    if mode == "ok":
        print("Installed packages successfully")
        sys.exit(0)
    if mode == "network_then_offline_ok":
        if not is_offline:
            print(
                "error: Failed to fetch: `https://pypi.org/simple/requests/`\\n"
                "  Caused by: dns error: failed to lookup address information: "
                "Temporary failure in name resolution",
                file=sys.stderr,
            )
            sys.exit(2)
        print("Installed from cache")
        sys.exit(0)
    if mode == "network_then_offline_fail":
        if not is_offline:
            print("error: connection refused while fetching index", file=sys.stderr)
            sys.exit(2)
        print("error: Package not found in local cache", file=sys.stderr)
        sys.exit(1)
    if mode == "non_network_fail":
        print("error: No solution found when resolving dependencies", file=sys.stderr)
        sys.exit(1)
    if mode == "offline_fail":
        print("error: Offline cache miss", file=sys.stderr)
        sys.exit(1)

if args[:2] == ["pip", "list"]:
    print("Package  Version")
    print("-------- -------")
    print("requests 2.32.3")
    sys.exit(0)

print(f"unexpected fake uv invocation: {{args}}", file=sys.stderr)
sys.exit(99)
"""


class PyvTestBase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.project_dir = self.root / "project"
        self.project_dir.mkdir()
        self.fake_bin = self.root / "fake_bin"
        self.fake_bin.mkdir()
        self.fake_home = self.root / "home"
        self.fake_home.mkdir()
        self.uv_log = self.root / "uv_calls.jsonl"

    def tearDown(self):
        self._tmp.cleanup()

    def install_fake_uv(self, directory: Path) -> Path:
        directory.mkdir(parents=True, exist_ok=True)
        uv_path = directory / "uv"
        uv_path.write_text(
            FAKE_UV_SCRIPT.format(python=sys.executable),
            encoding="utf-8",
        )
        uv_path.chmod(uv_path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        return uv_path

    def read_uv_calls(self):
        if not self.uv_log.exists():
            return []
        return [
            json.loads(line)
            for line in self.uv_log.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]

    def run_pyv(self, *args, mode="ok", with_uv=True, extra_env=None):
        env = os.environ.copy()
        env["HOME"] = str(self.fake_home)
        env["FAKE_UV_LOG"] = str(self.uv_log)
        env["FAKE_UV_MODE"] = mode
        if with_uv:
            self.install_fake_uv(self.fake_bin)
            env["PATH"] = f"{self.fake_bin}{os.pathsep}{env.get('PATH', '')}"
        else:
            # Strip directories containing a real uv if any, keeping python3 reachable
            py_dir = str(Path(sys.executable).parent)
            env["PATH"] = py_dir
        if extra_env:
            env.update(extra_env)

        return subprocess.run(
            [sys.executable, str(PYV_BIN), *args],
            cwd=str(self.project_dir),
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )

    def create_mock_venv(self, windows_layout=False) -> Path:
        venv_dir = self.project_dir / ".venv"
        if windows_layout:
            scripts = venv_dir / "Scripts"
            scripts.mkdir(parents=True, exist_ok=True)
            py_exe = scripts / "python.exe"
            py_exe.write_text("# mock windows python\n", encoding="utf-8")
            return py_exe
        bin_dir = venv_dir / "bin"
        bin_dir.mkdir(parents=True, exist_ok=True)
        py_exe = bin_dir / "python"
        os.symlink(sys.executable, py_exe)
        return py_exe


class TestHelpAndVersion(PyvTestBase):
    def test_help_and_no_warm_subcommand(self):
        for flag in ("--help", "-h", "help"):
            res = self.run_pyv(flag, with_uv=False)
            self.assertEqual(res.returncode, 0, msg=res.stderr)
            for cmd in ("init", "add", "run", "list"):
                self.assertIn(cmd, res.stdout)
            self.assertNotIn("warm", res.stdout.lower())

    def test_warm_is_rejected_as_unknown_command(self):
        res = self.run_pyv("warm", with_uv=False)
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("Unknown command 'warm'", res.stderr)

    def test_version(self):
        res = self.run_pyv("--version", with_uv=False)
        self.assertEqual(res.returncode, 0)
        self.assertEqual(res.stdout.strip(), f"pyv {pyv.__version__}")


class TestInit(PyvTestBase):
    def test_init_fresh(self):
        res = self.run_pyv("init")
        self.assertEqual(res.returncode, 0, msg=res.stderr)
        self.assertTrue((self.project_dir / ".venv" / "bin" / "python").exists())
        calls = self.read_uv_calls()
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0][0], "venv")
        self.assertNotIn("--clear", calls[0])

    def test_init_with_python_version(self):
        res = self.run_pyv("init", "--python", "3.12")
        self.assertEqual(res.returncode, 0, msg=res.stderr)
        calls = self.read_uv_calls()
        self.assertEqual(calls[0][:3], ["venv", "--python", "3.12"])

    def test_init_existing_without_force_exits_zero_and_skips_uv(self):
        self.create_mock_venv()
        res = self.run_pyv("init")
        self.assertEqual(res.returncode, 0)
        self.assertIn("already ready", res.stdout)
        self.assertEqual(self.read_uv_calls(), [])

    def test_init_existing_with_force_recreates(self):
        self.create_mock_venv()
        res = self.run_pyv("init", "--force")
        self.assertEqual(res.returncode, 0, msg=res.stderr)
        calls = self.read_uv_calls()
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0][0], "venv")
        self.assertIn("--clear", calls[0])


class TestAdd(PyvTestBase):
    def test_add_online_success(self):
        py_exe = self.create_mock_venv()
        res = self.run_pyv("add", "requests", "pytest")
        self.assertEqual(res.returncode, 0, msg=res.stderr)
        calls = self.read_uv_calls()
        self.assertEqual(
            calls,
            [["pip", "install", "--python", str(py_exe), "requests", "pytest"]],
        )

    def test_add_offline_flag_goes_direct(self):
        py_exe = self.create_mock_venv()
        res = self.run_pyv("add", "--offline", "numpy")
        self.assertEqual(res.returncode, 0, msg=res.stderr)
        self.assertIn("local uv cache", res.stdout.lower())
        calls = self.read_uv_calls()
        self.assertEqual(
            calls,
            [["pip", "install", "--python", str(py_exe), "--offline", "numpy"]],
        )

    def test_add_auto_offline_fallback_on_network_error(self):
        py_exe = self.create_mock_venv()
        res = self.run_pyv("add", "requests", mode="network_then_offline_ok")
        self.assertEqual(res.returncode, 0, msg=res.stderr)
        self.assertIn("retrying offline", res.stderr.lower())
        self.assertIn("local uv cache", res.stdout.lower())
        calls = self.read_uv_calls()
        self.assertEqual(
            calls,
            [
                ["pip", "install", "--python", str(py_exe), "requests"],
                ["pip", "install", "--python", str(py_exe), "--offline", "requests"],
            ],
        )

    def test_add_auto_offline_fallback_fails_clearly(self):
        self.create_mock_venv()
        res = self.run_pyv("add", "missingpkg", mode="network_then_offline_fail")
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("offline fallback", res.stderr.lower())
        self.assertEqual(len(self.read_uv_calls()), 2)

    def test_add_non_network_error_does_not_retry_offline(self):
        self.create_mock_venv()
        res = self.run_pyv("add", "nonexistent-pkg-xyz", mode="non_network_fail")
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("No solution found", res.stderr)
        self.assertEqual(len(self.read_uv_calls()), 1)

    def test_add_auto_inits_when_venv_absent(self):
        res = self.run_pyv("add", "requests")
        self.assertEqual(res.returncode, 0, msg=res.stderr)
        calls = self.read_uv_calls()
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[0][0], "venv")
        self.assertEqual(calls[1][:2], ["pip", "install"])
        self.assertIn("requests", calls[1])

    def test_add_requires_at_least_one_package(self):
        res = self.run_pyv("add")
        self.assertEqual(res.returncode, 2)
        self.assertIn("at least one package", res.stderr)


class TestRun(PyvTestBase):
    def test_run_python_script_with_args(self):
        self.create_mock_venv()
        script = self.project_dir / "hello.py"
        script.write_text(
            "import os, sys\n"
            "print('ARGS:', sys.argv[1:])\n"
            "print('VENV:', os.environ.get('VIRTUAL_ENV', ''))\n",
            encoding="utf-8",
        )
        res = self.run_pyv("run", "hello.py", "--flag", "42", with_uv=False)
        self.assertEqual(res.returncode, 0, msg=res.stderr)
        self.assertIn("ARGS: ['--flag', '42']", res.stdout)
        self.assertIn(str((self.project_dir / ".venv").resolve()), res.stdout)

    def test_run_venv_executable(self):
        self.create_mock_venv()
        tool = self.project_dir / ".venv" / "bin" / "mytool"
        tool.write_text(
            f"#!{sys.executable}\nimport sys\nprint('TOOL:', ' '.join(sys.argv[1:]))\n",
            encoding="utf-8",
        )
        tool.chmod(tool.stat().st_mode | stat.S_IXUSR)

        res = self.run_pyv("run", "mytool", "-v", "target", with_uv=False)
        self.assertEqual(res.returncode, 0, msg=res.stderr)
        self.assertEqual(res.stdout.strip(), "TOOL: -v target")

    def test_run_missing_venv_fails_clearly(self):
        res = self.run_pyv("run", "app.py", with_uv=False)
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("No .venv found", res.stderr)
        self.assertIn("pyv init", res.stderr)


class TestList(PyvTestBase):
    def test_list_runs_uv_pip_list(self):
        py_exe = self.create_mock_venv()
        res = self.run_pyv("list")
        self.assertEqual(res.returncode, 0, msg=res.stderr)
        self.assertIn("requests", res.stdout)
        self.assertEqual(
            self.read_uv_calls(),
            [["pip", "list", "--python", str(py_exe)]],
        )

    def test_list_missing_venv_fails_clearly(self):
        res = self.run_pyv("list")
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("No .venv found", res.stderr)


class TestCrossPlatformAndUvDiscovery(PyvTestBase):
    def test_find_venv_python_posix_and_windows(self):
        posix_venv = self.root / "posix_venv"
        (posix_venv / "bin").mkdir(parents=True)
        posix_py = posix_venv / "bin" / "python"
        posix_py.write_text("", encoding="utf-8")

        win_venv = self.root / "win_venv"
        (win_venv / "Scripts").mkdir(parents=True)
        win_py = win_venv / "Scripts" / "python.exe"
        win_py.write_text("", encoding="utf-8")

        self.assertEqual(pyv.find_venv_python(posix_venv, platform="linux"), posix_py)
        self.assertEqual(pyv.find_venv_python(win_venv, platform="win32"), win_py)
        # Cross-fallback (e.g. Git Bash / WSL2 accessing the other layout)
        self.assertEqual(pyv.find_venv_python(win_venv, platform="linux"), win_py)
        self.assertEqual(pyv.find_venv_python(posix_venv, platform="msys"), posix_py)

    def test_missing_uv_prints_clear_diagnostic(self):
        res = self.run_pyv("init", with_uv=False)
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("uv", res.stderr)
        self.assertIn("https://astral.sh/uv/install.sh", res.stderr)

    def test_find_uv_in_user_local_bin_and_cargo_bin(self):
        local_uv = self.install_fake_uv(self.fake_home / ".local" / "bin")
        self.assertEqual(
            pyv.find_uv(path_env="", home_dir=self.fake_home),
            str(local_uv),
        )
        local_uv.unlink()

        cargo_uv = self.install_fake_uv(self.fake_home / ".cargo" / "bin")
        self.assertEqual(
            pyv.find_uv(path_env="", home_dir=self.fake_home),
            str(cargo_uv),
        )


class TestInstaller(PyvTestBase):
    def test_install_script_with_offline_pack(self):
        install_dir = self.root / "installed_bin"
        self.install_fake_uv(self.fake_bin)
        env = os.environ.copy()
        env["HOME"] = str(self.fake_home)
        env["PYV_INSTALL_DIR"] = str(install_dir)
        env["FAKE_UV_LOG"] = str(self.uv_log)
        env["FAKE_UV_MODE"] = "ok"
        env["PATH"] = f"{self.fake_bin}{os.pathsep}{env.get('PATH', '')}"

        res = subprocess.run(
            ["bash", str(INSTALL_SH), "--with-offline-pack"],
            cwd=str(REPO_ROOT),
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        self.assertEqual(res.returncode, 0, msg=res.stderr)
        installed_pyv = install_dir / "pyv"
        self.assertTrue(installed_pyv.is_file())
        self.assertTrue(os.access(str(installed_pyv), os.X_OK))

        calls = self.read_uv_calls()
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[0][0], "venv")
        tmp_venv_path = Path(calls[0][-1])
        self.assertFalse(tmp_venv_path.exists(), "Temporary offline pack venv should be deleted")

        self.assertEqual(calls[1][:2], ["pip", "install"])
        for pkg in (
            "numpy",
            "pandas",
            "scipy",
            "matplotlib",
            "scikit-learn",
            "sortedcontainers",
            "pytest",
            "requests",
        ):
            self.assertIn(pkg, calls[1])


if __name__ == "__main__":
    unittest.main()
