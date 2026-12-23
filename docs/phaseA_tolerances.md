# When a pair is too close to score, 18 August 2026

`extraction/TOLERANCES.json`, frozen before anything was predicted with it.
`extraction/check_tolerances.py` reads it and refuses to pass if the hash
moves:

    7f61955a03f2c43331ff4a36c6bca1235af598eec96c3740de246919960408c2

**The mismatch in it is wrong.** It uses 0.062% a ring. The right number is
0.345%, 5.6 times more, found on 19 December. The file stays as it was, and
[amendment 3](phaseG_prereg_amendment_3.md) says what that costs.

## From capacitance to frequency

On the baseline's sixteen Arm A rings frequency falls 5.1355 MHz per fF,
0.9331% of the mean (R² 0.9909, residual 0.166%). So 0.062% of frequency is
0.0664 fF, or 0.0940 fF for a pair. If a table has frequencies, those are used
and not this line.

## The checks

| id | check | rule |
|---|---|---|
| T1 | total extracted capacitance | within 5% of the SPEF |
| T2a | worst ring, after taking out the median error | 0.066 fF or less |
| T2b | all rings, rms | 0.033 fF or less |
| T2c | worst ring, relative | 1.0% or less |
| T3 | order of the rings | Spearman 0.98 or more |
| T4a | sign of a high-margin pair | no disagreement |
| T4b | which pairs are high-margin | exact match |
| T5 | rings with wrong cells or order | none |
| T6 | abstentions | named before the signs are read |
| T7 | overall scale | reported only |

- **T2a** is one ring's mismatch. An extraction error that size is no worse
  than what the bit already lives with
- **The line** is five pair sigmas, 0.6622 fF or 0.6179% of the mean. The pair
  sigma, 0.1324 fF, counts the mismatch and the allowed extraction error. Five
  is the smallest whole number that keeps the expected wrong signs over all 168
  pairs under 0.001
- **T3** follows from T2a. Only rings closer than 0.132 fF can swap, and the
  worst swap here gives 0.9824

On the baseline that scores six pairs and leaves out 2/3 and 4/5. Pair 12/13 is
only 11.7% over the line, so a small extraction error can drop it.

## If a number has to change

It becomes a new dated file and this one stays.
