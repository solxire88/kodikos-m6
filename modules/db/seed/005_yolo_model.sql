-- The two-stage YOLO11 model (cow detector + behaviour classifier) as one registry entry, in
-- shadow: it is listed on the Models page and can be compared, but it has no signal binding and
-- no camera schedule, so it feeds no alert. Manifest as written by
-- modules/vision/src/barn_vision/onnx_yolo.py (the checksums are those of the exported files;
-- the adapter checks its own files when it loads). Promote it through Approvals.

INSERT INTO model_registry (name, version, manifest, state)
VALUES ('yolo11n-cow-behaviour', '0.1.0', $manifest${"manifest_version": 1, "name": "yolo11n-cow-behaviour", "version": "0.1.0", "description": "YOLO11n cow detector plus YOLO11n-cls behaviour classifier (drinking, eating, lying, mounting, standing, walking). Research weights: the detector reached mAP50 0.49 on its own validation set, the classifier top-1 accuracy 0.875.", "runtime": "onnx", "execution_providers": ["CPUExecutionProvider"], "artifact": {"path": "cow_detector_yolo11n.onnx", "sha256": "9dea8d0cd0afbbccbeadc8cd515494d095908ba578873dc86962d4fedb154d0e"}, "companion_artifacts": [{"path": "cow_behaviour_yolo11n-cls.onnx", "sha256": "bfc5a10c55d08f97a41d7dae8b0d8c3f51ec1c0f0a56f04f19d759280e16f5a8"}], "input": {"width": 640, "height": 360, "format": "rgb"}, "fps": {"min": 0.5, "max": 5}, "labels": ["cow"], "capabilities": ["detection", "posture", "behaviour.eating", "behaviour.drinking", "behaviour.walking", "behaviour.mounting"], "licence": "AGPL-3.0-only", "training_data": "Detector: Roboflow 'Cow-Detection-1'. Classifier: 'behaviour_cls' (6 classes). Trained with Ultralytics 8.4.227; dataset licences not verified."}$manifest$::jsonb, 'shadow')
ON CONFLICT (name, version) DO NOTHING;
