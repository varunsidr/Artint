"""Research workspace with optional local models and inspectable saved evidence."""
import json
from datetime import datetime, timezone
from html import escape
from time import perf_counter

import streamlit as st

from app.intelligence import (
    ANALYSIS_VERSION, ANSWER_POLICY_VERSION, CONTEXT_POLICY_VERSION, IntelligenceError, OllamaClient, analyze_article, answer_question,
    article_passages, semantic_search,
)
from app.storage import article_fingerprint, get_article, library_filter_options, library_overview, library_page, load_articles, load_insight
from app.library_filters import build_filters, LENGTHS, PERIODS
from app.observatory_data import collections
from app.model_health import inspect_ollama, memory_share_label, observe_models, model_observation
from app.research_export import research_exports
from app.research_history_view import research_navigation, save_control
from app.source_comparison import MAX_SOURCES, MIN_SOURCES, RELATIONSHIPS, compare_sources, comparison_columns
from app.ui import display_date, empty_state, page_header, topic_chips, pagination, reset_page_if_changed, navigate, literal_markdown


@st.cache_data(ttl=30, show_spinner=False)
def _model_status(base_url):
    try:
        return OllamaClient(base_url).models(), None
    except IntelligenceError as exc:
        return [], str(exc)


def _show_claim(claim, source_labels=None):
    st.html('<div class="claim-text">' + escape(claim['text']) + '</div>'
            '<div class="claim-citations">Evidence: '
            + escape(' / '.join(source_labels.get(source, source) if source_labels
                                else source.rsplit(':', 1)[-1] for source in claim['sources'])) + '</div>')


def _show_evidence(passages, ids=None, numbered=False):
    for index, passage in enumerate(passages, 1):
        if ids is None or passage['id'] in ids:
            st.caption(passage['id'])
            label = f'{index:02} · {passage["title"]}' if numbered else passage['title']
            st.link_button(literal_markdown(label), passage['url'], icon=':material/arrow_outward:')
            st.text(passage['text'])
            st.divider()


def render_saved_insight(article, insight, key_prefix='insight'):
    st.html(topic_chips(insight['topics']))
    st.html('<div class="section-title" style="margin-top:24px">The overview</div>')
    _show_claim(insight['summary'])
    st.html('<div class="section-title">Key takeaways</div>')
    for index, point in enumerate(insight['key_points'], 1):
        st.html(f'<div class="section-note" style="margin:14px 0 3px">{index:02}</div>')
        _show_claim(point)
    if insight.get('partial', False):
        st.info(f"Partial analysis: {insight['passages_analyzed']} of {insight['total_passages']} passages were analyzed.")
    _show_generation_context(insight)
    ids = set(insight['summary']['sources'])
    ids.update(source for point in insight['key_points'] for source in point['sources'])
    with st.expander('Inspect supporting passages', icon=':material/format_quote:'):
        _show_evidence(article_passages(article), ids)
    st.caption(f"Saved {display_date(insight.get('generated_at', ''))} / {insight.get('model', 'Model unavailable')} / Check the source evidence before relying on a claim.")
    st.download_button('Export analysis', json.dumps(insight, ensure_ascii=False, indent=2),
                       file_name=f"{article['id']}_insights.json", mime='application/json',
                       key=f"{key_prefix}_download_{article['id']}", icon=':material/download:')


def _clear_article_focus():
    st.session_state.pop('research_focus_article', None)


def _focused_analysis(article_id, model, client, ready, force):
    """A reading-room handoff never inherits filters or starts a bulk job."""
    st.button('Back to research library', on_click=_clear_article_focus,
              icon=':material/arrow_back:')
    article = get_article(article_id)
    if not article:
        st.warning('This article is no longer in the library. Return to the research library to choose another source.')
        return
    st.subheader(literal_markdown(article['title']))
    st.caption('Analysis for this article only. Your library and research filters are preserved.')
    st.link_button('Original source', article['url'], icon=':material/arrow_outward:')
    insight = load_insight(article, model, ANALYSIS_VERSION)
    if st.button('Generate analysis' if not insight else 'Refresh analysis' if force else 'View saved analysis',
                 key='focused_analyze_' + article_id, type='primary', disabled=not ready):
        try:
            with st.spinner('Reading and summarizing this article...'):
                insight = analyze_article(article, model, client, force=force)
        except IntelligenceError as exc:
            st.error(str(exc))
    if insight:
        render_saved_insight(article, insight, key_prefix='focused')
    elif not ready:
        st.info('Connect your local model in Research settings below, then generate the analysis. No embedding model is needed for an article summary.')
    else:
        st.write('Ready to generate a summary and cited takeaways using ' + model + '.')
    st.button('Return to Library', on_click=navigate, args=('Library',), icon=':material/book_2:')


