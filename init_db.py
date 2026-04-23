import sqlite3
import glob
import os



def run_sql_files(cursor, path, conn):
    
    files = sorted(glob.glob(os.path.join(path, "*.sql")))
    
    if not files:
        print(f"No SQL files found in {path}")
        return
    
    for file in files:
        print(f"Executing {file}...")
        with open(file, "r") as f:
            sql = f.read()
            try:
                cursor.executescript(sql)
                conn.commit()
            except Exception as e:
                print("FAILED SQL:")
                print(sql)
                print("ERROR:", e)
                raise

def init_db(db_path="ecommerce.db", ddl_path="./db/ddl", seed_path="./db/seed"):
    if os.path.exists(db_path):
        os.remove(db_path)

    with sqlite3.connect(db_path) as conn:
        cursor = conn.cursor()

        # Enable foreign keys
        cursor.execute("PRAGMA foreign_keys = ON;")

        print("Running DDL scripts...")
        run_sql_files(cursor, ddl_path, conn)

        print("\nRunning seed scripts...")
        run_sql_files(cursor, seed_path, conn)

        conn.commit()

        # Optional: verify tables
        cursor.execute("SELECT name FROM sqlite_master WHERE type='table';")
        tables = cursor.fetchall()
        print("\nTables in DB:", tables)

        print("\nDatabase initialized successfully.")

if __name__ == "__main__":
    init_db()