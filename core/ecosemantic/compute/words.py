"""The words a report prints in each language and the one function that prints a number."""

from __future__ import annotations

import math
from collections.abc import Mapping
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel

from ecosemantic.compute.montecarlo import EQUAL, constant
from ecosemantic.ports.reports import Language

WordKey = Literal[
    "table",
    "figure",
    "contents",
    "client",
    "author",
    "date",
    "version",
    "draft_version",
    "continued",
    "appendix",
    "comparison_caption",
    "source_table_caption",
    "gate_caption",
    "monte_carlo_caption",
    "rollup_source",
    "rollup_role",
    "rollup_stage",
    "rollup_parts",
    "contribution_process",
    "contribution_path",
    "contribution_flow",
    "contribution_stage",
    "contribution_sankey",
    "study_tornado",
    "study_curve",
    "study_breakeven",
    "operator_sum",
    "operator_difference",
    "operator_percent",
    "operator_change",
    "operator_factor",
    "gap_outside_the_engine",
    "gap_source_unread",
    "gap_method_missing",
    "gap_score_missing",
    "gap_share_undefined",
    "gap_no_rows",
    "gap_prompt_unanswered",
    "gap_run_missing",
    "gap_run_moved",
    "gap_run_unfinished",
    "gap_run_other_demand",
    "gap_run_other_boundary",
    "gap_variant_without_run",
    "gap_figure_missing",
    "gap_figure_unstated",
    "gap_title_missing",
    "gap_metadata_missing",
    "gap_sources_differ",
    "gap_does_not_close",
    "attribution_change",
    "attribution_share",
    "attribution_running",
    "attribution_unchanged",
    "attribution_no_change",
    "case_unread",
    "caption_attribution_stage",
    "attribution_differs_unit",
    "attribution_differs_quantity",
    "attribution_differs_product",
    "attribution_differs_database",
    "attribution_differs_separate",
    "chart_base",
    "chart_case",
    "chart_change",
    "chart_central",
    "chart_median",
    "chart_reported",
    "per",
    "multiple",
    "treated",
    "and",
    "and_more",
    "credit_loop",
    "linked_credit_loop",
    "credit_inside",
    "link_changed",
    "case_credit_loop",
    "dropped_draws",
    "base_case",
    "case_against_one",
    "case_against_many",
    "draws_between",
    "same_draws",
    "draft_incomplete",
    "draft_check_fails",
    "gate_fails",
    "draft_part_one",
    "draft_part_many",
    "group_gate_fails",
    "caption_rollup",
    "caption_contribution",
    "caption_stage_inputs",
    "caption_stage_inputs_separate",
    "caption_attribution",
    "caption_study",
    "caption_headline",
    "caption_image",
    "image_of_product",
    "footnote_total",
    "source_count_one",
    "source_count_many",
    "figure_total_label",
    "avoided_products",
    "figure_separate_label",
    "figure_share_label",
    "figure_metadata_label",
    "figure_parameter_label",
    "figure_run_label",
    "derivation",
    "derivation_many",
    "no_stage",
    "separate_none",
    "separate_row",
    "separate_note",
    "separate_note_source",
    "taken_note",
    "taken_note_credit",
    "taken_by",
    "taken_more",
    "boundary_open_undecided",
    "boundary_open_undecided_avoided",
    "boundary_open_undecided_both",
    "boundary_open_taken",
    "boundary_open_taken_credit",
    "boundary_open_negative",
    "counts_every_stage",
    "counts_every_stage_avoided",
    "stated_per_unit",
    "comparison_no_change",
    "no_role",
    "upstream_direct",
    "upstream_linked",
    "upstream_background",
    "source_system",
    "source_content_hash",
    "source_current",
    "source_quantity",
    "source_unit",
    "source_role",
    "source_variant",
    "source_state",
    "source_table_source",
    "source_table_lead_many",
    "source_table_lead_one",
    "source_table_lead_database",
    "source_table_lead_quantity",
    "source_table_lead_hash",
    "source_table_lead_read",
    "source_table_lead_read_one",
    "source_table_lead_end",
    "state_ok",
    "state_system_missing",
    "state_version_missing",
    "state_variant_missing",
    "state_variant_stale",
    "state_link_missing",
    "state_link_invalid",
    "state_database_missing",
    "state_other_build",
    "state_no_reference_process",
    "state_stage_missing",
    "state_nothing_counted",
    "state_shared_taking",
    "state_loop_without_credit",
    "yes",
    "no",
    "share_direct",
    "share_own",
    "share_upstream",
    "share_plain",
    "line_direct",
    "line_own",
    "line_own_separate",
    "line_upstream",
    "line_plain",
    "line_stage",
    "stage_direct",
    "share_unprinted",
    "share_zero",
    "total",
    "monte_carlo_median",
    "monte_carlo_p2_5",
    "monte_carlo_p97_5",
    "monte_carlo_draws",
    "distribution_note",
    "distribution_frequency",
    "samples_missing",
    "rest",
    "rest_process",
    "rest_processes",
    "rest_flow",
    "rest_flows",
    "rest_input",
    "rest_inputs",
    "rest_below_one",
    "rest_below_many",
    "rest_unlisted_one",
    "rest_unlisted_many",
    "rest_split",
    "rest_split_amounts",
    "rest_together",
    "rest_no_total",
    "rest_parts",
    "rest_elementary_flows",
    "rest_life_cycle_stages",
    "panel_by_stage",
    "panel_by_process",
    "panel_by_flow",
    "panel_along_supply_chain",
    "panel_rows_nest",
    "panel_comes_from",
    "panel_method",
    "panel_database",
    "panel_share_of_total",
    "panel_input_under",
    "panel_input_note",
    "without_avoided_products",
    "tree_deeper",
    "comparison_title",
    "comparison_against",
    "comparison_not_calculated",
    "comparison_no_figure",
    "inventory_every",
    "inventory_inputs",
    "inventory_outputs",
    "inventory_named",
    "inventory_by_compartment",
    "inventory_largest_first",
    "inventory_more",
    "inventory_empty_narrowed",
    "inventory_empty",
    "level",
    "gate_check_hash_currency",
    "gate_check_method_consistency",
    "gate_check_database_consistency",
    "gate_check_source_states",
    "gate_check_prose_bindings",
    "gate_check_narrative_staleness",
    "gate_check_required_metadata",
    "gate_outcome_pass",
    "gate_outcome_warn",
    "gate_outcome_fail",
    "gate_hash_currency_ok",
    "gate_hash_currency_fail",
    "gate_method_consistency_ok",
    "gate_method_consistency_fail",
    "gate_database_consistency_fail",
    "gate_database_consistency_none",
    "gate_database_consistency_ok",
    "gate_source_states_ok",
    "gate_source_states_fail",
    "gate_prose_bindings_ok",
    "gate_prose_bindings_fail",
    "gate_prose_typed",
    "gate_narrative_staleness_ok",
    "gate_narrative_graded",
    "counts_other_stages",
    "reason_no_row",
    "reason_zero_total",
    "reason_run_no_category",
    "reason_stage_missing",
    "reason_nothing_counted",
    "reason_shared_taking",
    "reason_loop_without_credit",
    "reason_run_other_boundary",
    "gate_required_metadata_ok",
    "gate_required_metadata_fail",
    "workbook_overview",
    "workbook_sources",
    "workbook_checks",
    "workbook_incomplete",
    "workbook_row",
    "workbook_note",
    "workbook_no_database",
    "workbook_gate",
    "workbook_check",
    "workbook_outcome",
    "workbook_detail",
    "workbook_block",
    "workbook_section",
    "workbook_state",
    "workbook_causes",
    "workbook_reason",
    "workbook_title",
    "workbook_description",
    "workbook_about",
    "workbook_seq",
    "workbook_passed",
    "workbook_source_alias",
    "workbook_source_label",
    "workbook_source_system",
    "workbook_source_product_system_id",
    "workbook_source_content_hash",
    "workbook_source_current",
    "workbook_source_state",
    "workbook_source_database",
    "workbook_source_build",
    "workbook_source_quantity",
    "workbook_source_unit",
    "workbook_source_role",
    "workbook_source_variant",
    "workbook_result",
    "workbook_unit",
    "workbook_per",
    "workbook_separate",
    "workbook_taken",
    "workbook_case",
    "workbook_method",
    "caption_matrix",
    "caption_parameter",
    "figure_matrix_label",
    "matrix_total",
    "matrix_total_of",
    "matrix_total_adds",
    "matrix_all_separate",
    "matrix_left_out",
    "not_declared",
    "caption_graph",
    "graph_note_share",
    "graph_note_amount",
    "graph_supplies",
    "ring_note",
    "count_process_one",
    "count_process_many",
    "count_stage_one",
    "count_stage_many",
    "count_link_one",
    "count_link_many",
    "count_linked_one",
    "count_linked_many",
    "gap_no_stages",
    "gap_stage_missing",
    "gap_parameter_missing",
    "parameter_what",
    "parameter_value",
    "parameter_unit",
    "parameter_spread",
    "parameter_cases",
    "spread_lognormal",
    "spread_normal",
    "spread_triangular",
    "spread_uniform",
    "spread_calculated",
    "spread_fixed",
    "workbook_stage",
    "workbook_amount",
    "workbook_share",
    "workbook_from",
    "workbook_to",
    "workbook_arrows",
]

