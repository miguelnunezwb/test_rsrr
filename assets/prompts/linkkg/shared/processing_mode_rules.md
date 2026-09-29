# Processing-Mode Rules

The user payload supplies `processing_mode` for the target category. Honor it:

- **identity**: Detect named instances. Do not merge identities in Stage A. Canonical identity assignment happens in Stage B using document-scoped memory.
- **controlled**: Mentions must map to labels from the supplied ontology schema only. Prefer exact or clearly equivalent schema labels; leave unresolved when ambiguous.
- **hybrid**: Named document instances are allowed; reusable schema labels may also appear. Distinguish instance mentions from controlled-concept mentions in `mention_kind` / description. Do not invent schema labels absent from the supplied ontology.

Categories marked property or excluded in the ontology are out of scope for these prompts. Do not emit them as canonical entities.
