#!/usr/bin/env bash

REPO_DIR="$(pwd)"
set -e

function step() {
    pos=$(caller)
    echo $pos $@
}

wyag=$(realpath ./wyag)

testdir=/tmp/wyag-tests
if [[ -e $testdir ]]; then
    rm -rf $testdir/*
else
    mkdir $testdir
fi
cd $testdir
step "working on $(pwd)"

step Create repos
"$wyag" init left
git init right > /dev/null

step status
cd left
git status > /dev/null
cd ../right
git status > /dev/null
cd ..

step hash-object
echo "Don't read me" > README
"$wyag" hash-object README > hash1
git hash-object README > hash2
cmp --quiet hash1 hash2

step hash-object -w
cd left
"$wyag" hash-object -w ../README > /dev/null
cd ../right
git hash-object -w ../README > /dev/null
cd ..
ls left/.git/objects/b1/7df541639ec7814a9ad274e177d9f8da1eb951 > /dev/null
ls right/.git/objects/b1/7df541639ec7814a9ad274e177d9f8da1eb951 > /dev/null

step cat-file
cd left
"$wyag" cat-file blob b17d > ../file1
cd ../right
git cat-file blob b17d > ../file2
cd ..
cmp file1 file2

step cat-file with long hash
cd left
"$wyag" cat-file blob b17df541639ec7814a9ad274e177d9f8da1eb951 > ../file1
cd ../right
git cat-file blob b17df541639ec7814a9ad274e177d9f8da1eb951 > ../file2
cd ..
cmp file1 file2

step "Create commit (git only, nothing is tested)" #@FIXME Add wyag commit
cd left
echo "Aleph" > hebraic-letter.txt
git add hebraic-letter.txt
GIT_AUTHOR_DATE="2010-01-01 01:02:03 +0100" \
               GIT_AUTHOR_NAME="wyag-tests.sh" \
               GIT_AUTHOR_EMAIL="wyag@example.com" \
               GIT_COMMITTER_DATE="2010-01-01 01:02:03 +0100" \
               GIT_COMMITTER_NAME="wyag-tests.sh" \
               GIT_COMMITTER_EMAIL="wyag@example.com" \
               git commit --no-gpg-sign -m "Initial commit" > /dev/null
cd ../right
echo "Aleph" > hebraic-letter.txt
git add hebraic-letter.txt
GIT_AUTHOR_DATE="2010-01-01 01:02:03 +0100" \
               GIT_AUTHOR_NAME="wyag-tests.sh" \
               GIT_AUTHOR_EMAIL="wyag@example.com" \
               GIT_COMMITTER_DATE="2010-01-01 01:02:03 +0100" \
               GIT_COMMITTER_NAME="wyag-tests.sh" \
               GIT_COMMITTER_EMAIL="wyag@example.com" \
               git commit --no-gpg-sign -m "Initial commit" > /dev/null

cd ..

step cat-file on commit object without indirection
cd left
"$wyag" cat-file commit HEAD > ../file1
cd ../right
git cat-file commit HEAD > ../file2
cd ..
cmp file1 file2

step cat-file on tree object redirected from commit
cd left
"$wyag" cat-file tree HEAD > ../file1
cd ../right
git cat-file tree HEAD > ../file2
cd ..
cmp file1 file2

step "Add some directories and commits (git only, nothing is tested)" #@FIXME Add wyag commit
cd left
mkdir a
echo "Alpha" > a/greek_letters
mkdir b
echo "Hamza" > a/arabic_letters
git add a/*
GIT_AUTHOR_DATE="2010-01-01 01:02:03 +0100" \
               GIT_AUTHOR_NAME="wyag-tests.sh" \
               GIT_AUTHOR_EMAIL="wyag@example.com" \
               GIT_COMMITTER_DATE="2010-01-01 01:02:03 +0100" \
               GIT_COMMITTER_NAME="wyag-tests.sh" \
               GIT_COMMITTER_EMAIL="wyag@example.com" \
               git commit --no-gpg-sign -m "Commit 2" > /dev/null
cd ../right
mkdir a
echo "Alpha" > a/greek_letters
mkdir b
echo "Hamza" > a/arabic_letters
git add a/*
GIT_AUTHOR_DATE="2010-01-01 01:02:03 +0100" \
               GIT_AUTHOR_NAME="wyag-tests.sh" \
               GIT_AUTHOR_EMAIL="wyag@example.com" \
               GIT_COMMITTER_DATE="2010-01-01 01:02:03 +0100" \
               GIT_COMMITTER_NAME="wyag-tests.sh" \
               GIT_COMMITTER_EMAIL="wyag@example.com" \
               git commit --no-gpg-sign -m "Commit 2" > /dev/null
cd ..

step ls-tree
cd left
"$wyag" ls-tree HEAD > ../file1
cd ../right
git ls-tree HEAD > ../file2
cd ..
cmp file1 file2

step checkout
# Git and Wyag syntax are different here
cd left
"$wyag" checkout HEAD ../temp1
mkdir ../temp2
cd  ../temp2
git --git-dir=../right/.git checkout .
cd ..
diff -r temp1 temp2
rm -rf temp1 temp2

step rev-parse
cd left
"$wyag" rev-parse HEAD  > ../file1
"$wyag" rev-parse 75ee4 >> ../file1
"$wyag" rev-parse 8a617  >> ../file1
#@FIXME Tags missing, branches missing, remotes missing
cd ../right
git rev-parse HEAD   > ../file2
git rev-parse 75ee4 >> ../file2
git rev-parse 8a617  >> ../file2
cd ..
cmp file1 file2

step "ls-files "
cd left
"$wyag" ls-files > ../file1
cd ../right
git ls-files > ../file2
cd ..
cmp file1 file2

gitignore_prepare() {
    mkdir -p a/b/c/
    echo "!*.txt" > a/b/c/.gitignore
    echo "*.txt" > a/b/.gitignore
    echo "*.org" > a/.gitignore
    git add -A
}

step "gitignore"
cd left
gitignore_prepare
"$wyag" check-ignore a/b/c/hello.txt > ../file1
"$wyag" check-ignore a/b/hello.txt >> ../file1
"$wyag" check-ignore a/hello.org >> ../file1
"$wyag" check-ignore hello.org >> ../file1
cd ../right
set +e # git will return with non-zero
gitignore_prepare
git check-ignore a/b/c/hello.txt > ../file2
git check-ignore a/b/hello.txt >> ../file2
git check-ignore a/hello.org >> ../file2
git check-ignore hello.org >> ../file2
set -e
cd ..
cmp file1 file2




step THIS WAS A TRIUMPH
step "I'M MAKING A NOTE HERE"
step "HUGE SUCCESS"

step "R21-T009 focused log check"
R21_T009_TMP="$(mktemp -d)"
R21_T010_TMP="$(mktemp -d)"
R21_T008_TMP="$(mktemp -d)"
trap 'rm -rf "$R21_T008_TMP" "$R21_T009_TMP" "$R21_T010_TMP"' EXIT
mkdir -p "$R21_T009_TMP/repo" "$R21_T009_TMP/outside"
(
  cd "$R21_T009_TMP/repo"
  git init -q
  git config user.name "Log Test"
  git config user.email "log@example.com"
  printf "alpha\n" > notes.txt
  printf "space v1\n" > "spaced log entry.txt"
  git add notes.txt "spaced log entry.txt"
  git commit -q -m "base commit for log"
  "$wyag" log > "$R21_T009_TMP/log_clean"
  git log --format="%h: %s" > "$R21_T009_TMP/git_labels"
  printf "alpha\nstaged\n" > notes.txt
  git add notes.txt
  printf "space unstaged\n" > "spaced log entry.txt"
  "$wyag" log > "$R21_T009_TMP/log_dirty"
  cmp "$R21_T009_TMP/log_clean" "$R21_T009_TMP/log_dirty"
  grep -F "$(cat "$R21_T009_TMP/git_labels")" "$R21_T009_TMP/log_dirty" > /dev/null
  if "$wyag" log nonexistent_ref_xyz > /dev/null 2>&1; then
    echo "Expected wyag log on unknown ref to fail" >&2
    exit 1
  fi
)
if (cd "$R21_T009_TMP/outside" && "$wyag" log > /dev/null 2>&1); then
  echo "Expected wyag log outside repo to fail" >&2
  exit 1
fi

step "R21-T010 focused object_read regression check"
mkdir -p "$R21_T010_TMP/repo"
(
  cd "$R21_T010_TMP/repo"
  git init -q
  git config user.name "Object Read Test"
  git config user.email "obj@example.com"
  printf "alpha\n" > notes.txt
  printf "space v1\n" > "spaced object.txt"
  git add notes.txt "spaced object.txt"
  GIT_AUTHOR_DATE="2020-01-01 00:00:00 +0000" \
  GIT_COMMITTER_DATE="2020-01-01 00:00:00 +0000" \
  git commit --no-gpg-sign -q -m "object_read baseline"
  blob_sha="$(git rev-parse HEAD:notes.txt)"
  "$wyag" cat-file blob "$blob_sha" > "$R21_T010_TMP/wyag_blob"
  git cat-file blob "$blob_sha" > "$R21_T010_TMP/git_blob"
  cmp "$R21_T010_TMP/wyag_blob" "$R21_T010_TMP/git_blob"
  bad_sha="$(python3 -c '
import hashlib, pathlib, zlib
raw = b"blob 999\x00alpha\n"
sha = hashlib.sha1(raw).hexdigest()
p = pathlib.Path(".git/objects", sha[:2], sha[2:])
p.parent.mkdir(parents=True, exist_ok=True)
p.write_bytes(zlib.compress(raw))
print(sha)
')"
  set +e
  err_out="$("$wyag" cat-file blob "$bad_sha" 2>&1)"
  rc=$?
  set -e
  if [ "$rc" -eq 0 ]; then
    echo "Expected malformed object length to fail" >&2
    exit 1
  fi
  echo "$err_out" | grep -q "bad length"
)

step "R21-T008 focused status check"
(cd "$R21_T008_TMP" && git init -q && git config user.name "Test" && git config user.email "test@example.com" && printf "alpha\n" > notes.txt && git add notes.txt && git commit -q -m "init" && printf "beta\n" >> notes.txt && "$REPO_DIR/wyag" status >/dev/null)
if (cd "$R21_T008_TMP/.." && "$REPO_DIR/wyag" status >/dev/null 2>&1); then
  echo "Expected wyag status outside repo to fail" >&2
  exit 1
fi
