# Copyright 2026 Ibrahem Marwani
# SPDX-License-Identifier: Apache-2.0
"""Phase 5 readout DSP, discrimination, drift, and calibration-loop model.

THIS IS A STATISTICAL MODEL OF IQ DISCRIMINATION. It is not a simulation of
quantum measurement. There is no qubit state vector anywhere in this file, no
resonator, no dispersive shift, no amplifier chain, no decoherence and no
measurement back-action. What is modelled is the thing the *control electronics*
actually sees: two labelled clouds of points in a plane, a rule for deciding
which cloud a point came from, and what happens to that rule when the clouds
move.

That boundary is the reason the module exists. The classifier, the drift
detector and the calibration loop are engineering artefacts that can be designed
and tested without any quantum physics at all - and pretending otherwise would
be the failure mode this repository keeps auditing out of itself. A number out
of here is a property of the assumed cloud geometry, never a predicted hardware
readout fidelity.

What IS modelled:

- two 2D Gaussian clouds (``ReadoutConfig``) with configurable separation,
  per-state width, amplifier noise, integration window and ADC quantization;
- a nearest-centroid discriminator, which for two clouds is exactly a threshold
  on the projection onto the line joining them (``Discriminator``);
- slow gain/phase/width drift over a shot sequence (``DriftConfig``);
- a calibration loop that detects degraded fidelity, re-estimates centroids
  from labelled calibration shots, enforces a hard safety bound on the size of
  the correction it is allowed to apply, and *reports failure when it cannot
  recover* (``run_calibration_loop``);
- frequency-multiplexed crowding: N tones sharing one feedline, paying a
  power-sharing penalty and a spectral-overlap penalty (``multiplexed_readout``);
- the uplink compression ratio between raw IQ windows and classified results
  (``compression_report``).

Every constant carries a provenance tag, in the sense used by ``budget.py``:

- ``measured``   - computed at runtime from this repository's own code.
- ``literature`` - anchored to a cited result.
- ``vendor``     - datasheet-class figure needing a real part number.
- ``assumption`` - engineering judgement with no source. Treat as unverified.

**Every cloud-geometry constant in this file is ``assumption``.** No readout
chain was measured, and no literature value is claimed for any of them: the IQ
plane here is in arbitrary units, and only the dimensionless ratio
``separation / sigma`` has any meaning. Quoting an absolute fidelity from this
module as a hardware expectation would be quoting an assumption back.

Kill switches, so each added effect is auditable in the same style as
``waveform.py``:

- ``adc_bits = 0``                    -> no quantization, no clipping.
- ``prepared_state_error_rate = 0.0`` -> no irreducible label-flip floor (default).
- ``MultiplexConfig.share_power = False`` -> isolates spectral crowding from the
  power-sharing premise, which is what shows that the premise dominates.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import json
import math
from pathlib import Path
import random
import statistics
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .protocol import Packet, make_set_param


# Statuses a calibration attempt can end in. ``inconclusive`` is a distinct
# outcome on purpose: "the loop could not determine whether it recovered" is not
# "the loop recovered", and collapsing the two is exactly how a broken
# calibration engine reports success forever.
CALIBRATION_STATUSES = frozenset({"nominal", "recovered", "failed", "inconclusive"})

# Tile/channel identifiers used when the calibration loop emits real OPQCP
# SET_PARAM packets. Fixed so packet bytes are reproducible.
SET_PARAM_TILE_ID = 1
SET_PARAM_CHANNEL_GROUP = 3

# Correction values are rounded before they go on the wire. Two reasons, both
# real: it bounds the JSON payload size (a float repr is variable length), and
# quoting more digits than the calibration shot noise supports is theatre.
SET_PARAM_VALUE_DECIMALS = 6


# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ReadoutConfig:
    """Geometry and noise of the two IQ clouds for one qubit.

    Units are arbitrary (a.u.) and deliberately so. Absolute IQ voltages depend
    on the whole amplifier chain and would be an invented number; the only
    quantity this model can honestly speak about is the dimensionless ratio
    ``cloud_separation / sigma``, which is what sets every fidelity reported
    here. ``adc_full_scale`` is in the same arbitrary units.

    Provenance of every field below: ``assumption``. See ``READOUT_PROVENANCE``.
    """

    carrier_offset_i: float = 1.0
    """Common offset of BOTH clouds from the IQ origin - residual readout-tone
    leakage and mixer DC offset. It matters because gain and phase drift act
    about the origin, so a model with the ground cloud pinned at (0, 0) would
    make the ground state immune to drift by construction, which is an artifact
    of the coordinate choice rather than a property of readout.
    Provenance: assumption."""

    carrier_offset_q: float = 0.0
    """Quadrature part of the same common offset. Provenance: assumption."""

    cloud_separation: float = 2.0
    """Distance between the ground and excited cloud centres, in a.u.
    Provenance: assumption."""

    cloud_angle_rad: float = 0.0
    """Direction of the ground -> excited displacement in the IQ plane. Pure
    coordinate choice; results are invariant under it up to floating point.
    Provenance: assumption (a convention, not a physical claim)."""

    sigma_ground: float = 0.40
    """Per-axis standard deviation of the ground cloud at the reference
    integration window, before amplifier noise is added. Provenance:
    assumption."""

    sigma_excited: float = 0.40
    """Same for the excited cloud. Kept separately configurable because real
    excited-state clouds are usually the wider of the two; the default keeps
    them equal so that asymmetry is never introduced silently.
    Provenance: assumption."""

    amplifier_noise_sigma: float = 0.15
    """Amplifier/ADC noise added in quadrature to each cloud's own width. This
    is a single lumped term, NOT a JPA/TWPA gain-and-noise-temperature model.
    Provenance: assumption."""

    integration_ns: int = 800
    """Readout integration window. Set equal to the 800 ns window already used
    by ``budget.measured_packet_bytes`` so this repository does not state two
    different readout windows in two places. Provenance: assumption."""

    reference_integration_ns: int = 800
    """Window at which ``sigma_ground``/``sigma_excited``/``amplifier_noise_sigma``
    are quoted. Integrated white noise falls as 1/sqrt(T), so the effective
    sigma is scaled by ``sqrt(reference / integration)``. The 1/sqrt(T) *shape*
    is standard for matched filtering of white noise; the reference constant is
    definitional. Provenance: assumption (the shape is standard, the constants
    are not measured)."""

    adc_bits: int = 10
    """Uniform quantizer resolution applied to I and Q independently. 0 (or
    negative) disables quantization entirely, which is the kill switch used to
    show what the quantizer costs. Provenance: assumption - a real cryogenic
    ADC part number should replace it."""

    adc_full_scale: float = 4.0
    """Quantizer range is [-adc_full_scale, +adc_full_scale] per axis. Samples
    beyond it CLIP rather than wrap, and the clipped fraction is reported: a
    gain drift large enough to saturate the converter is a real failure mode
    and must not look like ordinary noise. Provenance: assumption."""

    adc_sample_rate_gsps: float = 1.0
    """Sample rate used only by ``compression_report`` to size a raw IQ window.
    Provenance: assumption."""

    confidence_bits: int = 3
    """Bits per shot spent on the confidence bucket in the compressed uplink,
    matching the 2 bits/qubit/cycle readout payload assumed in
    ``budget.LinkBudgetConfig`` to within one bit. Provenance: assumption."""

    prepared_state_error_rate: float = 0.0
    """Probability that the cloud actually drawn is the OPPOSITE of the prepared
    label. This is a purely statistical relabelling term that produces an
    irreducible error floor no amount of centroid re-estimation can remove.

    IT IS NOT A T1/DECAY MODEL AND MUST NOT BE READ AS ONE. There is no time
    evolution here; the flip is drawn once per shot from a fixed probability.
    It exists so the calibration loop can be tested against a floor it genuinely
    cannot fix. Defaults to 0.0 so it never inflates an error rate silently.
    Provenance: assumption."""


@dataclass(frozen=True)
class DriftConfig:
    """Slow drift applied across a shot sequence.

    Gain and phase drift move the clouds *without changing their separation to
    noise ratio much*, so a stale discriminator misclassifies while a
    re-estimated one recovers. ``sigma_growth_per_shot`` is deliberately the
    opposite case: it destroys SNR, and recentring cannot bring that back. Both
    are needed, because a calibration loop tested only against recoverable drift
    is a loop that has never been watched failing.

    Provenance of every rate: ``assumption``. Real drift rates depend on the
    cryostat, the amplifier bias and the room, and none were measured.
    """

    gain_drift_per_shot: float = 0.0
    """Fractional change in overall IQ gain per shot, applied about the IQ
    origin. Negative is attenuation. Provenance: assumption."""

    phase_drift_rad_per_shot: float = 0.0
    """Rotation of the IQ plane per shot, in radians. Provenance: assumption."""

    sigma_growth_per_shot: float = 0.0
    """Fractional growth of every cloud width per shot. Provenance: assumption."""

    onset_shot: int = 0
    """Absolute shot index before which no drift is applied."""


NO_DRIFT = DriftConfig()


@dataclass(frozen=True)
class MultiplexConfig:
    """N qubits read out through tones sharing one feedline.

    Two penalties, kept separate so their relative size is visible rather than
    assumed:

    1. **Power sharing.** The feedline, the amplifier and the ADC have one
       shared linear range, so the model holds TOTAL drive amplitude fixed and
       gives each tone ``1/sqrt(N)`` of the power. Cloud separation scales with
       tone amplitude, so separation falls as ``1/sqrt(N)``. This premise is an
       assumption and it dominates the result - see ``share_power``.

    2. **Spectral crowding.** Tones are spaced evenly across
       ``feedline_span_hz``; each pair contributes a Lorentzian overlap
       ``1/(1 + (df/linewidth)^2)`` to an extra noise variance. The Lorentzian
       shape is the same one ``waveform._crosstalk_score`` uses, on purpose, so
       this repository does not state two different shapes for "how fast does
       coupling fall off with detuning". The linewidth constant is an
       assumption, not a fit.

    Setting ``share_power = False`` removes penalty 1 and leaves penalty 2, which
    is how the artifact demonstrates which term is actually carrying the N
    dependence. That demonstration matters: if the answer is "penalty 1", then
    the crowding model is decoration and the result is the premise restated.
    """

    qubits: int = 8
    feedline_span_hz: int = 400_000_000
    """Usable readout band on the shared feedline. Provenance: assumption."""

    resonator_linewidth_hz: int = 2_000_000
    """Characteristic width of the overlap roll-off between two readout tones.
    Provenance: assumption. No measured resonator linewidth is claimed."""

    crowding_noise_coefficient: float = 1.0
    """Converts summed Lorentzian overlap into added noise variance, as a
    fraction of the single-tone variance. Provenance: assumption. 0 disables
    the crowding penalty."""

    share_power: bool = True
    """Whether the fixed-total-power premise applies. False isolates crowding."""


@dataclass(frozen=True)
class CalibrationConfig:
    """Trigger, budget and hard safety bounds for the calibration loop.

    ``max_centroid_shift`` implements the AI-safety boundary from
    ``docs/plan/04-readout-dsp-ai.md``: the estimator may PROPOSE any correction, and a
    bound outside the estimator decides whether it is allowed to be applied. A
    proposal beyond the bound is rejected and logged, and the loop then reports
    ``failed`` rather than quietly applying a smaller version of it.
    """

    fidelity_floor: float = 0.97
    """Assignment fidelity below which calibration is triggered. Provenance:
    assumption."""

    recovery_target: float = 0.95
    """Fidelity at or above which a post-calibration measurement counts as
    recovered. Deliberately below ``fidelity_floor``: demanding that recovery
    reach the trigger threshold would make every SNR loss look like a
    calibration failure. Provenance: assumption."""

    calibration_shots: int = 400
    """Labelled shots per calibration round. Provenance: assumption."""

    max_rounds: int = 3
    """Rounds before the loop gives up. Extra rounds only reduce centroid
    ESTIMATION noise; they cannot recover lost SNR, so a large value here buys
    very little and the loop says so in its reason string."""

    max_centroid_shift: float = 1.5
    """Hard bound (a.u.) on how far either centroid may be moved in one applied
    update. Provenance: assumption."""


# Every configurable constant, tagged. ``tests/test_readout.py`` asserts this
# covers every field of every config dataclass, so a new constant cannot be
# added without a provenance tag.
READOUT_PROVENANCE: Dict[str, str] = {
    "ReadoutConfig.carrier_offset_i": "assumption",
    "ReadoutConfig.carrier_offset_q": "assumption",
    "ReadoutConfig.cloud_separation": "assumption",
    "ReadoutConfig.cloud_angle_rad": "assumption",
    "ReadoutConfig.sigma_ground": "assumption",
    "ReadoutConfig.sigma_excited": "assumption",
    "ReadoutConfig.amplifier_noise_sigma": "assumption",
    "ReadoutConfig.integration_ns": "assumption",
    "ReadoutConfig.reference_integration_ns": "assumption",
    "ReadoutConfig.adc_bits": "assumption",
    "ReadoutConfig.adc_full_scale": "assumption",
    "ReadoutConfig.adc_sample_rate_gsps": "assumption",
    "ReadoutConfig.confidence_bits": "assumption",
    "ReadoutConfig.prepared_state_error_rate": "assumption",
    "DriftConfig.gain_drift_per_shot": "assumption",
    "DriftConfig.phase_drift_rad_per_shot": "assumption",
    "DriftConfig.sigma_growth_per_shot": "assumption",
    "DriftConfig.onset_shot": "assumption",
    "MultiplexConfig.qubits": "assumption",
    "MultiplexConfig.feedline_span_hz": "assumption",
    "MultiplexConfig.resonator_linewidth_hz": "assumption",
    "MultiplexConfig.crowding_noise_coefficient": "assumption",
    "MultiplexConfig.share_power": "assumption",
    "CalibrationConfig.fidelity_floor": "assumption",
    "CalibrationConfig.recovery_target": "assumption",
    "CalibrationConfig.calibration_shots": "assumption",
    "CalibrationConfig.max_rounds": "assumption",
    "CalibrationConfig.max_centroid_shift": "assumption",
    "set_param_packet_bytes": "measured",
}


# ---------------------------------------------------------------------------
# Geometry and noise
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class IQPoint:
    """One point in the IQ plane, in arbitrary units."""

    i: float
    q: float

    def distance_to(self, other: "IQPoint") -> float:
        return math.hypot(self.i - other.i, self.q - other.q)


@dataclass(frozen=True)
class Shot:
    """One readout shot.

    ``prepared`` is the label the experiment intended, and is what every metric
    grades against. ``drawn`` is the cloud the point actually came from, which
    differs from ``prepared`` only when ``prepared_state_error_rate`` fires.
    Keeping both visible is the difference between an error floor a calibration
    loop could fix and one it cannot.
    """

    index: int
    prepared: int
    drawn: int
    i: float
    q: float
    clipped: bool

    @property
    def point(self) -> IQPoint:
        return IQPoint(self.i, self.q)


def state_centers(config: ReadoutConfig) -> Tuple[IQPoint, IQPoint]:
    """Ideal (undrifted) cloud centres for the ground and excited states."""

    ground = IQPoint(config.carrier_offset_i, config.carrier_offset_q)
    excited = IQPoint(
        config.carrier_offset_i + config.cloud_separation * math.cos(config.cloud_angle_rad),
        config.carrier_offset_q + config.cloud_separation * math.sin(config.cloud_angle_rad),
    )
    return ground, excited


def integration_noise_scale(config: ReadoutConfig) -> float:
    """Sigma scaling from the integration window: ``sqrt(T_ref / T)``.

    Standard 1/sqrt(T) white-noise integration. A non-positive window is a
    configuration error rather than an infinite-SNR result, so it raises.
    """

    if config.integration_ns <= 0:
        raise ValueError("integration_ns must be positive")
    if config.reference_integration_ns <= 0:
        raise ValueError("reference_integration_ns must be positive")
    return math.sqrt(config.reference_integration_ns / float(config.integration_ns))


def effective_sigma(config: ReadoutConfig, state: int) -> float:
    """Per-axis sigma for *state* after amplifier noise and integration scaling."""

    if state not in (0, 1):
        raise ValueError("state must be 0 or 1")
    cloud = config.sigma_ground if state == 0 else config.sigma_excited
    combined = math.hypot(cloud, config.amplifier_noise_sigma)
    return combined * integration_noise_scale(config)


def drift_state(drift: Optional[DriftConfig], shot_index: int) -> Tuple[float, float, float]:
    """Return ``(gain, phase_rad, sigma_scale)`` at an absolute shot index.

    Gain and sigma scale are clamped at 0: a negative gain or a negative width
    is not a drifted readout, it is a broken model, and silently producing one
    would put nonsense downstream of a plausible-looking config.
    """

    if drift is None:
        return 1.0, 0.0, 1.0
    elapsed = max(0, shot_index - drift.onset_shot)
    gain = max(0.0, 1.0 + drift.gain_drift_per_shot * elapsed)
    phase = drift.phase_drift_rad_per_shot * elapsed
    sigma_scale = max(0.0, 1.0 + drift.sigma_growth_per_shot * elapsed)
    return gain, phase, sigma_scale


def apply_drift(point: IQPoint, gain: float, phase: float) -> IQPoint:
    """Scale about the IQ origin and rotate by *phase*."""

    cos_p = math.cos(phase)
    sin_p = math.sin(phase)
    return IQPoint(
        gain * (point.i * cos_p - point.q * sin_p),
        gain * (point.i * sin_p + point.q * cos_p),
    )


def quantize(value: float, config: ReadoutConfig) -> Tuple[float, bool]:
    """Uniform mid-tread quantization with saturation.

    Returns ``(quantized_value, clipped)``. ``adc_bits <= 0`` passes the value
    through untouched, which is the kill switch for this whole effect.
    """

    if config.adc_bits <= 0:
        return value, False
    if config.adc_full_scale <= 0:
        raise ValueError("adc_full_scale must be positive when adc_bits > 0")
    levels = 2 ** config.adc_bits
    step = 2.0 * config.adc_full_scale / levels
    clipped = False
    bounded = value
    if bounded > config.adc_full_scale:
        bounded = config.adc_full_scale
        clipped = True
    elif bounded < -config.adc_full_scale:
        bounded = -config.adc_full_scale
        clipped = True
    return round(bounded / step) * step, clipped


def simulate_shots(
    config: ReadoutConfig,
    shots: int,
    seed: int,
    *,
    drift: Optional[DriftConfig] = None,
    shot_offset: int = 0,
    prepared_sequence: Optional[Sequence[int]] = None,
) -> List[Shot]:
    """Draw *shots* readout shots.

    The default prepared sequence alternates 0, 1, 0, 1, ... - a balanced
    calibration-style sequence, not a workload. It is deterministic on purpose:
    a randomly drawn label sequence would make the per-state shot counts wobble
    with the seed and turn every per-state error rate into a slightly different
    denominator.

    ``shot_offset`` is the absolute index of the first shot, so a monitoring
    window can be sampled at a point where drift has already accumulated
    without simulating every shot before it.

    Determinism: uses ``random.Random(seed).normalvariate``. ``normalvariate``
    rather than ``gauss`` because ``gauss`` caches a spare deviate between
    calls, which couples the I and Q draws of consecutive shots through hidden
    state - harmless here but a needless obstacle to reasoning about the
    sequence.
    """

    if shots < 0:
        raise ValueError("shots must be non-negative")
    rng = random.Random(seed)
    ground, excited = state_centers(config)
    centers = (ground, excited)
    base_sigma = (effective_sigma(config, 0), effective_sigma(config, 1))
    flip_rate = config.prepared_state_error_rate

    out: List[Shot] = []
    for n in range(shots):
        index = shot_offset + n
        if prepared_sequence is not None:
            prepared = int(prepared_sequence[n % len(prepared_sequence)])
        else:
            prepared = n % 2
        drawn = prepared
        if flip_rate > 0.0 and rng.random() < flip_rate:
            drawn = 1 - prepared
        gain, phase, sigma_scale = drift_state(drift, index)
        sigma = base_sigma[drawn] * sigma_scale
        center = centers[drawn]
        raw = IQPoint(
            center.i + (rng.normalvariate(0.0, sigma) if sigma > 0 else 0.0),
            center.q + (rng.normalvariate(0.0, sigma) if sigma > 0 else 0.0),
        )
        moved = apply_drift(raw, gain, phase)
        qi, clip_i = quantize(moved.i, config)
        qq, clip_q = quantize(moved.q, config)
        out.append(
            Shot(
                index=index,
                prepared=prepared,
                drawn=drawn,
                i=qi,
                q=qq,
                clipped=clip_i or clip_q,
            )
        )
    return out


# ---------------------------------------------------------------------------
# Discrimination
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Discriminator:
    """Nearest-centroid discriminator over two clouds.

    For exactly two centroids this is identical to a threshold on the scalar
    projection onto the line joining them, with the threshold at the midpoint -
    so "threshold classifier" and "nearest centroid" are the same object here
    and the module does not pretend to offer two.

    It is NOT the Bayes-optimal boundary when the two clouds have different
    widths: the optimal threshold then sits away from the midpoint. That is
    stated rather than fixed, because the midpoint rule is what a real threshold
    discriminator does and ``analytic_assignment_fidelity`` is derived for the
    same rule, so the analytic prediction and the Monte Carlo measurement stay
    comparable.

    ``confidence_sigma`` only scales the reported confidence; it never changes a
    decision.
    """

    ground_center: IQPoint
    excited_center: IQPoint
    confidence_sigma: float

    def __post_init__(self) -> None:
        if self.ground_center.distance_to(self.excited_center) <= 0.0:
            raise ValueError("discriminator centroids must not coincide")
        if self.confidence_sigma <= 0.0:
            raise ValueError("confidence_sigma must be positive")

    @property
    def separation(self) -> float:
        return self.ground_center.distance_to(self.excited_center)

    def project(self, point: IQPoint) -> float:
        """Scalar coordinate along the ground -> excited axis, origin at ground."""

        dx = self.excited_center.i - self.ground_center.i
        dy = self.excited_center.q - self.ground_center.q
        norm = math.hypot(dx, dy)
        return ((point.i - self.ground_center.i) * dx + (point.q - self.ground_center.q) * dy) / norm

    @property
    def threshold(self) -> float:
        return self.separation / 2.0

    def classify(self, point: IQPoint) -> Tuple[int, float]:
        """Return ``(assigned_state, confidence)``.

        Ties (a point exactly on the threshold, reachable after quantization)
        resolve to the ground state. Deterministic by choice; the alternative -
        a coin flip - would break byte-identical reproduction for no benefit.

        CONFIDENCE IS A PROXY, NOT A POSTERIOR. It is a logistic function of the
        distance from the threshold in units of ``confidence_sigma``, so it is
        monotone in margin and bounded to [0.5, 1.0], and that is all it is. It
        is not calibrated against the observed error rate; ``ClassificationReport``
        reports ``confidence_gap`` (mean confidence minus accuracy) precisely so
        the size of that miscalibration stays visible instead of being implied
        away.
        """

        margin = self.project(point) - self.threshold
        assigned = 1 if margin > 0.0 else 0
        scaled = abs(margin) / self.confidence_sigma
        # Clamp before exp: a far-out point must not raise OverflowError.
        scaled = min(scaled, 50.0)
        confidence = 1.0 / (1.0 + math.exp(-2.0 * scaled))
        return assigned, confidence

    def to_dict(self) -> Dict[str, Any]:
        return {
            "ground_center": [self.ground_center.i, self.ground_center.q],
            "excited_center": [self.excited_center.i, self.excited_center.q],
            "confidence_sigma": self.confidence_sigma,
            "separation": self.separation,
        }


def ideal_discriminator(config: ReadoutConfig) -> Discriminator:
    """Discriminator placed at the config's undrifted centres."""

    ground, excited = state_centers(config)
    sigma = 0.5 * (effective_sigma(config, 0) + effective_sigma(config, 1))
    return Discriminator(ground_center=ground, excited_center=excited, confidence_sigma=sigma)


