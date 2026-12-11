# Artint product demo

Artint is a local-first AI research workspace. This 2:50 walkthrough shows a media planner turning three connected TV campaign reports into a brief with inspectable citations. It uses the actual application and fictional campaign sources.

![Opening frame of the Artint media planning walkthrough](images/client-demo.jpg)

| Time | What the video shows |
| --- | --- |
| 0:00–0:39 | The planning problem and how Artint organizes saved sources, compares reports, and opens cited passages. |
| 0:39–1:54 | The planner selects three reports, compares forecast with measurement, inspects the evidence, asks about nationwide reach, and exports the result. |
| 1:54–2:50 | Development evaluation results, a proposed client pilot, and the roadmap. |

## The campaign example

The fictional pilot covers Mumbai and Bengaluru. The plan forecasts **18% incremental household reach**. The study measures **11%**, seven percentage points below forecast. Video completion reaches **90%**, matching its separate benchmark. The two follow-up reports cite the same study and delivery log, so the figures share the same underlying evidence. Artint returns insufficient evidence when asked for a nationwide reach figure.

To try the workflow with your own approved sources, save two to five reports about the same event. Select them under **Research → Compare sources**, ask a shared question, and check each finding against its excerpts before saving or exporting. The [operating guide](usage.md) and [local installation steps](installation.md) cover setup and model options.

## Development evaluation

The same frozen 60-case development set, local Qwen setup, answer policy, and six-passage budget were used for both retrieval modes.

| Measure | Semantic retrieval | Hybrid retrieval |
| --- | --- | --- |
| Answerable questions with sufficient evidence in six passages | 39/40 | 40/40 |
| Unanswerable questions where Artint abstained | 20/20 | 20/20 |

These figures describe evidence retrieval and abstention on the development set. Independent claim grading, held-out testing, and client outcomes remain to be measured. See the [research evaluation guide](research-evaluation.md) and the [development ledger](ai-development-plan.md#resume-ledger).

## Proposed client pilot

Start with one planning team and one recurring brief. Use the team's approved sources and compare the Artint workflow with how the team prepares that brief today. Track the time to a reviewable draft, the share of material claims a reviewer can verify, and the substantive corrections needed before sign-off.

The proposed next step is broader human-reviewed testing on planning sources. Reusable brief formats, shared workspaces, and access controls are roadmap candidates informed by pilot results.