STAGE_MODULES: Mapping[str, Mapping[Language, str]] = {
    "A1": {"en": "Raw materials", "es": "Materias primas"},
    "A2": {"en": "Transport to the factory", "es": "Transporte a la fábrica"},
    "A3": {"en": "Manufacturing", "es": "Fabricación"},
    "A4": {"en": "Delivery", "es": "Entrega"},
    "A5": {"en": "Installation", "es": "Instalación"},
    "B1": {"en": "Use", "es": "Uso"},
    "B2": {"en": "Maintenance", "es": "Mantenimiento"},
    "B3": {"en": "Repair", "es": "Reparación"},
    "B4": {"en": "Replacement", "es": "Sustitución"},
    "B5": {"en": "Refurbishment", "es": "Rehabilitación"},
    "B6": {"en": "Energy in use", "es": "Energía en uso"},
    "B7": {"en": "Water in use", "es": "Agua en uso"},
    "C1": {"en": "Deconstruction", "es": "Deconstrucción"},
    "C2": {"en": "Transport of waste", "es": "Transporte de residuos"},
    "C3": {"en": "Waste processing", "es": "Tratamiento de residuos"},
    "C4": {"en": "Disposal", "es": "Eliminación"},
    "D": {
        "en": "Benefits and loads beyond the system",
        "es": "Beneficios y cargas más allá del sistema",
    },
    "A1-A3": {"en": "Production", "es": "Producción"},
    "A4-A5": {"en": "Construction", "es": "Construcción"},
    "B1-B7": {"en": "Use", "es": "Uso"},
    "C1-C4": {"en": "End of life", "es": "Fin de vida"},
}
"""What a life-cycle stage named by a module code of EN 15804, or by the codes of a whole stage of
it, is, in the words of a reader who knows none of them."""

