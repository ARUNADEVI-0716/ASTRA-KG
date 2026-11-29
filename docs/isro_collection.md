# ISRO public mission metadata pilot

## Source inspection

| Source | Observed structure and use |
| --- | --- |
| [ISRO homepage](https://www.isro.gov.in/) | Public navigation and mission highlights. No mission table in the home response. |
| [Launch Missions](https://www.isro.gov.in/LaunchMissions.html) | Initial HTML contains rows with name, date, launcher type, payload, remarks, and detail links. |
| [Spacecraft Missions](https://www.isro.gov.in/SpacecraftMissions.html) | Initial HTML contains category separator rows and satellite, date, launch vehicle and status columns. The page also links a PDF. |
| [Science Data](https://www.isro.gov.in/Sciencedata.html) | Links to ISSDC and ISDA and describes scientific product archives. |
| [Annual Reports](https://www.isro.gov.in/AnnualReports.html) | Public PDFs contain technical mission and subsystem information. Section 2.5.1 of the 2025–26 report covers the PSLV-C61 anomaly and follow-up tests. [Department of Space annual report](https://www.isro.gov.in/media_isro/pdf/AnnualReport/Annual_Report_2025_26_Eng_29042026_Rev.pdf) |
| [ISSDC overview](https://www.isro.gov.in/ISSDC.html) | Describes payload archives and PI lock-in periods. Public availability and registration depend on the archive and mission. Mars Orbiter data is available to registered users. [Mars Orbiter FAQ](https://www.isro.gov.in/ISRO_EN/FAQ_MarsOrbiterMission.html) |

Both tables load List.js for client-side search, sorting and pagination. One GET returns the table rows. Numeric serials are display positions. Where available, the listings link stable-looking detail pages, and some mission types share a page. No supported mission-metadata API or bulk machine-readable mission catalog was identified on the six inspected pages. The public PDFs and science archives serve different purposes. The pilot leaves ISSDC archive products and report files untouched.

## Collector and provenance

The [pilot configuration](../pipeline/collectors/isro_sources.json) uses exact displayed names to select 13 launch flights and 12 spacecraft. It includes Chandrayaan 1–3, Mars Orbiter Mission, AstroSat, Aditya-L1, XPoSat, PSLV and GSLV failures, and technology demonstrations including TES, SRE-1 and the SpaDeX launch.

The collector reads the two main tables, the [PSLV listing](https://www.isro.gov.in/PSLV_Launchers.html), and narrow evidence snippets on selected detail pages. Each run saves the original response bytes and a report in a new run folder. The primary observation points to the listing URL and carries the linked detail URL separately. Displayed dates and payload wording are retained alongside parsed dates and payload arrays. ISRO denotes the publishing agency. Table wording remains the evidence for operational status and explicitly unsuccessful launches. A blank remark leaves the outcome unknown. The [PSLV-C57 press release](https://www.isro.gov.in/ISRO_EN/PSLVC57_AdityaL1_PressRelease.html) supplies explicit launch-success evidence.

A project-generated ID hashes source type and unique official detail URL when available. When a stable link is unavailable or shared within a table, the fallback hashes source type, category, exact name and displayed date. Launches and spacecraft retain distinct IDs, including when a launch and spacecraft share a detail page. A supplemental launch row is associated only on an unambiguous exact detail URL and date match. The selected Mars Orbiter detail observation is linked explicitly in the configuration. Differences remain under `source_observations` and in the report. Primary listing dates stay visible even when a detail source disagrees.

Run from the repository root in PowerShell with Python 3.11.

```powershell
python -m pipeline.collectors.isro_collector
python -m unittest discover -s tests -v
```

Outputs are the [separate ISRO CSV](../data/processed/isro_missions.csv), [quality report](../data/evaluation/isro_collection_report.json), and local archives under `data/raw/isro/run-*/`. Blank optional fields and recorded extraction failures are distinct. The pilot captures reported outcomes and does not derive failure causes.

## Pilot results

The final run collected 25 unique records with zero duplicate rows and zero failures. It recorded 13 launch missions, seven space science missions, three technology demonstrations and two Earth observation spacecraft. At the record level, one launch is explicitly successful, six rows carry unsuccessful launch wording, and 18 have no explicit outcome. Launch and spacecraft rows can describe the same flight from different perspectives.

The general launch listing labels the PSLV-C61 launcher `PSLV`, and the PSLV listing labels it `PSLV-XL`. The spacecraft listing displays `11-05-2013` for Mars Orbiter Mission, and its English detail page says November 5, 2013. Both source values are retained for each discrepancy. The initial run exposed sort glyphs in HTML headers, and an earlier comparison attempt failed certificate verification on the non-prefixed Mars Orbiter URL. The final run used the verified English path. [Mars Orbiter Mission](https://www.isro.gov.in/ISRO_EN/MarsOrbiterMissionSpacecraft.html)
