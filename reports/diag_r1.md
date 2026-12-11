# R1 candidate retrieval diagnostic

11 slots across four scenarios. Stage 1 Qdrant pool membership is the observed baseline. The ranks below replay the original lexical analyzer query phrases and isolated oracle queries over the same stored dense and sparse vectors. The lexical surrogate supplied the Stage 1 queries. The oracle key-point text was embedded locally in a network-disabled container and never sent to serving, Qdrant or a provider.

Ranks are one-based. Offline RRF uses the prior lab's constant k=2 and stable local ties. The fourth value is the first checked hybrid prefetch-and-output depth (32, 60, 100, then the full list) where the anchor chunk appeared. Earlier sparse pool membership uses the separate raw limit of 60. These depth checks explain existing ranks.

Cause labels are diagnostic heuristics. Vocabulary means that indexed wording exists, the best analyzer RRF rank was below the first 64, the oracle placed it in the first 32, and some anchor terms were missing. Depth means an indexed quote first appeared at a checked analyzer depth above 32 and at most 100. OCR and boundary flags compare the actual indexed, archived and rendered text streams.

## S01.k02.set2.slot1 · doc_01 p3

Chunk `8b094e9e6ef9a47f0d9366daf7916355931de85c96d4524b705f653dcf5e99f0` · `pdf_text_layer` · **depth**.

Stored quote present in this chunk **True**, anywhere on indexed page **True**, in archived page text **True**, and in OCR **True**. A page match without a chunk match flags a boundary or extraction candidate; OCR and punctuation differences remain possible.

| Query | Dense / Sparse / RRF / First depth |
| --- | --- |
| A stockbroker wants to let its retail clients run their own Python strategies through its trading API | 27 / 83 / 43 / 60 |
| stockbroker wants let its retail clients run own Python strategies through its trading API | 26 / 83 / 41 / 60 |
| A stockbroker wants to let its retail clients run their own Python strategies through its trading API. What must it do? | 26 / 103 / 43 / 60 |
| What must it do | 182 / — / 209 / full list |
| What must do | 134 / — / 164 / full list |
| Key-point oracle | 4 / 23 / 7 / 32 |

Top anchor terms absent from the analyzer queries · authentication, algo, providers, apis, open, oauth, oversight, brokers.

## S02.k03.set2.slot1 · doc_01 p2

Chunk `f7b34a10902c1c98ec017a42d0bced67520ccbe19234ed8a182ff4e9a0d9b2da` · `pdf_text_layer` · **depth**.

Stored quote present in this chunk **True**, anywhere on indexed page **True**, in archived page text **True**, and in OCR **True**. A page match without a chunk match flags a boundary or extraction candidate; OCR and punctuation differences remain possible.

| Query | Dense / Sparse / RRF / First depth |
| --- | --- |
| A research analyst wants to sell a strategy whose logic is hidden from subscribers | 162 / — / 308 / full list |
| research analyst wants sell strategy whose logic hidden subscribers | 165 / — / 307 / full list |
| A research analyst wants to sell a strategy whose logic is hidden from subscribers and that places orders for them autom | 135 / 99 / 139 / full list |
| that places orders for them automatically, through several brokers | 32 / 78 / 52 / 60 |
| places orders them automatically through several brokers | 41 / 78 / 65 / 100 |
| How can this be done compliantly | 108 / — / 126 / full list |
| How can be done compliantly | 129 / — / 146 / full list |
| Key-point oracle | 14 / 14 / 14 / 32 |

Top anchor terms absent from the analyzer queries · programming, had, extensive, retail, comprises, deliberations, algo, flowing.

## S02.k04.set1.slot1 · doc_05 p6

Chunk `f937611961e9b5cdb3f89b8331235c185e0a386d337b15c2418b223e37a2e62b` · `pdf_text_layer` · **vocabulary**.

Stored quote present in this chunk **True**, anywhere on indexed page **True**, in archived page text **True**, and in OCR **True**. A page match without a chunk match flags a boundary or extraction candidate; OCR and punctuation differences remain possible.

