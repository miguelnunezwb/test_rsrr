"""Platform helpers for repo root, asset paths, and Databricks login.

Re-exports path helpers from rsrs.platform.runtime.
Re-exports profile resolution from rsrs.platform.auth.
"""

from rsrs.platform.auth import (
    ResolvedDatabricksProfile,
    resolve_databricks_profile,
)
from rsrs.platform.knowledge_graph import (
    ALLOWED_MODES,
    KnowledgeGraphPolicy,
    assert_retrieval_matches_policy,
    knowledge_graph_policy_path,
    load_knowledge_graph_policy,
    parse_knowledge_graph_policy,
)
from rsrs.platform.retrieval_and_generation import (
    RetrievalAndGeneration,
    load_retrieval_and_generation,
    retrieval_and_generation_path,
)
from rsrs.platform.runtime import (
    assets_dir,
    find_repo_root,
    ontology_dir,
    prompts_dir,
    section_spec_path,
    specifications_dir,
)
from rsrs.platform.source_layout import (
    step_number_from_folder,
    step_number_from_source_path,
)

__all__ = [
    "ALLOWED_MODES",
    "KnowledgeGraphPolicy",
    "RetrievalAndGeneration",
    "ResolvedDatabricksProfile",
    "assert_retrieval_matches_policy",
    "assets_dir",
    "find_repo_root",
    "knowledge_graph_policy_path",
    "load_knowledge_graph_policy",
    "load_retrieval_and_generation",
    "parse_knowledge_graph_policy",
    "retrieval_and_generation_path",
    "ontology_dir",
    "prompts_dir",
    "resolve_databricks_profile",
    "section_spec_path",
    "specifications_dir",
    "step_number_from_folder",
    "step_number_from_source_path",
]
