"""Compare explicitly selected reports with exact quotes from saved passages."""
from collections import defaultdict
from copy import deepcopy
from datetime import date
import json
import re
import unicodedata

from app.capture_quality import saved_quality
from app.intelligence import IntelligenceError, OllamaClient, _request_fingerprint, semantic_search


MIN_SOURCES = 2
MAX_SOURCES = 5
MAX_ROWS = 4
PASSAGES_PER_SOURCE = 3
MAX_STATEMENT_CHARS = 220
EXACT_EXCERPT_NOTICE = 'See the cited excerpt for the source’s exact wording.'
RELATIONSHIPS = {
    'agreement': 'Agreement',
    'potential_difference': 'Potential difference',
    'different_scope': 'Different stages, periods, or measures',
    'single_source': 'Detail from one source',
    'unclear': 'Relationship unclear',
}
_EXCERPT_BREAK = re.compile(r'(?<=[.!?。！？])\s+|\n+|\Z')
_NUMBERS = re.compile(r'[$£€]?\s*\d+(?:[,.]\d+)*(?:\s*(?:billion|million|%))?', re.I)
_PLANNED = re.compile(r'\b(?:plans?|planned|propos\w+|schedul\w+|expect\w+|estimat\w+)\b', re.I)
_COMPLETED = re.compile(r'\b(?:completed|opened|began|started|launched|finished|went live)\b', re.I)
_FORECAST = re.compile(r'\b(?:forecast\w*|projected|modelled|modeled|estimat\w+|planning (?:benchmark|target))\b', re.I)
_OBSERVED = re.compile(r'\b(?:measured|observed|recorded|delivery log showed)\b', re.I)
_NUMERIC_DETAIL = re.compile(
    r'(?P<currency>[$£€₹¥])?\s*(?P<value>[+-]?\d+(?:[.,]\d+)*)'
    r'\s*(?P<unit>%|percentage\s+points?\b|percent\b|per\s+cent\b|million\b|billion\b|crores?\b|lakhs?\b)?', re.I)
_MONTH_NAME = (r'Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|'
               r'Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?')
_DATE_MONTH = re.compile(rf'\b({_MONTH_NAME})\.?(?=\s+(?:\d{{1,2}}|\d{{4}})\b)|(?<=\d\s)({_MONTH_NAME})\b', re.I)


def _object(properties):
    return {'type': 'object', 'properties': properties, 'required': list(properties), 'additionalProperties': False}


def _string(maximum):
    return {'type': 'string', 'minLength': 1, 'maxLength': maximum}


def _comparison_schema(sources):
    columns = {source['column']: _object({'excerpt_id': {'type': 'string', 'enum': list(source['excerpts'])},
                                          'statement': _string(MAX_STATEMENT_CHARS)}) for source in sources}
    row = _object({'topic': _string(100), 'relationship': {'type': 'string', 'enum': list(RELATIONSHIPS)},
                   'cells': {'type': 'object', 'minProperties': 1, 'properties': columns, 'additionalProperties': False}})
    return _object({'decision': {'type': 'string', 'enum': ['compare', 'insufficient_evidence']},
                    'rows': {'type': 'array', 'maxItems': MAX_ROWS, 'items': row}})


def passage_excerpts(text):
    """Yield exact excerpt text and its character offset in the passage."""
    start = 0
    for boundary in _EXCERPT_BREAK.finditer(text):
        raw = text[start:boundary.start()]
        quote = raw.strip()
        if quote:
            yield quote, start + len(raw) - len(raw.lstrip())
        start = boundary.end()


def _comparison_evidence(article_ids, passages):
    sources = {article_id: dict(column=chr(65 + index), excerpts={}) for index, article_id in enumerate(article_ids)}
    excerpts = {}
    for passage in passages:
        source = sources[passage['article_id']]
        source['title'] = passage['title']
        for quote, start in passage_excerpts(passage['text']):
            ident = f'E{len(excerpts) + 1}'
            source['excerpts'][ident] = quote
            excerpts[ident] = dict(column=source['column'], passage_id=passage['id'], quote=quote, quote_start=start)
    return list(sources.values()), excerpts


def _supported_relationship(relationship, cells):
    if len(cells) == 1:
        return 'single_source'
    if relationship == 'single_source':
        return 'unclear'
    if relationship != 'agreement':
        return relationship
    measures = {tuple(sorted(set(match.strip().lower() for match in _NUMBERS.findall(cell['statement']))))
                for cell in cells}
    statements = [cell['statement'] for cell in cells]
    mixed_stages = any(_PLANNED.search(text) for text in statements) and any(_COMPLETED.search(text) for text in statements)
    return 'unclear' if len(measures) > 1 or mixed_stages else 'agreement'


