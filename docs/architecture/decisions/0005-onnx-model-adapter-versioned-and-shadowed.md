# ADR 0005: ONNX model adapter, versioned and shadowed

Status: accepted · Date: 2026-12-04 · Source: `docs/brief/00-brief.md`

## Context

The CV model does not exist yet; several models may run later (brief §3.1).

## Decision

Models are stateless behind the `CowModel` protocol (`contracts/model-adapter`) with a semver manifest listing capabilities, cost and licence. Runtime is ONNX Runtime with the execution provider chosen by config. New versions run in shadow (`shadow = true`, stored but never used for alerts), are compared, then promoted by a flag; `signal_binding` names one authoritative model per signal.

## Rejected alternative

Triton or TorchServe: one camera does not justify a model server. Training-framework-specific loading: locks in hardware and framework.

## Consequences

A mock model now and a trained model later are the same integration. Every observation carries model name and version. Licences are checked per manifest (Ultralytics YOLO is AGPL-3.0; prefer Apache-2.0).
