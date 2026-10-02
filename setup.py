"""Shared notebook configuration for RSRS Databricks demos."""

CATALOG = "rsrs_dev"
SCHEMA = "parse_docs"

VOLUME_BRONZE_RAW_DOCS = "bronze_raw_docs"
VOLUME_SILVER_PARSED_IMAGES = "silver_parsed_images"
VOLUME_GOLD_ARTIFACTS = "gold_artifacts"

TABLE_BRONZE_MANIFEST = "bronze_documents_manifest"
TABLE_BRONZE_PARSED = "bronze_docs_parsed"

TABLE_SILVER_DOCUMENT_PAGES = "silver_document_pages"
TABLE_SILVER_DOCUMENT_TABLES = "silver_document_tables"
TABLE_SILVER_DOCUMENT_IMAGES = "silver_document_images"
TABLE_SILVER_DOCUMENTS = "silver_documents"
TABLE_SILVER_CHUNKED = "silver_docs_chunked"
TABLE_SILVER_KG_RAW = "silver_kg_raw"
TABLE_SILVER_LINKKG_MENTIONS = "silver_linkkg_mentions"
TABLE_SILVER_LINKKG_MAPPINGS = "silver_linkkg_mappings"
TABLE_SILVER_LINKKG_MEMORY = "silver_linkkg_memory"
TABLE_SILVER_LINKKG_RESOLVED = "silver_linkkg_resolved"
TABLE_SILVER_LINKKG_ASSERTIONS = "silver_linkkg_assertions"
TABLE_SILVER_SPREADSHEET_SHEETS = "silver_spreadsheet_sheets"

TABLE_GOLD_RETRIEVAL = "gold_retrieval_chunks"
TABLE_GOLD_RETRIEVAL_HIER = "gold_retrieval_chunks_hier"
TABLE_GOLD_KG_ENTITIES = "gold_kg_entities"
TABLE_GOLD_KG_RELATIONSHIPS = "gold_kg_relationships"

# Chunking configuration — shared across chunking notebooks (agents 01 and 02).
# Target and max are in characters. Embedding models used in agent 03 have a
# ~512-token window (~2000 chars for French legal text), so TARGET keeps most
# chunks within one window. MAX caps dense pages at double the target.
# OVERLAP duplicates ~one paragraph at chunk boundaries so boundary-spanning
# facts are retrievable from either side. Set to 0 to disable overlap.
CHUNK_TARGET_CHARS = 2000
CHUNK_MAX_CHARS = 4000
CHUNK_OVERLAP_CHARS = 250

# Versioned method strings for chunks written by notebook 06.
# Bump when the algorithm changes so mixed-method rows remain distinguishable.
CHUNKING_METHOD_DOCUMENT    = "page_window_v1"
CHUNKING_METHOD_SPREADSHEET = "spreadsheet_sheet_v1"

PATH_BRONZE_RAW_DOCS = f"/Volumes/{CATALOG}/{SCHEMA}/{VOLUME_BRONZE_RAW_DOCS}"
PATH_SILVER_PARSED_IMAGES = f"/Volumes/{CATALOG}/{SCHEMA}/{VOLUME_SILVER_PARSED_IMAGES}"
PATH_GOLD_ARTIFACTS = f"/Volumes/{CATALOG}/{SCHEMA}/{VOLUME_GOLD_ARTIFACTS}"

# Databricks AI Search (Vector Search) configuration — agent 03.
# Endpoint and index were created by hand in the Databricks UI on 26 July 2026.
# These are configuration values, not secrets; the workspace URL is NOT stored here.
VECTOR_SEARCH_ENDPOINT      = "rsrs_parse_vector_db"
VECTOR_SEARCH_ENDPOINT_TYPE = "STANDARD"
VECTOR_SEARCH_INDEX         = "rsrs_dev.parse_docs.qwen3_0_6b_v2"
VECTOR_SEARCH_INDEX_HIER    = "rsrs_dev.parse_docs.qwen3_0_6b_hier_v1"
EMBEDDING_MODEL_ENDPOINT    = "databricks-qwen3-embedding-0-6b"

# Evidence extraction retrieval configuration — agent 04, notebook 08a.
# CHUNKS_PER_QUERY: number of chunks requested from the index per retrieval call.
# Start at 50 (40–60 range). Retrieving more improves recall at the cost of a
# larger model input; the index returns at most 100 per Databricks guidance.
# REQUEST_BUDGET_BYTES: per-request UTF-8 byte ceiling before the notebook
# batches the chunk set across multiple model calls. Set below the ~400 KB
# serving-endpoint cap so there is headroom for the prompt text.
EVIDENCE_CHUNKS_PER_QUERY     = 50
EVIDENCE_REQUEST_BUDGET_BYTES = 350_000

__all__ = [
    "CATALOG",
    "SCHEMA",
    "VOLUME_BRONZE_RAW_DOCS",
    "VOLUME_SILVER_PARSED_IMAGES",
    "VOLUME_GOLD_ARTIFACTS",
    "TABLE_BRONZE_MANIFEST",
    "TABLE_BRONZE_PARSED",
    "TABLE_SILVER_DOCUMENT_PAGES",
    "TABLE_SILVER_DOCUMENT_TABLES",
    "TABLE_SILVER_DOCUMENT_IMAGES",
    "TABLE_SILVER_DOCUMENTS",
    "TABLE_SILVER_CHUNKED",
    "TABLE_SILVER_KG_RAW",
    "TABLE_SILVER_LINKKG_MENTIONS",
    "TABLE_SILVER_LINKKG_MAPPINGS",
    "TABLE_SILVER_LINKKG_MEMORY",
    "TABLE_SILVER_LINKKG_RESOLVED",
    "TABLE_SILVER_LINKKG_ASSERTIONS",
    "TABLE_SILVER_SPREADSHEET_SHEETS",
    "TABLE_GOLD_RETRIEVAL",
    "TABLE_GOLD_RETRIEVAL_HIER",
    "TABLE_GOLD_KG_ENTITIES",
    "TABLE_GOLD_KG_RELATIONSHIPS",
    "PATH_BRONZE_RAW_DOCS",
    "PATH_SILVER_PARSED_IMAGES",
    "PATH_GOLD_ARTIFACTS",
    "CHUNK_TARGET_CHARS",
    "CHUNK_MAX_CHARS",
    "CHUNK_OVERLAP_CHARS",
    "CHUNKING_METHOD_DOCUMENT",
    "CHUNKING_METHOD_SPREADSHEET",
    "VECTOR_SEARCH_ENDPOINT",
    "VECTOR_SEARCH_ENDPOINT_TYPE",
    "VECTOR_SEARCH_INDEX",
    "VECTOR_SEARCH_INDEX_HIER",
    "EMBEDDING_MODEL_ENDPOINT",
    "EVIDENCE_CHUNKS_PER_QUERY",
    "EVIDENCE_REQUEST_BUDGET_BYTES",
]