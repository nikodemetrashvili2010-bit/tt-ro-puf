# Picking the third arm, 27 August 2026

`chip/G2_CRITERIA.json` is the rule, `chip/G2_DECISION.json` the result,
`chip/g2_decision.py` works it out. The rule was frozen before either option
went through it:

    c4e3d3049d0e99b21974bf77413c83a7da90a3a5c18a61bafad5079757a62c77

**Decision: Arm C, sixteen rings placed by hand from one template.** The tile
stays 2x2. The other option was a load ladder, rings with a known extra
capacitance on each.

## The limits

| | limit | |
|---|---|---|
| H1 | share of the free row area | 75% or less |
| H2 | tiles | 4 or less |
| H3 | oscillators in Arms A and B | 32, unchanged |
| H4 | oscillators in the new arm | 8 or more |
| H5 | new input pins | 1 or less |
| H6 | working days to build | 5 or less |

Fifteen configurations went through. All twelve single arms fit, building both
arms does not:

| option | area, um2 | of free area | days | |
|---|---:|---:|---:|---|
| Arm C, 16 rings, mean density | 4716.2 | 27.30% | 4 | fits |
| ladder, 16 rungs | 2594.0 | 15.02% | 2 | fits |
| both, loosest | 8942.1 | 51.77% | 6 | out on H6 |

The other twelve are in the JSON. So the limits did not decide it, the
preference order did, and that starts with research value.

## Why Arm C

Arms A and B compare the automated flow with a hard macro. They can't say
whether the problem is automated placement as such or only free placement. Arm
C separates the two. If hand placement is enough, the fix costs nothing. If
not, the macro is needed, and that is a stronger result.

The ladder would confirm a slope SPICE already gives, 4.94 MHz per fF. It is
smaller, faster to build and safer. The flow has no supported way to place
sixteen identical rings, so Arm C could have failed.

## When to give up

Set before the first build: every Arm C ring has the same width, height and row
span, their densities agree within 0.02, and Arms A and B don't change. Two
failed builds meant going back to the ladder.
