# Applied AI development plan and Sol handoff

Accepted direction: 2026-11-17. This is a plan, not a record of completed AI improvements. Use it as the execution order for the next development cycle; [roadmap.md](roadmap.md) retains the detailed evaluation, storage and release contracts. Earlier dated checkpoints remain historical evidence.

## Product objective

Help a researcher understand how several sources report the same subject, inspect the supporting evidence, and keep an exportable research brief. Optimize for an applied AI portfolio and a useful local, single-user product. The main deliverable is a dependable 2-5-source research/comparison workflow, supported by measured retrieval and answer quality.

Success means that another person can complete that task, verify the output, and understand the measured benefit of the chosen AI approach. A subjective 9/10 rating is an aspiration, not an acceptance metric or promised outcome.

## Starting point

- Already delivered: article capture/library, notes, semantic passage search, cited summaries/questions, general analytics, saved research with original evidence and Markdown/JSON export, optional embedding-based topics/subtopics, local-model diagnostics and evaluation tooling.
- Current question retrieval in `app/intelligence.py` ranks passages by embedding cosine similarity. Library full-text search already exists; passage-level hybrid retrieval and reranking are still planned.
- The December 8 private development export passed validation with all 60 primary decisions and confirmed story grouping. The user reported that Copilot agreed with all 60 cases. This is an AI cross-check recorded from the user's report. Independent human review is pending.
- The 24-case synthetic live diagnostic completed retrieval and answer runs; 46 generated claims still needed human review at that checkpoint. Preserve the timetable-versus-passenger-count failure as a diagnostic, without tuning solely to it.
- The latest recorded topic-map fix has 519 local Linux/container passes plus a warm-cache browser check. That establishes behavior, not AI quality. Inspect current source/CI/deployment state before making new status claims; historical deployment receipts do not prove a service is running today.
- Existing installation, backup, saved-research and evaluation tools should be reused. Do not rebuild them as prerequisites for this cycle.

## Ordered work packages

All packages below are planned. Complete a bounded package and record its evidence before advancing. Required human judgments cannot be replaced by generated approvals.

### AI-1: reviewed baseline and failure map

Purpose: learn which failures matter before changing ranking, prompts or models.

Work:

1. Inventory the existing frozen corpora, review progress, live runs and source/configuration snapshots. Reuse the current review interface and `scripts/evaluate_research.py`; inspect its help and [evaluation guide](research-evaluation.md) before invoking commands.
2. Prepare the remaining review work with exact source excerpts, expected facts, answerability and story-family decisions. Retain the six recorded revisions and all pending/uncertain decisions. Make the next human task easy to complete using the delivered batch/quick-review tools.
3. Complete the approximately 60-case development corpus under the roadmap's review/adjudication contract, freeze it and the current pipeline identity, then run the unchanged local pipeline in isolated evaluation storage.
4. Produce a failure map separating capture problems, missing evidence, incorrect ranking, duplicate evidence, unsupported synthesis, date/unit/attribution errors and wrong abstention. Report by case type and retain individual failures.
5. Prepare a separately reviewed held-out set with story families and near-duplicates kept together. The roadmap's larger held-out target remains an expansion goal; a smaller early report must state its size and limits and cannot close that broader gate.

Acceptance:

- A versioned, human-approved development corpus and reproducible baseline report with model/configuration identity, case/claim counts, failed runs and review provenance.
- Retrieval recall@5/@10, MRR@10 and sufficient multi-source evidence coverage; human claim support and citation completeness; abstention and answer coverage; retrieval/generation latency with hardware and cold/warm boundaries. Apply the existing uncertainty and independent-review contract.
- A named set of failure categories justifying the next experiment. No claim of real-world quality from fixture scores, valid citation IDs or test counts.

While review is pending: finish the inventory, prepare/resume the existing review packet, verify report generation offline, and repair concrete review-tool defects if needed. Clearly mark the human dependency. Do not silently cross the reviewed-baseline gate or create a second evaluation framework.

### AI-2: improve evidence retrieval

Dependency: AI-1's approved baseline. Keep the baseline available for paired comparisons.

