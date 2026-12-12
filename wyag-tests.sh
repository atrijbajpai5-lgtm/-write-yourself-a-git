#!/usr/bin/env bash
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




step "tree-to-dict-isolated"
R21_T005_TMP="$(mktemp -d)"
trap 'rm -rf "$R21_T005_TMP"' EXIT
mkdir -p "$R21_T005_TMP/fake_home" "$R21_T005_TMP/repo" "$R21_T005_TMP/stub_bin"
cat > "$R21_T005_TMP/stub_bin/stub_dep" <<'EOF'
#!/bin/sh
echo "stub-dep-invoked:$1"
EOF
chmod +x "$R21_T005_TMP/stub_bin/stub_dep"
(
  export HOME="$R21_T005_TMP/fake_home"
  export GIT_CONFIG_NOSYSTEM=1
  cd "$R21_T005_TMP/repo"
  git init -q
  git config --local user.name "Isolated Tester"
  git config --local user.email "isolated@example.com"
  printf 'alpha\n' > notes.txt
  printf 'space file v1\n' > "spaced notes.txt"
  git add notes.txt "spaced notes.txt"
  GIT_AUTHOR_DATE="2010-01-01 01:02:03 +0100" \
  GIT_COMMITTER_DATE="2010-01-01 01:02:03 +0100" \
  git commit --no-gpg-sign -q -m "base commit"
  printf 'alpha\nstaged change\n' > notes.txt
  git add notes.txt
  printf 'space file unstaged edit\n' > "spaced notes.txt"

  # Exercise stub command on PATH, then verify missing dependency when removed from PATH
  PY_DIR="$(dirname "$(command -v python3)")"
  PATH="$R21_T005_TMP/stub_bin:$PATH" stub_dep probe | grep -q "^stub-dep-invoked:probe$"
  set +e
  PATH="$PY_DIR:/usr/bin:/bin" stub_dep probe > /dev/null 2>&1
  rc_missing_dep=$?
  set -e
  test "$rc_missing_dep" -ne 0

  # Put a failing fake git on PATH to verify wyag status (and tree_to_dict) needs no external git
  cat > "$R21_T005_TMP/stub_bin/git" <<'EOF'
#!/bin/sh
echo "fake git should not be called by wyag" >&2
exit 42
EOF
  chmod +x "$R21_T005_TMP/stub_bin/git"
  PATH="$R21_T005_TMP/stub_bin:$PY_DIR:/usr/bin:/bin" "$wyag" status > "$R21_T005_TMP/wyag_status"
  grep -q "  modified: notes.txt" "$R21_T005_TMP/wyag_status"
  grep -q "  modified: spaced notes.txt" "$R21_T005_TMP/wyag_status"
  git status --short > "$R21_T005_TMP/git_status"
  grep -q '^M  notes.txt$' "$R21_T005_TMP/git_status"
  grep -q '^ M "spaced notes.txt"$' "$R21_T005_TMP/git_status"
  "$wyag" ls-tree HEAD > "$R21_T005_TMP/wyag_lstree"
  git ls-tree HEAD > "$R21_T005_TMP/git_lstree"
  cmp "$R21_T005_TMP/wyag_lstree" "$R21_T005_TMP/git_lstree"
)

step THIS WAS A TRIUMPH
step "I'M MAKING A NOTE HERE"
step "HUGE SUCCESS"