WORDS: Mapping[WordKey, Mapping[Language, str]] = {
    "table": {"en": "Table", "es": "Tabla"},
    "figure": {"en": "Figure", "es": "Figura"},
    "contents": {"en": "Contents", "es": "Contenido"},
    "client": {"en": "Client", "es": "Cliente"},
    "author": {"en": "Author", "es": "Autor"},
    "date": {"en": "Date", "es": "Fecha"},
    "version": {"en": "version", "es": "versión"},
    "draft_version": {"en": "Draft · version", "es": "Borrador · versión"},
    "continued": {"en": "continued", "es": "continuación"},
    "appendix": {"en": "Appendix", "es": "Anexo"},
    "comparison_caption": {"en": "Scores of each source", "es": "Resultados de cada fuente"},
    "source_table_caption": {"en": "Sources", "es": "Fuentes"},
    "gate_caption": {"en": "Consistency check", "es": "Control de coherencia"},
    "monte_carlo_caption": {"en": "Monte Carlo spread", "es": "Dispersión Monte Carlo"},
    "rollup_source": {"en": "source", "es": "fuente"},
    "rollup_role": {"en": "role", "es": "rol"},
    "rollup_stage": {"en": "life-cycle stage", "es": "etapa del ciclo de vida"},
    "rollup_parts": {
        "en": "direct and upstream parts",
        "es": "partes directa y aguas arriba",
    },
    "contribution_process": {"en": "process", "es": "proceso"},
    "contribution_path": {"en": "supply path", "es": "ruta de suministro"},
    "contribution_flow": {"en": "elementary flow", "es": "flujo elemental"},
    "contribution_stage": {"en": "life-cycle stage", "es": "etapa del ciclo de vida"},
    "contribution_sankey": {"en": "flow diagram", "es": "diagrama de flujos"},
    "study_tornado": {"en": "Tornado", "es": "Tornado"},
    "study_curve": {"en": "Curve", "es": "Curva"},
    "study_breakeven": {"en": "Breakeven point", "es": "Punto de equilibrio"},
    "operator_sum": {"en": "sum", "es": "suma"},
    "operator_difference": {"en": "difference", "es": "diferencia"},
    "operator_percent": {"en": "percentage", "es": "porcentaje"},
    "operator_change": {"en": "change", "es": "cambio"},
    "operator_factor": {"en": "ratio", "es": "razón"},
    "gap_outside_the_engine": {
        "en": "EcoSemantic does not compute this kind of figure.",
        "es": "EcoSemantic no calcula este tipo de figura.",
    },
    "gap_source_unread": {
        "en": "A product system this figure reads could not be calculated.",
        "es": "No se pudo calcular un sistema de producto que esta figura lee.",
    },
    "gap_method_missing": {
        "en": "The impact method this figure names is not in the database it reads.",
        "es": "El método de impacto que esta figura nombra no está en la base de datos que lee.",
    },
    "gap_score_missing": {
        "en": "Some scores this figure names were not calculated.",
        "es": "Algunos resultados que esta figura nombra no se calcularon.",
    },
    "gap_share_undefined": {
        "en": "Shares are not shown: the total they divide is zero.",
        "es": "No se muestran los aportes: el total que dividen es cero.",
    },
    "gap_no_rows": {
        "en": "This figure has nothing to show.",
        "es": "Esta figura no tiene nada que mostrar.",
    },
    "gap_prompt_unanswered": {
        "en": "This text is not written yet.",
        "es": "Este texto aún no está escrito.",
    },
    "gap_run_missing": {
        "en": "The uncertainty simulation this figure reads is not held by the engine.",
        "es": "El motor no conserva la simulación de incertidumbre que esta figura lee.",
    },
    "gap_run_moved": {
        "en": (
            "The uncertainty simulation this figure reads was computed on another "
            "version of the model."
        ),
        "es": (
            "La simulación de incertidumbre que esta figura lee se calculó sobre "
            "otra versión del modelo."
        ),
    },
    "gap_run_unfinished": {
        "en": "The uncertainty simulation this figure reads has not finished.",
        "es": "La simulación de incertidumbre que esta figura lee no ha terminado.",
    },
    "gap_run_other_demand": {
        "en": (
            "The uncertainty simulation this figure reads was run for another quantity of product."
        ),
        "es": (
            "La simulación de incertidumbre que esta figura lee se ejecutó para "
            "otra cantidad de producto."
        ),
    },
    "gap_run_other_boundary": {
        "en": "This figure is not shown: the run counts other stages than this source.",
        "es": "Esta figura no se muestra: la corrida cuenta otras etapas que esta fuente.",
    },
    "gap_variant_without_run": {
        "en": "No uncertainty simulation is read for a scenario.",
        "es": "No se lee ninguna simulación de incertidumbre para un caso.",
    },
    "gap_figure_missing": {
        "en": "This passage is not shown: it cites a figure the report does not hold.",
        "es": "Este pasaje no se muestra: cita una cifra que el informe no contiene.",
    },
    "gap_title_missing": {
        "en": (
            "The title of this block is not shown: it cites a figure the report does not hold "
            "or cannot work out."
        ),
        "es": (
            "El título de este bloque no se muestra: cita una cifra que el informe no contiene "
            "o no puede calcular."
        ),
    },
    "gap_figure_unstated": {
        "en": (
            "This passage is not shown: a figure it computes cannot be stated from "
            "the figures it cites."
        ),
        "es": (
            "Este pasaje no se muestra: no se puede enunciar una cifra que calcula "
            "a partir de las cifras que cita."
        ),
    },
    "gap_metadata_missing": {
        "en": "This figure names a metadata key its source does not state.",
        "es": "Esta figura nombra una clave de metadatos que su fuente no declara.",
    },
    "gap_sources_differ": {
        "en": (
            "The two cases are not compared: they differ in unit, quantity, product, database "
            "version or the stages they count."
        ),
        "es": (
            "Los dos casos no se comparan: difieren en la unidad, la cantidad, el producto, la "
            "versión de la base de datos o las etapas que cuentan."
        ),
    },
    "gap_does_not_close": {
        "en": (
            "The change is not shown: its stages do not add up to the difference between "
            "the two totals."
        ),
        "es": (
            "La variación no se muestra: sus etapas no suman la diferencia entre los dos totales."
        ),
    },
    "attribution_change": {"en": "Change", "es": "Variación"},
    "attribution_share": {"en": "Part of the change", "es": "Parte de la variación"},
    "attribution_running": {"en": "Running total", "es": "Acumulado"},
    "attribution_unchanged": {
        "en": "Unchanged stages: {stages}.",
        "es": "Etapas sin cambio: {stages}.",
    },
    "attribution_no_change": {"en": "No stage changes.", "es": "Ninguna etapa cambia."},
    "case_unread": {"en": "not calculated", "es": "sin calcular"},
    "caption_attribution_stage": {
        "en": "{indicator}: {other} against {base}, by {axis}",
        "es": "{indicator}: {other} frente a {base}, por {axis}",
    },
    "attribution_differs_unit": {
        "en": "unit ({base} to {other})",
        "es": "unidad ({base} a {other})",
    },
    "attribution_differs_quantity": {
        "en": "quantity ({base} to {other})",
        "es": "cantidad ({base} a {other})",
    },
    "attribution_differs_product": {
        "en": "reference product ({base} to {other})",
        "es": "producto de referencia ({base} a {other})",
    },
    "attribution_differs_database": {
        "en": "database ({base} to {other})",
        "es": "base de datos ({base} a {other})",
    },
    "attribution_differs_separate": {
        "en": "stages reported separately ({base} to {other})",
        "es": "etapas informadas por separado ({base} a {other})",
    },
    "chart_base": {"en": "Base", "es": "Base"},
    "chart_case": {"en": "Case", "es": "Caso"},
    "chart_change": {"en": "Change", "es": "Cambio"},
    "chart_central": {"en": "central 95 %", "es": "95 % central"},
    "chart_median": {"en": "Median", "es": "Mediana"},
    "chart_reported": {"en": "Reported", "es": "Informado"},
    "per": {"en": "per {what}", "es": "por {what}"},
    "multiple": {"en": "{n} × {what}", "es": "{n} × {what}"},
    "treated": {"en": "treated", "es": "tratado"},
    "and": {"en": "and", "es": "y"},
    "and_more": {"en": "and {n} more", "es": "y {n} más"},
    "credit_loop": {
        "en": (
            "The loop through {codes} holds a credit; whether it delivers what it makes "
            "is not checked."
        ),
        "es": (
            "El ciclo que pasa por {codes} contiene un crédito; no se comprueba si entrega "
            "lo que produce."
        ),
    },
    "linked_credit_loop": {
        "en": (
            "In a linked product system, the loop through {codes} holds a credit; whether it "
            "delivers what it makes is not checked."
        ),
        "es": (
            "En un sistema de producto enlazado, el ciclo que pasa por {codes} contiene un "
            "crédito; no se comprueba si entrega lo que produce."
        ),
    },
    "credit_inside": {
        "en": (
            "{named} already credits what it recovers: beside an avoided product of the same "
            "process the credit may be counted twice."
        ),
        "es": (
            "{named} ya acredita lo que recupera: junto a un producto evitado del mismo "
            "proceso, el crédito puede contarse dos veces."
        ),
    },
    "link_changed": {
        "en": (
            "{name} changed after this product system linked it: this result counts the "
            "state it was linked at."
        ),
        "es": (
            "{name} cambió después de que este sistema de producto lo enlazara: este "
            "resultado cuenta el estado en que se enlazó."
        ),
    },
    "case_credit_loop": {
        "en": (
            "In {name}, the loop through {codes} holds a credit; whether it delivers what it "
            "makes is not checked."
        ),
        "es": (
            "En {name}, el ciclo que pasa por {codes} contiene un crédito; no se comprueba si "
            "entrega lo que produce."
        ),
    },
    "dropped_draws": {
        "en": (
            "{count} of {taken} draws were dropped: in each, a process or a loop made no more "
            "than it used."
        ),
        "es": (
            "Se descartaron {count} de {taken} sorteos: en cada uno, un proceso o un ciclo "
            "produjo no más de lo que usó."
        ),
    },
    "base_case": {"en": "Base case", "es": "Caso base"},
    "case_against_one": {
        "en": "1 case against the base case",
        "es": "1 caso frente al caso base",
    },
    "case_against_many": {
        "en": "{n} cases against the base case",
        "es": "{n} casos frente al caso base",
    },
    "draws_between": {
        "en": "95\u202f% of {n} draws lie between {low} and {high} {unit}",
        "es": "El 95\u202f% de {n} sorteos está entre {low} y {high} {unit}",
    },
    "same_draws": {
        "en": "All {n} draws give the same result",
        "es": "Los {n} sorteos dan el mismo resultado",
    },
    "draft_incomplete": {"en": "Draft · incomplete", "es": "Borrador · incompleto"},
    "draft_check_fails": {
        "en": "Draft · a check fails",
        "es": "Borrador · falla una comprobación",
    },
    "gate_fails": {
        "en": "a check this report runs fails",
        "es": "falla una comprobación de este informe",
    },
    "draft_part_one": {"en": "1 part", "es": "1 parte"},
    "draft_part_many": {"en": "{n} parts", "es": "{n} partes"},
    "group_gate_fails": {
        "en": "A check this report runs fails.",
        "es": "Falla una comprobación de este informe.",
    },
    "caption_rollup": {"en": "{indicator} by {axis}", "es": "{indicator} por {axis}"},
    "caption_contribution": {
        "en": "{indicator} of {source}, by {axis}",
        "es": "{indicator} de {source}, por {axis}",
    },
    "caption_stage_inputs": {
        "en": "{indicator} of {source}, what {stage} takes in",
        "es": "{indicator} de {source}, lo que entra en {stage}",
    },
    "caption_stage_inputs_separate": {
        "en": "{indicator} of {source}, what {stage} takes in (reported separately)",
        "es": "{indicator} de {source}, lo que entra en {stage} (informado por separado)",
    },
    "caption_attribution": {
        "en": "{indicator}: {other} against {base}",
        "es": "{indicator}: {other} frente a {base}",
    },
    "caption_study": {"en": "{study} of {source}", "es": "{study} de {source}"},
    "caption_headline": {"en": "{indicator} of {source}", "es": "{indicator} de {source}"},
    "caption_image": {"en": "Product image", "es": "Imagen del producto"},
    "image_of_product": {"en": "Image of the product", "es": "Imagen del producto"},
    "footnote_total": {"en": "Total {figure}", "es": "Total {figure}"},
    "source_count_one": {"en": "1 source", "es": "1 fuente"},
    "source_count_many": {"en": "{n} sources", "es": "{n} fuentes"},
    "figure_total_label": {"en": "total of {caption}", "es": "total de {caption}"},
    "avoided_products": {"en": "Avoided products", "es": "Productos evitados"},
    "figure_separate_label": {
        "en": "{caption}, with {stages} reported separately",
        "es": "{caption}, con {stages} informado por separado",
    },
    "figure_share_label": {"en": "share of {row}", "es": "aporte de {row}"},
    "figure_metadata_label": {
        "en": "{key}, stated by the author for {source}",
        "es": "{key}, declarado por el autor para {source}",
    },
    "figure_parameter_label": {
        "en": "parameter {name} of {source}",
        "es": "parámetro {name} de {source}",
    },
    "figure_run_label": {
        "en": "{column} of {row}, {source}",
        "es": "{column} de {row}, {source}",
    },
    "derivation": {
        "en": "{operator} of {left_label} {left} and {right_label} {right}",
        "es": "{operator} de {left_label} {left} y {right_label} {right}",
    },
    "derivation_many": {
        "en": "{operator} of {figures} and {last}",
        "es": "{operator} de {figures} y {last}",
    },
    "no_stage": {"en": "no stage", "es": "sin etapa"},
    "separate_none": {"en": "none", "es": "ninguna"},
    "separate_row": {
        "en": "{stage} (reported separately)",
        "es": "{stage} (informado por separado)",
    },
    "separate_note": {
        "en": "Reported separately: {stages}.",
        "es": "Informado por separado: {stages}.",
    },
    "separate_note_source": {
        "en": "Reported separately for {source}: {stages}.",
        "es": "Informado por separado para {source}: {stages}.",
    },
    "taken_note": {
        "en": "This total counts amounts below zero: {parts}.",
        "es": "Este total cuenta cantidades negativas: {parts}.",
    },
    "taken_note_credit": {
        "en": "This total counts substitution credits: {parts}.",
        "es": "Este total cuenta créditos por sustitución: {parts}.",
    },
    "taken_by": {"en": "taken by {process}", "es": "tomado por {process}"},
    "taken_more": {"en": "and {n} more", "es": "y {n} más"},
    "boundary_open_undecided": {
        "en": (
            "{source} counts every stage and nobody decided it: {stages}. "
            "Say which are reported separately, or that every one counts."
        ),
        "es": (
            "{source} cuenta todas las etapas y nadie lo decidió: {stages}. "
            "Di cuáles se informan por separado, o que todas cuentan."
        ),
    },
    "boundary_open_undecided_avoided": {
        "en": (
            "{source} holds the avoided products {avoided} and nobody decided how they count. "
            "Say whether they are reported separately, or that they count."
        ),
        "es": (
            "{source} tiene los productos evitados {avoided} y nadie decidió cómo cuentan. "
            "Di si se informan por separado, o que cuentan."
        ),
    },
    "boundary_open_undecided_both": {
        "en": (
            "{source} holds the stages {stages} and the avoided products {avoided}, and nobody "
            "decided how they count. Say which are reported separately, or that every one counts."
        ),
        "es": (
            "{source} tiene las etapas {stages} y los productos evitados {avoided}, y nadie "
            "decidió cómo cuentan. Di cuáles se informan por separado, o que todas cuentan."
        ),
    },
    "boundary_open_taken": {
        "en": (
            "{block} counts amounts below zero: {parts}. "
            "Report them separately on {source}, or say in the text why they count."
        ),
        "es": (
            "{block} cuenta cantidades negativas: {parts}. "
            "Infórmalas por separado en {source}, o di en el texto por qué cuentan."
        ),
    },
    "boundary_open_taken_credit": {
        "en": (
            "{block} counts substitution credits for the avoided products {products}, lowering "
            "the total: {parts}. "
            "Report them separately on {source}, or say in the text why they count."
        ),
        "es": (
            "{block} cuenta créditos por sustitución de los productos evitados {products}, que "
            "bajan el total: {parts}. "
            "Infórmalos por separado en {source}, o di en el texto por qué cuentan."
        ),
    },
    "boundary_open_negative": {
        "en": (
            "{source} holds an amount below zero that no word marks: {exchange}. "
            "Nothing says what it is."
        ),
        "es": (
            "{source} tiene una cantidad bajo cero que ninguna palabra marca: {exchange}. "
            "Nada dice qué es."
        ),
    },
    "counts_every_stage": {
        "en": "{source} counts every stage.",
        "es": "{source} cuenta todas las etapas.",
    },
    "counts_every_stage_avoided": {
        "en": "{source} counts every stage and its avoided products.",
        "es": "{source} cuenta todas las etapas y sus productos evitados.",
    },
    "stated_per_unit": {
        "en": "Stated per {unit}: {sources}.",
        "es": "Expresado por {unit}: {sources}.",
    },
    "comparison_no_change": {
        "en": (
            "No change against {base} for {sources}: they count otherwise or are per another unit."
        ),
        "es": (
            "Sin variación frente a {base} para {sources}: cuentan de otro modo o se expresan "
            "por otra unidad."
        ),
    },
    "no_role": {"en": "no role", "es": "sin rol"},
    "upstream_direct": {"en": "direct", "es": "propio"},
    "upstream_linked": {"en": "linked systems", "es": "sistemas enlazados"},
    "upstream_background": {"en": "background", "es": "fondo"},
    "source_system": {"en": "Product system", "es": "Sistema de producto"},
    "source_content_hash": {"en": "Hash", "es": "Hash"},
    "source_current": {"en": "Current", "es": "Vigente"},
    "source_quantity": {"en": "Quantity", "es": "Cantidad"},
    "source_unit": {"en": "Unit", "es": "Unidad"},
    "source_role": {"en": "Role", "es": "Rol"},
    "source_variant": {"en": "Case", "es": "Caso"},
    "source_state": {"en": "State", "es": "Estado"},
    "source_table_source": {"en": "Source", "es": "Fuente"},
    "source_table_lead_many": {
        "en": "The {n} sources read ",
        "es": "Las {n} fuentes leen ",
    },
    "source_table_lead_one": {"en": "The source reads ", "es": "La fuente lee "},
    "source_table_lead_database": {"en": " on {database}", "es": " sobre {database}"},
    "source_table_lead_quantity": {
        "en": ", for {quantity} {unit}",
        "es": ", por {quantity} {unit}",
    },
    "source_table_lead_hash": {"en": ", at the hash ", "es": ", en el hash "},
    "source_table_lead_read": {
        "en": ". All are read and current.",
        "es": ". Todas están calculadas y vigentes.",
    },
    "source_table_lead_read_one": {
        "en": ". It is read and current.",
        "es": ". Está calculada y vigente.",
    },
    "source_table_lead_end": {"en": ".", "es": "."},
    "state_ok": {"en": "ok", "es": "correcto"},
    "state_system_missing": {"en": "system_missing", "es": "sistema ausente"},
    "state_version_missing": {"en": "version_missing", "es": "versión ausente"},
    "state_variant_missing": {"en": "variant_missing", "es": "caso ausente"},
    "state_variant_stale": {"en": "variant_stale", "es": "caso desactualizado"},
    "state_link_missing": {"en": "link_missing", "es": "enlace ausente"},
    "state_link_invalid": {"en": "link_invalid", "es": "enlace inválido"},
    "state_database_missing": {
        "en": "database_missing",
        "es": "base de datos ausente",
    },
    "state_other_build": {"en": "other_build", "es": "otra versión de la base de datos"},
    "state_no_reference_process": {
        "en": "no_reference_process",
        "es": "sin proceso de referencia",
    },
    "state_stage_missing": {"en": "stage_missing", "es": "etapa ausente"},
    "state_nothing_counted": {"en": "nothing_counted", "es": "nada contado"},
    "state_shared_taking": {"en": "shared_taking", "es": "toma compartida"},
    "state_loop_without_credit": {
        "en": "loop_without_credit",
        "es": "bucle sin crédito",
    },
    "yes": {"en": "yes", "es": "sí"},
    "no": {"en": "no", "es": "no"},
    "share_direct": {"en": "Direct share", "es": "Aporte directo"},
    "share_own": {"en": "Own share", "es": "Aporte propio"},
    "share_upstream": {
        "en": "Upstream share",
        "es": "Aporte acumulado aguas arriba",
    },
    "share_plain": {"en": "Share", "es": "Aporte"},
    "line_direct": {
        "en": "Each process counts only what it emits itself; the rows add up to the total.",
        "es": "Cada proceso cuenta solo lo que emite por sí mismo; las filas suman el total.",
    },
    "line_own": {
        "en": (
            "Each process counts what it emits and its background inputs, not the system's own "
            "processes it draws on; the stages add up to the total."
        ),
        "es": (
            "Cada proceso cuenta lo que emite y sus entradas de fondo, no los procesos propios "
            "del sistema de los que se abastece; las etapas suman el total."
        ),
    },
    "line_own_separate": {
        "en": (
            "Each process counts what it emits and its background inputs, not the system's own "
            "processes it draws on; the counted stages add up to the total."
        ),
        "es": (
            "Cada proceso cuenta lo que emite y sus entradas de fondo, no los procesos propios "
            "del sistema de los que se abastece; las etapas contadas suman el total."
        ),
    },
    "line_upstream": {
        "en": (
            "Each row counts everything upstream of it, so it includes the rows beneath it; "
            "adding rows counts emissions twice."
        ),
        "es": (
            "Cada fila cuenta todo lo que está aguas arriba de ella, de modo que incluye las "
            "filas inferiores; sumar filas cuenta las emisiones dos veces."
        ),
    },
    "line_plain": {
        "en": "Each row is a share of the total; the rows add up to the total.",
        "es": "Cada fila es un aporte al total; las filas suman el total.",
    },
    "line_stage": {
        "en": (
            "Each row counts a supplier with everything upstream of it, or what a process of "
            "{stage} emits itself; the rows add up to {stage}."
        ),
        "es": (
            "Cada fila cuenta un proveedor con todo lo que hay aguas arriba, o lo que un proceso "
            "de {stage} emite por sí mismo; las filas suman {stage}."
        ),
    },
    "stage_direct": {
        "en": "Direct emissions, {process}",
        "es": "Emisiones directas, {process}",
    },
    "share_unprinted": {
        "en": ("No percentages: the percentage of a net total that hides a credit misleads."),
        "es": (
            "Sin aportes porcentuales: el porcentaje de un total neto que esconde un crédito "
            "induce a error."
        ),
    },
    "share_zero": {
        "en": "No percentages: the total is zero.",
        "es": "Sin aportes porcentuales: el total es cero.",
    },
    "total": {"en": "Total", "es": "Total"},
    "monte_carlo_median": {"en": "median", "es": "mediana"},
    "monte_carlo_p2_5": {"en": "2.5th percentile", "es": "percentil 2,5"},
    "monte_carlo_p97_5": {"en": "97.5th percentile", "es": "percentil 97,5"},
    "monte_carlo_draws": {"en": "draws", "es": "iteraciones"},
    "distribution_note": {
        "en": (
            "Frequency per interval of {width} {unit}. {share} of the results lie below the "
            "reported value."
        ),
        "es": (
            "Frecuencia por intervalo de {width} {unit}. El {share} de los resultados queda por "
            "debajo del valor informado."
        ),
    },
    "distribution_frequency": {
        "en": "Frequency per interval of {width} {unit}.",
        "es": "Frecuencia por intervalo de {width} {unit}.",
    },
    "samples_missing": {
        "en": "The run's draws are not kept, so its interval is drawn.",
        "es": "No se conservan los resultados de la simulación, así que se dibuja su intervalo.",
    },
    "rest": {"en": "Rest", "es": "Resto"},
    "rest_process": {"en": "process", "es": "proceso"},
    "rest_processes": {"en": "processes", "es": "procesos"},
    "rest_flow": {"en": "flow", "es": "flujo"},
    "rest_flows": {"en": "flows", "es": "flujos"},
    "rest_input": {"en": "input", "es": "entrada"},
    "rest_inputs": {"en": "inputs", "es": "entradas"},
    "rest_below_one": {
        "en": "1 {noun} under the {cutoff} cut-off is not shown, {split}.",
        "es": "1 {noun} bajo el corte de {cutoff} no se muestra, {split}.",
    },
    "rest_below_many": {
        "en": "{count} {nouns} under the {cutoff} cut-off are not shown, {split}.",
        "es": "{count} {nouns} bajo el corte de {cutoff} no se muestran, {split}.",
    },
    "rest_unlisted_one": {
        "en": "1 more {noun} reaches the {cutoff} cut-off past the first {length}, {split}.",
        "es": "1 {noun} más alcanza el corte de {cutoff} tras los primeros {length}, {split}.",
    },
    "rest_unlisted_many": {
        "en": "{count} more {nouns} reach the {cutoff} cut-off past the first {length}, {split}.",
        "es": (
            "{count} {nouns} más alcanzan el corte de {cutoff} tras los primeros {length}, {split}."
        ),
    },
    "rest_split": {
        "en": "net {net} of the total: {burdens} burdens and {credits} credits",
        "es": "neto {net} del total: {burdens} cargas y {credits} créditos",
    },
    "rest_split_amounts": {
        "en": "net {net}: {burdens} of burdens and {credits} of credits",
        "es": "neto {net}: {burdens} de cargas y {credits} de créditos",
    },
    "rest_together": {
        "en": "together {net} of the total",
        "es": "en conjunto {net} del total",
    },
    "rest_no_total": {
        "en": "together no share of a total of 0",
        "es": "en conjunto sin aporte de un total de 0",
    },
    "rest_parts": {
        "en": "The rest is {n} {parts}: {burdens} of burdens and {credits} of credits.",
        "es": ("El resto son {n} {parts}: {burdens} de cargas y {credits} de créditos."),
    },
    "rest_elementary_flows": {
        "en": "elementary flows",
        "es": "flujos elementales",
    },
    "rest_life_cycle_stages": {
        "en": "life-cycle stages",
        "es": "etapas del ciclo de vida",
    },
    "panel_by_stage": {
        "en": "By life-cycle stage",
        "es": "Por etapa del ciclo de vida",
    },
    "panel_by_process": {"en": "By process", "es": "Por proceso"},
    "panel_by_flow": {"en": "By elementary flow", "es": "Por flujo elemental"},
    "panel_along_supply_chain": {
        "en": "Along the supply chain",
        "es": "A lo largo de la cadena de suministro",
    },
    "panel_method": {"en": "Method: {method}", "es": "Método: {method}"},
    "panel_database": {"en": "Database: {database}", "es": "Base de datos: {database}"},
    "panel_share_of_total": {"en": "% of the total", "es": "% del total"},
    "panel_comes_from": {"en": "Where it comes from", "es": "De dónde viene"},
    "panel_rows_nest": {
        "en": "Each row includes the rows indented under it, so the rows do not add up.",
        "es": (
            "Cada fila incluye las que tiene debajo con sangría, así que las filas no se suman."
        ),
    },
    "panel_input_under": {
        "en": "taken in: a net subtracts it",
        "es": "lo que se absorbe: un neto lo resta",
    },
    "panel_input_note": {
        "en": "This category counts what is taken in: a net subtracts it.",
        "es": "Esta categoría cuenta lo que se absorbe: un neto lo resta.",
    },
    "without_avoided_products": {
        "en": "Without avoided products",
        "es": "Sin productos evitados",
    },
    "tree_deeper": {
        "en": "The tree goes deeper than the levels shown.",
        "es": "El árbol sigue más allá de los niveles mostrados.",
    },
    "comparison_title": {
        "en": "Comparison of {n} cases",
        "es": "Comparación de {n} casos",
    },
    "comparison_against": {"en": "against {label}", "es": "frente a {label}"},
    "comparison_not_calculated": {
        "en": "{label} is not calculated: {reason}",
        "es": "{label} está sin calcular: {reason}",
    },
    "comparison_no_figure": {
        "en": "{label} holds no figure for {short_label}",
        "es": "{label} no tiene cifra de {short_label}",
    },
    "inventory_every": {
        "en": "Every elementary flow",
        "es": "Todos los flujos elementales",
    },
    "inventory_inputs": {"en": "Inputs", "es": "Entradas"},
    "inventory_outputs": {"en": "Outputs", "es": "Salidas"},
    "inventory_named": {"en": "named {query}", "es": "con nombre {query}"},
    "inventory_by_compartment": {
        "en": "by compartment, then name",
        "es": "por compartimento y nombre",
    },
    "inventory_largest_first": {
        "en": "largest amounts first",
        "es": "de mayor a menor cantidad",
    },
    "inventory_more": {
        "en": "more on the next page",
        "es": "hay más en la página siguiente",
    },
    "inventory_empty_narrowed": {
        "en": "No flow matches.",
        "es": "Ningún flujo coincide.",
    },
    "inventory_empty": {
        "en": "The inventory holds no flow.",
        "es": "El inventario no tiene ningún flujo.",
    },
    "level": {"en": "level", "es": "nivel"},
    "gate_check_hash_currency": {"en": "Hash currency", "es": "Vigencia del hash"},
    "gate_check_method_consistency": {
        "en": "Method consistency",
        "es": "Coherencia del método",
    },
    "gate_check_database_consistency": {
        "en": "Database consistency",
        "es": "Coherencia de la base de datos",
    },
    "gate_check_source_states": {"en": "Source states", "es": "Estados de las fuentes"},
    "gate_check_prose_bindings": {"en": "Prose bindings", "es": "Cifras citadas en la prosa"},
    "gate_check_narrative_staleness": {
        "en": "Narrative staleness",
        "es": "Vigencia de la narrativa",
    },
    "gate_check_required_metadata": {
        "en": "Required metadata",
        "es": "Metadatos requeridos",
    },
    "gate_outcome_pass": {"en": "passes", "es": "cumple"},
    "gate_outcome_warn": {"en": "warns", "es": "avisa"},
    "gate_outcome_fail": {"en": "fails", "es": "no cumple"},
    "gate_hash_currency_ok": {
        "en": "every source is at its current hash",
        "es": "cada fuente está en su hash vigente",
    },
    "gate_hash_currency_fail": {
        "en": "{sources} pins a hash the system has moved past",
        "es": "{sources} fija un hash que el sistema ya superó",
    },
    "gate_method_consistency_ok": {
        "en": "every table holds each score it names",
        "es": "cada tabla contiene cada resultado que nombra",
    },
    "gate_method_consistency_fail": {
        "en": "no score for {pairs}",
        "es": "sin resultado para {pairs}",
    },
    "gate_database_consistency_fail": {
        "en": "sources were read on {builds}",
        "es": "las fuentes se leyeron en {builds}",
    },
    "gate_database_consistency_none": {
        "en": "no source names a database",
        "es": "ninguna fuente nombra una base de datos",
    },
    "gate_database_consistency_ok": {
        "en": "every source was read on {database}",
        "es": "todas las fuentes se leyeron en {database}",
    },
    "gate_source_states_ok": {
        "en": "every source was read",
        "es": "todas las fuentes fueron leídas",
    },
    "gate_source_states_fail": {"en": "{alias} is {state}", "es": "{alias} es {state}"},
    "gate_prose_bindings_ok": {
        "en": "every narrative cites figures alone and holds its claims",
        "es": "cada narrativa cita solo cifras y sostiene sus afirmaciones",
    },
    "gate_prose_bindings_fail": {
        "en": "{narrative_id}: {found}",
        "es": "{narrative_id}: {found}",
    },
    "gate_prose_typed": {
        "en": "{text} at {start} is typed, not cited",
        "es": "{text} en {start} está escrita, no citada",
    },
    "gate_narrative_staleness_ok": {
        "en": "every narrative holds its pinned figures",
        "es": "cada narrativa conserva las cifras que fijó",
    },
    "gate_narrative_graded": {
        "en": "{narrative_id} is {grade}",
        "es": "{narrative_id} está {grade}",
    },
    "counts_other_stages": {
        "en": "{source} counts other stages",
        "es": "{source} cuenta otras etapas",
    },
    "reason_no_row": {
        "en": "{block} holds no row",
        "es": "{block} no tiene ninguna fila",
    },
    "reason_zero_total": {
        "en": "{block} divides a total of zero, so no share is defined",
        "es": "{block} divide un total de cero, así que no se define ningún aporte",
    },
    "reason_run_no_category": {
        "en": "run {run} answers no category",
        "es": "la corrida {run} no responde ninguna categoría",
    },
    "reason_stage_missing": {
        "en": "{system} holds no stage {named}; it holds {held}",
        "es": "{system} no tiene la etapa {named}; tiene {held}",
    },
    "reason_nothing_counted": {
        "en": "{system} reports every process's stage separately; nothing is counted",
        "es": "{system} informa por separado la etapa de cada proceso; no se cuenta nada",
    },
    "reason_shared_taking": {
        "en": (
            "{system} is taken by {taker} too, so what it holds of the stage '{stage}' "
            "cannot be reported separately"
        ),
        "es": (
            "{taker} también toma {system}, así que lo que contiene de la etapa '{stage}' "
            "no puede informarse por separado"
        ),
    },
    "reason_loop_without_credit": {
        "en": (
            "without its avoided products, the loop through {named} uses more of its products "
            "than it makes, so what each part adds cannot be told: contribution_analysis by "
            "process answers this model"
        ),
        "es": (
            "sin sus productos evitados, el bucle que pasa por {named} usa más de sus productos "
            "de lo que produce, así que no puede decirse lo que aporta cada parte: "
            "contribution_analysis por proceso sí responde para este modelo"
        ),
    },
    "reason_run_other_boundary": {
        "en": (
            "run {run} reports {run_choice} separately, and the source {source_choice}; "
            "start_monte_carlo with reported_separately={source_choice}"
        ),
        "es": (
            "la corrida {run} informa {run_choice} por separado, y la fuente {source_choice}; "
            "inicia start_monte_carlo con reported_separately={source_choice}"
        ),
    },
    "gate_required_metadata_ok": {
        "en": "every source carries the metadata its role requires",
        "es": "cada fuente lleva los metadatos que su rol requiere",
    },
    "gate_required_metadata_fail": {"en": "missing {keys}", "es": "falta {keys}"},
    "workbook_overview": {"en": "Overview", "es": "Resumen"},
    "workbook_sources": {"en": "Sources", "es": "Fuentes"},
    "workbook_checks": {"en": "Checks", "es": "Comprobaciones"},
    "workbook_incomplete": {"en": "Incomplete", "es": "Incompleto"},
    "workbook_row": {"en": "row", "es": "fila"},
    "workbook_note": {"en": "note", "es": "nota"},
    "workbook_no_database": {"en": "no database", "es": "sin base de datos"},
    "workbook_gate": {"en": "gate", "es": "control"},
    "workbook_check": {"en": "check", "es": "comprobación"},
    "workbook_outcome": {"en": "outcome", "es": "resultado"},
    "workbook_detail": {"en": "detail", "es": "detalle"},
    "workbook_block": {"en": "block", "es": "bloque"},
    "workbook_section": {"en": "section", "es": "sección"},
    "workbook_state": {"en": "state", "es": "estado"},
    "workbook_causes": {"en": "causes", "es": "causas"},
    "workbook_reason": {"en": "reason", "es": "motivo"},
    "workbook_title": {"en": "title", "es": "título"},
    "workbook_description": {"en": "description", "es": "descripción"},
    "workbook_about": {"en": "about", "es": "acerca de"},
    "workbook_seq": {"en": "seq", "es": "secuencia"},
    "workbook_passed": {"en": "passed", "es": "superado"},
    "workbook_source_alias": {"en": "alias", "es": "alias"},
    "workbook_source_label": {"en": "label", "es": "etiqueta"},
    "workbook_source_system": {"en": "system", "es": "sistema"},
    "workbook_source_product_system_id": {
        "en": "product_system_id",
        "es": "id del sistema de producto",
    },
    "workbook_source_content_hash": {"en": "content_hash", "es": "hash"},
    "workbook_source_current": {"en": "current", "es": "vigente"},
    "workbook_source_state": {"en": "state", "es": "estado"},
    "workbook_source_database": {"en": "database", "es": "base de datos"},
    "workbook_source_build": {"en": "build", "es": "versión de la base de datos"},
    "workbook_source_quantity": {"en": "quantity", "es": "cantidad"},
    "workbook_source_unit": {"en": "unit", "es": "unidad"},
    "workbook_source_role": {"en": "role", "es": "rol"},
    "workbook_source_variant": {"en": "variant", "es": "caso"},
    "workbook_result": {"en": "result", "es": "resultado"},
    "workbook_unit": {"en": "unit", "es": "unidad"},
    "workbook_per": {"en": "per", "es": "por"},
    "workbook_separate": {"en": "reported separately", "es": "informado por separado"},
    "workbook_taken": {"en": "Counted below zero", "es": "Contado bajo cero"},
    "workbook_case": {"en": "case", "es": "caso"},
    "workbook_method": {"en": "method", "es": "método"},
    "caption_matrix": {
        "en": "Results of {source} by life-cycle stage",
        "es": "Resultados de {source} por etapa del ciclo de vida",
    },
    "caption_parameter": {
        "en": "Parameters of {source}",
        "es": "Parámetros de {source}",
    },
    "figure_matrix_label": {
        "en": "{row} of {source}, {column}",
        "es": "{row} de {source}, {column}",
    },
    "matrix_total": {"en": "Total, {first} to {last}", "es": "Total, {first} a {last}"},
    "matrix_total_of": {"en": "Total of {stages}", "es": "Total de {stages}"},
    "matrix_total_adds": {
        "en": "The total adds {stages}.",
        "es": "El total suma {stages}.",
    },
    "matrix_all_separate": {
        "en": "Every stage shown is reported separately.",
        "es": "Todas las etapas mostradas se informan por separado.",
    },
    "matrix_left_out": {
        "en": "Left out of the table and its total: {stages}.",
        "es": "Fuera de la tabla y de su total: {stages}.",
    },
    "not_declared": {"en": "not declared", "es": "no declarado"},
    "caption_graph": {"en": "Model by stage", "es": "Modelo por etapa"},
    "graph_note_share": {
        "en": "Each percentage is the stage's part of the total. The arrows show who supplies "
        "whom, not how much.",
        "es": "Cada porcentaje es la parte de la etapa en el total. Las flechas indican quién "
        "suministra a quién, no cuánto.",
    },
    "graph_note_amount": {
        "en": "Each figure is what the stage adds or takes away, in {unit}. The arrows show who "
        "supplies whom, not how much.",
        "es": "Cada cifra es lo que la etapa suma o resta, en {unit}. Las flechas indican quién "
        "suministra a quién, no cuánto.",
    },
    "graph_supplies": {"en": "Supplies", "es": "Suministra"},
    "ring_note": {"en": "of the total", "es": "del total"},
    "count_process_one": {"en": "1 process", "es": "1 proceso"},
    "count_process_many": {"en": "{n} processes", "es": "{n} procesos"},
    "count_stage_one": {"en": "1 stage", "es": "1 etapa"},
    "count_stage_many": {"en": "{n} stages", "es": "{n} etapas"},
    "count_link_one": {"en": "1 link", "es": "1 enlace"},
    "count_link_many": {"en": "{n} links", "es": "{n} enlaces"},
    "count_linked_one": {"en": "1 linked system", "es": "1 sistema enlazado"},
    "count_linked_many": {"en": "{n} linked systems", "es": "{n} sistemas enlazados"},
    "gap_no_stages": {
        "en": "No process of the model states a life-cycle stage.",
        "es": "Ningún proceso del modelo declara una etapa del ciclo de vida.",
    },
    "gap_stage_missing": {
        "en": "This figure is not shown: the model holds no stage of that name.",
        "es": "Esta figura no se muestra: el modelo no tiene una etapa con ese nombre.",
    },
    "gap_parameter_missing": {
        "en": "This figure names a parameter the model does not hold.",
        "es": "Esta figura nombra un parámetro que el modelo no tiene.",
    },
    "parameter_what": {"en": "What it is", "es": "Qué es"},
    "parameter_value": {"en": "Value", "es": "Valor"},
    "parameter_unit": {"en": "Unit", "es": "Unidad"},
    "parameter_spread": {"en": "Spread", "es": "Dispersión"},
    "parameter_cases": {"en": "Cases", "es": "Casos"},
    "spread_lognormal": {
        "en": "lognormal, σ ln {scale}",
        "es": "lognormal, σ ln {scale}",
    },
    "spread_normal": {"en": "normal, σ {scale}", "es": "normal, σ {scale}"},
    "spread_triangular": {
        "en": "triangular, {low} to {high}",
        "es": "triangular, {low} a {high}",
    },
    "spread_uniform": {"en": "uniform, {low} to {high}", "es": "uniforme, {low} a {high}"},
    "spread_calculated": {"en": "calculated", "es": "calculado"},
    "spread_fixed": {"en": "fixed", "es": "fijo"},
    "workbook_stage": {"en": "Stage", "es": "Etapa"},
    "workbook_amount": {"en": "Amount", "es": "Cantidad"},
    "workbook_share": {"en": "Share", "es": "Aporte"},
    "workbook_from": {"en": "From", "es": "De"},
    "workbook_to": {"en": "To", "es": "A"},
    "workbook_arrows": {"en": "Arrows", "es": "Flechas"},
}

