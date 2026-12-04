# Databricks notebook source
# EXAMPLE ONLY: invented notebook with typical first-draft problems. No real data.
# MAGIC %md
# MAGIC # Daily orders report (example)

# COMMAND ----------

from pyspark.sql.functions import *
from pyspark.sql.functions import udf

raw = spark.read.json("dbfs:/FileStore/example/orders/")

# COMMAND ----------

@udf("string")
def clean(s):
    return s.strip().lower()

df = raw.withColumn("name", clean("name"))
rows = df.collect()
pdf = df.limit(100).toPandas()
display(df)

# COMMAND ----------

day = "2026-01-01"
out = spark.sql(f"SELECT * FROM orders WHERE day = '{day}'")
out.coalesce(1).write.mode("overwrite").parquet("s3://example-bucket/out/")

try:
    out.count()
except:
    pass

# COMMAND ----------

# MAGIC %sql
# MAGIC SELECT * FROM orders LIMIT 10
