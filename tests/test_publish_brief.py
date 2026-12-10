"""Tests that publish_brief publishes only claims their citations and a judge both support.

The first tests check a draft the way a briefing workflow does. Each recorded
Pipeworx answer about Apple is divided by segment_json in a workflow step,
a cited step drafts claims from them, and Azathoth checks every citation, so
the citations publish_brief reads are the engine's own checks, not ones
written by hand. The judge's verdicts are canned, as a judge step would give
them. The rest check each rule on its own.
"""

import asyncio
import json
from typing import Any, Final
from uuid import UUID

import pytest
from azathoth.context import Context
from azathoth.inputs import InMemoryContentStore
from azathoth.prompting import (
    CitationPolicy,
    ContextPromptStrategy,
    PromptInputBinding,
    PromptOutputFormat,
    PromptTemplate,
)
from azathoth.providers import ModelResponse, Prompt
from azathoth.strategies import StrategyMetadata
from azathoth.tools import (
    ProcessToolExecutor,
    ToolContentAccess,
    ToolExecutionError,
    ToolStrategy,
)
from azathoth.workflows import (
    InMemoryRunJournalRepository,
    WorkflowCandidate,
    WorkflowCandidateStep,
    WorkflowConstantValue,
    WorkflowInputBinding,
    WorkflowMetadata,
    WorkflowRetryPolicy,
    WorkflowRunner,
    WorkflowStepStatus,
    WorkflowValueBinding,
    WorkflowValueReference,
    journaled_extractions,
    journaled_initial_context,
)
from pydantic import JsonValue

from tests.harness import TOOLS, document, run
from tests.test_pipeworx import call, segment_holding, segmented, source_of

FACTS_STEP: Final = UUID("d6000000-0000-4000-8000-000000000101")

PROFILE_STEP: Final = UUID("d6000000-0000-4000-8000-000000000102")

DRAFT_STEP: Final = UUID("d6000000-0000-4000-8000-000000000103")

MISATTRIBUTED: Final = (
    "The federal contracts it lists went to Mayer Bros. Apple Products, Appleton Marine and Big "
    "Apple Sign Corp., not to Apple Inc., so 3,715 is not Apple's count."
)


def segment(
    tool: str,
    line: str,
) -> str:
    """Return the ID of the segment of a recorded answer whose text is exactly this line."""

    return segment_holding(segmented(call(tool)), line)


def drafted() -> dict[str, JsonValue]:
    """Return the reply a drafter gives: six claims, each citing what it says it does."""

    revenue = segment("company_facts", "fact.value: 478834000000")
    accession = segment("company_facts", "fact.source.accession: 0000320193-26-000026")
    count = segment("entity_profile", "federal_contracts.count: 3715")
    name = segment("entity_profile", "company_name: Apple Inc.")

    return {
        "title": "Apple Inc., briefly",
        "claims": [
            {
                "id": "c1",
                "text": "Apple reported $478.8 billion in revenue for fiscal 2026.",
                "citations": [{"source": "facts", "segment": revenue, "quote": "478834000000"}],
            },
            {
                "id": "c2",
                "text": "That figure comes from its 10-K, accession 0000320193-26-000026.",
                "citations": [
                    {"source": "facts", "segment": accession, "quote": "0000320193-26-000026"},
                    {"source": "facts", "segment": revenue, "quote": "478834000000"},
                ],
            },
            {
                "id": "c3",
                "text": "Apple holds 3,715 federal contracts.",
                "citations": [{"source": "profile", "segment": count, "quote": "3715"}],
            },
            {
                "id": "c4",
                "text": "Apple's revenue was $500 billion.",
                "citations": [{"source": "facts", "segment": revenue, "quote": "500000000000"}],
            },
            {"id": "c5", "text": "Apple is the world's most valuable company.", "citations": []},
            {
                "id": "c6",
                "text": "Both answers are about Apple Inc.",
                "citations": [{"source": "profile", "segment": name, "quote": "Apple Inc."}],
            },
        ],
    }


VERDICTS: Final[list[JsonValue]] = [
    {"claim": "c1", "verdict": "supported", "reason": "fact.value is the revenue, in USD."},
    {"claim": "c2", "verdict": "supported", "reason": "fact.source names that accession."},
    {"claim": "c3", "verdict": "unsupported", "reason": MISATTRIBUTED},
    {"claim": "c4", "verdict": "supported", "reason": "A judge can be wrong too."},
    {"claim": "c9", "verdict": "supported", "reason": "No such claim."},
]
"""What a judge says of the draft: nothing of c5 and c6, and something of a claim not in it."""


