import psycopg

DSN = "host=127.0.0.1 port=5433 dbname=carving user=t1 password=t1"


def connect():
    return psycopg.connect(DSN)
