\# SmartScheduler



A multi-stage system for fair and constraint-aware hospital shift scheduling. It combines the natural language reasoning capabilities of a Large Language Model (for understanding worker preferences) with symbolic verification and constraint programming (CP-SAT / OR-Tools).



The system generates schedules that satisfy all legal requirements while equitably distributing satisfaction among workers, utilizing a max-min (leximin) fairness criterion. It covers two scenarios: 

\- \*\*Case A:\*\* Homogeneous workers.

\- \*\*Case B:\*\* Standard + Specialized workers.



The architecture follows the four stages outlined in the project specifications: \*\*Preferences Definition → Schedule Drafting → Schedule Verification → Schedule Refinement\*\*, featuring an iterative refinement loop between stages 3 and 4.



\## Requirements \& Setup



Install the required Python dependencies:



```bash

pip install -U ortools langgraph langchain\_ollama typing\_extensions pydantic langchain\_core

```



To extract preferences using the actual LLM, you need to have Ollama running locally with the `llama3.2` model:



```bash

ollama pull llama3.2

```



\*Note: The system also works without Ollama by automatically falling back to a deterministic extractor ("finto" mock backend), ensuring the pipeline always runs successfully.\*



\## Repository Structure



\### Symbolic Level (No LLM)

\- `core.py` — The CP-SAT model containing all hard constraints (H1-H7) for both Cases A and B.

\- `verifier.py` — Independent verifier checking the legal validity of the schedule.

\- `preferences.py` — Data structures for preferences and the \[0,1] satisfaction model.

\- `fairness.py` — Max-min and leximin fairness optimization for Cases A and B.



\### LLM Level \& Orchestration

\- `llm\_preferences.py` — Stage 1: NL preferences extraction → structured data (LLM or mock backend).

\- `smartscheduler.py` — End-to-end linear pipeline (computational core).

\- `smartscheduler\_graph.py` — LangGraph orchestration implementing the 4-stage agentic workflow.



\### OR-Tools `cp\_model` Generation (Deliverables)

\- `cp\_model\_generator.py` — Deterministic generator that writes a valid partial OR-Tools `cp\_model` encoding preferences as objective satisfaction terms. This version is deterministic and always valid.

\- `llm\_codegen.py` — Strict adherence to the prompt specifications: the LLM natively generates the OR-Tools code snippet, paired with an AST-based syntactic validation step to catch errors.

\- `cp\_model\_preferenze\_caso\_A.py` / `cp\_model\_preferenze\_caso\_B.py` — Pre-generated examples of the partial `cp\_model` for each case.



\### Data \& Outputs

\- `input\_caso\_A.txt`, `input\_caso\_B.txt` — Natural language preferences (fully editable).

\- `output\_grafo\_caso\_\*.txt` — Final schedules generated via the LangGraph orchestration.

\- `output\_schedule\_caso\_\*.txt` — Final schedules generated via the linear pipeline.



\*Note: Both execution styles share the exact same fairness profile (the same guaranteed minimum satisfaction score), confirming that both versions accurately apply identical equity criteria.\*



\### Documentation

\- `Relazione\_progetto.pdf` — Comprehensive project report detailing design choices and results.

\- `README.md` — This file.



\---



\## Requirements Mapping



| Project Requirement | Implementation File(s) |

| :--- | :--- |

| \*\*Stage 1 — Preferences Definition\*\* (LLM reads NL) | `llm\_preferences.py`, `preferences.py` |

| \*\*LLM produces OR-Tools `cp\_model`\*\* | `llm\_codegen.py` (LLM) / `cp\_model\_generator.py` (Deterministic) |

| \*\*Stage 2 — Schedule Drafting\*\* (Hard constraints) | `core.py` + initial step in `fairness.py` |

| \*\*Stage 3 — Verification\*\* (Legality + least satisfied worker) | `verifier.py`, `fairness.py` |