def estimate_discriminator(shots: Sequence[Shot]) -> Optional[Discriminator]:
    """Re-estimate centroids from LABELLED calibration shots.

    Returns ``None`` - not a degenerate discriminator - when the shots cannot
    support an estimate: fewer than two shots of either prepared state, or two
    estimated centroids that land on top of each other. The caller must treat
    that as INCONCLUSIVE. Returning a discriminator built from one state, or
    from a zero-length axis, would hand back a confident object built on
    nothing, which is the failure this repository keeps finding.
    """

    ground_i: List[float] = []
    ground_q: List[float] = []
    excited_i: List[float] = []
    excited_q: List[float] = []
    for shot in shots:
        if shot.prepared == 0:
            ground_i.append(shot.i)
            ground_q.append(shot.q)
        else:
            excited_i.append(shot.i)
            excited_q.append(shot.q)
    if len(ground_i) < 2 or len(excited_i) < 2:
        return None

    ground = IQPoint(statistics.fmean(ground_i), statistics.fmean(ground_q))
    excited = IQPoint(statistics.fmean(excited_i), statistics.fmean(excited_q))
    if ground.distance_to(excited) <= 0.0:
        return None

    # Sigma is estimated along the discrimination axis, which is the only
    # direction the decision depends on.
    axis_dx = excited.i - ground.i
    axis_dy = excited.q - ground.q
    norm = math.hypot(axis_dx, axis_dy)
    projections_g = [((i - ground.i) * axis_dx + (q - ground.q) * axis_dy) / norm for i, q in zip(ground_i, ground_q)]
    projections_e = [((i - ground.i) * axis_dx + (q - ground.q) * axis_dy) / norm for i, q in zip(excited_i, excited_q)]
    spread = 0.5 * (statistics.pstdev(projections_g) + statistics.pstdev(projections_e))
    if spread <= 0.0:
        # Degenerate but not fatal: fall back to a tiny positive sigma so the
        # confidence proxy stays defined. Decisions are unaffected.
        spread = 1e-9
    return Discriminator(ground_center=ground, excited_center=excited, confidence_sigma=spread)


