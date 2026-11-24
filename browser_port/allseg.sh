#!/bin/bash
export NPY_DISABLE_CPU_FEATURES="AVX512F AVX512CD AVX512_SKX AVX512_CLX AVX512_CNL AVX512_ICL AVX512_SPR AVX2 FMA3 AVX512_KNL AVX512_KNM"
U="/mnt/user-data/uploads/Project management - Fullcast"; C="$U/Claude outputs/carve_tool"; DBX="$U/DBX csv/FY28 Fullcast_ Custom Field Prep [Prev -Dummy Data Load]  - DBX_17Nov.csv"
seg=$1; tag=$2; shift 2; SETS="$@"
ref=/tmp/ref/$seg/$tag; rm -rf $ref; mkdir -p $ref
cd "$C"; /tmp/v2/bin/python build_carve.py "$DBX" $ref --segment segments/$seg.json --method engine --iteration $tag --set $SETS > /tmp/ref/$seg-$tag.log 2>&1
tail -3 /tmp/ref/$seg-$tag.log | head -3
cd /home/claude/jsport; SUM=comp node --max-old-space-size=6000 cmp_run.mjs "$C" $seg $tag "$DBX" $ref ${TODAY:-2026-11-18} $SETS 2>&1 | tail -20
