# R4 scope review packet

11 slots across eight scenarios. Every candidate is an extract from the indexed target text found with a registry locator. The affected rule, quote boundaries, and any need for page-wide scope require human confirmation. Existing clarification and conflict tags retain their current behavior.

Enter `whole_page` or `clause_only` and record confirmed target and source anchor quotes. Leave scope blank where only page-level conflict tagging is at issue. The packet records which edges point at the gold anchor and which merely originate there.

[Blank scope sheet](rulings_r4.csv)

## S01.k01.set2.slot1

S01 · doc_12 p2 · [page text](#doc_12-p2)

**Gold_v1 quote**

> shall take an undertaking from such clients

- `c02` matched **document and page**. The conflict branch of `AmendmentResolver.annotate()` assigns `ambiguous` to an otherwise active chunk when conflict IDs are present. Section match is not required by this branch.
- `c03` matched **document and page**. The conflict branch of `AmendmentResolver.annotate()` assigns `ambiguous` to an otherwise active chunk when conflict IDs are present. Section match is not required by this branch.
- `a08` · source, clarified, scope possible, effective · relationship metadata; does not assign ambiguous status here.
- `a09` · source, clarified, scope possible, effective · relationship metadata; does not assign ambiguous status here.

**a08** · clarified; gold page role `source`; scope labels 14 hosting.

**Amending or clarifying passage · doc_12 p1 · registry quote located**

> is central to ensuring the broker's control over risk management and data confidentiality. However, Tech Savvy client is required to host the Algo using a static IP at their end where Algo logic resides instead of hosting the Algo on Trading Member's cloud server

**Amending or clarifying passage · doc_12 p2 · registry quote located**

> SEBI and Exchange guidelines. 3. Trading Members who are registering such "Tech-Savvy Retail Client" shall take an undertaking from such clients that "such clients meet the requirements of the SEBI definition of

No complete candidate target clause met the explicit locator and boundary checks.

**a09** · clarified; gold page role `source`; scope labels 8.3.2.1 item 5, 8.4.8.16, 8.9.

**Amending or clarifying passage · doc_12 p2 · registry quote located**

> 2. Trading Members and Algo Providers must not, under any circumstances, provide Static IP access to retail clients who do not fall under the category of 'Tech-savvy Retail Investors' for Algorithmic Trading. Any such case of misclassification or misuse

**Candidate target_anchor_quotes · doc_11 p41 · 8.3.2.1 item 5**

> 5. The need for static IP is mandatory for API access for client generated algos and for algos generated via empanelled algo provider(s) using Vendor API Key or by the broker. In case of client generated algos, the static IP shall be that of the client whereas, in case of algos generated via empanelled algo provider(s), the static IP shall be that of the vendor or the client. For the broker-generated algos, the static IP shall be that of the broker or the client.

**Candidate target_anchor_quotes · doc_11 p46 · 8.4.8.16**

> 8.4.8.16. All Retail Algorithms, including those provided by empanelled Algo providers should be hosted on brokers' cloud servers/environment.

**Candidate target_anchor_quotes · doc_11 p52 · 8.9**

> 8.9. Data flow between the algo provider, broker and the Exchange – TM shall be responsible for the orders placed through any algo or otherwise. NSE circular NSE/INVG/67858 dated May 05, 2025 (Annexure to the circular Para (I) (h) states that all the strategies shall be run on the brokers servers. The order messages shall be originated from brokers server. Broker will be responsible to ensure that the data of clients do not flow beyond their servers so that confidentiality can be ensured. Brokers shall thus be responsible for the outsourcing guidelines specified by SEBI from time to time.

Overlap with a changed clause is undetermined. There is no confirmed or extracted target clause on this gold page.

**Conflict context · c02 · doc_03 p4 · section not localized; registered page excerpt**

> If there are any changes to the logic of a broker-generated algorithm, these modifications will be reported to the exchange, and the necessary approvals will be updated accordingly. E. Algos provided by algo provider 1. All algorithm (Algo) providers must be empanelled with exchanges in accordance with the guidelines set by each exchange. The algo

**Conflict context · c02 · doc_12 p1 · section locator 1**

> static IP at their end where Algo logic resides instead of hosting the Algo on Trading Member's cloud server." Post April 1, 2026 i.e. the commencement of Retail Algo framework, Exchanges have been receiving complaints from market participants regarding the misuse of Static IP facilities by

**Conflict context · c03 · doc_03 p2 · section not localized; registered page excerpt**

> All API sessions shall be compulsorily logged out every day before the start of the next trading day. Page 2 of 6

**Conflict context · c03 · doc_09 p1 · section not localized; registered page excerpt**

> Frequently Asked Questions (FAQs) - Safer participation of Retail investors in Algorithmic trading Disclaimer: "This document/FAQ summarizes the queries relating to the above topic(s) in a concise manner for the Member's ease of understanding. The information and/ or content (collectively 'Information') provided herein is general information only a

**Conflict context · c03 · doc_09 p2 · section not localized; registered page excerpt**

> (RA ) wishing to deploy any black box algo will first need to become an Algo Provider? Further, can an Algo Provider host black box algos of multiple third -party RAs? As per SEBI circular SEBI /HO/MIRSD/MIRSD -PoD/P/CIR/2025/0000013 dated February 04, 2025 , in case of Black Box Algos, " the Algo Provider shall Register as a Research Analyst and m

**Conflict context · c03 · doc_09 p3 · section not localized; registered page excerpt**

> is within the threshold of 10 OPS. 9) Whether Tech Savy client is required to participate in monthly mandatory mock as per SEBI guidelines As the responsibility of outcome (Profit/Loss) is with the Tach -savvy client itself since the Algo logic is of the Tech savvy client and the RMS is the responsibility of the Trading Member, i ndividual Tech sav

**Conflict context · c03 · doc_11 p41 · section locator 8.3.2.1 item 5**

> 5. The need for static IP is mandatory for API access for client generated algos and for algos generated via empanelled algo provider(s) using Vendor API Key or by the broker. In case of client generated algos, the static IP shall be that of the client whereas, in case of algos generated via empanelled algo provider(s), the static IP shall be that of the vendor or the client. For the broker-generated algos, the static IP shall be that o

## S01.k04.set1.slot1

S01 · doc_11 p42 · [page text](#doc_11-p42)

**Gold_v1 quote**

> they must register their algorithm with each Exchange where the algorithm is intended to be used

**Gold_v1 quote**

> equipped with the necessary RMS checks by the brokers

**Gold_v1 quote**

> Threshold Order Per Second (TOPS) is initially set at not exceeding 10 orders per second

- `c01` matched **document and page**. The conflict branch of `AmendmentResolver.annotate()` assigns `ambiguous` to an otherwise active chunk when conflict IDs are present. Section match is not required by this branch.
- `c05` matched **document and page**. The conflict branch of `AmendmentResolver.annotate()` assigns `ambiguous` to an otherwise active chunk when conflict IDs are present. Section match is not required by this branch.

No effective amendment edge is attached to the matched chunk. The ambiguity came from the conflict register.

Overlap with a changed clause is undetermined. There is no confirmed or extracted target clause on this gold page.

**Conflict context · c01 · doc_03 p3 · registry quote located**

> also be tagged as 'Algo'. However, such orders tagged as algos by the client wouldn't require registration with the Exchange and a generic algo ID shall be provided by the

**Conflict context · c01 · doc_11 p45 · section locator 8.4.7**

> required to register the algos developed by clients as per process detailed above, for which unique algo id shall be assigned by the Exchange. 8.4.7. As per implementation guidelines, point A.4. Trading Members need to ensure that non- registered algos (within 10 orders per second i.e. OPS) developed by

**Conflict context · c01 · doc_01 p2 · section not localized; registered page excerpt**

> brokers, algo providers/vendors and Market Infrastructure Institutions (MIIs), so that the retail investors are enabled to avail algo facilities with requisite safeguards. 5. SEBI had issued a discussion paper dated December 09, 2021 on "Algorithmic Trading by Retail Investors", on the use of API access and automation of trades using the same. Furt

**Conflict context · c05 · doc_03 p3 · section not localized; registered page excerpt**

> The Stock Exchanges may, from time to time, specify restricted order types and/or contracts/securities for client algos. The brokers will ensure that their APIs do not permit such restricted orders/contracts/securities. If the broker receives orders that exceed the Threshold OPS limit, the broker shall reject/ not accept/not process any orders exce

**Conflict context · c05 · doc_11 p40 · section locator 8.3**

> also make half yearly review of effect of the registered strategies on liquidity and would discontinue / disapprove any strategy which fails to induct liquidity. 8.3. Safer participation of retail investors in Algorithmic trading SEBI has issued a circular on "Safer participation of retail investors in Algorithmic trading" to include

**Conflict context · c05 · doc_11 p41 · section locator 8.3.2.1**

> 5. The need for static IP is mandatory for API access for client generated algos and for algos generated via empanelled algo provider(s) using Vendor API Key or by the broker. In case of client generated algos, the static IP shall be that of the client whereas, in case of algos generated via empanelled algo provider(s), the static IP shall be that of the vendor or the client. For the broker-generated algos, the static IP shall be that o

## S02.k05.set1.slot1

S02 · doc_11 p45 · [page text](#doc_11-p45)

**Gold_v1 quote**

> the application of that TM should contain the algo ID already provided by the Exchange

- `c01` matched **document and page**. The conflict branch of `AmendmentResolver.annotate()` assigns `ambiguous` to an otherwise active chunk when conflict IDs are present. Section match is not required by this branch.

No effective amendment edge is attached to the matched chunk. The ambiguity came from the conflict register.

Overlap with a changed clause is undetermined. There is no confirmed or extracted target clause on this gold page.

**Conflict context · c01 · doc_03 p3 · registry quote located**

> also be tagged as 'Algo'. However, such orders tagged as algos by the client wouldn't require registration with the Exchange and a generic algo ID shall be provided by the

**Conflict context · c01 · doc_11 p42 · registry quote located**

> also be tagged as 'Algo'. However, such orders tagged as algos by the client would require registration with the Exchange and a generic algo ID shall be provided by the

**Conflict context · c01 · doc_01 p2 · section not localized; registered page excerpt**

> brokers, algo providers/vendors and Market Infrastructure Institutions (MIIs), so that the retail investors are enabled to avail algo facilities with requisite safeguards. 5. SEBI had issued a discussion paper dated December 09, 2021 on "Algorithmic Trading by Retail Investors", on the use of API access and automation of trades using the same. Furt

## S03.k01.set1.slot1

S03 · doc_11 p42 · [page text](#doc_11-p42)

**Gold_v1 quote**

> they must register their algorithm with each Exchange where the algorithm is intended to be used

- `c01` matched **document and page**. The conflict branch of `AmendmentResolver.annotate()` assigns `ambiguous` to an otherwise active chunk when conflict IDs are present. Section match is not required by this branch.
- `c05` matched **document and page**. The conflict branch of `AmendmentResolver.annotate()` assigns `ambiguous` to an otherwise active chunk when conflict IDs are present. Section match is not required by this branch.

No effective amendment edge is attached to the matched chunk. The ambiguity came from the conflict register.

Overlap with a changed clause is undetermined. There is no confirmed or extracted target clause on this gold page.

**Conflict context · c01 · doc_03 p3 · registry quote located**

> also be tagged as 'Algo'. However, such orders tagged as algos by the client wouldn't require registration with the Exchange and a generic algo ID shall be provided by the

**Conflict context · c01 · doc_11 p45 · section locator 8.4.7**

> required to register the algos developed by clients as per process detailed above, for which unique algo id shall be assigned by the Exchange. 8.4.7. As per implementation guidelines, point A.4. Trading Members need to ensure that non- registered algos (within 10 orders per second i.e. OPS) developed by

**Conflict context · c01 · doc_01 p2 · section not localized; registered page excerpt**

> brokers, algo providers/vendors and Market Infrastructure Institutions (MIIs), so that the retail investors are enabled to avail algo facilities with requisite safeguards. 5. SEBI had issued a discussion paper dated December 09, 2021 on "Algorithmic Trading by Retail Investors", on the use of API access and automation of trades using the same. Furt

**Conflict context · c05 · doc_03 p3 · section not localized; registered page excerpt**

> The Stock Exchanges may, from time to time, specify restricted order types and/or contracts/securities for client algos. The brokers will ensure that their APIs do not permit such restricted orders/contracts/securities. If the broker receives orders that exceed the Threshold OPS limit, the broker shall reject/ not accept/not process any orders exce

**Conflict context · c05 · doc_11 p40 · section locator 8.3**

> also make half yearly review of effect of the registered strategies on liquidity and would discontinue / disapprove any strategy which fails to induct liquidity. 8.3. Safer participation of retail investors in Algorithmic trading SEBI has issued a circular on "Safer participation of retail investors in Algorithmic trading" to include

**Conflict context · c05 · doc_11 p41 · section locator 8.3.2.1**

> 5. The need for static IP is mandatory for API access for client generated algos and for algos generated via empanelled algo provider(s) using Vendor API Key or by the broker. In case of client generated algos, the static IP shall be that of the client whereas, in case of algos generated via empanelled algo provider(s), the static IP shall be that of the vendor or the client. For the broker-generated algos, the static IP shall be that o

## S03.k03.set2.slot1

S03 · doc_12 p2 · [page text](#doc_12-p2)

**Gold_v1 quote**

> shall take an undertaking from such clients

- `c02` matched **document and page**. The conflict branch of `AmendmentResolver.annotate()` assigns `ambiguous` to an otherwise active chunk when conflict IDs are present. Section match is not required by this branch.
- `c03` matched **document and page**. The conflict branch of `AmendmentResolver.annotate()` assigns `ambiguous` to an otherwise active chunk when conflict IDs are present. Section match is not required by this branch.
- `a08` · source, clarified, scope possible, effective · relationship metadata; does not assign ambiguous status here.
- `a09` · source, clarified, scope possible, effective · relationship metadata; does not assign ambiguous status here.

**a08** · clarified; gold page role `source`; scope labels 14 hosting.

**Amending or clarifying passage · doc_12 p1 · registry quote located**

> is central to ensuring the broker's control over risk management and data confidentiality. However, Tech Savvy client is required to host the Algo using a static IP at their end where Algo logic resides instead of hosting the Algo on Trading Member's cloud server

**Amending or clarifying passage · doc_12 p2 · registry quote located**

> SEBI and Exchange guidelines. 3. Trading Members who are registering such "Tech-Savvy Retail Client" shall take an undertaking from such clients that "such clients meet the requirements of the SEBI definition of

No complete candidate target clause met the explicit locator and boundary checks.

**a09** · clarified; gold page role `source`; scope labels 8.3.2.1 item 5, 8.4.8.16, 8.9.

**Amending or clarifying passage · doc_12 p2 · registry quote located**

> 2. Trading Members and Algo Providers must not, under any circumstances, provide Static IP access to retail clients who do not fall under the category of 'Tech-savvy Retail Investors' for Algorithmic Trading. Any such case of misclassification or misuse

**Candidate target_anchor_quotes · doc_11 p41 · 8.3.2.1 item 5**

> 5. The need for static IP is mandatory for API access for client generated algos and for algos generated via empanelled algo provider(s) using Vendor API Key or by the broker. In case of client generated algos, the static IP shall be that of the client whereas, in case of algos generated via empanelled algo provider(s), the static IP shall be that of the vendor or the client. For the broker-generated algos, the static IP shall be that of the broker or the client.

**Candidate target_anchor_quotes · doc_11 p46 · 8.4.8.16**

> 8.4.8.16. All Retail Algorithms, including those provided by empanelled Algo providers should be hosted on brokers' cloud servers/environment.

**Candidate target_anchor_quotes · doc_11 p52 · 8.9**

> 8.9. Data flow between the algo provider, broker and the Exchange – TM shall be responsible for the orders placed through any algo or otherwise. NSE circular NSE/INVG/67858 dated May 05, 2025 (Annexure to the circular Para (I) (h) states that all the strategies shall be run on the brokers servers. The order messages shall be originated from brokers server. Broker will be responsible to ensure that the data of clients do not flow beyond their servers so that confidentiality can be ensured. Brokers shall thus be responsible for the outsourcing guidelines specified by SEBI from time to time.

Overlap with a changed clause is undetermined. There is no confirmed or extracted target clause on this gold page.

**Conflict context · c02 · doc_03 p4 · section not localized; registered page excerpt**

> If there are any changes to the logic of a broker-generated algorithm, these modifications will be reported to the exchange, and the necessary approvals will be updated accordingly. E. Algos provided by algo provider 1. All algorithm (Algo) providers must be empanelled with exchanges in accordance with the guidelines set by each exchange. The algo

**Conflict context · c02 · doc_12 p1 · section locator 1**

> static IP at their end where Algo logic resides instead of hosting the Algo on Trading Member's cloud server." Post April 1, 2026 i.e. the commencement of Retail Algo framework, Exchanges have been receiving complaints from market participants regarding the misuse of Static IP facilities by

**Conflict context · c03 · doc_03 p2 · section not localized; registered page excerpt**

> All API sessions shall be compulsorily logged out every day before the start of the next trading day. Page 2 of 6

**Conflict context · c03 · doc_09 p1 · section not localized; registered page excerpt**

> Frequently Asked Questions (FAQs) - Safer participation of Retail investors in Algorithmic trading Disclaimer: "This document/FAQ summarizes the queries relating to the above topic(s) in a concise manner for the Member's ease of understanding. The information and/ or content (collectively 'Information') provided herein is general information only a

**Conflict context · c03 · doc_09 p2 · section not localized; registered page excerpt**

> (RA ) wishing to deploy any black box algo will first need to become an Algo Provider? Further, can an Algo Provider host black box algos of multiple third -party RAs? As per SEBI circular SEBI /HO/MIRSD/MIRSD -PoD/P/CIR/2025/0000013 dated February 04, 2025 , in case of Black Box Algos, " the Algo Provider shall Register as a Research Analyst and m

**Conflict context · c03 · doc_09 p3 · section not localized; registered page excerpt**

> is within the threshold of 10 OPS. 9) Whether Tech Savy client is required to participate in monthly mandatory mock as per SEBI guidelines As the responsibility of outcome (Profit/Loss) is with the Tach -savvy client itself since the Algo logic is of the Tech savvy client and the RMS is the responsibility of the Trading Member, i ndividual Tech sav

**Conflict context · c03 · doc_11 p41 · section locator 8.3.2.1 item 5**

> 5. The need for static IP is mandatory for API access for client generated algos and for algos generated via empanelled algo provider(s) using Vendor API Key or by the broker. In case of client generated algos, the static IP shall be that of the client whereas, in case of algos generated via empanelled algo provider(s), the static IP shall be that of the vendor or the client. For the broker-generated algos, the static IP shall be that o

## S06.k01.set1.slot1

S06 · doc_11 p41 · [page text](#doc_11-p41)

**Gold_v1 quote**

> primary), or provide additional Static IP address (secondary) for the purpose of connectivity redundancy

**Gold_v1 quote**

> secondary static IPs of that client only or may have separate the primary/ secondary static IPs for each of the multiple API Keys.

- `c03` matched **document and page**. The conflict branch of `AmendmentResolver.annotate()` assigns `ambiguous` to an otherwise active chunk when conflict IDs are present. Section match is not required by this branch.
- `c05` matched **document and page**. The conflict branch of `AmendmentResolver.annotate()` assigns `ambiguous` to an otherwise active chunk when conflict IDs are present. Section match is not required by this branch.
- `a09` · target, clarified, scope possible, effective · relationship metadata; does not assign ambiguous status here.

**a09** · clarified; gold page role `target`; scope labels 8.3.2.1 item 5, 8.4.8.16, 8.9.

**Amending or clarifying passage · doc_12 p2 · registry quote located**

> 2. Trading Members and Algo Providers must not, under any circumstances, provide Static IP access to retail clients who do not fall under the category of 'Tech-savvy Retail Investors' for Algorithmic Trading. Any such case of misclassification or misuse

**Candidate target_anchor_quotes · doc_11 p41 · 8.3.2.1 item 5**

> 5. The need for static IP is mandatory for API access for client generated algos and for algos generated via empanelled algo provider(s) using Vendor API Key or by the broker. In case of client generated algos, the static IP shall be that of the client whereas, in case of algos generated via empanelled algo provider(s), the static IP shall be that of the vendor or the client. For the broker-generated algos, the static IP shall be that of the broker or the client.

**Candidate target_anchor_quotes · doc_11 p46 · 8.4.8.16**

> 8.4.8.16. All Retail Algorithms, including those provided by empanelled Algo providers should be hosted on brokers' cloud servers/environment.

**Candidate target_anchor_quotes · doc_11 p52 · 8.9**

> 8.9. Data flow between the algo provider, broker and the Exchange – TM shall be responsible for the orders placed through any algo or otherwise. NSE circular NSE/INVG/67858 dated May 05, 2025 (Annexure to the circular Para (I) (h) states that all the strategies shall be run on the brokers servers. The order messages shall be originated from brokers server. Broker will be responsible to ensure that the data of clients do not flow beyond their servers so that confidentiality can be ensured. Brokers shall thus be responsible for the outsourcing guidelines specified by SEBI from time to time.

- Quote 1 · located on the page, outside the extracted target candidate.
- Quote 2 · located on the page, outside the extracted target candidate.

**Conflict context · c03 · doc_03 p2 · section not localized; registered page excerpt**

> All API sessions shall be compulsorily logged out every day before the start of the next trading day. Page 2 of 6

**Conflict context · c03 · doc_09 p1 · section not localized; registered page excerpt**

> Frequently Asked Questions (FAQs) - Safer participation of Retail investors in Algorithmic trading Disclaimer: "This document/FAQ summarizes the queries relating to the above topic(s) in a concise manner for the Member's ease of understanding. The information and/ or content (collectively 'Information') provided herein is general information only a

**Conflict context · c03 · doc_09 p2 · section not localized; registered page excerpt**

> (RA ) wishing to deploy any black box algo will first need to become an Algo Provider? Further, can an Algo Provider host black box algos of multiple third -party RAs? As per SEBI circular SEBI /HO/MIRSD/MIRSD -PoD/P/CIR/2025/0000013 dated February 04, 2025 , in case of Black Box Algos, " the Algo Provider shall Register as a Research Analyst and m

**Conflict context · c03 · doc_09 p3 · section not localized; registered page excerpt**

> is within the threshold of 10 OPS. 9) Whether Tech Savy client is required to participate in monthly mandatory mock as per SEBI guidelines As the responsibility of outcome (Profit/Loss) is with the Tach -savvy client itself since the Algo logic is of the Tech savvy client and the RMS is the responsibility of the Trading Member, i ndividual Tech sav

**Conflict context · c03 · doc_12 p2 · section locator 2**

> 2. Trading Members and Algo Providers must not, under any circumstances, provide Static IP access to retail clients who do not fall under the category

**Conflict context · c05 · doc_03 p3 · section not localized; registered page excerpt**

> The Stock Exchanges may, from time to time, specify restricted order types and/or contracts/securities for client algos. The brokers will ensure that their APIs do not permit such restricted orders/contracts/securities. If the broker receives orders that exceed the Threshold OPS limit, the broker shall reject/ not accept/not process any orders exce

**Conflict context · c05 · doc_11 p40 · section locator 8.3**

> also make half yearly review of effect of the registered strategies on liquidity and would discontinue / disapprove any strategy which fails to induct liquidity. 8.3. Safer participation of retail investors in Algorithmic trading SEBI has issued a circular on "Safer participation of retail investors in Algorithmic trading" to include

**Conflict context · c05 · doc_11 p42 · section locator 8.3.2.2**

> Stock Exchange of India Limited 8. All API sessions shall be compulsorily logged out every day before the start of the next trading day. 8.3.2.2. Standards around APIs without registering algo 1. Clients can use API connectivity only for implementing automated trading systems, computer algorithms, or other software-based trading

## S06.k02.set1.slot1

S06 · doc_11 p41 · [page text](#doc_11-p41)

**Gold_v1 quote**

> non-registered algos are run only through one of the predefined API keys. Other API keys can be used only for registered algos.

- `c03` matched **document and page**. The conflict branch of `AmendmentResolver.annotate()` assigns `ambiguous` to an otherwise active chunk when conflict IDs are present. Section match is not required by this branch.
- `c05` matched **document and page**. The conflict branch of `AmendmentResolver.annotate()` assigns `ambiguous` to an otherwise active chunk when conflict IDs are present. Section match is not required by this branch.
- `a09` · target, clarified, scope possible, effective · relationship metadata; does not assign ambiguous status here.

**a09** · clarified; gold page role `target`; scope labels 8.3.2.1 item 5, 8.4.8.16, 8.9.

**Amending or clarifying passage · doc_12 p2 · registry quote located**

> 2. Trading Members and Algo Providers must not, under any circumstances, provide Static IP access to retail clients who do not fall under the category of 'Tech-savvy Retail Investors' for Algorithmic Trading. Any such case of misclassification or misuse

**Candidate target_anchor_quotes · doc_11 p41 · 8.3.2.1 item 5**

> 5. The need for static IP is mandatory for API access for client generated algos and for algos generated via empanelled algo provider(s) using Vendor API Key or by the broker. In case of client generated algos, the static IP shall be that of the client whereas, in case of algos generated via empanelled algo provider(s), the static IP shall be that of the vendor or the client. For the broker-generated algos, the static IP shall be that of the broker or the client.

**Candidate target_anchor_quotes · doc_11 p46 · 8.4.8.16**

> 8.4.8.16. All Retail Algorithms, including those provided by empanelled Algo providers should be hosted on brokers' cloud servers/environment.

**Candidate target_anchor_quotes · doc_11 p52 · 8.9**

> 8.9. Data flow between the algo provider, broker and the Exchange – TM shall be responsible for the orders placed through any algo or otherwise. NSE circular NSE/INVG/67858 dated May 05, 2025 (Annexure to the circular Para (I) (h) states that all the strategies shall be run on the brokers servers. The order messages shall be originated from brokers server. Broker will be responsible to ensure that the data of clients do not flow beyond their servers so that confidentiality can be ensured. Brokers shall thus be responsible for the outsourcing guidelines specified by SEBI from time to time.

- Quote 1 · undetermined; the gold quote was not located verbatim on the archived page.

**Conflict context · c03 · doc_03 p2 · section not localized; registered page excerpt**

> All API sessions shall be compulsorily logged out every day before the start of the next trading day. Page 2 of 6

**Conflict context · c03 · doc_09 p1 · section not localized; registered page excerpt**

> Frequently Asked Questions (FAQs) - Safer participation of Retail investors in Algorithmic trading Disclaimer: "This document/FAQ summarizes the queries relating to the above topic(s) in a concise manner for the Member's ease of understanding. The information and/ or content (collectively 'Information') provided herein is general information only a

**Conflict context · c03 · doc_09 p2 · section not localized; registered page excerpt**

> (RA ) wishing to deploy any black box algo will first need to become an Algo Provider? Further, can an Algo Provider host black box algos of multiple third -party RAs? As per SEBI circular SEBI /HO/MIRSD/MIRSD -PoD/P/CIR/2025/0000013 dated February 04, 2025 , in case of Black Box Algos, " the Algo Provider shall Register as a Research Analyst and m

**Conflict context · c03 · doc_09 p3 · section not localized; registered page excerpt**

> is within the threshold of 10 OPS. 9) Whether Tech Savy client is required to participate in monthly mandatory mock as per SEBI guidelines As the responsibility of outcome (Profit/Loss) is with the Tach -savvy client itself since the Algo logic is of the Tech savvy client and the RMS is the responsibility of the Trading Member, i ndividual Tech sav

**Conflict context · c03 · doc_12 p2 · section locator 2**

> 2. Trading Members and Algo Providers must not, under any circumstances, provide Static IP access to retail clients who do not fall under the category

**Conflict context · c05 · doc_03 p3 · section not localized; registered page excerpt**

> The Stock Exchanges may, from time to time, specify restricted order types and/or contracts/securities for client algos. The brokers will ensure that their APIs do not permit such restricted orders/contracts/securities. If the broker receives orders that exceed the Threshold OPS limit, the broker shall reject/ not accept/not process any orders exce

**Conflict context · c05 · doc_11 p40 · section locator 8.3**

> also make half yearly review of effect of the registered strategies on liquidity and would discontinue / disapprove any strategy which fails to induct liquidity. 8.3. Safer participation of retail investors in Algorithmic trading SEBI has issued a circular on "Safer participation of retail investors in Algorithmic trading" to include

**Conflict context · c05 · doc_11 p42 · section locator 8.3.2.2**

> Stock Exchange of India Limited 8. All API sessions shall be compulsorily logged out every day before the start of the next trading day. 8.3.2.2. Standards around APIs without registering algo 1. Clients can use API connectivity only for implementing automated trading systems, computer algorithms, or other software-based trading

## S07.k01.set1.slot1

S07 · doc_01 p2 · [page text](#doc_01-p2)

**Gold_v1 quote**

> brokers shall be the principal while any algo provider or fintech/vendor

- `c01` matched **document and page**. The conflict branch of `AmendmentResolver.annotate()` assigns `ambiguous` to an otherwise active chunk when conflict IDs are present. Section match is not required by this branch.

No effective amendment edge is attached to the matched chunk. The ambiguity came from the conflict register.

Overlap with a changed clause is undetermined. There is no confirmed or extracted target clause on this gold page.

**Conflict context · c01 · doc_03 p3 · registry quote located**

> also be tagged as 'Algo'. However, such orders tagged as algos by the client wouldn't require registration with the Exchange and a generic algo ID shall be provided by the

**Conflict context · c01 · doc_11 p42 · registry quote located**

> also be tagged as 'Algo'. However, such orders tagged as algos by the client would require registration with the Exchange and a generic algo ID shall be provided by the

**Conflict context · c01 · doc_11 p45 · section locator 8.4.7**

> required to register the algos developed by clients as per process detailed above, for which unique algo id shall be assigned by the Exchange. 8.4.7. As per implementation guidelines, point A.4. Trading Members need to ensure that non- registered algos (within 10 orders per second i.e. OPS) developed by

## S09.k02.set1.slot1

S09 · doc_01 p2 · [page text](#doc_01-p2)

**Gold_v1 quote**

> brokers shall be the principal while any algo provider or fintech/vendor

- `c01` matched **document and page**. The conflict branch of `AmendmentResolver.annotate()` assigns `ambiguous` to an otherwise active chunk when conflict IDs are present. Section match is not required by this branch.

No effective amendment edge is attached to the matched chunk. The ambiguity came from the conflict register.

Overlap with a changed clause is undetermined. There is no confirmed or extracted target clause on this gold page.

**Conflict context · c01 · doc_03 p3 · registry quote located**

> also be tagged as 'Algo'. However, such orders tagged as algos by the client wouldn't require registration with the Exchange and a generic algo ID shall be provided by the

**Conflict context · c01 · doc_11 p42 · registry quote located**

> also be tagged as 'Algo'. However, such orders tagged as algos by the client would require registration with the Exchange and a generic algo ID shall be provided by the

**Conflict context · c01 · doc_11 p45 · section locator 8.4.7**

> required to register the algos developed by clients as per process detailed above, for which unique algo id shall be assigned by the Exchange. 8.4.7. As per implementation guidelines, point A.4. Trading Members need to ensure that non- registered algos (within 10 orders per second i.e. OPS) developed by

## S10.k02.set3.slot1

S10 · doc_12 p2 · [page text](#doc_12-p2)

**Gold_v1 quote**

> shall take an undertaking from such clients

- `c02` matched **document and page**. The conflict branch of `AmendmentResolver.annotate()` assigns `ambiguous` to an otherwise active chunk when conflict IDs are present. Section match is not required by this branch.
- `c03` matched **document and page**. The conflict branch of `AmendmentResolver.annotate()` assigns `ambiguous` to an otherwise active chunk when conflict IDs are present. Section match is not required by this branch.
- `a08` · source, clarified, scope possible, effective · relationship metadata; does not assign ambiguous status here.
- `a09` · source, clarified, scope possible, effective · relationship metadata; does not assign ambiguous status here.

**a08** · clarified; gold page role `source`; scope labels 14 hosting.

**Amending or clarifying passage · doc_12 p1 · registry quote located**

> is central to ensuring the broker's control over risk management and data confidentiality. However, Tech Savvy client is required to host the Algo using a static IP at their end where Algo logic resides instead of hosting the Algo on Trading Member's cloud server

**Amending or clarifying passage · doc_12 p2 · registry quote located**

> SEBI and Exchange guidelines. 3. Trading Members who are registering such "Tech-Savvy Retail Client" shall take an undertaking from such clients that "such clients meet the requirements of the SEBI definition of

No complete candidate target clause met the explicit locator and boundary checks.

**a09** · clarified; gold page role `source`; scope labels 8.3.2.1 item 5, 8.4.8.16, 8.9.

**Amending or clarifying passage · doc_12 p2 · registry quote located**

> 2. Trading Members and Algo Providers must not, under any circumstances, provide Static IP access to retail clients who do not fall under the category of 'Tech-savvy Retail Investors' for Algorithmic Trading. Any such case of misclassification or misuse

**Candidate target_anchor_quotes · doc_11 p41 · 8.3.2.1 item 5**

> 5. The need for static IP is mandatory for API access for client generated algos and for algos generated via empanelled algo provider(s) using Vendor API Key or by the broker. In case of client generated algos, the static IP shall be that of the client whereas, in case of algos generated via empanelled algo provider(s), the static IP shall be that of the vendor or the client. For the broker-generated algos, the static IP shall be that of the broker or the client.

**Candidate target_anchor_quotes · doc_11 p46 · 8.4.8.16**

> 8.4.8.16. All Retail Algorithms, including those provided by empanelled Algo providers should be hosted on brokers' cloud servers/environment.

**Candidate target_anchor_quotes · doc_11 p52 · 8.9**

> 8.9. Data flow between the algo provider, broker and the Exchange – TM shall be responsible for the orders placed through any algo or otherwise. NSE circular NSE/INVG/67858 dated May 05, 2025 (Annexure to the circular Para (I) (h) states that all the strategies shall be run on the brokers servers. The order messages shall be originated from brokers server. Broker will be responsible to ensure that the data of clients do not flow beyond their servers so that confidentiality can be ensured. Brokers shall thus be responsible for the outsourcing guidelines specified by SEBI from time to time.

Overlap with a changed clause is undetermined. There is no confirmed or extracted target clause on this gold page.

**Conflict context · c02 · doc_03 p4 · section not localized; registered page excerpt**

> If there are any changes to the logic of a broker-generated algorithm, these modifications will be reported to the exchange, and the necessary approvals will be updated accordingly. E. Algos provided by algo provider 1. All algorithm (Algo) providers must be empanelled with exchanges in accordance with the guidelines set by each exchange. The algo

**Conflict context · c02 · doc_12 p1 · section locator 1**

> static IP at their end where Algo logic resides instead of hosting the Algo on Trading Member's cloud server." Post April 1, 2026 i.e. the commencement of Retail Algo framework, Exchanges have been receiving complaints from market participants regarding the misuse of Static IP facilities by

**Conflict context · c03 · doc_03 p2 · section not localized; registered page excerpt**

> All API sessions shall be compulsorily logged out every day before the start of the next trading day. Page 2 of 6

**Conflict context · c03 · doc_09 p1 · section not localized; registered page excerpt**

> Frequently Asked Questions (FAQs) - Safer participation of Retail investors in Algorithmic trading Disclaimer: "This document/FAQ summarizes the queries relating to the above topic(s) in a concise manner for the Member's ease of understanding. The information and/ or content (collectively 'Information') provided herein is general information only a

**Conflict context · c03 · doc_09 p2 · section not localized; registered page excerpt**

> (RA ) wishing to deploy any black box algo will first need to become an Algo Provider? Further, can an Algo Provider host black box algos of multiple third -party RAs? As per SEBI circular SEBI /HO/MIRSD/MIRSD -PoD/P/CIR/2025/0000013 dated February 04, 2025 , in case of Black Box Algos, " the Algo Provider shall Register as a Research Analyst and m

**Conflict context · c03 · doc_09 p3 · section not localized; registered page excerpt**

> is within the threshold of 10 OPS. 9) Whether Tech Savy client is required to participate in monthly mandatory mock as per SEBI guidelines As the responsibility of outcome (Profit/Loss) is with the Tach -savvy client itself since the Algo logic is of the Tech savvy client and the RMS is the responsibility of the Trading Member, i ndividual Tech sav

**Conflict context · c03 · doc_11 p41 · section locator 8.3.2.1 item 5**

> 5. The need for static IP is mandatory for API access for client generated algos and for algos generated via empanelled algo provider(s) using Vendor API Key or by the broker. In case of client generated algos, the static IP shall be that of the client whereas, in case of algos generated via empanelled algo provider(s), the static IP shall be that of the vendor or the client. For the broker-generated algos, the static IP shall be that o

## S15.k01.set2.slot1

S15 · doc_12 p2 · [page text](#doc_12-p2)

**Gold_v1 quote**

> shall take an undertaking from such clients

- `c02` matched **document and page**. The conflict branch of `AmendmentResolver.annotate()` assigns `ambiguous` to an otherwise active chunk when conflict IDs are present. Section match is not required by this branch.
- `c03` matched **document and page**. The conflict branch of `AmendmentResolver.annotate()` assigns `ambiguous` to an otherwise active chunk when conflict IDs are present. Section match is not required by this branch.
- `a08` · source, clarified, scope possible, effective · relationship metadata; does not assign ambiguous status here.
- `a09` · source, clarified, scope possible, effective · relationship metadata; does not assign ambiguous status here.

**a08** · clarified; gold page role `source`; scope labels 14 hosting.

**Amending or clarifying passage · doc_12 p1 · registry quote located**

> is central to ensuring the broker's control over risk management and data confidentiality. However, Tech Savvy client is required to host the Algo using a static IP at their end where Algo logic resides instead of hosting the Algo on Trading Member's cloud server

**Amending or clarifying passage · doc_12 p2 · registry quote located**

> SEBI and Exchange guidelines. 3. Trading Members who are registering such "Tech-Savvy Retail Client" shall take an undertaking from such clients that "such clients meet the requirements of the SEBI definition of

No complete candidate target clause met the explicit locator and boundary checks.

**a09** · clarified; gold page role `source`; scope labels 8.3.2.1 item 5, 8.4.8.16, 8.9.

**Amending or clarifying passage · doc_12 p2 · registry quote located**

> 2. Trading Members and Algo Providers must not, under any circumstances, provide Static IP access to retail clients who do not fall under the category of 'Tech-savvy Retail Investors' for Algorithmic Trading. Any such case of misclassification or misuse

**Candidate target_anchor_quotes · doc_11 p41 · 8.3.2.1 item 5**

> 5. The need for static IP is mandatory for API access for client generated algos and for algos generated via empanelled algo provider(s) using Vendor API Key or by the broker. In case of client generated algos, the static IP shall be that of the client whereas, in case of algos generated via empanelled algo provider(s), the static IP shall be that of the vendor or the client. For the broker-generated algos, the static IP shall be that of the broker or the client.

**Candidate target_anchor_quotes · doc_11 p46 · 8.4.8.16**

> 8.4.8.16. All Retail Algorithms, including those provided by empanelled Algo providers should be hosted on brokers' cloud servers/environment.

**Candidate target_anchor_quotes · doc_11 p52 · 8.9**

> 8.9. Data flow between the algo provider, broker and the Exchange – TM shall be responsible for the orders placed through any algo or otherwise. NSE circular NSE/INVG/67858 dated May 05, 2025 (Annexure to the circular Para (I) (h) states that all the strategies shall be run on the brokers servers. The order messages shall be originated from brokers server. Broker will be responsible to ensure that the data of clients do not flow beyond their servers so that confidentiality can be ensured. Brokers shall thus be responsible for the outsourcing guidelines specified by SEBI from time to time.

Overlap with a changed clause is undetermined. There is no confirmed or extracted target clause on this gold page.

**Conflict context · c02 · doc_03 p4 · section not localized; registered page excerpt**

> If there are any changes to the logic of a broker-generated algorithm, these modifications will be reported to the exchange, and the necessary approvals will be updated accordingly. E. Algos provided by algo provider 1. All algorithm (Algo) providers must be empanelled with exchanges in accordance with the guidelines set by each exchange. The algo

**Conflict context · c02 · doc_12 p1 · section locator 1**

> static IP at their end where Algo logic resides instead of hosting the Algo on Trading Member's cloud server." Post April 1, 2026 i.e. the commencement of Retail Algo framework, Exchanges have been receiving complaints from market participants regarding the misuse of Static IP facilities by

**Conflict context · c03 · doc_03 p2 · section not localized; registered page excerpt**

> All API sessions shall be compulsorily logged out every day before the start of the next trading day. Page 2 of 6

**Conflict context · c03 · doc_09 p1 · section not localized; registered page excerpt**

> Frequently Asked Questions (FAQs) - Safer participation of Retail investors in Algorithmic trading Disclaimer: "This document/FAQ summarizes the queries relating to the above topic(s) in a concise manner for the Member's ease of understanding. The information and/ or content (collectively 'Information') provided herein is general information only a

**Conflict context · c03 · doc_09 p2 · section not localized; registered page excerpt**

> (RA ) wishing to deploy any black box algo will first need to become an Algo Provider? Further, can an Algo Provider host black box algos of multiple third -party RAs? As per SEBI circular SEBI /HO/MIRSD/MIRSD -PoD/P/CIR/2025/0000013 dated February 04, 2025 , in case of Black Box Algos, " the Algo Provider shall Register as a Research Analyst and m

**Conflict context · c03 · doc_09 p3 · section not localized; registered page excerpt**

> is within the threshold of 10 OPS. 9) Whether Tech Savy client is required to participate in monthly mandatory mock as per SEBI guidelines As the responsibility of outcome (Profit/Loss) is with the Tach -savvy client itself since the Algo logic is of the Tech savvy client and the RMS is the responsibility of the Trading Member, i ndividual Tech sav

**Conflict context · c03 · doc_11 p41 · section locator 8.3.2.1 item 5**

> 5. The need for static IP is mandatory for API access for client generated algos and for algos generated via empanelled algo provider(s) using Vendor API Key or by the broker. In case of client generated algos, the static IP shall be that of the client whereas, in case of algos generated via empanelled algo provider(s), the static IP shall be that of the vendor or the client. For the broker-generated algos, the static IP shall be that o

## Referenced page texts

### doc_01 p2

**archived page text layer**

>       brokers, algo providers/vendors and Market Infrastructure Institutions (MIIs), so
>
>       that the  retail investors are enabled  to avail algo  facilities with requisite
>
>       safeguards.
>
>
>    5. SEBI had issued a discussion paper dated December 09, 2021 on “Algorithmic
>
>      Trading by Retail Investors”, on the use of API access and automation of
>
>       trades using the same. Further, SEBI had extensive discussions with the
>
>      Exchanges, Brokers and Algo Providers. The proposal was also discussed in
>
>       the meeting of the Intermediary Advisory Committee and with the Broker’s
>
>       Industry Standards Forum (ISF), which comprises of industry representatives.
>
>       Accordingly, after extensive deliberations, the following regulatory framework is
>
>      being proposed to facilitate safer participation of retail investors in Algorithmic
>
>       trading through brokers -
>
>
>          I. Use of Application Programming Interface (API)1 for Algo trading
>
>          a) For the purpose of provision of algo trading through APIs, brokers shall
>
>           be the principal while any algo provider or fintech/vendor (hereinafter
>
>              referred to as “Algo Provider”) shall act as its agent, while using the API
>
>             provided by the broker.
>
>          b)  All algo orders  originating/flowing through Application Programming
>
>              Interface (API) extended by brokers to algo providers, shall be tagged
>
>              with a unique identifier provided by Stock Exchange.
>
>           c) Algos developed by  tech-savvy  retail  investors  themselves,  using
>
>            programming knowledge, shall also be registered with the Exchange,
>
>             through their broker, only if they cross the specified order per second
>
>             threshold2. Further, the same registered Algo shall be permitted to be
>
>           used by such retail investors for their family (but not for other investors).
>
>              ‘Family’ for this purpose would mean self, spouse, dependent children
>
>           and dependent parents.
>
>
>
>
>
> 1 An API (Application Programming Interface) is a set of rules and protocols that allows different software
> applications to communicate and exchange data with each other.
> 2 Specified threshold for categorization as an Algo shall be evolved by the Broker’s Industry Standards Forum,
> under the aegis of the stock exchanges and in consultation with SEBI.
>
>
>                              Page 2 of 6

### doc_11 p41

**archived page text layer**

> National Stock Exchange of India Limited
>
>
>             8.3.2. Implementation Standards for safer participation of retail investors in Algorithmic
>                  trading
>
>            8.3.2.1.   API Access Standards for Clients in Trading
>                         1. Stockbrokers may provide their clients with API access to their trading systems. To
>                           gain access, clients must mandatorily provide the stockbroker with a static IP
>                          address(es) which will be mapped to the API keys from which they will connect to
>                            the broker’s trading platform via API.
>
>                         2. The client may give only one static IP address (primary), or provide additional Static
>                         IP address (secondary) for the purpose of connectivity redundancy.
>
>                        3.  Multiple API keys can be given to the same client (for connecting to different
>                         segments,  running  different algos,  etc.). When the client takes the facility of
>                           Multiple API keys, then each such API key may be mapped to the same primary/
>                        secondary static IPs of that client only or may have separate the primary/ secondary
>                              static IPs for each of the multiple API Keys.
>
>                        4.  When the clients have taken multiple API keys, the broker will ensure that non-
>                           registered  algos are run only through one of the predefined API keys. Other API
>                         keys can be used only for registered algos.
>
>                        5.  The need for static IP is mandatory for API access for client generated algos and for
>                          algos generated via empanelled algo provider(s) using Vendor API Key or by the
>                           broker. In case of client generated algos, the static IP shall be that of the client
>                         whereas, in case of algos generated via empanelled algo provider(s), the static IP
>                              shall be that of the vendor or the client. For the broker-generated algos, the static
>                         IP shall be that of the broker or the client.
>
>                        6.  Clients will have the ability to update their mapped static IP addresses as needed,
>                         but not more than once a calendar week. Clients may reach out to the broker in
>                           extraordinary cases where they have already updated the static IP once a week but
>                       need to make changes due to extenuating circumstances.
>
>                        7. A static IP can only be mapped to one client at a time. However, static IPs can be
>                         shared between clients provided such clients belong to one family as defined in
>                       SEBI circular SEBI/HO/MIRSD/MIRSD-PoD1/P/CIR/2024/169 dated 3 December
>                       2024. The client shall provide a written request / email from registered email /
>                          request using 2FA validation to the broker for sharing the static IP to such family.
>
>
>
>
>                                                                              Page 41 of 74

### doc_11 p42

**archived page text layer**

> National Stock Exchange of India Limited
>
>
>                         8. All API sessions shall be compulsorily logged out every day before the start of the
>                        next trading day.
>
>            8.3.2.2.    Standards around APIs without registering algo
>                        1.  Clients can use API connectivity only for implementing automated trading systems,
>                       computer algorithms, or other software-based trading solutions to automate the
>                          buying and selling of securities/ contracts on the secondary markets. Such API
>                            connectivity should be equipped with the necessary RMS checks by the brokers.
>
>                        2.  The Threshold Order Per Second (TOPS) is initially set at not exceeding 10 orders
>                         per second and may be adjusted by the stock exchanges as needed after due notice
>                           to the market. If the flow of algo orders from the client to the broker via API is below
>                          the defined Threshold Order Per Second (TOPS) i.e. 10 OPS per exchange, the client
>                                will not be required to register for algorithmic trading from the broker's system. The
>                          threshold will be applied basis the calendar clock second of the broker server.
>
>                        3.  All such algo orders via API which are below the defined Threshold Order Per
>                          Second (TOPS), shall also be tagged as ‘Algo’. However, such orders tagged as algos
>                       by the client would require registration with the Exchange and a generic algo ID
>                              shall be provided by the Exchange for such Algos. Such algos shall satisfy necessary
>                           conditions related to Risk Management. (Refer section 8.6 for details)
>
>                        4.  The Stock Exchanges may, from time to time, specify restricted order types and/or
>                            contracts/securities for client algos. The brokers will ensure that their APIs do not
>                         permit such restricted orders/contracts/securities.
>
>                        5.   If the broker receives orders that exceed the Threshold OPS limit, the broker shall
>                             reject/ not accept/not process any orders exceeding the OPS limit, in accordance
>                          with their policy.
>
>                        6.  Every broker providing API connectivity to clients for trading should have the
>                            capability to effectively monitor or control the Threshold OPS limits for algos not
>                            requiring registration.
>
>            8.3.2.3.    Standards for clients generated registered algos
>                       1.   If a client wishes to place orders at a speed exceeding the Threshold Order Per
>                      Second (OPS) i.e. 10 OPS, they must register their algorithm with each Exchange
>                      where the algorithm  is intended to be used. The Exchanges will formulate a
>                            simplified  registration and compliance framework  for orders up to a certain
>                           threshold.
>
>
>
>                                                                              Page 42 of 74

### doc_11 p45

**archived page text layer**

> National Stock Exchange of India Limited
>
>
>             8.4.5.  Allotment  of Algo ID to Trading Member  - Upon processing  of the algo strategy
>                      registration application,  if  all the above documents  / requirements are found to be
>                       satisfactory, unique Algo Id will be allotted for the registered algo strategy as per TAT
>                    defined above. TM will be provided algo ID for the application and it will also be tagged
>                    with a specific algo Provider.  If the Algo provider wants to get the same algo ID
>                     operationalized through another TM, the application of that TM should contain the algo ID
>                    already provided by the Exchange.
>
>             8.4.6. For orders being sent beyond 10 OPS, members are required to register the algos developed
>                by clients as per process detailed above, for which unique algo id shall be assigned by the
>                 Exchange.
>
>             8.4.7. As per implementation guidelines, point A.4. Trading Members need to ensure that non-
>                   registered algos (within 10 orders per second i.e. OPS) developed by clients are run only
>                  through one of the predefined API keys. In such case members shall be required to send
>                    the value in the Algo ID field as “99999” in the order message and 13th digit of the 15 digit
>               NNF ID as “0”.
>
>            Note: Members desirous of providing Services through Algo Provider or API shall be required to
>                  fulfil the Base Minimum Capital (BMC) requirement as applicable for Category 4 – “All trading
>           members/ Brokers with Algo”
>
>             8.4.8. Operational Specifications for providing API /Algo Provider facility including roles and
>                   responsibilities of brokers:
>              8.4.8.1. Trading members providing API /Algo Provider facility for routing client orders shall not
>                  be allowed to cross trades of their clients with each other. All orders must be offered to
>                     the market for matching.
>              8.4.8.2. All API orders shall be routed to the exchange trading system through the members’
>                         trading system. The broker’s server routing API /Algo Provider orders to the exchange
>                      trading system shall be located in India.
>              8.4.8.3. The trading member should ensure sound audit trail for all API /Algo Provider orders and
>                     trades and be able to provide identification of actual user-id for all such orders and
>                       trades. The audit trail data should be available for at least 5 years.
>              8.4.8.4. The trading member should ensure that their API’s /Algo Provider’s do not permit clients
>                      to place orders for order types and/or contract/securities which are restricted by the
>                   Exchange / SEBI from time to time.
>              8.4.8.5. Trading member shall be required to have systems and procedures in place to detect /
>                         identify and categorise all orders as algo orders.
>              8.4.8.6. Trading member shall have suitable system in place to identify orders being sent by the
>                         client are below or above the defined threshold and appropriately tag the algo id in the
>                     orders being sent to the Exchange.
>
>
>                                                                              Page 45 of 74

### doc_11 p46

**archived page text layer**

> National Stock Exchange of India Limited
>
>
>              8.4.8.7. The API /Algo Provider system shall have sufficient security features including password
>                      protection for the user ID, automatic expiry of passwords at the end of a reasonable
>                       duration, and re-initialisation  of access on entering fresh passwords. System shall
>                      authenticate client access to API /Algo Provider through two factor authentication.
>              8.4.8.8. Trading members shall be required to put in place system, processes and policies to
>                     ensure that open API are not permitted, and access is being provided only through a
>                     unique  client specific API key and static IP whitelisted by the broker to ensure
>                        identification and traceability the end user i.e. investor.
>              8.4.8.9. Trading members  shall be required to have OAuth (Open  Authentication)  / SEBI
>                  mandated 2FA based authentication only or any authentication mechanism allowed /
>                   communicated by the Exchange / SEBI from time to time. All other authentication
>                   mechanisms shall be discontinued.
>             8.4.8.10. Trading members should maintain all activities/ alerts log with audit trail facility. The
>                     API /Algo Provider Server should have internally generated unique numbering for all
>                     such client order/trades.
>             8.4.8.11. A systems audit of the API /Algo Provider systems and software shall be periodically
>                        carried out by the broker as may be specified by the exchange and certificate in this
>                       regard shall be submitted to the exchange.
>             8.4.8.12. The trading members should provide for adequate systems and procedures to handle
>                       the API orders.
>             8.4.8.13. The broker shall be fully responsible and liable for all orders emanating through their
>                     API /Algo Provider systems.  It shall be the responsibility of the broker to ensure that
>                        only clients who fulfil the eligibility criteria are permitted to use the API /Algo Provider
>                              facility.
>             8.4.8.14. The “Terms and Conditions” shall be provided to the client for availing the API /Algo
>                        Provider facility as per format attached Annexure 11.
>            8.4.8.15. Members may take such other measures and implement such other safeguards as they
>                deem fit to ensure security and integrity of transactions conducted via API /Algo Provider
>                            facility.
>            8.4.8.16. All Retail Algorithms, including those provided by empanelled Algo providers should be
>                    hosted on brokers’ cloud   servers/environment.
>            8.4.8.17. The API /Algo Provider system shall have sufficient security features as prescribed
>                          in the SEBI cyber security circular no SEBI/HO/ITD1/ITD_CSC_EXT/P/CIR/2024/113
>                    dated August 20, 2024, other SEBI / Exchanges directives from time to time.
>            8.4.8.18. Trading members, while submitting the application for API /Algo Provider with the
>                   Exchange are required to confirm compliance of the above.
>            8.4.8.19. Trading Member  to ensure  that they have systems and procedures  in place to
>                       detect/identify and categorize all orders above the specified threshold as algo orders.
>            8.4.8.20. Trading Member shall not permit open APIs and allow access only through a unique
>                    vendor  client  specific API key and  static IP whitelisted by the broker to ensure
>                         identification and traceability of the end user (i.e. investor)
>
>
>                                                                              Page 46 of 74

### doc_11 p52

**archived page text layer**

> National Stock Exchange of India Limited
>
>
>             8.7.1.1.1.1.  Algos where logic is disclosed and replicable i.e. Execution Algos or White box
>                           Algos;
>             8.7.1.1.1.2.  Algos where the logic is not known to the user and is not replicable, i.e. Black box
>                         Algos –
>
>             8.7.2.     For Blackbox Algos, the algo provider shall
>            8.7.2.1. Register as a Research Analyst and maintain a detailed research report for each such algo
>                  and confirm to the exchanges that such report has been maintained.
>            8.7.2.2. In case of any change in the logic governing the algo, register such algo as a fresh algo and
>                    maintain a detailed research report.
>              8.7.3. Algo is developed by tech-savvy client – The entire responsibility of the logic of the
>                     strategy and RMS requirement as per SEBI/NSE circular will be ensured by the Tech Savvy
>                        client.
>
>    8.8. In all the above cases, a detailed agreement with respect to confidentiality clauses, non-disclosure
>        agreements, encrypted submissions  etc. needs to be entered between the concerned parties i.e.
>         Broker, Vendor and Tech Savy client wherever applicable.
>
>    8.9. Data flow between the algo provider, broker and the Exchange – TM shall be responsible for the orders
>        placed through any algo or otherwise. NSE circular NSE/INVG/67858 dated May 05, 2025 (Annexure
>         to the circular Para (I) (h) states that all the strategies shall be run on the brokers servers. The order
>        messages shall be originated from brokers server. Broker will be responsible to ensure that the data
>          of clients do not flow beyond their servers so that confidentiality can be ensured. Brokers shall thus
>       be responsible for the outsourcing guidelines specified by SEBI from time to time.
>
>    8.10. The stock brokers that provide the facility of algorithmic trading shall subject their algorithmic trading
>         system to a system audit every six months in order to ensure that the requirements prescribed by
>        SEBI / stock exchanges with regard to algorithmic trading are effectively implemented.
>
>
>
>
>
>                                                                              Page 52 of 74

### doc_12 p2

**archived page text layer**

> 2.  Trading Members and Algo Providers must not, under any circumstances, provide Static IP
>     access to retail clients who do not fall under the category of ‘Tech-savvy Retail Investors’ for
>    Algorithmic Trading. Any such case of misclassification or misuse of ‘Static IPs’ will be treated
>     as a violation of SEBI and Exchange guidelines.
> 3.  Trading Members who are registering such “Tech-Savvy Retail Client” shall take an undertaking
>    from such clients that “such clients meet the requirements of the SEBI definition of ‘Tech-savvy’
>     Retail clients i.e. they are Retail clients who develop their own algos using programming
>    knowledge.”
> 4. The undertaking shall further state that “As a “Tech Savvy Client” since we are developing our
>    own algos using programming knowledge, we shall have no recourse to the Investor Grievance
>    mechanism of the Exchange in the event of losses incurred on account of the logic of Algo used.”
>
> The Exchanges will closely monitor compliance of Trading Members and Algo Providers with the
> above guidelines and in the event of any violations:
>
>     •  Non-Adherence on part of Trading Members - Initiate following penal action on the Trading
>       Member (s) concerned.
>
>
>          Details of Contravention       Action in case of first     Action in case of repeat
>                                         instance                  instance
>
>          Undertaking not obtained by     Rs. 5,000/- per client,     2nd time - 50% escalation
>          Trading Member for ‘Tech-       subject to maximum       3rd Time & Onwards-
>         savvy Retail Client’ in case of    penalty of Rs. 1 lakh     100% Escalation
>           Retail Algo
>
>     •  Non-Adherence on the part of Algo Providers - The empanelment status of the Algo Provider
>         shall be subject to review and may be suspended or revoked.
>
> All concerned Algo Providers and Trading Members are advised to ensure strict adherence to the
> above guidelines and take necessary corrective actions immediately, wherever applicable.
>
> This circular shall be applicable with immediate effect.
>
>
> For and on behalf of
> National Stock Exchange of India Limited
>
>
>
>
> Kapil Marwah
> Associate Vice President
