import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import zlib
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


def write_raw_loose_object(repo_path, raw_bytes):
    sha = hashlib.sha1(raw_bytes).hexdigest()
    obj_path = repo_path / ".git" / "objects" / sha[:2] / sha[2:]
    obj_path.parent.mkdir(parents=True, exist_ok=True)
    obj_path.write_bytes(zlib.compress(raw_bytes))
    return sha


def main():
    repo_root = Path(__file__).resolve().parents[2]
    wyag_bin = repo_root / "wyag"
    libwyag_src = repo_root / "libwyag.py"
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
        repo = tmp_path / "obj_repo"
        repo.mkdir()

        isolated_env = os.environ.copy()
        isolated_env["GIT_CONFIG_NOSYSTEM"] = "1"
        isolated_env["HOME"] = str(tmp_path / "fake_home")
        Path(isolated_env["HOME"]).mkdir(exist_ok=True)
        isolated_env["GIT_AUTHOR_NAME"] = "Object Tester"
        isolated_env["GIT_AUTHOR_EMAIL"] = "object@example.com"
        isolated_env["GIT_AUTHOR_DATE"] = "2020-01-01 00:00:00 +0000"
        isolated_env["GIT_COMMITTER_NAME"] = "Object Tester"
        isolated_env["GIT_COMMITTER_EMAIL"] = "object@example.com"
        isolated_env["GIT_COMMITTER_DATE"] = "2020-01-01 00:00:00 +0000"

        replacements = {
            str(wyag_bin): "./wyag",
            str(repo_root): ".",
            str(tmp_path.resolve()): "<TMP>",
            str(tmp_path): "<TMP>",
            sys.executable: "python3",
        }

        # Case 1: Native test suite including R21-T010 focused object_read regression check
        cases_run += 1
        native_test = run_cmd(["make", "test"], repo_root, env=isolated_env)
        if native_test["returncode"] != 0:
            failures.append(f"make test failed with exit {native_test['returncode']}")
        if "R21-T010 focused object_read regression check" not in native_test["stdout"]:
            failures.append("Expected 'R21-T010 focused object_read regression check' in make test output")

        # Set up temporary repository with notes.txt ("alpha\n"), spaced filename,
        # one staged change, and one unstaged change.
        subprocess.run(["git", "init"], cwd=repo, env=isolated_env, check=True, capture_output=True)
        subprocess.run(["git", "config", "--local", "user.name", "Object Tester"], cwd=repo, env=isolated_env, check=True)
        subprocess.run(["git", "config", "--local", "user.email", "object@example.com"], cwd=repo, env=isolated_env, check=True)

        notes_file = repo / "notes.txt"
        spaced_file = repo / "spaced object.txt"
        notes_file.write_text("alpha\n", encoding="utf-8")
        spaced_file.write_text("space v1\n", encoding="utf-8")

        subprocess.run(["git", "add", "notes.txt", "spaced object.txt"], cwd=repo, env=isolated_env, check=True)
        subprocess.run(["git", "commit", "--no-gpg-sign", "-m", "base object_read commit"], cwd=repo, env=isolated_env, check=True, capture_output=True)

        committed_notes_sha = run_cmd(["git", "rev-parse", "HEAD:notes.txt"], repo, env=isolated_env)["stdout"].strip()
        committed_spaced_sha = run_cmd(["git", "rev-parse", "HEAD:spaced object.txt"], repo, env=isolated_env)["stdout"].strip()

        # Staged change to notes.txt + unstaged change to spaced object.txt
        notes_file.write_text("alpha\nstaged change\n", encoding="utf-8")
        subprocess.run(["git", "add", "notes.txt"], cwd=repo, env=isolated_env, check=True)
        spaced_file.write_text("space unstaged edit\n", encoding="utf-8")

        before_head = run_cmd(["git", "rev-parse", "HEAD"], repo, env=isolated_env)
        before_index = run_cmd(["git", "ls-files", "--stage"], repo, env=isolated_env)

        # Case 2: Valid object reads compared against Git CLI (blob, commit, index, ref)
        cases_run += 1
        git_blob_notes = run_cmd(["git", "cat-file", "blob", committed_notes_sha], repo, env=isolated_env)
        wyag_blob_notes = run_cmd([str(wyag_bin), "cat-file", "blob", committed_notes_sha], repo, env=isolated_env)
        git_blob_spaced = run_cmd(["git", "cat-file", "blob", committed_spaced_sha], repo, env=isolated_env)
        wyag_blob_spaced = run_cmd([str(wyag_bin), "cat-file", "blob", committed_spaced_sha], repo, env=isolated_env)
        git_commit_head = run_cmd(["git", "cat-file", "commit", "HEAD"], repo, env=isolated_env)
        wyag_commit_head = run_cmd([str(wyag_bin), "cat-file", "commit", "HEAD"], repo, env=isolated_env)
        git_ls_files = run_cmd(["git", "ls-files"], repo, env=isolated_env)
        wyag_ls_files = run_cmd([str(wyag_bin), "ls-files"], repo, env=isolated_env)
        wyag_rev_parse = run_cmd([str(wyag_bin), "rev-parse", "HEAD"], repo, env=isolated_env)

        if wyag_blob_notes["returncode"] != 0 or wyag_blob_notes["stdout"] != git_blob_notes["stdout"]:
            failures.append("wyag cat-file blob on notes.txt did not match git cat-file")
        if wyag_blob_spaced["returncode"] != 0 or wyag_blob_spaced["stdout"] != git_blob_spaced["stdout"]:
            failures.append("wyag cat-file blob on spaced object.txt did not match git cat-file")
        if wyag_commit_head["returncode"] != 0 or wyag_commit_head["stdout"] != git_commit_head["stdout"]:
            failures.append("wyag cat-file commit HEAD did not match git cat-file")
        if wyag_ls_files["returncode"] != 0 or wyag_ls_files["stdout"] != git_ls_files["stdout"]:
            failures.append("wyag ls-files did not match git ls-files")
        if wyag_rev_parse["returncode"] != 0 or wyag_rev_parse["stdout"] != before_head["stdout"]:
            failures.append("wyag rev-parse HEAD did not match git rev-parse HEAD")

        # Case 3: Temporary one-condition mutant in an isolated copy is rejected by valid input
        cases_run += 1
        mutant_dir = tmp_path / "mutant_sandbox"
        mutant_dir.mkdir()
        mutant_wyag = mutant_dir / "wyag"
        mutant_lib = mutant_dir / "libwyag.py"
        shutil.copy2(wyag_bin, mutant_wyag)
        lib_text = libwyag_src.read_text(encoding="utf-8")
        target_cond = "if size != len(raw)-y-1:"
        mutated_cond = "if size == len(raw)-y-1:"
        if lib_text.count(target_cond) != 1:
            failures.append(f"Expected 1 occurrence of '{target_cond}' in libwyag.py")
        else:
            mutant_lib.write_text(lib_text.replace(target_cond, mutated_cond, 1), encoding="utf-8")

        mutant_check = run_cmd(
            [sys.executable, str(mutant_wyag), "cat-file", "blob", committed_notes_sha],
            repo,
            env=isolated_env,
        )
        if mutant_check["returncode"] == 0:
            failures.append("Expected valid notes.txt blob to fail against one-condition mutant (mutant survived)")
        if f"Malformed object {committed_notes_sha}: bad length" not in mutant_check["stderr"]:
            failures.append("Expected malformed length error from one-condition mutant")

        # Case 4: Failure/edge-state assertions on unmutated wyag (malformed length, unknown type, missing object)
        cases_run += 1
        malformed_sha = write_raw_loose_object(repo, b"blob 999\x00alpha\n")
        malformed_fail = run_cmd([str(wyag_bin), "cat-file", "blob", malformed_sha], repo, env=isolated_env)
        if malformed_fail["returncode"] == 0:
            failures.append("Expected non-zero exit for malformed object length")
        if f"Malformed object {malformed_sha}: bad length" not in malformed_fail["stderr"]:
            failures.append("Expected 'Malformed object ...: bad length' stderr for malformed object")

        unknown_type_sha = write_raw_loose_object(repo, b"bogus 5\x00hello")
        unknown_type_fail = run_cmd([str(wyag_bin), "cat-file", "blob", unknown_type_sha], repo, env=isolated_env)
        if unknown_type_fail["returncode"] == 0:
            failures.append("Expected non-zero exit for unknown object type")
        if f"Unknown type bogus for object {unknown_type_sha}" not in unknown_type_fail["stderr"]:
            failures.append("Expected 'Unknown type bogus' stderr for unknown object type")

        missing_sha = committed_notes_sha[:2] + ("0" * 38)
        missing_check = run_cmd(
            [
                sys.executable,
                "-c",
                "import sys; sys.path.insert(0, sys.argv[1]); import libwyag; "
                "r = libwyag.repo_find(sys.argv[2]); "
                "res = libwyag.object_read(r, sys.argv[3]); "
                "assert res is None, res; print('NONE_OK')",
                str(repo_root),
                str(repo),
                missing_sha,
            ],
            repo,
            env=isolated_env,
        )
        if missing_check["returncode"] != 0 or "NONE_OK" not in missing_check["stdout"]:
            failures.append("Expected object_read on missing object sha (existing prefix dir) to return None")

        missing_cli_fail = run_cmd([str(wyag_bin), "cat-file", "blob", missing_sha], repo, env=isolated_env)
        if missing_cli_fail["returncode"] == 0:
            failures.append("Expected non-zero exit when running wyag cat-file on missing object sha")

        after_head = run_cmd(["git", "rev-parse", "HEAD"], repo, env=isolated_env)
        after_index = run_cmd(["git", "ls-files", "--stage"], repo, env=isolated_env)
        if before_head["stdout"] != after_head["stdout"] or before_index["stdout"] != after_index["stdout"]:
            failures.append("Expected HEAD and index state to remain unchanged")

        if cases_run <= 0:
            failures.append("Zero test cases ran")

        replacements[str(mutant_wyag)] = "<TMP>/mutant_sandbox/wyag"
        replacements[str(mutant_lib)] = "<TMP>/mutant_sandbox/libwyag.py"

        report = {
            "cases_run": cases_run,
            "tools": tools,
            "inputs": {
                "notes_txt": "alpha\\n (committed) -> alpha\\nstaged change\\n (staged)",
                "spaced_file": "spaced object.txt (unstaged)",
                "committed_notes_sha": committed_notes_sha,
                "committed_spaced_sha": committed_spaced_sha,
                "mutant_condition": f"{target_cond} -> {mutated_cond}",
                "malformed_object_raw": "blob 999\\x00alpha\\n",
                "unknown_type_raw": "bogus 5\\x00hello",
                "missing_sha": missing_sha,
            },
            "expected": {
                "native_make_test_returncode": 0,
                "valid_object_reads_match_git": True,
                "mutant_rejected_by_valid_input": True,
                "malformed_length_nonzero": True,
                "malformed_length_error": f"Malformed object {malformed_sha}: bad length",
                "unknown_type_nonzero": True,
                "unknown_type_error": f"Unknown type bogus for object {unknown_type_sha}",
                "missing_object_returns_none": True,
                "state_unchanged": True,
            },
            "actual": {
                "native_make_test": {
                    "cmd": native_test["cmd"],
                    "returncode": native_test["returncode"],
                    "focused_test_recorded": "R21-T010 focused object_read regression check" in native_test["stdout"],
                },
                "before_head": before_head["stdout"].strip(),
                "before_index": before_index["stdout"],
                "wyag_blob_notes": sanitize_result(wyag_blob_notes, replacements),
                "git_blob_notes": sanitize_result(git_blob_notes, replacements),
                "wyag_blob_spaced": sanitize_result(wyag_blob_spaced, replacements),
                "wyag_commit_head": sanitize_result(wyag_commit_head, replacements),
                "wyag_ls_files": sanitize_result(wyag_ls_files, replacements),
                "mutant_rejected": sanitize_result(mutant_check, replacements),
                "malformed_length_fail": sanitize_result(malformed_fail, replacements),
                "unknown_type_fail": sanitize_result(unknown_type_fail, replacements),
                "missing_object_check": {
                    "returncode": missing_check["returncode"],
                    "stdout": missing_check["stdout"].strip(),
                },
                "missing_cli_fail": sanitize_result(missing_cli_fail, replacements),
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

        print(f"ALL R21-T010 CHECKS PASSED ({cases_run} cases)")
        sys.exit(0)


if __name__ == "__main__":
    main()
