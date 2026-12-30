#!/usr/bin/env bash
# bench_table.sh: runs `vaf bench` for each model, takes the peaks of VRAM, GTT and RAM
# while it runs, and prints one Markdown table with a
# column per model (Reddit-safe: the first header cell is not empty).
#
#   ./bench_table.sh [--option key=value ...] model[@key=value,...] ...
#   ./bench_table.sh --option think=low qwen4 qwen4@draft_num_predict=2 mistral-5-nano
#
# --option applies to every model, model@key=value,key=value to that one.
# VRAM, GTT and RAM are the peaks while the bench runs (sampled every
# second; vaf bench unloads the model at its end). VRAM and GTT come from the amdgpu driver (/sys/class/drm/card*/device),
# RAM from /proc/meminfo, without the GTT it also counts: Linux with an AMD GPU only (checked at the start).
# Above the table: CPU, RAM, GPU, OS, kernel, Ollama version and date.
# Run it in the VAF project folder. VAF_CMD changes the command
# (default: "uv run vaf"). The full bench reports stay where vaf bench saves them.

# SPDX-License-Identifier: AGPL-3.0-or-later

set -euo pipefail

VAF_CMD=${VAF_CMD:-"uv run vaf"}
options=()
models=()
while [ $# -gt 0 ]; do
  case "$1" in
    --option) options+=("--option" "$2"); shift 2 ;;
    --option=*) options+=("--option" "${1#--option=}"); shift ;;
    -h|--help) sed -n '2,15p' "$0"; exit 0 ;;
    *) models+=("$1"); shift ;;
  esac
