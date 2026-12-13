# OAuth applicability evidence

Read-only source inspection. Amendment records unchanged.

## doc_11 physical page 47

Chunk `39aae69b78352fc6d299e513440acbe2d108ddfe4355139376d8e88e053d527c`. Status `candidate`. Relationships `[]`.

```text
National Stock Exchange of India Limited 
8.4.8.21. Trading Member to authenticate access to API through two factor authentication 
8.4.8.22. Trading Member to deal with only empanelled algo providers only and handle all related 
complaints, as such algo providers are agents of such broker. 
8.4.8.23. The facility of algo trading shall be provided by the broker only after obtaining requisite 
permission of the stock exchange for each algo 
8.4.8.24. All algo orders shall be tagged with a unique identifier provided by the Exchange in order 
to establish audit trail and the broker shall seek approval from the Exchange for any 
modification or change to the approved algos. 
8.4.8.25. Brokers shall be solely responsible for handling investor grievances related to algo 
trading and the monitoring of APIs for prohibited activities. 
8.4.8.26. Before onboarding an empanelled algo provider/vendor on its platform, the broker shall 
also do the necessary due diligence and ensure that the algo provider/vendor is not 
involved in any misconduct or violation of securities laws. The broker must immediately 
report instances of such violations to the respective Exchange (s) 
8.4.8.27. Algo providers and brokers may share the subscription charges and brokerage collected 
from the client. However, prominent and complete disclosures of all the charges shall 
be made to the client. The broker shall also ensure that such arrangements do not result 
in any conflict of interest.
```

## doc_01 physical page 3

Chunk `8b094e9e6ef9a47f0d9366daf7916355931de85c96d4524b705f653dcf5e99f0`. Status `candidate`. Relationships `[]`.

```text
d) Brokers shall: 
 ensure that they have systems and procedures in place to 
detect/identify and categorize all orders above the specified 
threshold as algo orders; 
 not permit open APIs and allow access only through a unique vendor 
client specific API key and static IP whitelisted by the broker to 
ensure identification and traceability of the algo provider and the end 
user (i.e. investor); 
 have OAuth (Open Authentication)3 based authentication only and 
all other authentication mechanisms shall be discontinued; 
 authenticate access to API through two factor authentication;  
 deal with empaneled algo providers only and handle all related 
complaints, as such algo providers are agents of such broker. 
II. Roles and responsibilities of Stock Brokers: 
Brokers providing the facility of algo trading to investors shall continue to abide 
by the extant provisions related to algo trading including (but not limited to) the 
following –  
a) The facility of algo trading shall be provided by the broker only after 
obtaining requisite permission of the stock exchange for each algo. 
b) All algo orders shall be tagged with a unique identifier provided by the 
Exchange in order to establish audit trail and the broker shall seek 
approval from the Exchange for any modification or change to the 
approved algos. 
c) Brokers shall be solely responsible for handling investor grievances 
related to algo trading and the monitoring of APIs for prohibited activities. 
III. Empanelment and Registration of Algo Providers: 
a) While algo providers shall not be regulated by SEBI, for better oversight,
```

## doc_11 physical page 46

Chunk `d988a25f8df5bf7f6e73296896fde07bb021e551bac16617d95bf099c36e907a`. Status `candidate`. Relationships `[('a09', 'target', 'possible', 'effective')]`.

```text
National Stock Exchange of India Limited 
8.4.8.7. The API /Algo Provider system shall have sufficient security features including password 
protection for the user ID, automatic expiry of passwords at the end of a reasonable 
duration, and re-initialisation of access on entering fresh passwords. System shall 
authenticate client access to API /Algo Provider through two factor authentication. 
8.4.8.8. Trading members shall be required to put in place system, processes and policies to 
ensure that open API are not permitted, and access is being provided only through a 
unique client specific API key and static IP whitelisted by the broker to ensure 
identification and traceability the end user i.e. investor. 
8.4.8.9. Trading members shall be required to have OAuth (Open Authentication) / SEBI 
mandated 2FA based authentication only or any authentication mechanism allowed / 
communicated by the Exchange / SEBI from time to time. All other authentication 
mechanisms shall be discontinued. 
8.4.8.10. Trading members should maintain all activities/ alerts log with audit trail facility. The 
API /Algo Provider Server should have internally generated unique numbering for all 
such client order/trades. 
8.4.8.11. A systems audit of the API /Algo Provider systems and software shall be periodically 
carried out by the broker as may be specified by the exchange and certificate in this 
regard shall be submitted to the exchange. 
8.4.8.12. The trading members should provide for adequate systems and procedures to handle 
the API orders.
```

## Diagnosis

The doc_01 p3 OAuth-only chunk has no registered amendment relationship. The doc_11 p47 two-factor chunk also has none. The doc_11 p46 authentication chunk carries possible-scope a09, a static-IP clarification; that edge does not amend doc_01 authentication wording. Current/candidate means not rejected by the registered applicability rules; it does not establish that one authentication wording supersedes another. Recency and more general wording alone do not authorize repeal. A human-approved explicit clause relationship is needed before changing status. Read the displayed clauses together and obtain a ruling on the scope of OAuth versus two-factor authentication. No registry edit is proposed as already approved.

Doc_11 p46 section 8.4.8.9 explicitly includes OAuth / SEBI-mandated 2FA or another mechanism allowed by the Exchange/SEBI, whereas doc_01 p3 expressly says OAuth only and separately requires 2FA. The later NSE wording is broader on its face. The registry currently has no reviewed clause relationship resolving that breadth against the earlier higher-authority SEBI clause. This is the precise missing applicability decision, not a basis to silently mark doc_01 superseded.
