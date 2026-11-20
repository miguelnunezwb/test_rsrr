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

export type SpecEditRequest = {
  id: string;
  report_id: string;
  target_type: "paragraph" | "table";
  target_id: string;
  yaml_text: string;
  comment: string;
  username: string;
  created_at: string;
};

export type SpecTarget = {
  type: "paragraph" | "table";
  id: string;
  specYaml: string;
};

export type ParagraphPayload = {
  paragraph_id: string;
  purpose: string;
  original_markdown: string;
  spec_yaml?: string;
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
  spec_yaml?: string;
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
  owner_user_id: string | null;
  owner_email: string | null;
};

export type ReportVersionDetail = ReportVersionSummary & {
  report_id: string;
  paragraphs: Record<string, string>;
  tables: Record<string, string>;
};

export type SourceDocument = {
  document_id: string;
  document_title: string;
  source_path?: string;
  source_type?: string;
  matched_sections: string[];
};

export type SourceStep = {
  step_number: number;
  step_name: string;
  section_ids?: string[];
  documents: SourceDocument[];
};

export type SourcesPayload = {
  steps: SourceStep[];
};

export type AppUser = {
  userId: string;
  email: string;
  username: string;
};

export type CommentItem = {
  id: string;
  report_id: string;
  version_id: string;
  paragraph_id: string;
  thread_id: string;
  parent_id: string | null;
  body: string;
  quote: string;
  status: "open" | "resolved";
  username: string;
  initial: string;
};

export type ReportResponse = {
  report: {
    id: string;
    country_code: string;
    title: string;
    spec_version: string;
  };
  user?: AppUser;
  aiConfigured: boolean;
  webSearchConfigured: boolean;
  citations: Citation[];
  sections: SectionPayload[];
  versions: ReportVersionSummary[];
  sources?: SourcesPayload;
  draft?: {
    loaded_version_id: string | null;
    paragraphs: Record<string, string>;
    tables: Record<string, string>;
  } | null;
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
