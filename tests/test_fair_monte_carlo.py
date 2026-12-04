"""
Unit tests for fair_monte_carlo.py

Run with:  pytest tests/ -v
"""
import json
import os

import numpy as np
import pytest

from fair_monte_carlo import (
    LOGNORMAL_SIGMA_DIVISOR,
    PERT_LAMBDA_PARAMETER,
    FAIRDistribution,
    FAIRMonteCarloSimulation,
    derive_tef_from_contact,
)

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

SEED = 42


def make_tef(min_val=10, mode_val=30, max_val=100):
    return FAIRDistribution(dist_type="pert", min_val=min_val, mode_val=mode_val, max_val=max_val)


def make_primary(min_val=1_000, mode_val=5_000, max_val=20_000):
    return FAIRDistribution(dist_type="lognormal", min_val=min_val, mode_val=mode_val, max_val=max_val)


def make_secondary(min_val=500, mode_val=2_000, max_val=10_000):
    return FAIRDistribution(dist_type="lognormal", min_val=min_val, mode_val=mode_val, max_val=max_val)


# ---------------------------------------------------------------------------
# FAIRDistribution — validation (__post_init__)
# ---------------------------------------------------------------------------

class TestFAIRDistributionValidation:

    def test_invalid_dist_type_raises(self):
        with pytest.raises(ValueError, match="Unknown distribution type"):
            FAIRDistribution(dist_type="gaussian", min_val=1)

    def test_pert_missing_mode_raises(self):
        with pytest.raises(ValueError, match="mode_val"):
            FAIRDistribution(dist_type="pert", min_val=1, max_val=10)

    def test_pert_missing_max_raises(self):
        with pytest.raises(ValueError, match="max_val"):
            FAIRDistribution(dist_type="pert", min_val=1, mode_val=5)

    def test_triangular_missing_mode_raises(self):
        with pytest.raises(ValueError, match="mode_val"):
            FAIRDistribution(dist_type="triangular", min_val=1, max_val=10)

    def test_uniform_missing_max_raises(self):
        with pytest.raises(ValueError, match="max_val"):
            FAIRDistribution(dist_type="uniform", min_val=1)

    def test_lognormal_missing_params_raises(self):
        # Neither (mean, std) nor (min, mode, max) provided
        with pytest.raises(ValueError, match="lognormal"):
            FAIRDistribution(dist_type="lognormal", min_val=1)

    def test_valid_pert_no_exception(self):
        FAIRDistribution(dist_type="pert", min_val=1, mode_val=5, max_val=10)

    def test_valid_lognormal_with_mean_std_no_exception(self):
        FAIRDistribution(dist_type="lognormal", min_val=0, mean=5_000.0, std=2_000.0)

    def test_valid_lognormal_with_min_mode_max_no_exception(self):
        FAIRDistribution(dist_type="lognormal", min_val=1_000, mode_val=5_000, max_val=20_000)

    def test_valid_uniform_no_exception(self):
        FAIRDistribution(dist_type="uniform", min_val=1, max_val=10)

    def test_valid_triangular_no_exception(self):
        FAIRDistribution(dist_type="triangular", min_val=1, mode_val=5, max_val=10)


# ---------------------------------------------------------------------------
# FAIRDistribution — sampling
# ---------------------------------------------------------------------------