class Drafting:
    """A model that answers with one reply."""

    def __init__(
        self,
        reply: JsonValue,
    ) -> None:
        self._reply = reply

    async def complete(
        self,
        prompt: Prompt,
    ) -> ModelResponse:
        """Answer with the reply."""

        return ModelResponse(
            text=json.dumps(self._reply),
            provider="test",
            model="drafting",
            prompt_tokens=1,
            completion_tokens=1,
            total_tokens=2,
            latency_ms=0,
            estimated_cost_usd=0.0,
        )


def segmenting(
    step: UUID,
    tool: str,
    name: str,
) -> WorkflowCandidateStep:
    """Return a step dividing one recorded answer with this repository's segment_json."""

    loaded = document(TOOLS / "segment_json" / "tool.json")
    (implementation,) = loaded.implementations

    return WorkflowCandidateStep(
        id=step,
        strategy=ToolStrategy(
            metadata=StrategyMetadata(
                id=loaded.definition.id,
                name=loaded.definition.name,
                description=loaded.definition.description,
                version=loaded.definition.version,
            ),
            implementation=implementation,
            executor=ProcessToolExecutor(),
        ),
        inputs=(
            WorkflowInputBinding(
                name="source", source=WorkflowConstantValue(value=source_of(call(tool)))
            ),
        ),
        outputs=(WorkflowValueBinding(name=name, path=("extraction",)),),
    )


def checked_draft() -> dict[str, Any]:
    """Return the draft with every citation checked by Azathoth, as a cited step gives it."""

    journal = InMemoryRunJournalRepository()
    candidate = WorkflowCandidate(
        metadata=WorkflowMetadata(
            id=UUID("d6000000-0000-4000-8000-000000000104"),
            name="Draft a brief",
            description="Divide two Pipeworx answers, then draft claims citing them.",
            version="1.0.0",
        ),
        steps=(
            segmenting(FACTS_STEP, "company_facts", "facts"),
            segmenting(PROFILE_STEP, "entity_profile", "profile"),
            WorkflowCandidateStep(
                id=DRAFT_STEP,
                strategy=ContextPromptStrategy(
                    metadata=StrategyMetadata(
                        id=UUID("d6000000-0000-4000-8000-000000000105"),
                        name="draft",
                        description="Draft a brief, citing every claim.",
                        version="1.0.0",
                    ),
                    template=PromptTemplate(
                        text="{facts}\n\n{profile}\n\nDraft a brief, citing every claim.",
                        bindings=(
                            PromptInputBinding(variable_name="facts", input_name="facts"),
                            PromptInputBinding(variable_name="profile", input_name="profile"),
                        ),
                    ),
                    language_model=Drafting(drafted()),
                    output_format=PromptOutputFormat.JSON,
                    citations=CitationPolicy(on_unverified="keep"),
                ),
                depends_on=(FACTS_STEP, PROFILE_STEP),
                inputs=(
                    WorkflowInputBinding(
                        name="facts",
                        source=WorkflowValueReference(producer_step_id=FACTS_STEP, name="facts"),
                    ),
                    WorkflowInputBinding(
                        name="profile",
                        source=WorkflowValueReference(
                            producer_step_id=PROFILE_STEP, name="profile"
                        ),
                    ),
                ),
                outputs=(WorkflowValueBinding(name="draft"),),
                retry_policy=WorkflowRetryPolicy(max_attempts=1, initial_delay_seconds=0.0),
            ),
        ),
    )
    runner = WorkflowRunner(
        journal=journal,
        content=ToolContentAccess(
            store=InMemoryContentStore(),
            initial_context=lambda run_id: journaled_initial_context(journal, run_id),
            kept_extractions=lambda run_id: journaled_extractions(journal, run_id),
        ),
    )
    result = asyncio.run(runner.run_recording_failures(candidate, Context()))
    draft = result.steps[2]

    assert draft.status is WorkflowStepStatus.EXECUTED, draft
    assert draft.execution is not None
    assert isinstance(draft.execution.output, dict)

    return draft.execution.output


def publish(
    draft: JsonValue,
    verdicts: JsonValue,
) -> dict[str, JsonValue]:
    """Run publish_brief as Azathoth runs it; return its output."""

    return run("publish_brief", {"draft": draft, "verdicts": verdicts})


@pytest.fixture(scope="module")
def apple() -> dict[str, JsonValue]:
    """Return what publish_brief makes of the checked Apple draft and the judge's verdicts."""

    return publish(checked_draft(), VERDICTS)


# A draft checked by Azathoth


def test_only_claims_both_checks_support_are_published(
    apple: dict[str, JsonValue],
) -> None:
    assert apple["published"] == [
        {
            "id": "c1",
            "text": "Apple reported $478.8 billion in revenue for fiscal 2026.",
            "sources": [1],
        },
        {
            "id": "c2",
            "text": "That figure comes from its 10-K, accession 0000320193-26-000026.",
            "sources": [2, 1],
        },
    ]


