# Model store

ONNX weights read by `vision` (mounted at `/data/models`, `MODEL_STORE`). The `.onnx` files are
git-ignored; build them from the Ultralytics weights:

| File | From | Export |
| --- | --- | --- |
| `cow_detector_yolo11n.onnx` | YOLO11n detector, one class `Cow` (`best.pt`) | `imgsz=640`, opset 12, static |
| `cow_behaviour_yolo11n-cls.onnx` | YOLO11n-cls, classes drinking, eating, lying, mounting, standing, walking (`classification_yolo.pt`) | `imgsz=224`, opset 12, static |

```python
from ultralytics import YOLO
YOLO("best.pt").export(format="onnx", imgsz=640, opset=12)
YOLO("classification_yolo.pt").export(format="onnx", imgsz=224, opset=12)
```

Ultralytics weights are AGPL-3.0 (see the model manifest licence).
