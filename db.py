import os
import pymysql
from pymysql.cursors import DictCursor

DB_CONFIG = {
    "host": os.getenv("DB_HOST", "db"),
    "user": os.getenv("DB_USER", "root"),
    "password": os.getenv("DB_PASSWORD", "rootpassword"),
    "database": os.getenv("DB_NAME", "sistema_prestamos"),
    "charset": "utf8mb4",
    "cursorclass": DictCursor,
    "autocommit": True
}

def get_connection():
    return pymysql.connect(**DB_CONFIG)