class TestFAIRDistributionSampling:

    SIZE = 5_000

    def test_pert_samples_within_bounds(self):
        dist = FAIRDistribution(dist_type="pert", min_val=10, mode_val=30, max_val=100)
        samples = dist.sample(self.SIZE)
        assert samples.shape == (self.SIZE,)
        assert np.all(samples >= 10)
        assert np.all(samples <= 100)

    def test_pert_degenerate_returns_constant(self):
        """When min == max == mode, sample should be a constant."""
        dist = FAIRDistribution(dist_type="pert", min_val=50, mode_val=50, max_val=50)
        samples = dist.sample(100)
        assert np.all(samples == 50)

    def test_pert_mode_ordering_error(self):
        dist = FAIRDistribution(dist_type="pert", min_val=10, mode_val=5, max_val=100)
        with pytest.raises(ValueError, match="min_val <= mode_val <= max_val"):
            dist.sample(10)

    def test_lognormal_min_mode_max_all_positive(self):
        dist = make_primary()
        samples = dist.sample(self.SIZE)
        assert samples.shape == (self.SIZE,)
        assert np.all(samples > 0)

    def test_lognormal_mean_std_all_positive(self):
        dist = FAIRDistribution(dist_type="lognormal", min_val=0, mean=10_000.0, std=3_000.0)
        samples = dist.sample(self.SIZE)
        assert np.all(samples > 0)

    def test_lognormal_bad_mean_raises(self):
        dist = FAIRDistribution(dist_type="lognormal", min_val=0, mean=-1.0, std=1.0)
        with pytest.raises(ValueError, match="positive mean"):
            dist.sample(10)

    def test_lognormal_bad_std_raises(self):
        dist = FAIRDistribution(dist_type="lognormal", min_val=0, mean=1.0, std=-1.0)
        with pytest.raises(ValueError, match="positive std"):
            dist.sample(10)

    def test_lognormal_min_equals_max_raises(self):
        dist = FAIRDistribution(dist_type="lognormal", min_val=5_000, mode_val=5_000, max_val=5_000)
        with pytest.raises(ValueError, match="min_val < max_val"):
            dist.sample(10)

    def test_uniform_samples_within_bounds(self):
        dist = FAIRDistribution(dist_type="uniform", min_val=0, max_val=100)
        samples = dist.sample(self.SIZE)
        assert samples.shape == (self.SIZE,)
        assert np.all(samples >= 0)
        assert np.all(samples <= 100)

    def test_uniform_min_equals_max_raises(self):
        dist = FAIRDistribution(dist_type="uniform", min_val=5, max_val=5)
        with pytest.raises(ValueError, match="min_val < max_val"):
            dist.sample(10)

    def test_triangular_samples_within_bounds(self):
        dist = FAIRDistribution(dist_type="triangular", min_val=10, mode_val=40, max_val=100)
        samples = dist.sample(self.SIZE)
        assert samples.shape == (self.SIZE,)
        assert np.all(samples >= 10)
        assert np.all(samples <= 100)

    def test_triangular_mode_ordering_error(self):
        dist = FAIRDistribution(dist_type="triangular", min_val=50, mode_val=10, max_val=100)
        with pytest.raises(ValueError, match="min_val <= mode_val <= max_val"):
            dist.sample(10)

    def test_sample_size_zero(self):
        dist = make_primary()
        samples = dist.sample(0)
        assert samples.shape == (0,)


# ---------------------------------------------------------------------------
# FAIRMonteCarloSimulation
# ---------------------------------------------------------------------------

