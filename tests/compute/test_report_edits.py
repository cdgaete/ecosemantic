from __future__ import annotations

import uuid

import pytest
from pydantic import ValidationError

from ecosemantic.compute.report_edits import (
    with_block,
    with_block_moved,
    with_block_replaced,
    with_group,
    with_group_changed,
    with_hashes,
    with_image,
    with_source,
    with_source_changed,
    without_block,
    without_group,
    without_source,
)
from ecosemantic.errors import Invalid, NotFound
from ecosemantic.ports.images import ReportImage
from ecosemantic.ports.reports import (
    ComparisonBlock,
    ContributionBlock,
    NamedGroup,
    NarrativeBlock,
    ProductImageBlock,
    ReportDocument,
    ReportedSeparately,
    RollupBlock,
    SourceRef,
    TitlePins,
)

REPORT = uuid.UUID(int=1)
MIX = uuid.UUID(int=2)
GRID = uuid.UUID(int=3)
SPARE = uuid.UUID(int=4)
HASH = "a" * 64
OTHER = "b" * 64


def source(alias: str = "mix", *, hashed: bool = True) -> SourceRef:
    return SourceRef(
        alias=alias,
        product_system_id={"mix": MIX, "grid": GRID}.get(alias, SPARE),
        content_hash=HASH if hashed else None,
    )


def document() -> ReportDocument:
    return ReportDocument(
        id=REPORT,
        title="Portfolio 2026",
        sources=[source("mix"), source("grid"), source("spare")],
        groups=[
            NamedGroup(
                id="results",
                title="Results",
                blocks=[
                    ComparisonBlock(id="matrix", aliases=["mix", "grid"], method_ids=["gwp"]),
                    RollupBlock(id="rollup", aliases=["mix"], method_id="gwp", by="stage"),
                ],
            ),
            NamedGroup(
                id="notes",
                title="Notes",
                description="What the figures say.",
                blocks=[NarrativeBlock(id="prose", body="Together they emit {{total:matrix}}.")],
            ),
        ],
    )


def test_a_source_is_appended_to_the_report() -> None:
    changed = with_source(document(), source("third"))
    assert [held.alias for held in changed.sources] == ["mix", "grid", "spare", "third"]


def test_a_source_of_an_alias_the_report_holds_is_refused() -> None:
    with pytest.raises(Invalid, match="holds a source 'mix' already"):
        with_source(document(), source("mix"))


def test_a_source_naming_no_content_hash_is_refused() -> None:
    with pytest.raises(Invalid, match="names no content hash"):
        with_source(document(), source("third", hashed=False))


def test_a_source_change_leaves_each_field_a_none() -> None:
    held = with_source(document(), source("third"))
    changed = with_source_changed(held, "third", None, None, None, None, None, None)
    third = changed.source("third")
    assert third == held.source("third")


def test_a_source_change_sets_the_fields_it_gives() -> None:
    changed = with_source_changed(
        document(), "mix", 2.5, "base", "cradle", {"country": "CL"}, None, None
    )
    held = changed.source("mix")
    assert held.quantity == 2.5
    assert held.variant == "base"
    assert held.role == "cradle"
    assert held.metadata == {"country": "CL"}


def test_an_empty_text_clears_a_variant_and_a_role() -> None:
    held = with_source_changed(
        document(), "mix", None, "base", "cradle", {"country": "CL"}, None, None
    )
    changed = with_source_changed(held, "mix", None, "", "", None, None, None)
    mix = changed.source("mix")
    assert mix.variant is None
    assert mix.role is None
    assert mix.metadata == {"country": "CL"}


def test_a_source_change_replaces_the_whole_metadata_mapping() -> None:
    held = with_source_changed(
        document(), "mix", None, None, None, {"country": "CL", "year": 2026}, None, None
    )
    changed = with_source_changed(held, "mix", None, None, None, {"year": 2027}, None, None)
    assert changed.source("mix").metadata == {"year": 2027}


def test_a_source_change_takes_the_reported_choice_whole_and_replaces_it_whole() -> None:
    choice = ReportedSeparately(avoided_products=True, stages=["D"], label="D")
    held = with_source_changed(document(), "mix", None, None, None, None, None, choice)
    assert held.source("mix").reported_separately == choice
    replacement = ReportedSeparately(avoided_products=False, stages=[], label="")
    changed = with_source_changed(held, "mix", None, None, None, None, None, replacement)
    assert changed.source("mix").reported_separately == replacement


