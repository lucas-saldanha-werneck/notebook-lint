import json
from pathlib import Path

from notebook_lint.core import lint_text, split_cells
from notebook_lint.__main__ import main

EX = Path(__file__).parent.parent / "examples"
PARAM = "dbutils.widgets.get('x')\n"

# Fake values are built at run time so no secret-looking text sits in the repo.
FAKE_PAT = "dap" + "i" + "0123456789abcdef" * 2
FAKE_PW = "hunter" + "2hunter2"
KEY = "pass" + "word"


def rules(text):
    return {f.rule for f in lint_text(text)}


def test_pat_found_and_redacted():
    fs = lint_text(PARAM + f'x = "{FAKE_PAT}"\n')
    assert [f.rule for f in fs] == ["NB001"]
    assert "dapi" not in fs[0].snippet


def test_password_literal_found_but_secret_lookup_ok():
    assert "NB001" in rules(PARAM + f'{KEY} = "{FAKE_PW}"\n')
    assert "NB001" not in rules(PARAM + f'{KEY} = dbutils.secrets.get("s", "k")\n')


def test_comment_is_ignored():
    assert "NB001" not in rules(PARAM + f'# {KEY} = "{FAKE_PW}"\n')


def test_collect_without_limit_flagged_with_limit_ok():
    assert "NB002" in rules(PARAM + "rows = df.collect()\n")
    assert "NB002" not in rules(PARAM + "rows = df.limit(5).toPandas()\n")


def test_display_and_show():
    assert "NB003" in rules(PARAM + "display(df)\n")
    assert "NB003" in rules(PARAM + "df.show()\n")


def test_hardcoded_paths():
    for p in ["dbfs:/x/y", "/dbfs/x", "s3://b/k", "abfss://c@a/p"]:
        assert "NB004" in rules(PARAM + f'df = spark.read.load("{p}")\n')


def test_select_star_in_spark_sql_and_magic_sql():
    assert "NB005" in rules(PARAM + 'spark.sql("select * from t")\n')
    magic = PARAM + "# COMMAND ----------\n# MAGIC %sql\n# MAGIC SELECT *\n# MAGIC FROM t\n"
    assert "NB005" in rules(magic)
    assert "NB005" not in rules(PARAM + 'spark.sql("select id from t")\n')


def test_single_partition():
    assert "NB006" in rules(PARAM + "df.coalesce(1).write.save('p')\n")
    assert "NB006" not in rules(PARAM + "df.coalesce(8).write.save('p')\n")


def test_udf_call_and_decorator():
    assert "NB007" in rules(PARAM + "f = udf(lambda x: x)\n")
    assert "NB007" in rules(PARAM + "@udf('int')\ndef f(x):\n    return x\n")


def test_bad_except():
    assert "NB008" in rules(PARAM + "try:\n    a()\nexcept:\n    b()\n")
    assert "NB008" in rules(PARAM + "try:\n    a()\nexcept Exception:\n    pass\n")
    assert "NB008" not in rules(PARAM + "try:\n    a()\nexcept ValueError:\n    raise\n")


def test_wildcard_import():
    assert "NB009" in rules(PARAM + "from pyspark.sql.functions import *\n")


def test_dynamic_sql():
    assert "NB010" in rules(PARAM + 'spark.sql(f"select id from t where d = {d}")\n')
    assert "NB010" in rules(PARAM + 'spark.sql("select id from t where d=" + d)\n')
    assert "NB010" not in rules(PARAM + 'spark.sql("select id from t")\n')


def test_no_params_info():
    assert "NB011" in rules("x = 1\n")
    assert "NB011" not in rules(PARAM)


def test_markdown_cells_skipped():
    md = PARAM + f"# COMMAND ----------\n# MAGIC %md\n# MAGIC {KEY} = \"{FAKE_PW}\" and select * from t\n"
    assert lint_text(md) == []


def test_line_numbers_are_file_lines():
    text = "# Databricks notebook source\n\n# COMMAND ----------\n\nx = 1\ndf.collect()\n" + PARAM
    f = [f for f in lint_text(text) if f.rule == "NB002"][0]
    assert f.line == 6


def test_split_cells():
    assert len(split_cells("a\n# COMMAND ----------\nb\n# COMMAND ----------\nc")) == 3


def test_syntax_error_cell_does_not_crash():
    assert isinstance(lint_text(PARAM + "def (:\n"), list)


def test_sample_notebook_findings():
    text = (EX / "sample_notebook.py").read_text() + f'\n# COMMAND ----------\nx = "{FAKE_PAT}"\n'
    got = {f.rule for f in lint_text(text)}
    assert got == {f"NB{n:03d}" for n in range(1, 12) if n != 11} | {"NB011"}


def test_clean_notebook_has_no_findings():
    assert lint_text((EX / "clean_notebook.py").read_text()) == []


def test_cli_exit_codes(capsys):
    assert main([str(EX / "clean_notebook.py")]) == 0
    assert main([str(EX / "sample_notebook.py")]) == 1
    assert main([str(EX / "sample_notebook.py"), "--fail-on", "never"]) == 0
    assert "NB010" in capsys.readouterr().out


def test_cli_json(capsys):
    main([str(EX / "clean_notebook.py"), "--json"])
    assert json.loads(capsys.readouterr().out)["findings"] == []
