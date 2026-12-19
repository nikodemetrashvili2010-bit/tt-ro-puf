# Related work

References are numbered as in the [paper](paper_draft.md).

**RO-PUFs.** Suh and Devadas introduced them [1]. Herder et al. cover the
properties a PUF should have [20].

**Layout bias.** Known for a long time. Maiti and Schaumont improved
uniqueness by up to about 18% by compensating for it [2] and measured 125
FPGAs [3]. Wilde, Hiller and Pehl looked at it as an attack and found that
with neighbours compared, the shared part was too small to predict the bits
[4]. So it depends on the pairing and on how big the bias is.

**On FPGAs.** Feiten et al. measured 38 identical parts and traced the bias
to routing, location and activity [19]. That is the closest work to this
one. Matched macros, controlled placement and statistical correction have all
been tried [2, 5, 6], and designs that avoid the bias [7]. There are also
modelling attacks [8].

**On ASICs.** Katzenbeisser et al. measured five PUF types on 96 chips [12].
SCALLER shifts ring frequency on purpose with local layout, in 65 nm silicon
[17].

**Open flows.** OpenLane [9] and SKY130 [10] make the layout and the
extraction readable before a chip exists. There is already an RO-PUF on Tiny
Tapeout [11].

**What I did not find**, in IEEE Xplore, arXiv and the references above up to
July 2026: someone who takes an open flow's own extraction, works out how
many PUF bits it gives away before fabrication, puts a matched macro next to
it on the same die and then measures. Matching the layout is an old idea. The
count from public files is the new part.