def test_a_new_source_keeps_its_reported_choice_whole() -> None:
    choice = ReportedSeparately(avoided_products=True, stages=["D"], label="D")
    source_ref = source("third").model_copy(update={"reported_separately": choice})
    changed = with_source(document(), source_ref)
    assert changed.source("third").reported_separately == choice


def test_a_quantity_that_is_not_greater_than_zero_is_the_model_refusal() -> None:
    with pytest.raises(Invalid, match="quantity is finite and greater than 0"):
        with_source_changed(document(), "mix", 0.0, None, None, None, None, None)


def test_a_source_is_refused_for_removal_while_a_block_names_it() -> None:
    with pytest.raises(Invalid, match=r"blocks \['matrix', 'rollup'\] name source 'mix'"):
        without_source(document(), "mix")


def test_a_source_no_block_names_is_removed() -> None:
    changed = without_source(document(), "spare")
    assert [held.alias for held in changed.sources] == ["mix", "grid"]


def test_a_source_the_report_holds_not_is_not_found_for_removal() -> None:
    with pytest.raises(NotFound):
        without_source(document(), "third")


def test_removing_a_group_drops_its_title_pins_and_keeps_the_others() -> None:
    held = document().model_copy(
        update={"title_pins": {"matrix": TitlePins(), "prose": TitlePins()}}
    )
    changed, removed = without_group(held, "results")
    assert removed == ["matrix", "rollup"]
    assert changed.title_pins == {"prose": TitlePins()}


def test_each_named_alias_takes_the_hash_given() -> None:
    changed = with_hashes(document(), {"mix": OTHER})
    assert changed.source("mix").content_hash == OTHER
    assert changed.source("grid").content_hash == HASH


def test_a_hash_named_for_an_alias_the_report_holds_not_is_not_found() -> None:
    with pytest.raises(NotFound):
        with_hashes(document(), {"third": OTHER})
    with pytest.raises(NotFound):
        with_hashes(document(), {"mix": OTHER, "third": OTHER})


def test_a_group_is_appended_where_the_position_names_none() -> None:
    group = NamedGroup(id="checking", title="Checking")
    changed = with_group(document(), group, None)
    assert [held.id for held in changed.groups] == ["results", "notes", "checking"]


def test_a_group_is_placed_at_the_position_given() -> None:
    group = NamedGroup(id="checking", title="Checking")
    changed = with_group(document(), group, 1)
    assert [held.id for held in changed.groups] == ["results", "checking", "notes"]


def test_a_group_of_an_id_the_report_holds_is_refused() -> None:
    with pytest.raises(Invalid, match="holds a group 'notes' already"):
        with_group(document(), NamedGroup(id="notes", title="Notes"), None)


def test_an_opening_given_no_position_lands_first() -> None:
    opening = NamedGroup(id="opening", title="Page 1", place="opening")
    changed = with_group(document(), opening, None)
    assert [group.id for group in changed.groups] == ["opening", "results", "notes"]


def test_an_opening_given_a_position_after_the_first_is_refused() -> None:
    opening = NamedGroup(id="opening", title="Page 1", place="opening")
    with pytest.raises(Invalid, match="the opening opening stands first"):
        with_group(document(), opening, 1)


def test_a_second_opening_is_refused() -> None:
    held = with_group(document(), NamedGroup(id="opening", title="Page 1", place="opening"), None)
    front = NamedGroup(id="front", title="Front", place="opening")
    with pytest.raises(Invalid, match="the report holds two openings, opening and front"):
        with_group(held, front, 1)


def test_a_section_placed_above_the_opening_is_refused() -> None:
    held = with_group(document(), NamedGroup(id="opening", title="Page 1", place="opening"), None)
    with pytest.raises(Invalid, match="the opening opening stands first"):
        with_group(held, NamedGroup(id="top", title="Top"), 0)


def test_a_group_made_the_opening_lands_first() -> None:
    changed = with_group_changed(document(), "notes", None, None, None, "opening")
    assert [group.id for group in changed.groups] == ["notes", "results"]
    assert changed.group("notes").place == "opening"


def test_the_opening_is_not_moved_off_the_first_place() -> None:
    held = with_group_changed(document(), "notes", None, None, None, "opening")
    with pytest.raises(Invalid, match="the opening notes stands first"):
        with_group_changed(held, "notes", None, None, 1, None)