_DECIMAL_SEPARATORS: Mapping[Language, str] = {"en": ".", "es": ","}
_SUPERSCRIPT = str.maketrans("0123456789-", "⁰¹²³⁴⁵⁶⁷⁸⁹⁻")
_THOUSANDS_BREAK = "\u202f"
_SCIENCE_BREAK = "\u202f×\u202f10"
MINUS = "\u2212"


class ReportWords(BaseModel):
    """The fixed words a surface draws around a report's blocks."""

    table: str
    figure: str
    contents: str
    sources: str
    version: str
    draft_version: str
    continued: str
    appendix: str
    total: str
    stage: str
    amount: str
    share: str
    supplies: str
    base: str
    case: str
    change: str
    central: str
    median: str
    reported: str
    variation: str
    running: str


def said(word: WordKey, language: Language, **values: str) -> str:
    """The word or sentence of this key in this language, its fields filled."""
    return WORDS[word][language].format(**values)


def _grouped(integer: str) -> str:
    digits = integer
    if len(digits) < 5:
        return digits
    groups: list[str] = []
    while digits:
        groups.append(digits[-3:])
        digits = digits[:-3]
    return _THOUSANDS_BREAK.join(reversed(groups))


def printed_number(
    value: float, digits: int, language: Language, *, force_scientific: bool = False
) -> str:
    """A number in the language's notation to so many significant figures, with `MINUS` for a
    negative value, in scientific notation where `force_scientific` or the value's size calls
    for it."""
    if value == 0:
        return "0"
    sign = MINUS if value < 0 else ""
    separator = _DECIMAL_SEPARATORS[language]
    magnitude = abs(value)
    if not force_scientific and 1e-3 <= magnitude < 1e6:
        exponent = math.floor(math.log10(magnitude))
        decimals = digits - 1 - exponent
        text = f"{round(magnitude, decimals):.{max(0, decimals)}f}"
        integer, _, fraction = text.partition(".")
        printed = _grouped(integer)
        number = printed if not fraction else f"{printed}{separator}{fraction}"
        return sign + number
    mantissa, _, exponent = f"{magnitude:.{digits - 1}e}".partition("e")
    power = str(int(exponent)).translate(_SUPERSCRIPT)
    return f"{sign}{mantissa.replace('.', separator)}{_SCIENCE_BREAK}{power}"