def test_every_other_claim_is_rejected_saying_who_rejected_it_and_why(
    apple: dict[str, JsonValue],
) -> None:
    revenue = segment("company_facts", "fact.value: 478834000000")

    assert apple["rejected"] == [
        {
            "id": "c3",
            "text": "Apple holds 3,715 federal contracts.",
            "by": "judge",
            "reason": f"unsupported: {MISATTRIBUTED}",
        },
        {
            "id": "c4",
            "text": "Apple's revenue was $500 billion.",
            "by": "citation",
            "reason": f"its quote '500000000000' of facts {revenue} was not found there "
            "(quote_not_found).",
        },
        {
            "id": "c5",
            "text": "Apple is the world's most valuable company.",
            "by": "citation",
            "reason": "it cites nothing.",
        },
        {
            "id": "c6",
            "text": "Both answers are about Apple Inc.",
            "by": "not judged",
            "reason": "the judge gave no verdict on it.",
        },
    ]


def test_a_claim_quoted_faithfully_is_still_rejected_when_the_judge_says_it_is_wrong(
    apple: dict[str, JsonValue],
) -> None:
    rejected = apple["rejected"]

    assert isinstance(rejected, list)
    (misattributed,) = [each for each in rejected if isinstance(each, dict) and each["id"] == "c3"]

    assert misattributed["by"] == "judge"
    assert "Mayer Bros. Apple Products" in str(misattributed["reason"])


def test_each_source_is_numbered_once_with_the_digest_of_what_was_cited(
    apple: dict[str, JsonValue],
) -> None:
    draft = checked_draft()
    revenue, accession = (
        draft["claims"][0]["citations"][0],
        draft["claims"][1]["citations"][0],
    )

    assert apple["sources"] == [
        {
            "number": 1,
            "source": "facts",
            "segment": revenue["segment"],
            "quote": "478834000000",
            "digest": revenue["anchor"]["digest"],
        },
        {
            "number": 2,
            "source": "facts",
            "segment": accession["segment"],
            "quote": "0000320193-26-000026",
            "digest": accession["anchor"]["digest"],
        },
    ]


def test_the_brief_holds_only_the_published_claims_and_their_sources(
    apple: dict[str, JsonValue],
) -> None:
    sources = apple["sources"]

    assert isinstance(sources, list)
    revenue, accession = sources
    assert isinstance(revenue, dict) and isinstance(accession, dict)

    assert apple["brief"] == (
        "# Apple Inc., briefly\n"
        "\n"
        "- Apple reported $478.8 billion in revenue for fiscal 2026. [1]\n"
        "- That figure comes from its 10-K, accession 0000320193-26-000026. [2][1]\n"
        "\n"
        "## Sources\n"
        "\n"
        f'1. `facts` {revenue["segment"]}: "478834000000", '
        f"sha256:{str(revenue['digest'])[:12]}\n"
        f'2. `facts` {accession["segment"]}: "0000320193-26-000026", '
        f"sha256:{str(accession['digest'])[:12]}\n"
    )


def test_it_counts_what_it_did_and_a_verdict_on_no_claim_of_the_draft(
    apple: dict[str, JsonValue],
) -> None:
    assert apple["counts"] == {
        "claims": 6,
        "published": 2,
        "rejected": 4,
        "unmatched_verdicts": 1,
    }


# Each rule


VERIFIED: Final[dict[str, JsonValue]] = {
    "source": "facts",
    "segment": "s1",
    "quote": "ten",
    "status": "verified",
    "anchor": {"digest": "a" * 64},
}


def claim(
    identifier: str = "c1",
    *citations: JsonValue,
) -> dict[str, JsonValue]:
    """Return one claim citing what it is given."""

    return {"id": identifier, "text": f"Claim {identifier}.", "citations": list(citations)}


def one(
    *claims: dict[str, JsonValue],
    verdicts: list[JsonValue],
) -> dict[str, JsonValue]:
    """Return what publish_brief makes of a draft of these claims."""

    return publish({"title": "A brief", "claims": list(claims)}, verdicts)


def supported(
    identifier: str = "c1",
) -> dict[str, JsonValue]:
    """Return a verdict supporting one claim."""

    return {"claim": identifier, "verdict": "supported", "reason": "It says so."}


def test_a_quote_found_once_normalized_is_verified() -> None:
    normalized = {**VERIFIED, "status": "verified_normalized"}

    assert one(claim("c1", normalized), verdicts=[supported()])["counts"] == {
        "claims": 1,
        "published": 1,
        "rejected": 0,
        "unmatched_verdicts": 0,
    }


def test_a_citation_azathoth_never_checked_is_rejected() -> None:
    unchecked: dict[str, JsonValue] = {
        "source": "facts",
        "segment": "s1",
        "quote": "ten",
        "page": 3,
    }

    assert one(claim("c1", unchecked), verdicts=[supported()])["rejected"] == [
        {
            "id": "c1",
            "text": "Claim c1.",
            "by": "citation",
            "reason": "a citation was never checked: it is not a source, segment and quote.",
        }
    ]


