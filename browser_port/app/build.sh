#!/bin/bash
# usage: ./build.sh <carve_tool base> <settings version label>
set -e; cd "$(dirname "$0")"
node gen_settings.mjs "$1" src/settings.gen.mjs "$2"
./node_modules/.bin/esbuild src/worker.mjs --bundle --format=iife --minify --target=es2020 --outfile=dist/worker.js --log-level=warning
ls -la dist/worker.js
