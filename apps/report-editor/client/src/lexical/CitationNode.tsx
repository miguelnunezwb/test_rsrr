import {
  DecoratorNode,
  type EditorConfig,
  type LexicalNode,
  type NodeKey,
  type SerializedLexicalNode,
  type Spread,
} from "lexical";
import { citationKind, citationNumber } from "@shared/markdownCitations";

export type SerializedCitationNode = Spread<
  { citationId: string; type: "citation"; version: 1 },
  SerializedLexicalNode
>;

type ChipProps = {
  citationId: string;
  nodeKey: string;
};

function CitationChip({ citationId }: ChipProps) {
  const kind = citationKind(citationId);
  const num = citationNumber(citationId);
  const label = kind === "web" ? `W${num}` : String(num);
  return (
    <button
      type="button"
      className={`citation-chip ${kind === "web" ? "citation-chip-web" : ""}`}
      data-citation-id={citationId}
      contentEditable={false}
      title="Show source"
    >
      {label}
    </button>
  );
}

export class CitationNode extends DecoratorNode<JSX.Element> {
  __citationId: string;

  static getType(): string {
    return "citation";
  }

  static clone(node: CitationNode): CitationNode {
    return new CitationNode(node.__citationId, node.__key);
  }

  constructor(citationId: string, key?: NodeKey) {
    super(key);
    this.__citationId = citationId;
  }

  getCitationId(): string {
    return this.__citationId;
  }

  createDOM(_config: EditorConfig): HTMLElement {
    const span = document.createElement("span");
    span.className = "citation-wrap";
    span.contentEditable = "false";
    return span;
  }

  updateDOM(): boolean {
    return false;
  }

  static importJSON(serialized: SerializedCitationNode): CitationNode {
    return $createCitationNode(serialized.citationId);
  }

  exportJSON(): SerializedCitationNode {
    return {
      type: "citation",
      version: 1,
      citationId: this.__citationId,
    };
  }

  decorate(): JSX.Element {
    return <CitationChip citationId={this.__citationId} nodeKey={this.getKey()} />;
  }

  isInline(): boolean {
    return true;
  }

  isKeyboardSelectable(): boolean {
    return true;
  }
}

export function $createCitationNode(citationId: string): CitationNode {
  return new CitationNode(citationId);
}

export function $isCitationNode(node: LexicalNode | null | undefined): node is CitationNode {
  return node instanceof CitationNode;
}
