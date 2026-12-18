import torch
import torch.nn as nn
import torch.nn.functional as F
from torchvision import transforms
from torchvision.models import mobilenet_v3_small
from app.core.config import MODEL_PATH

DEVICE = torch.device("cuda" if torch.cuda.is_available() else "cpu")

INFERENCE_TRANSFORMS = transforms.Compose([
    transforms.Resize((224, 224)),
    transforms.ToTensor(),
    transforms.Normalize([0.485, 0.456, 0.406], [0.229, 0.224, 0.225]),
])

MODEL = None
CLASS_NAMES = None


def _get_mobilenet(num_classes: int) -> nn.Module:
    model = mobilenet_v3_small(weights=None)
    in_features = model.classifier[3].in_features
    model.classifier[3] = nn.Linear(in_features, num_classes)
    return model


def load_model():
    global MODEL, CLASS_NAMES
    if MODEL is not None:
        return MODEL, CLASS_NAMES
    checkpoint = torch.load(MODEL_PATH, map_location=DEVICE)
    CLASS_NAMES = checkpoint["class_names"]
    model = _get_mobilenet(num_classes=len(CLASS_NAMES))
    model.load_state_dict(checkpoint["model_state_dict"])
    model.to(DEVICE)
    model.eval()
    MODEL = model
    print(f"MobileNetV3 loaded on {DEVICE}, classes: {CLASS_NAMES}")
    return MODEL, CLASS_NAMES


def predict_squares(pil_squares):
    model, class_names = load_model()
    batch = torch.stack([INFERENCE_TRANSFORMS(sq) for sq in pil_squares]).to(DEVICE)
    with torch.no_grad():
        outputs = model(batch)
        probs = F.softmax(outputs, dim=1)
        confidences, indices = torch.max(probs, 1)
    labels = [class_names[i] for i in indices.tolist()]
    avg_conf = confidences.mean().item()
    return labels, avg_conf
