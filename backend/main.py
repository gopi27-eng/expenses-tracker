import os
import threading
from datetime import date, timedelta

import pandas as pd
from fastapi import FastAPI, HTTPException, Path, Query
from fastapi.responses import FileResponse, Response
from icalendar import Calendar, Event
from pydantic import BaseModel, Field
from fastapi.middleware.cors import CORSMiddleware



app = FastAPI(title="Expense Tracker API", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

DATA_DIR = os.getenv("DATA_DIR", "./monthly_expenses")
os.makedirs(DATA_DIR, exist_ok=True)

file_lock = threading.Lock()


class ExpenseIn(BaseModel):
    date: date
    category: str = Field(..., min_length=1, description="Expense category")
    description: str = Field(..., min_length=1, description="Expense details")
    amount: float = Field(..., gt=0, description="Expense amount must be greater than 0")


def get_csv_path(target_date: date) -> str:
    filename = f"expenses_{target_date.year}_{target_date.month:02d}.csv"
    return os.path.join(DATA_DIR, filename)


def load_csv(path: str) -> pd.DataFrame:
    if os.path.exists(path):
        return pd.read_csv(path)
    return pd.DataFrame(columns=["date", "category", "description", "amount"])


@app.get("/health")
def health_check():
    return {"status": "healthy"}


@app.post("/api/expenses", status_code=201)
def add_expense(item: ExpenseIn):
    csv_path = get_csv_path(item.date)

    new_expense = {
        "date": item.date.isoformat(),
        "category": item.category.strip(),
        "description": item.description.strip(),
        "amount": round(item.amount, 2),
    }

    with file_lock:
        df = load_csv(csv_path)
        df = pd.concat([df, pd.DataFrame([new_expense])], ignore_index=True)
        df.to_csv(csv_path, index=False)

    return {
        "message": "Expense added successfully.",
        "file": os.path.basename(csv_path),
        "expense": new_expense,
    }


@app.get("/api/expenses/{year}/{month}")
def get_monthly_expenses(
    year: int = Path(..., ge=2000, le=2100),
    month: int = Path(..., ge=1, le=12),
):
    target_date = date(year, month, 1)
    csv_path = get_csv_path(target_date)

    with file_lock:
        df = load_csv(csv_path)

    total_expense = float(df["amount"].sum()) if not df.empty else 0.0
    clean_records = df.where(pd.notnull(df), None).to_dict(orient="records")

    return {
        "filename": os.path.basename(csv_path),
        "total_expense": round(total_expense, 2),
        "records": clean_records,
    }


@app.get("/api/expenses/download/{year}/{month}")
def download_monthly_expenses(
    year: int = Path(..., ge=2000, le=2100),
    month: int = Path(..., ge=1, le=12),
):
    target_date = date(year, month, 1)
    csv_path = get_csv_path(target_date)

    if not os.path.exists(csv_path):
        raise HTTPException(status_code=404, detail="Expense file not found.")

    return FileResponse(
        csv_path,
        media_type="text/csv",
        filename=os.path.basename(csv_path),
    )


@app.get("/api/calendar_sync")
def download_ics(
    expense_date: date = Query(...),
    category: str = Query(..., min_length=1),
    description: str = Query(..., min_length=1),
    amount: float = Query(..., gt=0),
):
    cal = Calendar()
    cal.add("prodid", "-//Expense Tracker API//EN")
    cal.add("version", "2.0")

    event = Event()
    event.add("summary", f"Expense: {category.strip()} - ₹{amount:.2f}")
    event.add("description", description.strip())
    event.add("dtstart", expense_date)
    event.add("dtend", expense_date + timedelta(days=1))
    cal.add_component(event)

    return Response(
        content=cal.to_ical(),
        media_type="text/calendar",
        headers={
            "Content-Disposition": f"attachment; filename=expense_{expense_date.isoformat()}.ics"
        },
    )