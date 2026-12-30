#!/bin/bash
# Apps and games as packages, each installed and versioned by itself.
#
#   tools/app.sh list                 what there is, here and on the phone
#   tools/app.sh new NAME "TITLE"     start a game (apps/NAME, from sdk/template)
#   tools/app.sh check [NAME...]      is it fit to be a package?
#   tools/app.sh build NAME...        put the package together: build/apps/NAME
#   tools/app.sh install NAME...      ... and on the phone, in /data/apps/NAME
#   tools/app.sh install NAME@1.0.0   ... as it was released, nothing to build
#   tools/app.sh remove NAME...       off the phone (scores stay)
#   tools/app.sh release NAME         tag this version and publish it on GitHub
#
# "all" stands for every app in apps/. The phone keeps what it has until the
# new package is there in full and its checksums are right. Files that have
# not changed are not sent again.
set -euo pipefail
. "$(dirname "$0")/env.sh"
APPS=/data/apps
PKG=$repo/build/apps
die() { echo "app.sh: $*" >&2; exit 1; }
field() { python3 -c 'import json,sys; print(json.load(open(sys.argv[1])).get(sys.argv[2], ""))' "$1" "$2"; }
all() { (cd "$repo/apps" && for f in */app.json; do echo "${f%/app.json}"; done); }
expand() { for n in "$@"; do if [ "$n" = all ]; then all; else echo "$n"; fi; done; }
named() { case "$1" in ""|*[!a-z_]*) die "'$1' is no app's name: small letters, as in apps/pyramid" ;; esac; }
known() { named "$1"; [ -f "$repo/apps/$1/app.json" ] || die "there is no apps/$1/app.json"; }
check() { python3 "$repo/tools/app-check.py" "$repo" "$1"; }
sums() { (cd "$1" && find . -type f ! -name files.md5 ! -name .DS_Store | sort | while read -r f; do openssl md5 -r "$f"; done | sed 's/ \*/  /' >files.md5); }
releases() { git -C "$repo" remote get-url origin | sed -E 's#^git@github.com:#https://github.com/#; s#\.git$##; s#$#/releases#'; }

build() {       # build NAME: build/apps/NAME
    known "$1"; check "$1"
    local out=$PKG/$1 src=$repo/apps/$1
    rm -rf "${PKG:?}/${1:?}"; mkdir -p "$out"
    cp "$src"/app.json "$src"/*.py "$out/"
    [ ! -f "$src/icon.txt" ] || cp "$src/icon.txt" "$out/"
    [ ! -f "$src/LICENSES" ] || cp "$src/LICENSES" "$out/"
    [ ! -x "$src/package.sh" ] || "$src/package.sh" "$out"
    sums "$out"
    echo "$1 $(field "$out/app.json" version): $(du -sh "$out" | cut -f1 | tr -d ' ')"
}

fetch() {       # fetch NAME VERSION: a release, to build/apps/NAME
    named "$1"
    local t; t=$(mktemp -d)
    echo "$1 $2: fetching the release"
    curl -fL $([ -t 2 ] && echo --progress-bar || echo -sS) -o "$t/p.tar.gz" "$(releases)/download/$1-v$2/$1-$2.tar.gz" || die "there is no release $1-v$2"
    rm -rf "${PKG:?}/${1:?}"; mkdir -p "$PKG"
    tar -xzf "$t/p.tar.gz" -C "$PKG"; rm -rf "${t:?}"
    (cd "$PKG/$1" && while read -r m f; do [ "$(openssl md5 -r "$f" | cut -d' ' -f1)" = "$m" ] || exit 1; done <files.md5) || die "$1: a file is damaged"
}

send() {        # send NAME: build/apps/NAME to the phone
    named "$1"
    local n=$1 out=$PKG/$1 t; t=$(mktemp -d)
    # what the phone has already, by checksum, is linked over from the old one
    phone_run "cat $APPS/$n/files.md5 2>/dev/null || true" | tr -d '\r' | sort >"$t/there"
    sort "$out/files.md5" >"$t/here"
    if cmp -s "$t/here" "$t/there"; then echo "$n: already on the phone"; rm -rf "${t:?}"; return; fi
    comm -12 "$t/here" "$t/there" | sed 's/^[0-9a-f]*  //' >"$t/same"
    comm -23 "$t/here" "$t/there" | sed 's/^[0-9a-f]*  //' >"$t/new"
    echo ./files.md5 >>"$t/new"
    (cd "$out" && COPYFILE_DISABLE=1 tar --no-xattrs --uid 0 --gid 0 -cf "$t/p.tar" -T "$t/new")
    echo "$n: sending $(du -h "$t/p.tar" | cut -f1 | tr -d ' '); $(wc -l <"$t/same" | tr -d ' ') files are there already"
    # over USB serial files go in pieces: orchard takes 16 MiB at a time
    split -b 15000000 "$t/p.tar" "$t/part."
    phone_run "grep -q ' /data ' /proc/mounts || { echo 'the phone has no /data'; exit 1; }
n=$n; mkdir -p $APPS && cd $APPS && rm -rf \".new-\${n:?}\" \".part-\${n:?}\" && mkdir \".new-\$n\" \".part-\$n\""
    for f in "$t"/part.*; do phone_push "$f" "$APPS/.part-$n/${f##*/}"; done
    echo >>"$t/same"            # (an empty file cannot be sent over serial)
    phone_push "$t/same" "$APPS/.part-$n/same"
    rm -rf "${t:?}"
    phone_run "set -e