Work in separate experiments:

1. Add stable revision-aware passage identities, offsets and index/cache recipe versions. Extend passage-level lexical search and combine lexical/semantic candidates through reciprocal rank fusion. Retain explicit source scope and bounded candidate/context budgets.
2. Compare the existing semantic baseline with hybrid retrieval at equal evidence budgets. Keep generation/model settings fixed to isolate the retrieval change.
3. Measure duplicate/syndication suppression and source diversity separately. Preserve provenance and complementary evidence; never force unrelated publishers into an answer merely to increase diversity.
4. Evaluate one optional reranker only after the hybrid result. Compare hybrid with and without reranking for relevance, sufficient evidence, latency and RAM/VRAM on the actual laptop. Add a dependency/model download only when the chosen experiment needs it and its resource cost is explicit.
5. Persist reusable indexes where justified. Version cache identity by endpoint/model digest/dimensions/recipe, handle changed sources and legacy entries explicitly, and preserve saved research evidence through migrations.

Acceptance:

- A paired baseline/hybrid/hybrid-plus-reranker report (the reranker may be rejected), with the same corpus, declared budgets, failures and reproducible configuration.
- Improvement criteria and tolerated resource/regression limits recorded before candidate scoring; examine per-case and subgroup losses as well as averages. Freeze the selected candidate before held-out evaluation.
- Inspectable retrieval traces and a working baseline fallback. Changed-source invalidation, scoped retrieval and warm reuse work; unchanged passages are not re-embedded for every question.
- Integrate a candidate as the default only when the evidence justifies it. A negative experiment is a valid outcome.

### AI-3: evidence-faithful answers

Dependency: AI-1, with the selected AI-2 retrieval configuration frozen for generation comparisons.

Work:

- Improve claim-level evidence handling for names, amounts, units, reporting periods, estimates and attribution. Distinguish proposed actions from completed actions and quoted assertions from independently established facts.
- Preserve partial answers when only part of a question is supported; identify missing evidence explicitly. Treat source text as untrusted data, including instructions embedded in articles.
- Validate citation references and quoted spans structurally, then assess semantic support through human review. Structural validity alone cannot certify a claim.
- Change one generation policy at a time. A model verifier is optional and must be evaluated; do not treat its confidence or agreement with the generator as ground truth.

Acceptance:

- A paired answer report showing supported/unsupported claims, citation completeness, partial answers, correct abstention and useful answer coverage, including regressions and latency.
- Reviewed examples of numeric/date/attribution failures and their outcomes. Evaluate the general failure class, not just one known synthetic case.
- Existing saved answers remain reproducible as stored evidence; new result metadata identifies the candidate policy. Model defaults change only if a measured comparison supports that choice.

### AI-4: cross-source comparison and research brief

Dependency: baseline and the selected retrieval/answer configuration. This is the signature product feature.

Work:

1. Begin with 2-5 user-selected reports about one event or question. Automatic event grouping is not required.
2. Extract attributed claims with exact source spans, subject, quantity/unit, period and qualifiers; align only comparable claims.
3. Show a source-by-claim table: compatible statements, additional reported information, potential conflict, different measurements, not found in this saved copy, or insufficient evidence. Every populated judgment must expose its supporting text.
4. Distinguish missing coverage from disagreement, planned from completed events, and estimates from outcomes. Show capture/revision warnings and syndicated-source relationships.
5. Extend the existing saved-research and Markdown/JSON export workflow so the comparison, source selection and original evidence survive reopen and backup/restore.

Acceptance:

- One complete select -> compare -> inspect -> save -> reopen -> export flow on real reviewed examples and redistributable demo fixtures.
- A reviewed claim-alignment/relationship set, including false-conflict traps, plus measured extraction support, relationship precision/recall, abstention and correction outcomes. Apply Phase 5 of the roadmap; label the feature experimental while quality gates remain open.
- No publisher bias/truth score inferred from disagreement, and no inference that a broad topic cluster identifies the same event.

### AI-5: useful topic navigation

Dependency: the first dependable comparison workflow; prioritize demonstrated navigation problems.

