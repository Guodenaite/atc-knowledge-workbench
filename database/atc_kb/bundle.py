"""Check the upstream handoff before opening a write transaction."""

from pydantic import ValidationError

from .contracts import FieldIssue, KBError, SourceBundle, field_issues, normalize


def validate_source(raw: bytes | str) -> SourceBundle:
    """Parse a JSON bundle and report errors by JSON Pointer."""
    try:
        bundle = SourceBundle.model_validate_json(raw, strict=True)
    except ValidationError as error:
        raise KBError("invalid_bundle", "资料包字段校验失败", field_issues(error)) from None

    issues: list[FieldIssue] = []
    indexes: dict[str, set[str]] = {}
    groups = (
        ("documents", "document_id"),
        ("versions", "version_id"),
        ("clauses", "clause_id"),
        ("evidence", "evidence_id"),
        ("relations", "relation_id"),
    )
    for group, id_field in groups:
        seen: set[str] = set()
        for index, record in enumerate(getattr(bundle, group)):
            identifier = getattr(record, id_field)
            if identifier in seen:
                issues.append(FieldIssue(
                    path=f"/{group}/{index}/{id_field}", code="duplicate_id", message=f"重复编号 {identifier}",
                ))
            seen.add(identifier)
        indexes[group] = seen

    def require_reference(path: str, group: str, target: str) -> None:
        if target not in indexes[group]:
            issues.append(FieldIssue(path=path, code="unknown_reference", message=f"找不到 {group} 中的 {target}"))

    for index, version in enumerate(bundle.versions):
        require_reference(f"/versions/{index}/document_id", "documents", version.document_id)
    evidence_clauses = {item.clause_id for item in bundle.evidence}
    for index, clause in enumerate(bundle.clauses):
        require_reference(f"/clauses/{index}/version_id", "versions", clause.version_id)
        if clause.clause_id not in evidence_clauses:
            issues.append(FieldIssue(
                path=f"/clauses/{index}/clause_id", code="missing_evidence", message="条款需有可回查的原文证据",
            ))
    for index, item in enumerate(bundle.evidence):
        require_reference(f"/evidence/{index}/clause_id", "clauses", item.clause_id)
    for index, relation in enumerate(bundle.relations):
        require_reference(f"/relations/{index}/from_clause_id", "clauses", relation.from_clause_id)
        require_reference(f"/relations/{index}/to_clause_id", "clauses", relation.to_clause_id)
        for offset, evidence_id in enumerate(relation.evidence_ids):
            require_reference(f"/relations/{index}/evidence_ids/{offset}", "evidence", evidence_id)

    pairs: set[tuple[str, str]] = set()
    for index, entry in enumerate(bundle.synonyms):
        pair = normalize(entry.term), normalize(entry.expansion)
        if pair in pairs:
            issues.append(FieldIssue(
                path=f"/synonyms/{index}", code="duplicate_synonym", message="规范化后的同义词映射重复",
            ))
        pairs.add(pair)

    if issues:
        raise KBError("invalid_bundle", "资料包编号或引用校验失败", tuple(issues))
    return bundle
