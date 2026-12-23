import base64
import io
import logging
import os
import re
import numpy as np
import pydicom
import torch
import torchxrayvision as xrv
import requests
from PIL import Image
from fastapi import FastAPI, File, Form, UploadFile, HTTPException
from pydicom.pixel_data_handlers.util import apply_modality_lut, apply_voi_lut
from skimage.transform import resize

# Configuração de Logs
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

app = FastAPI(title="DICOM Analysis API")

# URL do Orthanc (variável de ambiente ou default para docker)
ORTHANC_API_URL = os.getenv("ORTHANC_API_URL", "http://orthanc:8042")
ORTHANC_TIMEOUT = 30

# Identificador de instância do Orthanc: SHA-1 em cinco grupos de oito dígitos
ORTHANC_ID = re.compile(r"[0-9a-f]{8}(-[0-9a-f]{8}){4}")

MAX_UPLOAD_BYTES = 200 * 1024 * 1024
MAX_LISTED = 500
# Lado maior da imagem enviada ao navegador; a análise usa os pixels originais
MAX_PREVIEW = 1600

LISTED_TAGS = ["PatientID", "PatientName", "StudyDate", "StudyDescription", "Modality"]
# "OT" aparece em radiografias digitalizadas ou convertidas
RADIOGRAPH_MODALITIES = {"", "CR", "DX", "RG", "OT"}

# --- Carregamento do Modelo ---
logger.info("Carregando modelo TorchXRayVision...")
try:
    model = xrv.models.DenseNet(weights="densenet121-res224-all")
    logger.info("Modelo carregado com sucesso.")
except Exception as e:
    logger.error(f"Erro crítico ao carregar modelo: {e}")
    raise e

# --- Funções Auxiliares ---

def to_gray(dcm):
    """Pixels com o brilho e o contraste (janela) definidos no próprio arquivo."""
    raw = dcm.pixel_array
    if raw.ndim != 2:
        raise HTTPException(status_code=422, detail="Apenas imagens de um quadro em escala de cinza são suportadas.")
    try:
        values = apply_modality_lut(raw, dcm)
        windowed = apply_voi_lut(values, dcm).astype(float)
        # Uma janela inválida pode apagar a imagem inteira
        if np.ptp(windowed) > 0:
            return windowed
    except Exception as e:
        logger.warning("Janela do DICOM ignorada: %s", e)
    return raw.astype(float)


def read_dicom(content):
    """Lê o DICOM e devolve o dataset e os pixels em escala de 0 a 255."""
    try:
        dcm = pydicom.dcmread(io.BytesIO(content))
        pixels = to_gray(dcm)
    except HTTPException:
        raise
    except Exception as e:
        logger.warning("Falha ao decodificar DICOM: %s", e)
        raise HTTPException(
            status_code=422,
            detail="Não foi possível ler a imagem. O arquivo pode não ser DICOM, não conter imagem ou usar compressão não suportada.",
        )

    # Imagens de 12 ou 16 bits precisam ir para 0-255 antes do modelo e da tela
    low, high = pixels.min(), pixels.max()
    pixels = (pixels - low) / (high - low) * 255.0 if high > low else np.zeros_like(pixels)

    # Em MONOCHROME1 o menor valor é branco; o modelo e o navegador esperam o contrário
    if dcm.get("PhotometricInterpretation") == "MONOCHROME1":
        pixels = 255.0 - pixels
    return dcm, pixels


def to_base64_png(pixels):
    """Converte os pixels em PNG Base64 para o navegador exibir."""
    image = Image.fromarray(pixels.astype(np.uint8))
    image.thumbnail((MAX_PREVIEW, MAX_PREVIEW))
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return base64.b64encode(buffer.getvalue()).decode("utf-8")


def to_tensor(pixels):
    """Prepara os pixels para o TorchXRayVision: [1, 1, 224, 224]."""
    img = xrv.datasets.normalize(pixels, 255)[None, ...]
    # Recorte central quadrado, como no treino: redimensionar direto deformaria o tórax
    img = xrv.datasets.XRayCenterCrop()(img)[0]
    img = resize(img, (224, 224), preserve_range=True, anti_aliasing=True)
    return torch.from_numpy(img[None, None, ...]).float()


