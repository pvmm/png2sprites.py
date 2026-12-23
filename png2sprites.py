#!/usr/bin/env python3
#
# Copyright (C) 2019 by Juan J. Martinez <jjm@usebox.net>
# Copyright (C) 2022 by Pedro de Medeiros <pedro.medeiros@gmail.com>
#
# Permission is hereby granted, free of charge, to any person obtaining a copy
# of this software and associated documentation files (the "Software"), to deal
# in the Software without restriction, including without limitation the rights
# to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
# copies of the Software, and to permit persons to whom the Software is
# furnished to do so, subject to the following conditions:
#
# The above copyright notice and this permission notice shall be included in
# all copies or substantial portions of the Software.
#
# THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
# IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
# FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
# AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
# LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
# OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN
# THE SOFTWARE.
#

import sys
import io
import contextlib
import math

from argparse import ArgumentParser
from itertools import permutations
from PIL import Image

__version__ = "1.0.0"


def build_palette_lookup(palette):
    lookup = {}
    for i, c in enumerate(palette):
        if c is None:
            continue
        k = tuple(c[:3])
        if k not in lookup:
            lookup[k] = i
    return lookup


def fill_unused_palette_slots(new_pal, used_rgbs):
    # Fill unused slots with colors that don't collide with real image colors.
    dummy = (0, 0, 0)
    for i in range(16):
        if new_pal[i] is None:
            # pick a dummy not in used_rgbs and not already used as dummy
            cand = dummy
            if cand in used_rgbs or any(new_pal[j] == cand for j in range(16) if new_pal[j] is not None):
                # find any unused rgb
                found = False
                for r in (0, 1, 2, 3, 4, 5, 255, 254, 128, 64, 32):
                    for g in (0, 1, 2, 3, 4, 5, 255, 254, 128, 64, 32):
                        for b in (0, 1, 2, 3, 4, 5, 255, 254, 128, 64, 32):
                            cand = (r, g, b)
                            if cand not in used_rgbs and not any(new_pal[j] == cand for j in range(16) if new_pal[j] is not None):
                                found = True
                                break
                        if found:
                            break
                    if found:
                        break
            new_pal[i] = cand
    return new_pal



def get_image_data(image):
    if hasattr(image, "get_flattened_data"):
        return list(image.get_flattened_data())
    return list(image.getdata())

DEF_W = 16
DEF_H = 16

TRANS = (255, 0, 255)
debug = lambda *x, **y: None


def to_hex_list_str(src):
    out = ""
    for i in range(0, len(src), 8):
        out += ', '.join(["0x%02x" % b for b in src[i:i + 8]]) + ',\n'
    return out


def to_hex_list_str_asm(src):
    out = ""
    for i in range(0, len(src), 8):
        out += '\tdb ' + ', '.join(["#%02x" % b for b in src[i:i + 8]])
        out += '\n'
    return out


def to_hex_list_str_basic(src):
    return "DATA %s\n" % ', '.join(["&H%02X" % b for b in src])


def decombine_colors(indexes):
    debug(f'decombine_colors({indexes})')
    rest = list(indexes) # 1,4,5
    curr = rest.pop()
    removed = {}
    factors = []
    factor = True

    if curr > 1 and len(rest) > 1:
        for c1, c2 in permutations(rest, 2):
            if c1 | c2 == curr: # 1,4,5
                factor = False
                debug(f'[1] decombine_colors({rest})')
                nremoved, rest, nfactors = decombine_colors(rest)
                if c2 in nfactors:
                    if removed.get(curr, False):
                        debug(f'(0) removed[{curr}].append({c2})')
                        removed[curr].append(c2)
                    else:
                        debug(f'(1) removed[{curr}] = [{c2}]')
                        removed[curr] = [c2]
                elif nremoved.get(c2, False):
                    if removed.get(curr, False):
                        debug(f'(2) removed[{curr}].append({nremoved[c2]})')
                        removed[curr].append(nremoved[c2])
                    else:
                        debug(f'(3) removed[{curr}] = {nremoved[c2]}')
                        removed[curr] = list(nremoved[c2])
                removed.update(nremoved)
                factors.extend(nfactors)

                if len(rest):
                    debug(f'[2] decombine_colors({rest})')
                    nremoved, rest, nfactors = decombine_colors(rest)
                    if c1 in nfactors:
                        if removed.get(curr, False):
                            debug(f'(4) removed[{curr}].append({c1})')
                            removed[curr].append(c1)
                        else:
                            debug(f'(5) removed[{curr}] = [{c1}]')
                            removed[curr] = [c1]
                else:
                    if removed.get(curr, False):
                        debug(f'(6) removed[{curr}].append({c1})')
                        removed[curr].append(c1)
                    else:
                        debug(f'(7) removed[{curr}] = [{c1}]')
                        removed[curr] = [c1]

                debug(f'non-factor: returning removed={removed}, rest={rest}, factors={factors}, curr={curr}')
                return removed, rest, factors

    if factor:
        if len(rest) > 2:
            debug(f'[3] decombine_colors({rest})')
            nremoved, rest, nfactors = decombine_colors(rest)
            removed.update(nremoved)
            factors.append(curr)
            factors.extend(nfactors)
            debug(f'(1) factor: returning removed={removed}, rest={rest}, factors={factors}, curr={curr}')
            return removed, rest, factors
        factors.extend(indexes)
        debug(f'(2) factor: returning removed={removed}, rest={[]}, factors={factors}, curr={curr}')
        return removed, [], factors

    debug(f'finished: returning removed={removed}, rest={rest}, factors={factors}')
    return removed, rest, factors