| \*\*Stage 4 — Refinement\*\* (Fairness loop, leximin) | `fairness.py`, loop inside `smartscheduler\_graph.py` |

| \*\*Deliverables:\*\* Partial `cp\_model` + final schedule | `cp\_model\_preferenze\_caso\_\*.py`, `output\_\*.txt` |

| \*\*Case A\*\* (13 homogeneous, >=2/shift) \& \*\*Case B\*\* (13+7) | `core.py` (`caso` parameters) |



\---



\## How to Run



\### 1. Agentic System (4 Stages, LangGraph)

This is the complete version fully compliant with the project specifications:



```bash

python smartscheduler\_graph.py A ollama     # Case A using the LLM

python smartscheduler\_graph.py B ollama     # Case B using the LLM

python smartscheduler\_graph.py A finto      # Case A using the fallback backend (No Ollama needed)

```



\### 2. Linear Pipeline (Computational Core)

A faster execution path ideal for quick mathematical and schedule testing:



```bash

python smartscheduler.py A ollama

python smartscheduler.py B ollama

```



\### 3. Standalone Modules (For individual unit verification)



```bash

python core.py                  # Builds and solves the core model (Cases A \& B)

python verifier.py              # Legality verification + negative tests

python fairness.py              # Leximin execution on both cases

python cp\_model\_generator.py    # Generates partial OR-Tools cp\_model from preferences

```



\---



\## Modifying Preferences



Worker preferences are stored in `input\_caso\_A.txt` and `input\_caso\_B.txt`. Each active line represents a worker using the following structured format: 



```text

ID;NAME;NATURAL\_LANGUAGE\_PHRASE

```



To change the preferences, simply modify the text files and rerun the scripts—there is no need to touch the underlying Python code.



\---



\## Execution Frameworks: Linear vs. Graph



`smartscheduler.py` (linear) and `smartscheduler\_graph.py` (LangGraph) guarantee the exact same fairness profile. They use the same optimization engine (leximin) on identical inputs, yielding the same guaranteed minimum satisfaction for workers. 



\- The \*\*Graph version\*\* organizes the execution flow strictly into the 4 requested stages (Preferences → Drafting → Verification → Refinement) with an explicit state, conditional loop, and semantic feedback.

\- The \*\*Linear version\*\* acts as the direct underlying computational core.



Because leximin optimization can yield multiple distinct schedules that share the exact same lexicographic satisfaction vector, the two executions might select structurally different shift assignments while remaining equally optimal under the fairness criteria. This equivalence of criteria confirms that the graph orchestration is a correct reorganization of the same underlying system.



\---



\## Architectural Choices on Code Generation



The prompt envisions an LLM writing the Python file containing the OR-Tools specification of the preferences. This system provides two separate avenues to solve this requirement:

1\. `llm\_codegen.py` follows the prompt literally: the LLM generates the OR-Tools code snippet, and a strict syntactic validation step ensures it is correct and only uses allowed variables.

2\. `cp\_model\_generator.py` provides a deterministic approach: the LLM extracts the structured preferences, and a deterministic generator produces the valid OR-Tools code. 



\*\*Crucially, in both approaches, hard (legal) constraints are NEVER generated by the LLM.\*\* They remain strictly inside `core.py` because a system's legality must never depend on the potential hallucinations of an AI model. This strict separation guarantees maximum system robustness.



\---



\## Domain Parameters



\- \*\*Horizon:\*\* December 7, 2026 – January 6, 2027 (31 days).

\- \*\*Shifts:\*\* Morning (8-14, 6h), Afternoon (14-20, 6h), Night (20-8, 12h).

\- \*\*Workload:\*\* Night shifts count as a double shift (2) for both hours and monthly quota calculation.

\- \*\*Hard Constraints:\*\* Max 36h/week, exactly 25 shifts/month, max 1 shift/day, no consecutive shifts (0 hours rest between shifts), exactly 2 free days after a night shift, and at least 1 rest day per week.

