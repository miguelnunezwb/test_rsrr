import { useEffect, useState } from "react";
import { Button } from "react-bootstrap";
import {
  parseTableMarkdown,
  serializeTableMarkdown,
  type TableGrid,
} from "@shared/tableMarkdown";
import { useEditorRegistry } from "../state/EditorRegistry";
import type { TablePayload } from "../types";
import { CellInner } from "./CellInner";
import { ConfirmDialog } from "./ConfirmDialog";
import { EditableCell } from "./EditableCell";

export function TableBlock({
  table,
  aiConfigured,
  onAiEdit,
  onSpec,
}: {
  table: TablePayload;
  aiConfigured: boolean;
  onAiEdit: () => void;
  onSpec: () => void;
}) {
  const registry = useEditorRegistry();
  const [grid, setGrid] = useState<TableGrid>(() =>
    parseTableMarkdown(table.markdown),
  );
  const [revision, setRevision] = useState(0);
  const [confirm, setConfirm] = useState<
    null | { type: "revert" } | { type: "delete"; row: number }
  >(null);

  useEffect(() => {
    const markdown = serializeTableMarkdown(grid);
    registry.setTableMarkdown(table.table_id, markdown);
  }, [grid, registry, table.table_id]);

  useEffect(() => {
    registry.setTableMarkdown(table.table_id, table.markdown);
    return registry.registerTableApplier(table.table_id, (markdown) => {
      setGrid(parseTableMarkdown(markdown));
      setRevision((n) => n + 1);
    });
  }, [registry, table.markdown, table.table_id]);

  function updateCell(rowIndex: number, colIndex: number, markdown: string) {
    setGrid((cur) => {
      const rows = cur.rows.map((row, i) =>
        i === rowIndex ? row.map((cell, j) => (j === colIndex ? markdown : cell)) : row,
      );
      return { ...cur, rows };
    });
  }

  function onConfirmYes() {
    if (!confirm) return;
    if (confirm.type === "revert") {
      registry.applyTableMarkdown(table.table_id, table.markdown);
    } else {
      setGrid((cur) => ({
        ...cur,
        rows: cur.rows.filter((_, i) => i !== confirm.row),
      }));
      setRevision((n) => n + 1);
    }
    setConfirm(null);
  }

  return (
    <div className="mb-4 table-block">
      {table.title ? <h5 className="mb-3">{table.title}</h5> : null}
      <div className="table-responsive report-table-wrap">
        <table className="table table-bordered table-striped table-sm report-table">
          <thead>
            <tr>
              {grid.headers.map((header, headerIndex) => (
                <th key={headerIndex} className="table-primary">
                  <CellInner markdown={header} />
                </th>
              ))}
              <th className="table-primary table-row-actions" />
            </tr>
          </thead>
          <tbody>
            {grid.rows.map((row, rowIndex) => (
              <tr key={`${revision}-${rowIndex}`}>
                {row.map((cell, colIndex) => (
                  <td key={`${rowIndex}-${colIndex}`}>
                    <EditableCell
                      markdown={cell}
                      revision={revision}
                      onChange={(markdown) =>
                        updateCell(rowIndex, colIndex, markdown)
                      }
                    />
                  </td>
                ))}
                <td className="table-row-actions align-middle">
                  <Button
                    variant="outline-danger"
                    size="sm"
                    onClick={() => setConfirm({ type: "delete", row: rowIndex })}
                  >
                    Delete
                  </Button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="mt-2">
        <button type="button" className="btn btn-link p-0 spec-link" onClick={onSpec}>
          Go to prompt template
        </button>
      </div>
      <div className="mt-2 d-flex gap-2">
        <Button variant="primary" disabled={!aiConfigured} onClick={onAiEdit}>
          Add AI edits
        </Button>
        <Button
          variant="outline-secondary"
          onClick={() => setConfirm({ type: "revert" })}
        >
          Revert
        </Button>
      </div>
      <ConfirmDialog
        show={Boolean(confirm)}
        message={
          confirm?.type === "delete"
            ? "Are you sure you want to delete this row?"
            : "Are you sure you want to revert changes for this table?"
        }
        onYes={onConfirmYes}
        onNo={() => setConfirm(null)}
      />
    </div>
  );
}
