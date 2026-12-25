"""Criterio A.5.2: FPS distintos, offset, huecos y rechazo de pares incompatibles (datos exactos)."""
import numpy as np
import pytest

from mocap_core.capture.sync import build_pairs, fit_markers

MS = 1_000_000


def times(fps, n, offset_ms=0.0):
    return np.round(np.arange(n) * 1e9 / fps + offset_ms * MS).astype(np.int64)


@pytest.mark.parametrize("timeline", ["reference", "grid"])
def test_offset_and_gaps(timeline):
    a = times(30, 60)
    b = np.delete(times(30, 60, 5.0), [20, 21, 22])  # tres cuadros perdidos
    pairs = build_pairs([a, b], 0, 30, round(16.7 * MS), timeline)
    valid = pairs["pair_valid"]
    assert valid.sum() == 57
    assert np.all(pairs["skew_ns"][valid] == pytest.approx(5 * MS, abs=2))
    missing = pairs["frame_index"][:, 1] < 0
    assert pairs["frame_index"][missing, 0].tolist() == [20, 21, 22]
    used = pairs["frame_index"][valid, 1]
    assert len(set(used.tolist())) == len(used)  # ningún cuadro reutilizado


@pytest.mark.parametrize("timeline", ["reference", "grid"])
def test_different_fps_pairs_expected_frames(timeline):
    pairs = build_pairs([times(30, 30), times(60, 60)], 0, 30, round(8 * MS), timeline)
    valid = pairs["pair_valid"]
    assert valid.sum() == 30
    assert np.array_equal(pairs["frame_index"][valid, 1], 2 * pairs["frame_index"][valid, 0])


def test_skew_over_threshold_never_paired():
    pairs = build_pairs([times(30, 30), times(30, 30, 16.0)], 0, 30, 10 * MS, "reference")
    assert not pairs["pair_valid"].any()


def test_reference_gap_is_reported():
    a = np.delete(times(30, 30), [10, 11])
    pairs = build_pairs([a, times(30, 30)], 0, 30, round(16.7 * MS), "reference")
    lost = pairs["frame_index"][:, 0] < 0
    assert lost.sum() == 2 and pairs["frame_index"][lost, 1].tolist() == [10, 11]


def test_three_cameras_skew_bounded_between_all():
    pairs = build_pairs([times(30, 20), times(30, 20, -9), times(30, 20, 9)], 0, 30, 10 * MS, "reference")
    assert not pairs["pair_valid"].any()


def test_drift_only_with_enough_evidence():
    cam = np.array([0.0, 30e9, 60e9])
    ref = cam * 1.0002 + 40 * MS
    scale, offset, residual, corrected = fit_markers(cam, ref)
    assert corrected and scale == pytest.approx(1.0002, abs=1e-9) and offset == pytest.approx(40 * MS, abs=1000)
    assert residual < 0.001
    assert fit_markers(cam[:2], ref[:2])[3] is False


def test_slow_or_jittery_reference_loses_nothing():
    slow = build_pairs([times(15, 30), times(15, 30, 3)], 0, 30, round(16.7 * MS), "reference")
    assert len(slow["times_ns"]) == 30 and slow["pair_valid"].all()
    jitter = np.random.default_rng(1).integers(-8 * MS, 8 * MS, 90)
    ref = times(30, 90) + jitter
    pairs = build_pairs([ref, ref + 2 * MS], 0, 30, round(16.7 * MS), "reference")
    assert pairs["pair_valid"].sum() == 90
