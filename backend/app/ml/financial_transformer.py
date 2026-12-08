from __future__ import annotations

import math
import os
import re
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd


def sort_period_frame(frame: pd.DataFrame, period_column: str = "period") -> pd.DataFrame:
    """Return a stable chronological ordering for ISO dates, year/quarter and month labels."""
    if period_column not in frame.columns:
        raise ValueError(f"Dataset does not contain {period_column} labels")
    sorted_frame = frame.copy()
    period_labels = sorted_frame[period_column].astype(str)
    date_like = period_labels.map(
        lambda value: bool(re.match(r"^\d{4}[-/]\d{1,2}(?:[-/]\d{1,2})?(?:[T ].*)?$", value.strip()))
    ).all()
    parsed = pd.to_datetime(period_labels, format="mixed", errors="coerce", utc=True) if date_like else None
    if parsed is not None and parsed.notna().all():
        sorted_frame = sorted_frame.assign(_period_sort=parsed).sort_values("_period_sort", kind="stable").drop(columns="_period_sort")
    else:
        def period_key(value: object):
            label = str(value).strip().casefold()
            year_match = re.search(r"\b(?:19|20)\d{2}\b", label)
            quarter_match = re.search(r"q([1-4])", label)
            month = next((index for index, name in enumerate(("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"), 1) if name in label), 0)
            natural = tuple(int(part) if part.isdigit() else part for part in re.split(r"(\d+)", label))
            if year_match:
                return (0, int(year_match.group()), int(quarter_match.group(1)) if quarter_match else month, natural)
            if quarter_match:
                return (1, int(quarter_match.group(1)), natural)
            if month:
                return (2, month, natural)
            return (3, natural)
        sorted_frame = sorted_frame.assign(_period_sort=sorted_frame[period_column].map(period_key)).sort_values("_period_sort", kind="stable").drop(columns="_period_sort")
    return sorted_frame.reset_index(drop=True)


def _series(df: pd.DataFrame, metric: str) -> tuple[list[str], np.ndarray]:
    if metric not in {"actual", "budget", "revenue"}:
        raise ValueError("metric must be actual, budget or revenue")
    if metric not in df.columns:
        raise ValueError(f"Dataset does not contain {metric} values")
    grouped = df.groupby("period", sort=False)[metric].sum(min_count=1).dropna().reset_index()
    # Finance uploads are not always pre-sorted; use the shared period ordering helper.
    grouped = sort_period_frame(grouped, "period")
    values = pd.to_numeric(grouped[metric], errors="coerce").to_numpy(dtype=float)
    if len(values) < 4:
        raise ValueError("At least four distinct periods are required for sequence-transformer training.")
    if not np.isfinite(values).all():
        raise ValueError("Training data contains non-finite values.")
    return grouped["period"].astype(str).tolist(), values


def _metrics(actual: np.ndarray, predicted: np.ndarray) -> dict:
    errors = actual.astype(float) - predicted.astype(float)
    absolute = np.abs(errors)
    nonzero = np.abs(actual) > 1e-9
    denominator = float(np.sum((actual - np.mean(actual)) ** 2))
    return {
        "mae": round(float(np.mean(absolute)), 4),
        "rmse": round(float(np.sqrt(np.mean(errors ** 2))), 4),
        "mape_pct": round(float(np.mean(absolute[nonzero] / np.abs(actual[nonzero])) * 100), 4) if nonzero.any() else None,
        "r2": round(1.0 - float(np.sum(errors ** 2)) / denominator, 4) if len(actual) > 1 and denominator > 1e-12 else None,
    }