class TestFAIRMonteCarloSimulation:

    N = 5_000  # keep tests fast

    # --- reproducibility ---

    def test_reproducibility_with_seed(self):
        tef = make_tef()
        primary = make_primary()

        sim1 = FAIRMonteCarloSimulation(n_simulations=self.N, random_seed=SEED)
        stats1 = sim1.run_simulation(tef, 0.1, primary)

        sim2 = FAIRMonteCarloSimulation(n_simulations=self.N, random_seed=SEED)
        stats2 = sim2.run_simulation(tef, 0.1, primary)

        assert stats1["ale_mean"] == stats2["ale_mean"]
        assert stats1["ale_median"] == stats2["ale_median"]

    def test_different_seeds_differ(self):
        tef = make_tef()
        primary = make_primary()

        sim1 = FAIRMonteCarloSimulation(n_simulations=self.N, random_seed=1)
        stats1 = sim1.run_simulation(tef, 0.1, primary)

        sim2 = FAIRMonteCarloSimulation(n_simulations=self.N, random_seed=2)
        stats2 = sim2.run_simulation(tef, 0.1, primary)

        # Extremely unlikely to match exactly with different seeds
        assert stats1["ale_mean"] != stats2["ale_mean"]

    # --- zero vulnerability ---

    def test_zero_vulnerability_zero_ale(self):
        tef = make_tef()
        primary = make_primary()
        sim = FAIRMonteCarloSimulation(n_simulations=self.N, random_seed=SEED)
        stats = sim.run_simulation(tef, vuln_prob=0.0, primary_loss_dist=primary)
        assert stats["ale_mean"] == 0.0
        assert stats["ale_median"] == 0.0
        assert stats["probability_of_loss"] == 0.0

    # --- results structure ---

    def test_results_dict_keys(self):
        tef = make_tef()
        primary = make_primary()
        sim = FAIRMonteCarloSimulation(n_simulations=self.N, random_seed=SEED)
        stats = sim.run_simulation(tef, 0.1, primary)

        required_keys = {
            "ale_mean", "ale_median", "ale_std", "ale_min", "ale_max",
            "lef_mean", "lef_median", "probability_of_loss",
            "mean_loss_given_event", "percentiles",
        }
        assert required_keys.issubset(stats.keys())

    def test_percentiles_keys(self):
        tef = make_tef()
        primary = make_primary()
        sim = FAIRMonteCarloSimulation(n_simulations=self.N, random_seed=SEED)
        stats = sim.run_simulation(tef, 0.1, primary)
        expected_pct_keys = {"10th", "25th", "50th", "75th", "90th", "95th", "99th"}
        assert expected_pct_keys == set(stats["percentiles"].keys())

    def test_internal_results_arrays(self):
        """After run_simulation(), sim.results should hold arrays of correct length."""
        tef = make_tef()
        primary = make_primary()
        sim = FAIRMonteCarloSimulation(n_simulations=self.N, random_seed=SEED)
        sim.run_simulation(tef, 0.1, primary)

        assert sim.results["annual_losses"].shape == (self.N,)
        assert sim.results["lef_samples"].shape == (self.N,)
        assert sim.results["tef_samples"].shape == (self.N,)
        assert sim.results["actual_events"].shape == (self.N,)

    # --- statistical properties ---

    def test_percentiles_ordered(self):
        tef = make_tef()
        primary = make_primary()
        sim = FAIRMonteCarloSimulation(n_simulations=self.N, random_seed=SEED)
        stats = sim.run_simulation(tef, 0.1, primary)

        p = stats["percentiles"]
        assert p["10th"] <= p["25th"] <= p["50th"] <= p["75th"] <= p["90th"] <= p["95th"] <= p["99th"]

    def test_annual_losses_non_negative(self):
        tef = make_tef()
        primary = make_primary()
        sim = FAIRMonteCarloSimulation(n_simulations=self.N, random_seed=SEED)
        sim.run_simulation(tef, 0.1, primary)
        assert np.all(sim.results["annual_losses"] >= 0)

    def test_secondary_losses_increase_ale(self):
        """ALE with secondary losses should be >= ALE without (on average)."""
        tef = make_tef()
        primary = make_primary()
        secondary = make_secondary()

        sim_no_sec = FAIRMonteCarloSimulation(n_simulations=self.N, random_seed=SEED)
        stats_no_sec = sim_no_sec.run_simulation(tef, 0.5, primary)

        sim_with_sec = FAIRMonteCarloSimulation(n_simulations=self.N, random_seed=SEED)
        stats_with_sec = sim_with_sec.run_simulation(tef, 0.5, primary, secondary, 0.5)

        assert stats_with_sec["ale_mean"] >= stats_no_sec["ale_mean"]

    def test_higher_vulnerability_increases_ale(self):
        """Doubling vulnerability should produce a higher mean ALE."""
        tef = make_tef()
        primary = make_primary()

        sim_low = FAIRMonteCarloSimulation(n_simulations=self.N, random_seed=SEED)
        stats_low = sim_low.run_simulation(tef, vuln_prob=0.05, primary_loss_dist=primary)

        sim_high = FAIRMonteCarloSimulation(n_simulations=self.N, random_seed=SEED)
        stats_high = sim_high.run_simulation(tef, vuln_prob=0.50, primary_loss_dist=primary)

        assert stats_high["ale_mean"] > stats_low["ale_mean"]

    def test_probability_of_loss_in_range(self):
        tef = make_tef()
        primary = make_primary()
        sim = FAIRMonteCarloSimulation(n_simulations=self.N, random_seed=SEED)
        stats = sim.run_simulation(tef, 0.1, primary)
        assert 0.0 <= stats["probability_of_loss"] <= 1.0

    def test_mean_loss_given_event_positive_when_losses_exist(self):
        tef = make_tef()
        primary = make_primary()
        sim = FAIRMonteCarloSimulation(n_simulations=self.N, random_seed=SEED)
        stats = sim.run_simulation(tef, 0.5, primary)
        # With vuln=0.5 and reasonable TEF, there should be some losses
        if stats["probability_of_loss"] > 0:
            assert stats["mean_loss_given_event"] > 0

    def test_ale_mean_approx_median_below_mean(self):
        """For right-skewed distributions, median <= mean."""
        tef = make_tef()
        primary = make_primary()
        sim = FAIRMonteCarloSimulation(n_simulations=20_000, random_seed=SEED)
        stats = sim.run_simulation(tef, 0.5, primary)
        assert stats["ale_median"] <= stats["ale_mean"]

    # --- no secondary (secondary_loss_dist=None) ---

    def test_no_secondary_dist_runs_fine(self):
        tef = make_tef()
        primary = make_primary()
        sim = FAIRMonteCarloSimulation(n_simulations=self.N, random_seed=SEED)
        stats = sim.run_simulation(tef, 0.1, primary)  # no secondary args
        assert stats["ale_mean"] >= 0

    # --- export_results ---

    def test_export_results_returns_paths(self, tmp_path):
        tef = make_tef()
        primary = make_primary()
        sim = FAIRMonteCarloSimulation(n_simulations=self.N, random_seed=SEED)
        stats = sim.run_simulation(tef, 0.1, primary)

        paths = sim.export_results(
            stats,
            scenario_name="Test Scenario",
            filename="test_output.csv",
            output_dir=str(tmp_path),
        )
        assert "json" in paths
        assert "csv" in paths
        assert os.path.isfile(paths["json"])
        assert os.path.isfile(paths["csv"])

    def test_export_results_json_content(self, tmp_path):
        tef = make_tef()
        primary = make_primary()
        sim = FAIRMonteCarloSimulation(n_simulations=self.N, random_seed=SEED)
        stats = sim.run_simulation(tef, 0.1, primary)

        paths = sim.export_results(
            stats,
            scenario_name="JSON Test",
            filename="out.csv",
            output_dir=str(tmp_path),
        )
        with open(paths["json"]) as f:
            data = json.load(f)
        assert data["scenario_name"] == "JSON Test"
        assert data["n_simulations"] == self.N
        assert "statistics" in data
        assert "ale_mean" in data["statistics"]

    def test_export_results_csv_row_count(self, tmp_path):
        import pandas as pd

        tef = make_tef()
        primary = make_primary()
        sim = FAIRMonteCarloSimulation(n_simulations=self.N, random_seed=SEED)
        stats = sim.run_simulation(tef, 0.1, primary)

        paths = sim.export_results(
            stats,
            scenario_name="CSV Test",
            filename="out.csv",
            output_dir=str(tmp_path),
        )
        df = pd.read_csv(paths["csv"])
        assert len(df) == self.N
        assert "annual_loss" in df.columns
        assert "loss_event_frequency" in df.columns

    def test_export_results_without_run_no_csv(self, tmp_path):
        """If results is None (simulation never run), no CSV should be written."""
        sim = FAIRMonteCarloSimulation(n_simulations=self.N)
        dummy_stats = {
            "ale_mean": 0, "ale_median": 0, "ale_std": 0, "ale_min": 0, "ale_max": 0,
            "lef_mean": 0, "lef_median": 0, "probability_of_loss": 0,
            "mean_loss_given_event": 0, "percentiles": {}
        }
        paths = sim.export_results(
            dummy_stats,
            scenario_name="No-run test",
            filename="norun.csv",
            output_dir=str(tmp_path),
        )
        assert "json" in paths
        assert "csv" not in paths


