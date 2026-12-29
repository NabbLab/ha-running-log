#!/bin/sh
# Offline fixture entrypoint. Do not provision tooling or contact Home Assistant.
set -eu
cd "$(dirname "$0")/.."
exec make verify
