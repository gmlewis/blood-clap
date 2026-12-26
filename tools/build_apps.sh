#!/bin/sh
# Build both desktop apps and package them as .app bundles with icons.
set -eu
here=$(cd "$(dirname "$0")/.." && pwd)
cd "$here"
blood build soundmatch.main -o "$here/soundmatch"
blood build clap_harness.main -o "$here/clap_harness"
blood build scoretodaw.main -o "$here/scoretodaw_app"
"$here/tools/package_apps.sh" "$here/soundmatch" "$here/clap_harness" "$here/scoretodaw_app"
