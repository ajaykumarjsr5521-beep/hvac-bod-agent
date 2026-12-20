# Build log

How this project reached its current state: what was tested, what broke, how it was fixed, and what is still open. All entries are from 20 December 2026.

## 1. Baseline check

- 16 offline tests and both mock demos passed.
- The README used `make` commands, but there was no Makefile. They were replaced with plain commands that work on Windows, macOS and Linux.
- The mock model never touches the real model code, so passing tests did not show that a live run would work.

## 2. Bugs found by reading and probing the code

| Problem | Fix |
|---|---|
| `design_conditions` was a free-form dictionary, which strict structured output does not accept | Replaced with a list of name/value pairs |
| Image-only PDFs passed the "no text" check because a page marker was always added, so a report could be built from nothing | Blank pages add no marker; the request now fails with a 422 error |
| The critic rejected "1,518 kW" because it looked for "1518" | Numbers are compared by value, with or without separators |
| Invalid JSON from API Gateway crashed the handler | Returns a 400 error |

## 3. Gemini support

- Gemini is the default provider. OpenAI can be selected with `LLM_PROVIDER=openai`.
- A test runs the whole pipeline through the real Gemini client library against a fake HTTP server. It showed that Gemini rejects a conversation that ends on a model message, which is how the ReAct agent asked for its final answer. The final answer is now requested in a separate user turn.
- `gemini-3.8-flash` allowed 20 free requests a day when tested, and one report needs roughly 15–25. The default is therefore `gemini-3.5-flash-lite`.

## 4. Problems only live runs showed

| Problem | Fix |
|---|---|
| Gemini numbered its section titles ("1. Project Overview"), so the critic reported all 13 sections missing and the tables were dropped | Numbering is stripped from titles |
| A 60-week plan was approved against a target it would miss | The finish date is calculated in code (`schedule.py`), shown in the report, and a missed target must be stated |
| The critic misread the new target date instruction and rejected a correct report twice | The instruction was reworded |
| Plants were called "N+1" when the remaining units could not carry the load (for example 2 x 225 TR for 412 TR) | Asking for it in the prompt was not enough, so the claim is now checked in code and sent back with feedback |
| The model reviewer wrongly rejected a valid N+1 plant (3 x 250 TR for 449 TR). The rewrite changed it to 3 x 300 TR, which had not been priced | N+1 is left to the code check, the reviewer also sees the selected system, and code rejects a report whose main plant differs from it |
| Figures appeared as "3500000.0" | Whole numbers are sent to the model without the trailing ".0" |
| A wrongly written S3 address was noticed only after the whole report had been generated (found in the AWS-mode test) | Addresses are checked before any model call |

## 5. Sample report

`docs/sample_BOD_Report.pdf` is an unedited live run of `samples/event_form.json` with `gemini-3.5-flash-lite` and Tavily search, exported from Word.

| Item | Result |
|---|---|
| Cooling load | 1,568 kW (445.8 TR) |
| Main plant | 3 x 225 TR water-cooled chillers, N+1 |
| Cost | USD 1,698,200 |
| Timeline | 48 weeks, finishing November 2027 against a Q4 2027 target |
| System check | Rejected twice for a false N+1 claim, approved on the third attempt |
| Document review | Rejected once, approved on the second attempt |

## 6. Test status

- 83 offline tests pass, and the linter is clean.
- Live runs completed from the form and from a PDF brief (a made-up hospital project with areas in square feet).
- The Docker image builds (1.1 GB on disk) and runs under the Lambda emulator on Python 3.13, using the mock model. Form and API Gateway requests returned a report, invalid requests returned 400, and a missed target date was flagged. PDF text extraction and loading of the Gemini and OpenAI clients were checked separately inside the container. Two live runs with Gemini and Tavily also completed in the container, in 98 and 134 seconds. The first exposed the changed-chiller problem above; the second ran with the fix and kept the priced plant.

## 7. Known limits

- **Results vary between runs.** The same brief has produced chilled-water and VRF systems, with costs from about USD 1.7 to 3.0 million. An engineer must review every report before it is used in a bid.
- The redundancy check covers the main cooling plant only, when its size is given in TR. The check that the report matches the priced plant has the same limits. Server room units are left to the model review.
- The finish date assumes that work starts on the day the report is made.
- Nothing has been deployed to a real AWS account. The container was tested against a local imitation of S3 and DynamoDB (`moto`), with a read-only file system and a non-root user: PDF download, report upload, usage rows, quota totals and error cases all worked, and so did one live Gemini run. IAM permissions, ECR and Lambda itself remain untested.
- `create_react_agent` is deprecated in LangGraph 1.x and will need replacing before 2.0.
