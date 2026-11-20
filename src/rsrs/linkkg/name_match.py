"""Local name matching for Stage B.

This module lets Stage B settle most identity questions with code instead
of a model call. It is written for French source text.

Two ideas matter here:

- **Display text** is what the document printed. It is never changed.
- **Comparison keys** are made only to compare names. They ignore case,
  accents, apostrophe style, and OCR spacing.

An **acronym key** goes further. It drops slashes, dots, hyphens, and
spaces, so ``CAD/DE`` and ``CADDE`` both become ``CADDE``.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from typing import Iterable, Optional, Sequence

from rsrs.linkkg.provenance import deterministic_id

# ---------------------------------------------------------------------------
# Comparison keys
# ---------------------------------------------------------------------------

_APOSTROPHES = str.maketrans(
    {
        "\u2018": "'",
        "\u2019": "'",
        "\u201a": "'",
        "\u201b": "'",
        "\u2032": "'",
        "\u02bc": "'",
        "`": "'",
        "\u00b4": "'",
    }
)
_ARTICLES = ("le", "la", "les", "l", "un", "une", "des", "du", "au", "aux", "ce", "cette", "ces")
_FUNCTION_WORDS = frozenset(
    {"de", "du", "des", "d", "la", "le", "les", "l", "et", "a", "au", "aux", "en", "pour", "sur", "dans", "par"}
)


def _fold_accents(text: str) -> str:
    decomposed = unicodedata.normalize("NFD", text)
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch))


def text_key(text: str) -> str:
    """Return a comparison key for free text.

    Applies NFC, case folding, accent folding, apostrophe unification, and
    OCR space repair (no space around an apostrophe or slash). Collapses
    runs of spaces. Never use this key as display text.
    """
    value = unicodedata.normalize("NFC", text or "").translate(_APOSTROPHES)
    value = _fold_accents(value).casefold()
    value = value.replace("\u00a0", " ")
    value = re.sub(r"\s*'\s*", "'", value)
    value = re.sub(r"\s*/\s*", "/", value)
    value = re.sub(r"[\-\u2010-\u2015]+", " ", value)
    value = re.sub(r"\s+", " ", value).strip(" .,;:")
    return value


def strip_leading_article(text: str) -> str:
    """Remove one leading article from display text, keeping the rest as printed.

    ``"la Cellule d'Appui"`` becomes ``"Cellule d'Appui"``. ``"l'Éducation"``
    becomes ``"Éducation"``. Text without a leading article is unchanged.
    """
    stripped = (text or "").strip()
    m = re.match(r"^(?:l\s*['\u2019\u2018`]\s*|(?:le|la|les|un|une)\s+)", stripped, flags=re.IGNORECASE)
    if m and len(stripped) > m.end():
        return stripped[m.end():].strip()
    return stripped


def name_key(text: str) -> str:
    """Return the comparison key for a full name.

    Same as :func:`text_key`, with one leading article removed, so
    ``"le Ministère de l'Éducation"`` and ``"Ministère de l'Éducation"``
    match.
    """
    return text_key(strip_leading_article(text))


_ACRONYM_SEPARATORS = re.compile(r"[\s/.\-\u2010-\u2015&']+")


def is_acronym_like(text: str) -> bool:
    """Return True when printed text looks like an acronym.

    An acronym is 2 to 12 letters or digits once separators are removed.
    Every letter in the printed text must be upper case. A trailing lower
    case ``s`` (a plural) is allowed. ``CAD/DE``, ``C.A.D.E`` and ``MEN``
    qualify. ``Ministère`` and ``la Direction`` do not.
    """
    raw = unicodedata.normalize("NFC", text or "").strip()
    if not raw:
        return False
    core = _ACRONYM_SEPARATORS.sub("", raw)
    if core.endswith("s") and len(core) > 2 and core[:-1].isupper():
        core = core[:-1]
    if not (2 <= len(core) <= 12):
        return False
    if not any(ch.isalpha() for ch in core):
        return False
    letters = [ch for ch in core if ch.isalpha()]
    return all(ch.isupper() for ch in letters) and len(letters) >= 2


def acronym_key(text: str) -> str:
    """Return the acronym key for printed text, or an empty string.

    Drops slashes, dots, hyphens, apostrophes and spaces, folds accents, and
    upper-cases. Returns ``""`` when the text is not acronym-like.
    ``CAD/DE`` and ``CADDE`` both return ``CADDE``.
    """
    if not is_acronym_like(text):
        return ""
    core = _ACRONYM_SEPARATORS.sub("", unicodedata.normalize("NFC", text))
    core = _fold_accents(core)
    if core.endswith("s") and len(core) > 2 and core[:-1].isupper():
        core = core[:-1]
    return core.upper()


# ---------------------------------------------------------------------------
# Generic phrases and administrative levels
# ---------------------------------------------------------------------------

_GENERIC_HEADS = frozenset(
    {
        "direction", "ministere", "service", "services", "cellule", "bureau",
        "comite", "commission", "agence", "division", "departement", "secretariat",
        "section", "unite", "office", "institut", "centre", "conseil", "inspection",
        "ministre", "directeur", "directrice", "chef", "responsable", "equipe",
        "organe", "structure", "autorite", "gouvernement", "etat", "administration",
        "projet", "programme", "plan", "strategie", "politique", "loi", "decret", "arrete",
    }
)
_GENERIC_MODIFIERS = frozenset(
    {
        "generale", "nationale", "regionale", "centrale", "locale", "technique",
        "competent", "competente", "concerne", "concernee", "precedent", "precedente",
        "meme", "present", "presente", "ci", "dessus", "susmentionne", "susmentionnee",
        "ledit", "ladite", "dudit", "ci-dessus", "adjoint", "adjointe",
    }
)


def is_generic_phrase(text: str) -> bool:
    """Return True when a phrase names a kind of body, not one named body.

    ``la Direction``, ``le Ministère``, and ``la Direction générale`` are
    generic. ``Direction nationale de l'Éducation`` is not, because it has
    words beyond a head noun and its modifiers.
    """
    tokens = [t for t in re.split(r"[^a-z0-9]+", text_key(strip_leading_article(text))) if t]
    content = [t for t in tokens if t not in _FUNCTION_WORDS]
    if not content:
        return True
    has_head = any(t in _GENERIC_HEADS for t in content)
    return has_head and all(t in _GENERIC_HEADS or t in _GENERIC_MODIFIERS for t in content)


_ADMIN_LEVEL_RE = re.compile(
    r"\b(regional(?:e|es|aux)?|provincial(?:e|es|aux)?|departemental(?:e|es|aux)?|"
    r"communal(?:e|es|aux)?|prefectoral(?:e|es|aux)?|sous-prefectoral(?:e)?|"
    r"district|cercle|circonscription|academie|local(?:e|es|aux)?)\b"
)
# Capitalised words that belong to institution names and are not place names.
_NON_PLACE_WORDS = frozenset(
    {
        "education", "enseignement", "sante", "finances", "ministere", "direction",
        "service", "services", "nationale", "national", "regionale", "regional",
        "provinciale", "departementale", "communale", "prefectorale", "locale",
        "base", "basique", "secondaire", "superieur", "superieure", "technique",
        "formation", "professionnelle", "alphabetisation", "langues", "nationales",
        "culture", "jeunesse", "sports", "etat", "republique", "cellule", "appui",
        "decentralisation", "deconcentration", "comite", "commission", "agence",
        "bureau", "division", "departement", "secretariat", "general", "generale",
        "infrastructures", "planification", "statistiques", "preprimaire",
        "primaire", "fondamental", "fondamentale", "scolaire", "scolaires", "ecole",
        "ecoles", "petite", "enfance", "developpement", "recherche", "cooperation",
        "inspection", "academie", "district", "cercle", "circonscription",
        "gouvernement", "administration", "unite", "centre", "institut", "conseil",
        "chef", "directeur", "directrice", "premier", "ministre", "responsable",
    }
)


def has_admin_level(text: str) -> bool:
    """Return True when a name has an administrative level word.

    Looks for French words such as ``régionale``, ``provincial``,
    ``départementale``, ``communal``, ``cercle`` or ``district``.
    """
    return bool(_ADMIN_LEVEL_RE.search(text_key(text)))


def has_place_name(text: str) -> bool:
    """Return True when a name seems to contain a place name.

    This is a heuristic. A capitalised word, other than the first word and
    the usual institution words, is treated as a place name. ``Direction
    régionale de l'Éducation de Kayes`` has one. ``Direction régionale de
    l'Éducation`` does not.
    """
    tokens = re.findall(r"[A-Za-zÀ-ÿ][A-Za-zÀ-ÿ'\u2019\-]*", text or "")
    for tok in tokens[1:]:
        bare = tok.split("'")[-1].split("\u2019")[-1]
        if not bare or not bare[0].isupper():
            continue
        if text_key(bare) in _NON_PLACE_WORDS:
            continue
        return True
    return False


def needs_document_scope(name: str) -> bool:
    """Return True when a name could point to different bodies in each document.

    True when the name has an administrative level word but no place name.
    ``la Direction régionale de l'Éducation`` names a different body in each
    region, so its id is scoped to one document.
    """
    return has_admin_level(name) and not has_place_name(name)


# ---------------------------------------------------------------------------
# Entity buckets and stable ids
# ---------------------------------------------------------------------------


def type_bucket(entity_category: str, entity_sub_category: str) -> str:
    """Return the identity bucket that two entities must share to merge.

    For actors the bucket is ``role`` or ``body``, so ``Chef de Cellule`` never
    merges with ``Cellule``. For other categories the bucket is the
    sub-category in lower case.
    """
    sub = (entity_sub_category or "").strip().casefold()
    if "role" in sub:
        return "role"
    if (entity_category or "").strip().startswith("1."):
        return "body"
    return sub or "other"


def stable_entity_id(
    *,
    country: str,
    entity_category: str,
    bucket: str,
    full_name: str,
    document_id: Optional[str] = None,
) -> str:
    """Mint a stable entity id from country, category, bucket and full name.

    The name part is :func:`name_key`, so spacing, case, accents, and
    apostrophe style do not change the id. When ``document_id`` is given it
    joins the hash, so the id belongs to that document only. The id is
    minted once, from the first attested name, and never changes when later
    mentions bring a longer name or an acronym.
    """
    parts = ["entity", (country or "").strip(), entity_category.strip(), bucket, name_key(full_name)]
    if document_id:
        parts.append(document_id)
    return deterministic_id(*parts)


def split_name_and_acronym(surface: str) -> tuple[str, str]:
    """Split ``Full Name (ACR)`` into ``(full name, acronym text)``.

    Returns ``(surface, "")`` when no trailing acronym in parentheses exists.
    Both parts keep the printed text.
    """
    m = re.match(r"^(?P<name>.+?)\s*\(\s*(?P<acr>[^()]{2,16}?)\s*\)\s*$", (surface or "").strip())
    if m and is_acronym_like(m.group("acr")):
        return m.group("name").strip(), m.group("acr").strip()
    return (surface or "").strip(), ""


# ---------------------------------------------------------------------------
# Similarity
# ---------------------------------------------------------------------------


def _tokens(key: str) -> list[str]:
    return [t for t in re.split(r"[^a-z0-9]+", key) if t and t not in _FUNCTION_WORDS]


def similarity(a: str, b: str) -> float:
    """Return a 0 to 1 similarity between two full names.

    Takes display names. Compares their :func:`name_key` values using the
    larger of a character ratio and a word overlap score. A name whose
    words all appear in the other, with at least two words, scores 0.9.
    """
    ka, kb = name_key(a), name_key(b)
    if not ka or not kb:
        return 0.0
    if ka == kb:
        return 1.0
    ta, tb = set(_tokens(ka)), set(_tokens(kb))
    jaccard = len(ta & tb) / len(ta | tb) if ta | tb else 0.0
    ratio = SequenceMatcher(None, ka, kb).ratio()
    score = max(jaccard, ratio)
    small, large = (ta, tb) if len(ta) <= len(tb) else (tb, ta)
    if len(small) >= 2 and small <= large:
        score = max(score, 0.9)
    return score


SIMILAR_THRESHOLD = 0.8
"""Names scoring at or above this value are similar enough to need a closer look."""


# ---------------------------------------------------------------------------
# Acronym definitions
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class AcronymDefinition:
    """One place where the document defines an acronym.

    ``acronym`` and ``full_name`` keep the printed text. ``source`` is
    ``inline`` for ``Full Name (ACR)`` and ``glossary`` for a sigles table.
    ``chunk_id``, ``char_start`` and ``char_end`` point at the definition
    in the chunk text.
    """

    acronym: str
    acronym_key: str
    full_name: str
    full_name_key: str
    source: str
    chunk_id: str
    char_start: int
    char_end: int


_TOKEN_RE = re.compile(r"[A-Za-zÀ-ÿ0-9]+")
_BOUNDARY_RE = re.compile(r"[.;:!?\n\r|]")


def _initials(tokens: Sequence[str]) -> list[str]:
    return [_fold_accents(t[0]).upper() for t in tokens if t]


def _is_subsequence(needle: str, hay: Sequence[str]) -> bool:
    it = iter(hay)
    return all(ch in it for ch in needle)


def initials_match(acronym: str, full_name: str) -> bool:
    """Return True when the acronym letters appear, in order, as word initials.

    Words split on spaces, apostrophes, slashes and hyphens. Small words such
    as ``de`` and ``la`` count, so ``CADDE`` fits ``Cellule d'Appui à la
    Décentralisation/Déconcentration de l'Education``.
    """
    key = re.sub(r"[^A-Z]", "", acronym_key(acronym))
    if not key:
        return False
    tokens = _TOKEN_RE.findall(unicodedata.normalize("NFC", full_name or ""))
    return _is_subsequence(key, _initials(tokens))


def _expansion_before(text: str, pos: int, acronym: str) -> Optional[tuple[int, int]]:
    """Find the full name that ends just before ``pos`` and fits ``acronym``.

    Looks back over at most 16 words, within one sentence. Returns the
    smallest word suffix whose first initial matches the acronym and whose
    initials contain the acronym letters in order.
    """
    window_start = max(0, pos - 220)
    segment = text[window_start:pos]
    boundary = None
    for b in _BOUNDARY_RE.finditer(segment):
        boundary = b
    if boundary is not None:
        window_start += boundary.end()
        segment = text[window_start:pos]
    toks = [(m.start() + window_start, m.end() + window_start) for m in _TOKEN_RE.finditer(segment)]
    letters = re.sub(r"[^A-Z]", "", acronym_key(acronym))
    if not letters or not toks:
        return None
    for k in range(2, min(16, len(toks)) + 1):
        chosen = toks[-k:]
        words = [text[s:e] for s, e in chosen]
        if _fold_accents(words[0][0]).upper() != letters[0]:
            continue
        if _is_subsequence(letters, _initials(words)):
            return chosen[0][0], chosen[-1][1]
    return None


_INLINE_PAREN_RE = re.compile(r"\(\s*([^()\n]{2,18}?)\s*\)")
_CI_APRES_RE = re.compile(
    r"(?:,\s*|\s+)(?:ci[\s\-]apr[èe]s|ci[\s\-]dessous)\s*(?:d[ée]nomm[ée]e?s?|appel[ée]e?s?|not[ée]e?s?)?\s*"
    r"[«\"“(]?\s*([A-Z][A-Za-z/.\-& ]{1,14}?)\s*[»\"”)]?(?=[\s,.;)]|$)",
    re.IGNORECASE,
)


def find_inline_definitions(text: str, chunk_id: str = "") -> list[AcronymDefinition]:
    """Find ``Full Name (ACR)`` and ``Full Name, ci-après ACR`` definitions.

    Takes chunk text and its id. The acronym letters must fit the word
    initials of the name that comes before, so ``(Mali)`` or ``(2019)`` are
    not definitions. Returns one definition per match, with locators.
    """
    out: list[AcronymDefinition] = []
    for m in _INLINE_PAREN_RE.finditer(text or ""):
        acr = m.group(1).strip()
        if not is_acronym_like(acr):
            continue
        span = _expansion_before(text, m.start(), acr)
        if span is None:
            continue
        full = text[span[0] : span[1]]
        out.append(
            AcronymDefinition(
                acronym=acr,
                acronym_key=acronym_key(acr),
                full_name=full,
                full_name_key=name_key(full),
                source="inline",
                chunk_id=chunk_id,
                char_start=span[0],
                char_end=m.end(),
            )
        )
    for m in _CI_APRES_RE.finditer(text or ""):
        acr = m.group(1).strip()
        if not is_acronym_like(acr):
            continue
        span = _expansion_before(text, m.start(), acr)
        if span is None:
            continue
        full = text[span[0] : span[1]]
        out.append(
            AcronymDefinition(
                acronym=acr,
                acronym_key=acronym_key(acr),
                full_name=full,
                full_name_key=name_key(full),
                source="inline",
                chunk_id=chunk_id,
                char_start=span[0],
                char_end=m.end(),
            )
        )
    return out


_GLOSSARY_CONTEXT_RE = re.compile(r"sigles?|abr[ée]viations?|acronymes?", re.IGNORECASE)
_HTML_ROW_RE = re.compile(r"<tr[^>]*>(.*?)</tr>", re.IGNORECASE | re.DOTALL)
_HTML_CELL_RE = re.compile(r"<t[dh][^>]*>(.*?)</t[dh]>", re.IGNORECASE | re.DOTALL)
_TAG_RE = re.compile(r"<[^>]+>")
_LINE_DEF_RE = re.compile(r"^\s*(?P<acr>[A-Z][A-Za-z/.\-& ]{1,14}?)\s*[:\-\u2013\u2014=]\s*(?P<full>[A-ZÀ-Þ].{6,200})$")


def find_glossary_definitions(text: str, chunk_id: str = "") -> list[AcronymDefinition]:
    """Find acronym definitions in a glossary table or list.

    Handles markdown rows (``| CADDE | Cellule ... |``), HTML table rows
    (``<tr><td>CADDE</td><td>Cellule ...</td></tr>``), and, when the chunk
    mentions ``sigles``, ``abréviations`` or ``acronymes``, plain lines such
    as ``CADDE : Cellule ...``. Outside that context a row needs matching
    initials, so ordinary two-column tables are not read as glossaries.
    """
    content = text or ""
    in_context = bool(_GLOSSARY_CONTEXT_RE.search(content))
    out: list[AcronymDefinition] = []

    def _accept(acr: str, full: str, start: int, end: int) -> None:
        acr = acr.strip()
        full = re.sub(r"\s+", " ", full).strip(" |")
        if not is_acronym_like(acr) or len(full) < 6 or is_acronym_like(full):
            return
        if not in_context and not initials_match(acr, full):
            return
        out.append(
            AcronymDefinition(
                acronym=acr,
                acronym_key=acronym_key(acr),
                full_name=full,
                full_name_key=name_key(full),
                source="glossary",
                chunk_id=chunk_id,
                char_start=start,
                char_end=end,
            )
        )

    for row in _HTML_ROW_RE.finditer(content):
        cells = [re.sub(r"\s+", " ", _TAG_RE.sub(" ", c)).strip() for c in _HTML_CELL_RE.findall(row.group(1))]
        if len(cells) >= 2:
            _accept(cells[0], cells[1], row.start(), row.end())
    offset = 0
    for line in content.splitlines(keepends=True):
        stripped = line.strip()
        start, end = offset, offset + len(line)
        offset = end
        if stripped.startswith("|") and stripped.count("|") >= 3:
            cells = [c.strip() for c in stripped.strip("|").split("|")]
            if len(cells) >= 2 and not set(stripped) <= set("|-: "):
                _accept(cells[0], cells[1], start, end)
            continue
        if in_context:
            m = _LINE_DEF_RE.match(stripped)
            if m:
                _accept(m.group("acr"), m.group("full"), start, end)
    return out


@dataclass
class AcronymIndex:
    """All acronym definitions found in one document.

    Built from every chunk of the document, including chunks with no
    mentions, because a glossary can sit far from where an acronym is used.
    """

    by_acronym: dict[str, dict[str, list[AcronymDefinition]]] = field(default_factory=dict)

    def add(self, definition: AcronymDefinition) -> None:
        """Record one definition under its acronym key and full-name key."""
        by_name = self.by_acronym.setdefault(definition.acronym_key, {})
        by_name.setdefault(definition.full_name_key, []).append(definition)

    def add_chunk(self, chunk_id: str, text: str) -> None:
        """Find inline and glossary definitions in one chunk and record them."""
        for d in find_inline_definitions(text, chunk_id):
            self.add(d)
        for d in find_glossary_definitions(text, chunk_id):
            self.add(d)

    def expansions(self, key: str) -> list[AcronymDefinition]:
        """Return one definition for each distinct full name defined for an acronym key."""
        by_name = self.by_acronym.get(key, {})
        return [defs[0] for _k, defs in sorted(by_name.items())]

    def acronyms_for_name(self, full_name_key: str) -> list[str]:
        """Return every printed acronym defined for a full-name key, in order seen."""
        seen: dict[str, None] = {}
        for by_name in self.by_acronym.values():
            for defs in by_name.get(full_name_key, []):
                seen.setdefault(defs.acronym, None)
        return list(seen)


def build_acronym_index(chunks: Iterable[tuple[str, str]]) -> AcronymIndex:
    """Build an :class:`AcronymIndex` from ``(chunk_id, chunk_text)`` pairs."""
    index = AcronymIndex()
    for chunk_id, text in chunks:
        index.add_chunk(chunk_id, text)
    return index


# ---------------------------------------------------------------------------
# Sentences
# ---------------------------------------------------------------------------


def sentence_around(text: str, start: int, end: int, *, limit: int = 400) -> str:
    """Return the sentence that holds the span ``[start, end)``.

    Splits on ``.``, ``;``, ``!``, ``?`` and line breaks. The result is cut to
    ``limit`` characters around the span. The text stays as printed.
    """
    if not text:
        return ""
    left = start
    while left > 0 and text[left - 1] not in ".;!?\n":
        left -= 1
    right = end
    while right < len(text) and text[right] not in ".;!?\n":
        right += 1
    sentence = text[left:right].strip()
    if len(sentence) > limit:
        rel = max(0, start - left)
        lo = max(0, rel - limit // 2)
        sentence = text[left + lo : left + lo + limit].strip()
    return sentence
