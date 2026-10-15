import { useMemo, useState, useEffect, useLayoutEffect } from "react";
import { Button, Container, Form, Navbar, Spinner } from "react-bootstrap";
import {
  deleteResearchNotes,
  fetchReport,
  fetchVersion,
  saveVersion,
} from "./api";
import { AiSidePanel } from "./components/AiSidePanel";
import { CitationPopover } from "./components/CitationPopover";
import { ConfirmDialog } from "./components/ConfirmDialog";
import { ParagraphCard } from "./components/ParagraphCard";
import { CitationUiProvider } from "./state/CitationUi";
import { EditorRegistryProvider, useEditorRegistry } from "./state/EditorRegistry";
import { YjsRoomProvider } from "./yjs/YjsContext";
import type {
  ChatTarget,
  ReportResponse,
  ReportVersionSummary,
  ResearchNote,
  TablePayload,
} from "./types";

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

function ReportView({
  data,
  onResearchSaved,
  onResearchUsed,
  onResearchCleared,
}: {
  data: ReportResponse;
  onResearchSaved: (paragraphId: string, note: ResearchNote) => void;
  onResearchUsed: (paragraphId: string, noteId: string) => void;
  onResearchCleared: (paragraphId?: string) => void;
}) {
  const [sectionId, setSectionId] = useState(data.sections[0]?.section_id || "");
  const [chatTarget, setChatTarget] = useState<ChatTarget | null>(null);
  const [confirmRevertAll, setConfirmRevertAll] = useState(false);
  const [deleteResearchAll, setDeleteResearchAll] = useState(false);
  const [versions, setVersions] = useState<ReportVersionSummary[]>(
    data.versions || [],
  );
  const initialVersionId =
    (data.versions || []).find((version) => version.source === "run")?.id ||
    (data.versions || [])[0]?.id ||
    "";
  const [selectedVersionId, setSelectedVersionId] = useState(initialVersionId);
  const [baseline, setBaseline] = useState<VersionMaps>(() => mapsFromReport(data));
  const [loadedMaps, setLoadedMaps] = useState<VersionMaps>(() =>
    mapsFromReport(data),
  );
  const [roomGen, setRoomGen] = useState(0);
  const [confirmSave, setConfirmSave] = useState(false);
  const [pendingSwitchId, setPendingSwitchId] = useState<string | null>(null);
  const [versionError, setVersionError] = useState<string | null>(null);
  const registry = useEditorRegistry();
  const country = data.report.country_code;
  const section =
    data.sections.find((s) => s.section_id === sectionId) || data.sections[0];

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
    if (!initialVersionId) return;
    let cancelled = false;
    fetchVersion(country, initialVersionId)
      .then((detail) => {
        if (cancelled) return;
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
  }, [country, initialVersionId]);

  useLayoutEffect(() => {
    if (roomGen === 0) return;
    window.scrollTo(0, 0);
    const select = document.getElementById("versionSelect");
    select?.focus({ preventScroll: true });
    const keepTop = () => window.scrollTo(0, 0);
    const frame = window.requestAnimationFrame(keepTop);
    const timers = [50, 250, 800].map((ms) => window.setTimeout(keepTop, ms));
    return () => {
      window.cancelAnimationFrame(frame);
      for (const timer of timers) window.clearTimeout(timer);
    };
  }, [roomGen]);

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
    const version = await saveVersion(country, paragraphs, tables);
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
    <YjsRoomProvider documentName={`report:${country}:live:${roomGen}`}>
      <Navbar bg="primary" data-bs-theme="dark" className="mb-3">
        <Container className="d-flex flex-wrap align-items-center gap-3">
          <Navbar.Brand className="mb-0">{data.report.title}</Navbar.Brand>
          <div className="text-white flex-grow-1">{section?.title}</div>
          <div className="d-flex gap-2">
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
        </Container>
      </Navbar>
      <Container className="report-column">
        <Form.Group className="mb-2" controlId="versionSelect">
          <Form.Label>Select a Version</Form.Label>
          <Form.Select
            value={selectedVersionId}
            onChange={(event) => onVersionChange(event.target.value)}
          >
            {versions.map((version) => (
              <option key={version.id} value={version.id}>
                {version.name}
              </option>
            ))}
          </Form.Select>
        </Form.Group>
        {versionError ? <p className="text-danger">{versionError}</p> : null}
        <Form.Group className="mb-2" controlId="sectionSelect">
          <Form.Label>Select a Section</Form.Label>
          <Form.Select
            value={sectionId}
            onChange={(event) => setSectionId(event.target.value)}
          >
            {data.sections.map((s) => (
              <option key={s.section_id} value={s.section_id}>
                {s.section_id} {s.title}
              </option>
            ))}
          </Form.Select>
        </Form.Group>
        <p className="text-muted mb-4">
          Click on the paragraph text below to edit it directly.
        </p>
        <div className="row">
          <div className="col-12">
            {data.sections.map((sec) => (
              <div key={sec.section_id} hidden={sec.section_id !== sectionId}>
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
                            loadedMaps.paragraphs[p.paragraph_id] ??
                            p.original_markdown,
                        }}
                        tables={(tablesByParagraph.get(p.paragraph_id) || []).map(
                          (table) => ({
                            ...table,
                            markdown:
                              loadedMaps.tables[table.table_id] ?? table.markdown,
                          }),
                        )}
                        aiConfigured={data.aiConfigured}
                        webSearchConfigured={data.webSearchConfigured}
                        onChat={setChatTarget}
                        onResearchCleared={() =>
                          onResearchCleared(p.paragraph_id)
                        }
                      />
                    ))}
                  </section>
                ))}
              </div>
            ))}
          </div>
        </div>
      </Container>
      <AiSidePanel
        show={Boolean(chatTarget)}
        target={chatTarget}
        onHide={() => setChatTarget(null)}
        onResearchSaved={onResearchSaved}
        onResearchUsed={onResearchUsed}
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
    </YjsRoomProvider>
  );
}

export function App() {
  const [data, setData] = useState<ReportResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    fetchReport("NE")
      .then(setData)
      .catch((err) => setError(String(err.message || err)));
  }, []);

  if (error) {
    return (
      <Container className="py-5">
        <h1>Report editor</h1>
        <p className="text-danger">{error}</p>
      </Container>
    );
  }
  if (!data) {
    return (
      <Container className="py-5">
        <Spinner animation="border" />
      </Container>
    );
  }

  return (
    <div className="report-page">
      <EditorRegistryProvider>
        <CitationUiProvider citations={data.citations}>
          <ReportView
            data={data}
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
        </CitationUiProvider>
      </EditorRegistryProvider>
    </div>
  );
}
