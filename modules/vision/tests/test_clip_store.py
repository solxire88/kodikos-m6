"""Clip stores: the folder, the S3 bucket (with a fake client) and the seeded mock model."""

from __future__ import annotations

import hashlib

import pytest

from barn_vision import clips
from barn_vision.models import ModelUnavailable, create_model


class FakeS3:
    """Just enough of a boto3 S3 client."""

    def __init__(self, existing_buckets=()):
        self.buckets = set(existing_buckets)
        self.objects: dict[tuple[str, str], tuple[bytes, dict]] = {}
        self.created: list[str] = []

    def head_bucket(self, Bucket):
        if Bucket not in self.buckets:
            raise RuntimeError("404")

    def create_bucket(self, Bucket):
        self.buckets.add(Bucket)
        self.created.append(Bucket)

    def upload_file(self, path, bucket, key, ExtraArgs=None):
        with open(path, "rb") as fh:
            self.objects[(bucket, key)] = (fh.read(), ExtraArgs or {})


def make_clip(tmp_path, data=b"clip-bytes"):
    p = tmp_path / "clip.mp4"
    p.write_bytes(data)
    return p


def test_s3_store_uploads_under_the_content_address_and_removes_the_temp_file(tmp_path):
    s3 = FakeS3()
    out = make_clip(tmp_path)
    key, sha, size = clips.store_clip(out, clips.S3ClipStore(s3, "barn-clips"))
    assert sha == hashlib.sha256(b"clip-bytes").hexdigest()
    assert key == f"{sha[:2]}/{sha}.mp4" and size == len(b"clip-bytes")
    body, extra = s3.objects[("barn-clips", key)]
    assert body == b"clip-bytes" and extra == {"ContentType": "video/mp4"}
    assert not out.exists()


def test_s3_store_creates_the_bucket_once_and_only_when_missing(tmp_path):
    s3 = FakeS3()
    store = clips.S3ClipStore(s3, "barn-clips")
    clips.store_clip(make_clip(tmp_path, b"a"), store)
    clips.store_clip(make_clip(tmp_path, b"b"), store)
    assert s3.created == ["barn-clips"]
    existing = FakeS3(existing_buckets={"barn-clips"})
    clips.store_clip(make_clip(tmp_path, b"c"), clips.S3ClipStore(existing, "barn-clips"))
    assert existing.created == []


def test_s3_failure_still_cleans_up_and_raises(tmp_path):
    class Down(FakeS3):
        def upload_file(self, *a, **kw):
            raise ConnectionError("minio down")

    out = make_clip(tmp_path)
    with pytest.raises(ConnectionError):
        clips.store_clip(out, clips.S3ClipStore(Down({"b"}), "b"))
    assert not out.exists()


def test_from_env_is_off_without_an_endpoint_and_needs_credentials_with_one():
    assert clips.S3ClipStore.from_env({}) is None
    with pytest.raises(KeyError):
        clips.S3ClipStore.from_env({"CLIP_S3_ENDPOINT": "http://minio:9000"})
    store = clips.S3ClipStore.from_env(
        {
            "CLIP_S3_ENDPOINT": "http://minio:9000",
            "CLIP_S3_ACCESS_KEY": "k",
            "CLIP_S3_SECRET_KEY": "s",
        }
    )
    assert store is not None and store.bucket == "barn-clips"


def test_folder_store_is_idempotent(tmp_path):
    store = clips.LocalClipStore(tmp_path / "store")
    k1, *_ = clips.store_clip(make_clip(tmp_path), store)
    second = make_clip(tmp_path)
    k2, *_ = clips.store_clip(second, store)
    assert k1 == k2 and not second.exists() and (tmp_path / "store" / k1).exists()


def test_the_seeded_contract_mock_model_is_served_by_the_mock_adapter(tmp_path):
    model = create_model("cow-behav", "0.0.0-mock", store=tmp_path)
    assert model.manifest["runtime"] == "mock"
    # observations carry this identity, so it must be the one the registry has
    assert (model.manifest["name"], model.manifest["version"]) == ("cow-behav", "0.0.0-mock")
    with pytest.raises(ModelUnavailable):
        create_model("cow-behav", "9.9.9", store=tmp_path)