@dataclass(frozen=True)
class ClassificationReport:
    """Outcome of running a discriminator over a batch of shots.

    ``assignment_fidelity`` uses the common definition
    ``1 - (P(1|0) + P(0|1)) / 2``. It is stated here rather than cited because
    it is a definition, not a measured value - and it differs from ``accuracy``
    whenever the two prepared states are not equally represented.

    Both are ``None`` when a state is missing from the batch. A "fidelity"
    computed from one prepared state is not a fidelity, and reporting 1.0 for a
    batch that never tested the excited state is exactly the inconclusive-read-
    as-pass failure this module is written to avoid.
    """

    shots: int
    prepared_counts: Tuple[int, int]
    confusion: Tuple[Tuple[int, int], Tuple[int, int]]
    accuracy: Optional[float]
    assignment_fidelity: Optional[float]
    error_rate_ground: Optional[float]
    error_rate_excited: Optional[float]
    mean_confidence: Optional[float]
    confidence_gap: Optional[float]
    clipped_fraction: float
    sufficient: bool

    def to_dict(self) -> Dict[str, Any]:
        return {
            "shots": self.shots,
            "prepared_counts": list(self.prepared_counts),
            "confusion": [list(row) for row in self.confusion],
            "accuracy": self.accuracy,
            "assignment_fidelity": self.assignment_fidelity,
            "error_rate_ground": self.error_rate_ground,
            "error_rate_excited": self.error_rate_excited,
            "mean_confidence": self.mean_confidence,
            "confidence_gap": self.confidence_gap,
            "clipped_fraction": self.clipped_fraction,
            "sufficient": self.sufficient,
        }


