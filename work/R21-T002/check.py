import json
import subprocess
import sys
import tempfile
from pathlib import Path

EXPECTED_CASES = 4


def run_cmd(cmd, cwd):
    proc = subprocess.run(cmd, cwd=cwd, text=True, capture_output=True)
    return {
        "cmd": cmd,
        "returncode": proc.returncode,
        "stdout": proc.stdout,
        "stderr": proc.stderr,
    }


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

    # Case 1: Native test suite (wyag-tests.sh)
    native = run_cmd(["./wyag-tests.sh"], repo_root)
    cases_run += 1
    if native["returncode"] != 0:
        failures.append(
            f"Native test suite failed with exit {native['returncode']}: {native['stderr']}"
        )

    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp) / "demo_repo"
        repo.mkdir()
        subprocess.run(["git", "init"], cwd=repo, check=True, capture_output=True)
        subprocess.run(["git", "config", "user.name", "Test User"], cwd=repo, check=True)
        subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=repo, check=True)

        sub = repo / "nested"
        sub.mkdir()
        (repo / "notes.txt").write_text("alpha\n", encoding="utf-8")
        (repo / "spaced file.txt").write_text("beta\n", encoding="utf-8")
        (sub / "child.txt").write_text("child\n", encoding="utf-8")
        subprocess.run(["git", "add", "."], cwd=repo, check=True)
        subprocess.run(
            ["git", "commit", "-m", "initial tree"], cwd=repo, check=True, capture_output=True
        )

        # One staged change (notes.txt) and one unstaged change (spaced file.txt)
        (repo / "notes.txt").write_text("alpha\nstaged change\n", encoding="utf-8")
        (repo / "spaced file.txt").write_text("beta\nunstaged change\n", encoding="utf-8")
        subprocess.run(["git", "add", "notes.txt"], cwd=repo, check=True)

        tree_sha = run_cmd(["git", "write-tree"], repo)["stdout"].strip()
        git_nonrec = run_cmd(["git", "ls-tree", tree_sha], repo)
        git_rec = run_cmd(["git", "ls-tree", "-r", tree_sha], repo)

        # Case 2: Minimum tree argument (-r omitted)
        wyag_nonrec = run_cmd([str(wyag_bin), "ls-tree", tree_sha], repo)
        cases_run += 1
        if wyag_nonrec["returncode"] != 0:
            failures.append(
                f"Expected exit 0 for ls-tree, got {wyag_nonrec['returncode']}"
            )
        if wyag_nonrec["stdout"] != git_nonrec["stdout"]:
            failures.append(
                f"Non-recursive stdout mismatch: expected {git_nonrec['stdout']!r}, got {wyag_nonrec['stdout']!r}"
            )

        # Case 3: Recursive flag (-r)
        wyag_rec = run_cmd([str(wyag_bin), "ls-tree", "-r", tree_sha], repo)
        cases_run += 1
        if wyag_rec["returncode"] != 0:
            failures.append(
                f"Expected exit 0 for ls-tree -r, got {wyag_rec['returncode']}"
            )
        if wyag_rec["stdout"] != git_rec["stdout"]:
            failures.append(
                f"Recursive stdout mismatch: expected {git_rec['stdout']!r}, got {wyag_rec['stdout']!r}"
            )

        # Case 4: Invalid invocations (missing tree arg -> exit 2 + usage; invalid tree -> non-zero, no traceback)
        missing_arg = run_cmd([str(wyag_bin), "ls-tree"], repo)
        invalid_tree = run_cmd([str(wyag_bin), "ls-tree", "0" * 40], repo)
        cases_run += 1
        if missing_arg["returncode"] != 2:
            failures.append(
                f"Expected exit code 2 for missing tree argument, got {missing_arg['returncode']}"
            )
        if "usage:" not in (missing_arg["stdout"] + missing_arg["stderr"]).lower():
            failures.append(
                f"Expected usage message for missing tree argument, got stderr={missing_arg['stderr']!r}"
            )
        if invalid_tree["returncode"] == 0:
            failures.append("Expected non-zero exit for invalid/nonexistent tree reference")
        if "Traceback (most recent call last):" in invalid_tree["stderr"]:
            failures.append(
                f"Expected clean error without raw traceback for invalid tree, got: {invalid_tree['stderr']!r}"
            )

        if cases_run < EXPECTED_CASES:
            failures.append(f"Expected at least {EXPECTED_CASES} cases to run, got {cases_run}")

        report = {
            "cases_run": cases_run,
            "expected_cases": EXPECTED_CASES,
            "tools": tools,
            "inputs": {
                "fixture": "notes.txt ('alpha\\n'), 'spaced file.txt', one staged change, one unstaged change",
                "tree_sha": tree_sha,
                "non_recursive_args": ["./wyag", "ls-tree", tree_sha],
                "recursive_args": ["./wyag", "ls-tree", "-r", tree_sha],
                "missing_tree_args": ["./wyag", "ls-tree"],
                "invalid_tree_args": ["./wyag", "ls-tree", "0" * 40],
            },
            "expected": {
                "native_tests_returncode": 0,
                "non_recursive_returncode": 0,
                "recursive_returncode": 0,
                "git_non_recursive_stdout": git_nonrec["stdout"],
                "git_recursive_stdout": git_rec["stdout"],
                "missing_tree_returncode": 2,
                "missing_tree_contains_usage": True,
                "invalid_tree_nonzero": True,
                "invalid_tree_no_traceback": True,
            },
            "actual": {
                "native_tests_returncode": native["returncode"],
                "wyag_non_recursive_returncode": wyag_nonrec["returncode"],
                "wyag_non_recursive_stdout": wyag_nonrec["stdout"],
                "wyag_recursive_returncode": wyag_rec["returncode"],
                "wyag_recursive_stdout": wyag_rec["stdout"],
                "missing_tree_returncode": missing_arg["returncode"],
                "missing_tree_stderr": missing_arg["stderr"],
                "invalid_tree_returncode": invalid_tree["returncode"],
                "invalid_tree_stderr": invalid_tree["stderr"],
            },
            "failures": failures,
        }

        (out_dir / "versions.json").write_text(json.dumps(tools, indent=2) + "\n", encoding="utf-8")
        (out_dir / "results.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

        if failures:
            print("FAILURES:", *failures, sep="\n - ")
            sys.exit(1)

        print(f"ALL R21-T002 CHECKS PASSED ({cases_run} cases)")
        sys.exit(0)


if __name__ == "__main__":
    main()