def printed_tick(value: float, step: float, largest: float, language: Language) -> str:
    """A tick at this value printed with the figures its step needs, in the one notation its
    scale's largest tick calls for."""
    if value == 0:
        return "0"
    sign = MINUS if value < 0 else ""
    magnitude = abs(value)
    size = abs(largest)
    exponent = int(Decimal(str(step)).normalize().as_tuple().exponent)
    if 1e-3 <= size < 1e6:
        decimals = max(0, -exponent)
        separator = _DECIMAL_SEPARATORS[language]
        text = f"{magnitude:.{decimals}f}"
        integer, _, fraction = text.partition(".")
        printed = _grouped(integer)
        number = printed if not fraction else f"{printed}{separator}{fraction}"
        return sign + number
    digits = max(1, Decimal(str(magnitude)).adjusted() - exponent + 1)
    return printed_number(value, digits, language, force_scientific=True)


def printed_signed(value: float, digits: int, language: Language) -> str:
    """A change printed with its sign: plus for a rise, a minus sign for a fall, and zero
    alone."""
    if value == 0:
        return "0"
    sign = "+" if value > 0 else MINUS
    return f"{sign}{printed_number(abs(value), digits, language)}"


def printed_change(value: float, base: float, unit: str, digits: int, language: Language) -> str:
    """A change against a base: a signed percentage at one decimal where the base is above zero
    and above EQUAL times the value's magnitude, and the signed difference in the unit otherwise."""
    if base > 0 and base > EQUAL * abs(value):
        if constant((value, base)):
            return _printed_percent(0.0, language)
        percent = (value - base) / base * 100
        if f"{abs(percent):.1f}" == "0.0":
            return _printed_percent(0.0, language)
        if percent > 0:
            return f"+{_printed_percent(percent, language)}"
        return _printed_percent(percent, language)
    if constant((value, base)):
        return _with_unit("0", unit)
    text = printed_signed(value - base, digits, language)
    return _with_unit(text, unit)


