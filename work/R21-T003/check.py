import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

EXPECTED_CASES = 3


def run_cmd(cmd, cwd, env=None):
    proc = subprocess.run(cmd, cwd=cwd, env=env, text=True, capture_output=True)
    return {
        "cmd": cmd,
        "returncode": proc.returncode,
        "stdout": proc.stdout,
        "stderr": proc.stderr,
    }


def sanitize_text(text, replacements):
    for old, new in replacements.items():
        text = text.replace(old, new)
    return text


def normalize_refs(text):
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    return "\n".join(sorted(lines)) + ("\n" if lines else "")


def snapshot_state(repo):
    refs = run_cmd(["git", "show-ref"], repo)["stdout"]
    ls_files = run_cmd(["git", "ls-files", "--stage"], repo)["stdout"]
    status = run_cmd(["git", "status", "--porcelain"], repo)["stdout"]
    notes_content = (repo / "notes.txt").read_text(encoding="utf-8")
    spaced_content = (repo / "spaced note.txt").read_text(encoding="utf-8")
    return {
        "refs": refs,
        "index_stage": ls_files,
        "status_porcelain": status,
        "notes_txt": notes_content,
        "spaced_note_txt": spaced_content,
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
    assertions_run = 0

    # Case 1: Native test suite (make test / wyag-tests.sh)
    native = run_cmd(["make", "test"], repo_root)
    cases_run += 1
    assertions_run += 1
    if native["returncode"] != 0:
        failures.append(
            f"Native tests failed with exit {native['returncode']}: {native['stderr']}"
        )

    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        repo = tmp_path / "demo_repo"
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

        subprocess.run(["git", "init"], cwd=repo, env=isolated_env, check=True, capture_output=True)
        subprocess.run(["git", "config", "--local", "user.name", "Test User"], cwd=repo, env=isolated_env, check=True)
        subprocess.run(["git", "config", "--local", "user.email", "test@example.com"], cwd=repo, env=isolated_env, check=True)

        (repo / "notes.txt").write_text("alpha\n", encoding="utf-8")
        (repo / "spaced note.txt").write_text("beta initial\n", encoding="utf-8")
        subprocess.run(["git", "add", "notes.txt", "spaced note.txt"], cwd=repo, env=isolated_env, check=True)
        subprocess.run(
            ["git", "commit", "--no-gpg-sign", "-m", "initial commit"], cwd=repo, env=isolated_env, check=True, capture_output=True
        )

        # Create a second branch, a tag, and one staged + one unstaged change
        subprocess.run(["git", "checkout", "-b", "feature/refs"], cwd=repo, env=isolated_env, check=True, capture_output=True)
        (repo / "notes.txt").write_text("alpha\nstaged line\n", encoding="utf-8")
        subprocess.run(["git", "add", "notes.txt"], cwd=repo, env=isolated_env, check=True)
        (repo / "spaced note.txt").write_text("beta unstaged edit\n", encoding="utf-8")
        subprocess.run(
            ["git", "commit", "--no-gpg-sign", "-m", "feature commit"], cwd=repo, env=isolated_env, check=True, capture_output=True
        )
        subprocess.run(["git", "tag", "v0.1"], cwd=repo, env=isolated_env, check=True, capture_output=True)

        # Re-apply a staged change and an unstaged change so working state is exercised
        (repo / "notes.txt").write_text("alpha\nstaged line\n", encoding="utf-8")
        subprocess.run(["git", "add", "notes.txt"], cwd=repo, env=isolated_env, check=True)
        (repo / "spaced note.txt").write_text("beta unstaged edit\n", encoding="utf-8")

        before_state = snapshot_state(repo)
        git_show_ref = run_cmd(["git", "show-ref"], repo, env=isolated_env)
        wyag_show_ref = run_cmd([str(wyag_bin), "show-ref"], repo, env=isolated_env)
        after_state = snapshot_state(repo)

        # Case 2: Normalized multi-ref show-ref output matches git show-ref and preserves state
        cases_run += 1
        norm_git = normalize_refs(git_show_ref["stdout"])
        norm_wyag = normalize_refs(wyag_show_ref["stdout"])
        ref_count = len([line for line in norm_wyag.splitlines() if line.strip()])

        assertions_run += 1
        if wyag_show_ref["returncode"] != 0:
            failures.append(
                f"Expected exit 0 for wyag show-ref, got {wyag_show_ref['returncode']}"
            )
        assertions_run += 1
        if ref_count < 2:
            failures.append(f"Expected at least 2 refs in show-ref output, got {ref_count}")
        assertions_run += 1
        if norm_wyag != norm_git:
            failures.append(
                f"Normalized show-ref mismatch: expected {norm_git!r}, got {norm_wyag!r}"
            )
        assertions_run += 1
        if before_state != after_state:
            failures.append(
                "Expected repository refs, index, and worktree state to remain unchanged after show-ref"
            )

        # Case 3: Outside-repository failure asserts specific error text
        outside_fail = run_cmd([str(wyag_bin), "show-ref"], outside, env=isolated_env)
        cases_run += 1
        outside_err_combined = (outside_fail["stdout"] + "\n" + outside_fail["stderr"]).lower()
        assertions_run += 1
        if outside_fail["returncode"] == 0:
            failures.append("Expected non-zero exit when running show-ref outside a Git repository")
        assertions_run += 1
        if not any(
            phrase in outside_err_combined
            for phrase in ("not a git repository", "no git directory", "git directory")
        ):
            failures.append(
                f"Expected specific git-directory error message outside repo, got: {outside_fail['stderr']!r}"
            )

        if assertions_run == 0 or cases_run < EXPECTED_CASES:
            failures.append(
                f"Insufficient test execution: cases_run={cases_run} (expected {EXPECTED_CASES}), assertions_run={assertions_run}"
            )

        report = {
            "cases_run": cases_run,
            "expected_cases": EXPECTED_CASES,
            "assertions_run": assertions_run,
            "tools": tools,
            "inputs": {
                "success_args": ["./wyag", "show-ref"],
                "outside_repo_args": ["./wyag", "show-ref"],
                "refs_created": ["refs/heads/main (or master)", "refs/heads/feature/refs", "refs/tags/v0.1"],
                "files": {
                    "notes.txt": "alpha\\nstaged line\\n (staged)",
                    "spaced note.txt": "beta unstaged edit\\n (unstaged)",
                },
            },
            "expected": {
                "native_tests_returncode": 0,
                "returncode": 0,
                "min_refs": 2,
                "normalized_git_show_ref_stdout": norm_git,
                "state_unchanged": True,
                "outside_repo_nonzero": True,
                "outside_repo_error_contains_git_dir_reason": True,
            },
            "actual": {
                "native_tests_returncode": native["returncode"],
                "before_state": before_state,
                "wyag_show_ref_returncode": wyag_show_ref["returncode"],
                "normalized_wyag_show_ref_stdout": norm_wyag,
                "after_state": after_state,
                "outside_repo_returncode": outside_fail["returncode"],
                "outside_repo_stderr": sanitize_text(outside_fail["stderr"], replacements),
            },
            "failures": failures,
        }

        (out_dir / "versions.json").write_text(json.dumps(tools, indent=2) + "\n", encoding="utf-8")
        (out_dir / "results.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

        if failures:
            print("FAILURES:", *failures, sep="\n - ")
            sys.exit(1)

        print(f"ALL R21-T003 CHECKS PASSED ({cases_run} cases, {assertions_run} assertions)")
        sys.exit(0)


if __name__ == "__main__":
    main()
