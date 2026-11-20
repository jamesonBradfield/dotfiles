# Evidence: the incidents each rule came from

Dated observations from real sessions on `theseus-cachy`. Rules in `SKILL.md` are only credible alongside the failure that produced them; this file keeps the audit trail out of the main skill so it loads on demand.

Load with `skill_view(name="working-with-jamie", file_path="references/evidence.md")` when someone asks why a rule exists, or when the same symptom reappears.

Two sources: the systems/cron session of 2026-11-13, and the Brokkr-4B arc (Nov 10-13, ~1,259 messages carried across the `surgeon` and `default` profiles) — user quotes below are verbatim from message rows in `~/.config/hermes/state.db`, with the row id, so any claim here is re-checkable.

## Rule: evidence must discriminate

**Message 232649 — "Well none of that proves it's from the same fine tune… Just that it came from spark."** The agent had shown that a drafter's provenance was consistent with a fine-tune. He rejected it as proof, correctly: the observation also fit the base model. Recovering from this is not more evidence of the same kind; it is naming the rival explanation and finding the observation that separates them.

**Message 232631 — "Is the drafter even meant for the model we test with?"** An audit of the test's validity, arriving before the result was believed. Same rule one level up: check that the instrument measures the question.

**Message 235887 — "Wait so is sharp spark not gaining much? Or what's the story here."** A result with no story attached reads as a contradiction; he then supplies the hypothesis to test.

## Rule: he corrects facts from his own memory, and usually wins

**Messages 231949, 232110 — "Shouldn't it be isoquant" / "Well we had iso running on vulkan…"** Two consecutive corrections of the agent's account of the KV variants on this box. The right move is to check the artifact and concede in one sentence when he is right, not to defend the earlier claim.

**Message 232266 — "Then wtf is brokkr forge? I did SO MUCH WORK FOR THAT…."** The agent's account had implied a project he built did not exist. Before contradicting his memory about his own work, search for the renamed, archived, or reverted artifact.

## Rule: status asks want state, not narrative

**Messages 232589, 232724, 235779 — "Status?" / "Is the test done?" / "We just waiting rn?"** Long runs, repeated within minutes. Each wants: current state, blocking condition, next event. A process replay loses him.

## Rule: restate the arc on demand

**Message 243067 — "what exactly are we doing right now? I'm kinda fuzzy on the journey."** After multi-hour arcs he loses the thread, and that is a signal the work was not narrated at the right altitude. The fix is three lines: origin, what was proved, what is left.

**Message 240701 — "Explain that 2m token card again in english."** Same request at smaller scale: plain English, one artefact, no jargon.

## Rule: approvals are four words

**Messages 231713, 232065, 232613, 245463, 245979, 248515 — "Continue" / "Ok go for it" / "Go for it" / "go" / "Keep going".** He authorizes a described plan tersely. Re-confirming after "Go for it" wastes the turn; asking before it is what the plan was for.

**Message 231883 — "I moved some cards. Have any critiques?"** He invites dissent on his own actions. Validation is the wrong answer; a ranked objection with an alternative is the right one.

## Rule: keep his target in view

**Message 246201 — "Agreed but not giving up 2k aggregate."** A sub-goal failed; the end goal was not renegotiated.

**Message 248769 — "No.. I want faster sharp 4b."** A direct re-aim. The previous line of work is dead at that moment, not to be reconciled.

**Message 232266 — "We don't even have grpo setup… We are juggling too many plates."** He tracks load across the fleet; naming a real overload is welcome, silently absorbing it is not.

## Rule: prefer artifacts and instruments over memory

**Message 242292 — "Archive it so its known its nit in use."** State belongs in the system, visible to the next session, not in a chat promise.

**Message 241622 — "can we programatically grab those spirals?"** When a judgement could be measured, he asks for the measuring script rather than an eyeballed count.

## Rule: fix the class of defect, not the instance

**2026-11-13 — cron: an accurate record nobody read.** `~/.config/hermes/cron/jobs.json` held four jobs. `Daily email brief` carried `last_status: error` with `failure_streak: 12` — twelve consecutive days of `[skip] gmail: no credential in keyring … all accounts failed`. The record was correct the whole time; no reader existed. Fix: `checks/service/svc-cron-failures.sh`, which emits one event on transition and grades severity by streak (`< 3` warning, `>= 3` critical).

**2026-11-13 — docs: prose copied from machine state rots in weeks.** `hermes.md` claimed "jobs, a list of 17 entries" plus five named jobs that did not exist; live `jobs.json` had four, none of them those. Every sentence was true when written. Fix: `checks/verify-inventory.py` renders generated blocks from `jobs.json` and `config.yaml`, exits 1 on drift, and runs as the first `ExecStartPre` of `systems-docs-build.service`.

**2026-11-13 — runbook: 21 days of stale publishing.** `systems-docs-build.service` had been failing at its last gate since the render gate was added: `verify-render.py` reported `no chromium in the playwright cache`, so `publish.py` never ran and `public/` still held pages dated `Oct 23 00:00`. The machine was serving a three-week-old SSOT with no error anywhere he looks. Fix: `playwright install chromium`, after which the gate immediately caught a real defect (a 358px inline `code` path in a 390px viewport → 59px document overflow), fixed by `overflow-wrap: anywhere` on inline code.

**2026-11-13 — untracked work is invisible work.** `ariadne-runbook.md` was untracked in git and absent from `NAV` in `docs-site/build.py`, so it never rendered, the link from `known-issues.md` 404'd, and `verify-links.py` failed the build for a month. Two independent invisibility mechanisms on one file.

## Rule: exit codes and status lines are not results

**2026-11-13 — Docker reported a container that did not exist.** `docker ps` showed `honcho-server-honcho-1  Up 13 hours` while `docker top` and `docker exec` failed with `NotFound: task … not found`, `docker port` was empty, and nothing listened on 8000. The metadata was stale; the process was gone. A `force-recreate` of all three containers restored `health 200`. Only a request to the port proved it.

**2026-11-13 — a systemd unit failed daily at 08:00 on a quoting bug.** `journal-prompt.service` had `ExecStart=… --name Jameson Bradfield` unquoted; systemd split it, `argparse` exited 2, `Result=exit-code` for weeks. `systemctl start` plus `Result=success` plus the written file was the proof, not the unit's existence.

## Rule: measure before recommending

**2026-11-13 — the discovery that changed the session's shape.** The ask was "organize cron, harden config, establish an SSOT". Reading live state first (`jobs.json`, the build journal, `docker ps`) turned a documentation request into three real faults: a gate that could never pass, a service dead behind a healthy status line, and a check that did not exist. None were visible from the prompt.

**2026-11-13 — a fortnightly watch labelled as a watch.** `DDR4 used-kit watch` runs every `20160m`, which is 14 days, not the hourly cadence the old doc implied. Found by reading the schedule arithmetic, not the job description.

## Rule: do not spend his compute unasked

**2026-11-13** — honcho ran three containers on a box at 28/31 GB RAM while `plugins.disabled` contained `honcho` and `context.engine` was `lcm`: a service with no consumer. Reported as a cost, not stopped unilaterally.

**2026-11-13** — a kanban research card was created `--initial-status blocked` and archived after inspection precisely so a probe cost no cloud tokens. The spawn path was proven instead from history: `research` already had 6 done cards on board `default` and 11 on `perf-mechanisms`.