n=$n; cd $APPS
while read -r f; do [ -n \"\$f\" ] || continue; mkdir -p \".new-\$n/\${f%/*}\"; ln \"\$n/\$f\" \".new-\$n/\$f\"; done <.part-\$n/same
cat .part-\$n/part.* | tar -xf - -C .new-\$n
rm -rf \".part-\${n:?}\"
if ! (cd .new-\$n && md5sum -c files.md5 >/dev/null 2>&1); then echo \"\$n: damaged on the way\"; rm -rf \".new-\${n:?}\"; exit 1; fi
sync
rm -rf \".old-\${n:?}\"
[ ! -d \$n ] || mv \$n .old-\$n
mv .new-\$n \$n
rm -rf \".old-\${n:?}\"; sync
[ ! -p /run/bus ] || timeout 2 sh -c 'echo \"shell reload\" >/run/bus' || true
echo \"\$n: installed\""
}

cmd=${1:-help}; [ $# -eq 0 ] || shift
case "$cmd" in
check) for n in $(expand "${@:-all}"); do known "$n"; check "$n"; done ;;
build) [ $# -gt 0 ] || die "build what?"; for n in $(expand "$@"); do build "$n"; done ;;
install)
    [ $# -gt 0 ] || die "install what?"
    claim_phone "tools/app.sh install $*"
    for n in $(expand "$@"); do
        case "$n" in *@*) fetch "${n%@*}" "${n#*@}" ;; *) build "$n" ;; esac
        send "${n%@*}"
    done ;;
remove)
    [ $# -gt 0 ] || die "remove what?"
    claim_phone "tools/app.sh remove $*"
    for n in "$@"; do
        named "$n"
        phone_run "n=$n; cd $APPS && [ -d \$n ] || { echo \"\$n: not installed\"; exit 0; }
rm -rf \"$APPS/\${n:?}\" /data/var/cache/soundtrack-\${n:?}.*; sync
[ ! -p /run/bus ] || timeout 2 sh -c 'echo \"shell reload\" >/run/bus' || true
echo \"\$n: removed\""
    done ;;
list)
    pick_phone || true
    there=$(phone_run "cd $APPS 2>/dev/null || exit 0
for d in *; do [ -f \$d/app.json ] && echo \"\$d \$(sed -n 's/.*\"version\": *\"\\([^\"]*\\)\".*/\\1/p' \$d/app.json) \$(du -sh \$d | cut -f1)\"; done; true" 2>/dev/null) || there="?"
    printf '%-12s %-18s %-8s %s\n' NAME TITLE HERE "ON THE PHONE"
    for n in $( (all; [ "$there" = "?" ] || echo "$there" | cut -d' ' -f1) | sort -u); do
        f=$repo/apps/$n/app.json; t=""; v=-
        if [ -f "$f" ]; then t=$(field "$f" title); v=$(field "$f" version); fi
        if [ "$there" = "?" ]; then p="(no phone)"; else p=$(echo "$there" | awk -v n="$n" '$1==n{print $2 " (" $3 ")"; f=1} END{if(!f) print "-"}'); fi
        printf '%-12s %-18s %-8s %s\n' "$n" "$t" "$v" "$p"
    done ;;
new)
    [ $# -eq 2 ] || die 'new NAME "TITLE"'
    named "$1"
    [ ! -e "$repo/apps/$1" ] || die "there is an apps/$1 already"
    mkdir "$repo/apps/$1"
    for f in "$repo"/sdk/template/*; do sed "s/@NAME@/$1/g; s/@TITLE@/$2/g" "$f" >"$repo/apps/$1/$(basename "$f")"; done
    check "$1"
    echo "apps/$1 is ready: tools/sim.sh shows it in the Arcade, tools/app.sh install $1 puts it on the phone" ;;
release)
    [ $# -eq 1 ] || die "release NAME, one at a time"
    n=$1; known "$n"
    [ -z "$(git -C "$repo" status --porcelain -- "apps/$n" sdk)" ] || die "apps/$n or sdk/ has changes that are not committed"
    git -C "$repo" fetch -q origin
    git -C "$repo" merge-base --is-ancestor HEAD origin/main || die "this commit is not on GitHub's main yet"
    v=$(field "$repo/apps/$n/app.json" version); tag=$n-v$v
    [ -z "$(git -C "$repo" ls-remote --tags origin "$tag")" ] || die "$tag is out already: raise the version in apps/$n/app.json"
    build "$n"
    tar=$PKG/$n-$v.tar.gz
    COPYFILE_DISABLE=1 tar --no-xattrs --uid 0 --gid 0 -C "$PKG" -czf "$tar" "$n"
    before=$(git -C "$repo" describe --tags --match "$n-v*" --abbrev=0 2>/dev/null || true)
    { echo "Install: \`tools/app.sh install $n@$v\`"; echo; git -C "$repo" log --no-merges --format='- %s' ${before:+"$before.."}HEAD -- "apps/$n" | head -30; } >"$PKG/notes"
    title="$(field "$repo/apps/$n/app.json" title) $v"
    git -C "$repo" tag -a "$tag" -m "$title"
    git -C "$repo" push -q origin "$tag"
    (cd "$repo" && gh release create "$tag" "$tar" --verify-tag --title "$title" --notes-file "$PKG/notes") ;;
*) sed -n '2,17p' "$0" | sed 's/^# \{0,1\}//' ;;
esac