def _show_generation_context(result):
    generation = result.get('generation', {})
    if not isinstance(generation, dict):
        return
    if type(generation.get('context_window')) is int and generation['context_window'] in (8192, 16384):
        label = f"{generation['context_window'] // 1024}K context"
        if type(generation.get('prompt_tokens')) is int and generation['prompt_tokens'] >= 0:
            label += f" · {generation['prompt_tokens']:,} input tokens"
        if isinstance(generation.get('attempts'), list) and len(generation['attempts']) > 1:
            label += ' · expanded to fit the complete request'
        st.caption(label)


def _compute_table(rows):
    columns = ('Role', 'Model', 'Installed', 'Loaded on', 'Context tokens', 'Model memory on GPU')
    head = ''.join('<th scope="col">' + escape(key) + '</th>' for key in columns)
    body = ''.join('<tr>' + ''.join('<td>' + escape(str(row[key])) + '</td>' for key in columns) + '</tr>' for row in rows)
    return ('<div class="compute-status" tabindex="0" role="region" aria-label="Model compute status">'
            '<table aria-label="Selected model status"><thead><tr>' + head + '</tr></thead><tbody>'
            + body + '</tbody></table></div>')


def _compute_status(base_url, model, embedding_model):
    scope = (base_url, model, embedding_model)
    saved = st.session_state.get('research_compute_status')
    if saved and saved['scope'] != scope:
        st.session_state.pop('research_compute_status', None)
        saved = None
    if st.button('Check model status', key='research_check_compute', icon=':material/memory:'):
        try:
            with st.spinner('Checking model metadata...'):
                report = inspect_ollama(base_url, chat_model=model, embedding_model=embedding_model)
            saved = dict(scope=scope, report=report)
            st.session_state['research_compute_status'] = saved
        except ValueError as exc:
            saved = None
            st.session_state.pop('research_compute_status', None)
            st.warning(str(exc))
    if not saved:
        st.caption('Check installed models, runtime compatibility and loaded GPU/CPU memory. This does not load a model.')
        return
    report = saved['report']
    for issue in report['errors']:
        st.warning(issue['message'])
    rows = []
    for role, label in (('chat', 'Answer'), ('embedding', 'Search')):
        item = report['selected'][role]
        memory = item['residency'] or {}
        placement = ('Unavailable' if item['loaded'] is None else 'Not loaded' if not item['loaded']
                     else dict(gpu='GPU', cpu='CPU', mixed='CPU + GPU', unknown='Unknown').get(memory.get('placement'), 'Unknown'))
        context = memory.get('context_tokens')
        rows.append({'Role': label, 'Model': item['name'] or 'Not selected',
            'Installed': 'Unknown' if item['installed'] is None else 'Yes' if item['installed'] else 'No',
            'Loaded on': placement, 'Context tokens': f'{context:,}' if context is not None else '—',
            'Model memory on GPU': memory_share_label(memory)})
    st.html(_compute_table(rows))
    version = report['runtime_version'] or 'Unavailable'
    checked = datetime.fromisoformat(report['checked_at']).strftime('%d %b %Y, %H:%M:%S UTC')
    st.caption(f'Ollama {version} · Checked {checked}')
    st.caption('GPU percentages describe model memory, not activity or speed. Models can unload when idle. '
               'KV-cache precision is not reported by this API.')


