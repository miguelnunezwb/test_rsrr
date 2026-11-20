import { useEffect, useLayoutEffect, useMemo, useState, type ReactNode } from "react";
import { Button, Container, Dropdown, Form, Navbar, Spinner } from "react-bootstrap";
import {
  deleteResearchNotes,
  downloadMarkdown,
  fetchComments,
  fetchReport,
  fetchVersion,
  saveDraft,
  saveVersion,
} from "./api";
import { AiSidePanel } from "./components/AiSidePanel";
import { CitationPopover } from "./components/CitationPopover";
import { ConfirmDialog } from "./components/ConfirmDialog";
import { ParagraphCard } from "./components/ParagraphCard";
import { SourcesPage } from "./components/SourcesPage";
import { SpecSidePanel } from "./components/SpecSidePanel";
import { CitationUiProvider } from "./state/CitationUi";
import { EditorRegistryProvider, useEditorRegistry } from "./state/EditorRegistry";
import type {
  ChatTarget,
  CommentItem,
  ReportResponse,
  ReportVersionSummary,
  ResearchNote,
  SpecTarget,
  TablePayload,
} from "./types";

const COUNTRIES = [
  { code: "BJ", name: "Benin" },
  { code: "GN", name: "Guinea" },
  { code: "ML", name: "Mali" },
  { code: "NE", name: "Niger" },
];

type VersionMaps = {
  paragraphs: Record<string, string>;
  tables: Record<string, string>;
};

function patchResearchNote(
  data: ReportResponse,
  paragraphId: string,
  note: ResearchNote,
): ReportResponse {
  return {
    ...data,
    sections: data.sections.map((sec) => ({
      ...sec,
      sub_sections: sec.sub_sections.map((sub) => ({
        ...sub,
        paragraphs: sub.paragraphs.map((p) => {
          if (p.paragraph_id !== paragraphId) return p;
          const rest = (p.research_notes || []).filter((n) => n.id !== note.id);
          return { ...p, research_notes: [note, ...rest] };
        }),
      })),
    })),
  };
}

function clearResearchNotes(
  data: ReportResponse,
  paragraphId?: string,
): ReportResponse {
  return {
    ...data,
    sections: data.sections.map((sec) => ({
      ...sec,
      sub_sections: sec.sub_sections.map((sub) => ({
        ...sub,
        paragraphs: sub.paragraphs.map((p) => {
          if (paragraphId && p.paragraph_id !== paragraphId) return p;
          return { ...p, research_notes: [] };
        }),
      })),
    })),
  };
}

function hasAnyResearch(data: ReportResponse): boolean {
  return data.sections.some((sec) =>
    sec.sub_sections.some((sub) =>
      sub.paragraphs.some((p) => (p.research_notes || []).length > 0),
    ),
  );
}

function markResearchUsed(
  data: ReportResponse,
  paragraphId: string,
  noteId: string,
): ReportResponse {
  return {
    ...data,
    sections: data.sections.map((sec) => ({
      ...sec,
      sub_sections: sec.sub_sections.map((sub) => ({
        ...sub,
        paragraphs: sub.paragraphs.map((p) => {
          if (p.paragraph_id !== paragraphId) return p;
          return {
            ...p,
            research_notes: (p.research_notes || []).map((n) =>
              n.id === noteId ? { ...n, used_in_paragraph: true } : n,
            ),
          };
        }),
      })),
    })),
  };
}

function mapsFromReport(data: ReportResponse): VersionMaps {
  const paragraphs: Record<string, string> = {};
  const tables: Record<string, string> = {};
  for (const sec of data.sections) {
    for (const sub of sec.sub_sections) {
      for (const para of sub.paragraphs) {
        paragraphs[para.paragraph_id] = para.original_markdown;
      }
      for (const table of sub.tables) {
        tables[table.table_id] = table.markdown;
      }
    }
  }
  return { paragraphs, tables };
}

function versionLabel(version: ReportVersionSummary): string {
  const who = version.owner_email || (version.source === "run" ? "pipeline" : "");
  const user = version.owner_user_id || "";
  const time = new Date(version.created_at).toISOString().replace("T", " ").slice(0, 19);
  return [version.name, who, user, `${time}Z`].filter(Boolean).join(" · ");
}

function countryName(code: string): string {
  return COUNTRIES.find((item) => item.code === code)?.name || code;
}

