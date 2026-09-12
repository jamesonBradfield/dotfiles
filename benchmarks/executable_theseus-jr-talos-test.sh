#!/usr/bin/env bash
# theseus-jr: relink chezmoi to talos (gitea.loc) and test the OS-conditional chezmoi changes.
#
# RUN ON THESEUS-JR, in Git Bash:
#   cat > ~/tjr-chezmoi-test.sh <<'SCRIPT'
#   ...paste this file...
#   SCRIPT
#   bash ~/tjr-chezmoi-test.sh
#
# Nothing is written outside the chezmoi source and ~/. Stages 0-3 are read-only; stage 4 asks
# before it applies. Revert commands print at the end. Validated on theseus-cachy first: the URL
# rewriter, the read-only byte-identity assertion, and the OS-gate render were all exercised there.

set -uo pipefail
BRANCH="${BRANCH:-feat/manage-fish-and-secrets}"
NAME="${NAME:-gitea.loc}"
TAILNET_IP="${TAILNET_IP:-100.92.124.37}"
mask() { sed -E 's#(://[^:/@]+):[^@]*@#\1:***@#'; }

echo "=== 0. context ==="
echo "  host    : $(hostname)   uname: $(uname -s)"
case "$(uname -s)" in
  MINGW*|MSYS*|CYGWIN*) : ;;
  *) echo "  REFUSING: this script asserts Windows-only expectations (.ps1 bootstrap, Git Bash)."
     echo "  It is meant for theseus-jr. Set FORCE=1 to override."; [ "${FORCE:-0}" = 1 ] || exit 1 ;;
esac
echo "  chezmoi : $(chezmoi --version 2>&1 | head -1)"
SRC="$(chezmoi source-path 2>/dev/null)"
echo "  source  : $SRC"
[ -d "$SRC/.git" ] || { echo "  no git source there - run 'chezmoi init' first"; exit 1; }
cd "$SRC" || exit 1
echo "  branch  : $(git rev-parse --abbrev-ref HEAD)"
echo "  origin  : $(git remote get-url origin | mask)"

echo
echo "=== 1. reachability from here ==="
printf "  %s resolves -> " "$NAME"
(nslookup "$NAME" 2>&1 | awk '/^Address|^Addresses/{print $NF}' | tail -2 | tr '\n' ' ') || true
echo
printf "  http://%s/ -> " "$TAILNET_IP"
curl -s -o /dev/null -w 'HTTP %{http_code}\n' --max-time 8 "http://$TAILNET_IP/" || echo "unreachable"

echo
echo "=== 2. relink the remote (every candidate is TESTED before one is set) ==="
cur="$(git remote get-url origin)"
make_url() {   # $1 = current url, $2 = replacement host[:port]
  local u="$1" newhost="$2" scheme rest auth host path port=""
  if [[ "$u" != *://* ]]; then                 # scp-style user@host:path (no port expressible)
    local a="" h="" p=""
    [[ "$u" == *@* ]] && a="${u%%@*}@"
    h="${u#*@}"; p="${h#*:}"; h="${h%%:*}"
    [[ "$newhost" == *:* ]] && newhost="${newhost%%:*}"
    echo "${a}${newhost}:${p}"; return
  fi
  scheme="${u%%://*}"; rest="${u#*://}"
  if [[ "$rest" == *@* ]]; then auth="${rest%%@*}@"; rest="${rest#*@}"; else auth=""; fi
  host="${rest%%/*}"; path="${rest#*/}"
  case "$host" in *:* ) port=":${host##*:}" ;; esac
  case "$newhost" in *:* ) port="" ;; esac
  echo "$scheme://$auth$newhost$port/$path"
}
chosen=""
for cand in "$(make_url "$cur" "$NAME")" "$(make_url "$cur" "$TAILNET_IP")"; do
  printf "  trying %-74s " "$(echo "$cand" | mask)"
  if GIT_TERMINAL_PROMPT=0 git ls-remote --heads "$cand" >/dev/null 2>&1; then echo "OK"; chosen="$cand"; break; else echo "failed"; fi
done
if [ -z "$chosen" ]; then
  echo "  neither candidate worked. Current remote: $(echo "$cur" | mask)"
  echo "  Fix DNS first (talos record -> 100.92.124.37, admin-console split DNS for 'loc'), then re-run."
  exit 1