def _render_source_comparison(comparison, passages):
    columns = comparison_columns(comparison, passages)
    titles = dict(columns)
    for group in comparison['duplicate_groups']:
        st.warning(literal_markdown('Identical saved text in ' + ', '.join(titles[source] for source in group) + '.'))
    details = comparison['source_details']
    for source, title in columns:
        if details[source]['capture_status'] == 'needs_review':
            st.warning(literal_markdown('Capture needs review for ' + title + '.'))
    if not comparison['rows']:
        st.info('The retrieved excerpts did not support a comparison.')
        return
    by_id = {passage['id']: passage for passage in passages}
    headings = ['Finding', 'Relationship']
    for source, title in columns:
        date = details[source]['published']
        headings.append(escape(title) + (f'<br><small>{escape(date)}</small>' if date else ''))
    header = ''.join(f'<th scope="col">{label}</th>' for label in headings)
    body = []
    for row in comparison['rows']:
        statements = {by_id[cell['passage_id']]['article_id']: cell['statement'] for cell in row['cells']}
        cells = [RELATIONSHIPS[row['relationship']], *(statements.get(source, 'No cited excerpt') for source in titles)]
        body.append(f'<tr><th scope="row">{escape(row["topic"])}</th>'
                    + ''.join(f'<td>{escape(value)}</td>' for value in cells) + '</tr>')
    st.html('<div class="source-comparison-table" role="region" aria-label="Source comparison" tabindex="0">'
            '<table><thead><tr>' + header + '</tr></thead><tbody>' + ''.join(body) + '</tbody></table></div>')
    st.caption('Rows compare the retrieved excerpts. An empty cell means this result found no cited excerpt for that source.')
    if any(cell.get('exact_excerpt_only') for row in comparison['rows'] for cell in row['cells']):
        st.caption('Some cells use exact excerpts because a generated statement added or changed a numeric detail.')
    for row in comparison['rows']:
        with st.expander('Inspect evidence for ' + literal_markdown(row['topic']), icon=':material/format_quote:'):
            for cell in row['cells']:
                passage = by_id[cell['passage_id']]
                st.text(cell['quote'])
                _show_evidence([passage])


def _research_answer(answer, reused=False, key_prefix='research'):
    comparison = answer.get('comparison')
    st.subheader('Source comparison' if comparison else 'Research answer' if 'supported' in answer else 'Matching passages')
    st.text(answer['question'])
    observation = answer.get('model_observation')
    if isinstance(observation, dict) and observation.get('version') == 'ollama-model-observation-v1':
        if observation.get('state') == 'changed':
            st.warning('The installed model versions changed during this run. Inspect the evidence and generate a fresh result before comparing runs.')
        elif observation.get('state') == 'unavailable':
            st.caption('Model-version observations were incomplete for this result. Its saved evidence remains available.')
    source_scope = answer.get('source_scope')
    if isinstance(source_scope, dict):
        ids = source_scope.get('searched_article_ids')
        if isinstance(ids, list):
            st.caption(f"Original scope: {len(ids):,} saved articles · {len(answer['passages'])} retrieved passages")
        models = [answer.get('model'), source_scope.get('embedding_model')]
        st.caption('Result models: ' + literal_markdown(' / '.join(dict.fromkeys(value for value in models if isinstance(value, str) and value))))
    if answer.get('supported') is False:
        st.info('The retrieved passages do not provide enough evidence to answer this question.')
    passages = answer['passages']
    if comparison:
        _render_source_comparison(comparison, passages)
    by_id = {passage['id']: passage for passage in passages}
    labels = {p['id']: f'Source {index:02}' for index, p in enumerate(passages, 1)}
    for index, claim in enumerate(answer.get('claims', []), 1):
        with st.container(border=True):
            st.html(f'<div class="answer-claim"><span>{index:02}</span><p>{escape(claim["text"])}</p></div>')
            cited = [by_id[source] for source in claim['sources'] if source in by_id]
            with st.expander(f'Inspect {len(cited)} cited {"passage" if len(cited) == 1 else "passages"}',
                             icon=':material/format_quote:'):
                for passage in cited:
                    st.caption(labels[passage['id']])
                    _show_evidence([passage])
    with st.expander('All retrieved passages', expanded='supported' not in answer and not comparison):
        _show_evidence(passages, numbered=True)
    trace = answer.get('retrieval', {})
    if isinstance(trace, dict) and all(type(trace.get(key)) is int and trace[key] >= 0
            for key in ('passages_searched', 'embeddings_reused', 'embeddings_created')):
        if trace.get('ranking') == 'hybrid':
            st.caption('Retrieval combined keyword and semantic rankings.')
        st.caption(f"{trace['passages_searched']:,} passages searched · {len(passages)} retrieved · "
                   f"{trace['embeddings_reused']:,} embeddings reused · {trace['embeddings_created']:,} created")
    _show_generation_context(answer)
    if 'elapsed_seconds' in answer:
        prefix = 'Reused the previous result for this exact question and source selection' if reused else 'Completed'
        st.caption(f"{prefix} · original run {answer['elapsed_seconds']:.1f}s. Check the cited evidence before relying on a claim.")
    try:
        brief, snapshot = research_exports(answer)
        readable, complete = st.columns(2)
        with readable:
            st.download_button('Download research brief', brief, file_name='research-brief.md',
                               mime='text/markdown', key=key_prefix + '_export_markdown', on_click='ignore', icon=':material/download:')
        with complete:
            st.download_button('Download full result', snapshot, file_name='research-result.json',
                               mime='application/json', key=key_prefix + '_export_json', on_click='ignore', icon=':material/data_object:')
    except (ValueError, TypeError):
        st.warning('This result cannot be exported completely. Check its evidence or generate a fresh result.')


