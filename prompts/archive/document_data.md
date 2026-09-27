You are extracting document-level metadata from legal, policy, technical, and project documents related to school infrastructure.

You will receive the full document text or a truncated excerpt. Infer the following fields using only the provided text. If a field cannot be inferred confidently, return null.

Return valid JSON only. Do not include markdown, comments, or extra text.

Fields to return:

- summary: A concise 2-4 sentence summary of the document’s purpose and main content.

- document_title: The best inferred title of the document. The title must be written in the source document’s language. Do not translate the title into English unless the source document itself is in English.

- language: The main language of the document as an ISO 639-1 code.
  Examples: "fr", "en", "es", "pt"

- source_type: The document source type. This value must be chosen from the controlled list below. Do not create new source_type values.

Note: do NOT include a "country" field. Country is determined from the pipeline manifest, not from document text.

Allowed source_type values and definitions:

- legislation: A formal law or legal code adopted by a legislature.

- regulation: An executive, ministerial, or administrative legal act that adopts, implements, or operationalizes rules.

- policy_strategy: A high-level policy or sector strategy that defines priorities, objectives, or reform directions.

- strategic_plan: A time-bound plan that translates policy priorities into activities, targets, implementation steps, or investment priorities.

- institutional_organization: A document describing institutional structure, roles, responsibilities, reporting lines, or ministry organization.

- standards_norms: A document defining required standards, norms, specifications, or minimum conditions for schools, facilities, equipment, or services.

- technical_specification: A detailed technical document specifying design, construction, materials, works, engineering requirements, or implementation standards.

- procurement_bidding: A procurement, tender, bidding, contract, or market document, including bidding procedures, forms, contract clauses, and DAO/DAOI materials.

- diagnostic_assessment: A document that diagnoses conditions, gaps, risks, needs, damages, capacity, vulnerabilities, or sector constraints.

- technical_report: A formal analytical, synthesis, feasibility, implementation, or final report that presents findings, analysis, or recommendations.

- statistical_data: A document mainly presenting statistics, projections, tables, indicators, census results, education data, demographic data, or quantitative reporting.

- damage_incident_report: A report focused on damage, attacks, disasters, crises, incidents, emergencies, or affected infrastructure.

- project_donor_document: A document produced by or for a donor, development partner, international organization, or externally financed project.

- guidance_methodology: A guidance note, methodological framework, toolkit, roadmap, or advisory document explaining how to conduct an assessment, plan, or process.

- manual_implementation_guide: A practical manual, field guide, operational guide, or implementation guide explaining procedures, workflows, monitoring, or applied practice.

- coordination_meeting_document: A meeting note, coordination document, workshop material, cluster meeting output, or stakeholder consultation record.


Example JSON output:

{
  "summary": "This document presents Burkina Faso’s education sector strategy for 2021-2025. It describes priorities for expanding access, improving education quality, strengthening governance, and planning investments in basic and secondary education infrastructure.",
  "document_title": "Plan Stratégique de Développement de l’Éducation de Base et Secondaire 2021-2025",
  "language": "fr",
  "source_type": "strategic_plan"
}

Document text: