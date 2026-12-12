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
        repo = tmp_path / "demo_repo"
        outside = tmp_path / "outside_dir"
        fake_home = tmp_path / "fake_home"
        (repo).mkdir(parents=True, exist_ok=True)
        outside.mkdir()
        fake_home.mkdir()
        (fake_home / ".gitconfig").write_text(
            "[user]\n\tname = Test User\n\temail = test@example.com\n",
            encoding="utf-8",
        )

        isolated_env = os.environ.copy()
        isolated_env["GIT_CONFIG_NOSYSTEM"] = "1"
        isolated_env["HOME"] = str(fake_home)
        isolated_env["XDG_CONFIG_HOME"] = str(fake_home / ".config")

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
        if native["returncode"] != 0 or "tree-from-index-quoted" not in native["stdout"]:
            failures.append(
                f"make test failed or missing tree-from-index-quoted (exit {native['returncode']})"
            )

        subprocess.run(["git", "init"], cwd=repo, env=isolated_env, check=True, capture_output=True)

        notes_file = repo / "notes.txt"
        spaced_file = repo / "spaced file name.txt"
        notes_file.write_text("alpha\n", encoding="utf-8")
        spaced_file.write_text("quoted path content\n", encoding="utf-8")
        subprocess.run(
            ["git", "add", "notes.txt", "spaced file name.txt"],
            cwd=repo,
            env=isolated_env,
            check=True,
        )
        subprocess.run(
            ["git", "commit", "--no-gpg-sign", "-m", "initial commit with spaces"],
            cwd=repo,
            env=isolated_env,
            check=True,
            capture_output=True,
        )

        # Stage spaced path and leave an unstaged edit on notes.txt
        spaced_file.write_text("quoted path updated staged\n", encoding="utf-8")
        notes_file.write_text("alpha\nunstaged line\n", encoding="utf-8")
        subprocess.run(
            ["git", "add", "spaced file name.txt"],
            cwd=repo,
            env=isolated_env,
            check=True,
        )

        # Case 2: Quoted wildcard '*.txt' without literal '*.txt' file must not match/expand notes.txt
        wildcard_argv = [str(wyag_bin), "add", "*.txt"]
        wildcard_fail = run_cmd(wildcard_argv, repo, env=isolated_env)
        cases_run += 1
        assertions_run += 1
        if wildcard_fail["returncode"] == 0:
            failures.append("Expected non-zero exit when passing unexpanded '*.txt' without literal file")
        cached_after_wildcard = run_cmd(["git", "diff", "--cached", "--name-only"], repo, env=isolated_env)
        assertions_run += 1
        if "notes.txt" in cached_after_wildcard["stdout"].splitlines():
            failures.append("Wildcard '*.txt' unexpectedly matched or staged notes.txt")

        # Case 3: Literal 'wild *.txt' + spaced path -> wyag commit reaches tree_from_index; compare with git write-tree
        star_file = repo / "wild *.txt"
        star_file.write_text("literal wildcard file\n", encoding="utf-8")
        add_star = run_cmd([str(wyag_bin), "add", "wild *.txt"], repo, env=isolated_env)
        before_index = run_cmd(["git", "ls-files", "--stage"], repo, env=isolated_env)
        git_tree = run_cmd(["git", "write-tree"], repo, env=isolated_env)

        commit_argv = [str(wyag_bin), "commit", "-m", "commit '*.txt' and spaced path"]
        wyag_commit = run_cmd(commit_argv, repo, env=isolated_env)
        cases_run += 1

        wyag_head_tree = run_cmd(["git", "rev-parse", "HEAD^{tree}"], repo, env=isolated_env)
        wyag_ls_tree = run_cmd([str(wyag_bin), "ls-tree", "-r", wyag_head_tree["stdout"].strip()], repo, env=isolated_env)
        git_ls_tree = run_cmd(["git", "ls-tree", "-r", git_tree["stdout"].strip()], repo, env=isolated_env)
        after_index = run_cmd(["git", "ls-files", "--stage"], repo, env=isolated_env)
        after_status = run_cmd(["git", "status", "--porcelain"], repo, env=isolated_env)

        assertions_run += 1
        if add_star["returncode"] != 0 or wyag_commit["returncode"] != 0:
            failures.append(
                f"Expected add/commit exit 0, got add={add_star['returncode']}, commit={wyag_commit['returncode']}"
            )
        assertions_run += 1
        if wyag_head_tree["stdout"].strip() != git_tree["stdout"].strip():
            failures.append(
                f"tree_from_index hash mismatch: wyag={wyag_head_tree['stdout'].strip()} git={git_tree['stdout'].strip()}"
            )
        assertions_run += 1
        if wyag_ls_tree["stdout"] != git_ls_tree["stdout"]:
            failures.append(
                f"ls-tree mismatch: wyag={wyag_ls_tree['stdout']!r} git={git_ls_tree['stdout']!r}"
            )
        assertions_run += 1
        if "wild *.txt" not in wyag_ls_tree["stdout"] or "spaced file name.txt" not in wyag_ls_tree["stdout"]:
            failures.append("Expected literal 'wild *.txt' and 'spaced file name.txt' in built tree")
        assertions_run += 1
        if " M notes.txt" not in after_status["stdout"]:
            failures.append("Expected notes.txt unstaged edit to remain unstaged")
        assertions_run += 1
        if before_index["stdout"] != after_index["stdout"]:
            failures.append("Expected index entries to remain unchanged by tree_from_index commit")

        # Case 4: Outside-repository commit fails with expected git-directory error
        outside_fail = run_cmd([str(wyag_bin), "commit", "-m", "outside"], outside, env=isolated_env)
        cases_run += 1
        assertions_run += 1
        if outside_fail["returncode"] == 0:
            failures.append("Expected non-zero exit outside a Git repository")
        assertions_run += 1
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
                "notes_txt": "alpha\\nunstaged line\\n (unstaged, must not be matched by '*.txt')",
                "spaced_file": "spaced file name.txt",
                "quoted_wildcard_argv": ["./wyag", "add", "*.txt"],
                "commit_argv": ["./wyag", "commit", "-m", "commit '*.txt' and spaced path"],
                "outside_repo_args": ["./wyag", "commit", "-m", "outside"],
            },
            "expected": {
                "native_make_test_returncode": 0,
                "unmatched_wildcard_nonzero": True,
                "notes_txt_not_staged_by_wildcard": True,
                "tree_sha_matches_git_write_tree": git_tree["stdout"].strip(),
                "ls_tree_matches_git": True,
                "outside_repo_nonzero": True,
                "outside_repo_error": "Exception: No git directory.",
            },
            "actual": {
                "native_make_test_returncode": native["returncode"],
                "before_index": before_index["stdout"],
                "wildcard_fail": sanitize_result(wildcard_fail, replacements),
                "git_write_tree_sha": git_tree["stdout"].strip(),
                "wyag_commit_tree_sha": wyag_head_tree["stdout"].strip(),
                "wyag_ls_tree_r": sanitize_result(wyag_ls_tree, replacements),
                "git_ls_tree_r": sanitize_result(git_ls_tree, replacements),
                "after_index": after_index["stdout"],
                "after_status": after_status["stdout"],
                "outside_repo_check": sanitize_result(outside_fail, replacements),
            },
            "failures": failures,
        }

        (out_dir / "versions.json").write_text(json.dumps(tools, indent=2) + "\n", encoding="utf-8")
        (out_dir / "results.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

        if failures:
            print("FAILURES:", *failures, sep="\n - ")
            sys.exit(1)

        print(f"ALL R21-T004 CHECKS PASSED ({cases_run} cases, {assertions_run} assertions)")
        sys.exit(0)


if __name__ == "__main__":
    main()
