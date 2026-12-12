import unittest
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from rotor_control import grib, tropo

DATA = Path(__file__).parent / "data"
# GFS 12Z 2026-12-12 +6 h, 38-46 N, 76-66 W, from NOMADS (US government data, public domain):
# as NOAA sent it (simple packing), and the same fields re-encoded with ecCodes using
# complex packing with first- and second-order spatial differencing.
SIMPLE = DATA / "gfs_fn42.grb2"
COMPLEX = DATA / "gfs_fn42_complex.grb2"

# values ecCodes reads from the two files: message index -> (first, 201st, last value),
# in the file's own order (south to north, west to east)
ECCODES = {
    SIMPLE: {0: (3071.054, 2963.358, 2875.534), 1: (269.74921875, 261.63921875, 257.73921875),
             2: (44.4, 11.7, 80.8), 29: (283.517529296875, 282.917529296875, 276.917529296875),
             30: (281.0048828125, 280.0348828125, 276.3448828125), 31: (57.6, 58.7, 64.4)},
    COMPLEX: {0: (3071.065185546875, 2963.346435546875, 2875.533935546875),
              1: (269.7498474121094, 261.6404724121094, 257.7420349121094),
              2: (44.40000009536743, 11.650000095367432, 80.77500009536743),
              29: (283.4925231933594, 282.8675231933594, 276.8675231933594),
              30: (281.00738525390625, 280.00738525390625, 276.31988525390625),
              31: (57.70000076293945, 58.70000076293945, 64.20000076293945)},
}


