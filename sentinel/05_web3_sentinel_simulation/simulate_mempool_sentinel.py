import os
import sys
import time
import json
import random
import joblib
import pandas as pd

BASE_DIR = os.path.dirname(__file__)
MODEL_DIR = os.path.join(BASE_DIR, "..", "04_ml_models", "saved_models")
LOG_DIR = os.path.join(BASE_DIR, "logs")
os.makedirs(LOG_DIR, exist_ok=True)

BLOCK_THRESHOLD = 80


def get_threat_level(score):
    if score >= BLOCK_THRESHOLD:
        return "CRITICAL_ANOMALY"
    elif score >= 50:
        return "MEDIUM_RISK"
    elif score >= 30:
        return "LOW_RISK"
    else:
        return "SAFE"


def make_random_hex(length):
    alphabet = "0123456789abcdef"
    res = "0x"
    for _ in range(length):
        pos = int(random.random() * 16)
        res = res + alphabet[pos]
    return res


def check_single_tx(tx_item, model, feature_names, clean_cols):
    row_df = tx_item["feature_row"][feature_names].copy()
    row_df.columns = clean_cols

    t_start = time.perf_counter()
    prob = float(model.predict_proba(row_df)[0, 1])
    t_end = time.perf_counter()

    latency_ms = (t_end - t_start) * 1000.0
    score = int(prob * 100)
    level = get_threat_level(score)

    if score >= BLOCK_THRESHOLD:
        action_str = "BLOCKED (Sentinel Triggered)"
    else:
        action_str = "ALLOWED (Normal Mempool Flow)"

    return {
        "tx_hash": tx_item["tx_hash"],
        "sender": tx_item["from"],
        "recipient": tx_item["to"],
        "value_eth": tx_item["value_eth"],
        "risk_score": score,
        "threat_level": level,
        "fraud_probability": round(prob, 4),
        "action": action_str,
        "latency_ms": round(latency_ms, 3),
        "true_ground_truth": "ATTACK" if tx_item["is_attack"] else "NORMAL",
        "attack_type": tx_item["attack_type"]
    }


def build_mempool_stream(n_transactions=60):
    sys.path.append(os.path.join(BASE_DIR, "..", "03_eda_and_feature_engineering"))
    from feature_engineering import prepare_train_test_data

    csv_path = os.path.join(BASE_DIR, "..", "02_datasets", "ethereum_fraud", "transaction_dataset.csv")
    data = prepare_train_test_data(csv_path)
    X_test = data["X_test"]
    y_test = data["y_test"]

    fraud_rows = X_test[y_test == 1]
    normal_rows = X_test[y_test == 0]

    attack_names = [
        "ERC-20 Permit Phishing Drainer",
        "Approve-TransferFrom Sweeper Bot",
        "High-Velocity Transit Mule Wallet",
        "Tornado Cash Privacy Mixer Hopping",
        "Tornado Cash Relay Funneling",
        "Automated Sybil Scam Collector"
    ]

    random.seed(42)
    stream = []

    for _ in range(n_transactions):
        is_attack = (random.random() < 0.20)
        tx_hash = make_random_hex(64)
        sender = make_random_hex(40)
        recipient = make_random_hex(40)

        if is_attack:
            idx = random.randint(0, len(fraud_rows) - 1)
            stream.append({
                "tx_hash": tx_hash,
                "from": sender,
                "to": recipient,
                "value_eth": round(random.uniform(50.0, 5000.0), 2),
                "is_attack": True,
                "attack_type": random.choice(attack_names),
                "feature_row": fraud_rows.iloc[[idx]]
            })
        else:
            idx = random.randint(0, len(normal_rows) - 1)
            stream.append({
                "tx_hash": tx_hash,
                "from": sender,
                "to": recipient,
                "value_eth": round(random.expovariate(0.5), 3),
                "is_attack": False,
                "attack_type": "Legitimate User Activity (Swap/Transfer)",
                "feature_row": normal_rows.iloc[[idx]]
            })

    return stream


def main():
    model_path = os.path.join(MODEL_DIR, "lightgbm_fraud_model.joblib")
    feat_path = os.path.join(MODEL_DIR, "feature_names.json")

    model = joblib.load(model_path)
    with open(feat_path, encoding="utf-8") as f:
        feature_names = json.load(f)

    clean_cols = []
    for c in feature_names:
        s = c.replace(" ", "_").replace(":", "_").replace(",", "_")
        clean_cols.append(s)

    stream = build_mempool_stream(60)
    audit_log = []

    for i in range(len(stream)):
        res = check_single_tx(stream[i], model, feature_names, clean_cols)
        audit_log.append(res)
        if res["risk_score"] >= BLOCK_THRESHOLD:
            print(f"[{i + 1:02d}] BLOCKED {res['tx_hash'][:12]}... score={res['risk_score']} ({res['latency_ms']} ms)")

    df_out = pd.DataFrame(audit_log)
    out_csv = os.path.join(LOG_DIR, "mempool_sentinel_simulation_audit.csv")
    df_out.to_csv(out_csv, index=False)

    # подсчитываем статистику перехвата вручную
    caught = 0
    total_att = 0
    false_pos = 0
    for rec in audit_log:
        if rec["true_ground_truth"] == "ATTACK":
            total_att += 1
            if rec["risk_score"] >= BLOCK_THRESHOLD:
                caught += 1
        else:
            if rec["risk_score"] >= BLOCK_THRESHOLD:
                false_pos += 1

    print(f"Перехвачено атак: {caught}/{total_att}, ложных блокировок: {false_pos}")


if __name__ == "__main__":
    main()