def test_a_group_holding_a_block_the_report_holds_is_refused() -> None:
    group = NamedGroup(
        id="checking",
        title="Checking",
        blocks=[ComparisonBlock(id="prose", aliases=["mix"], method_ids=["gwp"])],
    )
    with pytest.raises(Invalid, match="holds a block 'prose' already"):
        with_group(document(), group, None)


def test_a_group_change_leaves_each_field_a_none_and_keeps_its_place() -> None:
    changed = with_group_changed(document(), "notes", None, None, None, None)
    held = changed.group("notes")
    assert held.title == "Notes"
    assert held.description == "What the figures say."
    assert [group.id for group in changed.groups] == ["results", "notes"]


def test_a_group_change_sets_the_fields_it_gives() -> None:
    changed = with_group_changed(document(), "notes", "Reading", "", None, None)
    held = changed.group("notes")
    assert held.title == "Reading"
    assert held.description == ""


def test_a_group_change_moves_the_group_to_the_position_given() -> None:
    changed = with_group_changed(document(), "notes", None, None, 0, None)
    assert [group.id for group in changed.groups] == ["notes", "results"]


def test_a_group_change_of_a_group_the_report_holds_not_is_not_found() -> None:
    with pytest.raises(NotFound):
        with_group_changed(document(), "checking", None, None, None, None)


def test_a_group_is_removed_with_the_blocks_it_holds() -> None:
    changed, removed = without_group(document(), "notes")
    assert removed == ["prose"]
    assert [group.id for group in changed.groups] == ["results"]
    assert [block.id for block in changed.blocks()] == ["matrix", "rollup"]


def test_a_block_is_placed_in_the_group_at_the_position_given() -> None:
    block = ComparisonBlock(id="other", aliases=["grid"], method_ids=["gwp"])
    appended = with_block(document(), "notes", block, None)
    assert [one.id for one in appended.group("notes").blocks] == ["prose", "other"]
    placed = with_block(document(), "notes", block, 0)
    assert [one.id for one in placed.group("notes").blocks] == ["other", "prose"]


def test_a_block_of_an_id_the_report_holds_is_refused() -> None:
    block = ContributionBlock(id="matrix", alias="mix", method_id="gwp", by="process")
    with pytest.raises(Invalid, match="holds a block 'matrix' already"):
        with_block(document(), "notes", block, None)


def test_a_block_is_placed_in_a_group_the_report_holds_not_never() -> None:
    block = ComparisonBlock(id="other", aliases=["mix"], method_ids=["gwp"])
    with pytest.raises(NotFound):
        with_block(document(), "checking", block, None)


def test_a_block_is_replaced_in_place() -> None:
    changed = with_block_replaced(
        document(), ComparisonBlock(id="matrix", aliases=["mix"], method_ids=["gwp", "water"])
    )
    block = changed.block("matrix")[1]
    assert block.method_ids == ["gwp", "water"]
    assert [group.id for group in changed.groups] == ["results", "notes"]
    assert [one.id for one in changed.group("results").blocks] == ["matrix", "rollup"]


def test_a_replacement_of_another_kind_is_refused() -> None:
    with pytest.raises(Invalid, match="is a comparison_matrix block, not a contribution one"):
        with_block_replaced(
            document(), ContributionBlock(id="matrix", alias="mix", method_id="gwp", by="process")
        )


def test_a_block_moves_between_groups_at_the_position_given() -> None:
    changed = with_block_moved(document(), "rollup", "notes", 0)
    assert [one.id for one in changed.group("notes").blocks] == ["rollup", "prose"]
    assert [one.id for one in changed.group("results").blocks] == ["matrix"]


def test_a_block_moves_within_its_group_at_the_position_given() -> None:
    changed = with_block_moved(document(), "matrix", "results", 1)
    assert [one.id for one in changed.group("results").blocks] == ["rollup", "matrix"]


def test_a_block_moved_to_a_group_the_report_holds_not_is_not_found() -> None:
    with pytest.raises(NotFound):
        with_block_moved(document(), "matrix", "checking", 0)


def test_a_block_is_removed_from_the_group_that_holds_it() -> None:
    changed = without_block(document(), "matrix")
    assert [one.id for one in changed.group("results").blocks] == ["rollup"]
    with pytest.raises(NotFound):
        without_block(document(), "other")