done
[ ${#models[@]} -gt 0 ] || { echo "usage: $0 [--option key=value ...] model [model ...]" >&2; exit 1; }

# The memory rows read the amdgpu driver: on anything else they would be 0
[ "$(uname -s)" = Linux ] || { echo "bench_table.sh needs Linux (it reads /sys and /proc)." >&2; exit 1; }
gpu_dir=""
for d in /sys/class/drm/card*/device; do
  [ -r "$d/mem_info_vram_used" ] && { gpu_dir=$d; break; }
done
[ -n "$gpu_dir" ] || { echo "No AMD GPU with the amdgpu driver found (no mem_info_vram_used under /sys/class/drm)." >&2; exit 1; }

# What the numbers were measured on, printed above the table
system_lines() {
  local cpu os gpu pci ollama ram
  cpu=$(awk -F': ' '/^model name/ {print $2; exit}' /proc/cpuinfo)
  ram=$(LC_ALL=C awk '/MemTotal/ {printf "%.0f", $2 / 2^20}' /proc/meminfo)
  os=$( . /etc/os-release 2>/dev/null; echo "${PRETTY_NAME:-Linux}")
  pci=$(basename "$(readlink -f "$gpu_dir")")
  # lspci (pciutils) names the GPU; without it the PCI address stands
  gpu=$(lspci -s "$pci" 2>/dev/null | sed 's/^[^:]*: *[^:]*: *//') || gpu=""
  ollama=$(ollama --version 2>/dev/null | grep -oE '[0-9]+\.[0-9]+\.[0-9]+' | tail -1) || ollama=""
  echo "- Hardware: ${cpu:-unknown CPU}, ${ram} GiB RAM; GPU: ${gpu:-$pci} ($(LC_ALL=C awk -v v="$(<"$gpu_dir/mem_info_vram_total")" -v g="$(<"$gpu_dir/mem_info_gtt_total")" 'BEGIN {printf "VRAM %.1f GiB, GTT %.1f GiB", v / 2^30, g / 2^30}'))"
  echo "- OS: $os, kernel $(uname -r)"
  echo "- Ollama ${ollama:-unknown}, $(date +%Y-%m-%d)"
  echo "- Memory: peaks while the bench runs, the idle system included; RAM without the GTT it also counts"
  echo
}

# VRAM / GTT / RAM in GiB, with a decimal point whatever the locale. GTT
# is system RAM the GPU maps, so it counts in "used" RAM too: RAM here is
# without it, and VRAM + GTT + RAM add up
mem() {
  local vu vt gu gt
  vu=$(<"$gpu_dir/mem_info_vram_used"); vt=$(<"$gpu_dir/mem_info_vram_total")
  gu=$(<"$gpu_dir/mem_info_gtt_used");  gt=$(<"$gpu_dir/mem_info_gtt_total")
  LC_ALL=C awk -v vu="$vu" -v vt="$vt" -v gu="$gu" -v gt="$gt" '
    /MemTotal/ {t=$2} /MemAvailable/ {a=$2}
    END {g=2^30; printf "%.1f|%.1f|%.1f|%.1f|%.1f\n", vu/g, vt/g, gu/g, gt/g, (t-a)/2^20 - gu/g}' /proc/meminfo
}

opt_text=""
for ((i = 1; i < ${#options[@]}; i += 2)); do opt_text+=", ${options[i]}"; done

tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT

for spec in "${models[@]}"; do
  model=${spec%%@*}
  own=(); own_text=""
  if [ "$spec" != "$model" ]; then
    IFS=, read -ra pairs <<< "${spec#*@}"
    for kv in "${pairs[@]}"; do own+=("--option" "$kv"); own_text+=", $kv"; done
  fi
  # Other loaded models would count in VRAM and GTT
  ollama ps | awk 'NR > 1 {print $1}' | xargs -r -n1 ollama stop
  echo ">> $model$opt_text$own_text" >&2
  # vaf bench unloads the model when it is done: memory is sampled every
  # second while it runs, and the table shows the peaks
  : > "$tmp/samples"
  ( while :; do mem >> "$tmp/samples"; sleep 1; done ) &
  sampler=$!
  $VAF_CMD bench "$model" "${options[@]}" "${own[@]}" | tee "$tmp/out" >&2
  kill "$sampler" 2>/dev/null; wait "$sampler" 2>/dev/null || true
  LC_ALL=C awk -F'|' '{for (i = 1; i <= NF; i++) if ($i + 0 > m[i]) m[i] = $i + 0}
    END {printf "%.1f|%.1f|%.1f|%.1f|%.1f\n", m[1], m[2], m[3], m[4], m[5]}' "$tmp/samples" > "$tmp/mem"
  # One line per model: header|load|gen|prefill|vram/gtt|ram|context
  LC_ALL=C awk -v head="$model$opt_text$own_text" -v memline="$(cat "$tmp/mem")" '
    function num(s) { gsub(/,/, "", s); return s + 0 }
    function sep(n,   s, r) {               # 1015 -> 1,015
      s = sprintf("%d", n + 0.5); r = ""
      while (length(s) > 3) { r = "," substr(s, length(s) - 2) r; s = substr(s, 1, length(s) - 3) }
      return s r
    }
    function range(lo, hi, unit) {
      if (lo == "") return "–"
      return (sep(lo) == sep(hi) ? sep(lo) : sep(lo) "–" sep(hi)) " " unit
    }
    function add(kind, v) {
      if (!(kind in lo) || v < lo[kind]) lo[kind] = v
      if (!(kind in hi) || v > hi[kind]) hi[kind] = v
    }
    # Table rows: | model | agent | prompt | load | prefill | generation | ...
    /^\| / && $0 ~ / T\/s/ {
      split($0, f, "|")
      gsub(/^ +| +$/, "", f[4]); gsub(/^ +| +$/, "", f[5])
      if (f[4] == "1") load = f[5]
      if (match(f[7], /@ [0-9.,]+ T\/s/)) add("gen", num(substr(f[7], RSTART + 2, RLENGTH - 6)))
    }
    # Model calls: "(962 T/s, all read)" and "(1,027 new T/s)" are what was really read
    /^- .*prompt [0-9]+:/ {
      s = $0
      while (match(s, /\([0-9.,]+ (new )?T\/s/)) {
        v = substr(s, RSTART + 1, RLENGTH - 1); sub(/ .*/, "", v)
        add("pre", num(v)); s = substr(s, RSTART + RLENGTH)
      }
    }
    /num_ctx [0-9]+/ && ctx == "" { match($0, /num_ctx [0-9]+/); ctx = sprintf("%dK", substr($0, RSTART + 8, RLENGTH - 8) / 1024) }
    END {
      split(memline, m, "|")
      printf "%s|%s|%s|%s|%s / %s GB|%s GB|%s\n", head, (load == "" ? "–" : load),
        range(lo["gen"], hi["gen"], "T/s"), range(lo["pre"], hi["pre"], "T/s"),
        m[1], m[3], m[5], (ctx == "" ? "–" : ctx)
    }' "$tmp/out" >> "$tmp/rows"
done

system_lines
# Rows of the table are the columns gathered above
LC_ALL=C awk -F'|' '
  { for (i = 1; i <= NF; i++) cell[NR, i] = $i; n = NR }
  END {
    split("Metric|Load time (cold start)|Generation speed|Prefill speed (read, not cached)|VRAM / GTT|RAM (without GTT)|Context", name, "|")
    for (r = 1; r <= 7; r++) {
      line = "| " name[r]
      for (c = 1; c <= n; c++) line = line " | " cell[c, r]
      print line " |"
      if (r == 1) { line = "|---"; for (c = 1; c <= n; c++) line = line "|---"; print line "|" }
    }
  }' "$tmp/rows"