function scrollPageToTop(): void {
  const active = document.activeElement;
  if (active instanceof HTMLElement) {
    active.blur();
  }
  const top = document.scrollingElement || document.documentElement;
  top.scrollTop = 0;
  document.documentElement.scrollTop = 0;
  document.body.scrollTop = 0;
  window.scrollTo(0, 0);
}

function PageNav({
  pages,
  index,
  onIndex,
}: {
  pages: Array<{ key: string; label: string }>;
  index: number;
  onIndex: (next: number) => void;
}) {
  return (
    <div className="page-nav d-flex align-items-center gap-2 mb-3">
      <Dropdown>
        <Dropdown.Toggle
          variant="primary"
          size="sm"
          id="select-section"
        >
          Select Section
        </Dropdown.Toggle>
        <Dropdown.Menu>
          {pages.map((page, pageIndex) => (
            <Dropdown.Item
              key={page.key}
              active={pageIndex === index}
              onClick={() => onIndex(pageIndex)}
            >
              {page.label}
            </Dropdown.Item>
          ))}
        </Dropdown.Menu>
      </Dropdown>
      <Button
        variant="primary"
        size="sm"
        aria-label="Previous page"
        disabled={index <= 0}
        onClick={() => onIndex(index - 1)}
      >
        ←
      </Button>
      <Button
        variant="primary"
        size="sm"
        aria-label="Next page"
        disabled={index >= pages.length - 1}
        onClick={() => onIndex(index + 1)}
      >
        →
      </Button>
    </div>
  );
}

function EditorBar({
  title,
  country,
  onCountry,
  children,
}: {
  title: string;
  country: string;
  onCountry: (code: string) => void;
  children?: ReactNode;
}) {
  return (
    <Navbar bg="primary" data-bs-theme="dark" className="mb-3">
      <Container className="d-flex flex-wrap align-items-center gap-3">
        <Navbar.Brand className="mb-0">{title}</Navbar.Brand>
        <Form.Select
          className="country-select"
          size="sm"
          value={country}
          aria-label="Country"
          onChange={(event) => onCountry(event.target.value)}
        >
          {COUNTRIES.map((item) => (
            <option key={item.code} value={item.code}>
              {item.name}
            </option>
          ))}
        </Form.Select>
        <div className="flex-grow-1" />
        {children}
      </Container>
    </Navbar>
  );
}

