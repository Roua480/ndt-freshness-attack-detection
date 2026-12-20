"""Numerical verification only; fixed selection and all class decisions stay exact."""
import unittest
from verify_frozen_heldout_precision import check_probability_roundoff


class ProbabilityReplayTests(unittest.TestCase):
    def test_roundoff_reported_not_hidden(self):
        result=check_probability_roundoff([.23496027937880337,.9933158518874663],
                                          [.23496027937880343,.9933158518874662])
        self.assertEqual(result['nonidentical_probability_count'],2)
        self.assertFalse(result['bitwise_identical'])
        self.assertLess(result['maximum_absolute_difference'],1e-14)

    def test_material_difference_rejected(self):
        with self.assertRaises(AssertionError):check_probability_roundoff([.25],[.250001])

    def test_threshold_change_rejected_even_within_tolerance(self):
        with self.assertRaises(ValueError):check_probability_roundoff([.5+1e-15],[.5-1e-15])


if __name__=='__main__':unittest.main()
