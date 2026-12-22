# Databricks notebook source
# MAGIC %run ./00_config

# COMMAND ----------

DDL = [
    """CREATE TABLE IF NOT EXISTS ops_pipeline_runs (
        batch_id STRING, task STRING, status STRING,
        started_at TIMESTAMP, ended_at TIMESTAMP,
        rows_in BIGINT, rows_out BIGINT,
        error_type STRING, error_message STRING)""",
    """CREATE TABLE IF NOT EXISTS ops_dq_results (
        batch_id STRING, check_name STRING, status STRING,
        metric DOUBLE, threshold DOUBLE, detail STRING, checked_at TIMESTAMP)""",
    """CREATE TABLE IF NOT EXISTS ops_incident_proposals (
        proposal_id STRING, batch_id STRING, root_cause STRING, confidence DOUBLE,
        evidence STRING, action STRING, risk STRING, status STRING,
        created_at TIMESTAMP, reviewed_by STRING, reviewed_at TIMESTAMP, review_comment STRING)""",
    """CREATE TABLE IF NOT EXISTS ops_agent_audit (
        audit_id STRING, batch_id STRING, started_at TIMESTAMP, duration_s DOUBLE,
        steps INT, tools_called STRING, prompt_tokens BIGINT, completion_tokens BIGINT,
        outcome STRING)""",
    """CREATE TABLE IF NOT EXISTS ops_runbooks (
        runbook_id STRING, title STRING, symptoms STRING, steps STRING, safe_action STRING)""",
]
for stmt in DDL:
    spark.sql(stmt)

display(spark.sql("SHOW TABLES"))
