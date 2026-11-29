# Wikidata property mapping audit

The audit retrieved the official English labels, descriptions, and datatypes from Wikidata's `wbgetentities` API. The description column summarizes those descriptions. Links lead to the corresponding property records. The extraction column specifies the role used by this collector. In WDQS, `wdt:` exposes truthy main values, `p:` links an item to a statement, `ps:` gets its main value, and `pq:` gets a qualifier. See the [Wikibase RDF mapping](https://www.mediawiki.org/wiki/Wikibase/Indexing/RDF_Dump_Format).

| Field | Property ID | Official English label | Description | Expected value type | Extraction method | Verification and limitations |
| --- | --- | --- | --- | --- | --- | --- |
| Mission type and discovery | [P31](https://www.wikidata.org/wiki/Property:P31) | instance of | Class to which the subject belongs | Item | Direct. Also starts the discovery and spacecraft typing paths | Verified. Exported classes can describe a vehicle or instrument as well as a mission |
| Discovery and spacecraft typing | [P279](https://www.wikidata.org/wiki/Property:P279) | subclass of | Class whose instances include every instance of the subject class | Item | Direct class hierarchy, zero or more steps after P31 | Verified. Coverage depends on class modeling |
| Operating agency | [P137](https://www.wikidata.org/wiki/Property:P137) | operator | Person, profession, organization, or entity operating the subject | Item | Direct | Verified as the stated operator. Can return commercial operators and multiple organizations |
| Launch date | [P619](https://www.wikidata.org/wiki/Property:P619) | UTC date of spacecraft launch | Launch date of a spacecraft in UTC | Point in time | Direct | Verified. UTC values can vary in precision and may describe a planned launch |
| Launch date, end date, destination, spacecraft | [P793](https://www.wikidata.org/wiki/Property:P793) | significant event | Notable event associated with the subject | Item | Main value on a statement node. Match [rocket launch](https://www.wikidata.org/wiki/Q797476) or [mission termination](https://www.wikidata.org/wiki/Q130210410) before using qualifiers | Verified. Skip deprecated and explicitly part-scoped events |
| Launch date and end date | [P585](https://www.wikidata.org/wiki/Property:P585) | point in time | Date when an event happened or a statement held | Point in time | Qualifier on the matched rocket launch or mission termination statement | Verified. The same date can also appear as P619 or P582. Termination usage is documented on [Cassini–Huygens](https://www.wikidata.org/wiki/Q165585) |
| End date | [P582](https://www.wikidata.org/wiki/Property:P582) | end time | Time an entity or a claim stops existing or being valid | Point in time | Qualifier on the matched mission termination statement only | Verified. Wikidata permits P582 in other scopes, including as a main value. This collector uses the event qualifier so the end refers to the mission termination. Operator tenures and mission phases are excluded. [Scope constraints](https://www.wikidata.org/wiki/Property_talk:P582) |
| Event scope guard | [P518](https://www.wikidata.org/wiki/Property:P518) | applies to part | Part or aspect of the subject to which a claim applies | Item | Qualifier. Exclude explicitly part-scoped event statements | Verified. A component's event can have a different end or launch date from the mission |
| Destination | [P1444](https://www.wikidata.org/wiki/Property:P1444) | destination point | Destination of a journey, flight, or exploration | Item | Direct and qualifier on a matched rocket launch. Discovery still uses the direct value | Verified. Can name a body, orbit, station, or site. An intended destination does not establish arrival |
| Parent astronomical body | [P397](https://www.wikidata.org/wiki/Property:P397) | parent astronomical body | Major astronomical body to which the subject belongs | Item | Direct, in its own column | Verified. An orbital or parent relationship carries different meaning from an intended destination |
| Spacecraft | [P1876](https://www.wikidata.org/wiki/Property:P1876) | vessel | Vessel involved in a mission, journey, or event | Item | Direct and qualifier on a matched rocket launch | Verified. Wikidata can name a specific vessel or a vehicle class |
| Spacecraft | [P527](https://www.wikidata.org/wiki/Property:P527) | has part(s) | Part belonging to the subject | Item | Direct, with a spacecraft type guard on the part | Verified for explicitly typed spacecraft parts |
| Spacecraft | [P361](https://www.wikidata.org/wiki/Property:P361) | part of | Whole to which the subject belongs | Item | Inverse direct, with a spacecraft type guard on the member | Verified. [Galileo spacecraft](https://www.wikidata.org/wiki/Q105425030) points to the mission |
| Launch vehicle | [P375](https://www.wikidata.org/wiki/Property:P375) | space launch vehicle | Type of rocket or vehicle used to launch the payload into space | Item | Direct | Verified. Kept in its own field |
| Country | [P17](https://www.wikidata.org/wiki/Property:P17) | country | Sovereign state associated with the subject's location | Item | Direct | Verified as the item-level country statement. The collector does not treat it as operator nationality, country of origin, or a general country-of-operation mapping |
| Country of origin | [P495](https://www.wikidata.org/wiki/Property:P495) | country of origin | Country where the item originated | Item | Candidate main property, excluded | Verified as a different concept from P17. No fallback from origin to country |
| Mission status and state of use | [P5817](https://www.wikidata.org/wiki/Property:P5817) | state of use | Present use state of an item, such as in use or out of service | Item | Direct, in the separate `state_of_use` column | Verified for use state. It cannot supply general mission lifecycle or outcome. [Sentinel-1B example](https://www.wikidata.org/wiki/Q23818223) |
| Mission status | [P2501](https://www.wikidata.org/wiki/Property:P2501) | results | Results of a competition such as sports or elections | Item | Candidate main property, excluded | Unsupported as a general space mission status. `mission_status` is reserved and blank |
| Official website | [P856](https://www.wikidata.org/wiki/Property:P856) | official website | URL of the current or former official website | URL | Direct | Verified. The collector does not check whether a URL still works |

The spacecraft field also includes the collected item itself when Wikidata explicitly types it as [spacecraft](https://www.wikidata.org/wiki/Q40218) or one of its subclasses. The same QID can therefore occur as the row key and as a spacecraft value. The collector also keeps mission names and descriptions in English. It attaches English labels to entity values where available and retains the original entity URI when a label is missing. A projected field uses a union of single-value bindings and a shared optional label lookup. Identical values within a field collapse to one entry. The archive retains the response bindings.

Mission QIDs come from returned item URIs. The export builds the Wikidata item page URL from each QID and records the UTC retrieval time. It does not infer status from dates, missing data, or hardware state. Dates retain WDQS lexical values and the export does not expose time precision or claim-level references.

## Live pilot comparison

The [first pilot](../data/evaluation/wikidata_collection_report.json) and [audited pilot](../data/evaluation/wikidata_query_audit_report.json) returned the same 20 Wikidata IDs. The audited run took eight requests with no retries, failures, or duplicate occurrences. Its [extracted CSV](../data/raw/wikidata/run-7fh0qa94/missions.csv) and raw responses are in a separate run directory.

| Field | First pilot | Audited pilot |
| --- | ---: | ---: |
| Wikidata ID | 100% | 100% |
| Mission name | 100% | 100% |
| Description | 90% | 90% |
| Operating agency | 55% | 55% |
| Launch date | 80% | 80% |
| End date | 10% | 0% |
| Mission type | 100% | 100% |
| Destination | 55% | 55% |
| Spacecraft | 15% | 75% |
| Launch vehicle | 75% | 75% |
| Country | 40% | 40% |
| Mission status | 0% | 0% (unsupported) |
| Official website | 15% | 15% |
| Parent astronomical body | Uncollected | 5% |
| State of use | Uncollected | 0% |
| Wikidata source URL | 100% | 100% |
| Retrieval timestamp | 100% | 100% |

The baseline end dates for the 2nd visiting mission to the ISS and Mars-Aster came from direct P582 values. The audited pilot requires a dated mission termination statement and found none in the 20-item sample. A separate read-only check with the audited query returned termination dates for [Cassini–Huygens](https://www.wikidata.org/wiki/Q165585) on 2017-09-15 and [Mars Pathfinder](https://www.wikidata.org/wiki/Q201771) on 1998-03-10. Mars Pathfinder's earlier surface-exploration end was excluded. These two check items are outside the pilot.

The typed spacecraft paths account for the increase from three to 15 populated spacecraft rows. EscaPADE lists two spacecraft, Blue and Gold. Mariner 4 is explicitly typed as a spacecraft and appears as its own spacecraft value. Its destination is Mars, and its separately reported parent astronomical body is the Sun. Launch and destination coverage held steady under the revised mappings. These percentages describe this sample and depend on Wikidata's class hierarchy and statement coverage.