# ---------------------------------------------------------------------------
# Constants sanity
# ---------------------------------------------------------------------------

class TestConstants:

    def test_pert_lambda_positive(self):
        assert PERT_LAMBDA_PARAMETER > 0

    def test_lognormal_sigma_divisor_positive(self):
        assert LOGNORMAL_SIGMA_DIVISOR > 0



# ---------------------------------------------------------------------------
# RNG isolation
# ---------------------------------------------------------------------------

class TestRNGIsolation:

    def test_seeded_run_does_not_touch_global_numpy_rng(self):
        np.random.seed(999)
        before = np.random.get_state()[1].copy()
        sim = FAIRMonteCarloSimulation(n_simulations=2_000, random_seed=SEED)
        sim.run_simulation(make_tef(), 0.1, make_primary())
        after = np.random.get_state()[1]
        assert np.array_equal(before, after)

    def test_seeded_result_independent_of_global_seed(self):
        np.random.seed(1)
        a = FAIRMonteCarloSimulation(2_000, random_seed=SEED).run_simulation(
            make_tef(), 0.1, make_primary())["ale_mean"]
        np.random.seed(2)
        b = FAIRMonteCarloSimulation(2_000, random_seed=SEED).run_simulation(
            make_tef(), 0.1, make_primary())["ale_mean"]
        assert a == b

    def test_unseeded_runs_differ(self):
        a = FAIRMonteCarloSimulation(2_000).run_simulation(
            make_tef(), 0.1, make_primary())["ale_mean"]
        b = FAIRMonteCarloSimulation(2_000).run_simulation(
            make_tef(), 0.1, make_primary())["ale_mean"]
        assert a != b

    def test_sample_accepts_explicit_generator(self):
        d = make_primary()
        x = d.sample(10, np.random.default_rng(5))
        y = d.sample(10, np.random.default_rng(5))
        assert np.array_equal(x, y)