class Sprite:
    def __init__(self):
        self.colors = set()
        self.components = 0
        self.data = []
        self.pos = None
        for i in range(16):
            self.data.append(dict())

    def add_line(self, line_num, color, cell, pattern, combine=False):
        self.colors.add(color)
        if color not in self.data[line_num]:
            self.data[line_num][color] = [0, 0]
        self.data[line_num][color][cell] = pattern
        if combine:
            self.data[line_num][color][0] = -abs(self.data[line_num][color][0])
        self.components = max(self.components, len(self.data[line_num]))

    def get_component(self, idx):
        data = { 'colors': [], 'patterns': [] }

        for cell in range(2):
            for line_num in range(0, 16):
                color = 0
                try:
                    color = sorted(self.data[line_num].keys())[idx]
                    byte = 0
                    with contextlib.suppress(KeyError):
                        byte = self.data[line_num][color][cell]
                    if not cell: data['colors'].append(color + (64 if byte < 0 else 0))
                    data['patterns'].append(abs(byte))
                except IndexError:
                    if not cell: data['colors'].append(0)
                    data['patterns'].append(0)

        return data

    def size(self):
        return 16 * self.components, 32 * self.components


def build_lookup_table(palette):
    lookup = {y: x for x, y in enumerate(palette)} # palette lookup

    if len(palette) != 16:
        raise OverflowError 
    for (r, g, b) in palette:
        if not(int == type(r) == type(g) == type(b)):
            raise TypeError

    return lookup


def get_component_size(image, palette, is_transparent):
    data = get_image_data(image)
    w, h = image.size
    colors = set()
    for y in range(h):
        for x in range(w):
            px = data[x + y * w]
            if is_transparent(px):
                continue
            colors.add(tuple(px[:3]))
    if not colors:
        return 0
    return math.ceil(math.log2(len(colors) + 0.00001))


