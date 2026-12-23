"""Envia ao Orthanc os arquivos .dcm de uma pasta.

Uso: python scripts/upload_dicom.py [pasta]
Sem argumento, envia as imagens de exemplos_dicom. O endereço do Orthanc pode
ser trocado pela variável ORTHANC_URL. Não precisa instalar nada além do Python.
"""
import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ORTHANC_URL = os.getenv("ORTHANC_URL", "http://localhost:8042").rstrip("/")
DEFAULT_FOLDER = Path(__file__).resolve().parent.parent / "exemplos_dicom"


def wait_for_orthanc(seconds=60):
    """O Orthanc leva alguns segundos para aceitar conexões depois de iniciar."""
    deadline = time.monotonic() + seconds
    while True:
        try:
            urllib.request.urlopen(f"{ORTHANC_URL}/system", timeout=5).close()
            return
        except OSError as error:
            if time.monotonic() > deadline:
                sys.exit(f"Não foi possível conectar ao Orthanc em {ORTHANC_URL}: {error}")
            time.sleep(2)


def upload(path):
    request = urllib.request.Request(
        f"{ORTHANC_URL}/instances", data=path.read_bytes(), headers={"Content-Type": "application/dicom"}
    )
    with urllib.request.urlopen(request, timeout=60) as response:
        return json.load(response)["Status"]


def main():
    folder = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_FOLDER
    files = sorted(p for p in folder.glob("*") if p.suffix.lower() == ".dcm")
    if not files:
        sys.exit(f"Nenhum arquivo .dcm em {folder}")

    wait_for_orthanc()
    failures = 0
    for path in files:
        try:
            status = upload(path)
            print(f"{path.name}: {'já estava no PACS' if status == 'AlreadyStored' else 'enviado'}")
        except OSError as error:
            failures += 1
            print(f"{path.name}: falhou ({error})", file=sys.stderr)
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