# ---------------------------------------------------------------------------
# Statistical correctness: simulated mean ALE vs analytic expectation
# ---------------------------------------------------------------------------

def _lognormal_mean(min_val, mode_val, max_val):
    mu = np.log(mode_val)
    sigma = (np.log(max_val) - np.log(min_val)) / LOGNORMAL_SIGMA_DIVISOR
    return float(np.exp(mu + sigma ** 2 / 2))


class TestAnalyticExpectation:

    def test_mean_ale_matches_analytic(self):
        # E[ALE] = E[TEF] * vuln * (E[primary] + p_sec * E[secondary])
        tef = FAIRDistribution("pert", 100, 300, 1000)
        primary = FAIRDistribution("lognormal", min_val=10_000, mode_val=50_000, max_val=200_000)
        secondary = FAIRDistribution("lognormal", min_val=5_000, mode_val=25_000, max_val=150_000)
        vuln, p_sec = 0.02, 0.4
        e_tef = (100 + 4 * 300 + 1000) / 6  # PERT mean for lambda = 4
        expected = e_tef * vuln * (
            _lognormal_mean(10_000, 50_000, 200_000)
            + p_sec * _lognormal_mean(5_000, 25_000, 150_000)
        )
        sim = FAIRMonteCarloSimulation(n_simulations=400_000, random_seed=SEED)
        stats = sim.run_simulation(tef, vuln, primary, secondary, p_sec)
        assert stats["ale_mean"] == pytest.approx(expected, rel=0.03)

    def test_mean_lef_matches_tef_times_vuln(self):
        tef = FAIRDistribution("pert", 100, 300, 1000)
        sim = FAIRMonteCarloSimulation(n_simulations=200_000, random_seed=SEED)
        stats = sim.run_simulation(tef, 0.05, make_primary())
        assert stats["lef_mean"] == pytest.approx(((100 + 1200 + 1000) / 6) * 0.05, rel=0.01)


# ---------------------------------------------------------------------------
# derive_tef_from_contact (TEF = Contact Frequency x Probability of Action)
# ---------------------------------------------------------------------------

