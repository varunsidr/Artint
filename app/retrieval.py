"""Keyword and rank-fusion retrieval over the selected passages."""
from collections import defaultdict
from contextlib import closing
import re
import sqlite3


RETRIEVAL_MODES = ('semantic', 'hybrid')
_STOP_WORDS = frozenset('a an the and or of in on to for is are was were be by it its as at from what which '
                        'how who when did does do with this that their has have much many'.split())


def query_words(text):
    return [word for word in re.findall(r'[^\W_]+', text.lower()) if word not in _STOP_WORDS]


def keyword_ranks(question, passages, limit):
    words = dict.fromkeys(query_words(question))
    if not words:
        return []
    # Quoted tokens and a bound parameter keep question text out of the FTS grammar.
    match = ' OR '.join(f'"{word}"' for word in words)
    with closing(sqlite3.connect(':memory:')) as index:
        index.execute('CREATE VIRTUAL TABLE passages USING fts5(id UNINDEXED, title, body)')
        index.executemany('INSERT INTO passages VALUES (?, ?, ?)',
                          ((p['id'], p['title'], p['text']) for p in passages))
        return [row[0] for row in index.execute('''
            SELECT id FROM passages WHERE passages MATCH ?
            ORDER BY bm25(passages, 0, 0.25, 1.0), rowid LIMIT ?
        ''', (match, limit))]


def hybrid_ranking(question, passages, dense, limit):
    depth = max(10, limit)
    lexical = keyword_ranks(question, passages, depth)
    dense_ranks = {p['id']: rank for rank, p in enumerate(dense[:depth], 1)}
    scores = defaultdict(float)
    for ranking in (dense_ranks, lexical):
        for rank, passage_id in enumerate(ranking, 1):
            scores[passage_id] += 1 / (60 + rank)
    order = sorted(scores, key=lambda ident: (-scores[ident], dense_ranks.get(ident, depth + 1), ident))
    by_id = {p['id']: p for p in dense}
    return [dict(by_id[ident], score=scores[ident]) for ident in order[:limit]]
