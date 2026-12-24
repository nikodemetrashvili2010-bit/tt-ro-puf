# How Much of an RO-PUF Response Is Decided Before Fabrication?

Nikoloz Demetrashvili

Student researcher, Georgia. 24 December 2026

## Abstract

A ring-oscillator PUF gets its secret from small random differences between
chips. If a tool lays out the oscillators there is also a part that is not
random, because every oscillator gets different wires and they are the same on
all chips. For an open-source chip that layout is public. I made a PUF with 48
oscillators for a Tiny Tapeout SKY130 shuttle and checked in simulation how
many of its bits can be guessed from the public files. It is 7.39 out of 8 when
the tool does everything, 7.23 when I place the cells by hand, and 4.01, about
the same as guessing, when all oscillators are copies of one macro. My chips
are due in mid 2027. To see if reading the files works on silicon, I predicted
how an RO-PUF on an older shuttle behaves and then read one. All 430 sure
predictions that could be tested were right.

## 1. Introduction

A ring-oscillator PUF compares two oscillators that are designed to be the same
and gives out which one is faster [1]. That depends on random variation in the
transistors, so it should be different on every chip and nobody should know it
in advance. PUFs in general are covered in [12], [18] and [20].

With a normal digital flow the two oscillators are not really the same. The
router gives them different wires, and the one with more wire is slower on
every chip made from that mask. This has been known for a long time [2], [3].
People have tried to fix it with better placement [5], statistics [6] or a
different circuit [7], and layout has even been used on purpose to tune a ring
[17]. I look at it from the side of an attacker. On Tiny Tapeout the GDS, the
netlist and the extracted wires are public, so how many bits can somebody get
right just by downloading them?

The closest work I know is by Feiten et al. [19], who measured 38 identical
FPGAs and traced the differences back to routing and location. Patterns like
this do not always help an attacker. Wilde et al. compared neighbouring
oscillators and could not predict the bits better than their baseline [4].
Other attacks need the device, either its responses [8] or its emissions, and
one electromagnetic trace was enough for 94.2% of the bits in [16]. I did not
find anyone who tried it with only the layout files.

## 2. The chip

There are 48 oscillators on the chip (Fig. 1), each made of a NAND gate and 30
inverters from the SKY130 library [10]. They come in three arms of sixteen. Arm
A was placed and routed by OpenLane [9] like any other logic. In Arm C I placed
the cells by hand, the same way for all sixteen, and left only the wires to the
router. Arm B is one oscillator made into a macro and copied sixteen times,
wires included.

![Fig. 1. Layout of the chip. Arm B is on the left, Arm A in the large box, Arm C above and below it.](figures/paper_die.png)

One oscillator runs at a time and a counter counts its edges for 2048 clock
cycles. Ring 0 is compared with ring 1, 2 with 3 and so on, which gives eight
bits per arm. This is done outside the chip. Stopping a ring can cut its last
pulse short, and in simulation that costs one count at most, out of about
twenty thousand.

Some results below are from an earlier version that only had Arms A and B. I
call it the baseline.

## 3. Simulation

The flow writes the resistance and capacitance of every wire into a file. I
rebuilt each ring in ngspice with its own wires and took the frequency at 1.8 V
and 27 C. Without the wires all rings come out the same, so the differences are
from the layout.

Nearly all of it is capacitance. Fig. 2 has the 32 rings of an older layout and
Arm A of the baseline, and they fall on one line, about 4.9 MHz slower for
every extra fF. I fitted the line to the older layout only. The fastest and
slowest ring were 8.8% apart there and 5.53% in the baseline. I also ran the
baseline at nine placement densities and got anything from 4.19% to 6.99%.
Corner, supply and temperature change this very little.

![Fig. 2. Simulated frequency and extracted wire capacitance of each ring.](figures/paper_freq_cap.png)