class TestDeriveTEFFromContact:

    def test_scales_all_three_parameters(self):
        assert derive_tef_from_contact(1000, 3000, 8000, 0.1) == (100.0, 300.0, 800.0)

    def test_poa_zero_and_one(self):
        assert derive_tef_from_contact(10, 20, 30, 0.0) == (0.0, 0.0, 0.0)
        assert derive_tef_from_contact(10, 20, 30, 1.0) == (10, 20, 30)

    @pytest.mark.parametrize("poa", [-0.01, 1.01])
    def test_poa_out_of_range_raises(self, poa):
        with pytest.raises(ValueError, match="poa"):
            derive_tef_from_contact(10, 20, 30, poa)

    def test_unordered_contact_frequency_raises(self):
        with pytest.raises(ValueError, match="cf_min"):
            derive_tef_from_contact(30, 20, 10, 0.5)

    def test_scaling_property_matches_empirical_sampling(self):
        cf = FAIRDistribution("pert", 1000, 3000, 8000)
        tef_min, tef_mode, tef_max = derive_tef_from_contact(1000, 3000, 8000, 0.1)
        tef = FAIRDistribution("pert", tef_min, tef_mode, tef_max)
        scaled = cf.sample(50_000, np.random.default_rng(11)) * 0.1
        derived = tef.sample(50_000, np.random.default_rng(11))
        assert np.allclose(scaled, derived)


# ---------------------------------------------------------------------------
# Uncertain vulnerability and Probability of Action (distributions, not points)
# ---------------------------------------------------------------------------

class TestUncertainVulnerabilityAndPoA:

    def test_point_vulnerability_unchanged(self):
        """A float vuln_prob must give exactly the same results as before."""
        tef = FAIRDistribution("pert", 1, 5, 20)
        a = FAIRMonteCarloSimulation(20_000, SEED).run_simulation(tef, 0.2, make_primary())
        b = FAIRMonteCarloSimulation(20_000, SEED).run_simulation(tef, 0.2, make_primary(), poa_dist=None)
        assert a["ale_mean"] == b["ale_mean"]

    def test_vulnerability_distribution_mean_matches(self):
        tef = FAIRDistribution("pert", 100, 300, 1000)
        vuln = FAIRDistribution("pert", 0.02, 0.05, 0.14)  # PERT mean = 0.06
        stats = FAIRMonteCarloSimulation(200_000, SEED).run_simulation(tef, vuln, make_primary())
        assert stats["lef_mean"] == pytest.approx(((100 + 1200 + 1000) / 6) * 0.06, rel=0.02)

    def test_vulnerability_uncertainty_widens_tail(self):
        """Same mean vulnerability, but uncertain: P99 should be higher."""
        tef = FAIRDistribution("pert", 1, 3, 10)
        point = FAIRMonteCarloSimulation(100_000, SEED).run_simulation(tef, 0.1, make_primary())
        vuln = FAIRDistribution("pert", 0.0, 0.05, 0.35)  # PERT mean = 0.0917 ~ 0.1
        spread = FAIRMonteCarloSimulation(100_000, SEED).run_simulation(tef, vuln, make_primary())
        assert spread["percentiles"]["99th"] > point["percentiles"]["99th"]

    def test_vulnerability_samples_clipped_to_unit_interval(self):
        tef = FAIRDistribution("pert", 1, 2, 3)
        vuln = FAIRDistribution("uniform", 0.5, max_val=3.0)  # mostly > 1
        sim = FAIRMonteCarloSimulation(10_000, SEED)
        sim.run_simulation(tef, vuln, make_primary())
        assert np.all(sim.results["lef_samples"] <= sim.results["tef_samples"] + 1e-12)

    def test_poa_distribution_equals_cf_times_poa(self):
        cf = FAIRDistribution("pert", 1000, 3000, 8000)
        poa = FAIRDistribution("pert", 0.05, 0.1, 0.2)
        stats = FAIRMonteCarloSimulation(200_000, SEED).run_simulation(
            cf, 0.01, make_primary(), poa_dist=poa)
        expected_lef = ((1000 + 12000 + 8000) / 6) * ((0.05 + 0.4 + 0.2) / 6) * 0.01
        assert stats["lef_mean"] == pytest.approx(expected_lef, rel=0.02)