def classify_shots(discriminator: Discriminator, shots: Sequence[Shot]) -> ClassificationReport:
    """Classify every shot and summarize. Rows of the confusion matrix are
    indexed by PREPARED state, columns by ASSIGNED state, so each row sums to
    the number of shots prepared in that state and the whole matrix sums to
    ``shots``."""

    confusion = [[0, 0], [0, 0]]
    confidences: List[float] = []
    correct = 0
    clipped = 0
    for shot in shots:
        assigned, confidence = discriminator.classify(shot.point)
        confusion[shot.prepared][assigned] += 1
        confidences.append(confidence)
        if assigned == shot.prepared:
            correct += 1
        if shot.clipped:
            clipped += 1

    total = len(shots)
    n_ground = confusion[0][0] + confusion[0][1]
    n_excited = confusion[1][0] + confusion[1][1]
    err_g = confusion[0][1] / n_ground if n_ground else None
    err_e = confusion[1][0] / n_excited if n_excited else None
    sufficient = n_ground > 0 and n_excited > 0
    fidelity = 1.0 - 0.5 * (err_g + err_e) if (err_g is not None and err_e is not None) else None
    accuracy = correct / total if total else None
    mean_conf = statistics.fmean(confidences) if confidences else None
    gap = (mean_conf - accuracy) if (mean_conf is not None and accuracy is not None) else None

    return ClassificationReport(
        shots=total,
        prepared_counts=(n_ground, n_excited),
        confusion=((confusion[0][0], confusion[0][1]), (confusion[1][0], confusion[1][1])),
        accuracy=accuracy,
        assignment_fidelity=fidelity,
        error_rate_ground=err_g,
        error_rate_excited=err_e,
        mean_confidence=mean_conf,
        confidence_gap=gap,
        clipped_fraction=(clipped / total) if total else 0.0,
        sufficient=sufficient,
    )


def analytic_assignment_fidelity(separation: float, sigma_ground: float, sigma_excited: float) -> Dict[str, float]:
    """Closed-form fidelity for the SAME midpoint rule the classifier applies.

    This is an INDEPENDENT RECOMPUTE of the Monte Carlo result, not a second
    model: with Gaussian clouds and a midpoint threshold the error rate is
    ``0.5 * erfc(d / (2 * sigma * sqrt(2)))`` per state, computed here from
    ``math.erfc`` with no sampling at all. ``tests/test_readout.py`` checks the
    two agree inside the binomial standard error, which is what catches a
    simulator bug that a self-consistent simulator could never catch.

    It is only valid where the simulation is un-drifted, un-quantized and has no
    label-flip floor. Those cases are excluded in the test rather than fudged
    with a tolerance.
    """

    if separation < 0:
        raise ValueError("separation must be non-negative")

    # math.erfc is libm, not IEEE754-mandated to be correctly rounded, so its
    # last bit can differ between platforms (measured: Windows vs the ubuntu-latest
    # CI runner disagreed in the 17th significant digit). Rounded to 12 decimal
    # places, which is still ~6 orders of magnitude finer than anything else this
    # model reports, so the committed artifact reproduces byte-identically across
    # platforms without losing any precision this repository actually uses.
    def tail(sigma: float) -> float:
        if sigma <= 0:
            return 0.0 if separation > 0 else 0.5
        return round(0.5 * math.erfc((separation / 2.0) / (sigma * math.sqrt(2.0))), 12)

    err_g = tail(sigma_ground)
    err_e = tail(sigma_excited)
    return {
        "error_rate_ground": err_g,
        "error_rate_excited": err_e,
        "assignment_fidelity": round(1.0 - 0.5 * (err_g + err_e), 12),
        "snr": (separation / sigma_ground) if sigma_ground > 0 else float("inf"),
    }


def measure_fidelity(
    config: ReadoutConfig,
    shots: int,
    seed: int,
    *,
    discriminator: Optional[Discriminator] = None,
    drift: Optional[DriftConfig] = None,
    shot_offset: int = 0,
) -> ClassificationReport:
    """Convenience: simulate then classify with the ideal discriminator."""

    disc = discriminator or ideal_discriminator(config)
    sample = simulate_shots(config, shots, seed, drift=drift, shot_offset=shot_offset)
    return classify_shots(disc, sample)


# ---------------------------------------------------------------------------
# Calibration loop
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class CalibrationOutcome:
    """Result of one calibration attempt.

    ``status`` is one of ``CALIBRATION_STATUSES``:

    - ``nominal``      - fidelity never fell below the trigger; nothing was done.
    - ``recovered``    - post-calibration fidelity reached the target AND the
                         improvement is larger than the measurement can confuse
                         with noise.
    - ``inconclusive`` - the loop could not determine whether it helped: either
                         the calibration shots could not support an estimate, or
                         the improvement is inside the resolution of the
                         verification measurement. NOT a success.
    - ``failed``       - post-calibration fidelity did not reach the target, or a
                         required correction was refused by the safety bound.
    """

    status: str
    triggered: bool
    baseline_fidelity: Optional[float]
    degraded_fidelity: Optional[float]
    recovered_fidelity: Optional[float]
    rounds_used: int
    applied_updates: int
    rejected_updates: Tuple[str, ...]
    set_param_packets: int
    set_param_bytes: int
    resolution_limit: Optional[float]
    reason: str

    def to_dict(self) -> Dict[str, Any]:
        return {
            "status": self.status,
            "triggered": self.triggered,
            "baseline_fidelity": self.baseline_fidelity,
            "degraded_fidelity": self.degraded_fidelity,
            "recovered_fidelity": self.recovered_fidelity,
            "rounds_used": self.rounds_used,
            "applied_updates": self.applied_updates,
            "rejected_updates": list(self.rejected_updates),
            "set_param_packets": self.set_param_packets,
            "set_param_bytes": self.set_param_bytes,
            "resolution_limit": self.resolution_limit,
            "reason": self.reason,
        }


