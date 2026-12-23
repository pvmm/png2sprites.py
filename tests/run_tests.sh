#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
BIN="${BIN:-python3 $ROOT/png2sprites.py}"

run_ok() {
  local name="$1"; shift
  if "$@" > /tmp/png2sprites_py_test.out 2> /tmp/png2sprites_py_test.err; then
    echo "ok - $name"
    PASS=$((PASS+1))
  else
    echo "FAIL - $name" >&2
    cat /tmp/png2sprites_py_test.err >&2 || true
    FAIL=$((FAIL+1))
  fi
}

run_fail() {
  local name="$1"; shift
  if "$@" > /tmp/png2sprites_py_test.out 2> /tmp/png2sprites_py_test.err; then
    echo "FAIL (expected error) - $name" >&2
    FAIL=$((FAIL+1))
  else
    echo "ok - $name"
    PASS=$((PASS+1))
  fi
}

assert_contains() {
  local name="$1" needle="$2"
  if grep -Fq "$needle" /tmp/png2sprites_py_test.out; then
    echo "ok - $name"
    PASS=$((PASS+1))
  else
    echo "FAIL - $name (missing: $needle)" >&2
    head -20 /tmp/png2sprites_py_test.out >&2 || true
    FAIL=$((FAIL+1))
  fi
}

assert_contains_err() {
  local name="$1" needle="$2"
  if grep -Fq "$needle" /tmp/png2sprites_py_test.err; then
    echo "ok - $name"
    PASS=$((PASS+1))
  else
    echo "FAIL - $name (missing: $needle)" >&2
    head -20 /tmp/png2sprites_py_test.err >&2 || true
    FAIL=$((FAIL+1))
  fi
}

PASS=0
FAIL=0

# C header output (default)
run_ok "c output wit" $BIN -i wit -t FF00FF "$ROOT/samples/wit.png"
assert_contains "c has header guard" "#ifndef _WIT_H"
assert_contains "c has colors" "wit_colors"
assert_contains "c has patterns" "wit_patterns"

# BASIC output
run_ok "basic output wit" $BIN -i WIT -b -t FF00FF "$ROOT/samples/wit.png"
assert_contains "basic has SCREEN" "SCREEN 5,2"
assert_contains "basic has DATA" "DATA &H"

# ASM output
run_ok "asm output wit" $BIN -i wit -a -t FF00FF "$ROOT/samples/wit.png"
assert_contains "asm has colors" "wit_color0:"
assert_contains "asm has db" "db #"

# missing transparent
run_fail "missing transparent errors" $BIN -i wit "$ROOT/samples/wit.png"

# fixed color
run_ok "fixed color" $BIN -i wit -b -t FF00FF -f 1:000000 "$ROOT/samples/wit.png"
assert_contains "fixed color index 1" "COLOR=(1, 0, 0, 0): REM RGB=(0, 0, 0)"

# duplicate fixed index
run_fail "duplicate fixed index errors" $BIN -i wit -b -t FF00FF -f 1:000000 -f 1:FF6D6D "$ROOT/samples/wit.png"

# max layers error (impossible with 1)
run_fail "max layers too small errors" $BIN -i wit -b -t FF00FF -m 1 "$ROOT/samples/wit.png"

# snake works
run_ok "snake basic output" $BIN -i snake -b -t FF00FF "$ROOT/samples/snake.png"

# santa.png (alpha + optimize, regression)
run_ok "santa optimize 2 layers" $BIN "$ROOT/samples/santa.png" -m 2 -b

# scan mode
run_ok "scan mode" $BIN -s -t FF00FF "$ROOT/samples/snake.png"
assert_contains "scan has combinations" "unique combinations:"
assert_contains "scan has count" "frequency="

# scan reports coords for rare NOK combos
python3 - <<'PY2'
from PIL import Image
img = Image.new('RGB',(16,16),(255,0,255))
cols = [(255,0,0),(0,255,0),(0,0,255),(255,255,0)]
for i,c in enumerate(cols):
    for x in range(i*4,(i+1)*4):
        img.putpixel((x,0),c)
img.save('/tmp/png2sprites_scan_nok.png')
PY2
run_ok "scan shows nok coords" $BIN -s -t FF00FF -m 2 /tmp/png2sprites_scan_nok.png
assert_contains "scan shows nok" "NOK"
assert_contains "scan shows coord" "at sprite x=0 y=0 line 0"

# max layers suggestion (one over)
python3 - <<'PY2'
from PIL import Image
# 16x16: line 0 has 4 different colors -> impossible for 2 layers (one over)
img = Image.new('RGB',(16,16),(255,0,255))
cols = [(255,0,0),(0,255,0),(0,0,255),(255,255,0)]
for i,c in enumerate(cols):
    for x in range(i*4,(i+1)*4):
        img.putpixel((x,0),c)
img.save('/tmp/png2sprites_4colors.png')
PY2
run_fail "one-over max layers suggests alternative" $BIN -t FF00FF -m 2 -b /tmp/png2sprites_4colors.png
assert_contains_err "suggestion present" "if you remove "
REMOVE_COUNT=$(grep -c "if you remove " /tmp/png2sprites_py_test.err || true)
if [ "$REMOVE_COUNT" -eq 4 ]; then
  echo "ok - suggestion lists all removals"
  PASS=$((PASS+1))
else
  echo "FAIL - suggestion lists all removals (got $REMOVE_COUNT)" >&2
  FAIL=$((FAIL+1))
fi

# alpha transparency test (generated)
python3 - <<'PY'
from PIL import Image
img = Image.new('RGBA',(16,16),(0,0,0,0))
for y in range(4,12):
    for x in range(4,12):
        img.putpixel((x,y),(255,0,0,255))
img.save('/tmp/png2sprites_alpha.png')
PY
run_ok "alpha image without -t" $BIN -i red -b /tmp/png2sprites_alpha.png
assert_contains "alpha output has data" "DATA &H"

# semi-transparent rejected
python3 - <<'PY'
from PIL import Image
img = Image.new('RGBA',(16,16),(0,0,0,0))
img.putpixel((0,0),(255,0,0,128))
img.save('/tmp/png2sprites_semialpha.png')
PY
run_fail "semi-transparent rejected" $BIN -i red -b /tmp/png2sprites_semialpha.png

# -t compounds with alpha0
python3 - <<'PY'
from PIL import Image
img = Image.new('RGBA',(16,16),(0,0,0,0))
for y in range(16):
    img.putpixel((0,y),(0,255,0,255)) # green, should become transparent via -t
for y in range(4,12):
    for x in range(4,12):
        img.putpixel((x,y),(255,0,0,255))
img.save('/tmp/png2sprites_compound.png')
PY
run_ok "alpha0 and -t compound" $BIN -i red -b -t 00FF00 /tmp/png2sprites_compound.png

echo ""
echo "passed: $PASS failed: $FAIL"
[ "$FAIL" -eq 0 ]
