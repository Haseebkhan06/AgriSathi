"""Train a simple image-based soil-type classifier using color histograms + RandomForest.

This avoids heavy deep-learning dependencies and produces a fast scikit-learn model saved with joblib.

Usage:
  python train_image_model.py --input-dir <path/to/dataset_root> --output myapp/ml/soil_image_model.pkl

The dataset must be organized with subdirectories per class label containing images.
"""
import argparse
from pathlib import Path
import numpy as np
from PIL import Image
import joblib

def extract_features(img_path, bins=16):
    try:
        img = Image.open(img_path).convert('RGB')
        img = img.resize((128,128))
        arr = np.array(img)
        # compute color histograms per channel
        feats = []
        for ch in range(3):
            hist, _ = np.histogram(arr[:,:,ch], bins=bins, range=(0,255))
            feats.extend(hist.astype(float) / hist.sum())
        # add mean brightness
        feats.append(arr.mean()/255.0)
        return np.array(feats, dtype=float)
    except Exception:
        return None

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--input-dir', '-i', required=True)
    parser.add_argument('--output', '-o', default='myapp/ml/soil_image_model.pkl')
    args = parser.parse_args()

    root = Path(args.input_dir)
    if not root.exists():
        raise FileNotFoundError(args.input_dir)

    X = []
    y = []
    classes = []
    for cls in sorted([p for p in root.iterdir() if p.is_dir()]):
        label = cls.name
        classes.append(label)
        imgs = list(cls.glob('*'))
        for img in imgs:
            f = extract_features(img)
            if f is not None:
                X.append(f)
                y.append(label)

    if not X:
        raise RuntimeError('No images found or failed to extract features')

    X = np.stack(X)
    import sklearn
    from sklearn.ensemble import RandomForestClassifier
    from sklearn.model_selection import train_test_split
    from sklearn.preprocessing import LabelEncoder

    le = LabelEncoder()
    y_enc = le.fit_transform(y)

    X_train, X_test, y_train, y_test = train_test_split(X, y_enc, test_size=0.2, random_state=42, stratify=y_enc)

    clf = RandomForestClassifier(n_estimators=200, random_state=42)
    clf.fit(X_train, y_train)

    print('Train size', X_train.shape, 'Test size', X_test.shape)
    from sklearn.metrics import classification_report, accuracy_score
    pred = clf.predict(X_test)
    print('Accuracy', accuracy_score(y_test, pred))
    print(classification_report(y_test, pred, zero_division=0))

    Path(args.output).parent.mkdir(parents=True, exist_ok=True)
    joblib.dump({'model': clf, 'le': le, 'classes': le.classes_.tolist()}, args.output)
    print('Saved image model to', args.output)

if __name__ == '__main__':
    main()