def fidelity_standard_error(report: ClassificationReport) -> Optional[float]:
    """Binomial standard error of ``assignment_fidelity``.

    A measured error rate of exactly zero has zero binomial variance, which
    would claim infinite resolution from a handful of shots. The rule-of-three
    style floor ``p_eff = max(p, 1/n)`` is applied instead, so a clean run on 10
    shots reports the resolution 10 shots actually buys.
    """

    if not report.sufficient or report.error_rate_ground is None or report.error_rate_excited is None:
        return None
    n_g, n_e = report.prepared_counts
    if n_g <= 0 or n_e <= 0:
        return None
    p_g = max(report.error_rate_ground, 1.0 / n_g)
    p_e = max(report.error_rate_excited, 1.0 / n_e)
    var = p_g * (1.0 - p_g) / n_g + p_e * (1.0 - p_e) / n_e
    return 0.5 * math.sqrt(var)


def calibration_set_param_packets(
    discriminator: Discriminator,
    *,
    sequence_id: int,
    execute_tick: int,
    target: str = "Q0",
) -> List[Packet]:
    """Real OPQCP SET_PARAM packets carrying an applied centroid correction.

    Provenance of the resulting byte count: ``measured`` - it comes from this
    repository's own encoder, exactly as ``budget.measured_packet_bytes`` does,
    not from an assumed packet size.
    """

    values = [
        ("readout_centroid_i0", discriminator.ground_center.i),
        ("readout_centroid_q0", discriminator.ground_center.q),
        ("readout_centroid_i1", discriminator.excited_center.i),
        ("readout_centroid_q1", discriminator.excited_center.q),
    ]
    packets: List[Packet] = []
    for offset, (parameter, value) in enumerate(values):
        packets.append(
            make_set_param(
                tile_id=SET_PARAM_TILE_ID,
                channel_group=SET_PARAM_CHANNEL_GROUP,
                sequence_id=sequence_id + offset,
                execute_tick=execute_tick + offset,
                target=target,
                parameter=parameter,
                value=round(value, SET_PARAM_VALUE_DECIMALS),
            )
        )
    return packets


def run_calibration_loop(
    config: ReadoutConfig,
    drift: Optional[DriftConfig],
    calibration: Optional[CalibrationConfig] = None,
    *,
    seed: int = 20260814,
    monitor_shots: int = 400,
    drift_shot_offset: int = 4000,
) -> CalibrationOutcome:
    """Detect degraded fidelity, re-estimate centroids, and report honestly.

    Sequence:

    1. Baseline window, no drift, ideal discriminator -> ``baseline_fidelity``.
    2. Monitor window at absolute shot ``drift_shot_offset``, drift applied,
       still using the STALE discriminator -> ``degraded_fidelity``.
    3. If that is at or above ``fidelity_floor``: ``nominal``, nothing applied.
    4. Otherwise, up to ``max_rounds`` rounds of: take labelled calibration
       shots at the same drift point, re-estimate centroids, check the proposed
       move against ``max_centroid_shift``, apply, re-verify.

    What this loop can and cannot fix, stated because a loop that always
    succeeds measures nothing:

    - gain/phase drift MOVES the clouds -> recentring recovers it;
    - width growth, power loss and the label-flip floor DESTROY SNR ->
      recentring cannot recover them, and the loop reports ``failed``;
    - a correction larger than the safety bound is REFUSED, and the loop then
      reports ``failed`` rather than applying a smaller version of a correction
      it was not allowed to make.

    The trigger in step 3 is a plain comparison and is NOT significance tested -
    acting on a suspected degradation is the safe direction. The recovery claim
    in step 4 IS significance tested against the verification measurement's own
    resolution, because that is the claim that could be wrong in the dangerous
    direction.
    """

    cal = calibration or CalibrationConfig()
    stale = ideal_discriminator(config)

    baseline = classify_shots(stale, simulate_shots(config, monitor_shots, seed, drift=None, shot_offset=0))
    degraded = classify_shots(
        stale,
        simulate_shots(config, monitor_shots, seed + 1, drift=drift, shot_offset=drift_shot_offset),
    )

    if not degraded.sufficient or degraded.assignment_fidelity is None:
        return CalibrationOutcome(
            status="inconclusive",
            triggered=False,
            baseline_fidelity=baseline.assignment_fidelity,
            degraded_fidelity=None,
            recovered_fidelity=None,
            rounds_used=0,
            applied_updates=0,
            rejected_updates=(),
            set_param_packets=0,
            set_param_bytes=0,
            resolution_limit=None,
            reason="monitor window did not exercise both prepared states; fidelity is undefined, not perfect",
        )

    if degraded.assignment_fidelity >= cal.fidelity_floor:
        return CalibrationOutcome(
            status="nominal",
            triggered=False,
            baseline_fidelity=baseline.assignment_fidelity,
            degraded_fidelity=degraded.assignment_fidelity,
            recovered_fidelity=None,
            rounds_used=0,
            applied_updates=0,
            rejected_updates=(),
            set_param_packets=0,
            set_param_bytes=0,
            resolution_limit=None,
            reason=(
                f"fidelity {degraded.assignment_fidelity:.4f} at or above floor "
                f"{cal.fidelity_floor:.4f}; no correction attempted"
            ),
        )

    current = stale
    rejected: List[str] = []
    applied = 0
    packets_sent = 0
    packet_bytes = 0
    verified: Optional[ClassificationReport] = None
    rounds_used = 0
    inconclusive_reason: Optional[str] = None

    for round_index in range(max(0, cal.max_rounds)):
        rounds_used = round_index + 1
        cal_shots = simulate_shots(
            config,
            cal.calibration_shots,
            seed + 100 + round_index,
            drift=drift,
            shot_offset=drift_shot_offset,
        )
        proposed = estimate_discriminator(cal_shots)
        if proposed is None:
            inconclusive_reason = (
                f"round {rounds_used}: {cal.calibration_shots} calibration shot(s) could not support a "
                "centroid estimate (a prepared state had fewer than 2 shots)"
            )
            break

        shift = max(
            proposed.ground_center.distance_to(current.ground_center),
            proposed.excited_center.distance_to(current.excited_center),
        )
        if shift > cal.max_centroid_shift:
            rejected.append(
                f"round {rounds_used}: proposed centroid move {shift:.4f} a.u. exceeds safety bound "
                f"{cal.max_centroid_shift:.4f} a.u.; update refused"
            )
            break

        current = proposed
        applied += 1
        packets = calibration_set_param_packets(
            current, sequence_id=1000 + 10 * round_index, execute_tick=200_000 + 100 * round_index
        )
        packets_sent += len(packets)
        packet_bytes += sum(len(packet.encode()) for packet in packets)

        verified = classify_shots(
            current,
            simulate_shots(
                config,
                monitor_shots,
                seed + 500 + round_index,
                drift=drift,
                shot_offset=drift_shot_offset,
            ),
        )
        if verified.assignment_fidelity is not None and verified.assignment_fidelity >= cal.recovery_target:
            break

    se_before = fidelity_standard_error(degraded)
    se_after = fidelity_standard_error(verified) if verified is not None else None
    resolution = (
        2.0 * math.sqrt((se_before or 0.0) ** 2 + (se_after or 0.0) ** 2)
        if (se_before is not None and se_after is not None)
        else None
    )
    recovered_fidelity = verified.assignment_fidelity if verified is not None else None

    if inconclusive_reason is not None:
        status = "inconclusive"
        reason = inconclusive_reason
    elif rejected:
        status = "failed"
        reason = rejected[-1] + " - the loop refused the correction rather than applying a partial one"
    elif recovered_fidelity is None:
        status = "inconclusive"
        reason = "no verification measurement was produced"
    elif recovered_fidelity < cal.recovery_target:
        status = "failed"
        reason = (
            f"fidelity {recovered_fidelity:.4f} after {applied} applied update(s) is still below the "
            f"recovery target {cal.recovery_target:.4f}; recentring cannot restore lost separation-to-noise"
        )
    elif resolution is not None and (recovered_fidelity - degraded.assignment_fidelity) < resolution:
        status = "inconclusive"
        reason = (
            f"fidelity moved {recovered_fidelity - degraded.assignment_fidelity:+.4f}, inside the "
            f"{resolution:.4f} resolution of a {monitor_shots}-shot verification; cannot claim recovery"
        )
    else:
        status = "recovered"
        reason = (
            f"fidelity {degraded.assignment_fidelity:.4f} -> {recovered_fidelity:.4f} after {applied} "
            f"applied update(s), improvement above the {resolution:.4f} measurement resolution"
        )

    return CalibrationOutcome(
        status=status,
        triggered=True,
        baseline_fidelity=baseline.assignment_fidelity,
        degraded_fidelity=degraded.assignment_fidelity,
        recovered_fidelity=recovered_fidelity,
        rounds_used=rounds_used,
        applied_updates=applied,
        rejected_updates=tuple(rejected),
        set_param_packets=packets_sent,
        set_param_bytes=packet_bytes,
        resolution_limit=resolution,
        reason=reason,
    )


