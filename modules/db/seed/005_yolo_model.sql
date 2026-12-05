-- The two real vision models, each as its own registry entry, in shadow: the YOLO11 cow
-- detector (stage 1) and the behaviour classifier (stage 2). They are listed on the Models page
-- and can be compared, but have no signal binding and no camera schedule, so they feed no alert.
-- The vision adapter yolo11n-cow-behaviour (modules/vision/src/barn_vision/onnx_yolo.py) runs the
-- two together. Checksums are those of the exported files. Promote through Approvals.

DELETE FROM model_registry
WHERE (name, version) IN (('yolo11n-cow-behaviour', '0.1.0'), ('cow-detector-yolo11n', '0.1.0'));

INSERT INTO model_registry (name, version, manifest, state)
VALUES ('cow-detector-yolo11n', '0.2.0', $manifest${"manifest_version": 1, "version": "0.2.0", "runtime": "onnx", "execution_providers": ["CPUExecutionProvider"], "input": {"width": 640, "height": 360, "format": "rgb"}, "fps": {"min": 0.5, "max": 5}, "licence": "AGPL-3.0-only", "name": "cow-detector-yolo11n", "description": "YOLO11n cow detector (stage 1 of the vision pipeline). Finds each cow in a frame. Reached mAP50 0.61 (precision 0.68, recall 0.60) on its own validation set.", "artifact": {"path": "cow_detector_yolo11n.onnx", "sha256": "f6d2c5605c5f5e8f7b97f617c9c31a667852b866190f622814b5ac2802f3c1ed"}, "labels": ["cow"], "capabilities": ["detection"], "training_data": "'cattle-cow-dataset', 150 epochs. Trained with Ultralytics; dataset licence not verified."}$manifest$::jsonb, 'shadow')
ON CONFLICT (name, version) DO NOTHING;

INSERT INTO model_registry (name, version, manifest, state)
VALUES ('cow-behaviour-yolo11n-cls', '0.1.0', $manifest${"manifest_version": 1, "version": "0.1.0", "runtime": "onnx", "execution_providers": ["CPUExecutionProvider"], "input": {"width": 224, "height": 224, "format": "rgb"}, "fps": {"min": 0.5, "max": 5}, "licence": "AGPL-3.0-only", "name": "cow-behaviour-yolo11n-cls", "description": "YOLO11n-cls behaviour classifier (stage 2). Labels the crop of each cow: drinking, eating, lying, mounting, standing, walking. Top-1 accuracy 0.875 on its own validation set.", "artifact": {"path": "cow_behaviour_yolo11n-cls.onnx", "sha256": "bfc5a10c55d08f97a41d7dae8b0d8c3f51ec1c0f0a56f04f19d759280e16f5a8"}, "labels": ["cow"], "capabilities": ["posture", "behaviour.eating", "behaviour.drinking", "behaviour.walking", "behaviour.mounting"], "training_data": "'behaviour_cls' (6 classes). Trained with Ultralytics 8.4.227; dataset licence not verified."}$manifest$::jsonb, 'shadow')
ON CONFLICT (name, version) DO NOTHING;
