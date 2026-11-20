import { useState } from "react";
import { Button, Card, Form } from "react-bootstrap";
import { reopenComment, replyComment, resolveComment } from "../api";
import type { CommentItem } from "../types";

export function CommentCards({
  comments,
  paragraphId,
  activeThreadId,
  showResolved,
  onChange,
  onActiveThread,
}: {
  comments: CommentItem[];
  paragraphId: string;
  activeThreadId: string | null;
  showResolved: boolean;
  onChange: (comments: CommentItem[]) => void;
  onActiveThread: (id: string | null) => void;
}) {
  const [reply, setReply] = useState("");
  const roots = comments.filter(
    (item) =>
      item.paragraph_id === paragraphId &&
      !item.parent_id &&
      (showResolved || item.status === "open"),
  );
  if (!roots.length) return null;

  async function onReply(root: CommentItem) {
    const body = reply.trim();
    if (!body) return;
    const created = await replyComment(root.id, body);
    onChange([...comments, created]);
    setReply("");
  }

  async function onResolve(root: CommentItem) {
    if (root.status === "open") {
      await resolveComment(root.id);
      onChange(
        comments.map((item) =>
          item.id === root.id ? { ...item, status: "resolved" } : item,
        ),
      );
    } else {
      await reopenComment(root.id);
      onChange(
        comments.map((item) =>
          item.id === root.id ? { ...item, status: "open" } : item,
        ),
      );
    }
  }

  return (
    <div className="comment-rail">
      {roots.map((root) => {
        const replies = comments.filter((item) => item.parent_id === root.id);
        const active = root.thread_id === activeThreadId;
        return (
          <Card
            key={root.id}
            className={`mb-2 comment-card ${active ? "comment-card-active" : ""}`}
            onClick={() => onActiveThread(root.thread_id)}
          >
            <Card.Body className="p-2">
              <div className="d-flex align-items-center gap-2 mb-1">
                <span className="comment-initial">{root.initial}</span>
                <strong>{root.username}</strong>
              </div>
              <p className="mb-1 small">{root.body}</p>
              {replies.map((item) => (
                <div key={item.id} className="small ps-2 border-start mb-1">
                  <strong>{item.username}</strong> {item.body}
                </div>
              ))}
              {active && root.status === "open" ? (
                <Form.Control
                  size="sm"
                  className="mb-1"
                  value={reply}
                  onChange={(event) => setReply(event.target.value)}
                  placeholder="Reply"
                />
              ) : null}
              <div className="d-flex gap-1">
                {active && root.status === "open" ? (
                  <Button size="sm" variant="outline-primary" onClick={() => void onReply(root)}>
                    Reply
                  </Button>
                ) : null}
                <Button
                  size="sm"
                  variant="outline-secondary"
                  onClick={() => void onResolve(root)}
                >
                  {root.status === "open" ? "Resolve" : "Re-open"}
                </Button>
              </div>
            </Card.Body>
          </Card>
        );
      })}
    </div>
  );
}
