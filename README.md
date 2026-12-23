# DICOM Analysis

A web app that stores chest X-rays in a PACS server, shows them in the browser and runs a pre-trained deep learning model that scores 18 possible findings.

![Analysis of a sample X-ray](docs/screenshot.jpg)

> Technical demo. The output is not a diagnosis and has no clinical validation. Don't use it with real patient data: there is no login.

## Run it

You need [Docker](https://docs.docker.com/get-started/get-docker/) with Docker Compose, about 5 GB of free disk space and an internet connection for the first build.

```bash
git clone https://github.com/LeoMarotta/DICOM_Analysis.git
cd DICOM_Analysis
docker compose up --build
```

Open http://localhost:3000 and pick one of the three sample exams, which are loaded automatically. The first build takes a few minutes because it downloads PyTorch and the model. After that, the app starts without internet.

To stop, press `Ctrl+C`. The exams stay stored; `docker compose down -v` erases them.

| Address | What it is |
|---|---|
| http://localhost:3000 | The app (in Portuguese) |
| http://localhost:8000/docs | API documentation |
| http://localhost:8042 | Orthanc, to browse and delete exams |

All ports are only open to your own machine.

## Use your own images

- **One file:** drop it on the page. Tick "Guardar no PACS depois de analisar" to keep it.
- **A folder of `.dcm` files:** `python scripts/upload_dicom.py path/to/folder`. It only needs Python.
- **A JPEG or PNG:** convert it first with `scripts/image_to_dicom.py`.

The app reads single-frame grayscale images up to 200 MB, including JPEG and JPEG 2000 compression.

## Reading the scores

Scores go from 0 to 100. The model is calibrated so that 50 is its cut-off for each finding, so values near 50 are inconclusive. The page highlights scores of 60 or more, a limit chosen for display only. A score is not the probability of having the disease.

The model was trained on frontal chest X-rays. The app shows a warning when the file header says it is another type of exam or a lateral view, but it can't detect this from the image itself.

## How it works

```text
Browser  →  nginx (3000)  →  FastAPI (8000)  →  Orthanc PACS (8042)
            page and /api          ↓
                         TorchXRayVision DenseNet121
```

1. The API decodes the pixels, applies the brightness and contrast saved in the file, scales them to 0–255 and inverts `MONOCHROME1` images.
2. It crops the center square, resizes it to 224 × 224 and runs the model on the CPU, which takes a few seconds.
3. The page shows the image next to the findings, from the highest score to the lowest.

| Part | Tools |
|---|---|
| Interface | React, Vite, Tailwind CSS, nginx |
| API | Python, FastAPI, PyTorch, TorchXRayVision, pydicom |
| Infrastructure | Docker Compose, Orthanc, GitHub Actions |

## Development

With the containers running, stop the page with `docker compose stop frontend` and start the live version, which needs Node.js 22:

```bash
cd frontend
npm install
npm run dev
```

After changing the API, run `docker compose up --build api`.

API tests, with Python 3.11:

```bash
cd api
pip install -r requirements-dev.txt
python -m pytest
```

On every change to `main`, GitHub Actions runs these tests, starts all the containers and analyzes a sample exam.

## Credits

The [sample images](exemplos_dicom/README.md) are public domain (CC0), with synthetic DICOM headers. The model comes from [TorchXRayVision](https://github.com/mlmed/torchxrayvision).