- Review the current broad themes, child groups, representative articles and outliers on a frozen permitted collection.
- Add user renaming/merging where useful, retaining original algorithm assignments and edit provenance. Define how edits persist through export/reopen and how they behave after a refit.
- Improve weak labels with evidence from representative articles. Generated names are suggestions and must not imply facts unsupported by the group.
- Compare the current method with one justified alternative, such as BERTopic, using compatible article representations and the same data. Measure human coherence/usefulness, outliers, stability and resource cost.

Acceptance: people can explain and navigate the groups more successfully in recorded tasks; method/label changes have a paired report. Topic usefulness, event matching and question retrieval remain separately measured capabilities.

### AI-6: demonstrate usefulness and communicate results

Run after AI-4; findings may reprioritize AI-5. Prepare demonstration material earlier when it helps explain the workflow.

- Observe approximately five target users completing a defined research task. Record setup friction, completion, unsupported output, corrections and whether they would return. Task-time comparisons need comparable tasks and a declared procedure.
- Publish a concise results/limitations table, the failure examples that motivated changes, and a 60-90 second demo using original/licensed material. Show the complete comparison/evidence/export task.
- Explain the consequential trade-offs: local models, retrieval choices, chunk/evidence budgets, SQLite, model memory/latency and why an experiment was kept or rejected.

Acceptance: reproducible permitted artifacts and a specific account of who benefited, where they struggled and what remains unproven. A small qualitative pilot cannot establish market demand or broad performance rates.

## Implementation map and working rules

| Concern | Start here |
| --- | --- |
| Passage construction, semantic retrieval, answers | `app/intelligence.py` |
| Persistent data and migrations | `app/storage.py`, `app/library_backup.py` |
| Existing evaluation and review tooling | `scripts/evaluate_research.py`, `scripts/research_eval/`, `docs/research-evaluation.md` |
| Research session/evidence/export | `app/research_sessions.py`, `app/research_history_view.py`, `app/research_export.py` |
| Topics and navigation | `app/topic_discovery.py`, `app/topic_discovery_view.py`, `docs/topic-discovery.md` |
| Actual verification and historical checkpoints | `docs/validation.md`, `milestones.md` |

- Work from the folder containing `app/`, `README.md` and `.git`; the current workspace has a nested repository. Inspect status and applicable instructions first. Preserve unrelated user edits.
- Use one bounded package/experiment at a time. Implement once, run checks appropriate to the change, inspect the result, and record the next action. Do not repeatedly run full model batches or broad suites without a new reason.
- Use existing local models and isolated evaluation storage. Keep private sources, reviews and generated runs under ignored `output/`; never overwrite frozen results or user review progress. Preserve the personal library, PDFs, annotations and backups.
- Distinguish human-dependent work from work the agent can finish. Ask for the specific missing review decision only when necessary and continue independent authorized work. Do not claim human approval, model quality, CI success or deployment completion without the corresponding evidence.
- The user requested implementation after this plan was written. AI-1 preparation has started; proceed with the next ready package within the current request's scope and recorded dependencies. This plan does not itself authorize publishing, sending messages, changing repository metadata or deploying.
- Follow current delegation rules. A single Sol session can execute these packages; the plan does not require sub-agents or an Astra session.
- Defer broad agent automation, extra dashboards, MCP/provider breadth, model fine-tuning, automatic story grouping, public multi-user hosting and additional feeds/archival formats until evidence or user priorities justify them. Preserve useful inspectable keyword baselines.

## Resume ledger

Update this table after each completed work session. Link actual artifacts and record exact pending human work. Do not mark a package complete because its code exists.

