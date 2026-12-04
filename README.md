# print-mockup-measurement

Measure where a print area actually lands in a vendor's mockup render, and
refuse when the render cannot say.

## The problem

A print-on-demand vendor takes your print file and scales it into its own
mockup placeholder. Where it lands is the vendor's number, not yours: product
tables and mockup scenes disagree, and the same product can differ per view. A
checker that reads the same print-area table the art pipeline used cannot catch
a wrong table — a wrong number moves the artwork and the outline together, so
the check still passes.

So the rectangle has to be measured from the render's own pixels, independently
of any table. And when the render cannot support a rectangle — a print wrapping
a curved surface, a region clipped by the frame, a shaded surface, a size that
disagrees with the vendor's own content size — the honest answer is
"unmeasurable", not the nearest rectangle.

## What it does

Render a calibration file: one solid colour filling the whole print area. The
vendor's mockup scales it into its own placeholder, so the coloured region in
the render is the vendor's print area, in pixels, with no millimetres involved.

`mockup-measure measure` reads the render as data and reports the region's box,
the frame, and the measurements that say whether the box can be trusted: how
much of its own box the region keeps, local flatness, whether it touches the
frame edge, whether the colour is split across fragments. It records a state
(`MEASURED`, `AMBIGUOUS`, `NO_REGION`) with the reason a box was refused, and
writes a row keyed by product and view, attributed to the render, the tool
version and the thresholds used.

Exit codes are part of the contract: `0` measured, `3` ambiguous, `4` no
region, `2` usage error. A refusal cannot be mistaken for a measurement in a
script.

## How it works

1. The calibration colour is masked in CIE-LAB space, so a shaded but
   uncoloured surface sits far away while a compressed or anti-aliased print
   edge stays close. A malformed colour is refused by name, never mis-read.
2. The largest connected region of that colour is taken as the print area.
3. The box is measured and then gated: it must keep enough of its own box to be
   a rectangle, must not be clipped by the frame, must be a flat printed solid,
   and must not be one fragment of a split print. Any gate that fails makes the
   row `AMBIGUOUS` with the failing gate named.
4. For print areas that are not rectangles, `--shape` fits the declared
   printable face instead: the largest region plus only the fragments whose
   union still keeps the declared shape's fill and aspect bands, checked against
   the vendor's own content size (`--content-mm`).
5. `verify` is the falsification: a claimed size must contain the printed region
   and keep the shape's fill, so a claim shrunk or grown fails in either
   direction. It works on a render or on a recorded row without re-reading
   pixels.

## The hard parts

### The vendor rectangle comes from the render, not from a table

Nothing here re-measures millimetres and nothing reads a print-area table. The
render is the instrument: the vendor drew the rectangle, so the rectangle is in
its pixels. The vendor's content size is used only as a cross-check on the
face's aspect, and the row records where every number came from.

### Ambiguity is refused, not rounded up

On a curved surface the bounding box overstates the print. On a clipped render
it understates it. On a shaded surface the colour mask is not a printed solid.
The measure records `AMBIGUOUS` with the failing gate, and the table records the
row as unusable. It never falls back to the caller's own print-area table, and a
failed re-measurement never destroys a rectangle that was measured earlier: the
attempt is kept on the row as `last_attempt`.

### Shape-aware measurement

The box rule cannot tell "not a rectangle" from "not a print area". The shape
measure asks the same honesty question against the shape the product actually
prints on:

- **Rounded rectangle with a cut-out** (a phone case): the face is measured on
  its own minimum-area rect, the corner rounding is derived from the missing
  corner area, and the cut-out's box is measured rather than assumed.
- **Disc**: a disc inscribed in its own box keeps pi/4 = 0.7854; the band is
  +/- 0.02 around it.
- **Heart**: the fill and aspect references are derived from the heart curve
  itself (fill 0.611, aspect 1.106), not typed in, and the band stays below a
  disc.
- **Split prints**: a print crossed by a drawstring leaves fragments. The face is
  the union of the substantial fragments, admitted only while the union still
  fits the declared shape's bands.
- **A second object in the same colour**: a side view or a hanging string is
  excluded by the shape fit, not by the colour mask, because pulling it into the
  union pushes the face out of its fill/aspect band.

The bands do not overlap (heart < 0.76 < disc < 0.805 < rectangle), so a region
of another shape is refused rather than relabelled.

### Falsification

