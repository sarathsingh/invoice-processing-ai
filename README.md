# Invoice processing with AI

Reads invoices with an LLM, checks them with ordinary code, and sends doubtful ones to a person.

![The app showing five processed invoices, three of them waiting for review](docs/screenshot.png)

## The idea

LLMs read messy documents well, but they can misread a number and sound sure about it.
So the model only **reads**. Code decides whether the result can be trusted, and a person handles the rest.

```mermaid
flowchart LR
    A[PDF or photo] --> B[Low-cost model reads it]
    B --> C{Code checks pass?}
    C -- yes --> D{Seen before?}
    C -- no --> E[Stronger model reads it again]
    E --> F{Code checks pass?}
    F -- yes --> D
    F -- no --> G[Person reviews]
    D -- no --> H[Approved]
    D -- yes --> G
    G --> I[Approved or rejected]
    H --> J[Excel export]
    I --> J
```

This is a fixed workflow, not an agent. The steps never change, so letting a model choose them would add cost and risk without a benefit.

## Results

Measured on 24 fictional invoices: 520 values, five suppliers, three layouts, six simulated phone photos. Ten contain a planted problem, such as a wrong total or a duplicate.

| | Low-cost model only | With a second read |
|---|---|---|
| Values read correctly | 518 of 520 | **520 of 520** |
| Planted problems caught | 10 of 10 | 10 of 10 |
| Good invoices sent to a person | 1 of 14 | **0 of 14** |
| Approved with a wrong value | 0 | 0 |
| Median reading time | 3.8 s | 5.3 s |
| Estimated model cost per 100 invoices | $0.03 | $0.24 |

**What happened:** on one blurry photo, the low-cost model misread the invoice number and the total. The total no longer matched the subtotal plus tax, so code flagged it, and the second read corrected both values.

The second read costs about seven times more per invoice here because 9 of the 24 needed it. With fewer faulty invoices, the difference would shrink.

These are from one run on a small set of invoices that I generated, so they show that the design works, not how it would perform on real invoices. Full details are in [docs/results.json](docs/results.json).

## Run it

You need Python 3.12 or later and an OpenAI or Azure OpenAI key.

```bash
python -m venv .venv
.venv\Scripts\activate          # Windows
source .venv/bin/activate       # macOS or Linux
pip install -e .
```

Copy `.env.example` to `.env`, add your key, then:

```bash
streamlit run app.py
```

Choose **Try five samples** to see it work.

To run the tests, which need no key, or repeat the measurements, which make real model calls:

```bash
pip install -e . --group dev    # needs pip 25.1 or later
pytest
python scripts/evaluate.py
```

To record model calls in [Langfuse](https://langfuse.com), run `pip install -e ".[tracing]"` and add its keys to `.env`. This sends invoice images and results to Langfuse, so consider that before using real documents.

## Design decisions

| Decision | Why | Trade-off |
|---|---|---|
| Model reads, code judges | Arithmetic and date rules are exact and testable | Rules must be written and maintained |
| Tell the model to copy errors, not fix them | A silently corrected total hides a real problem | Relies on the model following instructions |
| Cheap model first, stronger one if checks fail | Most invoices never need the expensive model | Faulty invoices cost more and take longer |
| Send page images rather than PDF text | One path handles both PDFs and photos | Uses more tokens than plain text |
| Direct API calls, no agent framework | The steps are fixed | Retries and routing are our own code |

## Known limits

- **A misread that breaks no rule can get through.** For example, a wrong invoice number with correct totals would be approved. A real system could check suppliers and purchase orders against its records.
- Assumes one tax rate, with no discounts, shipping charges or credit notes.
- Reads up to five pages and has not been tested on handwriting.
- Remembers earlier invoices to spot duplicates, but refreshing the page clears the review list.
- Has no user accounts. It is a local demo, not a production service.

## Where things are

| Path | Purpose |
|---|---|
| `app.py` | The screen |
| `src/invoice_ai/reader.py` | Model calls |
| `src/invoice_ai/checks.py` | The rules |
| `src/invoice_ai/pipeline.py` | The workflow in the diagram |
| `scripts/` | Sample generator and measurements |

All companies and invoices are fictional. Built with AI coding assistance. MIT licence.
