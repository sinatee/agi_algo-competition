#!/usr/bin/env bash

set -euo pipefail

: "${XDG_RUNTIME_DIR:?XDG_RUNTIME_DIR is not set}"
: "${WAYLAND_DISPLAY:?WAYLAND_DISPLAY is not set}"

podman create \
  --name akgi_algo_competition \
  --hostname kgi_algo_competition \
  -v /home/pa-duk/Desktop/kgi_algo_competition:/root/kgi_algo_competition:Z \
  docker.io/library/python:3.12-slim \
  sleep infinity