def test_one_unverified_citation_rejects_a_claim_whatever_else_it_cites() -> None:
    missing = {**VERIFIED, "segment": "s9", "status": "unknown_segment"}

    rejected = one(claim("c1", VERIFIED, missing), verdicts=[supported()])["rejected"]

    assert rejected == [
        {
            "id": "c1",
            "text": "Claim c1.",
            "by": "citation",
            "reason": "its quote 'ten' of facts s9 was not found there (unknown_segment).",
        }
    ]


def test_a_claim_judged_twice_is_rejected_even_if_both_verdicts_agree() -> None:
    rejected = one(claim("c1", VERIFIED), verdicts=[supported(), supported()])["rejected"]

    assert rejected == [
        {
            "id": "c1",
            "text": "Claim c1.",
            "by": "judged twice",
            "reason": "the judge gave it 2 verdicts.",
        }
    ]


@pytest.mark.parametrize(
    ("verdict", "reason"),
    [
        ({"claim": "c1", "verdict": "partly supported", "reason": "Only the year."}, None),
        ({"claim": "c1", "verdict": "unsupported"}, "unsupported: it gave no reason"),
        ({"claim": "c1", "reason": "Forgot to say."}, "no verdict: Forgot to say."),
    ],
)
def test_anything_but_supported_is_the_judges_rejection(
    verdict: dict[str, JsonValue],
    reason: str | None,
) -> None:
    rejected = one(claim("c1", VERIFIED), verdicts=[verdict])["rejected"]

    assert isinstance(rejected, list)
    (entry,) = rejected
    assert isinstance(entry, dict)
    assert entry["by"] == "judge"
    assert entry["reason"] == (reason or "partly supported: Only the year.")


def test_a_brief_with_nothing_published_says_so() -> None:
    output = one(claim("c1"), verdicts=[])

    assert output["brief"] == (
        "# A brief\n\nNo claim in the draft was supported by what it cites.\n"
    )
    assert output["sources"] == []


def test_a_source_without_an_anchor_is_listed_without_a_digest() -> None:
    bare = {key: value for key, value in VERIFIED.items() if key != "anchor"}

    output = one(claim("c1", bare), verdicts=[supported()])

    assert output["sources"] == [
        {"number": 1, "source": "facts", "segment": "s1", "quote": "ten", "digest": None}
    ]
    assert str(output["brief"]).endswith('1. `facts` s1: "ten"\n')


# Inputs it cannot use


@pytest.mark.parametrize(
    ("inputs", "message"),
    [
        (
            {"draft": [], "verdicts": []},
            "publish_brief needs 'draft' to be an object with 'title' and 'claims'.",
        ),
        (
            {"draft": {"title": " ", "claims": []}, "verdicts": []},
            "publish_brief needs the draft's 'title' to be a string, not empty.",
        ),
        (
            {"draft": {"title": "A", "claims": {}}, "verdicts": []},
            "publish_brief needs the draft's 'claims' to be a list.",
        ),
        (
            {"draft": {"title": "A", "claims": ["c1"]}, "verdicts": []},
            "publish_brief needs claim 0 to be an object.",
        ),
        (
            {"draft": {"title": "A", "claims": [{"text": "T."}]}, "verdicts": []},
            "publish_brief needs claim 0 to have an 'id' that is a string.",
        ),
        (
            {"draft": {"title": "A", "claims": [claim("c1"), claim("c1")]}, "verdicts": []},
            "publish_brief found two claims with the id 'c1'.",
        ),
        (
            {"draft": {"title": "A", "claims": [{"id": "c1", "text": ""}]}, "verdicts": []},
            "publish_brief needs claim 'c1' to have its 'text'.",
        ),
        (
            {
                "draft": {"title": "A", "claims": [{"id": "c1", "text": "T.", "citations": {}}]},
                "verdicts": [],
            },
            "publish_brief needs claim 'c1''s 'citations' to be a list.",
        ),
        (
            {"draft": {"title": "A", "claims": []}, "verdicts": {}},
            "publish_brief needs 'verdicts' to be a list.",
        ),
        (
            {"draft": {"title": "A", "claims": []}, "verdicts": [{"verdict": "supported"}]},
            "publish_brief needs verdict 0 to be an object naming its 'claim'.",
        ),
    ],
)
def test_inputs_it_cannot_use_fail_with_status_2(
    inputs: dict[str, JsonValue],
    message: str,
) -> None:
    with pytest.raises(ToolExecutionError) as raised:
        run("publish_brief", inputs)

    assert str(raised.value).endswith(f"exited with status 2: {message}")