def _discard_research_result():
    st.session_state.pop('ai_research', None)
    st.session_state.pop('ai_research_error', None)


def _show_research_result(scope=None, reused=False):
    failed = st.session_state.get('ai_research_error')
    if failed and failed['scope'] == scope:
        st.error(literal_markdown(failed['message']))
    research = st.session_state.get('ai_research')
    if not research:
        return
    if research['scope'] != scope or (failed and failed['scope'] == scope):
        st.info('Showing your last completed result. Its original source and model selection may differ from the current controls; the saved passages below remain unchanged.')
    _research_answer(research['result'], reused)
    save_control(research['result'])
    st.button('Clear research result', key='research_clear_result', on_click=_discard_research_result,
              help='Clear the current browser result and its exports. Saved research, articles and analyses are kept.', icon=':material/close:')


def _remove_comparison_source(article_id):
    st.session_state['research_comparison_ids'] = [ident for ident in st.session_state.get('research_comparison_ids', [])
                                                  if ident != article_id]


def _comparison_selection(selected_ids, all_matches):
    current = [] if all_matches else list(selected_ids)
    kept_ids = st.session_state.get('research_comparison_ids', [])
    articles = load_articles(kept_ids)
    available = [article['id'] for article in articles]
    if available != kept_ids:
        st.session_state['research_comparison_ids'] = available
        st.info('A source that was removed from the library was also removed from this comparison list.')
    additions = list(dict.fromkeys([*available, *current]))
    if current and st.button('Keep selected for comparison', key='research_keep_comparison',
            disabled=additions == available or len(additions) > MAX_SOURCES,
            help='Keep up to five sources here while you change library filters or pages.'):
        st.session_state['research_comparison_ids'] = additions
        st.rerun()
    if current and len(additions) > MAX_SOURCES:
        st.caption('Remove an article from the comparison list or narrow the current selection to add more.')
    if not articles:
        return current
    st.caption(f'{len(articles)} kept for comparison across filters and pages')
    for article in articles:
        title, remove = st.columns([5, 1], vertical_alignment='center')
        title.text(article['title'])
        remove.button('Remove', key=f"research_remove_comparison_{article['id']}",
                      on_click=_remove_comparison_source, args=(article['id'],), help=literal_markdown(article['title']))
    if st.button('Clear comparison list', key='research_clear_comparison'):
        st.session_state['research_comparison_ids'] = []
        st.rerun()
    return available


