#!/bin/sh
# Linux counterpart to run_once_install-hermes.ps1.tmpl, which is gated to Windows.
#
# Deliberately NOT a run_once_ script: chezmoi forks run_ scripts directly, so adding one that only
# works on Linux is a new executable path on the live Windows box (theseus-jr) that cannot be tested
# from here. This is a managed file you run once, by hand, after `chezmoi init --apply`:
#
#     ~/bin/install-hermes.sh
#
# Guarded the same way as the Windows script: skip when the binary is already there, verify after.
set -eu

# This box organises its Hermes home under ~/.config/hermes (the repo's .bashrc/.fish set it too).
# A fresh machine gets the same layout unless HERMES_HOME is already exported.
HERMES_HOME="${HERMES_HOME:-$HOME/.config/hermes}"
export HERMES_HOME

HERMES_BIN="${HOME}/.local/bin/hermes"

if [ -x "$HERMES_BIN" ]; then
    echo "[dotfiles] hermes already installed at $HERMES_BIN - nothing to do."
    exit 0
fi

echo "[dotfiles] installing Hermes Agent CLI into HERMES_HOME=$HERMES_HOME (--skip-setup)"
echo "[dotfiles] run 'hermes setup' afterwards to pick a provider and model"

curl -fsSL https://raw.githubusercontent.com/NousResearch/hermes-agent/main/scripts/install.sh \
    | bash -s -- --skip-setup

if [ -x "$HERMES_BIN" ]; then
    echo "[dotfiles] installed: $HERMES_BIN"
else
    echo "[dotfiles] install appears to have failed - $HERMES_BIN not found" >&2
    exit 1
fi