def build_sprites(image, palette, is_transparent, max_layers=None):
    w, h = image.size
    data = get_image_data(image)
    lookup = build_palette_lookup(palette)
    sprites = []

    for i in range(w // DEF_W * h // DEF_H):
        sprites.append(Sprite())

    total_bytes = 0
    max_components = 0

    for y in range(0, h, DEF_H):
        for x in range(0, w, DEF_W):
            tile = [data[x + i + ((y + j) * w)]
                    for j in range(DEF_H) for i in range(DEF_W)]
            cols = [px for px in tile if not is_transparent(px)]
            if not cols:
                continue
            # Ignore single-color blocks in sprite sheets
            unique_cols = {tuple(px[:3]) for px in cols}
            if (w > DEF_W or h > DEF_H) and len(unique_cols) <= 1:
                continue

            for j in range(16):
                line = set() # all colors on current line
                for i in range(16):
                    px = tile[i + j * 16]
                    if is_transparent(px):
                        continue
                    idx = lookup.get(tuple(px[:3]), 0)
                    if idx:
                        line.add(idx)

                if not line:
                    continue
                removed, _, line = decombine_colors(list(line))
                if max_layers is not None and len(line) > max_layers:
                    cols_desc = []
                    for ci in sorted(line):
                        rgb = palette[ci] if ci < len(palette) else (0, 0, 0)
                        cols_desc.append(format_color_idx(ci, rgb))
                    suggestion = suggest_alternative(sorted(line), max_layers, image, is_transparent, palette)
                    raise ValueError(
                        "sprite x=%d y=%d line %d uses %d colors ([%s]), exceeds max layers (%d).%s" %
                        (x, y, j, len(line), ", ".join(cols_desc), max_layers, suggestion))

                for cell, i in ((0, 0), (1, 8)):
                    sprite = sprites[(x // DEF_W) + (y // DEF_H) * (w // DEF_W)]
                    sprite.pos = x, y
                    byte = [0] * 16
                    p = 7
                    comb = {}
                    for k in range(8):
                        px = tile[i + j * 16 + k]
                        if is_transparent(px):
                            idx = 0
                        else:
                            idx = lookup.get(tuple(px[:3]), 0)
                        if idx in removed:
                            colors = removed[idx]
                            debug(f'colors={colors}')
                            for c in colors:
                                byte[c] |= 1 << p
                            for c1, c2 in permutations(colors, 2):
                                comb[max(c1, c2)] = True
                        elif idx > 0:
                            byte[idx] |= 1 << p
                        p -= 1

                    for color in line:
                        if byte[color] != 0:
                            sprite.add_line(j, color, cell, byte[color], comb.get(color, False))

            max_components = max(sprite.components, max_components)
            total_bytes += sprite.components * 32
            total_bytes += sprite.components * 16

    return sprites, max_components, total_bytes

def indices_feasible(indices, max_layers=2):
    vals = sorted(set(indices))
    if len(vals) <= max_layers:
        return True
    primes = 0
    for v in vals:
        is_or = False
        for i in range(len(vals)):
            for j in range(i + 1, len(vals)):
                a, b = vals[i], vals[j]
                if a != v and b != v and (a | b) == v:
                    is_or = True
                    break
            if is_or:
                break
        if not is_or:
            primes += 1
            if primes > max_layers:
                return False
    return primes <= max_layers


def line_consistent(sig, assigned, max_layers=2):
    vals = []
    unassigned = 0
    for cid in sig:
        v = assigned[cid]
        if v == 0:
            unassigned += 1
        else:
            vals.append(v)
    if unassigned == 0:
        return indices_feasible(vals, max_layers)

    if max_layers == 2:
        total = len(sig)
        if total <= 2:
            return True
        if total > 3:
            return False
        if unassigned == 3:
            return True
        if unassigned == 2:
            return True
        if len(vals) != 2:
            return True
        a, b = vals
        if a == b:
            return False
        c = a | b
        if c != a and c != b:
            return True
        if (b & a) == b and a != b:
            return True
        if (a & b) == a and a != b:
            return True
        return False
    return True


def solve_assignment(sigs, order, assigned, used, pos, max_layers=2):
    if pos == len(order):
        return True
    cid = order[pos]
    if assigned[cid] != 0:
        return solve_assignment(sigs, order, assigned, used, pos + 1, max_layers)

    for val in [1, 2, 4, 8, 3, 5, 6, 9, 10, 12, 7, 11, 13, 14, 15]:
        if used[val]:
            continue
        assigned[cid] = val
        ok = True
        for sig in sigs:
            if cid not in sig:
                continue
            if not line_consistent(sig, assigned, max_layers):
                ok = False
                break
        if ok:
            used[val] = True
            if solve_assignment(sigs, order, assigned, used, pos + 1, max_layers):
                return True
            used[val] = False
        assigned[cid] = 0
    assigned[cid] = 0
    return False


def collect_line_signatures(image, palette, is_transparent):
    w, h = image.size
    data = get_image_data(image)
    lookup = build_palette_lookup(palette)
    sigs = []
    seen = set()
    for y in range(h):
        for x0 in range(0, w, DEF_W):
            ids = set()
            for x in range(x0, x0 + DEF_W):
                px = data[x + y * w]
                if is_transparent(px):
                    continue
                idx = lookup.get(tuple(px[:3]), 0)
                if idx != 0:
                    ids.add(idx)
            if not ids:
                continue
            key = tuple(sorted(ids))
            if key not in seen:
                seen.add(key)
                sigs.append(list(key))
    return sigs


def format_color_idx(ci, rgb):
    hexrgb = "#%02X%02X%02X" % (rgb[0], rgb[1], rgb[2])
    if sys.stderr.isatty():
        # Show a small color swatch using truecolor background.
        swatch = "\x1b[48;2;%d;%d;%dm  \x1b[0m" % (rgb[0], rgb[1], rgb[2])
        return "%d=%s %s" % (ci, hexrgb, swatch)
    return "%d=%s" % (ci, hexrgb)


def _line_combo_freq(image, is_transparent, palette):
    w, h = image.size
    data = get_image_data(image)
    lookup = build_palette_lookup(palette)
    freq = {}
    for y in range(h):
        for x0 in range(0, w, DEF_W):
            ids = set()
            for x in range(x0, x0 + DEF_W):
                px = data[x + y * w]
                if is_transparent(px):
                    continue
                idx = lookup.get(tuple(px[:3]), 0)
                if idx != 0:
                    ids.add(idx)
            if not ids:
                continue
            key = tuple(sorted(ids))
            freq[key] = freq.get(key, 0) + 1
    return freq


def suggest_alternative(ids, max_layers, image, is_transparent, palette):
    max_colors = (2 ** max_layers) - 1
    if len(ids) != max_colors + 1:
        return ""
    freq = _line_combo_freq(image, is_transparent, palette)
    lines = []
    for rem in sorted(ids):
        combo = tuple(sorted(i for i in ids if i != rem))
        f = freq.get(combo, 0)
        cols_desc = []
        for ci in combo:
            rgb = palette[ci] if ci < len(palette) else (0, 0, 0)
            cols_desc.append(format_color_idx(ci, rgb))
        rem_rgb = palette[rem] if rem < len(palette) else (0, 0, 0)
        rem_desc = format_color_idx(rem, rem_rgb)
        lines.append("* if you remove %s -> [%s]: frequency %d" % (rem_desc, ", ".join(cols_desc), f))
    return "\n" + "\n".join(lines)


def _can_assign_sig(sig, fixed_map, max_layers):
    # Check if there exists any index assignment for this signature alone.
    ids = list(sig)
    fixed_vals = []
    free = []
    for cid in ids:
        v = fixed_map.get(cid, 0)
        if v:
            fixed_vals.append(v)
        else:
            free.append(cid)
    if len(fixed_vals) != len(set(fixed_vals)):
        return False
    used = set(fixed_vals)
    avail = [v for v in range(1, 16) if v not in used]

    def rec(i, vals):
        if i == len(free):
            return indices_feasible(fixed_vals + vals, max_layers)
        for v in avail:
            if v in used:
                continue
            used.add(v)
            vals.append(v)
            if rec(i + 1, vals):
                used.remove(v); vals.pop(); return True
            vals.pop(); used.remove(v)
        return False

    return rec(0, [])


def find_problem_line(image, palette, is_transparent, max_layers, fixed_colors=None, num_colors=None):
    # Return a human-readable description of a line that is impossible for max_layers, or None.
    w, h = image.size
    data = get_image_data(image)
    lookup = build_palette_lookup(palette)
    max_colors = (2 ** max_layers) - 1

    # Build fixed_map by original palette index (cid)
    fixed_map = {}
    if fixed_colors and num_colors is not None:
        for orig_idx in range(1, 1 + num_colors):
            rgb = tuple(palette[orig_idx][:3])
            if rgb in fixed_colors:
                fixed_map[orig_idx] = fixed_colors[rgb]

    hardest = None  # (ncolors, y, x0, ids)
    for y in range(h):
        for x0 in range(0, w, DEF_W):
            ids = set()
            for x in range(x0, x0 + DEF_W):
                px = data[x + y * w]
                if is_transparent(px):
                    continue
                idx = lookup.get(tuple(px[:3]), 0)
                if idx != 0:
                    ids.add(idx)
            if not ids:
                continue
            if hardest is None or len(ids) > hardest[0]:
                hardest = (len(ids), y, x0, list(ids))
            if len(ids) > max_colors:
                cols_desc = []
                for ci in sorted(ids):
                    rgb = palette[ci] if ci < len(palette) else (0, 0, 0)
                    cols_desc.append(format_color_idx(ci, rgb))
                suggestion = suggest_alternative(sorted(ids), max_layers, image, is_transparent, palette)
                return "sprite x=%d y=%d line %d uses %d colors ([%s]), exceeds max layers (%d).%s" % (x0, (y // DEF_H) * DEF_H, y % DEF_H, len(ids), ", ".join(cols_desc), max_layers, suggestion)
            # Also report lines infeasible even alone (e.g. 3 colors but no valid OR triple)
            if not _can_assign_sig(list(ids), fixed_map, max_layers):
                cols_desc = []
                for ci in sorted(ids):
                    rgb = palette[ci] if ci < len(palette) else (0, 0, 0)
                    cols_desc.append(format_color_idx(ci, rgb))
                return "sprite x=%d y=%d line %d uses %d colors ([%s]), no valid OR-color assignment for max layers (%d)" % (x0, (y // DEF_H) * DEF_H, y % DEF_H, len(ids), ", ".join(cols_desc), max_layers)

    # Fallback: no single line proven infeasible; report hardest line as context.
    if hardest is not None:
        ncolors, y, x0, ids = hardest
        cols_desc = []
        for ci in sorted(ids):
            rgb = palette[ci] if ci < len(palette) else (0, 0, 0)
            cols_desc.append(format_color_idx(ci, rgb))
        return "no single-line conflict found; hardest line: sprite x=%d y=%d line %d uses %d colors ([%s]), max layers (%d)" % (x0, (y // DEF_H) * DEF_H, y % DEF_H, ncolors, ", ".join(cols_desc), max_layers)
    return None


def find_best_palette(image, palette, is_transparent, max_layers=2, fixed_colors=None, num_colors=None):
    # Find a permutation of palette[1:] that satisfies OR-color constraints.
    if fixed_colors is None:
        fixed_colors = {}
    if num_colors is None:
        num_colors = len(palette) - 1
    sigs = collect_line_signatures(image, palette, is_transparent)

    for sig in sigs:
        if max_layers == 2 and len(sig) > 3:
            return None

    assigned = [0] * (len(palette))
    used = [False] * 16
    used[0] = True

    # Apply fixed colors (only real image colors, not padding)
    for orig_idx in range(1, 1 + num_colors):
        rgb = tuple(palette[orig_idx][:3])
        if rgb in fixed_colors:
            val = fixed_colors[rgb]
            if val < 1 or val > 15 or used[val]:
                return None
            assigned[orig_idx] = val
            used[val] = True

    weight = [0] * len(palette)
    for sig in sigs:
        w = len(sig) * len(sig)
        for cid in sig:
            weight[cid] += w
    order = list(range(1, 1 + num_colors))
    order.sort(key=lambda cid: (assigned[cid] == 0, weight[cid]), reverse=True)

    # Validate fixed assignments against line constraints
    for sig in sigs:
        if all(assigned[cid] != 0 for cid in sig):
            if not line_consistent(sig, assigned, max_layers):
                return None

    if not solve_assignment(sigs, order, assigned, used, 0, max_layers):
        return None

    new_pal = [None] * 16
    new_pal[0] = palette[0]
    for orig_idx in range(1, 1 + num_colors):
        val = assigned[orig_idx]
        if val == 0:
            for v in range(1, 16):
                if not used[v]:
                    val = v
                    used[v] = True
                    break
        new_pal[val] = palette[orig_idx]
    used_rgbs = set(tuple(palette[orig_idx][:3]) for orig_idx in range(0, 1 + num_colors))
    new_pal = fill_unused_palette_slots(new_pal, used_rgbs)
    return tuple(new_pal)

def main():
    parser = ArgumentParser(description="PNG to MSX2 sprites",
                            epilog="""Copyright (C) 2022 Pedro de Medeiros <pedro.medeiros@.gmail.com>"""
                            )

    parser.add_argument(
        "--version", action="version", version="%(prog)s " + __version__)
    parser.add_argument("-i", "--id", dest="id", default="sprites", type=str,
                        help="variable name (default: sprites)")
    parser.add_argument("-b", "--basic", dest="basic", action="store_true",
                        help="BASIC output (default: C header)")
    parser.add_argument("-a", "--asm", dest="asm", action="store_true",
                        help="ASM output (default: C header)")
    parser.add_argument("-c", "--colors", dest="palette_colors", action="store_true",
                        help="include palette colors in C or ASM output") # TODO
    parser.add_argument("-t", "--transparent", dest="transparent", type=str,
                        help="transparent color in RRGGBB hex (required if image has no alpha=0 pixels)")

    parser.add_argument("-m", "--max", dest="max_layers", type=int, default=4,
                        help="max number of sprite layers (default: 4)")
    parser.add_argument("-f", "--fix", dest="fix", action="append", default=[],
                        help="fix a color to a specific palette index (INDEX:RRGGBB), can be repeated")
    parser.add_argument("-n", "--no-palette", dest="no_palette", action="store_true",
                        help="do not output palette data")
    parser.add_argument("-s", "--scan", dest="scan", action="store_true",
                        help="scan image and show per-line color combinations")

    parser.add_argument("image", help="image to convert")

    args = parser.parse_args()

    if args.basic:
        sys.stdout = io.TextIOWrapper(sys.stdout.buffer, newline='\r\n')

    try:
        image = Image.open(args.image)
    except IOError:
        parser.error("failed to open the image")

    if image.mode not in ("RGB", "RGBA"):
        parser.error("not an RGB/RGBA image (%s detected)" % image.mode)

    trans_rgb = None
    if args.transparent:
        t = args.transparent.lstrip('#')
        if len(t) != 6:
            parser.error("transparent color must be RRGGBB hex")
        try:
            trans_rgb = tuple(int(t[i:i+2], 16) for i in (0, 2, 4))
        except ValueError:
            parser.error("transparent color must be RRGGBB hex")

    fixed_colors = {}  # rgb -> index
    for item in args.fix:
        if ':' not in item:
            parser.error("invalid -f format (expected INDEX:RRGGBB)")
        idx_s, col_s = item.split(':', 1)
        try:
            fix_idx = int(idx_s)
        except ValueError:
            parser.error("invalid fixed index in -f %s" % item)
        col_s = col_s.lstrip('#')
        if len(col_s) != 6:
            parser.error("invalid fixed color in -f %s (expected RRGGBB)" % item)
        try:
            fix_rgb = tuple(int(col_s[i:i+2], 16) for i in (0, 2, 4))
        except ValueError:
            parser.error("invalid fixed color in -f %s" % item)
        if fix_idx < 1 or fix_idx > 15:
            parser.error("fixed color index out of range: %d" % fix_idx)
        if fix_idx in fixed_colors.values():
            parser.error("fixed color index already used: %d" % fix_idx)
        if fix_rgb in fixed_colors:
            parser.error("fixed color specified more than once: %s" % col_s)
        fixed_colors[fix_rgb] = fix_idx

    has_alpha = image.mode == "RGBA"
    alpha0_found = False
    if has_alpha:
        data = get_image_data(image)
        w, h = image.size
        for y in range(h):
            for x in range(w):
                a = data[x + y * w][3]
                if 0 < a < 255:
                    parser.error("image has semi-transparent pixels (alpha between 0 and 255) at x=%d y=%d" % (x, y))
                if a == 0:
                    alpha0_found = True

    if not alpha0_found and trans_rgb is None:
        parser.error("no fully transparent (alpha=0) pixels found and -t was not specified")

    if alpha0_found and trans_rgb is not None and args.transparent:
        # -t is allowed? spec says: "May compound with the alpha=0 colors in the image, so they are all replaced by transparent color"
        # but also said "if image has fully transparent pixels do not use -t" in C++ version. User spec now says it may compound.
        pass

    def is_transparent(px):
        if has_alpha and px[3] == 0:
            return True
        rgb = tuple(px[:3])
        if trans_rgb is not None and rgb == trans_rgb:
            return True
        return False

    # Collect colors from image
    data = get_image_data(image)
    color_set = []
    seen = set()
    for px in data:
        if is_transparent(px):
            continue
        rgb = tuple(px[:3])
        if rgb not in seen:
            seen.add(rgb)
            color_set.append(rgb)

    if len(color_set) > 15:
        parser.error("too many colors (%d), maximum 15 non-transparent colors supported" % len(color_set))

    # Build palette: index 0 is transparent
    trans_color = trans_rgb if trans_rgb is not None else (0, 0, 0)
    if alpha0_found and trans_rgb is None:
        trans_color = (0, 0, 0)
        if trans_color in seen:
            for cand in [(255, 0, 255), (1, 1, 1), (255, 255, 255), (128, 0, 128)]:
                if cand not in seen:
                    trans_color = cand
                    break

    palette = [trans_color] + list(color_set)
    while len(palette) < 16:
        palette.append((0, 0, 0))
    palette = tuple(palette)
    lookup = build_palette_lookup(palette)

    w, h = image.size

    if w % DEF_W or h % DEF_H:
        parser.error("%s size is not multiple of sprite size (%s, %s)" %
                     (args.image, DEF_W, DEF_H))

    print("max number of layers: %d" % args.max_layers, file=sys.stderr)
    print("%s: the image dimensions is %dx%d" % (args.image, w, h), file=sys.stderr)
    if alpha0_found:
        print("Using alpha-transparent pixels as transparent color" , file=sys.stderr)
    elif trans_rgb is not None:
        print("RGB transparent: (%d, %d, %d)" % trans_color, file=sys.stderr)

    print("Palette size: %d" % len(color_set), file=sys.stderr)
    for c in color_set:
        print("  RGB value: #%02X%02X%02X" % c, file=sys.stderr)

    min_size = get_component_size(image, palette, is_transparent)
    debug(f'min_size = {min_size}')

    if args.scan:
        print("Searching assignment for %d colors..." % len(color_set), file=sys.stderr)
        solved = find_best_palette(image, palette, is_transparent, args.max_layers, fixed_colors, len(color_set))
        if solved is not None:
            print("Found assignment:", file=sys.stderr)
            for i, rgb in enumerate(color_set, start=1):
                idx = None
                for v in range(1, 16):
                    if solved[v] == rgb:
                        idx = v
                        break
                if idx is not None:
                    print("  RGB: #%02X%02X%02X -> index: %d" % (rgb[0], rgb[1], rgb[2], idx), file=sys.stderr)
        idx_by_rgb = {}
        if solved is not None:
            for i, rgb in enumerate(solved):
                if i == 0:
                    continue
                idx_by_rgb.setdefault(tuple(rgb[:3]), i)
        else:
            for i, rgb in enumerate(palette):
                if i == 0:
                    continue
                idx_by_rgb.setdefault(tuple(rgb[:3]), i)

        combo_freq = {}
        combo_coords = {}
        total_lines = 0
        w, h = image.size
        data = get_image_data(image)
        for y in range(h):
            for x0 in range(0, w, DEF_W):
                uniq = []
                seenrgb = set()
                for x in range(x0, x0 + DEF_W):
                    px = data[x + y * w]
                    if is_transparent(px):
                        continue
                    rgb = tuple(px[:3])
                    if rgb not in seenrgb:
                        seenrgb.add(rgb)
                        uniq.append(rgb)
                if not uniq:
                    continue
                items = []
                for rgb in sorted(uniq):
                    idx = idx_by_rgb.get(rgb, 0)
                    items.append((idx, rgb))
                items.sort(key=lambda t: t[0])
                key = tuple(items)
                combo_freq[key] = combo_freq.get(key, 0) + 1
                combo_coords.setdefault(key, []).append((x0, y))
                total_lines += 1

        combos = sorted(combo_freq.items(), key=lambda kv: (kv[1], [i[0] for i in kv[0]]))
        print("scan lines: %d" % total_lines)
        print("unique combinations: %d\n" % len(combos))
        for key, count in combos:
            parts = []
            indices = []
            for idx, rgb in key:
                parts.append(format_color_idx(idx, rgb))
                if idx != 0:
                    indices.append(idx)
            feasible = indices_feasible(indices, args.max_layers)
            status = " OK" if feasible else " NOK"
            print("frequency=%d, colors=%d, %s [%s]" % (count, len(key), status, ", ".join(parts)))
            if not feasible:
                for x0, y in combo_coords.get(key, [])[:3]:
                    print("  at sprite x=%d y=%d line %d" % (x0, (y // DEF_H) * DEF_H, y % DEF_H))
                if count > 3:
                    print("  ...")
        return

    min_components = 15
    best_sprites = None
    best_pal = None
    num = 0

    print("Searching assignment for %d colors..." % len(color_set), file=sys.stderr)
    solved = find_best_palette(image, palette, is_transparent, args.max_layers, fixed_colors, len(color_set))
    if solved is not None:
        print("Found assignment:", file=sys.stderr)
        for i, rgb in enumerate(color_set, start=1):
            idx = None
            for v in range(1, 16):
                if solved[v] == rgb:
                    idx = v
                    break
            if idx is not None:
                print("  (%d, %d, %d) -> %d" % (rgb[0], rgb[1], rgb[2], idx), file=sys.stderr)
    if solved is None:
        problem = find_problem_line(image, palette, is_transparent, args.max_layers, fixed_colors, len(color_set))
        scan = "Try adding '--scan' for a more detailed report."
        if problem:
            parser.error("could not find a valid color assignment for max_layers=%d:\n%s\n%s" % (args.max_layers, problem, scan))
        parser.error("could not find a valid color assignment for max_layers=%d\n%s" % (args.max_layers, scan))
    scope = (tuple(solved[1:]),)

    for tmp in scope:
        pal = (palette[0],) + tmp
        try:
            sprites, components, total_bytes = build_sprites(image, pal, is_transparent, args.max_layers)
        except ValueError as e:
            parser.error(str(e))
        if components < min_components:
            min_components = components
            debug(f'\nmin_components is now {min_components}')
            best_sprites, best_pal = sprites, pal
        if components == min_size:
            break

    if min_components > args.max_layers:
        parser.error("sprite requires %d layers but max is %d" % (min_components, args.max_layers))

    debug(f'components = {min_components}')
    out = []
    pos = []

    for sprite in best_sprites:
        for count in range(sprite.components):
            out.append(sprite.get_component(count))
            pos.append(sprite.pos)

    debug(f'total_bytes = {total_bytes}')
    debug(f'pal = {best_pal}')
    used_palette_indices = {0}
    for comp in out:
        for c in comp['colors']:
            used_palette_indices.add(c & 63)

    if args.basic:
        line_num = 100; print('%d VDP(9)=VDP(9) OR &H20: COLOR 15,0,0' % line_num) # set same background color of the original image
        line_num += 10; print('%d SCREEN 5,2' % line_num)
        if not args.no_palette:
            line_num += 10; print('%d REM PALETTE' % line_num)
            for index, color in enumerate(best_pal):
                if index not in used_palette_indices:
                    continue
                msx_color = round(color[0] / 255 * 7), round(color[1] / 255 * 7), round(color[2] / 255 * 7)
                line_num += 10; print('%d COLOR=%s: REM RGB=%s' % (line_num, (index,) + msx_color, color))
        for i in range(len(out)):
            line_num += 10; print('%d REM READ %s_COLORS(%d)' % (line_num, args.id.upper(), i))
            line_num += 10; print('%d A$="":FOR I = 1 TO 16:READ A%%:A$=A$+CHR$(A%%):NEXT:COLOR SPRITE$(%d)=A$' % (line_num, i))
            line_num += 10; print('%d REM READ %s_PATTERN(%d)' % (line_num, args.id.upper(), i))
            line_num += 10; print('%d A$="":FOR I = 1 TO 32:READ A%%:A$=A$+CHR$(A%%):NEXT:SPRITE$(%d)=A$' % (line_num, i))
        line_num += 10; print('%d REM PUT %s SPRITE ON SCREEN' % (line_num, args.id.upper()))
        for i in range(len(out)):
            screen_pos = 100 + pos[i][0], 100 + pos[i][1]
            line_num += 10; print('%d PUT SPRITE %d,%s,,%d' % (line_num, i, screen_pos, i))
        line_num += 10; print('%d IF INKEY$ = "" GOTO %d' % (line_num, line_num))
        line_num += 10; print('%d END' % line_num)
        line_num  = 10**(math.ceil(math.log10(line_num)+0.00001))
        print("%d REM %s_TOTAL = %d" % (line_num, args.id.upper(), total_bytes))
        for i in range(len(out)):
            line_num += 10; print("%d REM %s_COLORS(%d)" % (line_num, args.id.upper(), i))
            line_num += 10; print("%d %s" % (line_num, to_hex_list_str_basic(out[i]['colors'])), end='')
            line_num += 10; print("%d REM %s_PATTERN(%d)" % (line_num, args.id.upper(), i))
            line_num += 10; print("%d %s" % (line_num, to_hex_list_str_basic(out[i]['patterns'])), end='')
        print()

    elif args.asm:
        print("%s_TOTAL = %d\n" % (args.id.upper(), total_bytes))
        print("%s:\n" % args.id)

        if not args.no_palette:
            print("%s_palette:" % args.id)
            for index in range(16):
                if index not in used_palette_indices:
                    continue
                r, g, b = best_pal[index]
                print("\tdb #%02X, #%02X, #%02X ; %d" % (r, g, b, index))
            print()

        for i in range(len(out)):
            print("%s_color%d:" % (args.id, i))
            print(to_hex_list_str_asm(out[i]['colors']))
            print("%s_pattern%d:" % (args.id, i))
            print(to_hex_list_str_asm(out[i]['patterns']))
    else:
        print("#ifndef _%s_H" % args.id.upper())
        print("#define _%s_H\n" % args.id.upper())
        print("#define %s_TOTAL %d\n" % (args.id.upper(), total_bytes))

        color_out = ""; pattern_out = ""
        for count in range(len(out)):
            color_out   += '{\n' + to_hex_list_str(out[count]['colors']) + '},\n'
            pattern_out += '{\n' + to_hex_list_str(out[count]['patterns']) + '}'

        print("#ifdef LOCAL\n")
        if not args.no_palette:
            print("const unsigned char %s_palette[16][3] = {" % args.id)
            for index in range(16):
                if index in used_palette_indices:
                    r, g, b = best_pal[index]
                else:
                    r, g, b = (0, 0, 0)
                print("    {%d, %d, %d}%s" % (r, g, b, "," if index < 15 else ""))
            print("};\n")
        print("const unsigned char %s_colors[%d][%d] = {\n%s\n};\n" % (
            args.id, len(out), len(out[0]['colors']), color_out))

        print("const unsigned char %s_patterns[%d][%d] = {\n%s\n};\n" % (
            args.id, len(out), len(out[0]['patterns']), pattern_out))

        print("#else\n")
        if not args.no_palette:
            print("extern const unsigned char %s_palette[16][3];" % args.id)
        print("extern const unsigned char %s_colors[%d][%d];" %
              (args.id, len(out), len(out[0]['colors'])))

        print("extern const unsigned char %s_patterns[%d][%d];" %
              (args.id, len(out), len(out[0]['patterns'])))
        print("\n#endif // LOCAL")
        print("#endif // _%s_H\n" % args.id.upper())


if __name__ == "__main__":
    main()