| Query | Dense / Sparse / RRF / First depth |
| --- | --- |
| A research analyst wants to sell a strategy whose logic is hidden from subscribers | 251 / 275 / 254 / full list |
| research analyst wants sell strategy whose logic hidden subscribers | 268 / 275 / 265 / full list |
| A research analyst wants to sell a strategy whose logic is hidden from subscribers and that places orders for them autom | 232 / 335 / 296 / full list |
| that places orders for them automatically, through several brokers | 498 / — / 536 / full list |
| places orders them automatically through several brokers | 484 / — / 525 / full list |
| How can this be done compliantly | 92 / — / 110 / full list |
| How can be done compliantly | 159 / — / 176 / full list |
| Key-point oracle | 20 / 25 / 23 / 32 |

Top anchor terms absent from the analyzer queries · blackbox, writeup, 7.1.3.1.1, 7.1.3.1.1.1, 7.1.3.1.1.2, 7.1.3.1.2, 7.1.3.1.2.1, 7.1.3.1.2.2.

## S02.k04.set2.slot1 · doc_05 p9

Chunk `39efd69ff1cb33562e0203b415e3a49696c0c8a824c253659baee98e171c4eb8` · `pdf_text_layer` · **vocabulary**.

Stored quote present in this chunk **True**, anywhere on indexed page **True**, in archived page text **True**, and in OCR **True**. A page match without a chunk match flags a boundary or extraction candidate; OCR and punctuation differences remain possible.

| Query | Dense / Sparse / RRF / First depth |
| --- | --- |
| A research analyst wants to sell a strategy whose logic is hidden from subscribers | 181 / 41 / 79 / 100 |
| research analyst wants sell strategy whose logic hidden subscribers | 226 / 41 / 85 / 100 |
| A research analyst wants to sell a strategy whose logic is hidden from subscribers and that places orders for them autom | 152 / 63 / 97 / full list |
| that places orders for them automatically, through several brokers | 217 / 253 / 227 / full list |
| places orders them automatically through several brokers | 219 / 253 / 233 / full list |
| How can this be done compliantly | 446 / — / 457 / full list |
| How can be done compliantly | 481 / — / 490 / full list |
| Key-point oracle | 2 / 23 / 4 / 32 |

Top anchor terms absent from the analyzer queries · algo, 8.2.1.1.1, 8.2.1.1.1.1, category, front, direct, 8.2.1.1.2, 8.2.1.1.2.1.

## S02.k04.set3.slot1 · doc_05 p5

Chunk `40da52ce847723a11b003275d579515c39f14368fee81edc2aac2ccc3fdf545c` · `pdf_text_layer` · **depth**.

Stored quote present in this chunk **True**, anywhere on indexed page **True**, in archived page text **True**, and in OCR **True**. A page match without a chunk match flags a boundary or extraction candidate; OCR and punctuation differences remain possible.

| Query | Dense / Sparse / RRF / First depth |
| --- | --- |
| A research analyst wants to sell a strategy whose logic is hidden from subscribers | 480 / — / 499 / full list |
| research analyst wants sell strategy whose logic hidden subscribers | 511 / — / 528 / full list |
| A research analyst wants to sell a strategy whose logic is hidden from subscribers and that places orders for them autom | 485 / — / 580 / full list |
| that places orders for them automatically, through several brokers | 441 / — / 490 / full list |
| places orders them automatically through several brokers | 416 / — / 475 / full list |
| How can this be done compliantly | 41 / — / 60 / 60 |
| How can be done compliantly | 37 / — / 56 / 60 |
| Key-point oracle | 108 / 38 / 58 / 60 |

Top anchor terms absent from the analyzer queries · empanelment, 6.2.4, 6.2.5, submission, algo, 6.2.3, provider, accordingly.

## S02.k04.set4.slot1 · doc_11 p57

Chunk `7e3188fc13bc2a055e4c1dcbaae9b896b175405c016d4e2f8d1cfa0c1c99e087` · `pdf_text_layer` · **other**.

