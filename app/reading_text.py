"""Reading-room Markdown and mappings from visible excerpts to the saved copy."""
from bisect import bisect_right

from markdown_it import MarkdownIt


INLINE_TEXT = {'text', 'code_inline'}


def reading_parser():
    return MarkdownIt('commonmark', {'html': False, 'breaks': True}).enable('table').disable('image')


def map_source_spans(text, tokens):
    line_offsets = [0]
    for line in text.splitlines(keepends=True):
        line_offsets.append(line_offsets[-1] + len(line))
    for token in tokens:
        cursor = line_offsets[token.map[0]] if token.map else 0
        limit = line_offsets[min(token.map[1], len(line_offsets) - 1)] if token.map else len(text)
        for child in token.children or []:
            if child.type not in INLINE_TEXT or not child.content:
                continue
            start = text.find(child.content, cursor, limit)
            if start >= 0:
                cursor = start + len(child.content)
                child.meta['source_span'] = (start, cursor)


def displayed_passage_span(text, quote, occurrence):
    """Locate one occurrence of copied text within a rendered Markdown block."""
    tokens = reading_parser().parse(text)
    map_source_spans(text, tokens)
    for token in tokens:
        if not token.map or not token.children:
            continue
        parts, offsets, source_starts = [], [], []
        size = 0
        for child in token.children:
            if child.type in INLINE_TEXT and child.content:
                part = child.content
            elif child.type in ('softbreak', 'hardbreak'):
                part = '\n'
            else:
                continue
            span = child.meta.get('source_span')
            parts.append(part)
            offsets.append(size)
            source_starts.append(span[0] if span else None)
            size += len(part)

        visible = ''.join(parts)
        cursor = 0
        while (start := visible.find(quote, cursor)) >= 0:
            last_char = start + len(quote) - 1
            first = bisect_right(offsets, start) - 1
            last = bisect_right(offsets, last_char) - 1
            if all(source is not None for source in source_starts[first:last + 1]):
                if occurrence == 0:
                    return (source_starts[first] + start - offsets[first],
                            source_starts[last] + last_char - offsets[last] + 1)
                occurrence -= 1
            cursor = start + 1
    return None
