# Contributing to ColdLink-Q

The most valuable contribution to this project is **a number with a source
behind it**. The second most valuable is **a demonstration that one of ours is
wrong**. Code is welcome and is a distant third, because the code here is not
the hard part — the constants are.

---

## Setup

There isn't one.

```bash
git clone https://github.com/abuzaro21/ColdLink-Q.git
cd ColdLink-Q
python -m unittest discover tests    # 258 tests, a few seconds
python examples/run_benchmarks.py    # regenerates everything, audits the paper
```

Python 3.10 or newer. No dependencies, no virtualenv, no build step. If you find
yourself needing to install something, that is a design question to raise in an
issue before it is a pull request — see "The zero-dependency rule" below.

---

## The four things this project will not do

These are not style preferences. Each one is a failure this repository has
already made once and now guards against.

### 1. A number without provenance

Every constant carries a tag: `measured`, `literature`, `vendor`,
`literature_upper_bound`, or `assumption`. The tag is not decoration — it
determines how a result derived from that constant may be described.

An `assumption` is engineering judgement with no source. That is a legitimate
thing to have, and roughly half the constants here are one. What is not
legitimate is a constant whose tag claims more than its evidence supports. If
you add a constant, tag it honestly; if you cannot cite anything, `assumption`
is the correct answer and nobody will object to it.

### 2. Collapsing "could not determine" into "passed"

`None` is not zero. "Inconclusive" is not "fine". A fidelity computed from a
batch that only ever tested one prepared state is not a fidelity, and reporting
it as 1.0 is worse than reporting nothing.

You will see this pattern throughout: `assignment_fidelity` is `None` rather
than perfect when a state is missing; the candidate screen returns
`NOT_REFUTED` and never "feasible"; the calibration loop has a fourth status
called `inconclusive` that exists purely so a failed estimate cannot read as a
successful one. Preserve it.

### 3. Tuning a constant until a test passes

If a test fails after your change, exactly three things can be true: the change
is wrong, the test's expectation was wrong, or the result genuinely moved and
the documents need updating. Adjusting an input until the output looks right is
none of those, and it is undetectable afterwards.

A worked example is in the history. `readout.py`'s own "recoverable drift"
example needed a 1.78 a.u. correction against a 1.50 a.u. safety bound, so the
`recovered` branch was unreachable with shipped defaults. The safety bound was
**not** raised to fix it — a safety constant tuned to a desired outcome stops
being a safety constant. The example was moved inside the bound instead, and the
oversize case kept as its own scenario.

### 4. A checker nobody has watched fail

A test that has only ever passed proves that two values were compared, not that
the comparison discriminates. Several tests here exist solely as negative
controls: they corrupt the paper on purpose, feed the fidelity cross-check a
deliberately wrong closed form, or run the HTML report against an empty
directory, and assert the failure is caught.

If you add a check, add the case that breaks it.

---

## What to contribute, in order of value

### A measurement

**The single most valuable contribution to this repository is a 4 K SRAM power
figure isolated from surrounding logic.** It decides the cache-placement
disagreement in section 6 of the paper, no published source contains it, and the
current bound (≤ 0.5 mW/KB) is derived from a 14 nm AWG's total digital power —
which also covers a state machine, a datapath and a serializer, measured at
DAC-rate clocking a macro cache never approaches.

Use the **Measurement contribution** issue template. It asks for the boundary of
what was measured, the temperature, the process node, and the conditions,
because a number without those is not usable as a replacement for one that has
them.

### A challenge to an assumption

Section 4.2 of `docs/paper-draft.md` lists the constants we could not ground.
`macro_cache_bytes_per_qubit`, `fixed_control_mw`, `thermal_margin`,
`max_fibers` and `lanes_per_fiber` are all still judgement calls. Challenging one
is expected, not adversarial.

Before filing, run the sensitivity analysis — the model already reports which
constants decide a verdict and which are inert. A challenge to a constant that
changes nothing is still worth recording, but say so, because it saves the next
person the same investigation.

Use the **Assumption challenge** template.

### A falsification

If you can show a result here is wrong — not "optimistic", wrong — that is the
best possible outcome for the project and it will be recorded as such, in the
document, with your name on it. Two of the paper's own headline corrections
started that way against earlier versions of this code.

### Code

Welcome, with the constraints below.

---

## The zero-dependency rule

`src/coldlinkq/` imports nothing outside the Python standard library, and a test
asserts this from the actual import graph (parsed with `ast`, after a regex
version of the same check once reported the word `labelled` from a docstring as
a dependency).

This is deliberate and load-bearing. The audience for this repository is people
who want to check a number, and "pip install a scientific stack, then resolve a
version conflict" is a barrier between them and doing so. `numpy` would make
several things faster and none of them clearer.

If you genuinely need a dependency, open an issue first and make the case. It is
not a closed door, but it is a door.

---

## House style

Follow the surrounding code — that is the real rule; the rest is description.

- `from __future__ import annotations`, frozen dataclasses, explicit types.
- Files are written with `encoding="utf-8", newline="\n"`. Generated output is
  ASCII-only.
- Two-line SPDX header on every `.py` file, before the module docstring:
  ```python
  # Copyright 2026 Ibrahem Marwani
  # SPDX-License-Identifier: Apache-2.0
  ```
  A test lists any file missing one. Comments are not statements, so `__doc__`
  survives being preceded by them.
- **Docstrings explain why, and record what was tried and rejected.** This is the
  most distinctive thing about the codebase and it is intentional. When a
  function's docstring says a rule was demoted to advisory, or that an approach
  was measured and abandoned, that is a decision someone would otherwise re-make.
  Say what a thing does *not* do as readily as what it does.
- Tests are `unittest`, one file per module, named as sentences.

---

## Before opening a pull request

```bash
python -m unittest discover tests
python examples/run_benchmarks.py    # must exit 0
git status runs/                     # must be clean, or explain why it moved
```

That last check matters. `runs/` is committed so a reader can verify the paper
without executing anything, and CI asserts a fresh run reproduces it byte for
byte. If your change moves a number, commit the regenerated artifacts **and say
which number moved in the PR** — the template has a table for it.

If your change adds tests or a module, the paper's repo-facts table in section 3
will go stale and the audit will fail on it. That is the mechanism working, not
a bug: update the count.

---

## Scope

This project is a protocol, a simulator, and a budget model. It is not going to
grow into a control-system framework, and the architecture it models is prior
art that somebody else owns (US 12,079,690 B2, Rigetti).

Things that are in scope: better grounding for existing constants, additional
falsifiers, protocol correctness, honest reporting of what is not modelled.

Things that are out of scope: claiming architectural novelty, hardware control,
anything that would require a dependency to justify itself, and any change that
makes a result look better without making it more defensible.

---

## Conduct

`CODE_OF_CONDUCT.md`. Short version: argue with the numbers, not the person.

## Licence

Contributions are licensed under Apache-2.0 (see `LICENSE`). By contributing you
confirm you have the right to do so. Section 4(b) requires modified files to
carry a notice of change — the pull request template is how that record gets
made, which is why it asks what moved.