def test_a_position_outside_zero_to_the_length_is_invalid() -> None:
    group = NamedGroup(id="checking", title="Checking")
    block = ComparisonBlock(id="other", aliases=["mix"], method_ids=["gwp"])
    with pytest.raises(Invalid, match="position 3 is outside 0 to 2 in the groups"):
        with_group(document(), group, 3)
    with pytest.raises(Invalid, match="position -1 is outside 0 to 2"):
        with_group(document(), group, -1)
    with pytest.raises(
        Invalid, match="position 2 is outside 0 to 1 in the blocks of group 'notes'"
    ):
        with_block(document(), "notes", block, 2)
    with pytest.raises(
        Invalid, match="position 2 is outside 0 to 1 in the blocks of group 'notes'"
    ):
        with_block_moved(document(), "matrix", "notes", 2)
    with pytest.raises(Invalid, match="position 2 is outside 0 to 1 in the groups"):
        with_group_changed(document(), "notes", None, None, 2, None)


def test_an_edit_leaves_the_document_it_reads_alone() -> None:
    held = document()
    before = held.model_dump()
    with_source(held, source("third"))
    without_source(held, "spare")
    with_hashes(held, {"mix": OTHER})
    with_group(held, NamedGroup(id="checking", title="Checking"), 0)
    with_group_changed(held, "notes", "Reading", "", 0, None)
    without_group(held, "results")
    with_block(held, "notes", ComparisonBlock(id="other", aliases=["mix"], method_ids=["gwp"]), 0)
    with_block_replaced(held, ComparisonBlock(id="matrix", aliases=["mix"], method_ids=["gwp"]))
    with_block_moved(held, "matrix", "notes", 0)
    without_block(held, "prose")
    assert held.model_dump() == before


def test_an_edit_leaves_the_images_it_reads_alone() -> None:
    held = pictured()
    before = held.model_dump()
    with_image(held, "shot", ReportImage(kind="jpeg", sha256="d" * 64, width=8, height=16))
    without_block(held, "shot")
    assert held.model_dump() == before


SHOT = ReportImage(kind="png", sha256="c" * 64, width=4, height=4)


def pictured(images: dict[str, ReportImage] | None = None) -> ReportDocument:
    """A report whose opening holds one picture of a block that holds none of it."""
    return ReportDocument(
        id=REPORT,
        title="Portfolio 2026",
        sources=[source("mix")],
        groups=[
            NamedGroup(
                id="opening",
                title="Opening",
                place="opening",
                blocks=[ProductImageBlock(id="shot", alt="a red square")],
            ),
            NamedGroup(
                id="results",
                title="Results",
                blocks=[ComparisonBlock(id="matrix", aliases=["mix"], method_ids=["gwp"])],
            ),
        ],
        images={"shot": SHOT} if images is None else images,
    )


def test_an_image_is_recorded_against_the_block_that_holds_it() -> None:
    changed = with_image(pictured(images={}), "shot", SHOT)
    assert changed.images == {"shot": SHOT}
    assert changed.block("shot")[1].kind == "product_image"


def test_an_image_for_a_block_of_another_kind_is_refused() -> None:
    with pytest.raises(Invalid, match="is a comparison_matrix block, not a product_image one"):
        with_image(pictured(), "matrix", SHOT)


def test_a_report_refuses_an_image_for_a_block_that_holds_no_picture() -> None:
    with pytest.raises(ValidationError, match="holds an image for block matrix"):
        pictured(images={"matrix": SHOT})
    with pytest.raises(ValidationError, match="holds an image for block gone"):
        pictured(images={"gone": SHOT})


def test_a_block_removed_takes_its_image_with_it() -> None:
    changed = without_block(pictured(), "shot")
    assert changed.images == {}
    assert changed.groups[0].blocks == []


def test_a_group_removed_takes_the_images_of_the_blocks_it_held() -> None:
    changed, removed = without_group(pictured(), "opening")
    assert removed == ["shot"]
    assert changed.images == {}


def test_a_pictured_block_rewritten_with_another_alt_keeps_its_image() -> None:
    changed = with_block_replaced(pictured(), ProductImageBlock(id="shot", alt="another square"))
    assert changed.images == {"shot": SHOT}
    assert changed.block("shot")[1].alt == "another square"
