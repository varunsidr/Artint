from unittest.mock import Mock

import pytest

from app import library_backup, reports, research_sessions, storage
from app.intelligence import IntelligenceError, article_passages
from app.research_export import research_exports
from app.source_comparison import compare_sources
from tests.test_library_storage import article


def test_compare_retains_balanced_exact_quotes_and_survives_backup(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, 'DB', tmp_path / 'original.db')
    monkeypatch.setattr(reports, 'PDF_DIR', tmp_path / 'original-pdf')
    reports_to_compare = [article(1, text='The board set the May budget at $10 million.'),
                          article(2, text='The June budget was $12 million.')]
    for source in reports_to_compare:
        storage.upsert(source)
    client = Mock()
    client.embed.return_value = [[1.0, 0.0]] * 3
    client.generate.return_value = {'decision': 'compare', 'rows': [dict(topic='Board budget', relationship='agreement', cells=dict(
        A=dict(excerpt_id='E1', statement='The May budget was $10 million.'),
        B=dict(excerpt_id='E2', statement='The June budget was $12 million.'),
    ))]}
    result = compare_sources('What budget did each report give?', reports_to_compare, 'chat', 'embed', client)
    cells = result['comparison']['rows'][0]['cells']
    assert [p['article_id'] for p in result['passages']] == [source['id'] for source in reports_to_compare]
    assert cells[0]['quote'] == 'The board set the May budget at $10 million.'
    assert result['passages'][0]['text'].startswith(cells[0]['quote'], cells[0]['quote_start'])
    brief, snapshot = research_exports(result)
    assert 'Relationship unclear' in brief and '[Passage 02](#source-2)' in brief
    assert 'May budget at $10 million' in snapshot

    saved_id = research_sessions.save_result(result)
    content, stats = library_backup.create_backup()
    assert stats['research_sessions'] == 1
    monkeypatch.setattr(storage, 'DB', tmp_path / 'restored.db')
    monkeypatch.setattr(reports, 'PDF_DIR', tmp_path / 'restored-pdf')
    assert library_backup.restore_backup(content)['research_sessions'] == 1
    assert research_sessions.load_session(saved_id)['result'] == result


@pytest.mark.parametrize('damage', ['invented_excerpt', 'wrong_column'])
def test_comparison_rejects_unbound_or_inconsistent_evidence(damage):
    articles = [article(1, text='Work is planned for May.'), article(2, text='The work was completed in June.')]
    cells = dict(A=dict(excerpt_id='E1', statement='Work was planned for May.'),
                 B=dict(excerpt_id='E2', statement='Work was completed in June.'))
    if damage == 'invented_excerpt':
        cells['A']['excerpt_id'] = 'E900'
    else:
        cells['B']['excerpt_id'] = 'E1'
    client = Mock()
    client.embed.return_value = [[1.0, 0.0]] * 3
    client.generate.return_value = {'decision': 'compare', 'rows': [dict(topic='Schedule', relationship='agreement', cells=cells)]}
    with pytest.raises(IntelligenceError, match='without valid source evidence'):
        compare_sources('How did the articles describe the work?', articles, 'chat', 'embed', client)


def test_comparison_treats_one_cited_article_as_a_single_source_detail():
    articles = [article(1, text='Work is planned for May.'), article(2, text='The budget is unchanged.')]
    client = Mock()
    client.embed.return_value = [[1.0, 0.0]] * 3
    client.generate.return_value = {'decision': 'compare', 'rows': [dict(topic='Work timing', relationship='agreement',
        cells={'A': dict(excerpt_id='E1', statement='Work is planned for May.')})]}
    result = compare_sources('When is the work planned?', articles, 'chat', 'embed', client)
    assert result['comparison']['rows'][0]['relationship'] == 'single_source'


def test_comparison_distinguishes_forecast_from_measured_outcome():
    articles = [article(1, text='The October forecast was 18% incremental reach.'),
                article(2, text='The November study measured 11% incremental reach.')]
    client = Mock()
    client.embed.return_value = [[1.0, 0.0]] * 3
    client.generate.return_value = {'decision': 'compare', 'rows': [dict(topic='Incremental reach', relationship='potential_difference', cells={
        'A': dict(excerpt_id='E1', statement='The October forecast was 18%.'),
        'B': dict(excerpt_id='E2', statement='The November study measured 11%.'),
    })]}
    result = compare_sources('How did reach compare with the forecast?', articles, 'chat', 'embed', client)
    assert result['comparison']['rows'][0]['relationship'] == 'different_scope'


@pytest.mark.parametrize(('statement', 'exact_only'), [
    ('The report measured 11 percent in September 2026.', False),
    ('The report measured 18% in September 2026.', True),
    ('The report measured 11 percentage points in September 2026.', True),
    ('The report measured 11% in October 2026.', True),
])
def test_comparison_shows_the_cited_excerpt_when_a_numeric_detail_changes(statement, exact_only):
    quote = 'The report measured 11% in September 2026.'
    articles = [article(1, text=quote), article(2, text='The original plan has no completion figure.')]
    client = Mock()
    client.embed.return_value = [[1.0, 0.0]] * 3
    client.generate.return_value = {'decision': 'compare', 'rows': [dict(topic='Measured reach', relationship='single_source', cells={
        'A': dict(excerpt_id='E1', statement=statement),
    })]}
    result = compare_sources('What reach did the report measure?', articles, 'chat', 'embed', client)
    cell = result['comparison']['rows'][0]['cells'][0]
    assert cell.get('exact_excerpt_only', False) is exact_only
    assert cell['statement'] == (quote if exact_only else statement)
    assert ('generated statement added or changed a numeric detail' in research_exports(result)[0]) is exact_only


def test_comparison_keeps_evidence_from_each_selected_article():
    articles = [article(1, text=' '.join(['Relevant details.'] * 400)), article(2, text='A second report.')]
    count = sum(len(article_passages(source)) for source in articles)
    client = Mock()
    client.embed.return_value = [[1.0, 0.0]] * (count + 1)
    client.generate.return_value = {'decision': 'insufficient_evidence', 'rows': [dict(topic='Related background',
        relationship='single_source', cells={'A': dict(excerpt_id='E1', statement='Relevant details.')})]}
    result = compare_sources('What happened?', articles, 'chat', 'embed', client)
    assert [p['article_id'] for p in result['passages']] == [articles[0]['id']] * 3 + [articles[1]['id']]
    assert result['comparison']['rows'] == []
    assert 'did not support a comparison' in research_exports(result)[0]
