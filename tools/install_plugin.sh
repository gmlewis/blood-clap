#!/bin/sh
# Copy a generated .clap bundle into a CLAP plugin folder.
#   tools/install_plugin.sh path/to/SoundMatch-foo.clap            # local ~/Library/Audio/Plug-Ins/CLAP
#   tools/install_plugin.sh path/to/SoundMatch-foo.clap HOST       # remote host (scp), e.g. glenn-macm2pro
set -eu
bundle=${1:?usage: tools/install_plugin.sh path/to/Some.clap [ssh-host]}
name=$(basename "$bundle")
if [ $# -ge 2 ]; then
  host=$2
  ssh "$host" 'mkdir -p "$HOME/Library/Audio/Plug-Ins/CLAP"'
  scp -r "$bundle" "$host:Library/Audio/Plug-Ins/CLAP/"
  echo "Copied $name to $host:~/Library/Audio/Plug-Ins/CLAP/"
else
  dest="$HOME/Library/Audio/Plug-Ins/CLAP"
  mkdir -p "$dest"
  rm -rf "$dest/$name"
  cp -R "$bundle" "$dest/"
  echo "Installed $dest/$name"
fi