def find_warnings(dcm):
    """Motivos para desconfiar do resultado, a partir do cabeçalho."""
    warnings = []
    modality = str(dcm.get("Modality") or "").upper()
    if modality not in RADIOGRAPH_MODALITIES:
        warnings.append(f"O modelo foi treinado só com radiografias de tórax, e este exame é do tipo {modality}.")
    if str(dcm.get("ViewPosition") or "").upper() in {"LL", "RL", "LATERAL"}:
        warnings.append("O modelo foi treinado com imagens de frente, e esta é de perfil.")
    return warnings


def analyze(content):
    """Fluxo comum ao upload e ao PACS: leitura, inferência e imagem."""
    dcm, pixels = read_dicom(content)
    with torch.no_grad():
        outputs = model(to_tensor(pixels))
    return {
        "patient_id": str(dcm.get("PatientID") or ""),
        "study_date": str(dcm.get("StudyDate") or ""),
        "study_description": str(dcm.get("StudyDescription") or ""),
        "warnings": find_warnings(dcm),
        "predictions": dict(zip(model.pathologies, outputs[0].numpy().tolist())),
        "image_base64": to_base64_png(pixels),
    }


def orthanc(method, path, **kwargs):
    try:
        return requests.request(method, f"{ORTHANC_API_URL}{path}", timeout=ORTHANC_TIMEOUT, **kwargs)
    except requests.RequestException as e:
        logger.error("Erro conectando ao Orthanc: %s", e)
        raise HTTPException(status_code=502, detail="Não foi possível conectar ao PACS.")


def store(content):
    """Guarda o arquivo no Orthanc e devolve o identificador da instância."""
    resp = orthanc("POST", "/instances", data=content, headers={"Content-Type": "application/dicom"})
    if resp.status_code != 200:
        raise HTTPException(status_code=502, detail="O PACS recusou o arquivo.")
    return resp.json()["ID"]

# --- Rotas ---

@app.get("/")
def health_check():
    return {"status": "running", "model": "densenet121-res224-all"}


@app.get("/dicom-files")
def list_dicom_files():
    """Lista os exames guardados no Orthanc, dos mais recentes para os mais antigos."""
    query = {"Level": "Instance", "Query": {}, "Expand": True, "RequestedTags": LISTED_TAGS, "Limit": MAX_LISTED}
    resp = orthanc("POST", "/tools/find", json=query)
    if resp.status_code != 200:
        raise HTTPException(status_code=502, detail="O PACS não conseguiu listar os exames.")
    files = []
    for item in resp.json():
        tags = item.get("RequestedTags", {})
        files.append({
            "id": item["ID"],
            "patient_id": tags.get("PatientID", ""),
            "patient_name": tags.get("PatientName", ""),
            "study_date": tags.get("StudyDate", ""),
            "study_description": tags.get("StudyDescription", ""),
            "modality": tags.get("Modality", ""),
        })
    files.sort(key=lambda f: f["patient_id"])
    return sorted(files, key=lambda f: f["study_date"], reverse=True)


@app.post("/predict")
def predict(file: UploadFile = File(...), save: bool = Form(False)):
    """Analisa um arquivo enviado pelo usuário e, se pedido, guarda no PACS."""
    content = file.file.read(MAX_UPLOAD_BYTES + 1)
    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="O arquivo passa do limite de 200 MB.")
    result = analyze(content)
    return {"filename": file.filename, "stored_id": store(content) if save else None, **result}


@app.post("/predict-pacs/{instance_id}")
def predict_from_pacs(instance_id: str):
    """Analisa um arquivo já guardado no Orthanc."""
    if not ORTHANC_ID.fullmatch(instance_id):
        raise HTTPException(status_code=400, detail="Identificador de instância inválido.")
    resp = orthanc("GET", f"/instances/{instance_id}/file")
    if resp.status_code != 200:
        raise HTTPException(status_code=404, detail="Arquivo não encontrado no PACS.")
    return {"stored_id": instance_id, **analyze(resp.content)}
