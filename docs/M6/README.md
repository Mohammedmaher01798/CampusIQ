# CampusIQ — Milestone 6: Initial System Design, Proof of Concept & Work Division

CampusIQ: The Intelligent Academic Advisor — Graduation Project 1, Zewail City (Project ID 14DSAI).

## Contents

| Path | Description |
|---|---|
| `docs/M6/CampusIQ_M6_Design_PoC.docx` | Milestone 6 deliverable, built on the official template `06-Template Milestone 6`. |
| `docs/M6/CampusIQ_M6_Design_PoC.pdf` | PDF preview of the same document. |
| `docs/design/figures/` | The 13 diagrams used in the document (Figures 1–12, including 10a and 10b), exported as PNG. |

## Document status

- Sections 1–5, 6.1, 7, 8 and 9 are complete and aligned with the final SRS (10 December 2026) and the Milestone 6 template.
- Section 6.2 (PoC results) and 6.3 (lessons learned / design impact / next steps) are filled from the executed PoC run (branch `poc/feasibility-spike`, commit `0bda6d1`): Table 6.2 rows 1, 3, 5, 6 and 7 are met; rows 2 (citation review), 4 (abstention) and 8 (answer latency) are marked Pending because they require the hosted-LLM run (no OpenAI API key on the laptop yet) and the two-member citation review.
- Section 6.4 (supervisor demonstration sign-off) is still a placeholder and must be completed after the supervisor demonstration.
- The diagram source files (PlantUML) are not in this branch yet; the exported PNG figures are under `docs/design/figures/`. PoC code and its README live on `poc/feasibility-spike` under `poc/`.

## Figures

| Figure | File | Content |
|---|---|---|
| 1 | `fig01_system_architecture.png` | System architecture (C-01–C-13) |
| 2 | `fig02_erd_postgresql_schema.png` | Entity-relationship diagram (PostgreSQL schema) |
| 3 | `fig03_use_case_diagram.png` | Use case diagram (UC-01–UC-07) |
| 4 | `fig04_sd-01_sign_in.png` | Sequence diagram SD-01 — sign-in and role access |
| 5 | `fig05_sd-02_policy_question.png` | Sequence diagram SD-02 — policy question with citations |
| 6 | `fig06_sd-03_transcript_import.png` | Sequence diagram SD-03 — transcript import and review |
| 7 | `fig07_sd-04_document_ingestion.png` | Sequence diagram SD-04 — knowledge-document ingestion |
| 8 | `fig08_sd-05_personal_question.png` | Sequence diagram SD-05 — personal advising question |
| 9 | `fig09_sd-06_past_materials.png` | Sequence diagram SD-06 — past course materials |
| 10a | `fig10a_class_diagram_identity_academics_materials_audit.png` | Class diagram — identity, academics, materials, audit |
| 10b | `fig10b_class_diagram_knowledge_assistant.png` | Class diagram — knowledge and assistant |
| 11 | `fig11_ai_pipeline.png` | AI experimental pipeline and data split |
| 12 | `fig12_gantt_chart.png` | Project Gantt chart (SP1 Week 12 → Final Defense) |

## Branch

`docs/m6-design-poc` — documentation branch, not merged into `main`.