function ReportView({
  data,
  country,
  onCountry,
  onResearchSaved,
  onResearchUsed,
  onResearchCleared,
}: {
  data: ReportResponse;
  country: string;
  onCountry: (code: string) => void;
  onResearchSaved: (paragraphId: string, note: ResearchNote) => void;
  onResearchUsed: (paragraphId: string, noteId: string) => void;
  onResearchCleared: (paragraphId?: string) => void;
}) {
  const pages = useMemo(
    () => [
      { key: "sources", label: "Sources" },
      ...data.sections.map((section) => ({
        key: section.section_id,
        label: `${section.section_id} ${section.title}`,
      })),
    ],
    [data.sections],
  );
  const [pageIndex, setPageIndex] = useState(0);
  const currentPage = pages[pageIndex] || pages[0];
  const pageIsSources = currentPage?.key === "sources";
  const sectionId = pageIsSources
    ? data.sections[0]?.section_id || ""
    : currentPage?.key || "";
  const [chatTarget, setChatTarget] = useState<ChatTarget | null>(null);
  const [specTarget, setSpecTarget] = useState<SpecTarget | null>(null);
  const [confirmRevertAll, setConfirmRevertAll] = useState(false);
  const [deleteResearchAll, setDeleteResearchAll] = useState(false);
  const [versions, setVersions] = useState<ReportVersionSummary[]>(
    data.versions || [],
  );
  const initialVersionId =
    data.draft?.loaded_version_id ||
    (data.versions || []).find((version) => version.source === "run")?.id ||
    (data.versions || [])[0]?.id ||
    "";
  const [selectedVersionId, setSelectedVersionId] = useState(initialVersionId);
  const [baseline, setBaseline] = useState<VersionMaps>(() =>
    data.draft?.paragraphs
      ? { paragraphs: data.draft.paragraphs, tables: data.draft.tables }
      : mapsFromReport(data),
  );
  const [loadedMaps, setLoadedMaps] = useState<VersionMaps>(() =>
    data.draft?.paragraphs
      ? { paragraphs: data.draft.paragraphs, tables: data.draft.tables }
      : mapsFromReport(data),
  );
  const [roomGen, setRoomGen] = useState(0);
  const [confirmSave, setConfirmSave] = useState(false);
  const [pendingSwitchId, setPendingSwitchId] = useState<string | null>(null);
  const [versionError, setVersionError] = useState<string | null>(null);
  const [comments, setComments] = useState<CommentItem[]>([]);
  const [activeThreadId, setActiveThreadId] = useState<string | null>(null);
  const [showResolved, setShowResolved] = useState(false);
  const registry = useEditorRegistry();
  const section =
    data.sections.find((s) => s.section_id === sectionId) || data.sections[0];
  const pageTitle = pageIsSources
    ? "Sources"
    : section
      ? `${section.section_id} ${section.title}`
      : "";

  const tablesByParagraph = useMemo(() => {
    const map = new Map<string, TablePayload[]>();
    for (const sec of data.sections) {
      for (const sub of sec.sub_sections) {
        for (const para of sub.paragraphs) {
          map.set(
            para.paragraph_id,
            sub.tables.filter(
              (t) => t.position === `after_paragraph:${para.paragraph_id}`,
            ),
          );
        }
      }
    }
    return map;
  }, [data.sections]);

  useEffect(() => {
    if (!selectedVersionId) return;
    void fetchComments(country, selectedVersionId)
      .then(setComments)
      .catch(() => setComments([]));
  }, [country, selectedVersionId, roomGen]);

  useEffect(() => {
    if (!initialVersionId) return;
    let cancelled = false;
    fetchVersion(country, initialVersionId)
      .then((detail) => {
        if (cancelled) return;
        if (data.draft?.paragraphs) return;
        const maps = {
          paragraphs: detail.paragraphs,
          tables: detail.tables,
        };
        setBaseline(maps);
        setLoadedMaps(maps);
      })
      .catch(() => undefined);
    return () => {
      cancelled = true;
    };
  }, [country, data.draft, initialVersionId]);

  useEffect(() => {
    const timer = window.setInterval(() => {
      void saveDraft(
        country,
        registry.getAll(),
        registry.getAllTables(),
        selectedVersionId,
      ).catch(() => undefined);
    }, 2000);
    return () => window.clearInterval(timer);
  }, [country, selectedVersionId, registry]);

  useLayoutEffect(() => {
    scrollPageToTop();
    const frame = window.requestAnimationFrame(() => scrollPageToTop());
    const timer = window.setTimeout(() => scrollPageToTop(), 0);
    return () => {
      window.cancelAnimationFrame(frame);
      window.clearTimeout(timer);
    };
  }, [pageIndex, roomGen]);

  function isDirty(): boolean {
    for (const sec of data.sections) {
      for (const sub of sec.sub_sections) {
        for (const para of sub.paragraphs) {
          const live = registry.get(para.paragraph_id);
          const base = baseline.paragraphs[para.paragraph_id] ?? "";
          if (live !== base) return true;
        }
        for (const table of sub.tables) {
          const live = registry.getTable(table.table_id);
          const base = baseline.tables[table.table_id] ?? "";
          if (live !== base) return true;
        }
      }
    }
    return false;
  }

  async function persistCurrent(): Promise<ReportVersionSummary> {
    const paragraphs = registry.getAll();
    const tables = registry.getAllTables();
    const version = await saveVersion(
      country,
      paragraphs,
      tables,
      selectedVersionId,
    );
    setVersions((cur) => [version, ...cur.filter((item) => item.id !== version.id)]);
    return version;
  }

  async function loadVersion(id: string) {
    const detail = await fetchVersion(country, id);
    const maps = { paragraphs: detail.paragraphs, tables: detail.tables };
    setSelectedVersionId(id);
    setBaseline(maps);
    setLoadedMaps(maps);
    setRoomGen((n) => n + 1);
    setVersionError(null);
    await saveDraft(country, maps.paragraphs, maps.tables, id);
  }

  async function onSaveVersionYes() {
    setConfirmSave(false);
    try {
      const paragraphs = registry.getAll();
      const tables = registry.getAllTables();
      const version = await persistCurrent();
      setSelectedVersionId(version.id);
      setBaseline({ paragraphs, tables });
      setLoadedMaps({ paragraphs, tables });
      setVersionError(null);
    } catch (err) {
      setVersionError(err instanceof Error ? err.message : String(err));
    }
  }

  function onVersionChange(nextId: string) {
    if (!nextId || nextId === selectedVersionId) return;
    if (isDirty()) {
      setPendingSwitchId(nextId);
      return;
    }
    void loadVersion(nextId).catch((err) => {
      setVersionError(err instanceof Error ? err.message : String(err));
    });
  }

  async function onSwitchYes() {
    const nextId = pendingSwitchId;
    setPendingSwitchId(null);
    if (!nextId) return;
    try {
      await persistCurrent();
      await loadVersion(nextId);
    } catch (err) {
      setVersionError(err instanceof Error ? err.message : String(err));
    }
  }

  function onSwitchNo() {
    const nextId = pendingSwitchId;
    setPendingSwitchId(null);
    if (!nextId) return;
    void loadVersion(nextId).catch((err) => {
      setVersionError(err instanceof Error ? err.message : String(err));
    });
  }

  async function revertAll() {
    for (const sec of data.sections) {
      for (const sub of sec.sub_sections) {
        for (const para of sub.paragraphs) {
          registry.applyMarkdown(
            para.paragraph_id,
            loadedMaps.paragraphs[para.paragraph_id] ?? para.original_markdown,
          );
        }
        for (const table of sub.tables) {
          registry.applyTableMarkdown(
            table.table_id,
            loadedMaps.tables[table.table_id] ?? table.markdown,
          );
        }
      }
    }
    if (deleteResearchAll) {
      await deleteResearchNotes();
      onResearchCleared();
    }
    setConfirmRevertAll(false);
    setDeleteResearchAll(false);
  }

  return (
    <CitationUiProvider citations={data.citations} sectionId={sectionId}>
      <EditorBar
        title={data.report.title}
        country={country}
        onCountry={onCountry}
      >
        <div className="d-flex gap-2">
          <Button
            variant="outline-light"
            size="sm"
            onClick={() =>
              void downloadMarkdown(
                country,
                registry.getAll(),
                registry.getAllTables(),
              ).catch((err) =>
                setVersionError(err instanceof Error ? err.message : String(err)),
              )
            }
          >
            Download Markdown
          </Button>
          <Button
            variant="outline-light"
            size="sm"
            onClick={() => setConfirmSave(true)}
          >
            Save Version
          </Button>
          <Button
            variant="outline-light"
            size="sm"
            onClick={() => setConfirmRevertAll(true)}
          >
            Revert
          </Button>
        </div>
      </EditorBar>
      <Container className="report-column">
        <PageNav
          pages={pages}
          index={pageIndex}
          onIndex={(next) => {
            scrollPageToTop();
            setPageIndex(next);
          }}
        />
        <h2 className="page-heading">{pageTitle}</h2>
        <Form.Group className="mb-2" controlId="versionSelect">
          <Form.Label>Select a Version</Form.Label>
          <Form.Select
            value={selectedVersionId}
            onChange={(event) => onVersionChange(event.target.value)}
          >
            {versions.map((version) => (
              <option key={version.id} value={version.id}>
                {versionLabel(version)}
              </option>
            ))}
          </Form.Select>
        </Form.Group>
        {versionError ? <p className="text-danger">{versionError}</p> : null}
        <Form.Check
          className="mb-3"
          type="checkbox"
          id="showResolved"
          label="Show resolved comments"
          checked={showResolved}
          onChange={(event) => setShowResolved(event.target.checked)}
        />
        {pageIsSources ? (
          <SourcesPage
            sources={data.sources || { steps: [] }}
            country={country}
            versionId={selectedVersionId}
            comments={comments}
            showResolved={showResolved}
            onComments={setComments}
            onActiveThread={setActiveThreadId}
            activeThreadId={activeThreadId}
          />
        ) : (
          <>
            <p className="text-muted mb-4">
              Click on the paragraph text below to edit it directly. Select text
              to add a comment.
            </p>
            <div className="row">
              <div className="col-12">
                {data.sections
                  .filter((sec) => sec.section_id === sectionId)
                  .map((sec) => (
                  <div key={sec.section_id}>
                    {sec.sub_sections.map((sub) => (
                      <section key={sub.sub_section_id} className="mb-4">
                        <h4>{sub.heading}</h4>
                        <p className="text-muted">{sub.question}</p>
                        {sub.paragraphs.map((p) => (
                          <ParagraphCard
                            key={`${roomGen}:${p.paragraph_id}`}
                            paragraph={{
                              ...p,
                              original_markdown:
                                registry.get(p.paragraph_id) ||
                                loadedMaps.paragraphs[p.paragraph_id] ||
                                p.original_markdown,
                            }}
                            tables={(tablesByParagraph.get(p.paragraph_id) || []).map(
                              (table) => ({
                                ...table,
                                markdown:
                                  registry.getTable(table.table_id) ||
                                  loadedMaps.tables[table.table_id] ||
                                  table.markdown,
                              }),
                            )}
                            aiConfigured={data.aiConfigured}
                            onChat={setChatTarget}
                            onSpec={setSpecTarget}
                            onResearchCleared={() =>
                              onResearchCleared(p.paragraph_id)
                            }
                            country={country}
                            versionId={selectedVersionId}
                            comments={comments}
                            activeThreadId={activeThreadId}
                            showResolved={showResolved}
                            onComments={setComments}
                            onActiveThread={setActiveThreadId}
                          />
                        ))}
                      </section>
                    ))}
                  </div>
                ))}
              </div>
            </div>
          </>
        )}
      </Container>
      <AiSidePanel
        show={Boolean(chatTarget)}
        target={chatTarget}
        onHide={() => setChatTarget(null)}
        onResearchSaved={onResearchSaved}
        onResearchUsed={onResearchUsed}
      />
      <SpecSidePanel
        show={Boolean(specTarget)}
        country={country}
        target={specTarget}
        onHide={() => setSpecTarget(null)}
      />
      <CitationPopover />
      <ConfirmDialog
        show={confirmRevertAll}
        message="Are you sure you want to revert all changes?"
        onYes={revertAll}
        onNo={() => {
          setConfirmRevertAll(false);
          setDeleteResearchAll(false);
        }}
        optionLabel={
          hasAnyResearch(data) ? "Also delete saved web research" : undefined
        }
        optionChecked={deleteResearchAll}
        onOptionChange={setDeleteResearchAll}
      />
      <ConfirmDialog
        show={confirmSave}
        message="Would you like to save a new version?"
        onYes={() => void onSaveVersionYes()}
        onNo={() => setConfirmSave(false)}
      />
      <ConfirmDialog
        show={Boolean(pendingSwitchId)}
        message="Would you like to save your changes? Otherwise changes will be lost."
        onYes={() => void onSwitchYes()}
        onNo={onSwitchNo}
        onCancel={() => setPendingSwitchId(null)}
      />
    </CitationUiProvider>
  );
}

