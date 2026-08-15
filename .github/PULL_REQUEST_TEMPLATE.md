<!--
Apache-2.0 Section 4(b): if you modified files, the change has to be recorded.
Filling this in is that record, not paperwork on top of it.
-->

## What changed

<!-- One paragraph. What is different after this PR that was not true before. -->

## Why

<!-- If this fixes something, say what was broken and how you know. -->

## Did any number move?

<!--
Delete this section only if you are certain no artifact changed - `git status`
after `python examples/run_benchmarks.py` is the check, not memory.

If a number moved, state the before and after here. A silently changed constant
that shifts a published result is the single failure mode this repository is
built to prevent.
-->

| Number | Before | After | Why it moved |
|---|---:|---:|---|
|  |  |  |  |

## If you changed a constant

- [ ] Its provenance tag is still accurate (`measured` / `literature` / `vendor` / `literature_upper_bound` / `assumption`)
- [ ] If the tag changed, the evidence that earns the new tag is cited in the docstring
- [ ] `sensitivity_analysis` was re-run and I know whether this constant decides anything
- [ ] I did **not** tune a constant to make a test pass

That last one is not rhetorical. If a test fails after a change, the honest
outcomes are: the change is wrong, the test's expectation was wrong, or the
result genuinely moved and the documents need updating. Adjusting a constant
until the number comes out right is none of those.

## Checks

- [ ] `python -m unittest discover tests` passes
- [ ] `python examples/run_benchmarks.py` exits 0
- [ ] No new third-party dependency (the zero-dependency property is asserted by a test)
- [ ] Every new `.py` file carries the two-line SPDX header
- [ ] If I added a claim, it is falsifiable and its evidence pointer resolves

## What this PR does not do

<!--
Optional, and more useful than it sounds. Naming the adjacent thing you chose
not to do stops a reviewer from assuming it was missed.
-->