def _printed_percent(percent: float, language: Language) -> str:
    """A percentage at one decimal with `MINUS` for a negative value, its groups and a narrow
    space before its sign."""
    sign = MINUS if percent < 0 else ""
    separator = _DECIMAL_SEPARATORS[language]
    text = f"{abs(percent):.1f}"
    integer, _, fraction = text.partition(".")
    return f"{sign}{_grouped(integer)}{separator}{fraction}\u202f%"


def printed_amount(value: float, language: Language) -> str:
    """A number printed to three significant figures with trailing fraction zeros and a bare
    separator dropped, scientific notation as printed_number prints it."""
    text = printed_number(value, 3, language)
    if "×" in text:
        return text
    separator = _DECIMAL_SEPARATORS[language]
    if separator in text:
        return text.rstrip("0").rstrip(separator)
    return text


def printed_literal(value: int | float, language: Language) -> str:
    """A number a source states, printed as it stands: an integer in its digits without grouping,
    another number in Python's shortest representation, both in the language's decimal
    notation."""
    if isinstance(value, int):
        return str(value).replace("-", MINUS)
    return repr(value).replace(".", _DECIMAL_SEPARATORS[language]).replace("-", MINUS)


def _with_unit(text: str, unit: str) -> str:
    """A printed number with its unit written as a report writes it."""
    if unit in ("", "-"):
        return text
    if unit == "%":
        return f"{text}\u202f%"
    if unit == "pp":
        return f"{text} pp"
    if unit == "×":
        return f"{text}×"
    return f"{text} {unit}"


