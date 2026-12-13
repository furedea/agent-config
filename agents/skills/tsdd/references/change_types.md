# Change-Type Evidence

Concrete cases of the discipline in [TSDD](../SKILL.md#tdd-operating-discipline); the requirement source stays
independent of the planned fix.

## Bug fix

A bug is a gap between required and actual behavior, so Red applies.

1. Reproduce in the real environment, not only a unit test. If it does not reproduce, synthesize the trigger or
    instrument until it does.
2. Narrow the cause with runtime evidence, ruling out hypotheses. A guard that "might help" is a hypothesis, not a
    fix; ship the smallest change the evidence justifies.
3. Write a failing automated reproduction and watch it fail for the expected reason. Skip it only when no automated
    reproduction can be built; then report and record the manual steps and results.
4. Fix, then run the same reproduction: the original reproduction and the test now pass.
5. Report and record the failing output (before) and passing output (after), verbatim.

## Refactoring

Behavior stays; structure changes — no contract gap, so use the Green-baseline path.

1. Pin current behavior first with a characterization, snapshot, or golden test. Type checks and lint are not a pin;
    without coverage, write the pin before moving structure.
2. Move in small behavior-preserving steps, each keeping the pin green; migrate every caller, then delete the old API
    in the same change — no shim or parallel old/new path. Check renames against strings, prose, and back-references.
3. Report and record behavior unchanged on the real artifact (diffed old/new outputs or a replayed baseline). Split
    out any bug or missing feature found on the way; do not fold it in.

## Performance

1. Capture a baseline and vet it with `measurement-evidence`.
2. Plan the fix from the profile and bottleneck, not from reading the source.
3. Apply the fix.
4. Re-measure under the same conditions and vet with `measurement-evidence`.
5. Report and record before/after numbers with conditions.
