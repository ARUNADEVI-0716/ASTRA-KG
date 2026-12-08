import unittest

from pipeline.integration.conflict_detector import finding
from pipeline.integration.normalization import date_value


class ConflictTests(unittest.TestCase):
    def test_date_precision_and_contradiction(self):
        self.assertEqual(date_value("2032-04-02T00:00:00Z"), "2032-04-02")
        self.assertEqual(date_value("2032-13"), "")
        self.assertEqual(finding("launch_date", {"value": "2032"}, {"value": "2032-04-02"}),
                         "precision_difference")
        self.assertEqual(finding("launch_date", {"value": "2032-04-02"}, {"value": "2032-04-03"}),
                         "potential_contradiction")
        self.assertEqual(finding("launch_timing", {"value": "2032"}, {"value": "2033"}),
                         "planned_vs_actual")

    def test_ambiguous_format_and_vehicle_specificity(self):
        self.assertEqual(finding("launch_date", {"value": "2032-04-02", "source_date_text": "02-04-2032"},
                                 {"value": "2032-02-04"}), "ambiguous_format")
        self.assertEqual(finding("launch_vehicle", {"value": "Example-L"}, {"value": "Example"}),
                         "designation_specificity")
        self.assertEqual(finding("agency", {"value": "ESA", "role": "lead"},
                                 {"value": "JAXA", "role": "partner"}), "role_difference")

    def test_source_wording_and_vehicle_family(self):
        self.assertEqual(finding("mission_outcome", {"value": "Landing failed"},
                                 {"value": "Unsuccessful landing"}), "")
        self.assertEqual(finding("launch_vehicle", {"value": "GSLV Mk III M1"},
                                 {"value": "Launch Vehicle Mark III"}), "designation_specificity")
