from app.models import QueryType


CYPHER_TEMPLATES = {
    QueryType.SECTION_VERSIONING: """
        MATCH (s:Section {section_number: $section_number})
        OPTIONAL MATCH (a:Act)-[:HAS_SECTION]->(s)
        OPTIONAL MATCH (s)-[:CURRENT_VERSION]->(v:ProvisionVersion)
        RETURN
            a.title AS act_title,
            s.section_number AS section_number,
            s.title AS section_title,
            s.is_omitted AS is_omitted,
            coalesce(v.text, s.title) AS current_text,
            v.valid_from AS valid_from,
            v.valid_to AS valid_to
    """,
    QueryType.AMENDMENT_TRACKING: """
        MATCH (s:Section {section_number: $section_number})
        OPTIONAL MATCH (s)-[:AMENDED_BY]->(am:Amendment)
        OPTIONAL MATCH (am)-[chg:INSERTS|SUBSTITUTES|DELETES]->(s)
        WITH
            s,
            [item IN collect(DISTINCT CASE WHEN am.amendment_id IS NOT NULL THEN {
                amendment_id: am.amendment_id,
                amendment_title: am.title,
                amendment_year: am.year,
                effective_date: am.effective_date,
                change_type: type(chg)
            } END) WHERE item IS NOT NULL] AS amendments
        RETURN
            s.section_number AS section_number,
            s.title AS section_title,
            amendments
    """,
    QueryType.RULE_APPLICABILITY: """
        MATCH (s:Section {section_number: $section_number})
        OPTIONAL MATCH (r:Rule)-[:DERIVED_RULE]->(s)
        RETURN
            s.section_number AS section_number,
            r.rule_number AS rule_number,
            r.title AS rule_title
        ORDER BY toInteger(r.rule_number), r.rule_number
    """,
    QueryType.CONTEXT_EXPLANATION: """
        MATCH (s:Section {section_number: $section_number})
        OPTIONAL MATCH (s)-[:CURRENT_VERSION]->(v:ProvisionVersion)
        OPTIONAL MATCH (s)<-[:DERIVED_RULE]-(r:Rule)
        OPTIONAL MATCH (s)-[:AMENDED_BY]->(am:Amendment)
        OPTIONAL MATCH (s)-[:REFERS_TO]->(ref:Section)
        WITH
            s,
            v,
            [item IN collect(DISTINCT CASE WHEN r.rule_number IS NOT NULL THEN {
                rule_number: r.rule_number,
                title: r.title,
                text: r.text
            } END) WHERE item IS NOT NULL] AS rules,
            [item IN collect(DISTINCT CASE WHEN am.title IS NOT NULL THEN {
                title: am.title,
                year: am.year,
                effective_date: am.effective_date
            } END) WHERE item IS NOT NULL] AS amendments,
            [item IN collect(DISTINCT CASE WHEN ref.section_number IS NOT NULL THEN {
                section_number: ref.section_number,
                title: ref.title
            } END) WHERE item IS NOT NULL] AS references
        RETURN
            s.section_number AS section_number,
            s.title AS section_title,
            s.is_omitted AS is_omitted,
            coalesce(v.text, s.title) AS current_text,
            rules,
            amendments,
            references
    """,
}


CONTEXT_VECTOR_TEMPLATE = """
    CALL db.index.vector.queryNodes($index_name, $top_k, $embedding)
    YIELD node, score
    WITH node, score
    MATCH (s:Section)-[:CURRENT_VERSION]->(node)
    OPTIONAL MATCH (s)<-[:DERIVED_RULE]-(r:Rule)
    OPTIONAL MATCH (s)-[:AMENDED_BY]->(am:Amendment)
    WITH
        s,
        node,
        score,
        [item IN collect(DISTINCT CASE WHEN r.rule_number IS NOT NULL THEN {
            rule_number: r.rule_number,
            title: r.title,
            text: r.text
        } END) WHERE item IS NOT NULL] AS rules,
        [item IN collect(DISTINCT CASE WHEN am.title IS NOT NULL THEN {
            title: am.title,
            year: am.year,
            effective_date: am.effective_date
        } END) WHERE item IS NOT NULL] AS amendments
    RETURN
        s.section_number AS section_number,
        s.title AS section_title,
        coalesce(node.text, s.title) AS current_text,
        score AS similarity,
        rules,
        amendments
    ORDER BY similarity DESC
"""
