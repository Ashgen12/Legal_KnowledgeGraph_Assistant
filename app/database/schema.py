from app.config import Settings
from app.database.neo4j_client import Neo4jClient


CONSTRAINT_STATEMENTS = [
    "CREATE CONSTRAINT act_id_unique IF NOT EXISTS FOR (n:Act) REQUIRE n.act_id IS UNIQUE",
    "CREATE CONSTRAINT section_id_unique IF NOT EXISTS FOR (n:Section) REQUIRE n.section_id IS UNIQUE",
    "CREATE CONSTRAINT subsection_id_unique IF NOT EXISTS FOR (n:Subsection) REQUIRE n.subsection_id IS UNIQUE",
    "CREATE CONSTRAINT clause_id_unique IF NOT EXISTS FOR (n:Clause) REQUIRE n.clause_id IS UNIQUE",
    "CREATE CONSTRAINT rule_id_unique IF NOT EXISTS FOR (n:Rule) REQUIRE n.rule_id IS UNIQUE",
    "CREATE CONSTRAINT amendment_id_unique IF NOT EXISTS FOR (n:Amendment) REQUIRE n.amendment_id IS UNIQUE",
    "CREATE CONSTRAINT version_id_unique IF NOT EXISTS FOR (n:ProvisionVersion) REQUIRE n.version_id IS UNIQUE",
]


def ensure_schema(client: Neo4jClient, settings: Settings) -> None:
    for statement in CONSTRAINT_STATEMENTS:
        client.execute_cypher(statement, read_only=False)

    provision_vector_index = (
        f"CREATE VECTOR INDEX {settings.provision_vector_index_name} IF NOT EXISTS "
        "FOR (n:ProvisionVersion) ON (n.embedding) "
        "OPTIONS {indexConfig: {`vector.dimensions`: $dimensions, `vector.similarity_function`: 'cosine'}}"
    )
    client.execute_cypher(
        provision_vector_index,
        parameters={"dimensions": settings.vector_dimensions},
        read_only=False,
    )

    rule_vector_index = (
        f"CREATE VECTOR INDEX {settings.rule_vector_index_name} IF NOT EXISTS "
        "FOR (n:Rule) ON (n.embedding) "
        "OPTIONS {indexConfig: {`vector.dimensions`: $dimensions, `vector.similarity_function`: 'cosine'}}"
    )
    client.execute_cypher(
        rule_vector_index,
        parameters={"dimensions": settings.vector_dimensions},
        read_only=False,
    )
