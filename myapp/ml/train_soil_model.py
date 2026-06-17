"""
Small training script to build a crop-prediction model from soil + weather features.

Usage (example):
  python train_soil_model.py --input data/soil_samples.csv --output model.pkl

The script trains a RandomForestClassifier (scikit-learn) and writes the trained model to disk (joblib).
"""
import argparse
import pandas as pd
import numpy as np
from pathlib import Path

def build_model(X, y):
    from sklearn.ensemble import RandomForestClassifier
    clf = RandomForestClassifier(n_estimators=200, random_state=42)
    clf.fit(X, y)
    return clf

def preprocess(df):
    # Expected columns: Crop Type (target), Soil Type, Soil pH, Soil Moisture Level, Erosion Risk,
    # Rainfall Last (24h), Rainfall Deviation, Temperature (°C), Humidity %

    # Make a copy
    df = df.copy()
    # Drop rows with missing target
    df = df.dropna(subset=['Crop Type'])

    # Fill missing numeric values with median
    numeric_cols = ['Soil pH', 'Soil Moisture Level', 'Erosion Risk', 'Rainfall Last (24h)', 'Rainfall Deviation', 'Temperature (°C)', 'Humidity %']
    for c in numeric_cols:
        if c in df.columns:
            df[c] = pd.to_numeric(df[c], errors='coerce')
            df[c].fillna(df[c].median(), inplace=True)
        else:
            df[c] = 0

    # Encode Soil Type (categorical)
    if 'Soil Type' in df.columns:
        df['Soil Type'] = df['Soil Type'].astype(str).fillna('unknown')
        soil_dummies = pd.get_dummies(df['Soil Type'], prefix='soil')
        df = pd.concat([df, soil_dummies], axis=1)
    else:
        df['soil_unknown'] = 1

    # Select feature columns
    features = [c for c in df.columns if c in numeric_cols or c.startswith('soil_')]
    X = df[features].fillna(0)

    # Target
    y = df['Crop Type'].astype(str)
    return X, y, features

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--input', '-i', required=True, help='Path to CSV/Excel dataset file')
    parser.add_argument('--output', '-o', default='myapp/ml/model.pkl', help='Output path for the trained model (joblib)')
    parser.add_argument('--test-size', type=float, default=0.2)
    parser.add_argument('--random-state', type=int, default=42)
    args = parser.parse_args()

    path = Path(args.input)
    if not path.exists():
        raise FileNotFoundError(f"Input dataset not found: {args.input}")

    # Determine loader by extension
    if path.suffix.lower() in ('.xls', '.xlsx'):
        df = pd.read_excel(path)
    else:
        df = pd.read_csv(path)

    X, y, features = preprocess(df)

    # Encode target
    from sklearn.preprocessing import LabelEncoder
    le = LabelEncoder()
    y_enc = le.fit_transform(y)

    # Train/test split
    from sklearn.model_selection import train_test_split
    X_train, X_test, y_train, y_test = train_test_split(X, y_enc, test_size=args.test_size, random_state=args.random_state, stratify=y_enc)

    model = build_model(X_train, y_train)

    # Evaluate
    from sklearn.metrics import classification_report, accuracy_score
    y_pred = model.predict(X_test)
    acc = accuracy_score(y_test, y_pred)
    print('Test accuracy:', acc)
    print(classification_report(y_test, y_pred, zero_division=0))

    # Save model + encoders + features
    import joblib
    out = Path(args.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump({'model': model, 'label_encoder': le, 'features': features}, str(out))
    print('Saved model to', out)

if __name__ == '__main__':
    main()