Stored quote present in this chunk **True**, anywhere on indexed page **True**, in archived page text **True**, and in OCR **True**. A page match without a chunk match flags a boundary or extraction candidate; OCR and punctuation differences remain possible.

| Query | Dense / Sparse / RRF / First depth |
| --- | --- |
| A research analyst wants to sell a strategy whose logic is hidden from subscribers | 292 / — / 377 / full list |
| research analyst wants sell strategy whose logic hidden subscribers | 281 / — / 365 / full list |
| A research analyst wants to sell a strategy whose logic is hidden from subscribers and that places orders for them autom | 212 / 485 / 320 / full list |
| that places orders for them automatically, through several brokers | 129 / 299 / 173 / full list |
| places orders them automatically through several brokers | 114 / 299 / 156 / full list |
| How can this be done compliantly | 273 / — / 288 / full list |
| How can be done compliantly | 356 / — / 368 / full list |
| Key-point oracle | 193 / 22 / 38 / 60 |

Top anchor terms absent from the analyzer queries · supported, itd-, writeup, 12.7.1.7, 12.7.3, 12.7.4, 12.7.5, 12.7.6.

## S02.k06.set1.slot1 · doc_15 p13

Chunk `a5d98277fb82b15295553368db9470054015a19f3e876e8b18deb5bc91094191` · `pdf_text_layer` · **vocabulary**.

Stored quote present in this chunk **True**, anywhere on indexed page **True**, in archived page text **True**, and in OCR **True**. A page match without a chunk match flags a boundary or extraction candidate; OCR and punctuation differences remain possible.

| Query | Dense / Sparse / RRF / First depth |
| --- | --- |
| A research analyst wants to sell a strategy whose logic is hidden from subscribers | 53 / 138 / 95 / full list |
| research analyst wants sell strategy whose logic hidden subscribers | 54 / 138 / 97 / full list |
| A research analyst wants to sell a strategy whose logic is hidden from subscribers and that places orders for them autom | 75 / 212 / 136 / full list |
| that places orders for them automatically, through several brokers | 451 / 220 / 290 / full list |
| places orders them automatically through several brokers | 584 / 220 / 295 / full list |
| How can this be done compliantly | 624 / — / 625 / full list |
| How can be done compliantly | 597 / — / 599 / full list |
| Key-point oracle | 22 / 11 / 16 / 32 |

Top anchor terms absent from the analyzer queries · consideration, charged, charge, 1.9, ceiling, ras, family, fees.

## S02.k06.set2.slot1 · doc_15 p16

Chunk `a486a30d898362b31cf377a36c7fabd31fbb6b9d288858c583b15e380734f21b` · `pdf_text_layer` · **depth**.

Stored quote present in this chunk **True**, anywhere on indexed page **True**, in archived page text **True**, and in OCR **True**. A page match without a chunk match flags a boundary or extraction candidate; OCR and punctuation differences remain possible.

| Query | Dense / Sparse / RRF / First depth |
| --- | --- |
| A research analyst wants to sell a strategy whose logic is hidden from subscribers | 39 / 166 / 73 / 100 |
| research analyst wants sell strategy whose logic hidden subscribers | 48 / 166 / 93 / full list |
| A research analyst wants to sell a strategy whose logic is hidden from subscribers and that places orders for them autom | 27 / 248 / 56 / 60 |
| that places orders for them automatically, through several brokers | 341 / — / 422 / full list |
| places orders them automatically through several brokers | 409 / — / 469 / full list |
| How can this be done compliantly | 428 / — / 440 / full list |
| How can be done compliantly | 349 / — / 361 / full list |
| Key-point oracle | 40 / 4 / 8 / 32 |

Top anchor terms absent from the analyzer queries · model, portfolio, consent, 1.11, 1.12, distribution, regulation, annexure-a.

## S07.k03.set2.slot1 · doc_11 p46