The random part comes from mismatch. The Monte Carlo models of the PDK give
0.345% per ring from 40 runs, with a 95% interval of 0.283% to 0.443%. More
runs and a second method gave values from 0.237% to 0.438%, and the ranges in
Table 1 are for that. My drafts before 19 December had 0.062% here, which was a
mistake. I had divided by the square root of 31 because I thought ngspice gives
all transistors of one type the same random value. It made the layout look even
stronger than it is.

Jitter [13], [14] and the counter resolution are more than two hundred times
smaller than the mismatch. From -40 to 125 C the average frequency moves by
0.97%, which some designs correct for [15], but here no pair changes its sign.

## 4. Results

If the layout part of a difference is known, the best guess for the bit is its
sign. How often this is right depends on how large the difference is next to
the mismatch. Added up over the eight pairs it gives the last column of Table
1, where 4 is a coin flip on every bit. The entropy is how much of the eight
bits still changes from chip to chip.

Table 1. Results for the final chip. Spread is from the fastest to the slowest ring

| arm | spread | entropy left | bits guessed |
|:---|---:|---:|---:|
| A | 5.88% | 1.86 (1.50-2.19) | 7.39 (7.28-7.56) |
| B | 0.0033% | 8.00 | 4.01 |
| C | 2.19% | 3.00 (1.75-3.96) | 7.23 (6.92-7.61) |

In Arm A six of the eight pairs are guessed right on more than 98% of chips
(Fig. 3). Only 2/3 and 8/9 are open.

Placing the cells by hand did not help much. The spread of Arm C is less than
half of Arm A, but most pairs still differ by more than the mismatch, because
the router still gives them different wires. The macro does fix it. Its sixteen
copies are less than one count apart in simulation, and on silicon mismatch
will be what separates them.

![Fig. 3. How often each bit is guessed right. The dotted line is a coin flip.](figures/paper_bits.png)

The guess needs the files of the exact chip. Between the baseline and the final
version the cells of Arm A did not move, only the wires were routed again, and
two of the eight bits changed, from `01101000` to `11100000`. It does not need
a simulation though. On the baseline the wire capacitance of each ring already
explains 89.1% of the layout part, and 88.2% with a fit from the older layout.
The usual correction is to fit a smooth surface over the die [2]. Here that
makes it worse, by 13.3% for a plane and 20.0% for a quadratic.

## 5. Making it harder to guess

A macro is not always an option, so I tried two other things on the baseline,
where an attacker starts with 7.21 bits.

The first is to subtract the predicted layout part from every count. This
brings it down to 5.09, even if the attacker does the same subtraction. Five of
the eight bits change when it is turned on, so it has to be there before a key
is enrolled.

The second is to compare rings that have similar wires. Sixteen rings can be
paired in 2,027,025 ways and I went through all of them. The best pairing gives
5.27. Sorting the rings by speed and comparing neighbours is much simpler and
gives 5.38. The bits get a bit less stable, with 0.16 expected flips over
temperature and supply where it was 0.08. On the final chip, sorting by
capacitance works well for Arm C (7.23 to 5.27) and not so well for Arm A (7.39
to 6.72).

## 6. A chip that already exists

There is an RO-PUF on an older shuttle, TT07, with all its files public [11].
It has eight output bits and 256 challenges. Each half of the challenge picks
one ring out of sixteen, and two counters race. The counters run on the clock
of the chip though, and only look at whether the ring is high. The rings are
too fast for the gates in front of the counters, so in SPICE most counters see
a constant 1. Then both finish at the same moment and the output bit stays what
it was. For most challenges this PUF should give back its previous answer.

I archived the predictions first [21] and read one chip on 24 December 2026.
Every challenge was read with the bit at 1 before and at 0 before, as far as
that was possible. Three of the eight outputs hardly ever change, so most of
their predictions could not be tested. Of the rest, 415 were sure predictions
of a kept bit, and all of them were right. A PUF that compares speeds would get
every one of those wrong. There were also 15 sure predictions of a 1, all
right, and out of 697 less sure ones 633 were right.

Only the first ring of each sixteen does anything (Fig. 4). The other 225
challenges gave back the old byte in all 1055 reads. The wrong predictions all
come from six of these first rings, and for four of them I had said that the
signal dies in the last gates.