class GribTests(unittest.TestCase):
    def test_matches_eccodes(self):
        for path, expect in ECCODES.items():
            fields = grib.read(path.read_bytes())
            self.assertEqual(len(fields), 32)
            for i, (first, mid, last) in expect.items():
                v = fields[i].values
                self.assertEqual(v.shape, (17, 21))
                # we flip rows to run north to south: the file's first value is bottom-left
                got = (v[-1, 0], v[16 - 200 // 21, 200 % 21], v[0, -1])
                np.testing.assert_allclose(got, (first, mid, last), rtol=1e-6, err_msg=f"{path.name} #{i}")

    def test_grid_and_metadata(self):
        f = grib.read(SIMPLE.read_bytes())[0]
        self.assertEqual(f.key, (0, 3, 5, 100, 70000.0))        # geopotential height, 700 hPa
        self.assertEqual((f.lat0, f.lon0, f.dlat, f.dlon), (46.0, 284.0, 0.5, 0.5))
        self.assertEqual(f.ref_time, (2026, 12, 12, 12, 0))
        self.assertEqual(f.forecast_hours, 6)

    def test_both_packings_agree(self):
        a, b = grib.read(SIMPLE.read_bytes()), grib.read(COMPLEX.read_bytes())
        for fa, fb in zip(a, b):
            self.assertEqual(fa.key, fb.key)
            np.testing.assert_allclose(fa.values, fb.values, rtol=1e-4, atol=0.3)

    def test_rejects_other_files(self):
        with self.assertRaises(grib.GribError):
            grib.read(b"<html>This data is not yet available.</html>")
        with self.assertRaises(grib.GribError):
            grib.read(SIMPLE.read_bytes()[:5000])               # truncated


class PhysicsTests(unittest.TestCase):
    def test_refractivity(self):
        # 15 C, 1013.25 hPa, 60 %: about 319 N units
        self.assertAlmostEqual(float(tropo.refractivity(1013.25, 288.15, 60.0)), 318.9, delta=0.5)
        # dry air: just the first term
        self.assertAlmostEqual(float(tropo.refractivity(1000.0, 280.0, 0.0)), 77.6 / 280 * 1000, places=6)

    def _fields(self, levels, ground=0.0):
        """Fields for one grid point: levels = [(hPa or 'sfc', height MSL, T K, RH %)]."""
        out = []

        def f(param, surface, level, value):
            out.append(grib.Field(*param, surface, float(level), (2026, 1, 1, 0, 0), 6,
                                  0.0, 0.0, 1.0, 1.0, np.array([[value]], dtype=np.float32)))
        sfc_p, _, t2, rh2 = levels[0]
        f(tropo.HGT, 1, 0, ground)
        f(tropo.PRES, 1, 0, sfc_p * 100)
        f(tropo.TMP, 103, 2, t2)
        f(tropo.RH, 103, 2, rh2)
        for hpa, z, t, rh in levels[1:]:
            f(tropo.HGT, 100, hpa * 100, z)
            f(tropo.TMP, 100, hpa * 100, t)
            f(tropo.RH, 100, hpa * 100, rh)
        return out

    @staticmethod
    def _pressure(z):            # the standard atmosphere
        return 1013.25 * (1 - 2.25577e-5 * z) ** 5.25588

    @staticmethod
    def _height(hpa):
        return (1 - (hpa / 1013.25) ** (1 / 5.25588)) / 2.25577e-5

    def _standard(self, inversion=False, ground=0.0):
        rows = [(self._pressure(ground), 2, 288.0 - 0.0065 * ground, 70.0)]
        for hpa in tropo.LEVELS_HPA:
            z = self._height(hpa)
            t = 288.0 - 0.0065 * z
            rh = 70.0
            if inversion and hpa == 950:           # warm dry air on top of cool moist air
                t, rh = t + 8.0, 10.0
            rows.append((hpa, z, t, rh))
        return self._fields(rows, ground)

    def test_standard_atmosphere_is_normal(self):
        g, _ = tropo.steepest_gradient(self._standard())
        self.assertGreater(float(g[0, 0]), tropo.ENHANCED)
        self.assertEqual(tropo.describe(float(g[0, 0])), "")

    def test_inversion_ducts(self):
        g, _ = tropo.steepest_gradient(self._standard(inversion=True))
        self.assertLess(float(g[0, 0]), tropo.DUCTING)
        self.assertEqual(tropo.describe(float(g[0, 0])), "ducting")

    def test_underground_levels_ignored(self):
        # ground at 1500 m: every level below ~1600 m is extrapolated by the model and
        # must not count, even with an absurd inversion in it
        g, _ = tropo.steepest_gradient(self._standard(inversion=True, ground=1500.0))
        self.assertGreater(float(g[0, 0]), tropo.ENHANCED)

    def test_parse_real_file(self):
        m = tropo.parse_gfs(SIMPLE.read_bytes())
        self.assertEqual(m.grid.shape, (17, 21))
        self.assertEqual(m.run, datetime(2026, 12, 12, 12, tzinfo=timezone.utc))
        self.assertEqual(m.valid_hhmm(), "18:00Z")
        self.assertEqual(m.run_text(), "2026-12-12 12Z run +6 h")
        self.assertTrue(np.all(np.isfinite(m.grid)))
        self.assertTrue(np.all(m.grid <= tropo.NORMAL))

    def test_rejects_html(self):
        with self.assertRaisesRegex(ValueError, "isn't published yet"):
            tropo.parse_gfs(b"<html><p>This data is not yet available. </p></html>")


class ScheduleTests(unittest.TestCase):
    def test_latest_run_allows_for_publishing(self):
        now = datetime(2026, 12, 12, 17, 50, tzinfo=timezone.utc)
        self.assertEqual(tropo.latest_run(now), datetime(2026, 12, 12, 12, tzinfo=timezone.utc))
        self.assertEqual(tropo.latest_run(now, 1), datetime(2026, 12, 12, 6, tzinfo=timezone.utc))
        # just after midnight: yesterday's 18Z
        early = datetime(2026, 12, 13, 1, 0, tzinfo=timezone.utc)
        self.assertEqual(tropo.latest_run(early), datetime(2026, 12, 12, 18, tzinfo=timezone.utc))

    def test_forecast_step(self):
        run = datetime(2026, 12, 12, 12, tzinfo=timezone.utc)
        for hh, mm, step in ((12, 0, 0), (13, 29, 0), (13, 31, 3), (17, 50, 6), (19, 40, 9)):
            self.assertEqual(tropo.forecast_step(run, run.replace(hour=hh, minute=mm)), step)

    def test_url(self):
        u = tropo.url(datetime(2026, 12, 12, 6, tzinfo=timezone.utc), 9)
        self.assertIn("dir=%2Fgfs.20261212%2F06%2Fatmos", u)
        self.assertIn("file=gfs.t06z.pgrb2full.0p50.f009", u)
        self.assertIn("lev_700_mb=on", u)


class ShadingTests(unittest.TestCase):
    def setUp(self):
        g = np.full((5, 360), -40.0, dtype=np.float32)
        g[2, 2] = -200.0
        self.m = tropo.TropoMap(g, 2.0, 0.0, 1.0, 1.0, datetime(2026, 1, 1, tzinfo=timezone.utc),
                                datetime(2026, 1, 1, tzinfo=timezone.utc), 0.0)

    def test_sample(self):
        self.assertAlmostEqual(float(tropo.sample(self.m, 0.0, 2.0)), -200.0, places=4)
        self.assertAlmostEqual(float(tropo.sample(self.m, 0.0, 2.5)), -120.0, places=4)
        self.assertAlmostEqual(float(tropo.sample(self.m, 0.0, -357.5)), -120.0, places=4)   # wraps
        self.assertEqual(tropo.gradient_at(None, 0.0, 0.0), tropo.NORMAL)

    def test_colours(self):
        a, r, g, b = tropo.colours(np.array([-40.0, -100.0, -157.0, -500.0]))
        self.assertEqual(int(a[0]), 0)                       # normal: nothing drawn
        self.assertTrue(0 < a[1] < a[2] <= a[3])             # stronger is more solid
        self.assertTrue(np.all((r <= a) & (g <= a) & (b <= a)))   # premultiplied
        self.assertGreater(int(b[3]), int(b[2]))             # deep ducting turns magenta


if __name__ == "__main__":
    unittest.main()
