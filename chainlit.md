# Legal Knowledge Graph Assistant

This application is a graph-based legal query system built on Neo4j for the Companies Act corpus.
It provides accurate, traceable answers for legal questions using graph retrieval and Gemini 2.5 Pro.

## What This Application Does

1. Finds the current version of a section.
2. Tracks amendments affecting a section.
3. Finds rules applicable under a section.
4. Explains a section with structured legal context.

All answers are grounded in graph evidence and include citations.

## Ways To Interact

1. Type your legal query in the chat input and send.
2. Use the four starter buttons below the composer for common queries.
3. Use the microphone button for speech input.
4. Use Show Trace on any answer to inspect:
	- Query type
	- Cypher query
	- Parameters
	- Returned graph records

## Example Queries

1. What is the current version of Section 58?
2. What amendments affected Section 58?
3. Which rules are applicable under Section 3?
4. Explain Section 10A with context.

## Notes

1. If speech input is blocked, enable microphone permission for localhost in your browser.
2. If data seems outdated, re-run ingestion to refresh graph state.
