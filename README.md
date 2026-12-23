![Original/sprites in OpenMSX](/docs/sprites.png "Original/sprites in OpenMSX")

png2sprites.py
==============

Converts png image into MSX2 sprites. Resulting sprites will always align perfectly over previous layer. Sample images are from the wiki https://www.msx.org/wiki/The_OR_Color. **png2sprites.py** is a heavily modified version of `png2sprites.py` script tool from reidrac's https://gitlab.com/reidrac/ubox-msx-lib set of tools and libraries.


Files
-----

* `README.md`: this file
* `png2sprites.py`: conversion script that reads PNG files in RGB and converts them into MSX2 compatible VRAM sprite data.
* `samples/wit.png`: sample image of Wit from Treasure of Uşas.
* `samples/WIT.BAS`: simple BASIC code that displays Wit sprite in SCREEN 5.
* `samples/snake.png`: sample image of Snake from Metal Gear 1.
* `samples/SNAKE.BAS`: simple BASIC code that displays Snake sprite in SCREEN 5.
* `samples/palette.png`: sample image using all colours.
* `samples/PALETTE.BAS`: simple BASIC code the displays the sprite generated from palette.png.
* `samples/santa.png`: sample image with transparent pixels.


How to use it
-------------

`png2sprites.py` reads colors directly from the image (no palette file).

Transparent color rules:
- If the image has fully transparent pixels (`alpha == 0`), they are treated as transparent (MSX index 0).
- `-t RRGGBB` / `--transparent RRGGBB` can be used to specify a transparent color (also treated as index 0). It may be used together with alpha=0 pixels; both are treated as transparent.
- Pixels with semi-transparent alpha (`0 < alpha < 255`) cause an error.
- If no alpha=0 pixels are found and `-t` is not specified, the tool raises an error.

Help message:

```
usage: png2sprites.py [-h] [--version] [-i ID] [-b] [-a] [-c] [-t RRGGBB] [-m MAX] [-f INDEX:RRGGBB] [-n] [-s] image

PNG to MSX2 sprites

positional arguments:
  image                 image to convert

options:
  -h, --help            show this help message and exit
  --version             show program's version number and exit
  -i ID, --id ID        variable name (default: sprites)
  -b, --basic           BASIC output (default: C header)
  -a, --asm             ASM output (default: C header)
  -c, --colors          include palette colors in C or ASM output
  -t RRGGBB, --transparent RRGGBB
                        transparent color in RRGGBB hex (required if image has no alpha=0 pixels)
  -m MAX, --max MAX     max number of sprite layers (default: 4)
  -f INDEX:RRGGBB, --fix INDEX:RRGGBB
                        fix a color to a specific palette index (can be repeated)
  -n, --no-palette      do not output palette data
  -s, --scan            scan image and show per-line color combinations
```

The tool always attempts to find a palette index assignment that satisfies MSX2 OR-color constraints using a constraint backtracking solver. If the layer limit (`--max`) cannot be met, the tool raises an error.

Use `-n/--no-palette` to omit palette data from BASIC, C, and ASM output.
Use `-s/--scan` to print a summary of unique per-line color combinations (with frequency, palette indexes, and hex colors) instead of generating sprite data.

For best palette/layer results across a whole game, place sprites that share a palette in a single image and convert it together. This lets the optimizer choose an index assignment that works for all of them.

Examples:

```
./png2sprites.py -i wit -b -t FF00FF samples/wit.png > samples/WIT.BAS
./png2sprites.py -i snake -b -t FF00FF samples/snake.png > samples/SNAKE.BAS
```

TODO
----

* [x] Make palette/index assignment search faster (constraint solver)
* [x] BASIC output (`-b`) with palette and sprite DATA
* [x] Alpha transparency detection (use alpha=0 as transparent when `-t` is not used; reject semi-transparent pixels)
* [x] ASM/C output formats (`-a`, C is default)
* [ ] Process spritesheets like https://twitter.com/yazioh/status/1736246375455821848/photo/1