export function App() {
  const [country, setCountry] = useState("GN");
  const [data, setData] = useState<ReportResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [missing, setMissing] = useState(false);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);
    setData(null);
    setMissing(false);
    fetchReport(country)
      .then((report) => {
        if (cancelled) return;
        setData(report);
        setMissing(false);
      })
      .catch((err) => {
        if (cancelled) return;
        const message = String(err.message || err);
        if (message.includes("not imported")) {
          setData(null);
          setMissing(true);
          setError(null);
          return;
        }
        setData(null);
        setMissing(false);
        setError(message);
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [country]);

  const title = data?.report.title || `${countryName(country)} School Infrastructure Report`;

  if (error) {
    return (
      <div className="report-page">
        <EditorBar title={title} country={country} onCountry={setCountry} />
        <Container className="py-5">
          <p className="text-danger">{error}</p>
        </Container>
      </div>
    );
  }

  if (loading && !data) {
    return (
      <div className="report-page">
        <EditorBar title={title} country={country} onCountry={setCountry} />
        <Container className="py-5">
          <Spinner animation="border" />
        </Container>
      </div>
    );
  }

  if (missing || !data) {
    return (
      <div className="report-page">
        <EditorBar title={title} country={country} onCountry={setCountry} />
        <Container className="report-column">
          <h2 className="page-heading">Sources</h2>
          <p>
            This country does not have report text yet. Run notebook 09, then
            notebook 09b.
          </p>
        </Container>
      </div>
    );
  }

  return (
    <div className="report-page">
      <EditorRegistryProvider key={country}>
        <ReportView
          data={data}
          country={country}
          onCountry={setCountry}
          onResearchSaved={(paragraphId, note) =>
            setData((cur) => (cur ? patchResearchNote(cur, paragraphId, note) : cur))
          }
          onResearchUsed={(paragraphId, noteId) =>
            setData((cur) => (cur ? markResearchUsed(cur, paragraphId, noteId) : cur))
          }
          onResearchCleared={(paragraphId) =>
            setData((cur) => (cur ? clearResearchNotes(cur, paragraphId) : cur))
          }
        />
      </EditorRegistryProvider>
    </div>
  );
}
