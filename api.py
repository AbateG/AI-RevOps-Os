"""
REST API layer for AI-RevOps-OS.
"""
from fastapi import FastAPI
from utils.ai_engine import generate_response
from utils.analytics import predict_funding_amount

app = FastAPI(title="AI-RevOps-OS API", version="1.0.0")


@app.get("/")
def read_root():
    return {"message": "AI-RevOps-OS API"}


@app.post("/ai/generate")
def generate_ai_response(system_prompt: str, user_prompt: str):
    """Generate AI response."""
    result = generate_response(system_prompt, user_prompt)
    return {"response": result}


@app.get("/analytics/predict_funding")
def predict_funding(case_type: str, settlement_value: float):
    """Predict funding amount."""
    prediction = predict_funding_amount(case_type, settlement_value)
    return {"predicted_funding": prediction}