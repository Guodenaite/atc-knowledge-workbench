"""SQLite catalog of immutable, named knowledge snapshots."""

from collections import defaultdict
from contextlib import ExitStack, closing, contextmanager
from functools import cache, lru_cache
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
from threading import Lock, local
from typing import Iterator, NamedTuple

from .bundle import validate_source
from .contracts import (
    Counts, Direction, Document, Evidence, FieldIssue, KBError, Locator, Relation,
    SearchFilters, Snapshot, SourceBundle, Version, normalize,
)
from .lookup import normalize_article
from .ranking import SearchCandidate


APPLICATION_ID = 0x4154434B
STORAGE_VERSION = 1
ARTICLE_INDEX_CACHE_SIZE = 8
SCHEMA = """
CREATE TABLE snapshots (
    snapshot_id TEXT PRIMARY KEY NOT NULL,
    metadata TEXT NOT NULL
);
CREATE TABLE documents (
    snapshot_id TEXT NOT NULL REFERENCES snapshots(snapshot_id),
    document_id TEXT NOT NULL,
    title TEXT NOT NULL,
    aliases TEXT NOT NULL,
    PRIMARY KEY (snapshot_id, document_id)
);
CREATE TABLE versions (
    snapshot_id TEXT NOT NULL,
    version_id TEXT NOT NULL,
    document_id TEXT NOT NULL,
    version_label TEXT,
    issuer TEXT,
    published_on TEXT,
    effective_on TEXT,
    checked_on TEXT,
    source_url TEXT NOT NULL,
    PRIMARY KEY (snapshot_id, version_id),
    FOREIGN KEY (snapshot_id, document_id) REFERENCES documents(snapshot_id, document_id)
);
CREATE TABLE clauses (
    snapshot_id TEXT NOT NULL,
    clause_id TEXT NOT NULL,
    version_id TEXT NOT NULL,
    article_no TEXT NOT NULL,
    applies_to TEXT,
    conditions TEXT,
    exceptions TEXT,
    PRIMARY KEY (snapshot_id, clause_id),
    FOREIGN KEY (snapshot_id, version_id) REFERENCES versions(snapshot_id, version_id)
);
CREATE TABLE evidence (
    snapshot_id TEXT NOT NULL,
    evidence_id TEXT NOT NULL,
    clause_id TEXT NOT NULL,
    original_text TEXT NOT NULL,
    page INTEGER,
    paragraph TEXT,
    PRIMARY KEY (snapshot_id, evidence_id),
    FOREIGN KEY (snapshot_id, clause_id) REFERENCES clauses(snapshot_id, clause_id),
    CHECK (page IS NOT NULL OR paragraph IS NOT NULL)
);
CREATE TABLE relations (
    snapshot_id TEXT NOT NULL,
    relation_id TEXT NOT NULL,
    from_clause_id TEXT NOT NULL,
    to_clause_id TEXT NOT NULL,
    relation_type TEXT NOT NULL,
    PRIMARY KEY (snapshot_id, relation_id),
    FOREIGN KEY (snapshot_id, from_clause_id) REFERENCES clauses(snapshot_id, clause_id),
    FOREIGN KEY (snapshot_id, to_clause_id) REFERENCES clauses(snapshot_id, clause_id)
);
CREATE TABLE relation_support (
    snapshot_id TEXT NOT NULL,
    relation_id TEXT NOT NULL,
    evidence_id TEXT NOT NULL,
    PRIMARY KEY (snapshot_id, relation_id, evidence_id),
    FOREIGN KEY (snapshot_id, relation_id) REFERENCES relations(snapshot_id, relation_id),
    FOREIGN KEY (snapshot_id, evidence_id) REFERENCES evidence(snapshot_id, evidence_id)
);
CREATE TABLE synonyms (
    snapshot_id TEXT NOT NULL REFERENCES snapshots(snapshot_id),
    term TEXT NOT NULL,
    expansion TEXT NOT NULL,
    PRIMARY KEY (snapshot_id, term, expansion)
);
CREATE INDEX versions_document ON versions(snapshot_id, document_id);
CREATE INDEX clauses_version ON clauses(snapshot_id, version_id, article_no);
CREATE INDEX evidence_clause ON evidence(snapshot_id, clause_id);
CREATE INDEX evidence_identity ON evidence(evidence_id);
CREATE INDEX relation_from ON relations(snapshot_id, from_clause_id);
CREATE INDEX relation_to ON relations(snapshot_id, to_clause_id);
"""

