import unittest

from pipeline.integration.source_linker import link_sources


def entity(identifier, label):
    return dict(canonical_entity_id=identifier, canonical_name=label, aliases=[], entity_type="mission")


class SourceLinkTests(unittest.TestCase):
    def test_literal_link_and_claim_status(self):
        sources = [dict(source_record_id="ntrs_evidence:fixture", url="https://example.org/report",
                        fields={"title": "Analysis for Example Orbiter-2"},
                        review_status="candidate_unverified")]
        links, unmatched = link_sources([entity("2", "Example Orbiter-2"), entity("3", "Example Orbiter-3")],
                                         sources)
        self.assertEqual(unmatched, [])
        self.assertEqual(len(links), 1)
        self.assertEqual(links[0]["link_status"], "confirmed")
        self.assertEqual(links[0]["source_review_status"], "candidate_unverified")
        self.assertEqual(links[0]["evidence_reference"][0]["url"], sources[0]["url"])

    def test_ambiguous_or_missing_reference(self):
        entities = [entity("a", "Example Probe"), entity("b", "Example Probe")]
        sources = [dict(source_record_id="llis:1", url="", fields={"subject": "Example Probe"}),
                   dict(source_record_id="ntrs:2", url="", fields={"title": "General testing"})]
        links, unmatched = link_sources(entities, sources)
        self.assertEqual([link["link_status"] for link in links], ["ambiguous", "ambiguous"])
        self.assertEqual(unmatched, ["ntrs:2"])
