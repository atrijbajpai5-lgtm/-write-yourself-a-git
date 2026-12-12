import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path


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


def parse_wyag_log_nodes(stdout):
    nodes = {}
    for line in stdout.splitlines():
        match = re.match(r'^\s*c_([0-9a-f]{40})\s+\[label="([^"]+)"\]\s*$', line)
        if match:
            nodes[match.group(1)] = match.group(2)
    return nodes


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

    cases_run = 0
    failures = []

    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        repo = tmp_path / "log_repo"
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

        # Case 1: Invoke native test suite via make test
        cases_run += 1
        native_test = run_cmd(["make", "test"], repo_root, env=isolated_env)
        if native_test["returncode"] != 0:
            failures.append(f"make test failed with exit {native_test['returncode']}")
        if "R21-T009 focused log check" not in native_test["stdout"]:
            failures.append("Expected 'R21-T009 focused log check' in make test output")

        # Case 2: Compare wyag log with git log before and after staged/unstaged edits
        cases_run += 1
        subprocess.run(["git", "init"], cwd=repo, env=isolated_env, check=True, capture_output=True)
        subprocess.run(["git", "config", "--local", "user.name", "Log Tester"], cwd=repo, env=isolated_env, check=True)
        subprocess.run(["git", "config", "--local", "user.email", "log@example.com"], cwd=repo, env=isolated_env, check=True)

        notes_file = repo / "notes.txt"
        spaced_file = repo / "spaced log entry.txt"
        notes_file.write_text("alpha\n", encoding="utf-8")
        spaced_file.write_text("log space v1\n", encoding="utf-8")

        subprocess.run(["git", "add", "notes.txt", "spaced log entry.txt"], cwd=repo, env=isolated_env, check=True)
        subprocess.run(["git", "commit", "-m", "base commit for log"], cwd=repo, env=isolated_env, check=True, capture_output=True)

        git_log_clean = run_cmd(["git", "log", "--format=%H|%h: %s"], repo, env=isolated_env)
        wyag_log_clean = run_cmd([str(wyag_bin), "log"], repo, env=isolated_env)

        # One staged change and one unstaged change
        notes_file.write_text("alpha\nstaged line\n", encoding="utf-8")
        subprocess.run(["git", "add", "notes.txt"], cwd=repo, env=isolated_env, check=True)
        spaced_file.write_text("log space unstaged line\n", encoding="utf-8")

        before_head = run_cmd(["git", "rev-parse", "HEAD"], repo, env=isolated_env)
        before_index = run_cmd(["git", "ls-files", "--stage"], repo, env=isolated_env)
        git_log_dirty = run_cmd(["git", "log", "--format=%H|%h: %s"], repo, env=isolated_env)
        git_log_oneline = run_cmd(["git", "log", "--oneline"], repo, env=isolated_env)
        wyag_log_dirty = run_cmd([str(wyag_bin), "log"], repo, env=isolated_env)

        if wyag_log_clean["returncode"] != 0 or wyag_log_dirty["returncode"] != 0:
            failures.append(
                f"Expected wyag log exit 0, got clean={wyag_log_clean['returncode']}, dirty={wyag_log_dirty['returncode']}"
            )
        if wyag_log_clean["stdout"] != wyag_log_dirty["stdout"]:
            failures.append("Expected staged and unstaged edits not to change wyag log output")
        if git_log_clean["stdout"] != git_log_dirty["stdout"]:
            failures.append("Expected staged and unstaged edits not to change git log output")

        git_nodes = {}
        for line in git_log_dirty["stdout"].splitlines():
            sha, label = line.split("|", 1)
            git_nodes[sha] = label
        wyag_nodes = parse_wyag_log_nodes(wyag_log_dirty["stdout"])
        if wyag_nodes != git_nodes:
            failures.append(f"wyag log commits {wyag_nodes} do not match git log {git_nodes}")

        # Case 3: Running wyag log outside a repository fails with expected message
        cases_run += 1
        outside_fail = run_cmd([str(wyag_bin), "log"], outside, env=isolated_env)
        if outside_fail["returncode"] == 0:
            failures.append("Expected non-zero exit when running wyag log outside a repository")
        if "No git directory." not in outside_fail["stderr"]:
            failures.append("Expected 'No git directory.' error message outside repository")

        # Case 4: Running wyag log on unknown commit fails with expected message
        cases_run += 1
        bad_commit_fail = run_cmd([str(wyag_bin), "log", "nonexistent_ref_xyz"], repo, env=isolated_env)
        if bad_commit_fail["returncode"] == 0:
            failures.append("Expected non-zero exit when running wyag log on unknown commit")
        if "No such reference nonexistent_ref_xyz." not in bad_commit_fail["stderr"]:
            failures.append("Expected 'No such reference nonexistent_ref_xyz.' error message on unknown commit")

        after_head = run_cmd(["git", "rev-parse", "HEAD"], repo, env=isolated_env)
        after_index = run_cmd(["git", "ls-files", "--stage"], repo, env=isolated_env)
        if before_head["stdout"] != after_head["stdout"] or before_index["stdout"] != after_index["stdout"]:
            failures.append("Expected HEAD and index state to remain unchanged after wyag log")

        if cases_run <= 0:
            failures.append("Zero test cases ran")

        head_sha = before_head["stdout"].strip()
        report = {
            "cases_run": cases_run,
            "tools": tools,
            "inputs": {
                "notes_txt": "alpha\\nstaged line\\n (staged)",
                "spaced_file": "spaced log entry.txt (unstaged)",
                "log_args": ["./wyag", "log"],
                "outside_repo_args": ["./wyag", "log"],
                "bad_commit_args": ["./wyag", "log", "nonexistent_ref_xyz"],
            },
            "expected": {
                "native_make_test_returncode": 0,
                "log_returncode": 0,
                "wyag_nodes_match_git_log": git_nodes,
                "edits_unchanged_output": True,
                "outside_repo_nonzero": True,
                "outside_repo_error": "Exception: No git directory.",
                "bad_commit_nonzero": True,
                "bad_commit_error": "Exception: No such reference nonexistent_ref_xyz.",
                "state_unchanged": True,
            },
            "actual": {
                "native_make_test": {
                    "cmd": native_test["cmd"],
                    "returncode": native_test["returncode"],
                    "focused_test_recorded": "R21-T009 focused log check" in native_test["stdout"],
                },
                "before_head": head_sha,
                "before_index": before_index["stdout"],
                "git_log_oneline": git_log_oneline["stdout"],
                "git_log_nodes": git_nodes,
                "wyag_log_nodes": wyag_nodes,
                "wyag_log_clean": sanitize_result(wyag_log_clean, replacements),
                "wyag_log_dirty": sanitize_result(wyag_log_dirty, replacements),
                "edits_unchanged_output": wyag_log_clean["stdout"] == wyag_log_dirty["stdout"],
                "outside_repo_check": sanitize_result(outside_fail, replacements),
                "bad_commit_check": sanitize_result(bad_commit_fail, replacements),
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

        print(f"ALL R21-T009 CHECKS PASSED ({cases_run} cases)")
        sys.exit(0)


if __name__ == "__main__":
    main()
