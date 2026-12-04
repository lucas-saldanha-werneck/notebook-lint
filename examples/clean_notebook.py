# Databricks notebook source
# EXAMPLE ONLY: invented notebook that passes every rule.

# COMMAND ----------

dbutils.widgets.text("input_path", "")
path = dbutils.widgets.get("input_path")
df = spark.read.json(path).select("id", "name")
sample = df.limit(10).toPandas()
df.write.mode("overwrite").saveAsTable("example.orders_clean")