VERSION_FIELDS = """
v.version_id, v.document_id, v.version_label, v.issuer, v.published_on, v.effective_on, v.checked_on, v.source_url
"""
EVIDENCE_JOINS = """
FROM evidence AS e
JOIN clauses AS c ON (c.snapshot_id, c.clause_id) = (e.snapshot_id, e.clause_id)
JOIN versions AS v ON (v.snapshot_id, v.version_id) = (c.snapshot_id, c.version_id)
JOIN documents AS d ON (d.snapshot_id, d.document_id) = (v.snapshot_id, v.document_id)
"""
EVIDENCE_SELECT = f"""
SELECT e.evidence_id, e.original_text, e.page, e.paragraph,
       c.clause_id, c.article_no, c.applies_to, c.conditions, c.exceptions,
       d.title, d.aliases, {VERSION_FIELDS}
{EVIDENCE_JOINS}
"""
SEARCH_SELECT = f"""
SELECT e.evidence_id, e.original_text, c.article_no, c.applies_to, c.conditions, c.exceptions,
       d.document_id, d.title, d.aliases, v.version_id, v.version_label
{EVIDENCE_JOINS}
"""

CANDIDATE_FILTERS = {
    "document_id": """c.version_id IN (
        SELECT version_id FROM versions
        WHERE snapshot_id = :snapshot_id AND document_id = :document_id
    )""",
    "version_id": "c.version_id = :version_id",
    "article_no": "c.article_no = :article_no",
    "applies_to": "instr(c.applies_to, :applies_to) > 0",
    "condition": "instr(c.conditions, :condition) > 0",
}

RELATED_CLAUSES = """
c.clause_id <> :related_to_clause_id AND c.clause_id IN (
    SELECT to_clause_id FROM relations
    WHERE snapshot_id = :snapshot_id AND from_clause_id = :related_to_clause_id
    UNION
    SELECT from_clause_id FROM relations
    WHERE snapshot_id = :snapshot_id AND to_clause_id = :related_to_clause_id
)
"""


def create_or_check(db: sqlite3.Connection, *, create: bool = False) -> None:
    marker = db.execute("PRAGMA application_id").fetchone()[0]
    version = db.execute("PRAGMA user_version").fetchone()[0]
    if (marker, version) == (APPLICATION_ID, STORAGE_VERSION):
        return
    if create and marker == 0 and version == 0 and db.execute("SELECT 1 FROM sqlite_master LIMIT 1").fetchone() is None:
        for statement in SCHEMA.strip().rstrip(";").split(";"):
            db.execute(statement)
        db.execute(f"PRAGMA application_id = {APPLICATION_ID}")
        db.execute(f"PRAGMA user_version = {STORAGE_VERSION}")
        return
    raise KBError("invalid_catalog", "数据库格式与空管知识库目录版本不匹配")


def manifest(bundle: SourceBundle) -> Snapshot:
    data = bundle.model_dump(mode="json")
    canonical = json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return Snapshot(
        snapshot_id=bundle.snapshot_id,
        schema_version=bundle.schema_version,
        dataset_kind=bundle.dataset_kind,
        content_sha256=sha256(canonical).hexdigest(),
        counts=Counts(**{name: len(data[name]) for name in Counts.model_fields}),
    )


def snapshot_row(db: sqlite3.Connection, snapshot_id: str) -> Snapshot | None:
    row = db.execute("SELECT metadata FROM snapshots WHERE snapshot_id = ?", (snapshot_id,)).fetchone()
    return Snapshot.model_validate_json(row["metadata"]) if row else None


def validate_evidence_identity(db: sqlite3.Connection, bundle: SourceBundle) -> None:
    versions = {row.version_id: row for row in bundle.versions}
    clauses = {row.clause_id: row for row in bundle.clauses}
    issues = []
    for index, item in enumerate(bundle.evidence):
        clause = clauses[item.clause_id]
        identity = item.clause_id, clause.article_no, clause.version_id, versions[clause.version_id].document_id
        previous = db.execute(
            """SELECT c.clause_id, c.article_no, c.version_id, v.document_id
            FROM evidence AS e
            JOIN clauses AS c ON (c.snapshot_id, c.clause_id) = (e.snapshot_id, e.clause_id)
            JOIN versions AS v ON (v.snapshot_id, v.version_id) = (c.snapshot_id, c.version_id)
            WHERE e.evidence_id = ? LIMIT 1""",
            (item.evidence_id,),
        ).fetchone()
        if previous is not None and tuple(previous) != identity:
            issues.append(FieldIssue(
                path=f"/evidence/{index}/evidence_id", code="evidence_identity_changed",
                message=f"{item.evidence_id} 在已导入快照中指向另一文件、版本或条款",
            ))
    if issues:
        raise KBError("invalid_bundle", "证据编号与既有快照冲突", tuple(issues))