# ---------------------------------------------------------------------------
# Frequency-multiplexed readout
# ---------------------------------------------------------------------------


def tone_frequencies(mux: MultiplexConfig) -> List[float]:
    """Evenly spaced readout tones across the feedline span."""

    if mux.qubits <= 0:
        raise ValueError("qubits must be positive")
    if mux.qubits == 1:
        return [0.0]
    spacing = mux.feedline_span_hz / float(mux.qubits - 1)
    return [k * spacing for k in range(mux.qubits)]


def crowding_scores(mux: MultiplexConfig) -> List[float]:
    """Summed Lorentzian overlap on each tone from every other tone.

    Same shape as ``waveform._crosstalk_score``'s detuning suppression:
    ``1 / (1 + (df / linewidth)^2)``. Screening heuristic, not a coupled-mode
    calculation - it ignores the actual resonator response, the amplifier's
    intermodulation behaviour, and every frequency-dependent property of the
    feedline itself.
    """

    freqs = tone_frequencies(mux)
    linewidth = float(mux.resonator_linewidth_hz)
    if linewidth <= 0:
        return [0.0 for _ in freqs]
    scores: List[float] = []
    for i, fi in enumerate(freqs):
        total = 0.0
        for j, fj in enumerate(freqs):
            if i == j:
                continue
            ratio = (fi - fj) / linewidth
            total += 1.0 / (1.0 + ratio * ratio)
        scores.append(total)
    return scores


def multiplexed_readout(
    config: ReadoutConfig,
    mux: MultiplexConfig,
    *,
    seed: int = 20260814,
    shots_per_qubit: int = 500,
) -> Dict[str, Any]:
    """Per-qubit readout quality for N tones sharing one feedline.

    Each qubit gets its own ``ReadoutConfig`` with separation scaled by the
    power-sharing factor and sigma inflated by its crowding score, then the same
    Monte Carlo and the same analytic recompute as the single-qubit path.
    """

    freqs = tone_frequencies(mux)
    crowding = crowding_scores(mux)
    power_scale = (1.0 / math.sqrt(mux.qubits)) if mux.share_power else 1.0

    rows: List[Dict[str, Any]] = []
    for index, (freq, crowd) in enumerate(zip(freqs, crowding)):
        noise_factor = math.sqrt(1.0 + max(0.0, mux.crowding_noise_coefficient) * crowd)
        per_qubit = ReadoutConfig(
            carrier_offset_i=config.carrier_offset_i * power_scale,
            carrier_offset_q=config.carrier_offset_q * power_scale,
            cloud_separation=config.cloud_separation * power_scale,
            cloud_angle_rad=config.cloud_angle_rad,
            sigma_ground=config.sigma_ground * noise_factor,
            sigma_excited=config.sigma_excited * noise_factor,
            amplifier_noise_sigma=config.amplifier_noise_sigma * noise_factor,
            integration_ns=config.integration_ns,
            reference_integration_ns=config.reference_integration_ns,
            adc_bits=config.adc_bits,
            adc_full_scale=config.adc_full_scale,
            adc_sample_rate_gsps=config.adc_sample_rate_gsps,
            confidence_bits=config.confidence_bits,
            prepared_state_error_rate=config.prepared_state_error_rate,
        )
        report = measure_fidelity(per_qubit, shots_per_qubit, seed + index)
        analytic = analytic_assignment_fidelity(
            per_qubit.cloud_separation,
            effective_sigma(per_qubit, 0),
            effective_sigma(per_qubit, 1),
        )
        rows.append(
            {
                "qubit": index,
                "tone_offset_hz": freq,
                "crowding_score": crowd,
                "effective_separation": per_qubit.cloud_separation,
                "effective_sigma": effective_sigma(per_qubit, 0),
                "snr": analytic["snr"],
                "analytic_assignment_fidelity": analytic["assignment_fidelity"],
                "measured_assignment_fidelity": report.assignment_fidelity,
                "clipped_fraction": report.clipped_fraction,
            }
        )

    measured = [row["measured_assignment_fidelity"] for row in rows if row["measured_assignment_fidelity"] is not None]
    analytic_all = [row["analytic_assignment_fidelity"] for row in rows]
    spacing = (mux.feedline_span_hz / float(mux.qubits - 1)) if mux.qubits > 1 else float(mux.feedline_span_hz)
    return {
        "config": asdict(mux),
        "tone_spacing_hz": spacing,
        "power_scale": power_scale,
        "shots_per_qubit": shots_per_qubit,
        "rows": rows,
        "mean_measured_assignment_fidelity": statistics.fmean(measured) if measured else None,
        "mean_analytic_assignment_fidelity": statistics.fmean(analytic_all) if analytic_all else None,
        "worst_measured_assignment_fidelity": min(measured) if measured else None,
        "max_crowding_score": max(crowding) if crowding else 0.0,
    }


# ---------------------------------------------------------------------------
# Uplink compression
# ---------------------------------------------------------------------------


def compression_report(config: ReadoutConfig, *, debug_raw_fraction: float = 0.0) -> Dict[str, Any]:
    """Raw IQ window versus classified result, per shot.

    PAYLOAD ONLY. Packet framing, CRC and HMAC are not counted here - they are
    already modelled in ``budget.py``, and counting them twice would be the
    double-count bug that budget's grounding pass already found once. The ratio
    below is therefore an UPPER BOUND on the real uplink saving.

    ``debug_raw_fraction`` is the fraction of shots that still ship a raw IQ
    window for debugging, which is what the plan document's debug mode costs.
    """

    if not 0.0 <= debug_raw_fraction <= 1.0:
        raise ValueError("debug_raw_fraction must be in [0, 1]")
    samples = max(1, int(round(config.integration_ns * config.adc_sample_rate_gsps)))
    bits_per_sample = 2 * max(1, config.adc_bits)  # I and Q
    raw_bits = samples * bits_per_sample
    compressed_bits = 1 + max(0, config.confidence_bits)
    mixed_bits = (1.0 - debug_raw_fraction) * compressed_bits + debug_raw_fraction * raw_bits
    return {
        "samples_per_window": samples,
        "raw_bits_per_shot": raw_bits,
        "compressed_bits_per_shot": compressed_bits,
        "compression_ratio": raw_bits / compressed_bits,
        "debug_raw_fraction": debug_raw_fraction,
        "mixed_bits_per_shot": mixed_bits,
        "mixed_compression_ratio": raw_bits / mixed_bits if mixed_bits > 0 else None,
    }


# ---------------------------------------------------------------------------
# Example scenarios
# ---------------------------------------------------------------------------


def example_readout_config() -> ReadoutConfig:
    """Default single-qubit readout: separation 2.0 a.u. against ~0.43 sigma."""

    return ReadoutConfig()


def example_poor_snr_config() -> ReadoutConfig:
    """Clouds that genuinely overlap. The model must report this as bad.

    Separation 0.30 against a combined sigma of ~0.85 is not a marginal readout,
    it is two clouds sitting on top of each other, and any fidelity above ~0.6
    out of this config would mean the discriminator is measuring something other
    than the data.
    """

    return ReadoutConfig(cloud_separation=0.30, sigma_ground=0.80, sigma_excited=0.80)


