"""Synthetic-figure tests for aor_figure.py (no network).

Run: uv run -q --no-project --with numpy,pillow,pyproj,scipy,scikit-image \
       python -m unittest discover -s skills/la-class-vi/tests
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest

try:
    import numpy  # noqa: F401
    from PIL import Image, ImageDraw
    import pyproj  # noqa: F401
    import scipy  # noqa: F401
    import skimage  # noqa: F401
    HAVE_DEPS = True
except ImportError:
    HAVE_DEPS = False

SCRIPT = os.path.join(os.path.dirname(__file__), "..", "aor_figure.py")
GREEN, MAGENTA = (100, 210, 50), (225, 20, 170)


def run(*args):
    return subprocess.run([sys.executable, "-I", SCRIPT, *args], capture_output=True, text=True)


@unittest.skipUnless(HAVE_DEPS, "needs numpy, pillow, pyproj, scipy, scikit-image")
class DigitizeTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = self.tmp.name
        self.img = os.path.join(d, "fig.png")
        # 100 px = 1 mi. A 2 x 2 mi square outline centred on the anchor at (300, 300); its top edge
        # alternates green and magenta, as when two outlines share an edge.
        im = Image.new("RGB", (600, 600), (250, 245, 210))
        dr = ImageDraw.Draw(im)
        dr.line([(200, 400), (400, 400), (400, 200)], fill=GREEN, width=4)
        dr.line([(200, 200), (200, 400)], fill=GREEN, width=4)
        for x in range(200, 400, 20):
            dr.line([(x, 200), (x + 10, 200)], fill=GREEN, width=4)
            dr.line([(x + 10, 200), (x + 20, 200)], fill=MAGENTA, width=4)
        dr.rectangle((520, 20, 560, 40), fill=GREEN)  # legend swatch outside the map frame
        im.save(self.img)
        self.out = os.path.join(d, "aor.geojson")
        self.base = ["digitize", self.img, "--anchor", "300", "300", "30.0", "-91.0",
                     "--scale", "100", "500", "4", "--crop", "0,0,500,600", "--out", self.out]

    def tearDown(self):
        self.tmp.cleanup()

    def test_one_colour_with_gaps_does_not_close_with_close_zero(self):
        r = run(*self.base, "--color", "100,210,50", "--close", "0")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("did not close", r.stderr)

    def test_two_colours_trace_the_square(self):
        r = run(*self.base, "--color", "100,210,50", "--color", "225,20,170", "--tol", "40")
        self.assertEqual(r.returncode, 0, r.stderr)
        with open(self.out) as f:
            props = json.load(f)["features"][0]["properties"]
        # 2 x 2 mi = 2,560 ac, plus half a 4 px line on each side (about 2 percent).
        self.assertAlmostEqual(props["acres"], 2560, delta=110)

    def test_feet_crs_gives_same_area_and_distance(self):
        # Louisiana South State Plane, US survey feet: the scale bar must be converted to feet.
        base = [x for x in self.base]
        base += ["--crs", "3452", "--color", "100,210,50", "--color", "225,20,170", "--tol", "40"]
        r = run(*base)
        self.assertEqual(r.returncode, 0, r.stderr)
        with open(self.out) as f:
            props = json.load(f)["features"][0]["properties"]
        self.assertAlmostEqual(props["acres"], 2560, delta=110)
        pts = os.path.join(self.tmp.name, "pts.csv")
        with open(pts, "w") as f:
            f.write("label,lat,lon\neast,30.0,%.6f\n" % (-91.0 + 3 * 1609.347 / (111320 * 0.8660254)))
        r = run("points", self.out, pts)
        row = [l.split("\t") for l in r.stdout.splitlines() if l.startswith("east\t")][0]
        self.assertAlmostEqual(float(row[2]), 2.0, delta=0.05)

    def test_points_inside_and_distance(self):
        run(*self.base, "--color", "100,210,50", "--color", "225,20,170", "--tol", "40")
        pts = os.path.join(self.tmp.name, "pts.csv")
        with open(pts, "w") as f:
            f.write("label,lat,lon\ncentre,30.0,-91.0\n")
            # 3 mi due east of the anchor: 2 mi beyond the square's east edge.
            f.write("east,30.0,%.6f\n" % (-91.0 + 3 * 1609.347 / (111320 * 0.8660254)))
        r = run("points", self.out, pts)
        self.assertEqual(r.returncode, 0, r.stderr)
        rows = {l.split("\t")[0]: l.split("\t") for l in r.stdout.splitlines() if "\t" in l}
        self.assertEqual(rows["centre"][1], "YES")
        self.assertEqual(rows["east"][1], "no")
        self.assertAlmostEqual(float(rows["east"][2]), 2.0, delta=0.05)


if __name__ == "__main__":
    unittest.main()