| Package | Status on 2026-12-08 | Next action / evidence |
| --- | --- | --- |
| AI-1 baseline | Primary-reviewed development baseline complete across all 60 cases after one successful timeout retry. Independent human review and claim grading pending. | The exact export and validation receipt are `output/ai-review-20261208/completed-primary-review.json` and `completed-primary-review.receipt.json`. The confirmed map retains one NTT family for the four reports. See `output/evaluations/qwen-primary-reviewed-20261208/baseline-summary.md` for results and underlying runs. The second gold reviewer can use `output/ai-review-20261208/independent-gold-review/review.html`. Adjudicate any disagreements before making quality claims. |
| AI-2 retrieval | Experimental hybrid mode and digest-aware cache implemented | The 60-case Qwen comparison improved six-passage evidence coverage from 39/40 to 40/40. Both modes abstained on all 20 unanswerable development questions. Eight fictional live controls also matched on answer decisions. Independent claim grading and a held-out real-source comparison remain open. Local results are in `output/evaluations/hybrid-retrieval-20261209/summary.md`. |
| AI-3 answer quality | Insufficient-evidence decision, source-specific citation scope, pre-display evidence check and AI review queue implemented | The original four-case blind review is complete. The wording audit still queues supported claims when terms disappear from the graded units and cited excerpts. The new evidence check preserved the supported Ofcom answer and abstained on the missing out-of-home figure. See `output/exact-scope-20261209/summary.md` for the paired run and new forecast, audience and metric-scope tests. Independent review and broader held-out testing remain open. |
| AI-4 comparison | Experimental source-by-finding table, exact excerpt inspection, save, reopen and export implemented | Sources can be kept across filters and pages. The local Qwen checks retained a cost revision and actual opening date together, and abstained when the requested financial measure was absent. All four results survived backup and restore. See `output/source-comparison-quality-20261209-verified/summary.md`. Independent claim-alignment review and user observation remain open. |
| AI-5 topics | Initial themes/subtopics exist; improvements planned | Review usefulness after the core comparison workflow |
| AI-6 usefulness/demo | Planned | Prepare a focused demo and observe the completed task |

The earlier December 8 live diagnostic used local `qwen3:8b` and `qwen3-embedding:0.6b`. All 60 saved-source questions ran successfully with stable installed model digests. At that checkpoint, 57 references had completed primary review. Qwen returned claims for 39 of 39 answerable cases and abstained in 14 of 18 unanswerable cases among those reviewed references. The original October reference proposals also used local Qwen, followed by AI-assisted editing and primary review. Local answers, references and supporting passages are in `output/evaluations/qwen-real-source-20261208/qwen-answers.html`. Counts by review status are in `diagnostic-summary.json`.

The assistant’s preliminary review of the frozen outputs found full required-fact coverage in 26 of 39 reviewed answerable cases. Seventeen also had every returned claim fully supported. Of 202 total returned claims, 175 were fully supported, 24 partially supported and three contradicted by their citations at the whole-claim level. The four incorrect answers on reviewed unanswerable cases included 17 individually supported claims out of 20. The pending rule-breaking case explicitly acknowledged the missing outcome despite a supported flag. The per-case results and a 12-case blind review packet are under `output/evaluations/qwen-real-source-20261208/assistant-assessment/`. Independent human scoring and held-out testing remain pending.

The completed primary export arrived after this run. Its NTT AI Factories case changes the question and expected evidence and facts. The earlier results remain dated diagnostics.

The new primary-reviewed run found sufficient gold evidence in the top ten retrieval results for all 40 answerable cases. The six passages used for generation contained sufficient evidence in 39 of 40 cases. Qwen returned claims for all 40 answerable cases and abstained on 15 of 20 unanswerable cases. These are evidence-coverage and response-decision counts. The answer pass had one timeout while another model occupied the GPU. The timed-out case succeeded in a separate run with the same frozen corpus, settings and observed model identities. The baseline summary preserves both runs. Independent claim-support judgments and held-out evidence are still pending.

## Prompt to resume with Sol

> Read `docs/ai-development-plan.md` and the linked roadmap/evaluation contracts. Execute the next ready bounded work package, starting with AI-1's artifact/review inventory if the resume ledger is unchanged. Reuse delivered tools and preserve the personal library, frozen evidence and human review progress. Complete independent preparation before requesting any necessary human labels; never invent approvals or cross the reviewed-baseline gate. Do not redo completed installation work. Validate changes proportionately and update the resume ledger with files/artifacts, actual results, remaining decisions and the exact next action. Focus on applied AI quality and the cross-source research workflow. Continue within the requested package without asking for routine implementation permission.
