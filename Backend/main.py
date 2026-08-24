from database.database import engine
from fastapi import FastAPI

app = FastAPI()

@app.get("/")
def read_root():
    return {"hello": "World"}

@app.get("/db-check")
def test_db_connection():
    try:
        connection = engine.connect()
        connection.close()
        return {"status": "db connection successful"}
    except Exception as e:
        return {"status": "db connection failed", "error": str(e)}
