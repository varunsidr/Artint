import json
from pathlib import Path
from unittest.mock import Mock

import pytest

from app.research_export import research_exports
from app.source_comparison import compare_sources
from scripts.research_eval.ai_review import RUBRIC, _grade, _review_queue, ai_review, calibrate_ai_review
from scripts.research_eval.contracts import EvaluationError, write_json
from scripts.research_eval.review import prepare_review, review_summary
from scripts.research_eval.runner import run
from tests.test_library_storage import article


FIXTURE = Path(__file__).parent / 'fixtures/research/synthetic-v1.json'


class Judge:
    def __init__(self, *, bad_evidence=False, changed=False):
        self.calls = []
        self.bad_evidence = bad_evidence
        self.changed = changed
        self.observations = 0

    def identity(self, names):
        self.observations += 1
        observed = 'b' if self.changed and self.observations > 1 else 'a'
        return dict(models={names[0]: dict(digest=observed * 64)}, runtime_version='0.40.15')

    def generate(self, model, prompt, schema):
        item = json.loads(prompt.removeprefix(RUBRIC))
        self.calls.append(item)
        claims = {}
        for claim in item['claims']:
            evidence = ['E9999'] if self.bad_evidence else claim['cited_excerpt_ids'][:1]
            claims[claim['key']] = dict(units=[dict(text=claim['text'][:500],
                verdict='supported', evidence_ids=evidence, reason='Fixture quote')])
        return dict(claims=claims, covered_fact_ids=[fact['id'] for fact in item['expected_facts']],
                    relevance='direct', relationship_verdict='supported' if item['relationship'] else 'not_applicable')


@pytest.fixture
def frozen_answers(tmp_path):
    folder = tmp_path / 'answers'
    run(FIXTURE, folder, mode='answers', case_ids=['alder-1', 'alder-3'])
    return folder


def test_ai_review_is_blind_bound_and_separate_from_human_labels(frozen_answers, tmp_path):
    output = tmp_path / 'ai'
    judge = Judge()
    report = ai_review(output, 'judge', run=frozen_answers, case_ids=['alder-1'], client=judge)
    [row] = report['judgments']
    assert report['review_kind'] == 'ai' and report['human_labels_created'] == 0
    assert row['claims'][0]['units'][0]['evidence'][0]['text']
    assert judge.calls[0].keys() == {'question', 'topic', 'relationship', 'expected_facts', 'claims', 'excerpts'}
    assert report['review_queue'][0]['reasons'] == ['random_control']
    assert (output / 'judgments.jsonl').is_file()
    with pytest.raises(EvaluationError, match='schema validation'):
        review_summary(frozen_answers, output / 'ai-review.json')
    with pytest.raises(EvaluationError, match='new output directory'):
        ai_review(output, 'judge', run=frozen_answers, client=Judge())


def test_judge_errors_and_model_drift_are_explicit(frozen_answers, tmp_path):
    damaged = ai_review(tmp_path / 'bad', 'judge', run=frozen_answers, case_ids=['alder-1'], client=Judge(bad_evidence=True))
    assert damaged['status'] == 'partial' and damaged['status_counts'] == {'judge_error': 1}
    assert damaged['judgments'][0]['claims'] == []
    drift = ai_review(tmp_path / 'drift', 'judge', run=frozen_answers, case_ids=['alder-1'], client=Judge(changed=True))
    assert drift['status'] == 'invalid'


def test_dropped_qualifier_queues_a_claim_rated_supported():
    quoted = 'Grid connections can take up to seven years in congested markets.'
    original = 'Grid connections for new power plants can take up to seven years in congested markets.'
    client = Mock()
    client.generate.return_value = dict(claims={'C0': dict(units=[dict(text=quoted, verdict='supported',
        evidence_ids=['E1'], reason='Fixture quote')])}, covered_fact_ids=[], relevance='direct',
        relationship_verdict='not_applicable')
    item = dict(kind='answer', question='What affects grid timing?', relationship=None, facts=[],
                claims=[dict(text=original, sources=['one:P1'])],
                excerpts={'E1': dict(passage_id='one:P1', text=quoted, start=0)})
    row = dict(_grade(client, 'judge', item), case_id='grid', repeat=1, status='graded',
               assessment='answer_returned', expected_fact_ids=[])
    [claim] = row['claims']
    assert claim['full_support'] is True
    assert claim['unchecked_wording'] == ['new', 'power', 'plants']
    assert _review_queue([row], 0)[0]['reasons'] == ['check_claim_wording']


def test_calibration_reports_false_pass_on_same_frozen_claim(frozen_answers, tmp_path):
    output = tmp_path / 'ai'
    ai_review(output, 'judge', run=frozen_answers, case_ids=['alder-1'], client=Judge())
    packet = prepare_review(frozen_answers, tmp_path / 'blank-review.json', case_ids=['alder-1'])
    blind = json.loads((tmp_path / 'blank-review.packet.json').read_text(encoding='utf-8'))
    assert len(packet['judgments']) == 2 and [row['case_id'] for row in blind['cases']] == ['alder-1']
    packet.update(review_kind='human', reviewer='Synthetic reviewer fixture', reviewed_at='2026-12-09T00:00:00+00:00')
    graded = next(row for row in packet['judgments'] if row['case_id'] == 'alder-1')
    graded.update(atomic_complete=True, decision='partial')
    graded['claims'][0]['units'][0].update(support='unsupported', citation='unsupported')
    human = tmp_path / 'human.json'
    write_json(human, packet)
    summary = calibrate_ai_review(frozen_answers, output / 'ai-review.json', human, tmp_path / 'calibration.json')
    assert summary['paired_case_runs'] == summary['paired_claims'] == 1
    assert summary['counts']['false_pass'] == 1 and summary['false_pass_fraction_of_ai_passes'] == 1
    assert summary['quality_gate'] == 'not_established'


def test_comparison_grades_only_bound_excerpts_and_rejects_self_review(tmp_path):
    articles = [article(1, text='The plan forecast 18% reach.'), article(2, text='The study measured 11% reach.')]
    generator = Mock()
    generator.embed.return_value = [[1., 0.]] * 3
    generator.generate.return_value = {'decision': 'compare', 'rows': [dict(topic='Reach', relationship='different_scope', cells={
        'A': dict(excerpt_id='E1', statement='The plan forecast 18% reach.'),
        'B': dict(excerpt_id='E2', statement='The study measured 11% reach.'),
    })]}
    compared = compare_sources('What reach did the reports give?', articles, 'fixture-generator', 'embedding', generator)
    path = tmp_path / 'comparison.json'
    path.write_text(research_exports(compared)[1], encoding='utf-8')
    judge = Judge()
    report = ai_review(tmp_path / 'comparison-review', 'judge', comparisons=[path], client=judge)
    assert report['metrics']['relationship_verdicts'] == {'supported': 1}
    assert judge.calls[0]['claims'][0]['cited_excerpt_ids'] == ['E1']
    assert judge.calls[0]['claims'][1]['cited_excerpt_ids'] == ['E2']
    with pytest.raises(EvaluationError, match='distinct'):
        ai_review(tmp_path / 'self', 'fixture-generator', comparisons=[path], client=Judge())