def example_recoverable_drift() -> DriftConfig:
    """Gain attenuation plus phase rotation - the clouds MOVE, so recentring works.

    The magnitude is set by the DEFAULT safety bound, not by taste. At the
    loop's ``drift_shot_offset`` these rates move a centroid about 1.42 a.u.,
    inside ``CalibrationConfig.max_centroid_shift`` (1.5 a.u.), so the loop is
    permitted to apply the correction and reaches ``recovered``.

    An earlier version of this example used ``-5.0e-5`` / ``1.5e-4``, which
    moves a centroid 1.78 a.u. and is REFUSED by the default bound. That made
    the shipped defaults self-contradictory: the module's own "recoverable"
    example could only ever report ``failed``, so the ``recovered`` branch was
    unreachable without overriding a safety constant. Those rates are still
    available as ``example_oversize_drift`` - see that function for why the two
    cases must not be collapsed.
    """

    return DriftConfig(
        gain_drift_per_shot=-4.0e-5,
        phase_drift_rad_per_shot=1.2e-4,
        sigma_growth_per_shot=0.0,
        onset_shot=0,
    )


def example_oversize_drift() -> DriftConfig:
    """Physically recoverable drift that the safety bound refuses anyway.

    The distinction this exists to preserve: ``example_unrecoverable_drift``
    fails because recentring is the wrong tool for lost SNR - no bound would
    save it. This one fails because the correction, though it would work, is
    larger than the loop is ALLOWED to apply unsupervised. Both report
    ``failed``, and conflating them would hide the fact that one is a physics
    limit and the other is a policy limit that an operator could lift.
    """

    return DriftConfig(
        gain_drift_per_shot=-5.0e-5,
        phase_drift_rad_per_shot=1.5e-4,
        sigma_growth_per_shot=0.0,
        onset_shot=0,
    )


def example_unrecoverable_drift() -> DriftConfig:
    """Cloud widths grow while the centres barely move.

    Recentring is exactly the wrong tool for this and the loop has to say so.
    This is the negative control for the calibration loop: without it, a loop
    that always returns ``recovered`` would look identical to a working one.
    """

    return DriftConfig(
        gain_drift_per_shot=0.0,
        phase_drift_rad_per_shot=0.0,
        sigma_growth_per_shot=6.0e-4,
        onset_shot=0,
    )


# ---------------------------------------------------------------------------
# Artifacts
# ---------------------------------------------------------------------------


def _fmt(value: Optional[float], digits: int = 4) -> str:
    if value is None:
        return "n/a"
    return f"{value:.{digits}f}"


