import base64
import io
from pathlib import Path

import numpy as np
import pydicom
import pytest
import requests
from fastapi.testclient import TestClient
from PIL import Image

from src import main

SAMPLES = sorted((Path(__file__).parents[2] / "exemplos_dicom").glob("*.dcm"))
INSTANCE = "0a1b2c3d-0a1b2c3d-0a1b2c3d-0a1b2c3d-0a1b2c3d"
client = TestClient(main.app)


class FakeResponse:
    def __init__(self, status_code=200, content=b"", data=None):
        self.status_code, self.content, self._data = status_code, content, data

    def json(self):
        return self._data


def upload(content, name="exam.dcm"):
    return client.post("/predict", files={"file": (name, content)})


def rewrite(sample, **changes):
    ds = pydicom.dcmread(sample)
    for key, value in changes.items():
        setattr(ds, key, value)
    out = io.BytesIO()
    ds.save_as(out)
    return out.getvalue()


def test_samples_exist():
    assert len(SAMPLES) == 3


@pytest.mark.parametrize("sample", SAMPLES, ids=lambda p: p.stem)
def test_predict_sample(sample):
    resp = upload(sample.read_bytes())
    assert resp.status_code == 200
    body = resp.json()
    assert body["patient_id"].startswith("DEMO-")
    assert body["image_base64"]
    assert "Pneumonia" in body["predictions"]
    assert all(0 <= v <= 1 for v in body["predictions"].values())


def test_monochrome1_is_inverted():
    _, normal = main.read_dicom(SAMPLES[0].read_bytes())
    _, inverted = main.read_dicom(rewrite(SAMPLES[0], PhotometricInterpretation="MONOCHROME1"))
    assert np.allclose(normal + inverted, 255)


def test_uses_the_window_of_the_file():
    _, plain = main.read_dicom(SAMPLES[0].read_bytes())
    _, windowed = main.read_dicom(rewrite(SAMPLES[0], WindowCenter=128, WindowWidth=20))
    dark, bright = plain < 100, plain > 160
    assert dark.any() and bright.any()
    assert np.all(windowed[dark] == 0) and np.all(windowed[bright] == 255)


def test_ignores_a_window_that_erases_the_image():
    _, plain = main.read_dicom(SAMPLES[0].read_bytes())
    _, windowed = main.read_dicom(rewrite(SAMPLES[0], WindowCenter=99999, WindowWidth=10))
    assert np.allclose(plain, windowed)


def test_wide_image_is_cropped_not_squeezed():
    square = np.random.default_rng(0).uniform(0, 255, (300, 300))
    wide = np.pad(square, ((0, 0), (100, 100)))
    assert np.allclose(main.to_tensor(wide), main.to_tensor(square))


def test_preview_is_limited():
    png = base64.b64decode(main.to_base64_png(np.zeros((4000, 3000))))
    assert Image.open(io.BytesIO(png)).size == (1200, 1600)


def test_accepts_a_name_without_extension():
    assert upload(SAMPLES[0].read_bytes(), "IM000001").status_code == 200


def test_warns_about_other_exams():
    assert upload(SAMPLES[0].read_bytes()).json()["warnings"] == []
    other = upload(rewrite(SAMPLES[0], Modality="CT", ViewPosition="LL")).json()
    assert len(other["warnings"]) == 2


@pytest.mark.parametrize("content", [b"", b"not a dicom"])
def test_rejects_unreadable_files(content):
    assert upload(content).status_code == 422


def test_rejects_dicom_without_image():
    ds = pydicom.dcmread(SAMPLES[0])
    del ds.PixelData
    out = io.BytesIO()
    ds.save_as(out)
    assert upload(out.getvalue()).status_code == 422


def test_rejects_large_files(monkeypatch):
    monkeypatch.setattr(main, "MAX_UPLOAD_BYTES", 10)
    assert upload(b"x" * 11).status_code == 413


@pytest.fixture
def orthanc(monkeypatch):
    """Troca o Orthanc por uma resposta fixa e registra as chamadas."""
    calls = []

    def use(response):
        def request(method, url, **kwargs):
            calls.append((method, url.removeprefix(main.ORTHANC_API_URL)))
            if isinstance(response, Exception):
                raise response
            return response

        monkeypatch.setattr(main.requests, "request", request)
        return calls

    return use


def test_lists_exams_with_readable_data(orthanc):
    def item(patient, date):
        return {"ID": INSTANCE, "RequestedTags": {"PatientID": patient, "StudyDate": date, "Modality": "DX"}}

    orthanc(FakeResponse(data=[item("B", "20240101"), item("C", "20250101"), item("A", "20240101"), {"ID": INSTANCE}]))
    files = client.get("/dicom-files").json()
    assert [f["patient_id"] for f in files] == ["C", "A", "B", ""]
    assert files[0]["modality"] == "DX"


def test_saves_only_when_asked(orthanc):
    calls = orthanc(FakeResponse(data={"ID": INSTANCE, "Status": "Success"}))
    files = {"file": ("exam.dcm", SAMPLES[0].read_bytes())}
    assert client.post("/predict", files=files).json()["stored_id"] is None
    assert calls == []
    assert client.post("/predict", files=files, data={"save": "true"}).json()["stored_id"] == INSTANCE
    assert calls == [("POST", "/instances")]


def test_unreadable_file_is_not_saved(orthanc):
    calls = orthanc(FakeResponse(data={"ID": INSTANCE}))
    assert client.post("/predict", files={"file": ("x", b"x")}, data={"save": "true"}).status_code == 422
    assert calls == []


def test_pacs_prediction(orthanc):
    orthanc(FakeResponse(content=SAMPLES[0].read_bytes()))
    resp = client.post(f"/predict-pacs/{INSTANCE}")
    assert resp.status_code == 200
    assert resp.json()["stored_id"] == INSTANCE


def test_pacs_missing_file(orthanc):
    orthanc(FakeResponse(status_code=404))
    assert client.post(f"/predict-pacs/{INSTANCE}").status_code == 404


def test_pacs_invalid_id():
    assert client.post("/predict-pacs/changes").status_code == 400


def test_pacs_offline(orthanc):
    orthanc(requests.ConnectionError("offline"))
    assert client.get("/dicom-files").status_code == 502