![Fig. 4. Predicted and measured behaviour of the TT07 PUF, for the five outputs that could be set both ways.](figures/paper_tt07.png)

This is one chip, and it tests how I read the files, not the frequencies of
Section 4.

## 7. Measuring my chips

For my own design this is still simulation, with eight bits per arm. Resampling
the pairs of the baseline gives anything from 6.33 to 7.92, so the second
decimal does not mean much. A second extraction tool, magic, disagrees on two
bits of Arm A.

The predictions were put in the repository before there were any chips. They
are `11100000` for Arm A and `11010110` for Arm C. I will only score pairs that
are more than 0.6179% apart and where both tools agree, which leaves five in
Arm A and three in Arm C. The 0.6179% is from before I found the mistake in the
mismatch. I left it, because by then I had already seen the predictions.

The mismatch gets measured first. If it is much larger than 0.345%, the bits
are mostly random and I was wrong. Then there are two tests on the first chip,
at 1.80 V and 25 C. Arm C should have a smaller standard deviation than Arm A,
0.36 of it according to the extraction. And the five bits of Arm A should be
right. Five right by luck happens once in 32 times, so with two tests it only
counts if the first one passes.

The design files, the predictions and all the data are in the repository.

https://github.com/nikodemetrashvili2010-bit/tt-ro-puf

## References

[1] G. E. Suh and S. Devadas, "Physical Unclonable Functions for Device
Authentication and Secret Key Generation," *Proceedings of the 44th ACM/IEEE
Design Automation Conference (DAC)*, pp. 9-14, 2007.
https://doi.org/10.1145/1278480.1278484

[2] A. Maiti and P. Schaumont, "Improved Ring Oscillator PUF: An
FPGA-Friendly Secure Primitive," *Journal of Cryptology*, vol. 24,
pp. 375-397, 2011. https://doi.org/10.1007/s00145-010-9088-4

[3] A. Maiti, J. Casarona, L. McHale, and P. Schaumont, "A Large Scale
Characterization of RO-PUF," *IEEE International Symposium on
Hardware-Oriented Security and Trust (HOST)*, pp. 66-71, 2010.
https://schaumont.dyn.wpi.edu/schaum/pdf/papers/2010hostm.pdf

[4] F. Wilde, M. Hiller, and M. Pehl, "Statistic-Based Security Analysis of
Ring Oscillator PUFs," *2014 International Symposium on Integrated Circuits
(ISIC)*, pp. 148-151, 2014. https://doi.org/10.1109/ISICIR.2014.7029528

[5] A. S. Chauhan, V. Sahula, and A. S. Mandal, "Novel Randomized Placement for FPGA
Based Robust ROPUF with Improved Uniqueness," *Journal of Electronic Testing*,
vol. 35, no. 5, pp. 581-601, 2019. https://doi.org/10.1007/s10836-019-05829-5

[6] K. A. Asha, L. E. Hsu, A. Patyal, and H.-M. Chen, "Improving the Quality
of FPGA RO-PUF by Principal Component Analysis (PCA)," *ACM Journal on
Emerging Technologies in Computing Systems*, vol. 17, no. 3, article 34,
2021. https://doi.org/10.1145/3442444

[7] W.-C. Wang, Z. Li, J. Skudlarek, M. Larouche, M. Chen, and P. Gupta,
"UNBIAS PUF: A Physical Implementation Bias Agnostic Strong PUF,"
arXiv:1703.10725, 2017. https://arxiv.org/abs/1703.10725

[8] J. Miskelly, C. Gu, Q. Ma, Y. Cui, W. Liu, and M. O'Neill, "Modelling Attack
Analysis of Configurable Ring Oscillator (CRO) PUF Designs," *2018 IEEE 23rd
International Conference on Digital Signal Processing (DSP)*, pp. 1-5, 2018.
https://doi.org/10.1109/ICDSP.2018.8631638

