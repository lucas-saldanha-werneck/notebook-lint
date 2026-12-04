# notebook-lint

A small linter for Databricks notebooks exported in the plain-text "source" format (`.py` files that start with `# Databricks notebook source`). It flags habits that are fine in a first draft but cause trouble once a notebook runs as a scheduled job at a customer.

Independent demo, not affiliated with Databricks. I wrote it as a side project to show how I think about moving a prototype to production.

It uses only the Python standard library, never opens a network connection, and never runs your code. It only reads the file and parses it.

## What it checks

| Rule | Level | What it flags |
|---|---|---|
| NB001 | error | A token-like value or a `password = "..."` literal in code |
| NB002 | warning | `.collect()` or `.toPandas()` with no `limit`, `take` or `head` in the chain |
| NB003 | info | `display()` or `.show()` left in the notebook |
| NB004 | warning | A hardcoded `dbfs:/`, `/dbfs/`, `s3://`, `abfss://` or `gs://` path |
| NB005 | warning | `SELECT *`, in `%sql` cells and in `spark.sql("...")` strings |
| NB006 | warning | `repartition(1)` or `coalesce(1)` |
| NB007 | info | A Python UDF (`udf(...)` or `@udf`) |
| NB008 | warning | A bare `except:` or an `except` that only does `pass` |
| NB009 | warning | `from x import *` |
| NB010 | error | `spark.sql()` called with an f-string, `+` or `.format()` |
| NB011 | info | No widgets or other parameters, so the notebook cannot take job arguments |

Markdown (`%md`) cells and comments are skipped. Findings print the real file line number. The secret finding never prints the value it found.

## Run it

```
python -m notebook_lint examples/sample_notebook.py
python -m notebook_lint my_notebook.py --json
python -m notebook_lint my_notebook.py --fail-on warning
```

The exit code is 1 when a finding reaches the `--fail-on` level (`error` by default, or `warning`, or `never`), so you can use it as a CI step.

`examples/sample_notebook.py` is an invented notebook with most of these problems. `examples/clean_notebook.py` is an invented notebook that passes every rule. Neither contains real data.

## Test

```
pip install pytest
python -m pytest -q
```

The same command runs in GitHub Actions (`.github/workflows/test.yml`).

## What was tested

- 21 offline tests, all passing locally. The workflow runs them again on GitHub.
- Each rule has a case that must fire and, where it matters, a case that must not (for example `df.limit(5).toPandas()` is fine, `coalesce(8)` is fine).
- Line numbers map to the file, not to the cell.
- A cell that does not parse as Python does not crash the run.
- The CLI exit codes and the JSON output.
- The fake secrets in the tests are built at run time, so the repo holds no secret-looking text.

## What was not tested

- I did not run it against real customer notebooks or any large collection of notebooks, so I do not know its false positive rate.
- It only reads the exported `.py` source format. It does not read `.ipynb`, `.dbc` or `.scala` files.
- It reads cells one at a time. A variable set in one cell and used as a path in another is not followed.
- NB002 looks only at the method chain in one expression. A `limit` applied on an earlier line is not seen, so that case is reported.
- NB001 uses two simple patterns. It will miss secrets with other shapes.
- I did not check any rule against the behaviour of a live Databricks workspace. The rules are my own reading of common good practice.
