# DAEMON evals on Kaggle

Two routes. **Kaggle Benchmarks is the primary route** — it is the
only way to spend the AI $ quota on frontier models. The CPU notebook
script is a secondary option for running the same comparison with
your own key.

> **Not run live here.** No Kaggle credentials were available to this
> agent, so nothing in this folder has executed on Kaggle infra. The
> task file was syntax-checked (`python -m py_compile`) and its SDK
> usage was verified against the installed `kaggle-benchmarks` 0.6.3
> wheel; the comparison logic it calls was verified locally with the
> demo provider (see below). Run the commands yourself to execute it.

## Quota (Adnan's, from his screenshot 2026-11-30 09:29 EST)

| Quota | Used / total |
| --- | --- |
| GPU | 27h 30m / 30h |
| TPU | 19h 29m / 20h |
| AI Daily | $10.00 / $10.00 |
| AI Monthly | $100.00 / $100.00 |

- **AI quota applies to Kaggle Benchmarks only.** It buys inference
  on frontier models (Google, Anthropic, DeepSeek, Qwen, …) through
  the Model Proxy. It is NOT a general API key — you cannot paste it
  into a CLI or Cursor.
- **GPU/TPU hours are separate** from the AI $ quota.
  `kaggle quota` = accelerator hours; `kaggle b quota` = AI $ spend.
- **CPU vs GPU:** DAEMON evals are CPU work that calls a model API —
  run them on CPU. GPU only matters if you run an open model locally
  on the T4s (not what this folder does). A CPU notebook is enough:
  4 cores / ~30GB RAM / 20GB disk, 12h sessions; GPU quota is
  ~30h/week (T4 x2), resets Saturday 00:00 UTC, phone-verified
  account, no card.

## Primary route: Kaggle Benchmarks

Prerequisite: the `eval-hardening` branch must be **pushed** first
(or point `DAEMON_REPO`/`DAEMON_REF` at a pushed ref) — the task file
is uploaded alone and clones the repo at run time.

```bash
# 1. One-time setup (local machine)
pip install kaggle
kaggle b auth            # short-lived Model Proxy token
kaggle b init -y         # scaffolds .env + example_task.py

# 2. Upload the task file
kaggle b t push kaggle/tasks/daemon_head_to_head.py

# 3. Run it on a model (-m sets the model; LLM_DEFAULT inside the run)
kaggle b t run -m anthropic/claude-sonnet-4-5

# 4. Follow up / fetch the comparison JSON
kaggle b t status
kaggle b t log
kaggle b t download
kaggle b quota            # AI $ spend — check before and after
kaggle b t models         # full model catalog (only via infra runs)
```

What runs: the task clones the repo, stores a `custom#kaggle`
profile pointing DAEMON at the Model Proxy as an OpenAI-compatible
endpoint (`$MODEL_PROXY_URL/openapi`, key from `$MODEL_PROXY_API_KEY`
— verified from the `kaggle-benchmarks` 0.6.3 SDK source, where the
proxy's OpenAI client uses exactly that base URL), then runs
`python -m daemon.compare --target custom#kaggle=<model>` over the
P0-2 real coding suite and writes
`daemon-comparison-<model>.json` (download it with `kaggle b t download`).

Cost guard: the task defaults to the **first 3 tasks only** and caps
every completion at `max_completion_tokens=2048`. Rough estimate, not
a guarantee (prices vary by model): ~$0.35 for the 3-task default,
~$2.60 for the full 22-task suite at ~$3/MTok in / ~$15/MTok out.
Run the full suite with `DAEMON_TASKS=all` in the run environment —
the task file reads it from `os.environ` (how your `kaggle b`
version forwards env vars to a run is its own setting; if it does
not forward them, edit `DEFAULT_TASK_IDS` in the task file before
pushing). The local proxy token
(`kaggle b auth`) only reaches a small allow-list of models; the full
catalog is reachable only by running on Kaggle infra via
`kaggle b t run`.

If the proxy env vars are ever absent inside a run, the task does not
fake the daemon configs: it records them as `not_run` with the reason
and runs only the `bare` config through `kbench.llm.prompt`. See the
task file header for the full design note.

## Secondary route: CPU notebook/script (your own key)

`run_on_kaggle_cpu.py` installs DAEMON in a Kaggle notebook (CPU) and
runs the same comparison with a real provider key stored as a Kaggle
secret. Use it only if Benchmarks cannot run for some reason — it
spends your own key, not the AI $ quota, and the Benchmarks route
above is the one to prefer.

```bash
# In a Kaggle notebook (CPU), with a secret named e.g. OPENAI_API_KEY:
python run_on_kaggle_cpu.py --provider openai --key-env OPENAI_API_KEY \
    --model gpt-5-mini --tasks all
```

## Local verification done here (no key, no Kaggle)

```bash
python -m py_compile kaggle/tasks/daemon_head_to_head.py kaggle/run_on_kaggle_cpu.py
python -m daemon.compare --target demo=demo-scripted \
    --tasks daemon/evals/demo_tasks.json --report /tmp/c.json
```

The demo run proves the comparison JSON shape (rails-on 1/1 with
verification fired, rails-off 1/1 with verification off, bare 0/1).
It does not prove anything about Kaggle infra — that part is
unexecuted until someone with Kaggle access runs the commands above.
```

## Files

- `tasks/daemon_head_to_head.py` — the kbench task (primary route).
- `run_on_kaggle_cpu.py` — secondary CPU script (own key).
- `README.md` — this file.