A measure that can only say yes is not a check. `verify` fails a claim that is
smaller than the printed region (printed pixels fall outside it) and a claim
that is larger (the fill drops below the shape's floor). On a recorded row it
reports the shortfall in millimetres per side, using the vendor content size as
the scale.

## What was deliberately left out

The original tool this is distilled from served one catalogue, so these pieces
were cut:

- a product-name pattern map that guessed the shape from an id; here the shape is
  declared explicitly with `--shape`, which is honest and easy to test;
- batch manifests and re-adjudication of old rows; one render per invocation;
- ingestion of the vendor's CSV metadata; `--content-mm` takes the vendor's own
  content size directly;
- vendor-specific render ids and dates as required fields; they are optional
  attribution on a row;
- everything store-specific: no product handles, no bucket ids, no order data.

The measurement rules themselves — the colour mask, the gates, the shape bands,
the fragment union, the falsification — are unchanged in substance.

## Install

Requires Python 3.10+ and a C-free wheel for OpenCV.

```sh
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
```

For a plain install without the test dependencies: `.venv/bin/pip install .`

## Run

Draw the synthetic calibration renders (no artwork, no vendor images; every
render is drawn from a known box):

```sh
mockup-measure fixtures --out .renders
```

Measure a solid rectangle:

```sh
mockup-measure measure --render .renders/rect.png --name tee --view front \
    --table measurements.json
```

```
tee::front  MEASURED  rect [200, 250, 700, 650]  solidity 1.0  flat_sigma 2.1  shape None  size_mm None
table measurements.json: 1 usable rows, 0 unmeasurable rows (a refusal is not a fallback)
```

Measure a phone case's printable face (rounded rectangle with a camera cut-out)
against the vendor's own content size:

```sh
mockup-measure measure --render .renders/rounded_rect.png --name case --view front \
    --shape rounded_rect --content-mm 80x100 --table measurements.json
```

```
case::front  MEASURED  rect [300, 250, 700, 750]  solidity 0.9782  flat_sigma 2.4  shape rounded_rect  size_mm [80.0, 100.0]
```

A split print is refused by the box rule and measured by the shape rule:

```sh
mockup-measure measure --render .renders/split.png --name hoodie --view front --dry-run
# hoodie::front  AMBIGUOUS  rect [200, 250, 440, 650] ... the calibration colour is split ...
mockup-measure measure --render .renders/split.png --name hoodie --view front \
    --shape rect --content-mm 100x80 --dry-run
# hoodie::front  MEASURED  rect [200, 250, 700, 650] ...
```

Refusals:

```
tee::front  AMBIGUOUS  rect [200, 250, 700, 650]  solidity 1.0  flat_sigma 15.1 ... inside-region local sigma 15.1 is above 12.0 ...
tee::front  NO_REGION  rect None ... no calibration-colour region in the render
```

Falsify a claimed size (it fails, because the claim is smaller than the face):

```sh
mockup-measure verify --render .renders/rounded_rect.png --shape rounded_rect \
    --content-mm 80x100 --claim-mm 60x75
```

```
verify 60x75 mm -> FAIL 85672px of the printed region fall outside the claim (coverage 0.562); ...
```

The same check on the recorded row passes for the measured size:

```sh
mockup-measure verify --row case::front --table measurements.json \
    --content-mm 80x100 --claim-mm 80x100
```

```
verify 80x100 mm -> PASS
```

## Configuration

Thresholds come from defaults, then the environment, then command-line flags.
Every value is documented in `.env.example`; none of them is a secret.

| Variable | Meaning | Default |
| --- | --- | --- |
| `PM_COLOUR_TOL` | CIE-LAB distance that still counts as print | `22.0` |
| `PM_CALIBRATION_COLOUR` | the calibration colour | `#ff0000` |
| `PM_MIN_AREA_PX` | smallest region that can be a print area | `4000` |
| `PM_SOLIDITY_MIN` | smallest share of its own box a rectangle may keep | `0.90` |
| `PM_FLAT_SIGMA_MAX` | largest local sigma a flat printed solid may have | `12.0` |
| `PM_EDGE_MARGIN_PX` | distance from the frame edge that counts as clipped | `6` |
| `PM_FLAT_WINDOW_PX` | window used to measure local flatness | `9` |
| `PM_TABLE_PATH` | where the measurement table is written | `./mockup-print-measurements.json` |

## Tests

```sh
.venv/bin/python -m pytest
```

On a clean clone of this repository (Python 3.14.4, OpenCV 5.1.0.95, numpy 2.5.5):

```
54 passed in 5.64s
```

The suite draws eleven synthetic renders and asserts the behaviour, not just the
happy path:

- a solid rectangle is measured at exactly the box that was drawn;
- a split print, a frame-clipped region, a banded surface, a size that
  disagrees with the vendor content size, and a region below the area floor are
  refused with the failing gate named;
- a rounded rectangle with a cut-out comes back with the drawn corner radius and
  the cut-out's own box;
- a disc and a heart are measured against their derived bands, and a disc
  offered as a heart is refused;
- a second object in the same colour is excluded from the face;
- a claim fails when shrunk and when grown, on a render and on a recorded row;
- a failed re-measurement keeps the earlier rectangle and records the attempt.

## Layout

```
src/printmockup/colour.py    calibration colour -> mask, refusal of bad colours
src/printmockup/regions.py   regions, box rule, gates, exit codes
src/printmockup/shapes.py    shape models and the derived heart geometry
src/printmockup/measure.py   shape-aware fit and the falsification
src/printmockup/table.py     attributed rows, read-modify-write
src/printmockup/fixtures.py  synthetic calibration renders
src/printmockup/cli.py       the command line
tests/                       the behaviour above
```

## License

MIT. See [LICENSE](LICENSE).