def write_readout_artifacts(run_dir: Path) -> Dict[str, Any]:
    """Run the Phase 5 scenarios and write ``metrics.json`` + ``summary.md``.

    Deterministic: every seed is fixed and nothing timestamped is written, so
    two runs produce byte-identical files. ``tests/test_readout.py`` asserts
    that rather than assuming it.
    """

    run_dir.mkdir(parents=True, exist_ok=True)
    base_config = example_readout_config()
    shots = 8_000

    # --- baseline discrimination ------------------------------------------
    baseline_report = measure_fidelity(base_config, shots, seed=101)
    baseline_analytic = analytic_assignment_fidelity(
        base_config.cloud_separation,
        effective_sigma(base_config, 0),
        effective_sigma(base_config, 1),
    )

    # Same geometry with the quantizer switched off, so the ADC's contribution
    # is a measured delta rather than an assertion.
    unquantized = ReadoutConfig(adc_bits=0)
    unquantized_report = measure_fidelity(unquantized, shots, seed=101)

    # --- negative control: overlapping clouds -----------------------------
    poor_config = example_poor_snr_config()
    poor_report = measure_fidelity(poor_config, shots, seed=202)
    poor_analytic = analytic_assignment_fidelity(
        poor_config.cloud_separation,
        effective_sigma(poor_config, 0),
        effective_sigma(poor_config, 1),
    )

    # --- SNR sweep ---------------------------------------------------------
    snr_rows: List[Dict[str, Any]] = []
    for separation in (0.25, 0.5, 1.0, 1.5, 2.0, 3.0):
        cfg = ReadoutConfig(cloud_separation=separation)
        report = measure_fidelity(cfg, 4_000, seed=303)
        analytic = analytic_assignment_fidelity(separation, effective_sigma(cfg, 0), effective_sigma(cfg, 1))
        snr_rows.append(
            {
                "cloud_separation": separation,
                "sigma": effective_sigma(cfg, 0),
                "snr": analytic["snr"],
                "analytic_assignment_fidelity": analytic["assignment_fidelity"],
                "measured_assignment_fidelity": report.assignment_fidelity,
                "mean_confidence": report.mean_confidence,
                "confidence_gap": report.confidence_gap,
            }
        )

    # --- calibration scenarios --------------------------------------------
    calibration_cfg = CalibrationConfig()
    scenarios = {
        "no_drift": run_calibration_loop(base_config, NO_DRIFT, calibration_cfg, seed=404),
        "recoverable_drift": run_calibration_loop(
            base_config, example_recoverable_drift(), calibration_cfg, seed=505
        ),
        "unrecoverable_width_growth": run_calibration_loop(
            base_config, example_unrecoverable_drift(), calibration_cfg, seed=606
        ),
        "oversize_drift_refused_at_default_bound": run_calibration_loop(
            base_config, example_oversize_drift(), calibration_cfg, seed=707
        ),
        "safety_bound_refuses_correction": run_calibration_loop(
            base_config,
            example_recoverable_drift(),
            CalibrationConfig(max_centroid_shift=0.05),
            seed=707,
        ),
        "too_few_calibration_shots": run_calibration_loop(
            base_config,
            example_recoverable_drift(),
            CalibrationConfig(calibration_shots=1),
            seed=808,
        ),
    }

    # --- multiplexed crowding sweep ---------------------------------------
    mux_rows: List[Dict[str, Any]] = []
    for qubits in (1, 2, 4, 8, 16, 32, 64):
        shared = multiplexed_readout(
            base_config, MultiplexConfig(qubits=qubits), seed=909, shots_per_qubit=400
        )
        crowding_only = multiplexed_readout(
            base_config,
            MultiplexConfig(qubits=qubits, share_power=False),
            seed=909,
            shots_per_qubit=400,
        )
        mux_rows.append(
            {
                "qubits": qubits,
                "tone_spacing_hz": shared["tone_spacing_hz"],
                "max_crowding_score": shared["max_crowding_score"],
                "mean_fidelity_shared_power": shared["mean_measured_assignment_fidelity"],
                "worst_fidelity_shared_power": shared["worst_measured_assignment_fidelity"],
                "mean_fidelity_crowding_only": crowding_only["mean_measured_assignment_fidelity"],
            }
        )

    result: Dict[str, Any] = {
        "provenance": {
            "measured": (
                "SET_PARAM packet bytes, encoded by this repository's protocol.py; "
                "every fidelity number, which is a measured property of the simulated clouds"
            ),
            "literature": "none - no literature value is claimed by this module",
            "vendor": "none - no ADC, amplifier or resonator part number is used",
            "assumption": (
                "every cloud-geometry, noise, drift, crowding and calibration constant; "
                "see READOUT_PROVENANCE for the per-field tags"
            ),
            "fields": dict(sorted(READOUT_PROVENANCE.items())),
        },
        "baseline": {
            "config": asdict(base_config),
            "shots": shots,
            "report": baseline_report.to_dict(),
            "analytic": baseline_analytic,
            "analytic_minus_measured": (
                baseline_analytic["assignment_fidelity"] - baseline_report.assignment_fidelity
                if baseline_report.assignment_fidelity is not None
                else None
            ),
            "unquantized_report": unquantized_report.to_dict(),
        },
        "negative_control_overlapping_clouds": {
            "config": asdict(poor_config),
            "report": poor_report.to_dict(),
            "analytic": poor_analytic,
        },
        "snr_sweep": snr_rows,
        "calibration": {name: outcome.to_dict() for name, outcome in scenarios.items()},
        "multiplex_sweep": mux_rows,
        "compression": {
            "normal_mode": compression_report(base_config),
            "debug_mode_10pct_raw": compression_report(base_config, debug_raw_fraction=0.10),
        },
        "claim_boundary": (
            "Statistical model of IQ discrimination, NOT a simulation of quantum measurement. "
            "No qubit state, no resonator, no amplifier chain, no decoherence and no measurement "
            "back-action appear anywhere in this module. Every cloud-geometry, noise, drift and "
            "crowding constant is an assumption in arbitrary units; only the ratio separation/sigma "
            "carries meaning, and no fidelity here predicts hardware performance."
        ),
    }

    (run_dir / "metrics.json").write_text(
        json.dumps(result, indent=2, sort_keys=True), encoding="utf-8", newline="\n"
    )

    lines = [
        "# Phase 5 Readout Discrimination and Calibration Loop",
        "",
        "Every number below is produced by this run. Read the claim boundary at the",
        "end first: this is a statistical model of IQ discrimination and nothing else.",
        "",
        "## Baseline discrimination",
        "",
        f"- shots: {shots} (balanced, {baseline_report.prepared_counts[0]} ground / "
        f"{baseline_report.prepared_counts[1]} excited)",
        f"- assignment fidelity: {_fmt(baseline_report.assignment_fidelity)} "
        f"(analytic recompute {_fmt(baseline_analytic['assignment_fidelity'])})",
        f"- accuracy: {_fmt(baseline_report.accuracy)}",
        f"- error rate given ground: {_fmt(baseline_report.error_rate_ground)}",
        f"- error rate given excited: {_fmt(baseline_report.error_rate_excited)}",
        f"- SNR (separation / sigma): {_fmt(baseline_analytic['snr'], 3)}",
        f"- mean confidence: {_fmt(baseline_report.mean_confidence)} "
        f"(minus accuracy: {_fmt(baseline_report.confidence_gap)})",
        f"- clipped fraction: {_fmt(baseline_report.clipped_fraction, 6)}",
        f"- same geometry with the quantizer off (`adc_bits = 0`): "
        f"{_fmt(unquantized_report.assignment_fidelity)}",
        "",
        "Confusion matrix, rows = prepared state, columns = assigned state:",
        "",
        "| prepared | assigned 0 | assigned 1 | row total |",
        "|---|---:|---:|---:|",
    ]
    for state, row in enumerate(baseline_report.confusion):
        lines.append(f"| {state} | {row[0]} | {row[1]} | {row[0] + row[1]} |")

    lines.extend(
        [
            "",
            "The analytic column is an independent recompute (`math.erfc`, no sampling) of",
            "the same midpoint rule the classifier applies, so a disagreement between the two",
            "columns is a bug in one of them rather than a modelling choice.",
            "",
            "## Negative control: overlapping clouds",
            "",
            "This configuration is deliberately bad. A model that cannot report a bad readout",
            "as bad cannot report a good one as good.",
            "",
            f"- separation {poor_config.cloud_separation} a.u. against sigma "
            f"{effective_sigma(poor_config, 0):.4f} a.u. (SNR {poor_analytic['snr']:.3f})",
            f"- assignment fidelity: **{_fmt(poor_report.assignment_fidelity)}** "
            f"(analytic {_fmt(poor_analytic['assignment_fidelity'])})",
            f"- mean confidence: {_fmt(poor_report.mean_confidence)}, i.e. the confidence proxy is "
            f"{_fmt(poor_report.confidence_gap)} above the accuracy it claims to describe",
            "",
            "## Fidelity versus cloud separation",
            "",
            "| separation (a.u.) | sigma | SNR | analytic fidelity | measured fidelity | mean confidence |",
            "|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for row in snr_rows:
        lines.append(
            f"| {row['cloud_separation']:.2f} | {row['sigma']:.4f} | {row['snr']:.3f} | "
            f"{_fmt(row['analytic_assignment_fidelity'])} | {_fmt(row['measured_assignment_fidelity'])} | "
            f"{_fmt(row['mean_confidence'])} |"
        )

    lines.extend(
        [
            "",
            "## Calibration loop",
            "",
            "`nominal` means nothing was wrong. `inconclusive` means the loop could not tell",
            "whether it helped - it is NOT a success, and it is reported separately for that",
            "reason. `failed` means it could not recover, or was refused permission to try.",
            "",
            "| scenario | status | baseline | degraded | after | rounds | applied | rejected |",
            "|---|---|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for name, outcome in scenarios.items():
        lines.append(
            f"| {name} | **{outcome.status}** | {_fmt(outcome.baseline_fidelity)} | "
            f"{_fmt(outcome.degraded_fidelity)} | {_fmt(outcome.recovered_fidelity)} | "
            f"{outcome.rounds_used} | {outcome.applied_updates} | {len(outcome.rejected_updates)} |"
        )
    lines.append("")
    for name, outcome in scenarios.items():
        lines.append(f"- `{name}`: {outcome.reason}")
        for rejection in outcome.rejected_updates:
            lines.append(f"  - safety: {rejection}")
    lines.extend(
        [
            "",
            "Applied corrections are emitted as real OPQCP `SET_PARAM` packets, so their wire",
            "cost is measured by this repository's own encoder rather than assumed: "
            f"{scenarios['recoverable_drift'].set_param_packets} packets / "
            f"{scenarios['recoverable_drift'].set_param_bytes} bytes in the recoverable scenario.",
            "",
            "## Frequency-multiplexed crowding",
            "",
            "N tones share one feedline. `shared power` applies the fixed-total-power premise",
            "(separation falls as 1/sqrt(N)); `crowding only` switches that premise off and",
            "leaves the spectral-overlap penalty alone.",
            "",
            "| qubits | tone spacing (MHz) | max crowding | mean fidelity, shared power | worst | mean fidelity, crowding only |",
            "|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for row in mux_rows:
        lines.append(
            f"| {row['qubits']} | {row['tone_spacing_hz'] / 1e6:.2f} | {row['max_crowding_score']:.4f} | "
            f"{_fmt(row['mean_fidelity_shared_power'])} | {_fmt(row['worst_fidelity_shared_power'])} | "
            f"{_fmt(row['mean_fidelity_crowding_only'])} |"
        )

    compression = result["compression"]["normal_mode"]
    debug = result["compression"]["debug_mode_10pct_raw"]
    lines.extend(
        [
            "",
            "Compare the last two columns before quoting anything from this table. Where they",
            "differ only slightly, the N dependence is coming from the fixed-total-power",
            "premise - an assumption - and not from the crowding model.",
            "",
            "## Uplink compression",
            "",
            f"- raw IQ window: {compression['samples_per_window']} samples, "
            f"{compression['raw_bits_per_shot']} bits/shot",
            f"- classified result: {compression['compressed_bits_per_shot']} bits/shot "
            f"(1 state bit + {base_config.confidence_bits} confidence bits)",
            f"- ratio: {compression['compression_ratio']:.1f}x",
            f"- debug mode, 10 percent of shots shipping raw IQ: "
            f"{debug['mixed_compression_ratio']:.1f}x",
            "",
            "Payload only. Packet framing, CRC and HMAC are counted in `budget.py` and are",
            "deliberately not counted again here, so this ratio is an UPPER BOUND on the real",
            "uplink saving.",
            "",
            "## Claim boundary",
            "",
            result["claim_boundary"],
            "",
            "Specifically:",
            "",
            "- The two clouds are an ASSUMED geometry in arbitrary units. Absolute fidelities",
            "  here describe that geometry, not any hardware.",
            "- `assignment_fidelity` is `1 - (P(1|0) + P(0|1))/2` over simulated draws. It is a",
            "  property of a model, and it is reported as `null` rather than as a number",
            "  whenever a prepared state was not exercised.",
            "- Confidence is a PROXY: a logistic function of the distance from the decision",
            "  threshold. It is monotone in margin and is not a calibrated posterior; the",
            "  `mean confidence minus accuracy` column above is how far off it is.",
            "- `prepared_state_error_rate` is a statistical label flip that creates an",
            "  irreducible error floor. It is NOT a T1, decoherence or measurement-induced",
            "  transition model, and must not be read as one.",
            "- The crowding model is a screening heuristic with the same Lorentzian shape used",
            "  by `waveform.py`. It ignores the resonator response, amplifier intermodulation",
            "  and every frequency-dependent property of the feedline.",
            "- The calibration loop re-estimates centroids from LABELLED shots. It cannot fix a",
            "  loss of separation-to-noise, and it reports `failed` when asked to, which is the",
            "  only reason its `recovered` verdicts mean anything.",
        ]
    )
    (run_dir / "summary.md").write_text("\n".join(lines), encoding="utf-8", newline="\n")
    return result
