import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

EXPECTED_CASES = 5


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
    cleaned["cmd"] = [
        sanitize_text_val(part, replacements) for part in cleaned["cmd"]
    ]
    return cleaned


def sanitize_text_val(val, replacements):
    for old, new in replacements.items():
        val = val.replace(old, new)
    return val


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
        wyag_fresh = tmp_path / "wyag_fresh_repo"
        git_fresh = tmp_path / "git_fresh_repo"
        nonempty_dir = tmp_path / "nonempty_worktree"
        repo = tmp_path / "tracked_repo"
        blocking_file = tmp_path / "not_a_directory.txt"
        nonempty_dir.mkdir()
        repo.mkdir()
        blocking_file.write_text("file blocking mkdir\n", encoding="utf-8")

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
        if native["returncode"] != 0 or "init-characterization" not in native["stdout"]:
            failures.append(
                f"make test failed or missing init-characterization (exit {native['returncode']})"
            )

        # Tracked repo with notes.txt, spaced filename, one staged + one unstaged change
        subprocess.run(["git", "init"], cwd=repo, env=isolated_env, check=True, capture_output=True)
        subprocess.run(["git", "config", "--local", "user.name", "Init Tester"], cwd=repo, env=isolated_env, check=True)
        subprocess.run(["git", "config", "--local", "user.email", "init@example.com"], cwd=repo, env=isolated_env, check=True)

        notes_file = repo / "notes.txt"
        spaced_file = repo / "spaced init note.txt"
        notes_file.write_text("alpha\n", encoding="utf-8")
        spaced_file.write_text("init space content\n", encoding="utf-8")
        subprocess.run(["git", "add", "notes.txt", "spaced init note.txt"], cwd=repo, env=isolated_env, check=True)
        subprocess.run(["git", "commit", "--no-gpg-sign", "-m", "base commit"], cwd=repo, env=isolated_env, check=True, capture_output=True)
        notes_file.write_text("alpha\nstaged note\n", encoding="utf-8")
        subprocess.run(["git", "add", "notes.txt"], cwd=repo, env=isolated_env, check=True)
        spaced_file.write_text("init space unstaged edit\n", encoding="utf-8")

        before_index = run_cmd(["git", "ls-files", "--stage"], repo, env=isolated_env)
        before_head = run_cmd(["git", "rev-parse", "HEAD"], repo, env=isolated_env)

        # Case 2: Compare wyag init .git layout and HEAD against git init -b master
        wyag_init_ok = run_cmd([str(wyag_bin), "init", str(wyag_fresh)], tmp_path, env=isolated_env)
        git_init_ok = run_cmd(["git", "init", "-q", "-b", "master", str(git_fresh)], tmp_path, env=isolated_env)
        cases_run += 1

        wyag_head = (wyag_fresh / ".git" / "HEAD").read_text(encoding="utf-8") if (wyag_fresh / ".git" / "HEAD").is_file() else ""
        git_head = (git_fresh / ".git" / "HEAD").read_text(encoding="utf-8") if (git_fresh / ".git" / "HEAD").is_file() else ""

        assertions_run += 4
        if wyag_init_ok["returncode"] != 0 or git_init_ok["returncode"] != 0:
            failures.append(f"Expected init exit 0, got wyag={wyag_init_ok['returncode']}, git={git_init_ok['returncode']}")
        if wyag_head != git_head:
            failures.append(f".git/HEAD mismatch: wyag={wyag_head!r} git={git_head!r}")
        for rel_dir in ("objects", "refs/heads", "refs/tags", "branches"):
            if not (wyag_fresh / ".git" / rel_dir).is_dir():
                failures.append(f"Missing .git/{rel_dir} directory in wyag init layout")
        for rel_file in ("HEAD", "config", "description"):
            if not (wyag_fresh / ".git" / rel_file).is_file():
                failures.append(f"Missing .git/{rel_file} file in wyag init layout")

        # Case 3: wyag init on a non-empty worktree without .git succeeds and preserves files
        (nonempty_dir / "notes.txt").write_text("alpha\n", encoding="utf-8")
        (nonempty_dir / "spaced init note.txt").write_text("existing\n", encoding="utf-8")
        nonempty_init = run_cmd([str(wyag_bin), "init", str(nonempty_dir)], tmp_path, env=isolated_env)
        cases_run += 1
        assertions_run += 3
        if nonempty_init["returncode"] != 0:
            failures.append(f"Expected wyag init on non-empty worktree without .git to succeed, got {nonempty_init['returncode']}")
        if not (nonempty_dir / ".git" / "HEAD").is_file():
            failures.append("Expected .git/HEAD inside initialized non-empty worktree")
        if (nonempty_dir / "notes.txt").read_text(encoding="utf-8") != "alpha\n":
            failures.append("Expected existing notes.txt content to be preserved after wyag init")

        # Case 4: Re-initializing existing non-empty .git fails with exact error text
        reinit_fail = run_cmd([str(wyag_bin), "init", str(nonempty_dir)], tmp_path, env=isolated_env)
        cases_run += 1
        assertions_run += 2
        if reinit_fail["returncode"] == 0:
            failures.append("Expected wyag init on directory with non-empty .git to fail")
        if "is not empty!" not in reinit_fail["stderr"]:
            failures.append(f"Expected 'is not empty!' error text, got {reinit_fail['stderr']!r}")

        # Case 5: Passing a regular file path fails with exact error text, tracked repo unchanged
        file_fail = run_cmd([str(wyag_bin), "init", str(blocking_file)], tmp_path, env=isolated_env)
        cases_run += 1
        assertions_run += 3
        if file_fail["returncode"] == 0:
            failures.append("Expected wyag init on regular file path to fail")
        if "is not a directory!" not in file_fail["stderr"]:
            failures.append(f"Expected 'is not a directory!' error text, got {file_fail['stderr']!r}")

        after_index = run_cmd(["git", "ls-files", "--stage"], repo, env=isolated_env)
        after_head = run_cmd(["git", "rev-parse", "HEAD"], repo, env=isolated_env)
        if before_index["stdout"] != after_index["stdout"] or before_head["stdout"] != after_head["stdout"]:
            failures.append("Expected tracked repository index and HEAD to remain untouched")

        if assertions_run == 0 or cases_run < EXPECTED_CASES:
            failures.append(
                f"Insufficient execution: cases_run={cases_run} (expected {EXPECTED_CASES}), assertions_run={assertions_run}"
            )

        report = {
            "cases_run": cases_run,
            "assertions_run": assertions_run,
            "tools": tools,
            "inputs": {
                "init_target": "<TMP>/wyag_fresh_repo",
                "nonempty_target": "<TMP>/nonempty_worktree",
                "notes_txt": "alpha\\nstaged note\\n (staged)",
                "spaced_file": "spaced init note.txt (unstaged)",
                "init_args": ["./wyag", "init", "<TMP>/wyag_fresh_repo"],
                "reinit_args": ["./wyag", "init", "<TMP>/nonempty_worktree"],
                "bad_file_args": ["./wyag", "init", "<TMP>/not_a_directory.txt"],
            },
            "expected": {
                "native_make_test_returncode": 0,
                "init_returncode": 0,
                "head_matches_git_init": True,
                "nonempty_worktree_init_returncode": 0,
                "reinit_nonzero": True,
                "reinit_error": "is not empty!",
                "bad_file_nonzero": True,
                "bad_file_error": "is not a directory!",
                "tracked_repo_unchanged": True,
            },
            "actual": {
                "native_make_test_returncode": native["returncode"],
                "before_head": before_head["stdout"].strip(),
                "before_index": before_index["stdout"],
                "wyag_init": sanitize_result(wyag_init_ok, replacements),
                "wyag_head": wyag_head,
                "git_head": git_head,
                "nonempty_init": sanitize_result(nonempty_init, replacements),
                "reinit_fail": sanitize_result(reinit_fail, replacements),
                "file_fail": sanitize_result(file_fail, replacements),
                "after_head": after_head["stdout"].strip(),
                "after_index": after_index["stdout"],
            },
            "failures": failures,
        }

        (out_dir / "versions.json").write_text(json.dumps(tools, indent=2) + "\n", encoding="utf-8")
        (out_dir / "results.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

        if failures:
            print("FAILURES:", *failures, sep="\n - ")
            sys.exit(1)

        print(f"ALL R21-T006 CHECKS PASSED ({cases_run} cases, {assertions_run} assertions)")
        sys.exit(0)


if __name__ == "__main__":
    main()