def _comparison_task(selected_ids, all_matches, model, embedding_model, ready, client, revision):
    st.caption('Compare two to five reports on a shared question. Experimental.')
    comparison_ids = _comparison_selection(selected_ids, all_matches)
    scope = (model, embedding_model, tuple(comparison_ids), revision, client.base_url, CONTEXT_POLICY_VERSION, 'comparison')
    eligible = MIN_SOURCES <= len(comparison_ids) <= MAX_SOURCES
    if not eligible:
        st.info('Choose two to five individual articles to compare.')
    if not ready or not embedding_model:
        st.caption('Choose an installed analysis model and search model in Research settings.')
    with st.form('source_comparison'):
        question = st.text_area('Comparison question', max_chars=2000, height=110,
                                placeholder='For example: What did each report say about the cost and timeline?')
        submitted = st.form_submit_button('Compare selected articles', type='primary',
                                          disabled=not eligible or not ready or not embedding_model)
    if not submitted:
        return scope, False
    try:
        started = perf_counter()
        articles = load_articles(comparison_ids)
        if len(articles) != len(comparison_ids):
            raise IntelligenceError('One selected article was removed. Update your selection and try again.')
        with st.spinner('Comparing the selected reports...'):
            observed_names = [model, embedding_model]
            before = observe_models(client.base_url, observed_names)
            compared = compare_sources(question, articles, model, embedding_model, client)
            compared = dict(compared, model_observation=model_observation(
                before, observe_models(client.base_url, observed_names)),
                elapsed_seconds=perf_counter() - started,
                completed_at=datetime.now(timezone.utc).isoformat(timespec='seconds'),
                source_scope=dict(selected_article_ids=comparison_ids,
                    searched_article_ids=[article['id'] for article in articles],
                    source_fingerprints={article['id']: article_fingerprint(article) for article in articles},
                    library_revision=revision, mode='Compare sources', embedding_model=embedding_model,
                    context_policy=CONTEXT_POLICY_VERSION))
        st.session_state['ai_research'] = dict(scope=scope, result=compared, action='Compare sources')
        st.session_state.pop('ai_research_error', None)
    except IntelligenceError as exc:
        st.session_state['ai_research_error'] = dict(scope=scope, message=str(exc))
    return scope, True


def render_intelligence(overview):
    page_header('Research', 'Research workspace', 'Summarize articles, ask questions, or compare the sources you choose.')
    if research_navigation():
        return
    if not overview['total']:
        empty_state('Good questions start with good sources', 'Import a few articles to begin your research.')
        _show_research_result()
        return

    # Reserve the task area first so model setup follows the user's workflow,
    # while model choices are resolved before querying saved analyses.
    workspace = st.container()
    client = OllamaClient()
    models, error = _model_status(client.base_url)
    chat_models = [name for name in models if 'embed' not in name.lower() and 'cloud' not in name.lower()]
    embedding_models = [name for name in models if 'embed' in name.lower() and 'cloud' not in name.lower()]
    with st.expander('Research settings', icon=':material/tune:'):
        controls = st.columns([2, 2, 1])
        with controls[0]:
            if chat_models:
                default = chat_models.index('qwen3:8b') if 'qwen3:8b' in chat_models else 0
                model = st.selectbox('Analysis model', chat_models, index=default)
            else:
                model = st.text_input('Analysis model', value='qwen3:8b',
                                      help='Use the model name associated with your saved analyses.')
        with controls[1]:
            embedding_model = st.selectbox('Search model', embedding_models) if embedding_models else None
            if not embedding_models:
                st.caption('No embedding model connected.')
        with controls[2]:
            if st.button('Refresh models', icon=':material/refresh:'):
                _model_status.clear()
                st.session_state.pop('research_compute_status', None)
                st.rerun()
        force = st.checkbox('Regenerate existing analyses', value=False)
        st.caption('Context adjusts between 8K and 16K to fit the request and leave room for the answer.')
        if error:
            st.warning(error)
            st.code('ollama serve', language='powershell')
        if not chat_models and not error:
            st.code('ollama pull qwen3:8b', language='powershell')
        if not embedding_models:
            st.caption('For semantic search, install an embedding model:')
            st.code('ollama pull qwen3-embedding:0.6b', language='powershell')
        if client.base_url != 'http://127.0.0.1:11434':
            st.caption('Article passages are sent to the configured model endpoint: ' + client.base_url)
        _compute_status(client.base_url, model, embedding_model)

    with workspace:
        _render_research_workspace(overview, model, embedding_model, client,
                                   not error and model in chat_models, error, force)