def _new_relationship(relationship, cells):
    # Keep saved labels readable. Apply the forecast/measurement check only to new findings.
    if len(cells) > 1 and relationship in ('agreement', 'potential_difference'):
        evidence = [cell['statement'] + ' ' + cell['quote'] for cell in cells]
        if any(_FORECAST.search(text) and not _OBSERVED.search(text) for text in evidence) and any(
                _OBSERVED.search(text) for text in evidence):
            return 'different_scope'
    return _supported_relationship(relationship, cells)


def _numeric_details(text):
    normalized = unicodedata.normalize('NFKC', text).replace('−', '-')
    details = set()
    for match in _NUMERIC_DETAIL.finditer(normalized):
        currency, value, unit = match.groups()
        unit = ' '.join((unit or '').lower().split())
        if unit in ('percent', 'per cent'):
            unit = '%'
        elif unit == 'percentage point':
            unit = 'percentage points'
        details.add((currency or '', value.removeprefix('+'), unit))
    details.update(('month', (before or after).lower()[:3], '') for before, after in _DATE_MONTH.findall(normalized))
    return details


def _exact_excerpt_statement(quote):
    return quote if len(quote) <= MAX_STATEMENT_CHARS else EXACT_EXCERPT_NOTICE


def comparison_columns(comparison, passages):
    titles = {passage['article_id']: passage['title'] for passage in passages}
    return [(source, titles[source]) for source in comparison['article_ids']]


def _publication_date(value):
    if isinstance(value, str):
        try:
            return date.fromisoformat(value[:10]).isoformat()
        except ValueError:
            pass
    return None


def validate_comparison(comparison, passages):
    """Validate model output after binding, and imported or exported snapshots."""
    if not isinstance(comparison, dict) or type(comparison.get('version')) is not int or comparison['version'] != 1:
        raise ValueError('This source comparison version is unsupported.')
    sources = comparison.get('article_ids')
    by_id = {passage['id']: passage for passage in passages}
    if (not isinstance(sources, list) or not MIN_SOURCES <= len(sources) <= MAX_SOURCES
            or any(not isinstance(ident, str) for ident in sources)
            or len(set(sources)) != len(sources)
            or set(sources) != {p.get('article_id') for p in passages}):
        raise ValueError('The comparison and passage sources do not match.')
    details = comparison.get('source_details')
    if not isinstance(details, dict) or set(details) != set(sources):
        raise ValueError('The comparison has invalid source details.')
    for detail in details.values():
        if (not isinstance(detail, dict) or detail.get('capture_status') not in ('not_checked', 'checks_passed', 'needs_review')
                or detail.get('published') != _publication_date(detail.get('published'))):
            raise ValueError('The comparison has invalid source details.')
    duplicate_groups = comparison.get('duplicate_groups')
    duplicates = set()
    if not isinstance(duplicate_groups, list) or len(duplicate_groups) > MAX_SOURCES // 2:
        raise ValueError('The comparison has invalid copy groups.')
    for group in duplicate_groups:
        if (not isinstance(group, list) or not 2 <= len(group) <= MAX_SOURCES
                or any(ident not in sources or ident in duplicates for ident in group) or len(set(group)) != len(group)):
            raise ValueError('The comparison has invalid copy groups.')
        duplicates.update(group)
    rows = comparison.get('rows')
    if not isinstance(rows, list) or len(rows) > MAX_ROWS:
        raise ValueError('The comparison has invalid rows.')
    for row in rows:
        if (not isinstance(row, dict) or not _nonempty(row.get('topic'), 100)
                or not isinstance(row.get('relationship'), str) or row['relationship'] not in RELATIONSHIPS
                or not isinstance(row.get('cells'), list) or not 1 <= len(row['cells']) <= len(sources)):
            raise ValueError('The comparison has an invalid finding.')
        seen = set()
        for cell in row['cells']:
            if (not isinstance(cell, dict) or not isinstance(cell.get('passage_id'), str)
                    or cell['passage_id'] not in by_id or not _nonempty(cell.get('statement'), MAX_STATEMENT_CHARS)
                    or not _nonempty(cell.get('quote'), 1200) or type(cell.get('quote_start')) is not int):
                raise ValueError('A comparison statement has an invalid citation.')
            passage = by_id[cell['passage_id']]
            source = passage['article_id']
            start = cell['quote_start']
            if source in seen or start < 0 or not passage['text'].startswith(cell['quote'], start):
                raise ValueError('A comparison statement has a duplicate source or mismatched quote.')
            if 'exact_excerpt_only' in cell and (cell['exact_excerpt_only'] is not True
                    or cell['statement'] != _exact_excerpt_statement(cell['quote'])):
                raise ValueError('An exact-excerpt comparison statement does not match its source evidence.')
            seen.add(source)
        if row['relationship'] != _supported_relationship(row['relationship'], row['cells']):
            raise ValueError('A comparison relationship is inconsistent with its source count or stated values.')


