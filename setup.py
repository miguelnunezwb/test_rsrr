"""Shared notebook configuration for RSRS Databricks demos.

Confirms Spark can reach the Databricks cluster, then sets catalog and table names.
"""

import os
from pathlib import Path

# Spark is injected on Databricks and by Databricks Connect. A local Jupyter
# kernel restart often drops it, so create a Connect session when needed.
try:
    spark  # noqa: F821
except NameError:
    env_path = Path(__file__).resolve().parent / ".databricks" / ".databricks.env"
    if env_path.is_file() and not os.environ.get("DATABRICKS_CLUSTER_ID"):
        for raw in env_path.read_text().splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, value = line.partition("=")
            if key.startswith(("DATABRICKS_", "SPARK_CONNECT_")):
                os.environ.setdefault(key, value)
    from databricks.connect import DatabricksSession

    spark = DatabricksSession.builder.getOrCreate()

# Prove Spark can reach the attached Databricks cluster.
try:
    _cluster_name = spark.conf.get(
        "spark.databricks.clusterUsageTags.clusterName", "unknown"
    )
    _cluster_id = spark.conf.get(
        "spark.databricks.clusterUsageTags.clusterId", "unknown"
    )
except Exception as exc:
    raise RuntimeError(
        "Spark is not available. Connect to a Databricks cluster and retry."
    ) from exc

print("Cluster connection confirmed.")
print(_cluster_name)
print(_cluster_id)

CATALOG = "prd_datascience_gfdrrsirshirs"
SCHEMA = "sirs"

VOLUME_BRONZE_SOURCE_DOCUMENTS = "bronze_source_documents"
VOLUME_BRONZE_RAW_DOCS = VOLUME_BRONZE_SOURCE_DOCUMENTS
VOLUME_SILVER_PARSED_IMAGES = "silver_parsed_images"
VOLUME_GOLD_ARTIFACTS = "gold_artifacts"


def _use_repo_mirror_if_needed():
    """Point the notebooks at a volume copy of the repo files when the workspace copy is unreadable.

    A shared cluster can run as a group identity. That identity sees the repo folder
    in /Workspace but no files in it. This function runs only on a Databricks runtime.
    It finds the repo folder from the running notebook path. It returns None when the
    workspace copy has the files, or when the volume copy is missing. Otherwise it
    sets DATABRICKS_PROJECT_ROOT to the volume folder and returns that path.
    The runner notebook `00_run_pipeline` uploads the copy when `CLUSTER_ID` is set.
    """
    if not os.environ.get("DATABRICKS_RUNTIME_VERSION"):
        return None
    try:
        nb_path = (
            dbutils.notebook.entry_point.getDbutils()  # noqa: F821
            .notebook()
            .getContext()
            .notebookPath()
            .get()
        )
    except Exception:
        return None
    # Notebook path is <repo>/notebooks/<phase>/<notebook>.
    fuse_root = Path("/Workspace") / str(Path(nb_path).parents[2]).lstrip("/")
    if (fuse_root / "assets" / "prompts" / "registry.yml").is_file():
        return None
    mirror = Path(f"/Volumes/{CATALOG}/{SCHEMA}/{VOLUME_GOLD_ARTIFACTS}/_repo_mirror")
    if not (mirror / "assets" / "prompts" / "registry.yml").is_file():
        return None
    os.environ["DATABRICKS_PROJECT_ROOT"] = str(mirror)
    print(f"Workspace folder has no readable repo files. Using the volume copy at {mirror}")
    return mirror


RSRS_REPO_MIRROR = _use_repo_mirror_if_needed()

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
TABLE_SILVER_LINKKG_RESPONSES = "silver_linkkg_responses"
TABLE_SILVER_LINKKG_COMPLETION = "silver_linkkg_completion"
TABLE_SILVER_SPREADSHEET_SHEETS = "silver_spreadsheet_sheets"

TABLE_GOLD_RETRIEVAL = "gold_retrieval_chunks"
TABLE_GOLD_RETRIEVAL_HIER = "gold_retrieval_chunks_hier"
TABLE_GOLD_KG_ENTITIES = "gold_kg_entities"
TABLE_GOLD_KG_RELATIONSHIPS = "gold_kg_relationships"
TABLE_GOLD_KG_ENTITY_MENTIONS = "gold_kg_entity_mentions"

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

PATH_BRONZE_SOURCE_DOCUMENTS = (
    f"/Volumes/{CATALOG}/{SCHEMA}/{VOLUME_BRONZE_SOURCE_DOCUMENTS}"
)
PATH_BRONZE_RAW_DOCS = PATH_BRONZE_SOURCE_DOCUMENTS
PATH_SILVER_PARSED_IMAGES = f"/Volumes/{CATALOG}/{SCHEMA}/{VOLUME_SILVER_PARSED_IMAGES}"
PATH_GOLD_ARTIFACTS = f"/Volumes/{CATALOG}/{SCHEMA}/{VOLUME_GOLD_ARTIFACTS}"

# Databricks AI Search (Vector Search) configuration — agent 03.
# The endpoint was created by hand in the Databricks UI. Notebook 07 creates the
# index on first run. Index names live in the same catalog and schema as the tables.
# These are configuration values, not secrets; the workspace URL is NOT stored here.
VECTOR_SEARCH_ENDPOINT      = "gfdrr_sirs_vector_db"
VECTOR_SEARCH_ENDPOINT_TYPE = "STANDARD"
VECTOR_SEARCH_INDEX         = f"{CATALOG}.{SCHEMA}.qwen3_0_6b_v3"
VECTOR_SEARCH_INDEX_HIER    = f"{CATALOG}.{SCHEMA}.qwen3_0_6b_hier_v2"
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
    "VOLUME_BRONZE_SOURCE_DOCUMENTS",
    "VOLUME_BRONZE_RAW_DOCS",
    "VOLUME_SILVER_PARSED_IMAGES",
    "VOLUME_GOLD_ARTIFACTS",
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
    "TABLE_SILVER_LINKKG_RESPONSES",
    "TABLE_SILVER_LINKKG_COMPLETION",
    "TABLE_SILVER_SPREADSHEET_SHEETS",
    "TABLE_GOLD_RETRIEVAL",
    "TABLE_GOLD_RETRIEVAL_HIER",
    "TABLE_GOLD_KG_ENTITIES",
    "TABLE_GOLD_KG_RELATIONSHIPS",
    "TABLE_GOLD_KG_ENTITY_MENTIONS",
    "PATH_BRONZE_SOURCE_DOCUMENTS",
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