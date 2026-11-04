#!/bin/sh
set -eu

# Debian Runtime-Abhängigkeit; Version bleibt im Dockerfile sichtbar.
if [ "$#" -eq 1 ] && { [ "$1" = "--help" ] || [ "$1" = "-h" ]; }; then
    printf 'Usage: install_ffmpeg.sh VERSION\n'
    exit 0
fi

if [ "$#" -ne 1 ] || [ -z "$1" ]; then
    printf 'Usage: install_ffmpeg.sh VERSION\n' >&2
    exit 2
fi

export DEBIAN_FRONTEND=noninteractive
apt-get update
apt-get install -y --no-install-recommends "ffmpeg=$1"
rm -rf /var/lib/apt/lists/*