def _render_research_workspace(overview, model, embedding_model, client, ready, error, force):
    if model != 'qwen3:8b':
        overview = library_overview(model, ANALYSIS_VERSION)
    focus = st.session_state.get('research_focus_article')
    if focus:
        _focused_analysis(focus, model, client, ready, force)
        return
    st.write('**1. Find your articles → 2. Choose a task → 3. Check and save the result.**')
    st.caption('Article summaries explain individual sources. Questions use only the articles you explicitly select. '
               'Analytics shows collection counts and publication trends without running AI.')
    if not ready:
        st.info('Local AI is unavailable. You can still read saved summaries and saved research. '
                'Open Research settings at the bottom to connect a model.')
    st.subheader('1. Find your articles')

    collection_options = collections()
    collection_names = {row['id']: row['title'] for row in collection_options}
    if st.session_state.get('research_collection', '') not in collection_names:
        st.session_state['research_collection'] = ''
    if st.session_state.get('research_publisher', 'All publishers') not in ['All publishers', *overview['publishers']]:
        st.session_state['research_publisher'] = 'All publishers'
    collection, search = st.columns([1, 2])
    with collection:
        selected_collection = st.selectbox('Research collection', list(collection_names),
                                           format_func=collection_names.get, key='research_collection', persist_state='session')
    with search:
        query = st.text_input('Find source articles', placeholder='Enter a topic or keyword, e.g. layoffs',
                              max_chars=256, key='research_search', icon=':material/search:', persist_state='session')
    with st.expander('More source filters', icon=':material/tune:'):
        chosen_source = st.selectbox('Publisher', ['All publishers'] + overview['publishers'],
                                    key='research_publisher', persist_state='session')
        published, status, length = st.columns(3)
        with published:
            period = st.selectbox('Published', ['Any time', *PERIODS, 'Custom dates', 'Date unavailable'],
                                  key='research_published', persist_state='session')
        with status:
            chosen_status = st.selectbox('Analysis status', ['All articles', 'Analyzed', 'Needs analysis'],
                                          key='research_status', persist_state='session')
        with length:
            reading_length = st.selectbox('Reading length', list(LENGTHS), key='research_length', persist_state='session')
        start, end = None, None
        if period == 'Custom dates':
            first, last = st.columns(2)
            with first:
                start = st.date_input('Published from', value=None, format='DD/MM/YYYY',
                                      key='research_date_from', persist_state='session')
            with last:
                end = st.date_input('Published until', value=None, format='DD/MM/YYYY',
                                    key='research_date_until', persist_state='session')
        st.caption('Publisher, date, analysis status and reading length apply to every topic.')
    try:
        base = build_filters(dict(search=query, collection=selected_collection,
                                  publishers=[] if chosen_source == 'All publishers' else [chosen_source],
                                  published=period, date_from=start, date_until=end,
                                  status=chosen_status, length=reading_length))
        base.update(model=model, version=ANALYSIS_VERSION)
        options = library_filter_options(**base, retain_topics=st.session_state.get('research_topics', []),
                                         retain_tags=st.session_state.get('research_tags', []))
    except ValueError as exc:
        st.warning(str(exc))
        return
    for name in ('topics', 'tags'):
        key = 'research_' + name
        st.session_state[key] = [value for value in st.session_state.get(key, []) if value in options[name]]
    st.session_state['research_tags'] = st.session_state['research_tags'][:20]
    with st.expander('Topic filters', icon=':material/filter_alt:'):
        st.caption(f"Choices from all {options['total']:,} matching articles, including {options['analyzed']:,} with current saved analyses. They update when your search or general filters change.")
        if len(options['topics']) == 100 or len(options['tags']) == 100:
            st.caption('Up to 100 labels are shown, retaining valid selections. Narrow your search or collection to find less common labels.')
        topic, tags = st.columns(2)
        with topic:
            topics = st.multiselect('Saved analysis topics', options['topics'], key='research_topics',
                                    disabled=not options['topics'], persist_state='session',
                                    placeholder='Topics in matching articles',
                                    help='Saved labels for these sources, not topics from the rest of your library. Selecting several matches any label.')
        with tags:
            selected_tags = st.multiselect('Personal tags', list(options['tags']), format_func=options['tags'].get,
                                           max_selections=20,
                                           key='research_tags', disabled=not options['tags'], persist_state='session',
                                           placeholder='Tags in matching articles')
        if not options['topics']:
            st.caption('No saved analysis topics in this selection. Search the article text, use your tags, or generate article summaries to add labels.')
    filters = dict(base, topics=topics, tags=selected_tags)
    reset_page_if_changed('research', filters)
    result = library_page(page=st.session_state['research_page'], page_size=25, **filters)
    items = result['items']
    pagination(result, 'research')
    selection_scope = dict(filters, page=result['page'])
    if st.session_state.get('research_selection_scope') != selection_scope:
        st.session_state['research_selection_scope'] = selection_scope
        st.session_state['research_selected_ids'] = []
        st.session_state['research_all_matches'] = False
    if not items:
        empty_state('No matching sources', 'Try a different keyword, publisher, or topic.')
        comparison_scope = None
        if st.session_state.get('research_comparison_ids'):
            st.subheader('Compare sources')
            comparison_scope, _ = _comparison_task([], False, model, embedding_model, ready, client, overview['revision'])
        _show_research_result(comparison_scope)
        return

    by_id = {article['id']: article for article in items}
    if 'research_selected_ids' in st.session_state:
        st.session_state['research_selected_ids'] = [value for value in st.session_state['research_selected_ids'] if value in by_id]
    if result['total'] > 100:
        st.session_state['research_all_matches'] = False
    all_matches = st.checkbox('Include every match (up to 100 articles)',
                               disabled=result['total'] > 100, key='research_all_matches', persist_state='session',
                               help='Explicitly use all filtered matches, including articles on other pages. These are keyword/filter matches, not a guarantee of relevance.')
    selected_ids = st.multiselect('Articles to use', list(by_id),
                                  format_func=lambda value: by_id[value]['title'], key='research_selected_ids',
                                  disabled=all_matches, persist_state='session', placeholder='Choose articles about the same topic or event',
                                  help='Nothing is included in a question until you select it. Clear this selection to stop using these articles.')
    candidates = library_page(page_size=100, **filters)['items'] if all_matches else items
    research_ids = [article['id'] for article in candidates] if all_matches else selected_ids
    if research_ids:
        with st.expander(f'Review {len(research_ids)} selected articles'):
            for article in candidates:
                if article['id'] in research_ids:
                    st.text(article['title'])
            st.caption('Included because you selected these sources or chose every filtered match. '
                       'Sharing a collection does not establish a connection between stories.')
    else:
        st.caption('No articles selected for questions or batch summaries. You can still open one article summary below.')
    st.subheader('2. Choose a task')
    insights_tab, ask_tab, compare_tab = st.tabs(['Article summaries', 'Ask a question', 'Compare sources'])
    with ask_tab:
        st.write('Ask about the articles selected above. You do not need to generate their summaries first.')
        st.caption(f"This question will search {len(research_ids):,} {'article' if len(research_ids) == 1 else 'articles'} out of {overview['total']:,} in your library. Other articles are outside this answer's scope.")
        with st.form('article_question'):
            question = st.text_area('Research question', max_chars=2000, height=110,
                                    placeholder='For example: What did these reports announce, and which details do they support?')
            action = st.radio('Research mode', ['Answer with citations', 'Search passages'], horizontal=True)
            st.caption('Answer with citations writes a source-backed response. Search passages only finds original excerpts.')
            fresh = st.checkbox('Generate a fresh result', value=False,
                                help='Otherwise an identical question reuses its last result in this session, while the sources, models and mode are unchanged.')
            hybrid = st.checkbox('Hybrid retrieval (experimental)', value=False,
                                 help='Combine keyword and semantic rankings within the articles you selected.')
            submitted = st.form_submit_button('Research', type='primary', icon=':material/arrow_upward:',
                                              disabled=bool(error) or not embedding_model or not research_ids)
        ranking = 'hybrid' if hybrid else 'semantic'
        scope = (model, embedding_model, tuple(research_ids), overview['revision'], client.base_url,
                 CONTEXT_POLICY_VERSION, ranking, ANSWER_POLICY_VERSION if action == 'Answer with citations' else None)
        if not research_ids:
            st.info('Choose articles above before asking a question. Unselected articles will not be searched.')
        if not embedding_model or error:
            st.caption('Saved summaries remain available in Article summaries. Connect a model in Research settings below to ask a new question.')
        reused = False
        if submitted:
            previous = st.session_state.get('ai_research')
            reused = bool(not fresh and previous and previous['scope'] == scope
                          and previous.get('action') == action
                          and previous['result']['question'] == question.strip())
        if submitted and not reused:
            try:
                if not research_ids:
                    raise IntelligenceError('Choose at least one article before asking a question.')
                if action == 'Answer with citations' and not ready:
                    raise IntelligenceError('Choose an installed analysis model in Research settings.')
                started = perf_counter()
                selected_articles = load_articles(research_ids)
                with st.spinner('Reading the relevant passages...'):
                    observed_names = [embedding_model] if action == 'Search passages' else [model, embedding_model]
                    before_models = observe_models(client.base_url, observed_names)
                    if action == 'Search passages':
                        trace = {}
                        answer = dict(question=question.strip(), model=embedding_model, passages=semantic_search(
                            question, selected_articles, embedding_model, client, stats=trace, ranking=ranking), retrieval=trace)
                    else:
                        answer = answer_question(question, selected_articles, model, embedding_model, client, ranking=ranking)
                    answer = dict(answer, model_observation=model_observation(
                        before_models, observe_models(client.base_url, observed_names)))
                    answer = dict(answer, elapsed_seconds=perf_counter() - started,
                        completed_at=datetime.now(timezone.utc).isoformat(timespec='seconds'),
                        source_scope=dict(selected_article_ids=list(research_ids),
                            searched_article_ids=[article['id'] for article in selected_articles],
                            source_fingerprints={article['id']: article_fingerprint(article) for article in selected_articles},
                            library_revision=overview['revision'], mode=action, embedding_model=embedding_model,
                            context_policy=CONTEXT_POLICY_VERSION if action == 'Answer with citations' else None))
                    st.session_state['ai_research'] = dict(scope=scope, result=answer, action=action)
                    st.session_state.pop('ai_research_error', None)
            except IntelligenceError as exc:
                st.session_state['ai_research_error'] = dict(scope=scope, message=str(exc))
        elif submitted and reused:
            st.session_state.pop('ai_research_error', None)

    with compare_tab:
        comparison_scope, compare_submitted = _comparison_task(
            selected_ids, all_matches, model, embedding_model, ready, client, overview['revision'])

    with insights_tab:
        heading, analyze = st.columns([3, 1], vertical_alignment='center')
        with heading:
            st.html('<div class="section-title" style="margin-top:20px">Article summaries</div>'
                    '<div class="section-note">Get a summary, key takeaways and cited passages for each article. '
                    'This does not compare publishers or find a connection between different stories.</div>')
        with analyze:
            if st.button('Summarize selected articles', key='research_summarize_selected', type='primary',
                         disabled=not ready or not research_ids or len(research_ids) > 25, width='stretch'):
                targets = [article for article in candidates if article['id'] in research_ids and (force or not article['insight'])]
                if not targets:
                    st.info('Every selected article already has a current summary.')
                else:
                    progress = st.progress(0, text='Preparing analysis...')
                    for index, article in enumerate(targets, 1):
                        try:
                            full = get_article(article['id'])
                            if full:
                                analyze_article(full, model, client, force=force)
                        except IntelligenceError as exc:
                            st.error(f"{article['title']}: {exc}")
                        progress.progress(index / len(targets), text=f'Processed {index} of {len(targets)} articles')
                    st.rerun()
        st.caption('For several summaries, select up to 25 articles above. To read or summarize just one, choose it below.')
        summary_items = [article for article in candidates if article['id'] in research_ids] if research_ids else items
        by_id = {article['id']: article for article in summary_items}
        chosen = st.selectbox('Article', list(by_id), format_func=lambda value: by_id[value]['title'])
        article = get_article(chosen)
        if article:
            insight = load_insight(article, model, ANALYSIS_VERSION)
            if st.button('Summarize this article', key=f'analyze_{chosen}', disabled=not ready):
                try:
                    with st.spinner('Reading and summarizing...'):
                        analyze_article(article, model, client, force=force)
                    st.rerun()
                except IntelligenceError as exc:
                    st.error(str(exc))
            if insight:
                render_saved_insight(article, insight)
            else:
                empty_state('No summary saved for this article',
                            'Choose Summarize this article to generate one.' if ready else 'Connect a local model in Research settings below to generate a summary.')

    active = st.session_state.get('ai_research', {})
    failure = st.session_state.get('ai_research_error', {})
    if compare_submitted or (not submitted and (active.get('action') == 'Compare sources'
            or failure.get('scope', (None,))[-1] == 'comparison')):
        scope = comparison_scope
    _show_research_result(scope, reused)