fi
printf '%s\n' "$cur" > "$HOME/chezmoi-remote-previous.txt"
echo "  setting origin -> $(echo "$chosen" | mask)"
echo "  previous origin saved (unmasked) in ~/chezmoi-remote-previous.txt"
git remote set-url origin "$chosen"
git fetch --prune --tags 2>&1 | tail -3 | sed 's/^/  fetch: /'

echo
echo "=== 3. the branch, and what this machine WOULD do ==="
if git rev-parse --verify --quiet "origin/$BRANCH" >/dev/null; then
  git checkout -B "$BRANCH" "origin/$BRANCH" 2>&1 | tail -2 | sed 's/^/  checkout: /'
else
  echo "  origin/$BRANCH is not on the remote yet."
  echo "  Push it from theseus-cachy first:   git push -u origin $BRANCH"
  echo "  (that branch is local-only, which is also why 'chezmoi update' fails on that box)"
  exit 1
fi

BK="$HOME/chezmoi-test-$(date +%Y%m%d-%H%M%S)"; mkdir -p "$BK"
echo "  backup dir: $BK"
cp -a "$HOME/.bashrc" "$BK/bashrc" 2>/dev/null || true

echo "  --- ignored here (expect: NO .config/fish, NO .config/hypr, NO bin/install-hermes.sh):"
chezmoi ignored 2>/dev/null | grep -vE '^(\.config/hermes|__pycache__|\*\*)' | sed 's/^/      /'

echo "  --- READ-ONLY acceptance test: rendered .bashrc vs the live one"
r="$(chezmoi cat ~/.bashrc 2>/dev/null | md5sum | cut -d' ' -f1)"
c="$(md5sum < "$HOME/.bashrc" 2>/dev/null | cut -d' ' -f1)"
if [ -n "$r" ] && [ "$r" = "$c" ]; then
  echo "      PASS - byte-identical; applying cannot change this file"
else
  echo "      DIFFER - inspect before applying:"; chezmoi diff ~/.bashrc 2>/dev/null | head -20 | sed 's/^/        /'
fi

echo "  --- the Windows bootstrap still renders a real script (run_ scripts have no target path,"
echo "      so this renders the template with the OS forced rather than using 'chezmoi cat'):"
chezmoi execute-template --override-data '{"chezmoi":{"os":"windows"}}' < "$SRC/run_once_install-hermes.ps1.tmpl" 2>&1 | head -3 | sed 's/^/      /'

echo "  --- dry run (writes nothing):"
chezmoi apply --dry-run --verbose > "$BK/dryrun.txt" 2>&1
echo "      exit=$?  lines=$(wc -l < "$BK/dryrun.txt")  log: $BK/dryrun.txt"
grep -iE 'hypr|fish|install-hermes|\.ps1' "$BK/dryrun.txt" | head -8 | sed 's/^/      /'
if grep -qiE '\.config/(fish|hypr)|install-hermes\.sh' "$BK/dryrun.txt"; then
  echo "      *** UNEXPECTED: linux-only paths for this OS - do NOT apply, show me the log"
fi

echo
echo "=== 4. apply (asks first) ==="
read -r -p "  apply now? writes managed files on this machine [y/N] " a
if [ "${a,,}" = "y" ]; then
  chezmoi apply 2>&1 | tail -5 | sed 's/^/  /'
  echo "  --- verification after apply:"
  if cmp -s "$BK/bashrc" "$HOME/.bashrc"; then
    echo "      .bashrc UNCHANGED (byte-identical to the backup) OK"
  else
    echo "      .bashrc CHANGED - diff vs backup:"; diff "$BK/bashrc" "$HOME/.bashrc" | head -20 | sed 's/^/        /'
  fi
  for p in .config/hypr .config/fish bin/install-hermes.sh; do
    [ -e "$HOME/$p" ] && echo "      LEAKED: $p" || echo "      absent OK  $p"
  done
  echo "      windows payload: $(ls -1 "$HOME/bin"/*.ps1 2>/dev/null | wc -l) .ps1 file(s) in ~/bin"
  echo "      run_once state : $(chezmoi state dump 2>/dev/null | grep -ci 'install-hermes') entry(ies)"
else
  echo "  skipped - nothing applied. Re-run and answer y when ready."
fi

cat <<EOF

=== revert ===
  cd "$SRC"
  git checkout main
  cp -a "$BK/bashrc" "\$HOME/.bashrc"
  git remote set-url origin "\$(cat "\$HOME/chezmoi-remote-previous.txt")"
  # from theseus-cachy, if the test failed and you want the branch gone: git push origin --delete $BRANCH
EOF
