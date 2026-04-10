from __future__ import annotations

from typing import Any, Dict, List, Optional

from neo4j import GraphDatabase


class Neo4jClient:
    def __init__(
        self,
        uri: str,
        username: str,
        password: str,
        database: str,
    ) -> None:
        self._driver = GraphDatabase.driver(
            uri,
            auth=(username, password),
            connection_timeout=3,
            connection_acquisition_timeout=3,
            max_transaction_retry_time=1,
            max_connection_lifetime=300,
        )
        self._database = database

    def close(self) -> None:
        self._driver.close()

    def execute_cypher(
        self,
        cypher: str,
        parameters: Optional[Dict[str, Any]] = None,
        read_only: bool = True,
    ) -> List[Dict[str, Any]]:
        params = parameters or {}
        with self._driver.session(database=self._database) as session:
            if read_only:
                result = session.execute_read(lambda tx: tx.run(cypher, params).data())
            else:
                result = session.execute_write(lambda tx: tx.run(cypher, params).data())
        return result

    def health_check(self) -> bool:
        try:
            self._driver.verify_connectivity()
            return True
        except Exception:
            return False
