import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "python"))

from atd_lpm_normalizer import (  # noqa: E402
    compute_dew_point_magnus_c,
    compute_same_basis_l2l_estimate,
    compute_secondary_flow,
    extract_vendor_atd_curve_points,
)


class TestOpenCduSpecs(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.schema = json.loads((ROOT / "schema/cdu-model.schema.json").read_text(encoding="utf-8"))
        cls.samples = json.loads((ROOT / "examples/sample-cdus.json").read_text(encoding="utf-8"))
        cls.by_model = {m["model"]: m for m in cls.samples}

    def test_sample_records_match_30_required_keys(self) -> None:
        required = set(self.schema["required"])
        self.assertEqual(len(required), 30)
        for rec in self.samples:
            self.assertEqual(set(rec.keys()), required)

    def test_exact_native_atd_and_interpolation(self) -> None:
        cdu150 = self.by_model["CoolChip CDU 150"]
        pts = extract_vendor_atd_curve_points(cdu150)
        self.assertEqual(pts, [(4.0, 150.0), (6.0, 220.0)])

        exact_4c = compute_same_basis_l2l_estimate(cdu150, 4.0)
        self.assertTrue(exact_4c["comparable"])
        self.assertEqual(exact_4c["estimated_kw_at_target_atd"], 150.0)

        interp_5c = compute_same_basis_l2l_estimate(cdu150, 5.0)
        self.assertEqual(interp_5c["estimated_kw_at_target_atd"], 185.0)

    def test_hydraulic_ceiling_clamping(self) -> None:
        cdu800 = self.by_model["RackChiller CDU800"]
        # At 8.0 C ATD: linear = 800 * (8/6) = 1066.7 kW; hydraulic cap = 1200 * 4.0 * 12.4 / 60 = 992.0 kW
        est_8c = compute_same_basis_l2l_estimate(cdu800, 8.0)
        self.assertTrue(est_8c["comparable"])
        self.assertTrue(est_8c["clamped_by_hydraulics"])
        self.assertEqual(est_8c["estimated_kw_at_target_atd"], 992.0)

        # At 4.0 C ATD: exact secondary vendor operating point = 575.0 kW
        est_4c = compute_same_basis_l2l_estimate(cdu800, 4.0)
        self.assertEqual(est_4c["estimated_kw_at_target_atd"], 575.0)

    def test_medium_and_null_atd_isolation(self) -> None:
        l2a = compute_same_basis_l2l_estimate(self.by_model["CoolChip CDU 70"], 4.0)
        self.assertFalse(l2a["comparable"])
        self.assertIn("L2A", l2a["bucket"])

        null_atd = compute_same_basis_l2l_estimate(self.by_model["LCS-SCDU-250L4001 (4U EIA)"], 4.0)
        self.assertFalse(null_atd["comparable"])
        self.assertIn("ATD unspecified", null_atd["bucket"])

    def test_secondary_flow_and_dew_point(self) -> None:
        flow = compute_secondary_flow(624.0, 10.0, "pg25")
        self.assertEqual(flow["lpm"], 936.0)
        self.assertAlmostEqual(flow["us_gpm"], 247.26, places=2)

        dp = compute_dew_point_magnus_c(24.0, 50.0)
        self.assertAlmostEqual(dp, 12.91, places=1)


if __name__ == "__main__":
    unittest.main()
