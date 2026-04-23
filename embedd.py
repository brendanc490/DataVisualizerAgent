import os
import glob
import pandas as pd
import requests
import chromadb

DDL_DIR = "./db/ddl"
CSV_PATH = "./resources/data_dictionary.csv"
CHROMA_PATH = "./chroma_db"
COLLECTION_NAME = "ecommerce_schema"

# -----------------------------
# OLLAMA EMBEDDING
# -----------------------------
def embed(text: str):
    return requests.post(
        "http://localhost:11434/api/embeddings",
        json={
            "model": "nomic-embed-text",
            "prompt": text
        }
    ).json()["embedding"]

# -----------------------------
# LOAD DDLS
# -----------------------------
def load_ddls():
    ddls = {}
    for file in glob.glob(os.path.join(DDL_DIR, "*.sql")):
        table = os.path.basename(file).replace(".sql", "").split("_", 1)[-1]
        with open(file, "r") as f:
            ddls[table] = f.read()
    return ddls

# -----------------------------
# BUILD COLUMN DOCUMENTS
# -----------------------------
def build_docs(ddls, df):
    docs = []

    for table, ddl in ddls.items():
        table_df = df[df["table_name"] == table]

        for _, row in table_df.iterrows():
            text = f"""
Table: {table}
Column: {row['column_name']}
Type: {row['data_type']}
Description: {row['description']}

DDL:
{ddl}
""".strip()

            docs.append({
                "id": f"{table}.{row['column_name']}",
                "text": text,
                "metadata": {
                    "table": table,
                    "column": row["column_name"]
                }
            })

    return docs

def build_relationship_doc():
    text = """
SCHEMA RELATIONSHIPS (CRITICAL FOR JOINS):

- users.id → orders.user_id
- orders.id → order_items.order_id
- products.id → order_items.product_id

TABLE ROLES:
- users = customer accounts
- orders = checkout header (one per purchase)
- order_items = line items inside orders
- products = product catalog

JOIN PATTERN:
To get products in an order:
orders → order_items → products
""".strip()

    return {
        "id": "schema.relationships",
        "text": text,
        "metadata": {
            "type": "relationships"
        }
    }

# -----------------------------
# INIT CHROMA
# -----------------------------
client = chromadb.PersistentClient(path=CHROMA_PATH)
collection = client.get_or_create_collection(COLLECTION_NAME)

# -----------------------------
# RUN INGEST
# -----------------------------
def ingest():
    print("Loading CSV...")
    df = pd.read_csv(CSV_PATH)

    print("Loading DDLs...")
    ddls = load_ddls()

    print("Building column-level docs...")
    docs = build_docs(ddls, df)

    print("Building relationships doc")
    docs.append(build_relationship_doc())

    print(f"Total docs: {len(docs)}")

    for doc in docs:
        vector = embed(doc["text"])

        collection.add(
            ids=[doc["id"]],
            documents=[doc["text"]],
            embeddings=[vector],
            metadatas=[doc["metadata"]]
        )

        print("Ingested:", doc["id"])

    print("DONE")

if __name__ == "__main__":
    ingest()