def rendered(value: float, unit: str, digits: int, language: Language) -> str:
    """A figure as prose states it: its number and its unit."""
    return _with_unit(printed_number(value, digits, language), unit)


def printed_share(share: float, language: Language) -> str:
    """A share of a total, given as a fraction of it, as a report prints it: two decimals and a
    per cent sign, `0 %` for no share at all, and less than a hundredth of a per cent for one that
    would round to none."""
    if share == 0:
        return "0 %"
    separator = _DECIMAL_SEPARATORS[language]
    percent = 100 * share
    if f"{abs(percent):.2f}" == "0.00":
        return f"< 0{separator}01 %"
    sign = MINUS if percent < 0 else ""
    return f"{sign}{abs(percent):.2f}".replace(".", separator) + " %"


def printed_distribution_share(share: float, language: Language) -> str:
    """A share of draws as a percentage at one decimal with a narrow space before its sign."""
    return _printed_percent(100 * share, language)


def report_words(language: Language) -> ReportWords:
    """The fixed report words in this language."""
    return ReportWords(
        table=said("table", language),
        figure=said("figure", language),
        contents=said("contents", language),
        sources=said("source_table_caption", language),
        version=said("version", language),
        draft_version=said("draft_version", language),
        continued=said("continued", language),
        appendix=said("appendix", language),
        total=said("total", language),
        stage=said("workbook_stage", language),
        amount=said("workbook_amount", language),
        share=said("workbook_share", language),
        supplies=said("graph_supplies", language),
        base=said("chart_base", language),
        case=said("chart_case", language),
        change=said("chart_change", language),
        central=said("chart_central", language),
        median=said("chart_median", language),
        reported=said("chart_reported", language),
        variation=said("attribution_change", language),
        running=said("attribution_running", language),
    )