def _nonempty(value, maximum):
    return isinstance(value, str) and bool(value.strip()) and len(value) <= maximum


def compare_sources(question, articles, model, embedding_model, client=None):
    article_ids = [article['id'] for article in articles]
    if not MIN_SOURCES <= len(article_ids) <= MAX_SOURCES or len(set(article_ids)) != len(article_ids):
        raise IntelligenceError('Choose two to five distinct articles to compare.')
    client = client or OllamaClient()
    stats = {}
    passages = semantic_search(question, articles, embedding_model, client, stats=stats,
                               per_article_limit=PASSAGES_PER_SOURCE)
    if set(article_ids) != {p['article_id'] for p in passages}:
        raise IntelligenceError('At least one selected article has no readable passage. Choose articles with saved text.')
    groups = defaultdict(list)
    for article in articles:
        normalized = ' '.join(article['text'].split()).casefold()
        groups[_request_fingerprint(normalized)].append(article['id'])
    details = {article['id']: dict(published=_publication_date(article.get('published')),
                                  capture_status=saved_quality(article)['status']) for article in articles}
    comparison = dict(version=1, article_ids=article_ids, source_details=details,
                      duplicate_groups=[group for group in groups.values() if len(group) > 1])
    evidence, excerpts = _comparison_evidence(article_ids, passages)
    prompt = (
        'Compare what these saved articles report about the question using only the excerpts. '
        'First identify the requested fact, including its measure, scope and period. Decide whether the selected excerpts '
        'directly report it. Background on the same topic is insufficient. A cost estimate cannot answer a question about '
        'a financial return, and a forecast cannot answer a question about an actual outcome. '
        'If no excerpt directly addresses the requested fact, return decision="insufficient_evidence" and rows=[]. '
        'Otherwise return decision="compare" and include only findings that answer the question. '
        'Return up to four distinct findings, using fewer if they cover the question. Prioritize the specific outcomes requested, '
        'including a reported actual date, result or revision when available. Avoid repeating a claim under another heading. '
        'Cover the reported forecast, revisions and observed outcome when they answer the question. '
        'Group each directly comparable measure or event into a row. '
        'Key cells by source column letter and include each source that directly supports that finding. '
        'Each cell contains a short statement and one excerpt_id from the same column. Copy quantities, units and dates '
        'from the selected excerpt. Preserve the scope, attribution, uncertainty and whether an action was planned or completed. '
        'Use agreement only when all cells report compatible claims about the same subject, measure and period. '
        'Use potential_difference only for incompatible claims about the same subject, measure and period. '
        'Use different_scope for estimates or measurements made at different dates, or plans and completed events. '
        'Use single_source for a detail with one supporting article and unclear for an uncertain relationship across articles. '
        'Omit cells that lack evidence. A missing cell is not disagreement.\n'
        'Question (data):\n' + json.dumps(question.strip(), ensure_ascii=False) + '\nSource passages:\n' + json.dumps(evidence, ensure_ascii=False)
    )
    result = client.generate(model, prompt, _comparison_schema(evidence))
    try:
        rows = []
        returned_rows = result['rows'] if result['decision'] == 'compare' else []
        for row in returned_rows:
            cells = []
            for column, claim in row['cells'].items():
                excerpt = excerpts[claim['excerpt_id']]
                if column != excerpt['column']:
                    raise ValueError('The comparison cited an excerpt from another source.')
                quote = excerpt['quote']
                statement = claim['statement']
                cell = dict(passage_id=excerpt['passage_id'], statement=statement,
                            quote=quote, quote_start=excerpt['quote_start'])
                if _numeric_details(statement) - _numeric_details(quote):
                    cell.update(statement=_exact_excerpt_statement(quote), exact_excerpt_only=True)
                cells.append(cell)
            relationship = _new_relationship(row['relationship'], cells)
            if len(cells) > 1 and any(cell.get('exact_excerpt_only') for cell in cells):
                relationship = 'unclear'
            rows.append(dict(topic=row['topic'], relationship=relationship, cells=cells))
        comparison['rows'] = rows
        validate_comparison(comparison, passages)
    except (ValueError, KeyError, TypeError, AttributeError) as exc:
        raise IntelligenceError('The model returned a comparison without valid source evidence. Try a narrower question.') from exc
    answer = dict(question=question.strip(), model=model, comparison=comparison, passages=passages, retrieval=stats)
    if isinstance(getattr(client, 'last_generation', None), dict) and client.last_generation:
        answer['generation'] = deepcopy(client.last_generation)
    return answer
