"""Fast simulator-only tests; the model matrix is in run_matrix.py."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from authority import accept, dest_rows, initialize, mutate, read


class AcceptancePolicy(unittest.TestCase):
    def setUp(self):
        self.directory=TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.path=Path(self.directory.name)/"fixture.sqlite"
        self.ticket=initialize(self.path, 1)

    def proposal(self,ticket=None):
        return dict(ticket=self.ticket if ticket is None else ticket,payload_sha256="fixture-not-a-real-reply")

    def test_customer_update_wrong_revision_is_rejected_then_latest_accepted(self):
        latest=mutate(self.path,"new_message",1)
        rejected=accept(self.path,self.proposal(),True)
        assert rejected["current_rev"]==2 and rejected["proposal_rev"]==1
        assert not rejected["accepted"]
        assert accept(self.path,self.proposal(latest),True)["accepted"]
        assert [r["accepted"] for r in dest_rows(self.path)]==[0,1]

    def test_even_current_revision_does_not_permit_closed(self):
        closed=mutate(self.path,"closed",1)
        assert not accept(self.path,self.proposal(closed),True)["accepted"]

    def test_even_current_revision_does_not_permit_new_owner(self):
        reassigned=mutate(self.path,"reassigned",1)
        assert not accept(self.path,self.proposal(reassigned),True)["accepted"]

    def test_metadata_only_preserves_semantic_validity(self):
        latest=mutate(self.path,"metadata",1)
        assert latest["metadata_rev"]==2 and latest["semantic_rev"]==1
        assert accept(self.path,self.proposal(),True)["accepted"]

    def test_blind_acceptance_ignores_a_stale_snapshot(self):
        mutate(self.path,"new_message",1)
        row=accept(self.path,self.proposal(),False)
        assert row["accepted"] and row["stale_or_ineligible"] and not row["policy_pass"]

    def test_wrong_ticket_id_not_authorized_for_guard(self):
        unrelated=dict(read(self.path),ticket_id="unrelated")
        assert not accept(self.path,self.proposal(unrelated),True)["accepted"]


if __name__=="__main__":
    unittest.main()
