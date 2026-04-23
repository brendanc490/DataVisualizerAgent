import sqlite3

conn = sqlite3.connect("ecommerce.db")
cursor = conn.cursor()

cursor.execute("SELECT * FROM payments")
print("PRODUCTS:", cursor.fetchall())

cursor.execute("SELECT id FROM orders")
print("ORDERS:", cursor.fetchall())