def _torch_model(sequence_length: int):
    import torch
    import torch.nn as nn

    class FinancialWindowTransformer(nn.Module):
        def __init__(self, length: int):
            super().__init__()
            self.input_projection = nn.Linear(1, 16)
            self.position = nn.Parameter(torch.zeros(1, length, 16))
            layer = nn.TransformerEncoderLayer(
                d_model=16, nhead=2, dim_feedforward=32, dropout=0.0,
                batch_first=True, activation="gelu",
            )
            self.encoder = nn.TransformerEncoder(layer, num_layers=1, enable_nested_tensor=False)
            self.head = nn.Sequential(nn.LayerNorm(16), nn.Linear(16, 1))

        def forward(self, inputs):
            encoded = self.input_projection(inputs.unsqueeze(-1)) + self.position
            encoded = self.encoder(encoded)
            return self.head(encoded[:, -1, :]).squeeze(-1)

    return FinancialWindowTransformer(sequence_length)


def _train_pytorch_transformer_on_device(
    df: pd.DataFrame,
    metric: str = "actual",
    periods: int = 4,
    epochs: int = 60,
    artifact_path: str | Path | None = None,
    device_name: str = "cpu",
) -> dict:
    """Train a compact causal-window TransformerEncoder on a selected device."""
    import torch
    from torch import nn

    if periods < 1 or periods > 24:
        raise ValueError("periods must be between 1 and 24")
    labels, values = _series(df, metric)
    if len(values) < 8:
        raise ValueError("At least eight distinct reporting periods are required for Transformer training. Use the baseline backend until more history is available.")
    validation_count = max(1, min(3, int(math.ceil(len(values) * 0.25))))
    split = len(values) - validation_count
    window = max(1, min(4, split - 1))
    train_values = values[:split]
    mean = float(np.mean(train_values))
    std = float(np.std(train_values)) or 1.0
    normalized = (values - mean) / std

    train_x, train_y = [], []
    for index in range(window, split):
        train_x.append(normalized[index - window:index])
        train_y.append(normalized[index])
    if not train_x:
        raise ValueError("Not enough historical windows to train the Transformer model.")

    device = torch.device(device_name)
    torch.manual_seed(42)
    model = _torch_model(window).to(device)
    x_tensor = torch.tensor(np.asarray(train_x), dtype=torch.float32, device=device)
    y_tensor = torch.tensor(np.asarray(train_y), dtype=torch.float32, device=device)
    optimizer = torch.optim.AdamW(model.parameters(), lr=0.015, weight_decay=1e-4)
    loss_function = nn.MSELoss()
    model.train()
    for _ in range(max(10, min(int(epochs), 250))):
        optimizer.zero_grad(set_to_none=True)
        prediction = model(x_tensor)
        loss = loss_function(prediction, y_tensor)
        loss.backward()
        torch.nn.utils.clip_grad_norm_(model.parameters(), max_norm=1.0)
        optimizer.step()

    model.eval()
    validation_predictions = []
    with torch.no_grad():
        for index in range(split, len(values)):
            context = normalized[index - window:index]
            tensor = torch.tensor(context[None, :], dtype=torch.float32, device=device)
            value = float(model(tensor).detach().cpu().item()) * std + mean
            validation_predictions.append(max(0.0, value))
    validation = values[split:].astype(float)
    predictions = np.asarray(validation_predictions, dtype=float)
    baseline = np.asarray([max(0.0, float(values[index - 1])) for index in range(split, len(values))])
    evaluation = {
        **_metrics(validation, predictions),
        "baseline_mae": _metrics(validation, baseline)["mae"],
        "transformer_mae": _metrics(validation, predictions)["mae"],
        "validation_strategy": "chronological_holdout",
        "validation_periods": labels[split:],
        "validation_predictions": [round(float(x), 2) for x in predictions],
    }

    context = list(normalized[-window:])
    forecast_values = []
    with torch.no_grad():
        for horizon in range(1, periods + 1):
            tensor = torch.tensor(np.asarray(context[-window:])[None, :], dtype=torch.float32, device=device)
            predicted = float(model(tensor).detach().cpu().item()) * std + mean
            predicted = max(0.0, predicted)
            forecast_values.append(predicted)
            context.append((predicted - mean) / std)
    residual = validation - predictions
    residual_std = float(np.std(residual, ddof=1)) if len(residual) > 1 else abs(float(residual[0])) if len(residual) else 0.0
    forecast = []
    for horizon, value in enumerate(forecast_values, start=1):
        band = 1.96 * residual_std * math.sqrt(1 + horizon / len(values))
        forecast.append({
            "period": f"Forecast {horizon}", "value": round(float(value), 2), "kind": "forecast",
            "lower_bound": round(max(0.0, float(value - band)), 2),
            "upper_bound": round(float(value + band), 2),
        })

    saved_path = None
    if artifact_path:
        target = Path(artifact_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        torch.save({
            "state_dict": model.cpu().state_dict(), "window": window,
            "mean": mean, "std": std, "metric": metric,
            "model_class": "FinancialWindowTransformer", "format_version": 1,
        }, target)
        saved_path = str(target)

    return {
        "backend": "pytorch", "device": str(device), "algorithm": "pytorch_financial_transformer",
        "metric": metric, "training_points": len(train_x), "validation_points": len(validation),
        "history": [{"period": label, "value": round(float(value), 2)} for label, value in zip(labels, values)],
        "forecast": forecast, "evaluation": evaluation,
        "features": {
            "features": [f"lag_{i}" for i in range(window, 0, -1)], "target": metric,
            "architecture": "1-layer TransformerEncoder (d_model=16, nhead=2) with causal historical windows",
            "split": "chronological; latest observations held out",
            "normalization": {"mean": mean, "std": std, "window": window},
            "model_artifact": saved_path or "not persisted",
        },
        "artifact_path": saved_path,
        "warning": "The demonstration dataset is small; use a longer history before relying on transformer estimates. Forecasts are planning estimates, not investment recommendations.",
    }


def train_pytorch_transformer(
    df: pd.DataFrame, metric: str = "actual", periods: int = 4, epochs: int = 60,
    artifact_path: str | Path | None = None,
) -> dict:
    """Prefer CUDA, but retry the exact workflow on CPU if CUDA initialization/training fails."""
    import torch

    preferred = "cuda" if torch.cuda.is_available() else "cpu"
    try:
        return _train_pytorch_transformer_on_device(df, metric, periods, epochs, artifact_path, preferred)
    except Exception as exc:
        if preferred != "cuda":
            raise
        try:
            torch.cuda.empty_cache()
        except Exception:
            pass
        result = _train_pytorch_transformer_on_device(df, metric, periods, epochs, artifact_path, "cpu")
        original_warning = result.get("warning", "")
        result["warning"] = f"CUDA execution failed and training retried on CPU ({str(exc)[:140]}). {original_warning}".strip()
        result["features"]["device_fallback"] = "cuda_to_cpu"
        return result


def train_tensorflow_transformer(
    df: pd.DataFrame,
    metric: str = "actual",
    periods: int = 4,
    epochs: int = 50,
    artifact_path: str | Path | None = None,
) -> dict:
    """TensorFlow/Keras fallback using self-attention over rolling financial windows."""
    import tensorflow as tf

    labels, values = _series(df, metric)
    if len(values) < 8:
        raise ValueError("At least eight distinct reporting periods are required for Transformer training. Use the baseline backend until more history is available.")
    validation_count = max(1, min(3, int(math.ceil(len(values) * 0.25))))
    split = len(values) - validation_count
    window = max(1, min(4, split - 1))
    mean = float(np.mean(values[:split]))
    std = float(np.std(values[:split])) or 1.0
    normalized = (values - mean) / std
    xs, ys = [], []
    for index in range(window, split):
        xs.append(normalized[index - window:index])
        ys.append(normalized[index])
    if not xs:
        raise ValueError("Not enough historical windows to train the TensorFlow Transformer model.")

    inputs = tf.keras.Input(shape=(window, 1))
    projected = tf.keras.layers.Dense(16)(inputs)
    attended = tf.keras.layers.MultiHeadAttention(num_heads=2, key_dim=8)(projected, projected)
    encoded = tf.keras.layers.LayerNormalization()(projected + attended)
    pooled = tf.keras.layers.GlobalAveragePooling1D()(encoded)
    output = tf.keras.layers.Dense(1)(pooled)
    model = tf.keras.Model(inputs=inputs, outputs=output)
    model.compile(optimizer=tf.keras.optimizers.Adam(learning_rate=0.015), loss="mse")
    model.fit(np.asarray(xs, dtype="float32")[..., None], np.asarray(ys, dtype="float32"), epochs=max(10, min(int(epochs), 200)), batch_size=max(1, len(xs)), verbose=0, shuffle=False)

    validation_predictions = []
    for index in range(split, len(values)):
        context = normalized[index - window:index]
        value = float(model.predict(context[None, :, None], verbose=0).reshape(-1)[0]) * std + mean
        validation_predictions.append(max(0.0, value))
    validation = values[split:].astype(float)
    predictions = np.asarray(validation_predictions, dtype=float)
    baseline = np.asarray([max(0.0, float(values[index - 1])) for index in range(split, len(values))])
    evaluation = {
        **_metrics(validation, predictions),
        "baseline_mae": _metrics(validation, baseline)["mae"],
        "transformer_mae": _metrics(validation, predictions)["mae"],
        "validation_strategy": "chronological_holdout",
        "validation_periods": labels[split:],
        "validation_predictions": [round(float(x), 2) for x in predictions],
    }
    context = list(normalized[-window:])
    forecast_values = []
    for _ in range(periods):
        predicted = float(model.predict(np.asarray(context[-window:])[None, :, None], verbose=0).reshape(-1)[0]) * std + mean
        predicted = max(0.0, predicted)
        forecast_values.append(predicted)
        context.append((predicted - mean) / std)
    residual = validation - predictions
    residual_std = float(np.std(residual, ddof=1)) if len(residual) > 1 else abs(float(residual[0])) if len(residual) else 0.0
    forecast = []
    for horizon, value in enumerate(forecast_values, start=1):
        band = 1.96 * residual_std * math.sqrt(1 + horizon / len(values))
        forecast.append({"period": f"Forecast {horizon}", "value": round(float(value), 2), "kind": "forecast", "lower_bound": round(max(0.0, float(value - band)), 2), "upper_bound": round(float(value + band), 2)})

    saved_path = None
    if artifact_path:
        target = Path(artifact_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        model.save(target)
        saved_path = str(target)
    gpu = bool(tf.config.list_physical_devices("GPU"))
    return {
        "backend": "tensorflow", "device": "gpu" if gpu else "cpu", "algorithm": "tensorflow_financial_transformer",
        "metric": metric, "training_points": len(xs), "validation_points": len(validation),
        "history": [{"period": label, "value": round(float(value), 2)} for label, value in zip(labels, values)],
        "forecast": forecast, "evaluation": evaluation,
        "features": {"features": [f"lag_{i}" for i in range(window, 0, -1)], "target": metric, "architecture": "Keras MultiHeadAttention financial sequence encoder", "split": "chronological; latest observations held out", "normalization": {"mean": mean, "std": std, "window": window}, "model_artifact": saved_path or "not persisted"},
        "artifact_path": saved_path,
        "warning": "The demonstration dataset is small; use a longer history before relying on transformer estimates. Forecasts are planning estimates, not investment recommendations.",
    }


def train_sequence_transformer(df: pd.DataFrame, metric: str = "actual", periods: int = 4, backend: str = "auto", artifact_path: str | Path | None = None) -> dict:
    backend = backend.lower()
    if backend not in {"auto", "pytorch", "tensorflow", "baseline"}:
        raise ValueError("backend must be auto, pytorch, tensorflow, or baseline")
    if backend in {"auto", "pytorch", "tensorflow"}:
        _, available_values = _series(df, metric)
        if len(available_values) < 8:
            if backend == "auto":
                result = train_sequence_transformer(df, metric, periods, backend="baseline")
                result["warning"] = "Fewer than eight distinct reporting periods are available, so FinSight used its statistical baseline instead of fitting an under-supported neural Transformer. Add more history to enable deep learning. " + str(result.get("warning") or "")
                result["features"]["automatic_backend_fallback"] = "insufficient_history_to_baseline"
                return result
            raise ValueError("At least eight distinct reporting periods are required for Transformer training. Use the baseline backend until more history is available.")
    if backend in {"auto", "pytorch"}:
        try:
            import torch  # noqa: F401
            return train_pytorch_transformer(df, metric, periods, artifact_path=artifact_path)
        except ImportError:
            if backend == "pytorch":
                raise RuntimeError("PyTorch is not installed. Install backend/requirements-ml.txt first.")
    if backend in {"auto", "tensorflow"}:
        try:
            import tensorflow  # noqa: F401
            return train_tensorflow_transformer(df, metric, periods, artifact_path=artifact_path)
        except ImportError:
            if backend == "tensorflow":
                raise RuntimeError("TensorFlow is not installed. Install backend/requirements-ml.txt first.")
    if backend == "baseline" or backend == "auto":
        from ..forecasting import train_forecast_model
        result = train_forecast_model(df, periods=periods, metric=metric)
        return {
            "backend": "numpy-baseline", "device": "cpu", "algorithm": result["algorithm"],
            **{key: result[key] for key in ("metric", "training_points", "validation_points", "history", "forecast", "evaluation", "features", "warning")},
            "artifact_path": None,
        }
    raise RuntimeError("No supported deep-learning backend is installed.")


def forecast_saved_transformer(
    df: pd.DataFrame, metric: str, periods: int, model_metadata: dict,
) -> dict:
    """Run inference from the tenant's promoted PyTorch or TensorFlow artifact."""
    if periods < 1 or periods > 24:
        raise ValueError("periods must be between 1 and 24")
    labels, values = _series(df, metric)
    artifact = Path(str(model_metadata.get("artifact", ""))).expanduser()
    if not artifact.is_file():
        raise FileNotFoundError("The promoted model artifact is missing. Train a new model before forecasting.")
    backend = str(model_metadata.get("backend", ""))
    normalization = model_metadata.get("normalization") or {}
    window = int(normalization.get("window", 0))
    mean = float(normalization.get("mean", 0.0))
    std = float(normalization.get("std", 1.0)) or 1.0
    if backend == "pytorch":
        import torch
        device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
        try:
            try:
                checkpoint = torch.load(artifact, map_location=device, weights_only=True)
            except TypeError:  # Compatibility with earlier supported torch builds.
                checkpoint = torch.load(artifact, map_location=device)
            window = int(checkpoint["window"])
            mean = float(checkpoint["mean"])
            std = float(checkpoint["std"]) or 1.0
            model = _torch_model(window).to(device)
            model.load_state_dict(checkpoint["state_dict"])
            model.eval()
            context = ((values - mean) / std).tolist()[-window:]
            forecasts = []
            with torch.no_grad():
                for horizon in range(1, periods + 1):
                    inputs = torch.tensor([context[-window:]], dtype=torch.float32, device=device)
                    predicted = float(model(inputs).detach().cpu().item()) * std + mean
                    predicted = max(0.0, predicted)
                    forecasts.append(predicted)
                    context.append((predicted - mean) / std)
        except Exception:
            if device.type != "cuda":
                raise
            # A promoted CUDA model must remain usable on a CPU-only host.
            checkpoint = torch.load(artifact, map_location="cpu", weights_only=True)
            window = int(checkpoint["window"])
            mean, std = float(checkpoint["mean"]), float(checkpoint["std"]) or 1.0
            model = _torch_model(window).to("cpu")
            model.load_state_dict(checkpoint["state_dict"])
            model.eval()
            context = ((values - mean) / std).tolist()[-window:]
            forecasts = []
            with torch.no_grad():
                for _ in range(periods):
                    inputs = torch.tensor([context[-window:]], dtype=torch.float32)
                    predicted = max(0.0, float(model(inputs).item()) * std + mean)
                    forecasts.append(predicted)
                    context.append((predicted - mean) / std)
            device = torch.device("cpu")
        device_name = str(device)
    elif backend == "tensorflow":
        import tensorflow as tf
        model = tf.keras.models.load_model(artifact, compile=False)
        if window < 1 or std <= 0:
            raise ValueError("Promoted TensorFlow model normalization metadata is invalid.")
        context = ((values - mean) / std).tolist()[-window:]
        forecasts = []
        for _ in range(periods):
            inputs = np.asarray(context[-window:], dtype="float32")[None, :, None]
            predicted = max(0.0, float(model.predict(inputs, verbose=0).reshape(-1)[0]) * std + mean)
            forecasts.append(predicted)
            context.append((predicted - mean) / std)
        device_name = "gpu" if tf.config.list_physical_devices("GPU") else "cpu"
    else:
        raise ValueError("The promoted model backend is not supported for inference.")

    residual_scale = max(0.0, float(model_metadata.get("validation_rmse", model_metadata.get("validation_mae", 0.0)) or 0.0))
    forecast = []
    for horizon, value in enumerate(forecasts, 1):
        band = 1.96 * residual_scale * math.sqrt(1 + horizon / max(1, len(values)))
        forecast.append({
            "period": f"Forecast {horizon}", "value": round(float(value), 2), "kind": "forecast",
            "lower_bound": round(max(0.0, float(value - band)), 2),
            "upper_bound": round(float(value + band), 2),
        })
    return {
        "metric": metric, "backend": backend, "device": device_name,
        "algorithm": model_metadata.get("algorithm"),
        "history": [{"period": label, "value": round(float(value), 2)} for label, value in zip(labels, values)],
        "forecast": forecast, "validation_mae": model_metadata.get("validation_mae"),
        "warning": "Forecast uses the currently promoted model artifact. Historical validation error is indicative and does not guarantee future accuracy.",
    }


@lru_cache(maxsize=2)
def _sentiment_pipeline(model_name: str):
    from transformers import pipeline
    device = -1
    try:
        import torch
        if torch.cuda.is_available():
            device = 0
    except Exception:
        pass
    return pipeline("text-classification", model=model_name, tokenizer=model_name, truncation=True, device=device)


def analyze_financial_sentiment(text: str, model_name: str | None = None) -> dict:
    clean = text.strip()
    if not clean:
        raise ValueError("Text is required for financial sentiment analysis.")
    if len(clean) > 12000:
        raise ValueError("Sentiment input is limited to 12,000 characters.")
    selected_model = model_name or os.getenv("FINANCIAL_SENTIMENT_MODEL", "ProsusAI/finbert")
    classifier = _sentiment_pipeline(selected_model)
    predictions = classifier(clean, top_k=None)
    if predictions and isinstance(predictions[0], list):
        predictions = predictions[0]
    ordered = sorted(predictions, key=lambda item: float(item.get("score", 0)), reverse=True)
    best = ordered[0] if ordered else {"label": "unknown", "score": 0}
    return {
        "model": selected_model, "label": str(best.get("label", "unknown")).lower(),
        "confidence": round(float(best.get("score", 0)), 6),
        "scores": {str(item["label"]).lower(): round(float(item["score"]), 6) for item in ordered},
        "warning": "FinBERT output is a model signal, not financial advice or a trading recommendation.",
    }