def insert_bundle(db: sqlite3.Connection, bundle: SourceBundle, snapshot: Snapshot) -> None:
    snapshot_id = snapshot.snapshot_id
    db.execute("INSERT INTO snapshots VALUES (?, ?)", (snapshot_id, snapshot.model_dump_json()))
    db.executemany("INSERT INTO documents VALUES (?, ?, ?, ?)", (
        (snapshot_id, row.document_id, row.title, json.dumps(row.aliases, ensure_ascii=False))
        for row in bundle.documents
    ))
    db.executemany(
        """INSERT INTO versions VALUES (
            :snapshot_id, :version_id, :document_id, :version_label, :issuer, :published_on, :effective_on,
            :checked_on, :source_url
        )""",
        ({"snapshot_id": snapshot_id, **row.model_dump(mode="json")} for row in bundle.versions),
    )
    db.executemany(
        """INSERT INTO clauses VALUES (
            :snapshot_id, :clause_id, :version_id, :article_no, :applies_to, :conditions, :exceptions
        )""",
        ({"snapshot_id": snapshot_id, **row.model_dump()} for row in bundle.clauses),
    )
    db.executemany("INSERT INTO evidence VALUES (?, ?, ?, ?, ?, ?)", (
        (snapshot_id, row.evidence_id, row.clause_id, row.original_text, row.locator.page, row.locator.paragraph)
        for row in bundle.evidence
    ))
    db.executemany("INSERT INTO relations VALUES (?, ?, ?, ?, ?)", (
        (snapshot_id, row.relation_id, row.from_clause_id, row.to_clause_id, row.relation_type)
        for row in bundle.relations
    ))
    db.executemany("INSERT INTO relation_support VALUES (?, ?, ?)", (
        (snapshot_id, row.relation_id, evidence_id)
        for row in bundle.relations for evidence_id in row.evidence_ids
    ))
    db.executemany("INSERT INTO synonyms VALUES (?, ?, ?)", (
        (snapshot_id, normalize(row.term), normalize(row.expansion)) for row in bundle.synonyms
    ))


def pack_document(row: sqlite3.Row) -> Document:
    return Document(document_id=row["document_id"], title=row["title"], aliases=json.loads(row["aliases"]))


def pack_evidence(row: sqlite3.Row) -> Evidence:
    return Evidence(
        evidence_id=row["evidence_id"], clause_id=row["clause_id"], article_no=row["article_no"],
        original_text=row["original_text"], locator=Locator(page=row["page"], paragraph=row["paragraph"]),
        document=pack_document(row),
        version=Version.model_validate({name: row[name] for name in Version.model_fields}),
        applies_to=row["applies_to"], conditions=row["conditions"], exceptions=row["exceptions"],
    )


def require_clause(db: sqlite3.Connection, snapshot_id: str, clause_id: str) -> None:
    if db.execute(
        "SELECT 1 FROM clauses WHERE snapshot_id = ? AND clause_id = ?", (snapshot_id, clause_id),
    ).fetchone() is None:
        raise KBError("clause_not_found", f"找不到条款 {clause_id}")


class ArticleReference(NamedTuple):
    evidence_id: str
    document_id: str
    version_id: str


