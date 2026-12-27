# TradeFlow: prompts for Claude Code

One block = one new session. Start in the repo folder. Use plan mode for sessions 0, 3, 5 and 8.

## Session 0: put the documents in place
```text
Read CLAUDE.md, docs/PRD-v6.md and docs/superpowers/plans/2026-12-23-tradeflow-v6.md completely.
Then check findings F1 to F15 in the PRD against the current code. For each one, reply with: still true, changed, or wrong, and the file and line.
Do not change code yet. End with the riskiest assumption in the plan and what you would check first.
```

## Session 1: tasks 1 and 2
```text
Use superpowers:executing-plans for Task 1 and Task 2 of docs/superpowers/plans/2026-12-23-tradeflow-v6.md. Use /ponytail full.
Create branch v6/01-baseline. Write the failing tests first.
Do not start Docker images for OCR or vLLM. Do not rewrite git history.
Stop after Task 2. Before you say it is done, use superpowers:verification-before-completion and paste the test output. Then open a pull request.
```

## Session 2: task 3
```text
Use superpowers:executing-plans for Task 3 only. Load the postgres-patterns and database-migrations skills.
Branch v6/02-postgres. Run the job tests against a real PostgreSQL container, not SQLite and not a mock.
Show me the test where a worker dies while holding a job. Stop after Task 3 and open a pull request.
```

## Session 3: tasks 4 and 5
```text
Use superpowers:executing-plans for Task 4, then Task 5. Load fastapi-patterns.
Branch v6/03-extraction. Before deleting packages/agents, list every function worth keeping and wait for my yes.
The local mode must pass the "no outside connection" test. Stop after Task 5 and open a pull request.
```

## Session 4: task 6
```text
Use superpowers:executing-plans for Task 6. Load customs-trade-compliance for context, but confirm every Indonesian format on the tax or customs office's own site and add the link to docs/DECISIONS.md.
Branch v6/04-rules. If a source does not confirm a rule, leave the rule as it is and tell me.
```

## Session 5: task 7
```text
Use superpowers:executing-plans for Task 7. Load security-review.
Branch v6/05-review. Show me the approval data model before you write code.
After the tests pass, run a security review of sign-in, sessions, company access and file download. Fix what is real, and list what you chose not to fix.
```

## Session 6: tasks 8 and 9
```text
Use superpowers:executing-plans for Task 8 and Task 9. Branch v6/06-submit.
Prove with a test that the simulator receives the approved values, not defaults. Then run /ponytail-review on the whole branch and apply the deletions you agree with.
```

## Session 7: task 10
```text
Use superpowers:executing-plans for Task 10. Load nextjs-turbopack and e2e-testing. Use the chrome-devtools MCP to check the real pages.
Branch v6/07-web. Test sign-in, upload, review by keyboard only, approve, submit and history at 390 px and 1440 px. Save screenshots in docs/evidence/.
List every number on screen and the query it comes from.
```

## Session 8a: prepare task 11
```text
Use superpowers:executing-plans for Task 11, only the steps that need no GPU and no labels. Load mle-workflow and eval-harness. Branch v6/08-eval.
Read finetune/PANDUAN-FINETUNE.md and finetune/HASIL-CEK-V1.md first. Run finetune/test_kit.py.
Generate 30 documents with make_data.py and look at them. List what real shipping documents have that these do not, and propose at most three improvements. Wait for my yes before changing the generator.
You must not write or edit the test labels. I label them by hand.
```

## Session 8b: after each Kaggle run
```text
Read finetune/PANDUAN-FINETUNE.md and finetune/EXPERIMENTS.md. Here are summary.json and the result files from my last Kaggle run: <file paths>.
Run score.py yourself. Show the 10 worst documents with the picture, the label and the raw answer, and group the errors by cause.
Then recommend one thing: stop, or change exactly one setting, with the reason. Do not look at the test set until I say the settings are final.
```

## Session 9: task 12
```text
Use superpowers:executing-plans for Task 12. Load docker-patterns and deployment-patterns.
Ask me for the VPS details you need, but never for a password or key in chat. Tell me which file on the server I should put each secret in.
Check that every number in README.md has a file in eval/results or docs/evidence.
```

## Final review (new session)
```text
You did not write this code. Review main against docs/PRD-v6.md, R1 to R13.
For each requirement: pass or fail, with the test or command that proves it. Try to break the approval and submission flow.
Use superpowers:requesting-code-review, or /review from gstack if it is installed. Report only problems you can reproduce.
```