Chunk `e82be924f5aeb8f245c2284e7aac05d4ffae7e00bf04e661b52e728ebef16e7e` · `pdf_text_layer` · **depth**.

Stored quote present in this chunk **True**, anywhere on indexed page **True**, in archived page text **True**, and in OCR **True**. A page match without a chunk match flags a boundary or extraction candidate; OCR and punctuation differences remain possible.

| Query | Dense / Sparse / RRF / First depth |
| --- | --- |
| an empanelled vendor will jointly offer a transparent retail strategy, sharing subscription fees | 72 / 136 / 97 / full list |
| empanelled vendor will jointly offer transparent retail strategy sharing subscription fees | 88 / 136 / 110 / full list |
| A broker and an empanelled vendor will jointly offer a transparent retail strategy, sharing subscription fees. How shoul | 43 / 69 / 60 / 100 |
| How should the commercial | 350 / — / 350 / full list |
| How should commercial | 370 / — / 370 / full list |
| Key-point oracle | 52 / 29 / 39 / 60 |

Top anchor terms absent from the analyzer queries · api, 8.4.8.13, 8.4.8.14, 8.4.8.15, 8.4.8.16, 8.4.8.17, 8.4.8.12, itd1.

## S07.k03.set3.slot1 · doc_11 p45

Chunk `0f0b89257a7bf13c80e123705e3942d7d33fd232c5a2d031fdab330d9727751f` · `pdf_text_layer` · **other**.

Stored quote present in this chunk **True**, anywhere on indexed page **True**, in archived page text **True**, and in OCR **True**. A page match without a chunk match flags a boundary or extraction candidate; OCR and punctuation differences remain possible.

| Query | Dense / Sparse / RRF / First depth |
| --- | --- |
| an empanelled vendor will jointly offer a transparent retail strategy, sharing subscription fees | 142 / 281 / 186 / full list |
| empanelled vendor will jointly offer transparent retail strategy sharing subscription fees | 146 / 281 / 195 / full list |
| A broker and an empanelled vendor will jointly offer a transparent retail strategy, sharing subscription fees. How shoul | 97 / 143 / 122 / full list |
| How should the commercial | 260 / — / 260 / full list |
| How should commercial | 260 / — / 261 / full list |
| Key-point oracle | 128 / 38 / 62 / 100 |

Top anchor terms absent from the analyzer queries · api, 8.4.8, 8.4.8.1, 8.4.8.2, 8.4.8.3, 8.4.8.4, 8.4.8.5, algo.

## S12.k02.set1.slot1 · doc_01 p4

Chunk `fa370156987c303e858393d983216da278e99bf9eea79eee54df589932c015ec` · `pdf_text_layer` · **depth**.

Stored quote present in this chunk **True**, anywhere on indexed page **True**, in archived page text **True**, and in OCR **True**. A page match without a chunk match flags a boundary or extraction candidate; OCR and punctuation differences remain possible.

| Query | Dense / Sparse / RRF / First depth |
| --- | --- |
| A tech-savvy investor has registered a personal algo | 90 / 187 / 123 / full list |
| tech-savvy investor has registered personal algo | 99 / 187 / 134 / full list |
| A tech-savvy investor has registered a personal algo and wants to let unrelated paying friends trade with that same pers | 63 / 282 / 103 / 100 |
| wants to let unrelated paying friends trade with that same personal registration | 133 / 516 / 244 / full list |
| wants let unrelated paying friends trade same personal registration | 165 / 516 / 294 / full list |
| Key-point oracle | 24 / 221 / 48 / 60 |

Top anchor terms absent from the analyzer queries · defining, roles, empaneled, responsibilities, ability, supervising, switch4, supervise.

## Cause histogram

| Cause | Slots |
| --- | ---: |
| vocabulary | 3 |
| boundary | 0 |
| OCR | 0 |
| depth | 6 |
| other | 2 |

Proposal for a later stage · test a glossary-based query reformulation for the missing source terminology.

Proposal for a later stage · test targeted deeper retrieval for the affected concern class while preserving the present context budget.
