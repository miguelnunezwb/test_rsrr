export type Citation = {
  citation_id: string;
  section_id: string;
  fact_id?: string | null;
  document_title?: string | null;
  source_location?: string | null;
  original_excerpt?: string | null;
};

export type CoverageQuestion = {
  paragraph_question: string;
  coverage_score: number | null;
  coverage_label: string | null;
  coverage_explanation: string | null;
  supported_information: string[];
  missing_information: string[];
  suggested_additional_information: string[];
  usable_fact_ids: string[];
};

export type ResearchNote = {
  id: string;
  paragraph_id: string;
  message_id: string | null;
  finding: string;
  notes: string;
  sources: Array<{ title: string; url: string }>;
  used_in_paragraph: boolean;
  created_at: string;
};

export type ParagraphPayload = {
  paragraph_id: string;
  purpose: string;
  original_markdown: string;
  coverage_generated_at: string | null;
  coverage_summary: {
    paragraph_coverage_score: number | null;
    paragraph_coverage_label: string | null;
    paragraph_coverage_explanation: string | null;
  } | null;
  coverage_questions: CoverageQuestion[];
  coverage_sources: Citation[];
  research_notes: ResearchNote[];
};

export type TablePayload = {
  table_id: string;
  position: string;
  title: string;
  markdown: string;
};

export type SubSectionPayload = {
  sub_section_id: string;
  heading: string;
  question: string;
  paragraphs: ParagraphPayload[];
  tables: TablePayload[];
};

export type SectionPayload = {
  section_id: string;
  title: string;
  spec_stem: string;
  sub_sections: SubSectionPayload[];
};

export type ReportVersionSummary = {
  id: string;
  name: string;
  source: "run" | "user";
  created_at: string;
};

export type ReportVersionDetail = ReportVersionSummary & {
  report_id: string;
  paragraphs: Record<string, string>;
  tables: Record<string, string>;
};

export type ReportResponse = {
  report: {
    id: string;
    country_code: string;
    title: string;
    spec_version: string;
  };
  aiConfigured: boolean;
  webSearchConfigured: boolean;
  citations: Citation[];
  sections: SectionPayload[];
  versions: ReportVersionSummary[];
};

export type ChatKind = "ai_edit" | "web_research";

export type IncorporateHow = "append" | "fold" | "rewrite" | "other";

export type ChatTarget =
  | {
      type: "paragraph";
      kind: ChatKind;
      paragraph: ParagraphPayload;
      researchNote?: ResearchNote;
    }
  | { type: "table"; kind: "ai_edit"; table: TablePayload };
