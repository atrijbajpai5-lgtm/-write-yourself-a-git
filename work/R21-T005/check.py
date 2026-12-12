import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

EXPECTED_CASES = 4


def run_cmd(cmd, cwd, env=None):
    proc = subprocess.run(cmd, cwd=cwd, env=env, text=True, capture_output=True)
    return {
        "cmd": cmd,
        "returncode": proc.returncode,
        "stdout": proc.stdout,
        "stderr": proc.stderr,
    }


def sanitize_result(res, replacements):
    cleaned = dict(res)
    for key in ("stdout", "stderr"):
        val = cleaned[key]
        for old, new in replacements.items():
            val = val.replace(old, new)
        cleaned[key] = val
    cleaned["cmd"] = [replacements.get(part, part) for part in cleaned["cmd"]]
    return cleaned


def main():
    repo_root = Path(__file__).resolve().parents[2]
    wyag_bin = repo_root / "wyag"
    out_dir = Path(__file__).resolve().parent

    tools = {
        "python3": run_cmd(["python3", "--version"], repo_root)["stdout"].strip(),
        "git": run_cmd(["git", "--version"], repo_root)["stdout"].strip(),
        "make": run_cmd(["make", "--version"], repo_root)["stdout"].splitlines()[0]
        if run_cmd(["make", "--version"], repo_root)["stdout"]
        else "",
        "emacs": run_cmd(["emacs", "--version"], repo_root)["stdout"].splitlines()[0]
        if run_cmd(["emacs", "--version"], repo_root)["stdout"]
        else "",
    }

    failures = []
    cases_run = 0
    assertions_run = 0

    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        repo = tmp_path / "isolated_repo"
        stub_bin_dir = tmp_path / "stub_bin"
        outside = tmp_path / "outside_dir"
        repo.mkdir()
        stub_bin_dir.mkdir()
        outside.mkdir()

        # Meaningful stubbed external command on PATH + fake git that fails if invoked
        stub_helper = stub_bin_dir / "stub_dep"
        stub_helper.write_text("#!/bin/sh\necho \"stub-dep-invoked:$1\"\n", encoding="utf-8")
        stub_helper.chmod(0o755)

        fake_git = stub_bin_dir / "git"
        fake_git.write_text("#!/bin/sh\necho 'fake git stub invoked' >&2\nexit 42\n", encoding="utf-8")
        fake_git.chmod(0o755)

        base_env = os.environ.copy()
        base_env["GIT_CONFIG_NOSYSTEM"] = "1"
        base_env["HOME"] = str(tmp_path / "fake_home")
        Path(base_env["HOME"]).mkdir(exist_ok=True)

        replacements = {
            str(wyag_bin): "./wyag",
            str(repo_root): ".",
            str(tmp_path.resolve()): "<TMP>",
            str(tmp_path): "<TMP>",
        }

        # Case 1: Native test suite via make test
        native = run_cmd(["make", "test"], repo_root, env=base_env)
        cases_run += 1
        assertions_run += 1
        if native["returncode"] != 0 or "tree-to-dict-isolated" not in native["stdout"]:
            failures.append(
                f"make test failed or missing tree-to-dict-isolated (exit {native['returncode']})"
            )

        # Build isolated repo using real git before prepending stub_bin_dir
        subprocess.run(["git", "init"], cwd=repo, env=base_env, check=True, capture_output=True)
        subprocess.run(["git", "config", "--local", "user.name", "Isolated Tester"], cwd=repo, env=base_env, check=True)
        subprocess.run(["git", "config", "--local", "user.email", "isolated@example.com"], cwd=repo, env=base_env, check=True)

        notes_file = repo / "notes.txt"
        spaced_file = repo / "spaced notes.txt"
        notes_file.write_text("alpha\n", encoding="utf-8")
        spaced_file.write_text("space file v1\n", encoding="utf-8")

        subprocess.run(["git", "add", "notes.txt", "spaced notes.txt"], cwd=repo, env=base_env, check=True)
        subprocess.run(["git", "commit", "--no-gpg-sign", "-m", "initial commit"], cwd=repo, env=base_env, check=True, capture_output=True)

        notes_file.write_text("alpha\nstaged change\n", encoding="utf-8")
        subprocess.run(["git", "add", "notes.txt"], cwd=repo, env=base_env, check=True)
        spaced_file.write_text("space file unstaged edit\n", encoding="utf-8")

        before_tree = run_cmd(["git", "rev-parse", "HEAD^{tree}"], repo, env=base_env)
        before_index = run_cmd(["git", "ls-files", "--stage"], repo, env=base_env)
        before_refs = run_cmd(["git", "show-ref"], repo, env=base_env)
        git_status_short = run_cmd(["git", "status", "--short"], repo, env=base_env)
        git_ls_tree = run_cmd(["git", "ls-tree", "HEAD"], repo, env=base_env)

        # Case 2: Stubbed dependency on PATH succeeds; missing dependency when removed from PATH fails
        py_dir = str(Path(sys.executable).parent)
        stub_env = dict(base_env)
        stub_env["PATH"] = f"{stub_bin_dir}:{base_env.get('PATH', '')}"
        missing_dep_env = dict(base_env)
        missing_dep_env["PATH"] = f"{py_dir}:/usr/bin:/bin"

        stub_present = run_cmd(["sh", "-c", "stub_dep probe"], repo, env=stub_env)
        stub_missing = run_cmd(["sh", "-c", "stub_dep probe"], repo, env=missing_dep_env)
        cases_run += 1
        assertions_run += 2
        if stub_present["returncode"] != 0 or stub_present["stdout"].strip() != "stub-dep-invoked:probe":
            failures.append("Expected stub_dep on PATH to succeed with stub-dep-invoked:probe")
        if stub_missing["returncode"] == 0:
            failures.append("Expected stub_dep to fail non-zero when removed from PATH")

        # Case 3: wyag status (calls tree_to_dict) & wyag ls-tree under fake git PATH compared against real git
        wyag_status = run_cmd([str(wyag_bin), "status"], repo, env=stub_env)
        wyag_ls_tree = run_cmd([str(wyag_bin), "ls-tree", "HEAD"], repo, env=stub_env)
        cases_run += 1
        assertions_run += 5
        if wyag_status["returncode"] != 0:
            failures.append(f"Expected wyag status exit 0 even with fake git on PATH, got {wyag_status['returncode']}")
        if "  modified: notes.txt" not in wyag_status["stdout"] or "  modified: spaced notes.txt" not in wyag_status["stdout"]:
            failures.append("Expected both staged notes.txt and unstaged 'spaced notes.txt' in wyag status output")
        if "M  notes.txt" not in git_status_short["stdout"] or ' M "spaced notes.txt"' not in git_status_short["stdout"]:
            failures.append("Expected git status --short to report notes.txt and spaced notes.txt")
        if wyag_ls_tree["returncode"] != 0 or wyag_ls_tree["stdout"] != git_ls_tree["stdout"]:
            failures.append("Expected wyag ls-tree HEAD output to match git ls-tree HEAD")

        after_tree = run_cmd(["git", "rev-parse", "HEAD^{tree}"], repo, env=base_env)
        after_index = run_cmd(["git", "ls-files", "--stage"], repo, env=base_env)
        after_refs = run_cmd(["git", "show-ref"], repo, env=base_env)
        if before_tree["stdout"] != after_tree["stdout"] or before_refs["stdout"] != after_refs["stdout"]:
            failures.append("Expected HEAD tree and refs to remain unchanged")

        # Case 4: Running outside a repository fails with exact error text
        outside_fail = run_cmd([str(wyag_bin), "status"], outside, env=stub_env)
        cases_run += 1
        assertions_run += 2
        if outside_fail["returncode"] == 0:
            failures.append("Expected non-zero exit when running wyag status outside a Git repository")
        if "No git directory." not in outside_fail["stderr"]:
            failures.append(f"Expected 'No git directory.' error outside repo, got {outside_fail['stderr']!r}")

        if assertions_run == 0 or cases_run < EXPECTED_CASES:
            failures.append(
                f"Insufficient execution: cases_run={cases_run} (expected {EXPECTED_CASES}), assertions_run={assertions_run}"
            )

        report = {
            "cases_run": cases_run,
            "assertions_run": assertions_run,
            "tools": tools,
            "inputs": {
                "notes_txt": "alpha\\nstaged change\\n (staged)",
                "spaced_file": "spaced notes.txt (unstaged)",
                "stub_command": ["sh", "-c", "stub_dep probe"],
                "wyag_args": ["./wyag", "status"],
                "outside_repo_args": ["./wyag", "status"],
            },
            "expected": {
                "native_make_test_returncode": 0,
                "stub_present_stdout": "stub-dep-invoked:probe",
                "stub_missing_nonzero": True,
                "wyag_returncode": 0,
                "matches_git_status_and_ls_tree": True,
                "state_unchanged": True,
                "outside_repo_nonzero": True,
                "outside_repo_error": "Exception: No git directory.",
            },
            "actual": {
                "native_make_test_returncode": native["returncode"],
                "before_tree": before_tree["stdout"].strip(),
                "before_refs": before_refs["stdout"],
                "before_index": before_index["stdout"],
                "stub_present": sanitize_result(stub_present, replacements),
                "stub_missing": sanitize_result(stub_missing, replacements),
                "git_status_short": git_status_short["stdout"],
                "wyag_status": sanitize_result(wyag_status, replacements),
                "wyag_ls_tree": sanitize_result(wyag_ls_tree, replacements),
                "after_tree": after_tree["stdout"].strip(),
                "after_refs": after_refs["stdout"],
                "after_index": after_index["stdout"],
                "outside_repo_check": sanitize_result(outside_fail, replacements),
            },
            "failures": failures,
        }

        (out_dir / "versions.json").write_text(json.dumps(tools, indent=2) + "\n", encoding="utf-8")
        (out_dir / "results.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

        if failures:
            print("FAILURES:", *failures, sep="\n - ")
            sys.exit(1)

        print(f"ALL R21-T005 CHECKS PASSED ({cases_run} cases, {assertions_run} assertions)")
        sys.exit(0)


if __name__ == "__main__":
    main()
