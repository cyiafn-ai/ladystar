#!/usr/bin/env bash
# Runs a command inside the same container image that CI uses, with the repository mounted at /src.
# This is the most reliable way to build and test: it has every dependency CI has, at the same versions.
#
#   Meta/ladystar/in-ci-container.sh Meta/ladybird.py build
#   Meta/ladystar/in-ci-container.sh Meta/ladybird.py test LibWeb
#   Meta/ladystar/in-ci-container.sh bash          # interactive shell
#
# Build output goes to Build/ in the repository, and vcpkg/ccache state to ~/.cache/ladystar-home, so it is kept
# between runs.
set -euo pipefail

repo_root=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
image=$(grep -oE 'ghcr\.io/ladybirdbrowser/ladybird-ci:[0-9A-Za-z._-]+' "$repo_root/.github/workflows/ci.yml" | head -n1)
home_dir="${LADYSTAR_CONTAINER_HOME:-$HOME/.cache/ladystar-home}"
mkdir -p "$home_dir"

args=(--rm --init --user "$(id -u):$(id -g)" -e HOME=/home/builder -e LADYBIRD_SOURCE_DIR=/src
      -v "$home_dir:/home/builder" -v "$repo_root:/src" -w /src)

# Some sandboxes route traffic through a TLS-inspecting proxy whose CA only the host trusts. Share the host's CA
# bundle so git, vcpkg and pip inside the container trust the same certificates.
if [ -f /etc/ssl/certs/ca-certificates.crt ]; then
  args+=(-v /etc/ssl/certs/ca-certificates.crt:/etc/ssl/certs/ca-certificates.crt:ro
         -e SSL_CERT_FILE=/etc/ssl/certs/ca-certificates.crt
         -e REQUESTS_CA_BUNDLE=/etc/ssl/certs/ca-certificates.crt)
fi

if [ -t 0 ] && [ -t 1 ]; then
  args+=(-it)
fi

exec docker run "${args[@]}" "$image" "$@"
