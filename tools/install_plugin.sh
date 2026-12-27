#!/bin/sh
# Copy a built .clap plugin into a CLAP host's user plugin folder.
#   tools/install_plugin.sh path/to/Some.clap           # local ~/.clap (Linux) or ~/Library/Audio/Plug-Ins/CLAP (macOS)
#   tools/install_plugin.sh path/to/Some.clap user@host # remote macOS host (scp)
set -eu
bundle=${1:?usage: tools/install_plugin.sh path/to/Some.clap [ssh-host]}
name=$(basename "$bundle")
if [ $# -ge 2 ]; then
  host=$2
  ssh "$host" 'mkdir -p "$HOME/Library/Audio/Plug-Ins/CLAP"'
  scp -r "$bundle" "$host:Library/Audio/Plug-Ins/CLAP/"
  echo "Copied $name to $host:~/Library/Audio/Plug-Ins/CLAP/"
else
  case "$(uname -s)" in
    Darwin) dest="$HOME/Library/Audio/Plug-Ins/CLAP" ;;
    Linux) dest="$HOME/.clap" ;;
    *) dest="$HOME/.clap" ;;
  esac
  mkdir -p "$dest"
  rm -rf "$dest/$name"
  cp -R "$bundle" "$dest/"
  echo "Installed $dest/$name"
fi