[9] M. Shalan and T. Edwards, "Building OpenLANE: A 130nm OpenROAD-based
Tapeout-Proven Flow," *2020 IEEE/ACM International Conference on Computer
Aided Design (ICCAD)*, article 110, pp. 1-6, 2020.
https://doi.org/10.1145/3400302.3415735

[10] SkyWater Technology and Google, "SkyWater Open Source PDK (SKY130)."
https://github.com/google/skywater-pdk

[11] litneet64, "RO-based Physically Unclonable Function in sky130
(TinyTapeout tt07)." https://github.com/litneet64/tt07-RO-based-PUF

[12] S. Katzenbeisser, U. Kocabas, V. Rožić, A.-R. Sadeghi, I. Verbauwhede,
and C. Wachsmann, "PUFs: Myth, Fact or Busted? A Security Evaluation of
Physically Unclonable Functions (PUFs) Cast in Silicon," *Cryptographic
Hardware and Embedded Systems (CHES 2012)*, LNCS 7428, pp. 283-301, 2012.
https://doi.org/10.1007/978-3-642-33027-8_17

[13] T. C. Weigandt, B. Kim, and P. R. Gray, "Analysis of Timing Jitter in CMOS
Ring Oscillators," *Proceedings of the IEEE International Symposium on Circuits
and Systems (ISCAS)*, vol. 4, pp. 27-30, 1994.
https://doi.org/10.1109/ISCAS.1994.409188

[14] A. Hajimiri, S. Limotyrakis, and T. H. Lee, "Jitter and Phase Noise in Ring
Oscillators," *IEEE Journal of Solid-State Circuits*, vol. 34, no. 6,
pp. 790-804, 1999. https://doi.org/10.1109/4.766813

[15] C.-E. Yin and G. Qu, "Temperature-Aware Cooperative Ring Oscillator PUF,"
*2009 IEEE International Workshop on Hardware-Oriented Security and Trust
(HOST)*, pp. 36-42, 2009. https://doi.org/10.1109/HST.2009.5225055

[16] M. Shiozaki and T. Fujino, "Simple Electromagnetic Analysis Attacks based
on Geometric Leak on an ASIC Implementation of Ring-Oscillator PUF,"
*Proceedings of the 3rd ACM Workshop on Attacks and Solutions in Hardware
Security (ASHES)*, pp. 13-21, 2019. https://doi.org/10.1145/3338508.3359569
Extended version: *Journal of Cryptographic Engineering*, vol. 11, pp. 201-212,
2021. https://doi.org/10.1007/s13389-020-00240-9

[17] M. J. Aljafar, Z. U. Abideen, A. Peetermans, B. Gierlichs, and
S. Pagliarini, "SCALLER: Standard Cell Assembled and Local Layout Effect-Based
Ring Oscillators," *IEEE Embedded Systems Letters*, vol. 16, no. 4,
pp. 493-496, 2024. https://arxiv.org/abs/2406.01258

[18] R. Maes, *Physically Unclonable Functions: Constructions, Properties and
Applications*. Springer, 2013. https://doi.org/10.1007/978-3-642-41395-7

[19] L. Feiten, J. Oesterle, T. Martin, M. Sauer, and B. Becker, "Systemic Frequency
Biases in Ring Oscillator PUFs on FPGAs," *IEEE Transactions on Multi-Scale
Computing Systems*, vol. 2, no. 3, pp. 174-185, 2016.
https://ieeexplore.ieee.org/document/7539304

[20] C. Herder, M.-D. Yu, F. Koushanfar, and S. Devadas, "Physical Unclonable
Functions and Applications: A Tutorial," *Proceedings of the IEEE*, vol. 102,
no. 8, pp. 1126-1141, 2014. https://doi.org/10.1109/JPROC.2014.2320516

[21] N. Demetrashvili, "SILICON: Pre-Silicon Response Predictability in an
Open-Flow Ring-Oscillator PUF," version 1.0.0, Zenodo, 2026.
https://doi.org/10.5281/zenodo.25575461

