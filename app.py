import streamlit as st
import chromadb
import sqlite3
import requests
import pandas as pd
import seaborn as sns
import matplotlib.pyplot as plt
import logging
import sys
import json
import re

# -----------------------------
# CONFIG
# -----------------------------
CHROMA_PATH = "./chroma_db"
COLLECTION_NAME = "ecommerce_schema"
DB_PATH = "ecommerce.db"

# -----------------------------
# INIT
# -----------------------------
chroma_client = chromadb.PersistentClient(path=CHROMA_PATH)
collection = chroma_client.get_collection(COLLECTION_NAME)

conn = sqlite3.connect(DB_PATH, check_same_thread=False)

logging.basicConfig(level=logging.INFO, stream=sys.stdout)
logger = logging.getLogger(__name__)

# -----------------------------
# EMBEDDINGS
# -----------------------------
def embed(text):
    return requests.post(
        "http://localhost:11434/api/embeddings",
        json={"model": "nomic-embed-text", "prompt": text}
    ).json()["embedding"]

# -----------------------------
# RAG
# -----------------------------
def retrieve_schema(question):
    results = collection.query(
        query_embeddings=[embed(question)],
        n_results=5
    )

    docs = results["documents"][0]

    relationship_doc = """
SCHEMA RELATIONSHIPS:

- users.id → orders.user_id
- orders.id → order_items.order_id
- products.id → order_items.product_id

order_items = fact table for purchases

IMPORTANT TABLE GRAINS:

- orders: one row per purchase
- order_items: one row per product per order (FACT TABLE)

NEVER COUNT order_id directly after joins.
Use:
- COUNT(DISTINCT orders.id) for order count
- SUM(order_items.quantity) for units
"""

    return relationship_doc + "\n\n" + "\n\n".join(docs)

# -----------------------------
# STREAMING SQL GENERATION
# -----------------------------
def generate_sql_stream(question, schema):
    prompt = f"""
You are a SQL expert.

IMPORTANT:
Return ONLY SQL wrapped like:

<<<SQL_START>>>
SQL HERE
<<<SQL_END>>>

Schema:
{schema}

Question:
{question}
"""

    response = requests.post(
        "http://localhost:11434/api/generate",
        json={
            "model": "qwen3.5:9b",
            "prompt": prompt,
            "stream": True
        },
        stream=True
    )

    full = ""

    for line in response.iter_lines(decode_unicode=True):
        if not line:
            continue

        try:
            chunk = json.loads(line)
            token = chunk.get("response", "")

            full += token
            yield full

            if chunk.get("done"):
                break

        except json.JSONDecodeError:
            continue

def validate_sql(sql: str):
    sql_clean = sql.strip().lower()

    if not sql_clean.startswith("select"):
        raise ValueError("Only SELECT queries are allowed")

    forbidden = [
        "insert", "update", "delete", "drop",
        "alter", "create", "replace",
        "truncate", "attach", "detach", "pragma"
    ]

    for kw in forbidden:
        if kw in sql_clean:
            raise ValueError(f"Blocked SQL keyword: {kw}")

    return sql
# -----------------------------
# SQL EXTRACTION
# -----------------------------
def extract_sql(text):
    start = text.find("<<<SQL_START>>>")
    end = text.find("<<<SQL_END>>>")

    if start == -1 or end == -1:
        return text.replace("```sql", "").replace("```", "").strip()

    return validate_sql(text[start + 15:end].strip())

# -----------------------------
# RUN SQL
# -----------------------------
def run_sql(query):
    return pd.read_sql_query(query, conn)

# -----------------------------
# PLOT SPEC GENERATION
# -----------------------------
def generate_plot_spec(df, question):

    schema_info = f"""
DataFrame name: df

Columns:
{list(df.columns)}

Sample:
{df.head(5).to_string()}

Task:
Create a visualization spec.

Return ONLY JSON wrapped like:

<<<PLOT_START>>>
{{
  "chart_type": "bar|line|scatter|hist|heatmap",
  "x": "string",
  "y": "string",
  "group_by": "string|null",
  "title": "string"
}}
<<<PLOT_END>>>

Return ONLY valid JSON.

Rules:
- Must be valid JSON (RFC 8259)
- Use double quotes for all keys and strings
- Use null (not NULL)
- No trailing commas
- No comments
- No markdown
"""

    response = requests.post(
        "http://localhost:11434/api/generate",
        json={
            "model": "qwen3.5:9b",
            "prompt": schema_info,
            "stream": False
        }
    )

    return response.json()["response"]

# -----------------------------
# EXTRACT PLOT SPEC
# -----------------------------
def extract_plot_spec(text):
    start = text.find("<<<PLOT_START>>>")
    end = text.find("<<<PLOT_END>>>")

    if start == -1 or end == -1:
        raise ValueError("Invalid plot spec format")

    json_str = text[start + 16:end].strip()
    return json.loads(json_str)

# -----------------------------
# SAFE PLOT RENDERER
# -----------------------------
def render_plot(spec, df):

    plt.figure()

    chart = spec.get("chart_type")
    x = spec.get("x")
    y = spec.get("y")
    title = spec.get("title", "")

    if chart == "bar":
        sns.barplot(data=df, x=x, y=y)

    elif chart == "line":
        sns.lineplot(data=df, x=x, y=y)

    elif chart == "scatter":
        sns.scatterplot(data=df, x=x, y=y)

    elif chart == "hist":
        sns.histplot(data=df[x])

    plt.title(title)
    plt.xticks(rotation=45)
    plt.tight_layout()

    st.pyplot(plt.gcf())

# -----------------------------
# STREAMLIT UI
# -----------------------------
st.title("🧠 RAG SQL + Analytics Assistant (SQL + Plot Spec)")

question = st.text_input("Ask your database:")

if st.button("Run") and question:

    # -----------------------------
    # RAG
    # -----------------------------
    with st.spinner("Retrieving schema..."):
        schema = retrieve_schema(question)

    st.subheader("📚 Schema Context")
    st.text(schema)

    # -----------------------------
    # SQL
    # -----------------------------
    st.subheader("🧾 SQL")

    box = st.empty()
    final_sql = ""

    with st.spinner("Generating SQL..."):
        for partial in generate_sql_stream(question, schema):
            final_sql = extract_sql(partial)
            box.code(final_sql, language="sql")

    st.success("SQL ready")

    # -----------------------------
    # EXECUTION
    # -----------------------------
    try:
        df = run_sql(final_sql)

        st.subheader("📄 Results")
        st.dataframe(df)

        # -----------------------------
        # PLOT SPEC
        # -----------------------------
        with st.spinner("Generating plot spec..."):
            raw_spec = generate_plot_spec(df, question)
            plot_spec = extract_plot_spec(raw_spec)

        st.subheader("📊 Plot Spec")
        st.json(plot_spec)

        st.subheader("📈 Visualization")
        render_plot(plot_spec, df)

    except Exception as e:
        st.error(f"SQL Error: {e}")