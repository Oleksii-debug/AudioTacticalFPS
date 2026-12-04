"""Tesseract native trainer command and evidence contract (diagnostics only)."""
import re


def training_command(base_lstm, old, starter_data, train_list, prefix, iterations, learning_rate):
    # Native Tesseract boolean flags do not consume a separate value token.
    # A standalone 'true' terminates flag parsing and silently loses the suffix.
    return ["lstmtraining", "--continue_from", base_lstm, "--old_traineddata", old,
            "--traineddata", starter_data, "--train_listfile", train_list,
            "--learning_rate", str(learning_rate), "--max_iterations", str(iterations),
            "--target_error_rate", "0.0001", "--max_image_MB", "128",
            "--model_output", prefix, "--reset_learning_rate"]


def training_receipt(log, checkpoint):
    if not checkpoint.is_file() or checkpoint.stat().st_size == 0:
        raise ValueError("configured training checkpoint missing or empty")
    if "Encoding of string failed" in log:
        raise ValueError("training text encoding failed")
    rows = re.findall(r"At iteration (\d+)/(\d+)/(\d+),.*?BCER train=([\d.]+)%,.*?skip ratio=([\d.]+)%", log)
    finished = re.findall(r"Finished! Selected model with minimal training error rate \(BCER\) = ([\d.]+)", log)
    if not rows or len(finished) != 1:
        raise ValueError("training completion evidence missing or ambiguous")
    counters = [tuple(map(int, row[:3])) for row in rows]
    if any(b < a for first, second in zip(counters, counters[1:]) for a, b in zip(first, second)):
        raise ValueError("training counters regressed")
    if any(float(row[4]) != 0 for row in rows):
        raise ValueError("training reported skipped samples")
    learning, training, samples = counters[-1]
    if training <= 0 or samples <= 0:
        raise ValueError("no positive training progress")
    return {"reported_learning_iteration": learning, "reported_training_iteration": training,
            "reported_sample_iteration": samples, "reported_train_bcer_percent": float(rows[-1][3]),
            "selected_train_bcer_percent": float(finished[0])}
