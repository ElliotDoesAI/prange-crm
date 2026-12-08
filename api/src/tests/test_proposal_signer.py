from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch
from uuid import uuid4

import pytest

from src.integrations import docuseal
from src.services._errors import Conflict
from src.services.commercial._proposals import ProposalWorkflows


@pytest.mark.asyncio
@pytest.mark.parametrize("roles", [[], ["Customer", "Sender"], ["Customer"]])
async def test_proposals_require_exactly_one_actual_signer(roles):
    db = AsyncMock()
    db.add = Mock()
    workflow = ProposalWorkflows(SimpleNamespace(db=db, organization_id=uuid4()))
    contact = SimpleNamespace(
        id=uuid4(), full_name="Example Contact", email="contact@example.com", company=None
    )
    data = {"contact_id": contact.id, "template_id": 5, "send_email": True}
    with (
        patch.object(workflow, "_load_contact", AsyncMock(return_value=contact)),
        patch.object(workflow, "_validate_opportunity", AsyncMock()),
        patch.object(docuseal, "is_configured", return_value=True),
        patch.object(
            docuseal,
            "get_template",
            AsyncMock(
                return_value={
                    "name": "Agreement",
                    "submitters": [{"name": name} for name in roles],
                }
            ),
        ),
        patch.object(
            docuseal,
            "create_submission_from_template",
            AsyncMock(return_value={"submission_id": 42}),
        ) as send,
        patch("src.services.commercial._proposals.record", AsyncMock()) as timeline,
    ):
        if len(roles) != 1:
            with pytest.raises(Conflict):
                await workflow.create(data)
            send.assert_not_awaited()
            return
        proposal = await workflow.create(data)
    assert send.await_args.kwargs["submitter"] == {
        "role": "Customer",
        "name": contact.full_name,
        "email": contact.email,
    }
    assert proposal.status == "sent" and proposal.signed_at is None
    assert set(proposal.meta) == {"template_name", "prefilled_fields", "prospect_role"}
    assert timeline.await_args.kwargs["kind"] == "proposal_sent"


@pytest.mark.asyncio
async def test_generator_refuses_multiple_signers_before_creating_checkout():
    from src.services.commercial import _proposals

    db = AsyncMock()
    db.execute.return_value = Mock(
        scalar_one_or_none=Mock(return_value=SimpleNamespace(active=True))
    )
    workflow = ProposalWorkflows(SimpleNamespace(db=db, organization_id=uuid4()))
    with (
        patch.object(_proposals.settings, "docuseal_master_template_id", 5),
        patch.object(docuseal, "is_configured", return_value=True),
        patch.object(
            docuseal,
            "get_template",
            AsyncMock(
                return_value={
                    "submitters": [{"name": "Recipient"}, {"name": "Sender"}],
                }
            ),
        ),
        patch.object(workflow, "_ensure_checkout_link", AsyncMock()) as checkout,
        patch.object(docuseal, "create_submission_from_template", AsyncMock()) as signing,
    ):
        with pytest.raises(Conflict):
            await workflow.generate({"offer_id": uuid4()})
    checkout.assert_not_awaited()
    signing.assert_not_awaited()