class SQLiteCatalog:
    def __init__(self, path: str | Path):
        self.path = Path(path).resolve()
        self._reads = local()
        self._article_index = lru_cache(maxsize=ARTICLE_INDEX_CACHE_SIZE)(self._load_article_index)
        self._article_index_lock = Lock()

    def import_source(self, raw: bytes | str) -> Snapshot:
        bundle = validate_source(raw)
        snapshot = manifest(bundle)
        with self._connection(write=True) as db, db:
            db.execute("PRAGMA foreign_keys = ON")
            db.execute("BEGIN IMMEDIATE")
            create_or_check(db, create=True)
            existing = snapshot_row(db, snapshot.snapshot_id)
            if existing:
                if existing.content_sha256 != snapshot.content_sha256:
                    raise KBError("snapshot_conflict", f"快照 {snapshot.snapshot_id} 已对应另一份内容")
                return existing
            validate_evidence_identity(db, bundle)
            insert_bundle(db, bundle, snapshot)
        return snapshot

    @contextmanager
    def _connection(self, *, write: bool = False) -> Iterator[sqlite3.Connection]:
        target = str(self.path) if write else self.path.as_uri() + "?mode=ro"
        try:
            with closing(sqlite3.connect(target, uri=not write)) as db:
                db.row_factory = sqlite3.Row
                yield db
        except sqlite3.Error as error:
            raise KBError("storage_unavailable", "无法读写知识库目录") from error

    @contextmanager
    def _open_reader(self) -> Iterator[sqlite3.Connection]:
        with self._connection() as db:
            create_or_check(db)
            yield db

    @contextmanager
    def read_session(self) -> Iterator[None]:
        """Reuse a read-only connection within one synchronous service call."""
        if hasattr(self._reads, "stack"):
            yield
            return
        with ExitStack() as stack:
            self._reads.stack = stack
            self._reads.connection = None
            try:
                yield
            finally:
                del self._reads.connection
                del self._reads.stack

    @contextmanager
    def _reader(self) -> Iterator[sqlite3.Connection]:
        stack = getattr(self._reads, "stack", None)
        if stack is None:
            with self._open_reader() as db:
                yield db
            return
        if self._reads.connection is None:
            self._reads.connection = stack.enter_context(self._open_reader())
        yield self._reads.connection

    def check(self) -> None:
        with self._reader():
            pass

    def snapshot(self, snapshot_id: str) -> Snapshot:
        with self._reader() as db:
            row = snapshot_row(db, snapshot_id)
        if row is None:
            raise KBError("snapshot_not_found", f"找不到快照 {snapshot_id}")
        return row

    def documents(self, snapshot_id: str) -> tuple[Document, ...]:
        with self._reader() as db:
            rows = db.execute("SELECT document_id, title, aliases FROM documents WHERE snapshot_id = ?", (snapshot_id,))
            return tuple(pack_document(row) for row in rows)

    def versions(self, snapshot_id: str, document_id: str) -> tuple[Version, ...]:
        with self._reader() as db:
            rows = db.execute(
                f"""SELECT {VERSION_FIELDS} FROM versions AS v
                WHERE v.snapshot_id = ? AND v.document_id = ?
                ORDER BY v.effective_on DESC, v.version_id""",
                (snapshot_id, document_id),
            )
            return tuple(Version.model_validate(dict(row)) for row in rows)

    def evidence(self, snapshot_id: str, evidence_id: str) -> Evidence:
        entry = self.evidence_many(snapshot_id, (evidence_id,)).get(evidence_id)
        if entry is None:
            raise KBError("evidence_not_found", f"找不到证据 {evidence_id}")
        return entry

    def evidence_many(self, snapshot_id: str, evidence_ids: tuple[str, ...]) -> dict[str, Evidence]:
        if not evidence_ids:
            return {}
        found: dict[str, Evidence] = {}
        with self._reader() as db:
            ids_per_query = max(1, db.getlimit(sqlite3.SQLITE_LIMIT_VARIABLE_NUMBER) - 1)
            for start in range(0, len(evidence_ids), ids_per_query):
                identifiers = evidence_ids[start:start + ids_per_query]
                placeholders = ", ".join("?" for _ in identifiers)
                rows = db.execute(
                    EVIDENCE_SELECT + f" WHERE e.snapshot_id = ? AND e.evidence_id IN ({placeholders})",
                    (snapshot_id, *identifiers),
                )
                found.update((row["evidence_id"], pack_evidence(row)) for row in rows)
        return found

    def _load_article_index(self, snapshot: Snapshot) -> dict[str, tuple[ArticleReference, ...]]:
        references: dict[str, list[ArticleReference]] = defaultdict(list)
        normalize_label = cache(normalize_article)
        with self._reader() as db:
            rows = db.execute(
                """SELECT c.article_no, e.evidence_id, v.document_id, c.version_id
                FROM evidence AS e
                JOIN clauses AS c ON (c.snapshot_id, c.clause_id) = (e.snapshot_id, e.clause_id)
                JOIN versions AS v ON (v.snapshot_id, v.version_id) = (c.snapshot_id, c.version_id)
                WHERE e.snapshot_id = ?""",
                (snapshot.snapshot_id,),
            )
            for row in rows:
                references[normalize_label(row["article_no"])].append(ArticleReference(
                    row["evidence_id"], row["document_id"], row["version_id"],
                ))
        return {article: tuple(entries) for article, entries in references.items()}

    def article_candidates(
        self, snapshot: Snapshot, article_no: str, *, document_id: str | None, version_id: str | None,
    ) -> tuple[Evidence, ...]:
        with self._article_index_lock:
            # The snapshot model includes the content digest used to scope the index.
            entries = self._article_index(snapshot).get(article_no, ())
        identifiers = tuple(
            entry.evidence_id for entry in entries
            if document_id in (None, entry.document_id) and version_id in (None, entry.version_id)
        )
        return tuple(self.evidence_many(snapshot.snapshot_id, identifiers).values())

    def candidates(self, snapshot_id: str, filters: SearchFilters) -> tuple[Evidence, ...]:
        if filters.related_to_clause_id is not None:
            filters = filters.model_copy(update={"related_to_clause_id": None})
        return self.matching_candidates(snapshot_id, filters)

    def matching_candidates(
        self, snapshot_id: str, filters: SearchFilters, *, normalized_article_no: str | None = None,
    ) -> tuple[Evidence, ...]:
        with self._reader() as db:
            rows = self._candidate_rows(db, EVIDENCE_SELECT, snapshot_id, filters, normalized_article_no)
            return tuple(pack_evidence(row) for row in rows)

    def search_candidates(self, snapshot_id: str, filters: SearchFilters) -> tuple[SearchCandidate, ...]:
        documents: dict[str, Document] = {}
        candidates = []
        with self._reader() as db:
            for row in self._candidate_rows(db, SEARCH_SELECT, snapshot_id, filters):
                document_id = row["document_id"]
                if document_id not in documents:
                    documents[document_id] = pack_document(row)
                candidates.append(SearchCandidate(
                    evidence_id=row["evidence_id"], article_no=row["article_no"], original_text=row["original_text"],
                    document=documents[document_id], version_id=row["version_id"], version_label=row["version_label"],
                    applies_to=row["applies_to"], conditions=row["conditions"], exceptions=row["exceptions"],
                ))
        return tuple(candidates)

    def _candidate_rows(
        self, db: sqlite3.Connection, select: str, snapshot_id: str, filters: SearchFilters,
        normalized_article_no: str | None = None,
    ) -> sqlite3.Cursor:
        parameters = {"snapshot_id": snapshot_id, **filters.model_dump(exclude_none=True)}
        predicates = [sql for field, sql in CANDIDATE_FILTERS.items() if field in parameters]

        anchor = filters.related_to_clause_id
        if anchor is not None:
            require_clause(db, snapshot_id, anchor)
            predicates.append(RELATED_CLAUSES)
        if normalized_article_no is not None:
            db.create_function("kb_article_label", 1, normalize_article, deterministic=True)
            predicates.append("kb_article_label(c.article_no) = :normalized_article_no")
            parameters["normalized_article_no"] = normalized_article_no
        sql = select + " WHERE e.snapshot_id = :snapshot_id"
        if predicates:
            clause_where = " AND ".join(predicates)
            sql += f""" AND e.clause_id IN (
                SELECT c.clause_id FROM clauses AS c
                WHERE c.snapshot_id = :snapshot_id AND {clause_where}
            )"""
        return db.execute(sql, parameters)

    def relations(self, snapshot_id: str, clause_id: str, direction: Direction) -> tuple[Relation, ...]:
        with self._reader() as db:
            require_clause(db, snapshot_id, clause_id)
            rows = db.execute(
                """SELECT r.relation_id, r.from_clause_id, r.to_clause_id, r.relation_type, s.evidence_id
                FROM relations AS r
                JOIN relation_support AS s ON (s.snapshot_id, s.relation_id) = (r.snapshot_id, r.relation_id)
                WHERE r.snapshot_id = :snapshot_id AND (
                    (:direction IN ('outgoing', 'both') AND r.from_clause_id = :clause_id)
                    OR (:direction IN ('incoming', 'both') AND r.to_clause_id = :clause_id)
                )
                ORDER BY r.relation_id, s.evidence_id""",
                {"snapshot_id": snapshot_id, "clause_id": clause_id, "direction": direction},
            )
            grouped = {}
            for row in rows:
                values = dict(row)
                supporting_id = values.pop("evidence_id")
                relation = grouped.setdefault(row["relation_id"], {**values, "evidence_ids": []})
                relation["evidence_ids"].append(supporting_id)
        return tuple(Relation.model_validate(relation) for relation in grouped.values())

    def synonyms(self, snapshot_id: str) -> dict[str, list[str]]:
        pairs: dict[str, list[str]] = defaultdict(list)
        with self._reader() as db:
            rows = db.execute(
                "SELECT term, expansion FROM synonyms WHERE snapshot_id = ? ORDER BY term, expansion", (snapshot_id,),
            )
            for term, expansion in rows:
                pairs[term].append(expansion)
        return dict(pairs)
