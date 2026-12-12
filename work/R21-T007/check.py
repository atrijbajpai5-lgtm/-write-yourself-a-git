import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

EXPECTED_CASES = 3
EXPECTED_WYAG_STDOUT = (
    "On branch master.\n"
    "Changes to be committed:\n"
    "  modified: notes.txt\n"
    "\n"
    "Changes not staged for commit:\n"
    "  modified: spaced status.txt\n"
    "\n"
    "Untracked files:\n"
)
EXPECTED_GIT_SHORT = 'M  notes.txt\n M "spaced status.txt"\n'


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
        repo = tmp_path / "status_repo"
        outside = tmp_path / "outside_dir"
        repo.mkdir()
        outside.mkdir()

        isolated_env = os.environ.copy()
        isolated_env["GIT_CONFIG_NOSYSTEM"] = "1"
        isolated_env["HOME"] = str(tmp_path / "fake_home")
        Path(isolated_env["HOME"]).mkdir(exist_ok=True)

        replacements = {
            str(wyag_bin): "./wyag",
            str(repo_root): ".",
            str(tmp_path.resolve()): "<TMP>",
            str(tmp_path): "<TMP>",
        }

        # Case 1: Native test suite via make test
        native = run_cmd(["make", "test"], repo_root, env=isolated_env)
        cases_run += 1
        assertions_run += 1
        if native["returncode"] != 0 or "cmd-status-usage-example" not in native["stdout"]:
            failures.append(
                f"make test failed or missing cmd-status-usage-example (exit {native['returncode']})"
            )

        # Case 2: Usage example setup, exact wyag status output, and git status comparison
        subprocess.run(["git", "init", "-b", "master"], cwd=repo, env=isolated_env, check=True, capture_output=True)
        subprocess.run(["git", "config", "--local", "user.name", "Status Tester"], cwd=repo, env=isolated_env, check=True)
        subprocess.run(["git", "config", "--local", "user.email", "status@example.com"], cwd=repo, env=isolated_env, check=True)

        notes_file = repo / "notes.txt"
        spaced_file = repo / "spaced status.txt"
        notes_file.write_text("alpha\n", encoding="utf-8")
        spaced_file.write_text("status space v1\n", encoding="utf-8")

        subprocess.run(["git", "add", "notes.txt", "spaced status.txt"], cwd=repo, env=isolated_env, check=True)
        subprocess.run(["git", "commit", "--no-gpg-sign", "-m", "initial commit"], cwd=repo, env=isolated_env, check=True, capture_output=True)

        notes_file.write_text("alpha\nstaged update\n", encoding="utf-8")
        subprocess.run(["git", "add", "notes.txt"], cwd=repo, env=isolated_env, check=True)
        spaced_file.write_text("status space unstaged update\n", encoding="utf-8")

        before_index = run_cmd(["git", "ls-files", "--stage"], repo, env=isolated_env)
        before_head = run_cmd(["git", "rev-parse", "HEAD"], repo, env=isolated_env)
        git_status = run_cmd(["git", "status", "--short"], repo, env=isolated_env)
        wyag_status = run_cmd([str(wyag_bin), "status"], repo, env=isolated_env)
        after_index = run_cmd(["git", "ls-files", "--stage"], repo, env=isolated_env)
        after_head = run_cmd(["git", "rev-parse", "HEAD"], repo, env=isolated_env)
        cases_run += 1

        assertions_run += 4
        if wyag_status["returncode"] != 0:
            failures.append(f"Expected wyag status exit 0, got {wyag_status['returncode']}")
        if wyag_status["stdout"] != EXPECTED_WYAG_STDOUT:
            failures.append(
                f"Exact wyag status mismatch:\nexpected={EXPECTED_WYAG_STDOUT!r}\nactual={wyag_status['stdout']!r}"
            )
        if git_status["stdout"] != EXPECTED_GIT_SHORT:
            failures.append(
                f"git status --short mismatch: expected={EXPECTED_GIT_SHORT!r}, actual={git_status['stdout']!r}"
            )
        if before_index["stdout"] != after_index["stdout"] or before_head["stdout"] != after_head["stdout"]:
            failures.append("Expected index and HEAD to remain unchanged after wyag status")

        # Case 3: Failure case outside a Git repository asserts exit code and exact message
        outside_fail = run_cmd([str(wyag_bin), "status"], outside, env=isolated_env)
        cases_run += 1
        assertions_run += 2
        if outside_fail["returncode"] == 0:
            failures.append("Expected non-zero exit when running wyag status outside a repository")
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
                "notes_txt": "alpha\\nstaged update\\n (staged)",
                "spaced_file": "spaced status.txt (unstaged)",
                "status_args": ["./wyag", "status"],
                "outside_repo_args": ["./wyag", "status"],
            },
            "expected": {
                "native_make_test_returncode": 0,
                "status_returncode": 0,
                "wyag_status_stdout": EXPECTED_WYAG_STDOUT,
                "git_status_short": EXPECTED_GIT_SHORT,
                "state_unchanged": True,
                "outside_repo_nonzero": True,
                "outside_repo_error": "Exception: No git directory.",
            },
            "actual": {
                "native_make_test_returncode": native["returncode"],
                "before_head": before_head["stdout"].strip(),
                "before_index": before_index["stdout"],
                "git_status_short": git_status["stdout"],
                "wyag_status": sanitize_result(wyag_status, replacements),
                "after_head": after_head["stdout"].strip(),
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

        print(f"ALL R21-T007 CHECKS PASSED ({cases_run} cases, {assertions_run} assertions)")
        sys.exit(0)


if __name__ == "__main__":
    main()
