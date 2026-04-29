"""
Advanced analytics and ML models for AI-RevOps-OS.
"""
from __future__ import annotations

import pandas as pd

try:
    from sklearn.linear_model import LinearRegression
    from sklearn.model_selection import train_test_split
    from sklearn.metrics import mean_squared_error
    SKLEARN_AVAILABLE = True
except ImportError:
    SKLEARN_AVAILABLE = False

from utils.db import query_df


def train_conversion_model() -> LinearRegression | None:
    """Train a simple model to predict funding amount based on case data."""
    if not SKLEARN_AVAILABLE:
        return None

    # Fetch data
    sql = """
    SELECT c.case_type, c.funding_amount, c.settlement_value, a.practice_areas
    FROM cases c
    JOIN attorneys a ON c.attorney_id = a.id
    WHERE c.funding_amount > 0
    """
    df = query_df(sql)
    if df.empty:
        return None

    # Simple features: encode case_type
    df['case_type_encoded'] = df['case_type'].astype('category').cat.codes
    X = df[['case_type_encoded', 'settlement_value']]
    y = df['funding_amount']

    # Train/test split
    X_train, X_test, y_train, y_test = train_test_split(X, y, test_size=0.2, random_state=42)

    model = LinearRegression()
    model.fit(X_train, y_train)

    # Evaluate
    y_pred = model.predict(X_test)
    mse = mean_squared_error(y_test, y_pred)
    print(f"Model MSE: {mse}")

    return model


def predict_funding_amount(case_type: str, settlement_value: float) -> float:
    """Predict funding amount using the trained model."""
    model = train_conversion_model()
    if model is None:
        return 0.0

    # Encode case_type (simplified)
    case_types = ['Personal Injury', 'Medical Malpractice', 'Auto Accident']
    case_encoded = case_types.index(case_type) if case_type in case_types else 0

    prediction = model.predict([[case_encoded, settlement_value]])
    return max(0, prediction[0])